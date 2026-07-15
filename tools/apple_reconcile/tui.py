from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Sequence

import httpx
from prompt_toolkit import PromptSession
from prompt_toolkit.completion import FuzzyCompleter, WordCompleter
from rich.console import Console
from rich.table import Table

from .api import AppleReconcileApi, CategoryChoice, SplitItemPayload
from .csv_loader import ReconcileOrder


CENT = Decimal("0.01")
CUSTOM_DESCRIPTION_MAX_LEN = 500


class UserQuit(Exception):
    pass


@dataclass(frozen=True)
class LedgerTxnCandidate:
    txn_id: int
    post_date: str
    description: str
    amount: Decimal
    day_delta: int


@dataclass
class WorkingSplitItem:
    idx: int
    description: str | None
    amount: Decimal
    basis_amount: Decimal
    source_row: int
    category_id: int | None = None
    category_label: str | None = None


@dataclass
class RunEntry:
    txn_id: int | None
    order_id: str
    action: str
    status: str
    message: str
    item_count: int
    candidate_count: int
    post_date: str
    receipt_date: str
    tx_amount: Decimal | None
    split_sum: Decimal | None = None
    category_id: int | None = None
    category_label: str | None = None
    day_delta: int | None = None
    line_category_plan: str | None = None


@dataclass
class RunStats:
    processed: int = 0
    matched: int = 0
    singles_applied: int = 0
    bundles_applied: int = 0
    skipped: int = 0
    no_match: int = 0
    blocked: int = 0
    errors: int = 0
    quit_early: bool = False


def _q(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _to_decimal(value: Any) -> Decimal:
    return _q(Decimal(str(value)))


def _parse_decimal_input(raw: str) -> Decimal:
    cleaned = raw.strip().replace(",", "").replace("$", "")
    return _q(Decimal(cleaned))


def _normalize_overlay_custom_description(raw: str | None) -> str | None:
    text = (raw or "").strip()
    if not text:
        return None
    if len(text) <= CUSTOM_DESCRIPTION_MAX_LEN:
        return text
    return text[: CUSTOM_DESCRIPTION_MAX_LEN - 3].rstrip() + "..."


def _choose_candidate(
    session: PromptSession,
    *,
    candidates: Sequence[LedgerTxnCandidate],
) -> LedgerTxnCandidate | None:
    if len(candidates) == 1:
        return candidates[0]

    print("Multiple ledger candidates found:")
    for idx, candidate in enumerate(candidates, start=1):
        print(
            f"  {idx}. txn_id={candidate.txn_id} date={candidate.post_date} "
            f"amount={candidate.amount} day_delta={candidate.day_delta} "
            f"description={candidate.description}"
        )

    while True:
        raw = session.prompt("candidate [1-n | s=skip | q=quit]: ").strip().lower()
        if raw == "q":
            raise UserQuit()
        if raw == "s":
            return None
        if not raw:
            print("Select a candidate index, or s/q.")
            continue
        try:
            choice = int(raw)
        except ValueError:
            print("Enter a numeric candidate index, or s/q.")
            continue
        if choice < 1 or choice > len(candidates):
            print(f"Candidate index must be between 1 and {len(candidates)}.")
            continue
        return candidates[choice - 1]


def _choose_category(
    session: PromptSession,
    *,
    labels: list[str],
    label_to_choice: dict[str, CategoryChoice],
) -> CategoryChoice | None:
    completer = FuzzyCompleter(
        WordCompleter(labels, ignore_case=True, sentence=True, match_middle=True)
    )
    while True:
        raw = session.prompt(
            "category (Group / Category) [s=skip | q=quit]: ",
            completer=completer,
        ).strip()
        if raw.lower() == "q":
            raise UserQuit()
        if raw.lower() == "s":
            return None
        if not raw:
            print("Pick a category, or use s/q.")
            continue
        choice = label_to_choice.get(raw)
        if choice is None:
            print("No exact match. Use autocomplete and choose a listed value.")
            continue
        return choice


def _normalize_amount_to_parent_sign(raw_amount: Decimal, parent_amount: Decimal) -> Decimal:
    if raw_amount == Decimal("0"):
        return Decimal("0.00")
    magnitude = abs(raw_amount)
    signed = -magnitude if parent_amount < 0 else magnitude
    return _q(signed)


def _render_split_table(console: Console, items: list[WorkingSplitItem], *, parent_amount: Decimal) -> None:
    table = Table(title="Bundle Split Draft")
    table.add_column("Idx", justify="right")
    table.add_column("Description")
    table.add_column("Basis", justify="right")
    table.add_column("Alloc", justify="right")
    table.add_column("Adj", justify="right")
    table.add_column("Weight%", justify="right")
    table.add_column("Category")
    table.add_column("SourceRow", justify="right")

    total_basis = sum((item.basis_amount for item in items), Decimal("0.00"))
    for item in items:
        alloc_abs = abs(_q(item.amount))
        adjustment = _q(alloc_abs - _q(item.basis_amount))
        weight = Decimal("0.00")
        if total_basis > Decimal("0.00"):
            weight = (item.basis_amount / total_basis * Decimal("100")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        table.add_row(
            str(item.idx),
            item.description or "",
            f"{_q(item.basis_amount)}",
            f"{_q(item.amount)}",
            f"{adjustment:+.2f}",
            f"{weight:.2f}",
            item.category_label or "",
            str(item.source_row),
        )

    payload_items = [item for item in items if item.amount != Decimal("0.00")]
    split_sum = sum((item.amount for item in payload_items), Decimal("0.00"))
    unassigned = sum(1 for item in payload_items if item.category_id is None)

    console.print(table)
    console.print(
        f"Parent amount={_q(parent_amount)} | "
        f"Split sum(non-zero items)={_q(split_sum)} | "
        f"Payload items={len(payload_items)} | "
        f"Unassigned categories={unassigned}"
    )
    console.print("controls: c=categorize lines  a=apply  e=edit amount  s=skip  q=quit")
    console.print("Adj = abs(allocated) - basis (includes tax/store-credit allocation effects)")


def _edit_bundle_items(session: PromptSession, items: list[WorkingSplitItem], parent_amount: Decimal) -> None:
    idx_map = {item.idx: item for item in items}
    raw_idx = session.prompt("idx to edit amount: ").strip()
    try:
        idx = int(raw_idx)
    except ValueError:
        print("idx must be an integer.")
        return
    item = idx_map.get(idx)
    if item is None:
        print(f"idx {idx} not found.")
        return

    raw_amount = session.prompt("new amount: ").strip()
    try:
        new_amount = _parse_decimal_input(raw_amount)
    except (InvalidOperation, ValueError):
        print("Amount must be a decimal value.")
        return
    item.amount = _normalize_amount_to_parent_sign(new_amount, parent_amount)
    print(f"idx {idx} amount updated to {item.amount}")


def _assign_bundle_categories(
    session: PromptSession,
    *,
    items: list[WorkingSplitItem],
    labels: list[str],
    label_to_choice: dict[str, CategoryChoice],
) -> None:
    completer = FuzzyCompleter(
        WordCompleter(labels, ignore_case=True, sentence=True, match_middle=True)
    )
    for item in sorted(items, key=lambda x: x.idx):
        if item.amount == Decimal("0.00"):
            continue
        current = item.category_label or ""
        print(
            f"line {item.idx}: {item.description or '(no description)'} "
            f"amount={_q(item.amount)} current={current or '<unset>'}"
        )
        while True:
            raw = session.prompt(
                "category (Group / Category) [enter=keep current]: ",
                completer=completer,
            ).strip()
            if raw == "":
                if item.category_id is None:
                    print("Category required for this line. Pick one.")
                    continue
                break
            choice = label_to_choice.get(raw)
            if choice is None:
                print("No exact match. Use autocomplete and choose a listed value.")
                continue
            item.category_id = choice.category_id
            item.category_label = choice.label
            break


def _line_category_plan(items: list[WorkingSplitItem]) -> str:
    parts: list[str] = []
    for item in sorted(items, key=lambda x: x.idx):
        if item.amount == Decimal("0.00"):
            continue
        label = item.category_label or "UNASSIGNED"
        parts.append(f"{item.idx}:{label}")
    return " | ".join(parts)


def _build_split_category_assignments(
    *,
    items: list[WorkingSplitItem],
    split_group_payload: dict[str, Any],
) -> list[tuple[int, int]]:
    split_rows = split_group_payload.get("items")
    if not isinstance(split_rows, list):
        raise ValueError("split response missing items list")

    idx_to_split_id: dict[int, int] = {}
    for row in split_rows:
        if not isinstance(row, dict):
            continue
        idx_raw = row.get("idx")
        split_id_raw = row.get("id")
        if idx_raw is None or split_id_raw is None:
            continue
        idx_to_split_id[int(idx_raw)] = int(split_id_raw)

    assignments: list[tuple[int, int]] = []
    for item in items:
        if item.amount == Decimal("0.00"):
            continue
        if item.category_id is None:
            raise ValueError(f"missing category for split idx={item.idx}")
        split_id = idx_to_split_id.get(item.idx)
        if split_id is None:
            raise ValueError(f"split response missing split id for idx={item.idx}")
        assignments.append((split_id, item.category_id))
    return assignments


def _build_split_payload(
    items: list[WorkingSplitItem],
) -> list[SplitItemPayload]:
    payload_items = [item for item in items if item.amount != Decimal("0.00")]
    return [
        # Preserve per-line product names for split-level custom description.
        SplitItemPayload(
            idx=item.idx,
            description=_normalize_overlay_custom_description(item.description),
            amount=_q(item.amount),
        )
        for item in payload_items
    ]


def _sum_payload(items: list[SplitItemPayload]) -> Decimal:
    return _q(sum((item.amount for item in items), Decimal("0.00")))


def _find_ledger_candidates(
    *,
    api: AppleReconcileApi,
    order: ReconcileOrder,
    tx_id_filter: set[int] | None,
    match_window_days: int,
    account: str | None,
) -> list[LedgerTxnCandidate]:
    receipt = date.fromisoformat(order.receipt_date)
    rows = api.list_ledger_transactions(
        start_date=receipt - timedelta(days=match_window_days),
        end_date=receipt + timedelta(days=match_window_days),
        amount_exact_magnitude=abs(order.match_amount_signed),
        account=account,
    )
    candidates: list[LedgerTxnCandidate] = []
    for row in rows:
        txn_id = int(row["id"])
        if tx_id_filter is not None and txn_id not in tx_id_filter:
            continue
        post_date = date.fromisoformat(str(row["date"]))
        day_delta = abs((post_date - receipt).days)
        if day_delta > match_window_days:
            continue
        amount = _to_decimal(row["amount"])
        if amount != _q(order.match_amount_signed):
            continue
        description = str(row.get("description") or "")
        if order.vendor_token.lower() not in description.lower():
            continue
        candidates.append(
            LedgerTxnCandidate(
                txn_id=txn_id,
                post_date=post_date.isoformat(),
                description=description,
                amount=amount,
                day_delta=day_delta,
            )
        )

    deduped = {candidate.txn_id: candidate for candidate in candidates}
    return sorted(
        deduped.values(),
        key=lambda candidate: (candidate.day_delta, candidate.post_date, candidate.txn_id),
    )


def run_reconciliation_tui(
    *,
    api: AppleReconcileApi,
    orders: list[ReconcileOrder],
    report_path: Path,
    apply: bool,
    tx_id_filter: set[int] | None = None,
    match_window_days: int = 3,
    account: str | None = None,
) -> tuple[RunStats, list[RunEntry]]:
    stats = RunStats()
    entries: list[RunEntry] = []
    session = PromptSession()
    console = Console()

    categories = api.get_taxonomy()
    labels = [choice.label for choice in categories]
    label_to_choice = {choice.label: choice for choice in categories}

    total = len(orders)
    mode = "APPLY" if apply else "DRY RUN"
    print(f"\nApple reconcile session started ({mode})")
    print(f"Report path: {report_path}")
    print(f"Orders in queue: {total}")

    for position, order in enumerate(orders, start=1):
        stats.processed += 1
        print("\n" + "=" * 72)
        print(
            f"[{position}/{total}] order_id={order.order_id} "
            f"receipt_date={order.receipt_date} match_amount={order.match_amount_signed} "
            f"lines={len(order.lines)}"
        )

        try:
            candidates = _find_ledger_candidates(
                api=api,
                order=order,
                tx_id_filter=tx_id_filter,
                match_window_days=match_window_days,
                account=account,
            )
        except Exception as exc:
            stats.errors += 1
            entries.append(
                RunEntry(
                    txn_id=None,
                    order_id=order.order_id,
                    action="resolve_match",
                    status="error",
                    message=f"failed to query ledger candidates: {exc}",
                    item_count=len(order.lines),
                    candidate_count=0,
                    post_date="",
                    receipt_date=order.receipt_date,
                    tx_amount=None,
                )
            )
            continue

        if not candidates:
            stats.no_match += 1
            entries.append(
                RunEntry(
                    txn_id=None,
                    order_id=order.order_id,
                    action="resolve_match",
                    status="no_match",
                    message="no ledger candidate within match window",
                    item_count=len(order.lines),
                    candidate_count=0,
                    post_date="",
                    receipt_date=order.receipt_date,
                    tx_amount=None,
                )
            )
            print("No ledger candidate found.")
            continue

        try:
            chosen = _choose_candidate(session, candidates=candidates)
        except UserQuit:
            stats.quit_early = True
            break
        if chosen is None:
            stats.skipped += 1
            entries.append(
                RunEntry(
                    txn_id=None,
                    order_id=order.order_id,
                    action="resolve_match",
                    status="skipped",
                    message="skipped by user",
                    item_count=len(order.lines),
                    candidate_count=len(candidates),
                    post_date="",
                    receipt_date=order.receipt_date,
                    tx_amount=None,
                )
            )
            continue

        stats.matched += 1
        txn_id = chosen.txn_id

        if len(order.lines) == 1:
            line = order.lines[0]
            single_overlay_description = _normalize_overlay_custom_description(line.item_description)
            print(
                f"single-item order: item='{line.item_description}' "
                f"allocated_amount={line.allocated_match_amount_signed}"
            )
            try:
                category = _choose_category(
                    session,
                    labels=labels,
                    label_to_choice=label_to_choice,
                )
            except UserQuit:
                stats.quit_early = True
                break

            if category is None:
                stats.skipped += 1
                entries.append(
                    RunEntry(
                        txn_id=txn_id,
                        order_id=order.order_id,
                        action="categorize_single",
                        status="skipped",
                        message="skipped by user",
                        item_count=1,
                        candidate_count=len(candidates),
                        post_date=chosen.post_date,
                        receipt_date=order.receipt_date,
                        tx_amount=chosen.amount,
                        day_delta=chosen.day_delta,
                    )
                )
                continue

            if apply:
                category_assigned = False
                try:
                    api.assign_transaction_category(txn_id, category.category_id)
                    category_assigned = True
                    if single_overlay_description is not None:
                        api.upsert_transaction_custom_description(
                            transaction_id=txn_id,
                            custom_description=single_overlay_description,
                        )
                except (httpx.HTTPError, ValueError) as exc:
                    stats.errors += 1
                    detail = str(exc)
                    if category_assigned:
                        detail = (
                            "category assigned, but custom_description overlay upsert failed: "
                            f"{detail}"
                        )
                    entries.append(
                        RunEntry(
                            txn_id=txn_id,
                            order_id=order.order_id,
                            action="categorize_single",
                            status="error",
                            message=detail,
                            item_count=1,
                            candidate_count=len(candidates),
                            post_date=chosen.post_date,
                            receipt_date=order.receipt_date,
                            tx_amount=chosen.amount,
                            category_id=category.category_id,
                            category_label=category.label,
                            day_delta=chosen.day_delta,
                        )
                    )
                    print(detail)
                    continue
                stats.singles_applied += 1
                status_value = "applied"
                if single_overlay_description is None:
                    message = "category assigned (no product name available for custom_description overlay)"
                else:
                    message = "category assigned and custom_description overlay upserted"
            else:
                stats.singles_applied += 1
                status_value = "dry_run"
                if single_overlay_description is None:
                    message = "category assignment previewed (no product name available for custom_description overlay)"
                else:
                    message = "category assignment + custom_description overlay upsert previewed"

            entries.append(
                RunEntry(
                    txn_id=txn_id,
                    order_id=order.order_id,
                    action="categorize_single",
                    status=status_value,
                    message=message,
                    item_count=1,
                    candidate_count=len(candidates),
                    post_date=chosen.post_date,
                    receipt_date=order.receipt_date,
                    tx_amount=chosen.amount,
                    category_id=category.category_id,
                    category_label=category.label,
                    day_delta=chosen.day_delta,
                )
            )
            continue

        try:
            split_state = api.get_transaction_splits(txn_id)
        except httpx.HTTPError as exc:
            stats.errors += 1
            entries.append(
                RunEntry(
                    txn_id=txn_id,
                    order_id=order.order_id,
                    action="split_bundle",
                    status="error",
                    message=f"failed to read split state: {exc}",
                    item_count=len(order.lines),
                    candidate_count=len(candidates),
                    post_date=chosen.post_date,
                    receipt_date=order.receipt_date,
                    tx_amount=chosen.amount,
                    day_delta=chosen.day_delta,
                )
            )
            continue

        if split_state.get("status") == "final":
            stats.blocked += 1
            entries.append(
                RunEntry(
                    txn_id=txn_id,
                    order_id=order.order_id,
                    action="split_bundle",
                    status="blocked",
                    message="transaction already has finalized splits",
                    item_count=len(order.lines),
                    candidate_count=len(candidates),
                    post_date=chosen.post_date,
                    receipt_date=order.receipt_date,
                    tx_amount=chosen.amount,
                    day_delta=chosen.day_delta,
                )
            )
            print("Blocked: transaction already has finalized splits.")
            continue

        working_items = [
            WorkingSplitItem(
                idx=line.line_index,
                description=(line.item_description or "").strip() or None,
                amount=_q(line.allocated_match_amount_signed),
                basis_amount=_q(line.basis_line_amount),
                source_row=line.source_row,
            )
            for line in order.lines
        ]

        while True:
            _render_split_table(console, working_items, parent_amount=chosen.amount)
            cmd = session.prompt("bundle command: ").strip().lower()
            if cmd == "q":
                stats.quit_early = True
                break
            if cmd == "s":
                stats.skipped += 1
                entries.append(
                    RunEntry(
                        txn_id=txn_id,
                        order_id=order.order_id,
                        action="split_bundle",
                        status="skipped",
                        message="skipped by user",
                        item_count=len(order.lines),
                        candidate_count=len(candidates),
                        post_date=chosen.post_date,
                        receipt_date=order.receipt_date,
                        tx_amount=chosen.amount,
                        day_delta=chosen.day_delta,
                    )
                )
                break
            if cmd == "e":
                _edit_bundle_items(session, working_items, chosen.amount)
                continue
            if cmd == "c":
                _assign_bundle_categories(
                    session,
                    items=working_items,
                    labels=labels,
                    label_to_choice=label_to_choice,
                )
                continue
            if cmd != "a":
                print("Unknown command. Use c/a/e/s/q.")
                continue

            payload = _build_split_payload(
                working_items,
            )
            split_sum = _sum_payload(payload)
            if len(payload) < 2:
                print("Need at least 2 non-zero split items to finalize.")
                continue
            if any(item.category_id is None for item in working_items if item.amount != Decimal("0.00")):
                print("Assign categories for all split lines first (use command 'c').")
                continue
            if split_sum != _q(chosen.amount):
                print(
                    "sum(split.amount) must equal transaction amount exactly. "
                    f"parent={_q(chosen.amount)} split_sum={split_sum}"
                )
                continue

            category_plan = _line_category_plan(working_items)
            if apply:
                split_saved = False
                try:
                    split_response = api.replace_transaction_splits_final(txn_id, payload)
                    split_saved = True
                    assignments = _build_split_category_assignments(
                        items=working_items,
                        split_group_payload=split_response,
                    )
                    api.assign_transaction_split_categories(
                        txn_id,
                        assignments=assignments,
                    )
                except (httpx.HTTPError, ValueError) as exc:
                    stats.errors += 1
                    detail = str(exc)
                    if split_saved:
                        detail = (
                            "split amounts were saved, but split-line category assignment failed: "
                            f"{detail}"
                        )
                    entries.append(
                        RunEntry(
                            txn_id=txn_id,
                            order_id=order.order_id,
                            action="split_bundle",
                            status="error",
                            message=detail,
                            item_count=len(order.lines),
                            candidate_count=len(candidates),
                            post_date=chosen.post_date,
                            receipt_date=order.receipt_date,
                            tx_amount=chosen.amount,
                            split_sum=split_sum,
                            day_delta=chosen.day_delta,
                            line_category_plan=category_plan,
                        )
                    )
                    print(detail)
                    break
                stats.bundles_applied += 1
                status_value = "applied"
                message = (
                    "final split saved, split-line categories assigned, and "
                    "per-line split custom descriptions saved"
                )
            else:
                stats.bundles_applied += 1
                status_value = "dry_run"
                message = (
                    "final split previewed; split-line category plan captured; "
                    "per-line split custom descriptions previewed"
                )

            entries.append(
                RunEntry(
                    txn_id=txn_id,
                    order_id=order.order_id,
                    action="split_bundle",
                    status=status_value,
                    message=message,
                    item_count=len(order.lines),
                    candidate_count=len(candidates),
                    post_date=chosen.post_date,
                    receipt_date=order.receipt_date,
                    tx_amount=chosen.amount,
                    split_sum=split_sum,
                    day_delta=chosen.day_delta,
                    line_category_plan=category_plan,
                )
            )
            break

        if stats.quit_early:
            break

    return stats, entries
