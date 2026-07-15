from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_FLOOR, ROUND_HALF_UP
from pathlib import Path


CENT = Decimal("0.01")


@dataclass(frozen=True)
class OrderRow:
    order_id: str
    receipt_date: str
    vendor_token: str
    currency: str
    match_amount: Decimal
    final_charge: Decimal
    card_total: Decimal | None
    store_credit_total: Decimal | None
    payment_method: str | None
    source_file: str
    source_row: int


@dataclass(frozen=True)
class SplitLineRow:
    order_id: str
    line_index: int
    product_name: str
    line_amount: Decimal
    vendor_token: str | None
    receipt_date: str | None
    currency: str | None
    source_file: str
    source_row: int


@dataclass(frozen=True)
class LineItemRow:
    order_id: str
    product_name: str
    product_type: str | None
    developer: str | None
    line_amount: Decimal
    source_file: str
    source_row: int


ORDER_REQUIRED_COLUMNS = {
    "receipt_date",
    "order_id",
    "currency",
    "final_charge",
    "match_amount",
    "vendor_token",
    "card_total",
    "store_credit_total",
    "payment_method",
}

SPLIT_REQUIRED_COLUMNS = {
    "order_id",
    "line_index",
    "product_name",
    "line_amount",
    "vendor_token",
    "receipt_date",
    "currency",
}

LINE_ITEM_REQUIRED_COLUMNS = {
    "order_id",
    "product_name",
    "line_amount",
    "product_type",
    "developer",
}

OUT_ORDERS_HEADERS = [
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
    "source_file",
    "source_row",
]

OUT_ITEMS_HEADERS = [
    "order_id",
    "line_index",
    "item_description",
    "product_type",
    "developer",
    "currency",
    "line_amount",
    "receipt_date",
    "vendor_token",
    "source_file",
    "source_row",
]

OUT_ALLOC_HEADERS = [
    "order_id",
    "line_index",
    "item_description",
    "basis_line_amount",
    "allocated_match_amount",
    "allocated_match_amount_signed",
    "allocation_method",
    "rounding_delta_cents",
]

OUT_FEED_HEADERS = [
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


def _parse_decimal_required(raw: str, *, field_name: str, row_num: int) -> Decimal:
    value = (raw or "").strip().replace(",", "").replace("$", "")
    if value == "":
        raise ValueError(f"row {row_num}: missing required {field_name}")
    try:
        parsed = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"row {row_num}: invalid decimal for {field_name}: '{raw}'") from exc
    return parsed.quantize(CENT, rounding=ROUND_HALF_UP)


def _parse_decimal_optional(raw: str) -> Decimal | None:
    value = (raw or "").strip().replace(",", "").replace("$", "")
    if value == "":
        return None
    try:
        return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise ValueError(f"invalid optional decimal: '{raw}'") from exc


def _ensure_required_headers(headers: list[str] | None, required: set[str], *, file_name: str) -> None:
    actual = set(headers or [])
    missing = sorted(required - actual)
    if missing:
        raise ValueError(f"{file_name}: missing required columns: {missing}")


def _to_money_str(value: Decimal | None) -> str:
    if value is None:
        return ""
    return f"{value.quantize(CENT, rounding=ROUND_HALF_UP):.2f}"


def _to_cents(value: Decimal) -> int:
    return int((value.quantize(CENT, rounding=ROUND_HALF_UP) * 100))


def _from_cents(value: int) -> Decimal:
    return (Decimal(value) / Decimal(100)).quantize(CENT, rounding=ROUND_HALF_UP)


def load_orders(path: Path) -> list[OrderRow]:
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        _ensure_required_headers(reader.fieldnames, ORDER_REQUIRED_COLUMNS, file_name=path.name)

        rows: list[OrderRow] = []
        seen_order_ids: set[str] = set()
        for row_num, row in enumerate(reader, start=2):
            order_id = (row.get("order_id") or "").strip()
            if not order_id:
                raise ValueError(f"{path.name}: row {row_num} missing order_id")
            if order_id in seen_order_ids:
                raise ValueError(f"{path.name}: duplicate order_id '{order_id}' at row {row_num}")
            seen_order_ids.add(order_id)

            receipt_date = (row.get("receipt_date") or "").strip()
            currency = (row.get("currency") or "").strip()
            if not receipt_date:
                raise ValueError(f"{path.name}: row {row_num} missing receipt_date")
            if not currency:
                raise ValueError(f"{path.name}: row {row_num} missing currency")

            match_amount = _parse_decimal_required(
                row.get("match_amount", ""),
                field_name="match_amount",
                row_num=row_num,
            )
            final_charge = _parse_decimal_required(
                row.get("final_charge", ""),
                field_name="final_charge",
                row_num=row_num,
            )
            if match_amount <= Decimal("0.00"):
                raise ValueError(f"{path.name}: row {row_num} match_amount must be > 0")
            if final_charge <= Decimal("0.00"):
                raise ValueError(f"{path.name}: row {row_num} final_charge must be > 0")

            vendor_token = (row.get("vendor_token") or "").strip() or "APPLE.COM/BILL"
            card_total = _parse_decimal_optional(row.get("card_total", ""))
            store_credit_total = _parse_decimal_optional(row.get("store_credit_total", ""))
            payment_method = (row.get("payment_method") or "").strip() or None

            rows.append(
                OrderRow(
                    order_id=order_id,
                    receipt_date=receipt_date,
                    vendor_token=vendor_token,
                    currency=currency,
                    match_amount=match_amount,
                    final_charge=final_charge,
                    card_total=card_total,
                    store_credit_total=store_credit_total,
                    payment_method=payment_method,
                    source_file=path.name,
                    source_row=row_num,
                )
            )
    return rows


def load_split_lines(path: Path) -> dict[str, list[SplitLineRow]]:
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        _ensure_required_headers(reader.fieldnames, SPLIT_REQUIRED_COLUMNS, file_name=path.name)

        by_order: dict[str, list[SplitLineRow]] = {}
        for row_num, row in enumerate(reader, start=2):
            order_id = (row.get("order_id") or "").strip()
            if not order_id:
                raise ValueError(f"{path.name}: row {row_num} missing order_id")

            line_index_raw = (row.get("line_index") or "").strip()
            if line_index_raw == "":
                raise ValueError(f"{path.name}: row {row_num} missing line_index")
            try:
                line_index = int(line_index_raw)
            except ValueError as exc:
                raise ValueError(
                    f"{path.name}: row {row_num} invalid line_index '{line_index_raw}'"
                ) from exc
            if line_index < 1:
                raise ValueError(f"{path.name}: row {row_num} line_index must be >= 1")

            product_name = (row.get("product_name") or "").strip()
            line_amount = _parse_decimal_required(
                row.get("line_amount", ""),
                field_name="line_amount",
                row_num=row_num,
            )
            if line_amount <= Decimal("0.00"):
                raise ValueError(f"{path.name}: row {row_num} line_amount must be > 0")

            by_order.setdefault(order_id, []).append(
                SplitLineRow(
                    order_id=order_id,
                    line_index=line_index,
                    product_name=product_name,
                    line_amount=line_amount,
                    vendor_token=(row.get("vendor_token") or "").strip() or None,
                    receipt_date=(row.get("receipt_date") or "").strip() or None,
                    currency=(row.get("currency") or "").strip() or None,
                    source_file=path.name,
                    source_row=row_num,
                )
            )

    for order_id, rows in by_order.items():
        rows.sort(key=lambda x: (x.line_index, x.source_row))
        seen: set[int] = set()
        for row in rows:
            if row.line_index in seen:
                raise ValueError(
                    f"{path.name}: duplicate line_index={row.line_index} for order_id={order_id}"
                )
            seen.add(row.line_index)
    return by_order


def load_line_items(path: Path) -> dict[str, list[LineItemRow]]:
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        _ensure_required_headers(reader.fieldnames, LINE_ITEM_REQUIRED_COLUMNS, file_name=path.name)

        by_order: dict[str, list[LineItemRow]] = {}
        for row_num, row in enumerate(reader, start=2):
            order_id = (row.get("order_id") or "").strip()
            if not order_id:
                raise ValueError(f"{path.name}: row {row_num} missing order_id")

            product_name = (row.get("product_name") or "").strip()
            line_amount = _parse_decimal_required(
                row.get("line_amount", ""),
                field_name="line_amount",
                row_num=row_num,
            )
            if line_amount <= Decimal("0.00"):
                raise ValueError(f"{path.name}: row {row_num} line_amount must be > 0")

            by_order.setdefault(order_id, []).append(
                LineItemRow(
                    order_id=order_id,
                    product_name=product_name,
                    product_type=(row.get("product_type") or "").strip() or None,
                    developer=(row.get("developer") or "").strip() or None,
                    line_amount=line_amount,
                    source_file=path.name,
                    source_row=row_num,
                )
            )

    for order_id, rows in by_order.items():
        rows.sort(key=lambda x: x.source_row)
    return by_order


def allocate_cents_largest_remainder(
    *,
    total_cents: int,
    basis_amounts: list[Decimal],
    line_indices: list[int],
) -> tuple[list[int], list[int]]:
    if total_cents <= 0:
        raise ValueError("total_cents must be > 0")
    if len(basis_amounts) != len(line_indices):
        raise ValueError("basis_amounts and line_indices size mismatch")

    total_basis = sum(basis_amounts, Decimal("0.00"))
    if total_basis <= Decimal("0.00"):
        raise ValueError("basis_amounts sum must be > 0")

    raw_allocations: list[Decimal] = [
        (Decimal(total_cents) * basis / total_basis) for basis in basis_amounts
    ]
    floored: list[int] = [
        int(raw.to_integral_value(rounding=ROUND_FLOOR)) for raw in raw_allocations
    ]
    allocated = floored[:]
    remainder_cents = total_cents - sum(floored)

    ranked = sorted(
        range(len(raw_allocations)),
        key=lambda idx: (
            raw_allocations[idx] - Decimal(floored[idx]),
            -line_indices[idx],
        ),
        reverse=True,
    )
    for i in range(remainder_cents):
        allocated[ranked[i]] += 1

    ideal_half_up: list[int] = [
        int(raw.to_integral_value(rounding=ROUND_HALF_UP)) for raw in raw_allocations
    ]
    rounding_delta = [allocated[i] - ideal_half_up[i] for i in range(len(allocated))]
    return allocated, rounding_delta


def build_normalized_outputs(
    *,
    orders: list[OrderRow],
    split_lines_by_order: dict[str, list[SplitLineRow]],
    line_items_by_order: dict[str, list[LineItemRow]],
) -> tuple[
    list[dict[str, str]],
    list[dict[str, str]],
    list[dict[str, str]],
    list[dict[str, str]],
    list[str],
]:
    warnings: list[str] = []

    order_rows_out: list[dict[str, str]] = []
    item_rows_out: list[dict[str, str]] = []
    alloc_rows_out: list[dict[str, str]] = []
    feed_rows_out: list[dict[str, str]] = []

    orders_by_id = {order.order_id: order for order in orders}

    split_only_ids = sorted(set(split_lines_by_order) - set(orders_by_id))
    if split_only_ids:
        raise ValueError(
            "split lines contain order_id values missing from orders: "
            f"{split_only_ids[:10]}"
        )

    line_only_ids = sorted(set(line_items_by_order) - set(orders_by_id))
    if line_only_ids:
        warnings.append(
            "line-items contain order_id values missing from orders "
            f"(first 10): {line_only_ids[:10]}"
        )

    for order in orders:
        order_rows_out.append(
            {
                "order_id": order.order_id,
                "receipt_date": order.receipt_date,
                "vendor_token": order.vendor_token,
                "currency": order.currency,
                "match_amount": _to_money_str(order.match_amount),
                "match_amount_signed": _to_money_str(-order.match_amount),
                "final_charge": _to_money_str(order.final_charge),
                "card_total": _to_money_str(order.card_total),
                "store_credit_total": _to_money_str(order.store_credit_total),
                "payment_method": order.payment_method or "",
                "source_file": order.source_file,
                "source_row": str(order.source_row),
            }
        )

        split_rows = split_lines_by_order.get(order.order_id)
        if not split_rows:
            raise ValueError(f"missing split lines for order_id={order.order_id}")

        enrich_rows = line_items_by_order.get(order.order_id, [])
        can_enrich = len(enrich_rows) == len(split_rows)
        if enrich_rows and not can_enrich:
            warnings.append(
                f"order_id={order.order_id}: line-item count mismatch "
                f"(split_lines={len(split_rows)} vs line_items={len(enrich_rows)}); "
                "product_type/developer omitted for this order"
            )

        current_item_rows: list[dict[str, str]] = []
        for idx, split in enumerate(split_rows):
            enrich = enrich_rows[idx] if can_enrich else None
            receipt_date = split.receipt_date or order.receipt_date
            vendor_token = split.vendor_token or order.vendor_token
            currency = split.currency or order.currency

            if currency != order.currency:
                warnings.append(
                    f"order_id={order.order_id} line_index={split.line_index}: "
                    f"currency mismatch order={order.currency} split={currency}"
                )
            if vendor_token != order.vendor_token:
                warnings.append(
                    f"order_id={order.order_id} line_index={split.line_index}: "
                    f"vendor mismatch order={order.vendor_token} split={vendor_token}"
                )

            item_description = split.product_name
            if not item_description and enrich is not None:
                item_description = enrich.product_name

            current_item_rows.append(
                {
                    "order_id": order.order_id,
                    "line_index": str(split.line_index),
                    "item_description": item_description,
                    "product_type": enrich.product_type if enrich else "",
                    "developer": enrich.developer if enrich else "",
                    "currency": currency,
                    "line_amount": _to_money_str(split.line_amount),
                    "receipt_date": receipt_date,
                    "vendor_token": vendor_token,
                    "source_file": split.source_file,
                    "source_row": str(split.source_row),
                }
            )
        item_rows_out.extend(current_item_rows)

        current_item_rows.sort(key=lambda row: int(row["line_index"]))
        line_indices = [int(row["line_index"]) for row in current_item_rows]
        basis_amounts = [Decimal(row["line_amount"]) for row in current_item_rows]
        match_cents = _to_cents(order.match_amount)

        if len(current_item_rows) == 1:
            allocated_cents = [match_cents]
            rounding_delta = [0]
        else:
            allocated_cents, rounding_delta = allocate_cents_largest_remainder(
                total_cents=match_cents,
                basis_amounts=basis_amounts,
                line_indices=line_indices,
            )

        if sum(allocated_cents) != match_cents:
            raise RuntimeError(f"allocation sum mismatch for order_id={order.order_id}")

        for row, cents, delta in zip(current_item_rows, allocated_cents, rounding_delta):
            allocated = _from_cents(cents)
            alloc_rows_out.append(
                {
                    "order_id": row["order_id"],
                    "line_index": row["line_index"],
                    "item_description": row["item_description"],
                    "basis_line_amount": row["line_amount"],
                    "allocated_match_amount": _to_money_str(allocated),
                    "allocated_match_amount_signed": _to_money_str(-allocated),
                    "allocation_method": "proportional_largest_remainder_v1",
                    "rounding_delta_cents": str(delta),
                }
            )

    order_row_by_id = {row["order_id"]: row for row in order_rows_out}
    line_count_by_order: dict[str, int] = {}
    source_by_order_line: dict[tuple[str, str], tuple[str, str]] = {}
    for item in item_rows_out:
        order_id = item["order_id"]
        line_count_by_order[order_id] = line_count_by_order.get(order_id, 0) + 1
        source_by_order_line[(order_id, item["line_index"])] = (
            item["source_file"],
            item["source_row"],
        )

    for alloc in alloc_rows_out:
        order_id = alloc["order_id"]
        order_row = order_row_by_id[order_id]
        source_file, source_row = source_by_order_line[(order_id, alloc["line_index"])]
        feed_rows_out.append(
            {
                "order_id": order_id,
                "receipt_date": order_row["receipt_date"],
                "vendor_token": order_row["vendor_token"],
                "currency": order_row["currency"],
                "match_amount": order_row["match_amount"],
                "match_amount_signed": order_row["match_amount_signed"],
                "final_charge": order_row["final_charge"],
                "card_total": order_row["card_total"],
                "store_credit_total": order_row["store_credit_total"],
                "payment_method": order_row["payment_method"],
                "line_index": alloc["line_index"],
                "item_description": alloc["item_description"],
                "basis_line_amount": alloc["basis_line_amount"],
                "allocated_match_amount": alloc["allocated_match_amount"],
                "allocated_match_amount_signed": alloc["allocated_match_amount_signed"],
                "allocation_method": alloc["allocation_method"],
                "rounding_delta_cents": alloc["rounding_delta_cents"],
                "order_line_count": str(line_count_by_order[order_id]),
                "source_file": source_file,
                "source_row": source_row,
            }
        )

    feed_rows_out.sort(key=lambda row: (row["order_id"], int(row["line_index"])))

    return order_rows_out, item_rows_out, alloc_rows_out, feed_rows_out, warnings


def write_csv(path: Path, *, headers: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Normalize daimon Apple exports into Gowrox-friendly operational CSVs "
            "(orders for match, line-items, and split allocations)."
        )
    )
    parser.add_argument(
        "--source-dir",
        type=Path,
        default=Path("daimon_engine/exports"),
        help="Directory containing daimon exports (default: daimon_engine/exports).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("backend/imports/apple/normalized"),
        help="Directory for normalized outputs (default: backend/imports/apple/normalized).",
    )
    parser.add_argument(
        "--orders-file",
        default="apple_orders.csv",
        help="Order-level daimon file (default: apple_orders.csv).",
    )
    parser.add_argument(
        "--split-lines-file",
        default="apple_split_lines.csv",
        help="Line-level split file (default: apple_split_lines.csv).",
    )
    parser.add_argument(
        "--line-items-file",
        default="apple_line_items.csv",
        help="Line-level item file for enrichment (default: apple_line_items.csv).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    orders_path = args.source_dir / args.orders_file
    split_lines_path = args.source_dir / args.split_lines_file
    line_items_path = args.source_dir / args.line_items_file

    for path in (orders_path, split_lines_path, line_items_path):
        if not path.exists():
            raise FileNotFoundError(f"required input not found: {path}")

    orders = load_orders(orders_path)
    split_lines_by_order = load_split_lines(split_lines_path)
    line_items_by_order = load_line_items(line_items_path)

    (
        out_orders,
        out_items,
        out_alloc,
        out_feed,
        warnings,
    ) = build_normalized_outputs(
        orders=orders,
        split_lines_by_order=split_lines_by_order,
        line_items_by_order=line_items_by_order,
    )

    out_orders_path = args.output_dir / "apple_orders_match_v1.csv"
    out_items_path = args.output_dir / "apple_order_items_v1.csv"
    out_alloc_path = args.output_dir / "apple_order_split_allocations_v1.csv"
    out_feed_path = args.output_dir / "apple_reconcile_feed_v1.csv"

    write_csv(out_orders_path, headers=OUT_ORDERS_HEADERS, rows=out_orders)
    write_csv(out_items_path, headers=OUT_ITEMS_HEADERS, rows=out_items)
    write_csv(out_alloc_path, headers=OUT_ALLOC_HEADERS, rows=out_alloc)
    write_csv(out_feed_path, headers=OUT_FEED_HEADERS, rows=out_feed)

    orders_count = len(out_orders)
    items_count = len(out_items)
    alloc_count = len(out_alloc)
    feed_count = len(out_feed)
    mixed_split = sum(
        1
        for order in orders
        if order.card_total is not None and order.store_credit_total is not None
    )
    multi_item_orders = len({row["order_id"] for row in out_items if int(row["line_index"]) > 1})
    zero_alloc_rows = sum(1 for row in out_alloc if Decimal(row["allocated_match_amount"]) == Decimal("0.00"))

    print(f"wrote: {out_orders_path} ({orders_count} rows)")
    print(f"wrote: {out_items_path} ({items_count} rows)")
    print(f"wrote: {out_alloc_path} ({alloc_count} rows)")
    print(f"wrote: {out_feed_path} ({feed_count} rows)")
    print(f"orders with card + store credit split: {mixed_split}")
    print(f"orders with multiple items: {multi_item_orders}")
    print(f"allocation rows with 0.00 amount: {zero_alloc_rows}")
    print(f"warnings: {len(warnings)}")
    for warning in warnings[:20]:
        print(f"- {warning}")
    if len(warnings) > 20:
        print(f"- ... {len(warnings) - 20} more warnings")


if __name__ == "__main__":
    main()
