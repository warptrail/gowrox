from __future__ import annotations

import argparse
import asyncio
import copy
import csv
import curses
import curses.textpad
import re
import sys
import textwrap
from dataclasses import dataclass, field
from datetime import datetime, UTC
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from core.tag_normalization import normalize_tag_name
from db import Base, SessionLocal, engine
from imports.schema_bootstrap import apply_schema_bootstrap
from models import Category, Group
from services.transactions import (
    SplitCategoryAssignmentInput,
    SplitItemInput,
    TransactionListFilters,
    assign_transaction_category,
    assign_transaction_split_categories,
    clear_draft_transaction_splits,
    clear_final_transaction_splits,
    get_transaction_splits,
    list_transactions,
    replace_transaction_splits,
    replace_transaction_split_tags,
    upsert_transaction_description_overlay,
    upsert_transaction_notes_overlay,
    upsert_transaction_split_note,
)
from services.tags import replace_transaction_tags

PROTECTED_CATEGORY_IDS = {1, 2}

STATUS_PENDING = "pending"
STATUS_APPLIED = "applied"
STATUS_SKIPPED = "skipped"
STATUS_BLOCKED = "blocked"

ItemKind = Literal["base", "split"]
ItemStatus = Literal["pending", "applied", "skipped", "blocked"]
SortMode = Literal[
    "chronological",
    "description_identical",
    "description_similar",
    "description_unique",
]
UpdateScope = Literal["single", "batch"]
BatchTargetMode = Literal["group", "selected"]

_DESC_NON_ALNUM_RE = re.compile(r"[^a-z0-9\\s]+")
_DESC_SPACE_RE = re.compile(r"\\s+")
_DESC_STOPWORDS = {
    "payment",
    "online",
    "authorized",
    "authorization",
    "transfer",
    "debit",
    "credit",
    "purchase",
    "card",
    "ref",
    "for",
    "the",
    "and",
    "to",
}


@dataclass
class CategoryOption:
    id: int
    group_name: str
    category_name: str

    @property
    def label(self) -> str:
        return f"{self.group_name} / {self.category_name}"


@dataclass
class QueueItem:
    key: str
    kind: ItemKind
    transaction_id: int
    parent_transaction_id: int | None
    date: str
    account: str
    description: str
    effective_description: str
    amount: Decimal
    uncategorized_split_count: int = 0
    description_exact_key: str = ""
    description_similar_key: str = ""
    description_exact_count: int = 1


@dataclass
class BaseDraft:
    transaction_id: int
    date: str
    account: str
    amount: Decimal
    description: str
    effective_description: str
    category_id: int | None
    category_label: str | None
    tags: list[str] = field(default_factory=list)
    notes: str | None = None
    custom_description: str | None = None


@dataclass
class SplitLineDraft:
    split_id: int | None
    idx: int
    amount: Decimal
    description: str | None
    category_id: int | None
    category_label: str | None
    tags: list[str] = field(default_factory=list)
    note: str | None = None


@dataclass
class SplitDraft:
    transaction_id: int
    date: str
    account: str
    parent_amount: Decimal
    parent_description: str
    status: str | None
    lines: list[SplitLineDraft] = field(default_factory=list)


@dataclass
class ActionLogEntry:
    run_at_utc: str
    item_key: str
    item_kind: ItemKind
    transaction_id: int
    action: str
    result: str
    mode: str
    message: str
    date: str
    amount: str
    effective_description: str
    split_line_count: int
    category_plan: str
    tags_plan: str
    notes_plan: str


class ReconcileTUI:
    def __init__(
        self,
        *,
        queue_items: list[QueueItem],
        categories: list[CategoryOption],
        dry_run: bool,
        report_dir: Path,
    ) -> None:
        self.queue_items = queue_items
        self.categories = categories
        self.categories_by_id = {item.id: item for item in categories}

        self.mode_dry_run = dry_run
        self.report_dir = report_dir
        self.sort_modes: list[SortMode] = [
            "chronological",
            "description_identical",
            "description_similar",
            "description_unique",
        ]
        self.sort_mode: SortMode = "chronological"
        self.update_scope: UpdateScope = "single"
        self.batch_target_mode: BatchTargetMode = "group"
        self.selected_batch_keys: set[str] = set()

        self.status_by_key: dict[str, ItemStatus] = {
            item.key: STATUS_PENDING for item in queue_items
        }
        self.filtered_indices: list[int] = []
        self.selected_filtered_pos = 0
        self.search_query = ""

        self.base_drafts: dict[str, BaseDraft] = {}
        self.base_originals: dict[str, BaseDraft] = {}
        self.split_drafts: dict[str, SplitDraft] = {}
        self.split_originals: dict[str, SplitDraft] = {}

        self.split_mode_by_key: dict[str, bool] = {
            item.key: item.kind == "split" for item in queue_items
        }
        self.focus_idx_by_key: dict[str, int] = {}
        self.split_line_idx_by_key: dict[str, int] = {}

        self.action_logs: list[ActionLogEntry] = []
        self.message = "Ready"
        self.report_path: Path | None = None
        self._sort_queue_items(preserve_selected_key=False)

    # ---------- Async wrappers ----------

    def _run_async(self, coro):
        return asyncio.run(coro)

    async def _load_base_draft_async(self, transaction_id: int) -> BaseDraft:
        async with SessionLocal() as session:
            rows = await list_transactions(
                session,
                filters=TransactionListFilters(
                    transaction_id=transaction_id,
                    splits_mode="base_only",
                    limit=1,
                    offset=0,
                ),
            )
            if not rows:
                raise LookupError(f"Transaction does not exist: {transaction_id}")
            row = rows[0]

        category_id = row.get("category_id")
        category_label = self._category_label(category_id)
        tag_names = [str(tag["name"]) for tag in row.get("tags", [])]

        return BaseDraft(
            transaction_id=int(row["id"]),
            date=str(row["date"]),
            account=str(row["account"]),
            amount=Decimal(str(row["amount"])),
            description=str(row["description"]),
            effective_description=str(row["effective_description"]),
            category_id=int(category_id) if category_id is not None else None,
            category_label=category_label,
            tags=tag_names,
            notes=row.get("notes"),
            custom_description=row.get("custom_description"),
        )

    async def _load_split_draft_async(self, transaction_id: int) -> SplitDraft:
        async with SessionLocal() as session:
            base_rows = await list_transactions(
                session,
                filters=TransactionListFilters(
                    transaction_id=transaction_id,
                    splits_mode="base_only",
                    limit=1,
                    offset=0,
                ),
            )
            if not base_rows:
                raise LookupError(f"Transaction does not exist: {transaction_id}")
            base_row = base_rows[0]

            split_group = await get_transaction_splits(
                session,
                transaction_id=transaction_id,
            )

        lines: list[SplitLineDraft] = []
        for row in split_group.get("items", []):
            split_category_id = row.get("category_id")
            lines.append(
                SplitLineDraft(
                    split_id=int(row["id"]) if row.get("id") is not None else None,
                    idx=int(row["idx"]),
                    amount=Decimal(str(row["amount"])),
                    description=row.get("description"),
                    category_id=(
                        int(split_category_id)
                        if split_category_id is not None
                        else None
                    ),
                    category_label=self._category_label(split_category_id),
                    tags=[str(name) for name in row.get("tags", [])],
                    note=row.get("note"),
                )
            )

        if not lines:
            base_category_id = base_row.get("category_id")
            lines = [
                SplitLineDraft(
                    split_id=None,
                    idx=1,
                    amount=Decimal(str(base_row["amount"])),
                    description=base_row.get("effective_description") or base_row.get("description"),
                    category_id=(
                        int(base_category_id)
                        if base_category_id is not None
                        else None
                    ),
                    category_label=self._category_label(base_category_id),
                    tags=[],
                    note=None,
                )
            ]

        lines.sort(key=lambda line: line.idx)
        self._renumber_split_lines(lines)

        return SplitDraft(
            transaction_id=int(base_row["id"]),
            date=str(base_row["date"]),
            account=str(base_row["account"]),
            parent_amount=Decimal(str(base_row["amount"])),
            parent_description=str(base_row["description"]),
            status=split_group.get("status"),
            lines=lines,
        )

    async def _apply_base_async(
        self,
        *,
        item: QueueItem,
        draft: BaseDraft,
        original: BaseDraft,
    ) -> tuple[bool, str]:
        changes: list[str] = []

        category_changed = draft.category_id != original.category_id
        tags_changed = sorted(draft.tags) != sorted(original.tags)
        notes_changed = (draft.notes or None) != (original.notes or None)
        description_changed = (draft.custom_description or None) != (original.custom_description or None)

        if category_changed:
            changes.append("category")
        if tags_changed:
            changes.append("tags")
        if notes_changed:
            changes.append("notes")
        if description_changed:
            changes.append("custom description")

        if not changes:
            return False, "No staged changes"

        if self.mode_dry_run:
            return True, f"Dry-run previewed: {', '.join(changes)}"

        async with SessionLocal() as session:
            try:
                if category_changed:
                    if draft.category_id is None:
                        return False, "Category is required"
                    await assign_transaction_category(
                        session,
                        txn_id=item.transaction_id,
                        category_id=draft.category_id,
                    )

                if tags_changed:
                    await replace_transaction_tags(
                        session,
                        transaction_id=item.transaction_id,
                        tag_names=draft.tags,
                        create_missing=True,
                    )
                    await session.commit()

                if notes_changed:
                    await upsert_transaction_notes_overlay(
                        session,
                        transaction_id=item.transaction_id,
                        notes=draft.notes,
                    )
                    await session.commit()

                if description_changed:
                    await upsert_transaction_description_overlay(
                        session,
                        transaction_id=item.transaction_id,
                        custom_description=draft.custom_description,
                    )
                    await session.commit()

                return True, f"Applied: {', '.join(changes)}"
            except Exception as exc:
                await session.rollback()
                return False, f"Apply failed: {exc}"

    async def _apply_split_async(
        self,
        *,
        item: QueueItem,
        draft: SplitDraft,
        original: SplitDraft,
    ) -> tuple[bool, str]:
        errors = self._validate_split_draft(draft)
        if errors:
            return False, errors[0]

        if self._split_signature(draft) == self._split_signature(original):
            return False, "No staged split changes"

        if self.mode_dry_run:
            return True, "Dry-run previewed split plan"

        split_items = [
            SplitItemInput(
                idx=line.idx,
                description=(line.description or None),
                amount=self._quantize_cent(line.amount),
            )
            for line in draft.lines
        ]

        async with SessionLocal() as session:
            try:
                current = await get_transaction_splits(
                    session,
                    transaction_id=item.transaction_id,
                )
                current_status = current.get("status")
                if current_status == "final":
                    await clear_final_transaction_splits(
                        session,
                        transaction_id=item.transaction_id,
                    )
                elif current_status == "draft":
                    await clear_draft_transaction_splits(
                        session,
                        transaction_id=item.transaction_id,
                    )

                await replace_transaction_splits(
                    session,
                    transaction_id=item.transaction_id,
                    items=split_items,
                    status="final",
                )

                refreshed = await get_transaction_splits(
                    session,
                    transaction_id=item.transaction_id,
                )
                split_id_by_idx = {
                    int(row["idx"]): int(row["id"])
                    for row in refreshed.get("items", [])
                    if row.get("id") is not None
                }

                assignments = [
                    SplitCategoryAssignmentInput(
                        split_id=split_id_by_idx[line.idx],
                        category_id=line.category_id,
                    )
                    for line in draft.lines
                    if line.idx in split_id_by_idx
                    and line.category_id is not None
                    and line.category_id not in PROTECTED_CATEGORY_IDS
                ]
                if assignments:
                    await assign_transaction_split_categories(
                        session,
                        transaction_id=item.transaction_id,
                        assignments=assignments,
                    )

                for line in draft.lines:
                    split_id = split_id_by_idx.get(line.idx)
                    if split_id is None:
                        continue
                    await replace_transaction_split_tags(
                        session,
                        transaction_id=item.transaction_id,
                        split_id=split_id,
                        tag_names=line.tags,
                        create_missing=True,
                    )
                    await upsert_transaction_split_note(
                        session,
                        transaction_id=item.transaction_id,
                        split_id=split_id,
                        note=line.note,
                    )

                await session.commit()
                return True, "Split bundle applied"
            except Exception as exc:
                await session.rollback()
                return False, f"Split apply failed: {exc}"

    # ---------- State ----------

    def _current_item(self) -> QueueItem | None:
        if not self.filtered_indices:
            return None
        idx = self.filtered_indices[self.selected_filtered_pos]
        return self.queue_items[idx]

    def _ensure_draft_loaded(self, item: QueueItem) -> None:
        if item.kind == "base" and item.key not in self.base_drafts:
            draft = self._run_async(self._load_base_draft_async(item.transaction_id))
            self.base_drafts[item.key] = draft
            self.base_originals[item.key] = copy.deepcopy(draft)

        if item.kind == "split" and item.key not in self.split_drafts:
            draft = self._run_async(self._load_split_draft_async(item.transaction_id))
            self.split_drafts[item.key] = draft
            self.split_originals[item.key] = copy.deepcopy(draft)
            self.split_line_idx_by_key[item.key] = 0

    def _ensure_split_mode_for_base(self, item: QueueItem) -> None:
        if item.kind != "base":
            return
        if item.key in self.split_drafts:
            return
        draft = self._run_async(self._load_split_draft_async(item.transaction_id))
        self.split_drafts[item.key] = draft
        self.split_originals[item.key] = copy.deepcopy(draft)
        self.split_line_idx_by_key[item.key] = 0

    def _reset_current_draft(self) -> None:
        item = self._current_item()
        if item is None:
            return
        if item.key in self.base_originals:
            self.base_drafts[item.key] = copy.deepcopy(self.base_originals[item.key])
        if item.key in self.split_originals:
            self.split_drafts[item.key] = copy.deepcopy(self.split_originals[item.key])
        self.message = "Staged edits reset"

    def _reload_item_drafts(self, item: QueueItem) -> None:
        self.base_drafts.pop(item.key, None)
        self.base_originals.pop(item.key, None)
        self.split_drafts.pop(item.key, None)
        self.split_originals.pop(item.key, None)
        self._ensure_draft_loaded(item)

    def _sort_mode_label(self, mode: SortMode | None = None) -> str:
        target = mode or self.sort_mode
        labels: dict[SortMode, str] = {
            "chronological": "Chronological",
            "description_identical": "Description: Identical",
            "description_similar": "Description: Similar",
            "description_unique": "Description: Unique First",
        }
        return labels[target]

    def _scope_label(self) -> str:
        return "BATCH" if self.update_scope == "batch" else "SINGLE"

    def _batch_target_label(self) -> str:
        return "SELECTED" if self.batch_target_mode == "selected" else "GROUP"

    def _effective_batch_target_mode(self) -> BatchTargetMode:
        # If user has an explicit selection set, use it as the active target.
        if self.selected_batch_keys:
            return "selected"
        return self.batch_target_mode

    def _effective_batch_target_label(self) -> str:
        mode = self._effective_batch_target_mode()
        return "SELECTED" if mode == "selected" else "GROUP"

    def _sort_mode_help_text(self) -> str:
        help_text: dict[SortMode, str] = {
            "chronological": "Grouping: per-transaction (time order)",
            "description_identical": "Grouping: exact normalized description",
            "description_similar": "Grouping: heuristic similar descriptions",
            "description_unique": "Grouping: unique descriptions first, then repeats",
        }
        return help_text[self.sort_mode]

    def _queue_sort_tuple(self, item: QueueItem) -> tuple:
        if self.sort_mode == "description_identical":
            return (
                item.description_exact_key,
                item.date,
                item.transaction_id,
                item.kind,
            )
        if self.sort_mode == "description_similar":
            return (
                item.description_similar_key,
                item.description_exact_key,
                item.date,
                item.transaction_id,
                item.kind,
            )
        if self.sort_mode == "description_unique":
            return (
                0 if item.description_exact_count == 1 else 1,
                item.description_exact_key,
                item.date,
                item.transaction_id,
                item.kind,
            )
        return (
            item.date,
            item.transaction_id,
            item.kind,
        )

    def _sort_queue_items(self, *, preserve_selected_key: bool) -> None:
        selected_key: str | None = None
        if preserve_selected_key:
            current = self._current_item()
            selected_key = current.key if current is not None else None

        self.queue_items.sort(key=self._queue_sort_tuple)
        self._refresh_filtered_indices(selected_key=selected_key)

    def _batch_group_key_for_item(self, item: QueueItem) -> str:
        if self.sort_mode == "description_identical":
            return f"exact:{item.description_exact_key}"
        if self.sort_mode == "description_similar":
            return f"similar:{item.description_similar_key}"
        if self.sort_mode == "description_unique":
            if item.description_exact_count == 1:
                return f"unique:{item.key}"
            return f"dup:{item.description_exact_key}"
        return f"single:{item.key}"

    def _current_batch_items(
        self,
        *,
        pending_only: bool,
        base_only: bool,
    ) -> list[QueueItem]:
        current = self._current_item()
        if current is None:
            return []

        group_key = self._batch_group_key_for_item(current)
        batch_items: list[QueueItem] = []
        for item in self.queue_items:
            if self._batch_group_key_for_item(item) != group_key:
                continue
            if base_only and item.kind != "base":
                continue
            if pending_only and self.status_by_key.get(item.key) != STATUS_PENDING:
                continue
            batch_items.append(item)
        return batch_items

    def _selected_batch_items(
        self,
        *,
        pending_only: bool,
        base_only: bool,
    ) -> list[QueueItem]:
        selected: list[QueueItem] = []
        for item in self.queue_items:
            if item.key not in self.selected_batch_keys:
                continue
            if base_only and item.kind != "base":
                continue
            if pending_only and self.status_by_key.get(item.key) != STATUS_PENDING:
                continue
            selected.append(item)
        return selected

    def _active_batch_items(
        self,
        *,
        pending_only: bool,
        base_only: bool,
    ) -> list[QueueItem]:
        if self._effective_batch_target_mode() == "selected":
            return self._selected_batch_items(
                pending_only=pending_only,
                base_only=base_only,
            )
        return self._current_batch_items(
            pending_only=pending_only,
            base_only=base_only,
        )

    def _toggle_select_current(self) -> None:
        item = self._current_item()
        if item is None:
            return
        if item.key in self.selected_batch_keys:
            self.selected_batch_keys.remove(item.key)
            self.message = f"Unselected {item.key} from batch set"
            return
        self.selected_batch_keys.add(item.key)
        self.message = f"Selected {item.key} for batch set"

    def _select_all_visible_pending_base(self) -> None:
        added = 0
        for idx in self.filtered_indices:
            item = self.queue_items[idx]
            if item.kind != "base":
                continue
            if self.status_by_key.get(item.key) != STATUS_PENDING:
                continue
            if item.key in self.selected_batch_keys:
                continue
            self.selected_batch_keys.add(item.key)
            added += 1
        self.message = f"Selected {added} visible pending base transactions"

    def _clear_selected_batch(self) -> None:
        count = len(self.selected_batch_keys)
        self.selected_batch_keys.clear()
        self.message = f"Cleared selected batch set ({count})"

    def _toggle_batch_target_mode(self) -> None:
        self.batch_target_mode = "selected" if self.batch_target_mode == "group" else "group"
        self.message = f"Batch target preference -> {self._batch_target_label()} (press 'B' to toggle)"

    def _sync_queue_effective_description_for_base_keys(self, keys: set[str]) -> None:
        if not keys:
            return
        for queue_item in self.queue_items:
            if queue_item.key not in keys:
                continue
            if queue_item.kind != "base":
                continue
            base = self.base_drafts.get(queue_item.key)
            if base is None:
                continue
            queue_item.effective_description = base.custom_description or queue_item.description

    def _recompute_queue_description_keys(self) -> None:
        counts_by_exact: dict[str, int] = {}
        for item in self.queue_items:
            source_description = item.effective_description or item.description
            if item.kind == "base":
                base = self.base_drafts.get(item.key)
                if base is not None:
                    source_description = base.custom_description or item.description
            item.description_exact_key = _normalize_description_key(source_description)
            item.description_similar_key = _description_similarity_key(source_description)
            counts_by_exact[item.description_exact_key] = counts_by_exact.get(item.description_exact_key, 0) + 1

        for item in self.queue_items:
            item.description_exact_count = counts_by_exact.get(item.description_exact_key, 1)

    def _refresh_queue_sort_after_description_edit(self) -> None:
        self._recompute_queue_description_keys()
        self._sort_queue_items(preserve_selected_key=True)

    def _propagate_base_field_to_active_batch(
        self,
        *,
        apply_fn,
    ) -> tuple[int, int]:
        if self.update_scope != "batch":
            return (0, 0)

        targets = self._active_batch_items(
            pending_only=True,
            base_only=True,
        )
        if not targets:
            return (0, 0)

        updated = 0
        failed = 0
        for target in targets:
            try:
                self._ensure_draft_loaded(target)
            except Exception:
                failed += 1
                continue
            base = self.base_drafts.get(target.key)
            if base is None:
                failed += 1
                continue
            apply_fn(base)
            updated += 1
        return (updated, failed)

    # ---------- Rendering ----------

    def _init_colors(self) -> None:
        if not curses.has_colors():
            return
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_WHITE, -1)   # default
        curses.init_pair(2, curses.COLOR_GREEN, -1)   # applied
        curses.init_pair(3, curses.COLOR_CYAN, -1)    # skipped
        curses.init_pair(4, curses.COLOR_RED, -1)     # blocked / outflow
        curses.init_pair(5, curses.COLOR_YELLOW, -1)  # pending / warning
        curses.init_pair(6, curses.COLOR_BLUE, -1)    # titles
        curses.init_pair(7, curses.COLOR_MAGENTA, -1) # labels

    def _status_attr(self, status: ItemStatus, selected: bool) -> int:
        if status == STATUS_APPLIED:
            attr = curses.color_pair(2)
        elif status == STATUS_SKIPPED:
            attr = curses.color_pair(3)
        elif status == STATUS_BLOCKED:
            attr = curses.color_pair(4)
        else:
            attr = curses.color_pair(5)
        if selected:
            attr |= curses.A_REVERSE | curses.A_BOLD
        return attr

    def _amount_attr(self, amount: Decimal) -> int:
        return curses.color_pair(2) if amount > 0 else curses.color_pair(4)

    def _draw(self, stdscr: curses.window) -> None:
        stdscr.erase()
        h, w = stdscr.getmaxyx()

        hint_lines = self._footer_hint_lines(w)
        footer_rows = len(hint_lines) + 1

        if h < 24 or w < 110 or h <= footer_rows + 8:
            stdscr.addnstr(0, 0, "Resize terminal to at least 110x24.", w - 1)
            stdscr.refresh()
            return

        self._draw_header(stdscr, h, w)

        body_top = 1
        body_height = h - footer_rows - 1
        left_w = max(30, int(w * 0.30))
        right_w = max(36, int(w * 0.32))
        center_w = w - left_w - right_w

        left_win = stdscr.derwin(body_height, left_w, body_top, 0)
        center_win = stdscr.derwin(body_height, center_w, body_top, left_w)
        right_win = stdscr.derwin(body_height, right_w, body_top, left_w + center_w)

        self._draw_queue(left_win)
        self._draw_details(center_win)
        self._draw_editor(right_win)

        self._draw_footer(stdscr, h, w, hint_lines)
        stdscr.refresh()

    def _center_panel_geometry(self, stdscr: curses.window) -> tuple[int, int, int, int]:
        h, w = stdscr.getmaxyx()
        hint_lines = self._footer_hint_lines(w)
        footer_rows = len(hint_lines) + 1
        body_top = 1
        body_height = h - footer_rows - 1
        left_w = max(30, int(w * 0.30))
        right_w = max(36, int(w * 0.32))
        center_w = w - left_w - right_w
        return (body_top, body_height, left_w, center_w)

    def _draw_header(self, stdscr: curses.window, _h: int, w: int) -> None:
        pending = sum(1 for s in self.status_by_key.values() if s == STATUS_PENDING)
        applied = sum(1 for s in self.status_by_key.values() if s == STATUS_APPLIED)
        skipped = sum(1 for s in self.status_by_key.values() if s == STATUS_SKIPPED)
        blocked = sum(1 for s in self.status_by_key.values() if s == STATUS_BLOCKED)
        group_total = len(
            self._current_batch_items(
                pending_only=False,
                base_only=False,
            )
        )
        group_pending = len(
            self._current_batch_items(
                pending_only=True,
                base_only=False,
            )
        )

        mode = "DRY-RUN" if self.mode_dry_run else "APPLY"
        if self.update_scope == "batch":
            selected_total = len(
                self._selected_batch_items(
                    pending_only=False,
                    base_only=False,
                )
            )
            selected_pending = len(
                self._selected_batch_items(
                    pending_only=True,
                    base_only=False,
                )
            )
            if self._effective_batch_target_mode() == "selected":
                auto_note = ""
                if self.batch_target_mode != "selected" and selected_total > 0:
                    auto_note = ",auto"
                scope_text = (
                    f"Scope: {self._scope_label()} "
                    f"| Target: SELECTED{auto_note} ({selected_pending}/{selected_total} pending)"
                )
            else:
                scope_text = (
                    f"Scope: {self._scope_label()} "
                    f"| Target: GROUP ({group_pending}/{group_total} pending)"
                )
        else:
            scope_text = "Scope: SINGLE (current txn only)"
        header = (
            f" Transaction Reconcile TUI [{mode}] "
            f"| Pending {pending} | Applied {applied} | Skipped {skipped} | Blocked {blocked} "
            f"| Sort: {self._sort_mode_label()} "
            f"| {scope_text} "
            f"| Search: {self.search_query or '-'}"
        )
        stdscr.addnstr(0, 0, self._trim(header, w - 1), w - 1, curses.color_pair(6) | curses.A_BOLD)

    def _draw_box_title(self, win: curses.window, title: str) -> None:
        h, w = win.getmaxyx()
        win.box()
        win.addnstr(0, 2, f" {title} ", max(1, w - 4), curses.color_pair(6) | curses.A_BOLD)

    def _draw_queue(self, win: curses.window) -> None:
        self._draw_box_title(win, "Queue")
        h, w = win.getmaxyx()

        current = self._current_item()
        group_total = len(
            self._current_batch_items(
                pending_only=False,
                base_only=False,
            )
        )
        group_pending = len(
            self._current_batch_items(
                pending_only=True,
                base_only=False,
            )
        )
        selected_total = len(
            self._selected_batch_items(
                pending_only=False,
                base_only=False,
            )
        )
        selected_pending = len(
            self._selected_batch_items(
                pending_only=True,
                base_only=False,
            )
        )
        status_line = (
            f"Sort (o): {self._sort_mode_label()} | Scope (b): {self._scope_label()} "
            f"| Target pref (B): {self._batch_target_label()} | Active: {self._effective_batch_target_label()}"
        )
        win.addnstr(1, 2, self._trim(status_line, w - 4), w - 4, curses.A_BOLD)

        group_hint = self._sort_mode_help_text()
        if self.update_scope == "batch":
            if self._effective_batch_target_mode() == "selected":
                group_hint += f" | Apply target: {selected_pending}/{selected_total} pending selected"
            else:
                group_hint += f" | Apply target: {group_pending}/{group_total} pending in group"
        else:
            group_hint += " | Apply target: selected transaction only"
        if self.sort_mode != "chronological":
            group_hint += " | '>' marks group start"
        group_hint += " | [x] selected"
        win.addnstr(2, 2, self._trim(group_hint, w - 4), w - 4, curses.A_DIM)

        if not self.filtered_indices:
            win.addnstr(4, 2, "No queue items", w - 4)
            return

        list_start_row = 3
        visible_height = max(1, h - list_start_row - 1)
        start = 0
        if self.selected_filtered_pos >= visible_height:
            start = self.selected_filtered_pos - visible_height + 1
        end = min(len(self.filtered_indices), start + visible_height)
        current_group_key = (
            self._batch_group_key_for_item(current)
            if current is not None
            else ""
        )
        previous_group_key: str | None = None

        for row_offset, filtered_pos in enumerate(range(start, end)):
            row = list_start_row + row_offset
            idx = self.filtered_indices[filtered_pos]
            item = self.queue_items[idx]
            status = self.status_by_key[item.key]
            selected = filtered_pos == self.selected_filtered_pos
            group_key = self._batch_group_key_for_item(item)
            group_marker = " "
            if self.sort_mode != "chronological" and group_key != previous_group_key:
                group_marker = ">"
            previous_group_key = group_key
            status_chr = {
                STATUS_PENDING: "P",
                STATUS_APPLIED: "A",
                STATUS_SKIPPED: "S",
                STATUS_BLOCKED: "B",
            }[status]
            kind_chr = "S" if item.kind == "split" else "T"
            selected_mark = "x" if item.key in self.selected_batch_keys else " "
            amount_text = self._format_amount(item.amount)
            desc = item.effective_description if item.effective_description else item.description
            if item.kind == "split":
                desc = f"{desc} ({item.uncategorized_split_count} uncategorized lines)"
            line = f"{group_marker}[{selected_mark}][{status_chr}] {kind_chr} {item.date} {amount_text} {desc}"
            attr = self._status_attr(status, selected)
            if self.update_scope == "batch" and group_key == current_group_key:
                attr |= curses.A_BOLD
            win.addnstr(
                row,
                1,
                self._trim(line, w - 2),
                w - 2,
                attr,
            )

    def _draw_details(self, win: curses.window) -> None:
        self._draw_box_title(win, "Form")
        h, w = win.getmaxyx()
        item = self._current_item()
        if item is None:
            win.addnstr(2, 2, "No transaction selected", w - 4)
            return

        try:
            self._ensure_draft_loaded(item)
        except Exception as exc:
            win.addnstr(2, 2, self._trim(f"Failed to load item: {exc}", w - 4), w - 4, curses.color_pair(4))
            return

        split_mode = self.split_mode_by_key.get(item.key, item.kind == "split")
        focus_fields = self._focus_fields(item.key)
        focus_idx = self.focus_idx_by_key.get(item.key, 0)
        focus_name = focus_fields[focus_idx]

        y = 1
        win.addnstr(y, 2, self._trim(f"ID: {item.transaction_id}    Kind: {item.kind}", w - 4), w - 4)
        y += 1
        win.addnstr(y, 2, self._trim(f"Date: {item.date}    Account: {item.account}", w - 4), w - 4)
        y += 1
        win.addnstr(y, 2, "Amount: ", w - 4)
        win.addnstr(y, 10, self._format_amount(item.amount), w - 12, self._amount_attr(item.amount) | curses.A_BOLD)
        y += 1
        win.addnstr(y, 2, self._trim(f"Description: {item.description}", w - 4), w - 4)
        y += 1
        win.addnstr(y, 2, self._trim(f"Effective: {item.effective_description}", w - 4), w - 4)
        y += 1
        if self.update_scope == "batch":
            selected_pending_base = len(self._selected_batch_items(pending_only=True, base_only=True))
            selected_pending_split = len(
                self._selected_batch_items(
                    pending_only=True,
                    base_only=False,
                )
            ) - selected_pending_base
            group_pending_base = len(self._current_batch_items(pending_only=True, base_only=True))
            if self._effective_batch_target_mode() == "selected":
                target_line = (
                    f"Apply Target: SELECTED pending base={selected_pending_base} "
                    f"split(ineligible)={selected_pending_split}"
                )
            else:
                target_line = f"Apply Target: GROUP pending base={group_pending_base}"
        else:
            target_line = "Apply Target: SINGLE selected transaction"
        win.addnstr(y, 2, self._trim(target_line, w - 4), w - 4, curses.color_pair(7) | curses.A_BOLD)
        y += 2

        draft = self.base_drafts.get(item.key)
        original = self.base_originals.get(item.key)
        if draft is None or original is None:
            win.addnstr(y, 2, "Base form unavailable", w - 4, curses.color_pair(4))
            return

        table_top = y
        table_bottom = min(h - 3, table_top + 8)
        if table_bottom - table_top < 6:
            win.addnstr(y, 2, "Resize taller to render edit form", w - 4, curses.A_DIM)
            return

        curses.textpad.rectangle(win, table_top, 2, table_bottom, w - 3)
        row_y = table_top + 1
        win.addnstr(row_y, 4, self._trim("Field              | Value", w - 10), w - 10, curses.color_pair(6) | curses.A_BOLD)
        row_y += 1

        rows: list[tuple[str, str, str, bool]] = [
            (
                "category",
                "Category",
                draft.category_label or "Uncategorized",
                draft.category_id != original.category_id,
            ),
            (
                "tags",
                "Tags",
                ", ".join(draft.tags) if draft.tags else "-",
                sorted(draft.tags) != sorted(original.tags),
            ),
            (
                "notes",
                "Notes",
                draft.notes or "-",
                (draft.notes or None) != (original.notes or None),
            ),
            (
                "description",
                "Custom Desc",
                draft.custom_description or "-",
                (draft.custom_description or None) != (original.custom_description or None),
            ),
        ]

        for field_name, label, value, changed in rows:
            if row_y >= table_bottom:
                break
            highlight = not split_mode and focus_name == field_name
            attr = 0
            if changed:
                attr |= curses.color_pair(5) | curses.A_BOLD
            if highlight:
                attr |= curses.A_REVERSE | curses.A_BOLD
            marker = ">" if highlight else " "
            line = f"{marker} {label:<17} | {value}"
            win.addnstr(row_y, 3, self._trim(line, w - 6), w - 6, attr)
            row_y += 1

        if row_y < table_bottom:
            if split_mode:
                hint = "Split mode ON: right panel edits split lines. Center form remains base overlays."
            else:
                hint = "TAB cycle field | Enter edit | c/t/n/d shortcuts | a apply current | A apply batch"
            win.addnstr(row_y, 3, self._trim(hint, w - 6), w - 6, curses.A_DIM)

    def _draw_editor(self, win: curses.window) -> None:
        self._draw_box_title(win, "Split")
        h, w = win.getmaxyx()
        item = self._current_item()
        if item is None:
            return

        split_mode = self.split_mode_by_key.get(item.key, item.kind == "split")
        focus_fields = self._focus_fields(item.key)
        focus_idx = self.focus_idx_by_key.get(item.key, 0)
        focus_name = focus_fields[focus_idx]

        y = 1
        win.addnstr(y, 2, self._trim(f"Split Editor: {'ON' if split_mode else 'OFF'}", w - 4), w - 4, curses.A_BOLD)
        y += 1
        win.addnstr(y, 2, self._trim(f"Focused Field: {focus_name}", w - 4), w - 4, curses.color_pair(7) | curses.A_BOLD)
        y += 1
        win.addnstr(
            y,
            2,
            self._trim("p toggle | h/l line | A add | X delete | [ ] reorder | C/T/N apply-all", w - 4),
            w - 4,
            curses.A_DIM,
        )
        y += 2

        if not split_mode:
            win.addnstr(y, 2, "Right panel reserved for split workflow.", w - 4, curses.A_BOLD)
            y += 1
            win.addnstr(y, 2, "Press p to open split editor for selected transaction.", w - 4, curses.A_DIM)
            y += 1
            win.addnstr(y, 2, "Center panel form handles category/tags/notes/custom description.", w - 4, curses.A_DIM)
            return

        split_draft = self.split_drafts.get(item.key)
        original = self.split_originals.get(item.key)
        if split_draft is None or original is None:
            win.addnstr(y, 2, "Split draft unavailable", w - 4, curses.color_pair(4))
            return

        sel_idx = self.split_line_idx_by_key.get(item.key, 0)
        if split_draft.lines:
            sel_idx = max(0, min(sel_idx, len(split_draft.lines) - 1))
            self.split_line_idx_by_key[item.key] = sel_idx
            current_line = split_draft.lines[sel_idx]
            win.addnstr(y, 2, self._trim(f"Selected idx={current_line.idx}", w - 4), w - 4, curses.A_BOLD)
            y += 1

            detail_rows = [
                ("category", "Category", current_line.category_label or "Uncategorized"),
                ("tags", "Tags", ", ".join(current_line.tags) if current_line.tags else "-"),
                ("note", "Note", current_line.note or "-"),
                ("description", "Description", current_line.description or "-"),
                ("amount", "Amount", self._format_amount(current_line.amount)),
            ]
            for field_id, label, value in detail_rows:
                if y >= h - 8:
                    break
                attr = 0
                if focus_name == field_id:
                    attr |= curses.A_REVERSE | curses.A_BOLD
                line_text = f"{label:<11} | {value}"
                win.addnstr(y, 2, self._trim(line_text, w - 4), w - 4, attr)
                y += 1

        y += 1
        if y < h - 4:
            win.addnstr(y, 2, "Lines", w - 4, curses.color_pair(6) | curses.A_BOLD)
            y += 1
        list_top = y
        for i, line in enumerate(split_draft.lines):
            if y >= h - 3:
                break
            pointer = ">" if i == sel_idx else " "
            cat = line.category_label or "Uncategorized"
            line_text = f"{pointer}{line.idx:>2} {self._format_amount(line.amount):>10} {self._trim(cat, 14):<14} {self._trim(line.description or '-', 18)}"
            attr = curses.A_REVERSE if i == sel_idx else 0
            win.addnstr(y, 2, self._trim(line_text, w - 4), w - 4, attr)
            y += 1

        errors = self._validate_split_draft(split_draft)
        changes = self._split_change_count(split_draft, original)
        summary_y = max(list_top, h - 3)
        win.addnstr(summary_y, 2, self._trim(f"Staged Changes: {changes}", w - 4), w - 4)
        if errors:
            win.addnstr(h - 2, 2, self._trim(f"Validation: {errors[0]}", w - 4), w - 4, curses.color_pair(5) | curses.A_BOLD)

    def _draw_footer(
        self,
        stdscr: curses.window,
        h: int,
        w: int,
        hint_lines: list[str],
    ) -> None:
        start_row = h - (len(hint_lines) + 1)
        for idx, line in enumerate(hint_lines):
            stdscr.addnstr(start_row + idx, 0, self._trim(line, w - 1), w - 1, curses.A_DIM)
        stdscr.addnstr(h - 1, 0, self._trim(f"{self.message}", w - 1), w - 1, curses.color_pair(5) | curses.A_BOLD)

    # ---------- Input ----------

    def _focus_fields(self, item_key: str) -> list[str]:
        split_mode = self.split_mode_by_key.get(item_key, False)
        if split_mode:
            return ["category", "tags", "note", "description", "amount"]
        return ["category", "tags", "notes", "description"]

    def _cycle_focus(self, item_key: str) -> None:
        fields = self._focus_fields(item_key)
        current = self.focus_idx_by_key.get(item_key, 0)
        self.focus_idx_by_key[item_key] = (current + 1) % len(fields)

    def _edit_focused_field(self, stdscr: curses.window) -> None:
        item = self._current_item()
        if item is None:
            return
        fields = self._focus_fields(item.key)
        focus_idx = self.focus_idx_by_key.get(item.key, 0)
        field_name = fields[focus_idx]

        if field_name == "category":
            self._edit_category(stdscr)
        elif field_name in {"tags", "note", "notes", "description", "amount"}:
            if field_name == "tags":
                self._edit_tags(stdscr)
            elif field_name == "note" or field_name == "notes":
                self._edit_note(stdscr)
            elif field_name == "description":
                self._edit_description(stdscr)
            elif field_name == "amount":
                self._edit_amount(stdscr)

    def _edit_category(self, stdscr: curses.window) -> None:
        item = self._current_item()
        if item is None:
            return
        self._ensure_draft_loaded(item)

        chosen = self._pick_category(stdscr)
        if chosen is None:
            self.message = "Category selection canceled"
            return

        split_mode = self.split_mode_by_key.get(item.key, item.kind == "split")
        if split_mode:
            split = self.split_drafts.get(item.key)
            if split is None or not split.lines:
                self.message = "Split draft unavailable"
                return
            sel_idx = self.split_line_idx_by_key.get(item.key, 0)
            sel_idx = max(0, min(sel_idx, len(split.lines) - 1))
            split.lines[sel_idx].category_id = chosen.id
            split.lines[sel_idx].category_label = chosen.label
            self.message = f"Line {split.lines[sel_idx].idx} category -> {chosen.label}"
        else:
            base = self.base_drafts.get(item.key)
            if base is None:
                self.message = "Base draft unavailable"
                return
            base.category_id = chosen.id
            base.category_label = chosen.label
            updated, failed = self._propagate_base_field_to_active_batch(
                apply_fn=lambda target_base: (
                    setattr(target_base, "category_id", chosen.id),
                    setattr(target_base, "category_label", chosen.label),
                ),
            )
            if updated > 0:
                self.message = (
                    f"Category staged for {updated} pending base txns via {self._batch_target_label()} target"
                )
                if failed > 0:
                    self.message += f" (load failures={failed})"
            else:
                self.message = f"Category -> {chosen.label}"

    def _edit_tags(self, stdscr: curses.window) -> None:
        item = self._current_item()
        if item is None:
            return
        self._ensure_draft_loaded(item)

        split_mode = self.split_mode_by_key.get(item.key, item.kind == "split")
        current = ""
        if split_mode:
            split = self.split_drafts.get(item.key)
            if split is None or not split.lines:
                self.message = "Split draft unavailable"
                return
            line = split.lines[self.split_line_idx_by_key.get(item.key, 0)]
            current = ", ".join(line.tags)
        else:
            base = self.base_drafts.get(item.key)
            if base is None:
                self.message = "Base draft unavailable"
                return
            current = ", ".join(base.tags)

        entered = self._prompt_text(
            stdscr,
            title="Tags (comma-separated, blank clears)",
            initial=current,
        )
        if entered is None:
            self.message = "Tag edit canceled"
            return

        try:
            tags = self._parse_tag_input(entered)
        except ValueError as exc:
            self.message = f"Invalid tags: {exc}"
            return

        if split_mode:
            split = self.split_drafts[item.key]
            line = split.lines[self.split_line_idx_by_key.get(item.key, 0)]
            line.tags = tags
            self.message = f"Line {line.idx} tags updated"
        else:
            base = self.base_drafts[item.key]
            base.tags = tags
            updated, failed = self._propagate_base_field_to_active_batch(
                apply_fn=lambda target_base: setattr(target_base, "tags", list(tags)),
            )
            if updated > 0:
                self.message = (
                    f"Tags staged for {updated} pending base txns via {self._batch_target_label()} target"
                )
                if failed > 0:
                    self.message += f" (load failures={failed})"
            else:
                self.message = "Tags updated"

    def _edit_note(self, stdscr: curses.window) -> None:
        item = self._current_item()
        if item is None:
            return
        self._ensure_draft_loaded(item)

        split_mode = self.split_mode_by_key.get(item.key, item.kind == "split")
        current = ""
        if split_mode:
            split = self.split_drafts.get(item.key)
            if split is None or not split.lines:
                self.message = "Split draft unavailable"
                return
            line = split.lines[self.split_line_idx_by_key.get(item.key, 0)]
            current = line.note or ""
        else:
            base = self.base_drafts.get(item.key)
            if base is None:
                self.message = "Base draft unavailable"
                return
            current = base.notes or ""

        entered = self._prompt_text(
            stdscr,
            title="Note (blank clears)",
            initial=current,
        )
        if entered is None:
            self.message = "Note edit canceled"
            return

        normalized = entered.strip() or None
        if split_mode:
            split = self.split_drafts[item.key]
            line = split.lines[self.split_line_idx_by_key.get(item.key, 0)]
            line.note = normalized
            self.message = f"Line {line.idx} note updated"
        else:
            base = self.base_drafts[item.key]
            base.notes = normalized
            updated, failed = self._propagate_base_field_to_active_batch(
                apply_fn=lambda target_base: setattr(target_base, "notes", normalized),
            )
            if updated > 0:
                self.message = (
                    f"Notes staged for {updated} pending base txns via {self._batch_target_label()} target"
                )
                if failed > 0:
                    self.message += f" (load failures={failed})"
            else:
                self.message = "Notes updated"

    def _edit_description(self, stdscr: curses.window) -> None:
        item = self._current_item()
        if item is None:
            return
        self._ensure_draft_loaded(item)

        split_mode = self.split_mode_by_key.get(item.key, item.kind == "split")
        current = ""
        if split_mode:
            split = self.split_drafts.get(item.key)
            if split is None or not split.lines:
                self.message = "Split draft unavailable"
                return
            line = split.lines[self.split_line_idx_by_key.get(item.key, 0)]
            current = line.description or ""
        else:
            base = self.base_drafts.get(item.key)
            if base is None:
                self.message = "Base draft unavailable"
                return
            current = base.custom_description or ""

        entered = self._prompt_text(
            stdscr,
            title="Custom Description (blank clears)",
            initial=current,
        )
        if entered is None:
            self.message = "Description edit canceled"
            return

        normalized = entered.strip() or None
        if split_mode:
            split = self.split_drafts[item.key]
            line = split.lines[self.split_line_idx_by_key.get(item.key, 0)]
            line.description = normalized
            self.message = f"Line {line.idx} description updated"
        else:
            base = self.base_drafts[item.key]
            base.custom_description = normalized
            touched_keys: set[str] = {item.key}
            updated, failed = self._propagate_base_field_to_active_batch(
                apply_fn=lambda target_base: setattr(target_base, "custom_description", normalized),
            )
            if updated > 0:
                for target in self._active_batch_items(pending_only=True, base_only=True):
                    touched_keys.add(target.key)
            self._sync_queue_effective_description_for_base_keys(touched_keys)
            self._refresh_queue_sort_after_description_edit()
            if updated > 0:
                self.message = (
                    f"Custom description staged for {updated} pending base txns via {self._batch_target_label()} target"
                )
                if failed > 0:
                    self.message += f" (load failures={failed})"
            else:
                self.message = "Custom description updated"

    def _edit_amount(self, stdscr: curses.window) -> None:
        item = self._current_item()
        if item is None:
            return
        split_mode = self.split_mode_by_key.get(item.key, item.kind == "split")
        if not split_mode:
            self.message = "Amount editing is only available in split editor"
            return

        self._ensure_draft_loaded(item)
        split = self.split_drafts.get(item.key)
        if split is None or not split.lines:
            self.message = "Split draft unavailable"
            return

        line = split.lines[self.split_line_idx_by_key.get(item.key, 0)]
        entered = self._prompt_text(
            stdscr,
            title="Split Amount",
            initial=f"{line.amount}",
        )
        if entered is None:
            self.message = "Amount edit canceled"
            return

        try:
            amount = self._quantize_cent(Decimal(entered.strip()))
        except (InvalidOperation, ValueError):
            self.message = "Invalid amount"
            return

        line.amount = amount
        self.message = f"Line {line.idx} amount updated"

    def _toggle_split_mode(self) -> None:
        item = self._current_item()
        if item is None:
            return

        current = self.split_mode_by_key.get(item.key, item.kind == "split")
        if item.kind == "base" and not current:
            try:
                self._ensure_split_mode_for_base(item)
            except Exception as exc:
                self.message = f"Cannot open split editor: {exc}"
                return

        self.split_mode_by_key[item.key] = not current
        self.message = f"Split editor {'ON' if not current else 'OFF'}"

    def _move_queue(self, delta: int) -> None:
        if not self.filtered_indices:
            return
        self.selected_filtered_pos = max(
            0,
            min(len(self.filtered_indices) - 1, self.selected_filtered_pos + delta),
        )

    def _move_split_line(self, delta: int) -> None:
        item = self._current_item()
        if item is None:
            return
        split_mode = self.split_mode_by_key.get(item.key, item.kind == "split")
        if not split_mode:
            return
        split = self.split_drafts.get(item.key)
        if split is None or not split.lines:
            return

        current = self.split_line_idx_by_key.get(item.key, 0)
        current = max(0, min(len(split.lines) - 1, current + delta))
        self.split_line_idx_by_key[item.key] = current

    def _add_split_line(self, stdscr: curses.window) -> None:
        item = self._current_item()
        if item is None:
            return
        split_mode = self.split_mode_by_key.get(item.key, item.kind == "split")
        if not split_mode:
            self.message = "Enable split editor first (p)"
            return

        self._ensure_draft_loaded(item)
        split = self.split_drafts.get(item.key)
        if split is None:
            self.message = "Split draft unavailable"
            return

        amount_text = self._prompt_text(
            stdscr,
            title="New Split Amount",
            initial="",
        )
        if amount_text is None:
            self.message = "Add split canceled"
            return
        desc_text = self._prompt_text(
            stdscr,
            title="New Split Description",
            initial="",
        )
        if desc_text is None:
            self.message = "Add split canceled"
            return

        try:
            amount = self._quantize_cent(Decimal(amount_text.strip()))
        except (InvalidOperation, ValueError):
            self.message = "Invalid split amount"
            return

        split.lines.append(
            SplitLineDraft(
                split_id=None,
                idx=len(split.lines) + 1,
                amount=amount,
                description=desc_text.strip() or None,
                category_id=None,
                category_label=None,
                tags=[],
                note=None,
            )
        )
        self._renumber_split_lines(split.lines)
        self.split_line_idx_by_key[item.key] = len(split.lines) - 1
        self.message = "Split line added"

    def _delete_split_line(self, stdscr: curses.window) -> None:
        item = self._current_item()
        if item is None:
            return
        split_mode = self.split_mode_by_key.get(item.key, item.kind == "split")
        if not split_mode:
            self.message = "Enable split editor first (p)"
            return

        split = self.split_drafts.get(item.key)
        if split is None or not split.lines:
            self.message = "Split draft unavailable"
            return

        sel_idx = self.split_line_idx_by_key.get(item.key, 0)
        sel_idx = max(0, min(sel_idx, len(split.lines) - 1))
        line = split.lines[sel_idx]
        confirm = self._prompt_text(
            stdscr,
            title=f"Delete line idx={line.idx}? type YES",
            initial="",
        )
        if confirm != "YES":
            self.message = "Delete canceled"
            return

        del split.lines[sel_idx]
        if not split.lines:
            split.lines.append(
                SplitLineDraft(
                    split_id=None,
                    idx=1,
                    amount=split.parent_amount,
                    description=split.parent_description,
                    category_id=None,
                    category_label=None,
                    tags=[],
                    note=None,
                )
            )
        self._renumber_split_lines(split.lines)
        self.split_line_idx_by_key[item.key] = max(0, min(sel_idx, len(split.lines) - 1))
        self.message = "Split line deleted"

    def _reorder_split_line(self, direction: int) -> None:
        item = self._current_item()
        if item is None:
            return
        split_mode = self.split_mode_by_key.get(item.key, item.kind == "split")
        if not split_mode:
            return

        split = self.split_drafts.get(item.key)
        if split is None or len(split.lines) < 2:
            return

        current = self.split_line_idx_by_key.get(item.key, 0)
        target = current + direction
        if target < 0 or target >= len(split.lines):
            return

        split.lines[current], split.lines[target] = split.lines[target], split.lines[current]
        self._renumber_split_lines(split.lines)
        self.split_line_idx_by_key[item.key] = target
        self.message = "Split line reordered"

    def _apply_selected_line_to_all(self, field_name: str) -> None:
        item = self._current_item()
        if item is None:
            return
        split_mode = self.split_mode_by_key.get(item.key, item.kind == "split")
        if not split_mode:
            return

        split = self.split_drafts.get(item.key)
        if split is None or not split.lines:
            return

        sel_idx = self.split_line_idx_by_key.get(item.key, 0)
        sel_idx = max(0, min(sel_idx, len(split.lines) - 1))
        selected_line = split.lines[sel_idx]

        for line in split.lines:
            if field_name == "category":
                line.category_id = selected_line.category_id
                line.category_label = selected_line.category_label
            elif field_name == "tags":
                line.tags = list(selected_line.tags)
            elif field_name == "note":
                line.note = selected_line.note

        self.message = f"Applied {field_name} from line {selected_line.idx} to all lines"

    def _toggle_mode(self) -> None:
        self.mode_dry_run = not self.mode_dry_run
        self.message = f"Mode switched to {'DRY-RUN' if self.mode_dry_run else 'APPLY'}"

    def _toggle_sort_mode(self) -> None:
        idx = self.sort_modes.index(self.sort_mode)
        next_idx = (idx + 1) % len(self.sort_modes)
        self.sort_mode = self.sort_modes[next_idx]
        self._sort_queue_items(preserve_selected_key=True)
        self.message = f"Sort mode -> {self._sort_mode_label()} (press 'o' to cycle)"

    def _toggle_update_scope(self) -> None:
        self.update_scope = "batch" if self.update_scope == "single" else "single"
        self.message = f"Update scope -> {self._scope_label()} (press 'b' to toggle)"

    def _search_queue(self, stdscr: curses.window) -> None:
        current = self._current_item()
        selected_key = current.key if current is not None else None
        entered = self._prompt_text(
            stdscr,
            title="Search queue (blank clears)",
            initial=self.search_query,
        )
        if entered is None:
            self.message = "Search canceled"
            return

        self.search_query = entered.strip().lower()
        self._refresh_filtered_indices(selected_key=selected_key)
        self.message = f"Search applied ({len(self.filtered_indices)} matches)"

    def _refresh_filtered_indices(self, *, selected_key: str | None = None) -> None:
        if selected_key is None:
            current = self._current_item()
            selected_key = current.key if current is not None else None

        self.filtered_indices = []
        query = self.search_query
        for idx, item in enumerate(self.queue_items):
            if not query:
                self.filtered_indices.append(idx)
                continue

            haystack = " ".join(
                [
                    item.key,
                    item.date,
                    item.account,
                    item.description,
                    item.effective_description,
                    f"{item.amount}",
                ]
            ).lower()
            if query in haystack:
                self.filtered_indices.append(idx)

        if not self.filtered_indices:
            self.selected_filtered_pos = 0
            return

        if selected_key is not None:
            for pos, filtered_idx in enumerate(self.filtered_indices):
                if self.queue_items[filtered_idx].key == selected_key:
                    self.selected_filtered_pos = pos
                    return

        self.selected_filtered_pos = max(0, min(self.selected_filtered_pos, len(self.filtered_indices) - 1))

    def _skip_current(self) -> None:
        item = self._current_item()
        if item is None:
            return

        self.status_by_key[item.key] = STATUS_SKIPPED
        self.message = "Item skipped"
        self._record_action(
            item=item,
            action="skip",
            result=STATUS_SKIPPED,
            message="skipped by user",
        )
        self._move_next_pending()

    def _move_next_pending(self) -> None:
        if not self.filtered_indices:
            return

        start = self.selected_filtered_pos + 1
        for pos in range(start, len(self.filtered_indices)):
            item = self.queue_items[self.filtered_indices[pos]]
            if self.status_by_key[item.key] == STATUS_PENDING:
                self.selected_filtered_pos = pos
                return

    def _apply_current(self) -> None:
        item = self._current_item()
        if item is None:
            return

        self._ensure_draft_loaded(item)
        split_mode = self.split_mode_by_key.get(item.key, item.kind == "split")

        if self.update_scope == "batch":
            if split_mode or item.kind != "base":
                self.message = "Batch apply supports base transactions only; switch to SINGLE for split items"
                return

            template = self.base_drafts.get(item.key)
            if template is None:
                self.status_by_key[item.key] = STATUS_BLOCKED
                self.message = "Batch template unavailable"
                return

            target_scope = self._effective_batch_target_label().lower()
            batch_targets = self._active_batch_items(
                pending_only=True,
                base_only=False,
            )
            target_base = [target for target in batch_targets if target.kind == "base"]
            target_split = [target for target in batch_targets if target.kind == "split"]

            if not target_base:
                if self._effective_batch_target_mode() == "selected":
                    self.message = "No selected pending base transactions. Use SPACE to select rows."
                else:
                    self.message = "No pending base transactions in this sort group"
                return

            applied_count = 0
            blocked_count = 0
            skipped_count = 0
            for target in target_split:
                self.status_by_key[target.key] = STATUS_BLOCKED
                blocked_count += 1
                self._record_action(
                    item=target,
                    action=f"batch-{target_scope}-apply",
                    result=STATUS_BLOCKED,
                    message="Split item ineligible for batch base apply",
                )

            for target in target_base:
                try:
                    target_original = self._run_async(self._load_base_draft_async(target.transaction_id))
                except Exception as exc:
                    self.status_by_key[target.key] = STATUS_BLOCKED
                    blocked_count += 1
                    self.message = f"Batch load failed for txn {target.transaction_id}: {exc}"
                    self._record_action(
                        item=target,
                        action=f"batch-{target_scope}-apply",
                        result=STATUS_BLOCKED,
                        message=f"Batch load failed: {exc}",
                    )
                    continue

                target_draft = copy.deepcopy(target_original)
                target_draft.category_id = template.category_id
                target_draft.category_label = template.category_label
                target_draft.tags = list(template.tags)
                target_draft.notes = template.notes
                target_draft.custom_description = template.custom_description
                self.base_drafts[target.key] = target_draft
                self.base_originals[target.key] = target_original

                ok, message = self._run_async(
                    self._apply_base_async(
                        item=target,
                        draft=target_draft,
                        original=target_original,
                    )
                )
                if ok:
                    self.status_by_key[target.key] = STATUS_APPLIED
                    applied_count += 1
                    self._record_action(
                        item=target,
                        action=f"batch-{target_scope}-apply",
                        result=STATUS_APPLIED,
                        message=message,
                    )
                    self._reload_item_drafts(target)
                    continue

                if "No staged changes" in message:
                    self.status_by_key[target.key] = STATUS_SKIPPED
                    skipped_count += 1
                    self._record_action(
                        item=target,
                        action=f"batch-{target_scope}-apply",
                        result=STATUS_SKIPPED,
                        message=message,
                    )
                    continue

                self.status_by_key[target.key] = STATUS_BLOCKED
                blocked_count += 1
                self._record_action(
                    item=target,
                    action=f"batch-{target_scope}-apply",
                    result=STATUS_BLOCKED,
                    message=message,
                )

            self.message = (
                f"Batch apply ({target_scope}) complete: "
                f"applied={applied_count}, skipped={skipped_count}, blocked={blocked_count} "
                f"(split_ineligible={len(target_split)})"
            )
            self._move_next_pending()
            return

        if split_mode:
            split_draft = self.split_drafts.get(item.key)
            split_original = self.split_originals.get(item.key)
            if split_draft is None or split_original is None:
                self.status_by_key[item.key] = STATUS_BLOCKED
                self.message = "Split draft unavailable"
                return
            ok, message = self._run_async(
                self._apply_split_async(
                    item=item,
                    draft=split_draft,
                    original=split_original,
                )
            )
        else:
            base_draft = self.base_drafts.get(item.key)
            base_original = self.base_originals.get(item.key)
            if base_draft is None or base_original is None:
                self.status_by_key[item.key] = STATUS_BLOCKED
                self.message = "Base draft unavailable"
                return
            ok, message = self._run_async(
                self._apply_base_async(
                    item=item,
                    draft=base_draft,
                    original=base_original,
                )
            )

        if ok:
            self.status_by_key[item.key] = STATUS_APPLIED
            self.message = message
            self._record_action(
                item=item,
                action="apply",
                result=STATUS_APPLIED,
                message=message,
            )
            self._reload_item_drafts(item)
            self._move_next_pending()
            return

        if "No staged changes" in message:
            self.status_by_key[item.key] = STATUS_SKIPPED
            result = STATUS_SKIPPED
        else:
            self.status_by_key[item.key] = STATUS_BLOCKED
            result = STATUS_BLOCKED
        self.message = message
        self._record_action(
            item=item,
            action="apply",
            result=result,
            message=message,
        )

    def _record_action(
        self,
        *,
        item: QueueItem,
        action: str,
        result: str,
        message: str,
    ) -> None:
        mode = "dry_run" if self.mode_dry_run else "apply"
        split_mode = self.split_mode_by_key.get(item.key, item.kind == "split")

        category_plan = ""
        tags_plan = ""
        notes_plan = ""
        split_line_count = 0

        if split_mode and item.key in self.split_drafts:
            split = self.split_drafts[item.key]
            split_line_count = len(split.lines)
            category_plan = " | ".join(
                f"{line.idx}:{line.category_label or 'Uncategorized'}"
                for line in split.lines
            )
            tags_plan = " | ".join(
                f"{line.idx}:{','.join(line.tags) if line.tags else '-'}"
                for line in split.lines
            )
            notes_plan = " | ".join(
                f"{line.idx}:{line.note or '-'}"
                for line in split.lines
            )
        elif item.key in self.base_drafts:
            base = self.base_drafts[item.key]
            category_plan = base.category_label or "Uncategorized"
            tags_plan = ",".join(base.tags) if base.tags else "-"
            notes_plan = base.notes or "-"

        self.action_logs.append(
            ActionLogEntry(
                run_at_utc=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                item_key=item.key,
                item_kind=item.kind,
                transaction_id=item.transaction_id,
                action=action,
                result=result,
                mode=mode,
                message=message,
                date=item.date,
                amount=f"{item.amount:.2f}",
                effective_description=item.effective_description,
                split_line_count=split_line_count,
                category_plan=category_plan,
                tags_plan=tags_plan,
                notes_plan=notes_plan,
            )
        )

    # ---------- Prompts ----------

    def _prompt_text(
        self,
        stdscr: curses.window,
        *,
        title: str,
        initial: str,
    ) -> str | None:
        body_top, body_height, center_x, center_w = self._center_panel_geometry(stdscr)
        box_w = max(40, min(center_w - 6, max(52, len(title) + 12)))
        box_h = 8
        # Anchor the editor below the top transaction summary and field-cycling region.
        start_y = body_top + 9
        max_start = body_top + max(1, body_height - box_h - 1)
        start_y = min(start_y, max_start)
        start_x = max(center_x + 2, center_x + (center_w - box_w) // 2)
        field_name = title.split("(")[0].strip()
        if not field_name:
            field_name = title

        win = stdscr.derwin(box_h, box_w, start_y, start_x)
        win.bkgd(" ", curses.color_pair(1))
        win.erase()
        for row in range(1, box_h - 1):
            win.addnstr(row, 1, " " * max(0, box_w - 2), max(0, box_w - 2))
        win.attron(curses.color_pair(6) | curses.A_BOLD)
        win.box()
        win.attroff(curses.color_pair(6) | curses.A_BOLD)
        win.addnstr(
            0,
            2,
            self._trim(f" Edit Input ", box_w - 4),
            box_w - 4,
            curses.color_pair(6) | curses.A_BOLD,
        )
        win.addnstr(1, 2, self._trim(f"FIELD: {field_name}", box_w - 4), box_w - 4, curses.color_pair(7) | curses.A_BOLD)
        win.addnstr(
            2,
            2,
            self._trim("Enter saves | ESC cancels", box_w - 4),
            box_w - 4,
            curses.A_DIM,
        )
        win.addnstr(3, 2, self._trim(f"Current: {initial or '-'}", box_w - 4), box_w - 4, curses.A_DIM)
        win.addnstr(
            4,
            2,
            self._trim(f"INPUT ({field_name})", box_w - 4),
            box_w - 4,
            curses.color_pair(7) | curses.A_BOLD,
        )
        win.attron(curses.color_pair(7) | curses.A_BOLD)
        curses.textpad.rectangle(win, 5, 2, 7, box_w - 3)
        win.attroff(curses.color_pair(7) | curses.A_BOLD)

        input_w = max(1, box_w - 6)
        input_win = win.derwin(1, input_w, 6, 3)
        input_win.erase()
        input_win.bkgd(" ", curses.color_pair(1) | curses.A_BOLD)
        win.addnstr(7, 2, "Keys: Enter=Save  Esc=Cancel", box_w - 4, curses.A_DIM)
        win.refresh()
        input_win.refresh()

        result = self._textbox_single_line(input_win, initial=initial)
        win.erase()
        stdscr.touchwin()
        stdscr.refresh()
        return result

    def _textbox_single_line(self, input_win: curses.window, *, initial: str) -> str | None:
        text: list[str] = list(initial)
        cursor = len(text)
        width = max(1, input_win.getmaxyx()[1] - 1)
        scroll = max(0, cursor - width + 1)

        def _render() -> None:
            nonlocal scroll
            if cursor < scroll:
                scroll = cursor
            elif cursor > scroll + width:
                scroll = cursor - width
            visible = "".join(text)[scroll : scroll + width]
            input_win.erase()
            padded = visible.ljust(width)
            input_win.addnstr(0, 0, padded, width, curses.color_pair(7) | curses.A_BOLD)
            cursor_x = max(0, min(width - 1, cursor - scroll))
            if cursor == len(text):
                caret_char = "_"
            else:
                caret_char = padded[cursor_x]
            input_win.addnstr(
                0,
                cursor_x,
                caret_char,
                1,
                curses.color_pair(7) | curses.A_BOLD | curses.A_REVERSE,
            )
            input_win.move(0, cursor_x)
            input_win.refresh()

        curses.curs_set(1)
        try:
            while True:
                _render()
                ch = input_win.getch()
                if ch in (10, 13, curses.KEY_ENTER):
                    return "".join(text).strip()
                if ch == 27:
                    return None
                if ch in (curses.KEY_BACKSPACE, 127, 8):
                    if cursor > 0:
                        del text[cursor - 1]
                        cursor -= 1
                    continue
                if ch == curses.KEY_DC:
                    if cursor < len(text):
                        del text[cursor]
                    continue
                if ch == curses.KEY_LEFT:
                    cursor = max(0, cursor - 1)
                    continue
                if ch == curses.KEY_RIGHT:
                    cursor = min(len(text), cursor + 1)
                    continue
                if ch == curses.KEY_HOME:
                    cursor = 0
                    continue
                if ch == curses.KEY_END:
                    cursor = len(text)
                    continue
                if 32 <= ch <= 126:
                    text.insert(cursor, chr(ch))
                    cursor += 1
        finally:
            curses.curs_set(0)

    def _pick_category(self, stdscr: curses.window) -> CategoryOption | None:
        query = ""
        selected_idx = 0
        auto_select = True

        while True:
            filtered = [
                option
                for option in self.categories
                if not query
                or query in option.label.lower()
                or query in option.category_name.lower()
            ]
            if filtered:
                if auto_select and query:
                    suggested_idx = self._suggest_category_index(query, filtered)
                    if suggested_idx is not None:
                        selected_idx = suggested_idx
                selected_idx = max(0, min(selected_idx, len(filtered) - 1))
            else:
                selected_idx = 0

            suggestion = filtered[selected_idx] if filtered else None
            h, w = stdscr.getmaxyx()
            box_w = min(100, w - 6)
            box_h = min(20, h - 4)
            start_y = max(1, (h - box_h) // 2)
            start_x = max(2, (w - box_w) // 2)

            win = stdscr.derwin(box_h, box_w, start_y, start_x)
            win.erase()
            win.box()
            win.addnstr(0, 2, " Category Picker ", box_w - 4, curses.color_pair(6) | curses.A_BOLD)
            win.addnstr(
                1,
                2,
                "Type to filter, TAB autocomplete, arrows move, Enter selects, ESC cancels",
                box_w - 4,
                curses.A_DIM,
            )
            win.addnstr(2, 2, self._trim(f"Filter: {query or '-'}", box_w - 4), box_w - 4, curses.color_pair(7) | curses.A_BOLD)
            win.addnstr(
                3,
                2,
                self._trim(
                    f"Autocomplete: {(suggestion.label if suggestion is not None else '-')}",
                    box_w - 4,
                ),
                box_w - 4,
                curses.A_DIM,
            )

            max_rows = box_h - 6
            for row in range(max_rows):
                idx = row
                if idx >= len(filtered):
                    break
                option = filtered[idx]
                attr = curses.A_REVERSE if idx == selected_idx else 0
                win.addnstr(5 + row, 2, self._trim(option.label, box_w - 4), box_w - 4, attr)

            stdscr.refresh()
            ch = stdscr.getch()

            if ch in (27,):
                return None
            if ch in (10, 13, curses.KEY_ENTER):
                if not filtered:
                    continue
                return filtered[selected_idx]
            if ch in (9, curses.KEY_RIGHT):
                if suggestion is None:
                    continue
                query = suggestion.category_name.lower()
                auto_select = True
                continue
            if ch == curses.KEY_UP:
                if filtered:
                    selected_idx = max(0, selected_idx - 1)
                    auto_select = False
                continue
            if ch == curses.KEY_DOWN:
                if filtered:
                    selected_idx = min(len(filtered) - 1, selected_idx + 1)
                    auto_select = False
                continue
            if ch in (curses.KEY_BACKSPACE, 127, 8):
                query = query[:-1]
                auto_select = True
                continue
            if 32 <= ch <= 126:
                query += chr(ch).lower()
                auto_select = True
                continue

    # ---------- Helpers ----------

    def _trim(self, text: str, max_width: int) -> str:
        if max_width <= 0:
            return ""
        if len(text) <= max_width:
            return text
        if max_width <= 3:
            return text[:max_width]
        return text[: max_width - 3] + "..."

    def _format_amount(self, amount: Decimal) -> str:
        quantized = self._quantize_cent(amount)
        sign = "-" if quantized < 0 else ""
        absolute = abs(quantized)
        return f"{sign}${absolute:,.2f}"

    def _footer_hint_lines(self, width: int) -> list[str]:
        hints = (
            "j/k queue | h/l line | tab field | enter edit | o sort (chrono/identical/similar/unique) | "
            "b scope (single/batch) | B target (group/selected) | space select | * select-visible | - clear-selected | "
            "c category | t tags | n note | d desc | m amount | p split | "
            "A apply-batch (or add split line in split editor) | X delete | [ ] reorder | C/T/N apply-all split field | "
            "a apply-current | s skip | u/esc reset | / search | M mode | q quit"
        )
        wrapped = textwrap.wrap(
            hints,
            width=max(20, width - 1),
            break_long_words=False,
            break_on_hyphens=False,
        )
        return wrapped or [self._trim(hints, width - 1)]

    def _suggest_category_index(
        self,
        query: str,
        options: list[CategoryOption],
    ) -> int | None:
        q = query.strip().lower()
        if not q or not options:
            return 0 if options else None

        def rank(option: CategoryOption) -> tuple[int, int, str]:
            name = option.category_name.lower()
            label = option.label.lower()
            if name == q:
                return (0, len(name), label)
            if name.startswith(q):
                return (1, len(name), label)
            if label.startswith(q):
                return (2, len(label), label)
            if q in name:
                return (3, name.index(q), label)
            if q in label:
                return (4, label.index(q), label)
            return (5, len(label), label)

        best_idx = min(range(len(options)), key=lambda idx: rank(options[idx]))
        return int(best_idx)

    def _quantize_cent(self, amount: Decimal) -> Decimal:
        return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def _parse_tag_input(self, raw: str) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()
        for token in raw.split(","):
            value = normalize_tag_name(token)
            if not value:
                continue
            if "," in value:
                raise ValueError("tag values cannot contain commas")
            if value in seen:
                continue
            seen.add(value)
            normalized.append(value)
        return normalized

    def _renumber_split_lines(self, lines: list[SplitLineDraft]) -> None:
        for idx, line in enumerate(lines, start=1):
            line.idx = idx

    def _category_label(self, category_id: int | None) -> str | None:
        if category_id is None:
            return None
        category = self.categories_by_id.get(int(category_id))
        if category is None:
            return None
        return category.label

    def _base_change_count(self, draft: BaseDraft, original: BaseDraft) -> int:
        count = 0
        if draft.category_id != original.category_id:
            count += 1
        if sorted(draft.tags) != sorted(original.tags):
            count += 1
        if (draft.notes or None) != (original.notes or None):
            count += 1
        if (draft.custom_description or None) != (original.custom_description or None):
            count += 1
        return count

    def _split_signature(self, draft: SplitDraft) -> list[tuple]:
        return [
            (
                line.idx,
                self._quantize_cent(line.amount),
                line.description or None,
                line.category_id,
                tuple(sorted(line.tags)),
                line.note or None,
            )
            for line in draft.lines
        ]

    def _split_change_count(self, draft: SplitDraft, original: SplitDraft) -> int:
        current = self._split_signature(draft)
        baseline = self._split_signature(original)
        if current == baseline:
            return 0
        return sum(1 for left, right in zip(current, baseline) if left != right) + abs(len(current) - len(baseline))

    def _validate_split_draft(self, draft: SplitDraft) -> list[str]:
        errors: list[str] = []

        if len(draft.lines) < 2:
            errors.append("final splits require at least 2 lines")

        parent_amount = self._quantize_cent(draft.parent_amount)
        if parent_amount == Decimal("0.00"):
            errors.append("parent transaction amount cannot be 0.00")

        running_sum = Decimal("0.00")
        for line in draft.lines:
            amount = self._quantize_cent(line.amount)
            if amount == Decimal("0.00"):
                errors.append(f"split idx {line.idx}: amount cannot be 0.00")
            if parent_amount > 0 and amount <= 0:
                errors.append(f"split idx {line.idx}: amount sign must match parent")
            if parent_amount < 0 and amount >= 0:
                errors.append(f"split idx {line.idx}: amount sign must match parent")
            running_sum += amount

        running_sum = self._quantize_cent(running_sum)
        if running_sum != parent_amount:
            errors.append(
                f"sum(split.amount) must equal parent exactly ({self._format_amount(running_sum)} vs {self._format_amount(parent_amount)})"
            )

        return errors

    # ---------- Report ----------

    def _write_report(self) -> Path | None:
        if not self.action_logs:
            return None

        self.report_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        report_path = self.report_dir / f"txn_reconcile_run_{timestamp}.csv"

        with report_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=[
                    "run_at_utc",
                    "item_key",
                    "item_kind",
                    "transaction_id",
                    "action",
                    "result",
                    "mode",
                    "message",
                    "date",
                    "amount",
                    "effective_description",
                    "split_line_count",
                    "category_plan",
                    "tags_plan",
                    "notes_plan",
                ],
            )
            writer.writeheader()
            for entry in self.action_logs:
                writer.writerow(
                    {
                        "run_at_utc": entry.run_at_utc,
                        "item_key": entry.item_key,
                        "item_kind": entry.item_kind,
                        "transaction_id": entry.transaction_id,
                        "action": entry.action,
                        "result": entry.result,
                        "mode": entry.mode,
                        "message": entry.message,
                        "date": entry.date,
                        "amount": entry.amount,
                        "effective_description": entry.effective_description,
                        "split_line_count": entry.split_line_count,
                        "category_plan": entry.category_plan,
                        "tags_plan": entry.tags_plan,
                        "notes_plan": entry.notes_plan,
                    }
                )

        self.report_path = report_path
        return report_path

    # ---------- Main loop ----------

    def run(self, stdscr: curses.window) -> Path | None:
        stdscr.keypad(True)
        curses.curs_set(0)
        self._init_colors()

        while True:
            self._draw(stdscr)
            ch = stdscr.getch()

            if ch in (ord("q"), ord("Q")):
                break
            if ch in (ord("j"), curses.KEY_DOWN):
                self._move_queue(1)
                continue
            if ch in (ord("k"), curses.KEY_UP):
                self._move_queue(-1)
                continue
            if ch in (ord("h"),):
                self._move_split_line(-1)
                continue
            if ch in (ord("l"),):
                self._move_split_line(1)
                continue
            if ch == 9:  # TAB
                item = self._current_item()
                if item is not None:
                    self._cycle_focus(item.key)
                continue
            if ch in (10, 13, curses.KEY_ENTER):
                self._edit_focused_field(stdscr)
                continue
            if ch == 27:  # ESC
                self._reset_current_draft()
                continue
            if ch == ord("u"):
                self._reset_current_draft()
                continue
            if ch == ord("/"):
                self._search_queue(stdscr)
                continue
            if ch == ord("o"):
                self._toggle_sort_mode()
                continue
            if ch == ord("b"):
                self._toggle_update_scope()
                continue
            if ch == ord("B"):
                self._toggle_batch_target_mode()
                continue
            if ch == ord(" "):
                self._toggle_select_current()
                continue
            if ch == ord("*"):
                self._select_all_visible_pending_base()
                continue
            if ch == ord("-"):
                self._clear_selected_batch()
                continue
            if ch == ord("p"):
                self._toggle_split_mode()
                continue
            if ch == ord("c"):
                self._edit_category(stdscr)
                continue
            if ch == ord("t"):
                self._edit_tags(stdscr)
                continue
            if ch == ord("n"):
                self._edit_note(stdscr)
                continue
            if ch == ord("d"):
                self._edit_description(stdscr)
                continue
            if ch == ord("m"):
                self._edit_amount(stdscr)
                continue
            if ch == ord("a"):
                self._apply_current()
                continue
            if ch == ord("s"):
                self._skip_current()
                continue
            if ch == ord("A"):
                item = self._current_item()
                if (
                    item is not None
                    and self.update_scope == "batch"
                    and not self.split_mode_by_key.get(item.key, item.kind == "split")
                ):
                    self._apply_current()
                else:
                    self._add_split_line(stdscr)
                continue
            if ch == ord("X"):
                self._delete_split_line(stdscr)
                continue
            if ch == ord("["):
                self._reorder_split_line(-1)
                continue
            if ch == ord("]"):
                self._reorder_split_line(1)
                continue
            if ch == ord("C"):
                self._apply_selected_line_to_all("category")
                continue
            if ch == ord("T"):
                self._apply_selected_line_to_all("tags")
                continue
            if ch == ord("N"):
                self._apply_selected_line_to_all("note")
                continue
            if ch == ord("M"):
                self._toggle_mode()
                continue

        return self._write_report()


def _normalize_description_key(text: str) -> str:
    lowered = text.lower()
    scrubbed = _DESC_NON_ALNUM_RE.sub(" ", lowered)
    collapsed = _DESC_SPACE_RE.sub(" ", scrubbed).strip()
    return collapsed


def _description_similarity_key(text: str) -> str:
    normalized = _normalize_description_key(text)
    if not normalized:
        return ""

    tokens = [
        token
        for token in normalized.split()
        if token and token not in _DESC_STOPWORDS and not token.isdigit()
    ]
    if not tokens:
        tokens = normalized.split()
    return " ".join(tokens[:3])


async def ensure_schema_ready() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await apply_schema_bootstrap(engine)


async def load_category_options() -> list[CategoryOption]:
    async with SessionLocal() as session:
        rows = (
            await session.execute(
                select(
                    Category.id,
                    Group.name,
                    Category.name,
                    Category.is_system,
                    Category.is_locked,
                )
                .join(Group, Group.id == Category.group_id)
                .order_by(Group.name.asc(), Category.sort_order.asc(), Category.name.asc())
            )
        ).all()

    options: list[CategoryOption] = []
    for category_id, group_name, category_name, is_system, is_locked in rows:
        cid = int(category_id)
        if cid in PROTECTED_CATEGORY_IDS:
            continue
        if bool(is_system) or bool(is_locked):
            continue
        options.append(
            CategoryOption(
                id=cid,
                group_name=str(group_name),
                category_name=str(category_name),
            )
        )
    return options


async def load_uncategorized_queue(limit: int) -> list[QueueItem]:
    async with SessionLocal() as session:
        rows = await list_transactions(
            session,
            filters=TransactionListFilters(
                category_id=1,
                splits_mode="effective",
                include_transfers=True,
                sort_by="date",
                sort_dir="asc",
                limit=limit,
                offset=0,
            ),
        )

    by_key: dict[str, QueueItem] = {}
    for row in rows:
        row_amount = Decimal(str(row["amount"]))
        effective_type = str(row["effective_type"])
        if effective_type == "split":
            parent_id = int(row["parent_transaction_id"])
            key = f"split:{parent_id}"
            if key not in by_key:
                by_key[key] = QueueItem(
                    key=key,
                    kind="split",
                    transaction_id=parent_id,
                    parent_transaction_id=parent_id,
                    date=str(row["date"]),
                    account=str(row["account"]),
                    description=str(row["description"]),
                    effective_description=str(row["effective_description"]),
                    amount=Decimal("0.00"),
                    uncategorized_split_count=0,
                )
            queue_item = by_key[key]
            queue_item.amount += row_amount
            queue_item.uncategorized_split_count += 1
        else:
            txn_id = int(row["id"])
            key = f"base:{txn_id}"
            if key in by_key:
                continue
            by_key[key] = QueueItem(
                key=key,
                kind="base",
                transaction_id=txn_id,
                parent_transaction_id=None,
                date=str(row["date"]),
                account=str(row["account"]),
                description=str(row["description"]),
                effective_description=str(row["effective_description"]),
                amount=row_amount,
                uncategorized_split_count=0,
            )

    queue = list(by_key.values())
    counts_by_exact: dict[str, int] = {}
    for item in queue:
        source_description = item.effective_description or item.description
        item.description_exact_key = _normalize_description_key(source_description)
        item.description_similar_key = _description_similarity_key(source_description)
        counts_by_exact[item.description_exact_key] = counts_by_exact.get(item.description_exact_key, 0) + 1

    for item in queue:
        item.description_exact_count = counts_by_exact.get(item.description_exact_key, 1)

    return queue


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="TUI reconciler for uncategorized transactions")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview actions without writing changes",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=5000,
        help="Maximum uncategorized effective rows to load (default: 5000)",
    )
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=BACKEND_ROOT / "imports" / "reports",
        help="Directory for run report CSV",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    asyncio.run(ensure_schema_ready())
    categories = asyncio.run(load_category_options())
    queue_items = asyncio.run(load_uncategorized_queue(limit=args.limit))

    if not queue_items:
        print("No uncategorized transactions found. Nothing to reconcile.")
        return
    if not categories:
        print("No assignable categories found. Check taxonomy configuration.")
        return

    app = ReconcileTUI(
        queue_items=queue_items,
        categories=categories,
        dry_run=args.dry_run,
        report_dir=args.report_dir,
    )

    report_path = curses.wrapper(app.run)

    print(f"run complete: items={len(queue_items)}")
    if report_path is not None:
        print(f"report: {report_path}")


if __name__ == "__main__":
    main()
