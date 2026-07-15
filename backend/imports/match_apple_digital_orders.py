from __future__ import annotations

import csv
import sqlite3
from pathlib import Path


MATCH_DESCRIPTION_TOKEN = "APPLE.COM/BILL"


def fetch_candidates(conn: sqlite3.Connection) -> list[tuple]:
    return conn.execute(
        """
        SELECT
            t.id AS gowrox_tx_id,
            t.date AS post_date,
            t.description AS gowrox_description,
            t.amount AS gowrox_amount,
            s.receipt_date AS receipt_date,
            s.order_id AS order_id,
            ABS(julianday(t.date) - julianday(s.receipt_date)) AS day_delta
        FROM transactions t
        JOIN apple_digital_orders_stage s
          ON t.amount = s.amount
         AND ABS(julianday(t.date) - julianday(s.receipt_date)) <= 3
        WHERE t.description LIKE '%' || ? || '%'
        ORDER BY t.date, t.id, s.receipt_date, s.order_id
        """,
        (MATCH_DESCRIPTION_TOKEN,),
    ).fetchall()


def write_report(report_path: Path, candidates: list[tuple]) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with report_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "gowrox_tx_id",
                "post_date",
                "gowrox_description",
                "gowrox_amount",
                "receipt_date",
                "order_id",
                "day_delta",
            ]
        )
        writer.writerows(candidates)


def summarize(conn: sqlite3.Connection, candidates: list[tuple]) -> tuple[int, int, int]:
    total_candidates = len(candidates)
    unique_txn_matched = len({row[0] for row in candidates})
    ambiguous_matches = conn.execute(
        """
        SELECT COUNT(*)
        FROM (
            SELECT t.id
            FROM transactions t
            JOIN apple_digital_orders_stage s
              ON t.amount = s.amount
             AND ABS(julianday(t.date) - julianday(s.receipt_date)) <= 3
            WHERE t.description LIKE '%' || ? || '%'
            GROUP BY t.id
            HAVING COUNT(*) > 1
        )
        """,
        (MATCH_DESCRIPTION_TOKEN,),
    ).fetchone()
    ambiguous_count = int((ambiguous_matches or [0])[0] or 0)
    return total_candidates, unique_txn_matched, ambiguous_count


def main() -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    db_path = backend_dir / "data" / "gowrox.db"
    report_path = backend_dir / "imports" / "reports" / "apple_digital_match_candidates.csv"

    if not db_path.exists():
        raise FileNotFoundError(f"DB not found: {db_path}")

    conn = sqlite3.connect(db_path)
    try:
        table_exists = conn.execute(
            """
            SELECT 1
            FROM sqlite_master
            WHERE type='table' AND name='apple_digital_orders_stage'
            LIMIT 1
            """
        ).fetchone()
        if not table_exists:
            raise RuntimeError(
                "apple_digital_orders_stage not found. Run stage_apple_digital_orders.py first."
            )

        candidates = fetch_candidates(conn)
        write_report(report_path, candidates)
        total_candidates, unique_txn_matched, ambiguous_count = summarize(conn, candidates)
    finally:
        conn.close()

    print(f"report: {report_path}")
    print(f"total candidate matches: {total_candidates}")
    print(f"unique gowrox transactions matched: {unique_txn_matched}")
    print(f"ambiguous matches: {ambiguous_count}")


if __name__ == "__main__":
    main()
