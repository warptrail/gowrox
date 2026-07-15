from __future__ import annotations

import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path


FEED_REQUIRED_HEADERS = [
    "order_id",
    "receipt_date",
    "vendor_token",
    "currency",
    "match_amount",
    "match_amount_signed",
    "final_charge",
    "card_total",
    "store_credit_total",
    "payment_method",
    "line_index",
    "item_description",
    "basis_line_amount",
    "allocated_match_amount",
    "allocated_match_amount_signed",
    "allocation_method",
    "rounding_delta_cents",
    "order_line_count",
    "source_file",
    "source_row",
]


@dataclass(frozen=True)
class FeedLine:
    line_index: int
    item_description: str
    basis_line_amount: Decimal
    allocated_match_amount_signed: Decimal
    source_file: str
    source_row: int


@dataclass(frozen=True)
class ReconcileOrder:
    order_id: str
    receipt_date: str
    vendor_token: str
    currency: str
    match_amount_signed: Decimal
    card_total: Decimal | None
    store_credit_total: Decimal | None
    payment_method: str | None
    lines: list[FeedLine]


def _parse_decimal(raw: str, *, field_name: str, row_num: int) -> Decimal:
    cleaned = (raw or "").strip().replace(",", "").replace("$", "")
    if cleaned == "":
        raise ValueError(f"row {row_num}: missing required {field_name}")
    try:
        return Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"row {row_num}: invalid {field_name} value '{raw}'") from exc


def _parse_optional_decimal(raw: str) -> Decimal | None:
    cleaned = (raw or "").strip().replace(",", "").replace("$", "")
    if cleaned == "":
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"invalid optional decimal value '{raw}'") from exc


def load_reconcile_feed(
    csv_path: Path,
    *,
    only_order_ids: set[str] | None = None,
) -> list[ReconcileOrder]:
    with csv_path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        actual_headers = reader.fieldnames
        if actual_headers != FEED_REQUIRED_HEADERS:
            raise ValueError(
                f"{csv_path.name}: invalid CSV headers. "
                f"Expected (exact order): {FEED_REQUIRED_HEADERS}; Actual: {actual_headers}"
            )

        by_order: dict[str, dict] = {}
        for row_num, row in enumerate(reader, start=2):
            order_id = (row["order_id"] or "").strip()
            if not order_id:
                raise ValueError(f"row {row_num}: order_id is blank")
            if only_order_ids is not None and order_id not in only_order_ids:
                continue

            line_index_raw = (row["line_index"] or "").strip()
            if line_index_raw == "":
                raise ValueError(f"row {row_num}: line_index is blank")
            try:
                line_index = int(line_index_raw)
            except ValueError as exc:
                raise ValueError(
                    f"row {row_num}: line_index must be integer, got '{row['line_index']}'"
                ) from exc
            if line_index < 1:
                raise ValueError(f"row {row_num}: line_index must be >= 1")

            line = FeedLine(
                line_index=line_index,
                item_description=(row["item_description"] or "").strip(),
                basis_line_amount=_parse_decimal(
                    row["basis_line_amount"], field_name="basis_line_amount", row_num=row_num
                ),
                allocated_match_amount_signed=_parse_decimal(
                    row["allocated_match_amount_signed"],
                    field_name="allocated_match_amount_signed",
                    row_num=row_num,
                ),
                source_file=(row["source_file"] or "").strip(),
                source_row=int((row["source_row"] or "0").strip()),
            )

            current = by_order.get(order_id)
            if current is None:
                by_order[order_id] = {
                    "order_id": order_id,
                    "receipt_date": (row["receipt_date"] or "").strip(),
                    "vendor_token": (row["vendor_token"] or "").strip(),
                    "currency": (row["currency"] or "").strip(),
                    "match_amount_signed": _parse_decimal(
                        row["match_amount_signed"], field_name="match_amount_signed", row_num=row_num
                    ),
                    "card_total": _parse_optional_decimal(row["card_total"]),
                    "store_credit_total": _parse_optional_decimal(row["store_credit_total"]),
                    "payment_method": (row["payment_method"] or "").strip() or None,
                    "lines": [line],
                }
            else:
                if current["receipt_date"] != (row["receipt_date"] or "").strip():
                    raise ValueError(f"row {row_num}: inconsistent receipt_date for order_id={order_id}")
                if current["vendor_token"] != (row["vendor_token"] or "").strip():
                    raise ValueError(f"row {row_num}: inconsistent vendor_token for order_id={order_id}")
                if current["currency"] != (row["currency"] or "").strip():
                    raise ValueError(f"row {row_num}: inconsistent currency for order_id={order_id}")
                if current["match_amount_signed"] != _parse_decimal(
                    row["match_amount_signed"], field_name="match_amount_signed", row_num=row_num
                ):
                    raise ValueError(
                        f"row {row_num}: inconsistent match_amount_signed for order_id={order_id}"
                    )
                current["lines"].append(line)

        orders: list[ReconcileOrder] = []
        for payload in by_order.values():
            lines: list[FeedLine] = sorted(payload["lines"], key=lambda item: item.line_index)
            seen_indices: set[int] = set()
            for line in lines:
                if line.line_index in seen_indices:
                    raise ValueError(
                        f"duplicate line_index={line.line_index} for order_id={payload['order_id']}"
                    )
                seen_indices.add(line.line_index)

            line_sum = sum((line.allocated_match_amount_signed for line in lines), Decimal("0"))
            if line_sum != payload["match_amount_signed"]:
                raise ValueError(
                    f"order_id={payload['order_id']}: "
                    f"sum(allocated_match_amount_signed)={line_sum} "
                    f"!= match_amount_signed={payload['match_amount_signed']}"
                )

            orders.append(
                ReconcileOrder(
                    order_id=payload["order_id"],
                    receipt_date=payload["receipt_date"],
                    vendor_token=payload["vendor_token"],
                    currency=payload["currency"],
                    match_amount_signed=payload["match_amount_signed"],
                    card_total=payload["card_total"],
                    store_credit_total=payload["store_credit_total"],
                    payment_method=payload["payment_method"],
                    lines=lines,
                )
            )

    orders.sort(key=lambda order: (order.receipt_date, order.order_id))
    return orders

