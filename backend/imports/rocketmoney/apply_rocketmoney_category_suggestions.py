from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path


CONFIDENCE_RANK = {
    "low": 1,
    "medium": 2,
    "high": 3,
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply reviewed Rocket Money category suggestions to transactions."
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("backend/imports/reports/rocketmoney_category_suggestions_20260624.csv"),
        help="Suggestion CSV generated from the Rocket Money cross-reference report.",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=None,
        help="SQLite DB path. Defaults to backend db.DB_PATH.",
    )
    parser.add_argument(
        "--min-confidence",
        choices=("high", "medium", "low"),
        default="medium",
        help="Minimum suggestion confidence to apply. Default: medium.",
    )
    parser.add_argument(
        "--include-needs-review",
        action="store_true",
        help="Allow applying suggestions whose category is Needs review or Ambiguous.",
    )
    parser.add_argument(
        "--overwrite-existing",
        action="store_true",
        help="Allow updating transactions that are no longer Uncategorized.",
    )
    parser.add_argument(
        "--allow-current-mismatch",
        action="store_true",
        help="Allow applying when the DB current category differs from the report current category.",
    )
    parser.add_argument(
        "--no-backup",
        action="store_true",
        help="Do not create a SQLite backup before applying.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write changes. Omit for dry-run.",
    )
    return parser.parse_args()


def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def resolve_path(path: Path) -> Path:
    if path.is_absolute():
        return path
    return repo_root() / path


def resolve_db_path(arg_path: Path | None) -> Path:
    if arg_path is not None:
        return resolve_path(arg_path)

    backend_dir = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(backend_dir))
    from db import DB_PATH  # pylint: disable=import-outside-toplevel

    return Path(DB_PATH)


def read_suggestions(report_path: Path) -> list[dict[str, str]]:
    if not report_path.exists():
        raise FileNotFoundError(f"Suggestion report not found: {report_path}")
    with report_path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def create_backup(db_path: Path) -> Path:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_path = db_path.with_name(f"{db_path.stem}.pre_rocketmoney_category_apply_{timestamp}.db")
    source = sqlite3.connect(db_path)
    try:
        dest = sqlite3.connect(backup_path)
        try:
            source.backup(dest)
        finally:
            dest.close()
    finally:
        source.close()
    return backup_path


def category_label(conn: sqlite3.Connection, category_id: int | None) -> str:
    if category_id is None:
        return ""
    row = conn.execute(
        """
        SELECT g.name || ' / ' || c.name
        FROM categories c
        JOIN groups g ON g.id = c.group_id
        WHERE c.id = ?
        """,
        (category_id,),
    ).fetchone()
    return str(row[0]) if row else ""


def current_category_id(conn: sqlite3.Connection, txn_id: int) -> int | None:
    row = conn.execute(
        """
        SELECT category_id
        FROM transaction_categories
        WHERE txn_id = ?
        LIMIT 1
        """,
        (txn_id,),
    ).fetchone()
    if row is None:
        return None
    return int(row[0]) if row[0] is not None else None


def transaction_exists(conn: sqlite3.Connection, txn_id: int) -> bool:
    row = conn.execute("SELECT 1 FROM transactions WHERE id = ? LIMIT 1", (txn_id,)).fetchone()
    return row is not None


def category_exists(conn: sqlite3.Connection, category_id: int) -> bool:
    row = conn.execute("SELECT 1 FROM categories WHERE id = ? LIMIT 1", (category_id,)).fetchone()
    return row is not None


def should_apply(
    row: dict[str, str],
    *,
    conn: sqlite3.Connection,
    min_confidence: str,
    include_needs_review: bool,
    overwrite_existing: bool,
    allow_current_mismatch: bool,
) -> tuple[bool, str]:
    txn_id = int(row["transaction_id"])
    suggested_category_id = int(row["suggested_category_id"])
    confidence = row["confidence"]
    report_current_category_id = int(row["current_category_id"] or "0") or None
    report_suggested_category = row["suggested_category"]

    if CONFIDENCE_RANK[confidence] < CONFIDENCE_RANK[min_confidence]:
        return False, f"confidence below {min_confidence}"
    if not include_needs_review and report_suggested_category in {"Needs review", "Ambiguous"}:
        return False, "manual-review category skipped"
    if not transaction_exists(conn, txn_id):
        return False, "transaction missing"
    if not category_exists(conn, suggested_category_id):
        return False, "suggested category missing"

    current_id = current_category_id(conn, txn_id)
    if not allow_current_mismatch and current_id != report_current_category_id:
        return False, (
            "current category changed "
            f"from report {category_label(conn, report_current_category_id)} "
            f"to {category_label(conn, current_id)}"
        )
    if not overwrite_existing and current_id not in {None, 1}:
        return False, f"already categorized as {category_label(conn, current_id)}"

    return True, "ready"


def apply_row(conn: sqlite3.Connection, row: dict[str, str]) -> None:
    txn_id = int(row["transaction_id"])
    category_id = int(row["suggested_category_id"])
    if current_category_id(conn, txn_id) is None:
        conn.execute(
            """
            INSERT INTO transaction_categories (txn_id, category_id, is_active, assigned_at)
            VALUES (?, ?, 1, CURRENT_TIMESTAMP)
            """,
            (txn_id, category_id),
        )
        return

    conn.execute(
        """
        UPDATE transaction_categories
        SET category_id = ?,
            is_active = 1,
            assigned_at = CURRENT_TIMESTAMP
        WHERE txn_id = ?
        """,
        (category_id, txn_id),
    )


def main() -> None:
    args = parse_args()
    report_path = resolve_path(args.report)
    db_path = resolve_db_path(args.db)
    suggestions = read_suggestions(report_path)

    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        ready: list[dict[str, str]] = []
        skipped: list[dict[str, str]] = []

        for row in suggestions:
            ok, reason = should_apply(
                row,
                conn=conn,
                min_confidence=args.min_confidence,
                include_needs_review=args.include_needs_review,
                overwrite_existing=args.overwrite_existing,
                allow_current_mismatch=args.allow_current_mismatch,
            )
            if ok:
                ready.append(row)
            else:
                skipped.append({**row, "skip_reason": reason})

        summary = {
            "mode": "apply" if args.apply else "dry-run",
            "report": str(report_path),
            "db": str(db_path),
            "min_confidence": args.min_confidence,
            "ready_count": len(ready),
            "skipped_count": len(skipped),
            "ready_by_category": {},
        }
        for row in ready:
            key = f"{row['suggested_group']} / {row['suggested_category']}"
            summary["ready_by_category"][key] = summary["ready_by_category"].get(key, 0) + 1

        backup_path = None
        if args.apply:
            if not args.no_backup:
                backup_path = create_backup(db_path)
            with conn:
                for row in ready:
                    apply_row(conn, row)
            summary["backup"] = str(backup_path) if backup_path else None

        print(json.dumps(summary, indent=2, sort_keys=True))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
