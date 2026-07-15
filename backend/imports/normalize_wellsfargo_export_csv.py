"""Normalize a bank account export into Gowrox's ledger CSV format.

Expected bank columns (tab- or comma-delimited):
    DATE, DESCRIPTION, AMOUNT, CHECK #, STATUS

The CHECK # and STATUS columns are intentionally ignored. Positive amounts
become inflows and negative amounts become outflows. Use ``-cc`` to process
the standard Checking.csv and CreditCard.csv pair, or use ``-credit`` and
``-checking`` for single-file processing.
"""

from __future__ import annotations

import argparse
import csv
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path


OUTPUT_HEADERS = [
    "Date",
    "Account",
    "SourceTable",
    "Description",
    "Inflow",
    "Outflow",
    "SourceFile",
    "SourceRow",
]


def _clean_header(value: str | None) -> str:
    return re.sub(r"\s+", " ", (value or "").replace("\ufeff", "").strip()).upper()


def _parse_date(value: str, row_number: int) -> date:
    try:
        return datetime.strptime(value.strip(), "%m/%d/%Y").date()
    except ValueError as exc:
        raise ValueError(
            f"row {row_number}: invalid DATE '{value}'; expected MM/DD/YYYY"
        ) from exc


def _parse_amount(value: str, row_number: int) -> Decimal:
    raw = value.strip().replace("$", "").replace(",", "")
    if raw.startswith("(") and raw.endswith(")"):
        raw = f"-{raw[1:-1]}"
    try:
        amount = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError(f"row {row_number}: invalid AMOUNT '{value}'") from exc
    if not amount.is_finite():
        raise ValueError(f"row {row_number}: AMOUNT must be finite: '{value}'")
    amount = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if amount == 0:
        raise ValueError(f"row {row_number}: AMOUNT must not be zero")
    return amount


def _read_rows(input_path: Path) -> tuple[list[dict[str, str]], list[str]]:
    text = input_path.read_text(encoding="utf-8-sig")
    delimiter = "\t" if "\t" in text.splitlines()[0] else ","
    reader = csv.DictReader(text.splitlines(), delimiter=delimiter)
    headers = [_clean_header(header) for header in (reader.fieldnames or [])]

    required = {"DATE", "DESCRIPTION", "AMOUNT"}
    missing = sorted(required - set(headers))
    if missing:
        raise ValueError(f"missing required bank columns: {missing}")

    rows: list[dict[str, str]] = []
    for row in reader:
        normalized = {
            _clean_header(key): (value or "") for key, value in row.items() if key is not None
        }
        if not any(value.strip() for value in normalized.values()):
            continue
        rows.append(normalized)
    if not rows:
        raise ValueError(f"no transaction rows found in {input_path}")
    return rows, headers


def normalize_bank_export(input_path: Path, output_dir: Path, account: str) -> Path:
    rows, _ = _read_rows(input_path)
    output_rows: list[dict[str, str]] = []

    for source_row, row in enumerate(rows):
        row_number = source_row + 2  # one-based file line, including header
        transaction_date = _parse_date(row["DATE"], row_number)
        amount = _parse_amount(row["AMOUNT"], row_number)
        description = row["DESCRIPTION"].strip()
        if not description:
            raise ValueError(f"row {row_number}: DESCRIPTION must not be blank")

        output_rows.append(
            {
                "Date": transaction_date.isoformat(),
                "Account": account,
                "SourceTable": (
                    ("payments" if amount > 0 else "purchases")
                    if account == "credit"
                    else "transactions"
                ),
                "Description": description,
                "Inflow": f"{max(amount, Decimal('0')):.2f}",
                "Outflow": f"{max(-amount, Decimal('0')):.2f}",
                "SourceFile": input_path.name,
                "SourceRow": str(source_row),
            }
        )

    dates = [date.fromisoformat(row["Date"]) for row in output_rows]
    output_name = f"ledger_{account}_{min(dates):%Y%m%d}_{max(dates):%Y%m%d}.csv"
    output_path = output_dir / output_name
    if output_path.exists():
        raise FileExistsError(
            f"refusing to overwrite existing normalized ledger: {output_path}"
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_HEADERS)
        writer.writeheader()
        writer.writerows(output_rows)
    return output_path


def normalize_wellsfargo_batch(output_dir: Path) -> list[Path]:
    originals_dir = Path(__file__).resolve().parent / "wellsfargo-originals"
    input_files = {
        "checking": originals_dir / "Checking.csv",
        "credit": originals_dir / "CreditCard.csv",
    }
    missing = [str(path) for path in input_files.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError(
            "-cc requires both Wells Fargo originals; missing: " + ", ".join(missing)
        )

    return [
        normalize_bank_export(input_files[account], output_dir, account)
        for account in ("checking", "credit")
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "input", type=Path, nargs="?", help="raw checking or credit-card export"
    )
    account_group = parser.add_mutually_exclusive_group()
    account_group.add_argument(
        "-cc", dest="batch", action="store_true",
        help="normalize imports/wellsfargo-originals/Checking.csv and CreditCard.csv",
    )
    account_group.add_argument(
        "-credit", dest="account", action="store_const", const="credit",
        help="normalize as a credit-card ledger",
    )
    account_group.add_argument(
        "-checking", dest="account", action="store_const", const="checking",
        help="normalize as a checking-account ledger",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "csv",
        help="directory for the normalized ledger (default: repo/csv)",
    )
    args = parser.parse_args()
    if args.batch:
        for output_path in normalize_wellsfargo_batch(args.output_dir):
            print(f"Wrote {output_path}")
        return

    if args.input is None or args.account is None:
        parser.error("single-file mode requires INPUT plus either -credit or -checking")
    output_path = normalize_bank_export(args.input, args.output_dir, args.account)
    print(f"Wrote {output_path}")


if __name__ == "__main__":
    main()
