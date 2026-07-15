#!/usr/bin/env python3
"""
Phase 2 export pipeline for Apple line items.

Reads:
  - exports/apple_line_items.csv

Writes:
  - exports/apple_orders.csv
  - exports/apple_split_lines.csv
  - exports/gowrox_apple_orders_for_match.csv
"""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Iterable


VENDOR_TOKEN = "APPLE.COM/BILL"
TWO_PLACES = Decimal("0.01")
ONE_HUNDRED = Decimal("100")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate Phase 2 and Gowrox handoff exports.")
    parser.add_argument(
        "--in",
        dest="input_csv",
        default="exports/apple_line_items.csv",
        help="Input apple line-item CSV path (default: exports/apple_line_items.csv)",
    )
    parser.add_argument(
        "--out-dir",
        default="exports",
        help="Directory for output CSV files (default: exports)",
    )
    return parser.parse_args()


def clean(value: str | None) -> str:
    if value is None:
        return ""
    return value.strip()


def to_decimal(value: str | None) -> Decimal | None:
    text = clean(value)
    if not text:
        return None

    normalized = text.replace(",", "")
    for prefix in ("USD", "usd", "$"):
        if normalized.startswith(prefix):
            normalized = normalized[len(prefix) :].strip()

    try:
        return Decimal(normalized).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return None


def fmt_amount(amount: Decimal | None) -> str:
    if amount is None:
        return ""
    return f"{amount.quantize(TWO_PLACES, rounding=ROUND_HALF_UP):.2f}"


def amount_to_cents(amount: Decimal | None) -> int | None:
    if amount is None:
        return None
    return int((amount * ONE_HUNDRED).to_integral_value(rounding=ROUND_HALF_UP))


def first_non_empty(rows: Iterable[dict[str, str]], key: str) -> str:
    for row in rows:
        value = clean(row.get(key))
        if value:
            return value
    return ""


def first_decimal(rows: Iterable[dict[str, str]], key: str) -> tuple[Decimal | None, bool]:
    for row in rows:
        raw = row.get(key)
        if clean(raw):
            return to_decimal(raw), True
    return None, False


@dataclass
class OrderRecord:
    order_id: str
    receipt_date: str
    currency: str
    payment_method: str
    final_charge: Decimal | None
    card_total: Decimal | None
    card_total_present: bool
    store_credit_total: Decimal | None
    match_amount: Decimal | None
    match_amount_cents: int | None
    line_amount_sum: Decimal
    rows: list[dict[str, str]]


def stable_line_index(row: dict[str, str], fallback: int) -> tuple[int, int]:
    raw = clean(row.get("line_index"))
    if raw.isdigit():
        return int(raw), fallback
    return fallback, fallback


def build_orders(rows: list[dict[str, str]]) -> list[OrderRecord]:
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        grouped[clean(row.get("order_id"))].append(row)

    orders: list[OrderRecord] = []
    for order_id, order_rows in grouped.items():
        receipt_date = first_non_empty(order_rows, "receipt_date")
        currency = first_non_empty(order_rows, "currency")
        payment_method = first_non_empty(order_rows, "payment_method")
        final_charge, _ = first_decimal(order_rows, "final_charge")
        card_total, card_total_present = first_decimal(order_rows, "card_total")
        store_credit_total, _ = first_decimal(order_rows, "store_credit_total")

        # Gowrox matching should target the bank-visible card charge when available.
        match_amount = card_total if card_total is not None else final_charge
        match_amount_cents = amount_to_cents(match_amount)

        line_sum = Decimal("0.00")
        for row in order_rows:
            line_amount = to_decimal(row.get("line_amount"))
            if line_amount is not None:
                line_sum += line_amount
        line_sum = line_sum.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

        orders.append(
            OrderRecord(
                order_id=order_id,
                receipt_date=receipt_date,
                currency=currency,
                payment_method=payment_method,
                final_charge=final_charge,
                card_total=card_total,
                card_total_present=card_total_present,
                store_credit_total=store_credit_total,
                match_amount=match_amount,
                match_amount_cents=match_amount_cents,
                line_amount_sum=line_sum,
                rows=order_rows,
            )
        )

    orders.sort(key=lambda o: (o.receipt_date, o.order_id))
    return orders


def detect_split_payment(order: OrderRecord) -> bool:
    card = order.card_total or Decimal("0.00")
    store = order.store_credit_total or Decimal("0.00")
    return card > Decimal("0.00") and store > Decimal("0.00")


def detect_mismatch(order: OrderRecord) -> bool:
    final_charge = order.final_charge
    card = order.card_total
    store = order.store_credit_total
    line_sum = order.line_amount_sum

    if final_charge is not None and line_sum != final_charge:
        return True
    if final_charge is not None and card is not None and store is not None:
        if (card + store).quantize(TWO_PLACES, rounding=ROUND_HALF_UP) != final_charge:
            return True
    return False


def read_input_rows(input_csv: Path) -> tuple[list[dict[str, str]], list[str]]:
    with input_csv.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        required = {"order_id", "receipt_date", "product_name", "line_amount"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Input CSV is missing required columns: {', '.join(sorted(missing))}")
        return list(reader), list(reader.fieldnames or [])


def write_apple_orders(
    orders: list[OrderRecord], out_path: Path, input_fieldnames: list[str]
) -> None:
    line_level_columns = {"line_index", "product_name", "line_amount"}
    passthrough_columns = [c for c in input_fieldnames if c not in line_level_columns]

    computed_tail = ["card_total", "store_credit_total", "match_amount", "match_amount_cents", "vendor_token"]
    fieldnames: list[str] = []
    for c in passthrough_columns + computed_tail:
        if c not in fieldnames:
            fieldnames.append(c)

    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for order in orders:
            base_row: dict[str, str] = {}
            first_row = order.rows[0] if order.rows else {}
            for col in passthrough_columns:
                base_row[col] = clean(first_row.get(col))

            # Guarantee canonical order-level values where relevant.
            base_row["order_id"] = order.order_id
            if "receipt_date" in base_row:
                base_row["receipt_date"] = order.receipt_date
            if "currency" in base_row:
                base_row["currency"] = order.currency
            if "payment_method" in base_row:
                base_row["payment_method"] = order.payment_method
            if "final_charge" in base_row:
                base_row["final_charge"] = fmt_amount(order.final_charge)

            writer.writerow(
                {
                    **base_row,
                    "card_total": fmt_amount(order.card_total),
                    "store_credit_total": fmt_amount(order.store_credit_total),
                    "match_amount": fmt_amount(order.match_amount),
                    "match_amount_cents": "" if order.match_amount_cents is None else str(order.match_amount_cents),
                    "vendor_token": VENDOR_TOKEN,
                }
            )


def write_apple_split_lines(orders: list[OrderRecord], out_path: Path) -> int:
    fieldnames = [
        "order_id",
        "line_index",
        "product_name",
        "line_amount",
        "vendor_token",
        "receipt_date",
        "currency",
        "payment_method",
        "final_charge",
        "card_total",
        "store_credit_total",
        "match_amount",
    ]
    line_count = 0
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for order in orders:
            indexed_rows = list(enumerate(order.rows, start=1))
            indexed_rows.sort(key=lambda t: stable_line_index(t[1], t[0]))
            for fallback_idx, row in indexed_rows:
                line_count += 1
                line_index = clean(row.get("line_index")) or str(fallback_idx)
                writer.writerow(
                    {
                        "order_id": order.order_id,
                        "line_index": line_index,
                        "product_name": clean(row.get("product_name")),
                        "line_amount": fmt_amount(to_decimal(row.get("line_amount"))),
                        "vendor_token": VENDOR_TOKEN,
                        "receipt_date": order.receipt_date,
                        "currency": order.currency,
                        "payment_method": order.payment_method,
                        "final_charge": fmt_amount(order.final_charge),
                        "card_total": fmt_amount(order.card_total),
                        "store_credit_total": fmt_amount(order.store_credit_total),
                        "match_amount": fmt_amount(order.match_amount),
                    }
                )
    return line_count


def write_gowrox_orders(orders: list[OrderRecord], out_path: Path) -> None:
    fieldnames = [
        "Date",
        "Account",
        "SourceTable",
        "Description",
        "Inflow",
        "Outflow",
        "SourceFile",
        "SourceRow",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for idx, order in enumerate(orders, start=1):
            writer.writerow(
                {
                    "Date": order.receipt_date,
                    "Account": "UNKNOWN",
                    "SourceTable": "daimon_apple_order",
                    "Description": f"{VENDOR_TOKEN} (order {order.order_id})",
                    "Inflow": "0",
                    "Outflow": fmt_amount(order.match_amount),
                    "SourceFile": "gowrox_apple_orders_for_match.csv",
                    "SourceRow": str(idx),
                }
            )


def main() -> None:
    args = parse_args()
    input_csv = Path(args.input_csv)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    rows, input_fieldnames = read_input_rows(input_csv)
    orders = build_orders(rows)

    orders_path = out_dir / "apple_orders.csv"
    split_lines_path = out_dir / "apple_split_lines.csv"
    gowrox_path = out_dir / "gowrox_apple_orders_for_match.csv"

    write_apple_orders(orders, orders_path, input_fieldnames)
    line_items_written = write_apple_split_lines(orders, split_lines_path)
    write_gowrox_orders(orders, gowrox_path)

    split_count = sum(1 for order in orders if detect_split_payment(order))
    mismatch_count = sum(1 for order in orders if detect_mismatch(order))

    print(f"orders_written={len(orders)}")
    print(f"line_items_written={line_items_written}")
    print(f"orders_with_split_payment_count={split_count}")
    print(f"mismatched_orders_count={mismatch_count}")


if __name__ == "__main__":
    main()
