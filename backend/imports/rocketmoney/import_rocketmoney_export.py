from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sqlite3
import sys
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path


CENT = Decimal("0.01")
EXPECTED_HEADERS = [
    "Date",
    "Original Date",
    "Account Type",
    "Account Name",
    "Account Number",
    "Institution Name",
    "Name",
    "Custom Name",
    "Amount",
    "Description",
    "Category",
    "Note",
    "Ignored From",
    "Tax Deductible",
    "Transaction Tags",
]


@dataclass(frozen=True)
class ImportRow:
    rm_date: str
    rm_original_date: str
    rm_account_name_raw: str
    rm_account_name_norm: str
    rm_account_mapped: str
    rm_name: str
    rm_description: str
    rm_amount_raw: Decimal
    rm_amount_gowrox: Decimal
    source_row_hash: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Import Rocket Money CSV into rocketmoney_transactions.")
    parser.add_argument(
        "--csv",
        type=Path,
        default=Path("csv/rocket_money_export.csv"),
        help="CSV path. Defaults to csv/rocket_money_export.csv.",
    )
    parser.add_argument(
        "--truncate",
        action="store_true",
        help="Delete existing rows in rocketmoney_transactions before import.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview inserts/skips without writing to DB.",
    )
    return parser.parse_args()


def resolve_paths(csv_arg: Path) -> tuple[Path, Path]:
    script_path = Path(__file__).resolve()
    backend_dir = script_path.parents[2]
    repo_root = script_path.parents[3]

    db_path = backend_dir / "data" / "gowrox.db"
    try:
        sys.path.insert(0, str(backend_dir))
        from db import DB_PATH as configured_db_path  # pylint: disable=import-outside-toplevel

        db_path = Path(configured_db_path)
    except Exception:
        # Fallback keeps the same path convention used by backend/db.py.
        db_path = backend_dir / "data" / "gowrox.db"

    if csv_arg.is_absolute():
        csv_path = csv_arg
    else:
        csv_path = csv_arg
        if not csv_path.exists():
            csv_path = repo_root / csv_arg

    return csv_path, db_path


def table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        """
        SELECT 1
        FROM sqlite_master
        WHERE type='table' AND name=?
        LIMIT 1
        """,
        (table_name,),
    ).fetchone()
    return row is not None


def ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS rocketmoney_transactions (
            id INTEGER PRIMARY KEY,
            rm_date TEXT,
            rm_original_date TEXT,
            rm_account_name_raw TEXT,
            rm_account_name_norm TEXT,
            rm_account_mapped TEXT,
            rm_name TEXT,
            rm_description TEXT,
            rm_amount_raw NUMERIC,
            rm_amount_gowrox NUMERIC,
            source_row_hash TEXT UNIQUE,
            imported_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )


def parse_date_to_iso(value: str, *, row_num: int, field: str) -> str:
    raw = (value or "").strip()
    if raw == "":
        raise ValueError(f"row {row_num}: {field} is blank")

    formats = ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y")
    for fmt in formats:
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue

    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError(f"row {row_num}: invalid {field} value '{value}'") from exc


def parse_money(value: str, *, row_num: int) -> Decimal:
    raw = (value or "").strip()
    if raw == "":
        raise ValueError(f"row {row_num}: Amount is blank")

    cleaned = raw.replace("$", "").replace(",", "").strip()
    negative_from_parens = cleaned.startswith("(") and cleaned.endswith(")")
    if negative_from_parens:
        cleaned = cleaned[1:-1].strip()
    if cleaned.startswith("+"):
        cleaned = cleaned[1:]

    try:
        amount = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"row {row_num}: invalid Amount value '{value}'") from exc

    if negative_from_parens:
        amount = -amount

    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def normalize_account_name(raw_account_name: str) -> str:
    value = unicodedata.normalize("NFKC", (raw_account_name or "").strip())
    value = value.replace("ï¿½ï¿½", " ")
    value = value.replace("ï¿½", " ")
    value = value.replace("�", " ")
    value = re.sub(r"\s*\.\.\.\d{4}\s*$", "", value)
    value = " ".join(value.split())
    return value.upper()


def map_account_name(normalized_account_name: str) -> str | None:
    if normalized_account_name.startswith("WAY2SAVE"):
        return "EXCLUDE"
    if normalized_account_name.startswith("EVERYDAY CHECKING"):
        return "checking"
    if normalized_account_name.startswith("VISA SIGNATURE"):
        return "credit"
    return None


def decimal_str(value: Decimal) -> str:
    return f"{value.quantize(CENT, rounding=ROUND_HALF_UP):.2f}"


def build_source_row_hash(row: ImportRow) -> str:
    core_fields = [
        row.rm_date,
        row.rm_original_date,
        row.rm_account_name_raw,
        row.rm_account_name_norm,
        row.rm_account_mapped,
        row.rm_name,
        row.rm_description,
        decimal_str(row.rm_amount_raw),
        decimal_str(row.rm_amount_gowrox),
    ]
    digest = hashlib.sha256()
    digest.update("\x1f".join(core_fields).encode("utf-8"))
    return digest.hexdigest()


def parse_row(raw_row: dict[str, str], *, row_num: int) -> ImportRow:
    rm_date = parse_date_to_iso(raw_row["Date"], row_num=row_num, field="Date")
    rm_original_date = parse_date_to_iso(
        raw_row["Original Date"],
        row_num=row_num,
        field="Original Date",
    )

    rm_account_name_raw = (raw_row["Account Name"] or "").strip()
    rm_account_name_norm = normalize_account_name(rm_account_name_raw)
    rm_account_mapped = map_account_name(rm_account_name_norm) or ""

    rm_name = (raw_row["Name"] or "").strip()
    rm_description = (raw_row["Description"] or "").strip()

    rm_amount_raw = parse_money(raw_row["Amount"], row_num=row_num)
    rm_amount_gowrox = (Decimal("-1") * rm_amount_raw).quantize(CENT, rounding=ROUND_HALF_UP)

    row_without_hash = ImportRow(
        rm_date=rm_date,
        rm_original_date=rm_original_date,
        rm_account_name_raw=rm_account_name_raw,
        rm_account_name_norm=rm_account_name_norm,
        rm_account_mapped=rm_account_mapped,
        rm_name=rm_name,
        rm_description=rm_description,
        rm_amount_raw=rm_amount_raw,
        rm_amount_gowrox=rm_amount_gowrox,
        source_row_hash="",
    )
    row_hash = build_source_row_hash(row_without_hash)
    return ImportRow(**{**row_without_hash.__dict__, "source_row_hash": row_hash})


def write_summary_file(backend_data_dir: Path, summary: dict) -> Path:
    backend_data_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    summary_path = backend_data_dir / f"rocketmoney_import_summary_{timestamp}.json"
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    return summary_path


def run_import(args: argparse.Namespace) -> dict:
    csv_path, db_path = resolve_paths(args.csv)
    if not csv_path.exists():
        raise FileNotFoundError(f"CSV not found: {csv_path}")
    if not db_path.exists():
        raise FileNotFoundError(f"DB not found: {db_path}")

    inserted_count = 0
    skipped_excluded_account = 0
    skipped_unknown_account = 0
    duplicates_ignored = 0

    with csv_path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        actual_headers = reader.fieldnames
        if actual_headers != EXPECTED_HEADERS:
            raise ValueError(
                f"{csv_path.name}: invalid CSV headers. "
                f"Expected (exact order): {EXPECTED_HEADERS}; Actual: {actual_headers}"
            )
        rows = list(reader)

    conn = sqlite3.connect(db_path)
    try:
        if not args.dry_run:
            with conn:
                ensure_table(conn)
                if args.truncate:
                    conn.execute("DELETE FROM rocketmoney_transactions")

        existing_hashes: set[str] = set()
        if table_exists(conn, "rocketmoney_transactions"):
            if args.truncate:
                existing_hashes = set()
            else:
                existing_hashes = {
                    str(row[0])
                    for row in conn.execute("SELECT source_row_hash FROM rocketmoney_transactions").fetchall()
                }

        staged_hashes: set[str] = set()

        if args.dry_run:
            for row_num, raw_row in enumerate(rows, start=2):
                parsed = parse_row(raw_row, row_num=row_num)
                if parsed.rm_account_mapped == "EXCLUDE":
                    skipped_excluded_account += 1
                    continue
                if parsed.rm_account_mapped == "":
                    skipped_unknown_account += 1
                    continue

                if parsed.source_row_hash in existing_hashes or parsed.source_row_hash in staged_hashes:
                    duplicates_ignored += 1
                    continue
                staged_hashes.add(parsed.source_row_hash)
                inserted_count += 1
        else:
            with conn:
                for row_num, raw_row in enumerate(rows, start=2):
                    parsed = parse_row(raw_row, row_num=row_num)
                    if parsed.rm_account_mapped == "EXCLUDE":
                        skipped_excluded_account += 1
                        continue
                    if parsed.rm_account_mapped == "":
                        skipped_unknown_account += 1
                        continue

                    result = conn.execute(
                        """
                        INSERT OR IGNORE INTO rocketmoney_transactions (
                            rm_date,
                            rm_original_date,
                            rm_account_name_raw,
                            rm_account_name_norm,
                            rm_account_mapped,
                            rm_name,
                            rm_description,
                            rm_amount_raw,
                            rm_amount_gowrox,
                            source_row_hash
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            parsed.rm_date,
                            parsed.rm_original_date,
                            parsed.rm_account_name_raw,
                            parsed.rm_account_name_norm,
                            parsed.rm_account_mapped,
                            parsed.rm_name,
                            parsed.rm_description,
                            decimal_str(parsed.rm_amount_raw),
                            decimal_str(parsed.rm_amount_gowrox),
                            parsed.source_row_hash,
                        ),
                    )
                    if int(result.rowcount or 0) == 1:
                        inserted_count += 1
                    else:
                        duplicates_ignored += 1
    finally:
        conn.close()

    return {
        "csv_path": str(csv_path),
        "db_path": str(db_path),
        "dry_run": bool(args.dry_run),
        "truncate": bool(args.truncate),
        "inserted_count": inserted_count,
        "skipped_excluded_account": skipped_excluded_account,
        "skipped_unknown_account": skipped_unknown_account,
        "duplicates_ignored": duplicates_ignored,
    }


def main() -> int:
    try:
        args = parse_args()
        summary = run_import(args)

        script_path = Path(__file__).resolve()
        backend_dir = script_path.parents[2]
        summary_path = write_summary_file(backend_dir / "data", summary)

        print(f"inserted_count: {summary['inserted_count']}")
        print(f"skipped_excluded_account: {summary['skipped_excluded_account']}")
        print(f"skipped_unknown_account: {summary['skipped_unknown_account']}")
        print(f"duplicates_ignored: {summary['duplicates_ignored']}")
        print(f"summary_json: {summary_path}")
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
