from __future__ import annotations

import argparse
import csv
import re
import sqlite3
import sys
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from difflib import SequenceMatcher
from pathlib import Path


CENT = Decimal("0.01")
DESC_LEVEL_NONE = 0
DESC_LEVEL_TOKEN = 1
DESC_LEVEL_CONTAINS = 2
DESC_LEVEL_EXACT = 3


@dataclass(frozen=True)
class RocketRow:
    rocket_id: int
    rm_date: date
    rm_original_date: date
    rm_account_name_norm: str
    rm_account_mapped: str
    rm_amount_raw: Decimal
    rm_amount_gowrox: Decimal
    rm_description: str
    rm_name: str


@dataclass(frozen=True)
class TxnCandidate:
    txn_id: int
    txn_date: date
    txn_description: str
    score: int
    desc_level: int
    overlap_ratio: float
    similarity_ratio: float
    min_day_delta: int


GENERIC_DESCRIPTION_TOKENS = {
    "purchase",
    "authorized",
    "on",
    "recurring",
    "payment",
    "card",
    "ref",
    "online",
    "transfer",
    "atm",
    "cash",
    "deposit",
    "withdrawal",
    "check",
    "from",
    "to",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Match Rocket Money rows to transactions and apply rm_name into description overlays."
    )
    parser.add_argument("--window-days", type=int, default=2, help="Date matching window (default: 2).")
    parser.add_argument("--min-score", type=int, default=20, help="Minimum score to accept (default: 20).")
    parser.add_argument("--min-margin", type=int, default=4, help="Minimum best-vs-second gap (default: 4).")
    parser.add_argument(
        "--only-if-empty",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Only write overlay if existing custom_description is empty/null (default: true).",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write overlays. Default is dry-run preview only.",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=None,
        help="Optional report CSV output path.",
    )
    parser.add_argument(
        "--min-rm-date",
        type=str,
        default=None,
        help=(
            "Skip Rocket rows earlier than this date (YYYY-MM-DD). "
            "Use 'ledger-min' to auto-use earliest transactions.date."
        ),
    )
    return parser.parse_args()


def resolve_paths(report_arg: Path | None) -> tuple[Path, Path, Path]:
    script_path = Path(__file__).resolve()
    backend_dir = script_path.parents[1]

    db_path = backend_dir / "data" / "gowrox.db"
    try:
        sys.path.insert(0, str(backend_dir))
        from db import DB_PATH as configured_db_path  # pylint: disable=import-outside-toplevel

        db_path = Path(configured_db_path)
    except Exception:
        # Fallback keeps the same path convention used by backend/db.py.
        db_path = backend_dir / "data" / "gowrox.db"

    if report_arg is None:
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        report_path = backend_dir / "data" / f"rocketmoney_name_overlay_report_{ts}.csv"
    else:
        report_path = report_arg if report_arg.is_absolute() else (backend_dir / report_arg)

    return backend_dir, db_path, report_path


def decimal_str(value: Decimal) -> str:
    return f"{value.quantize(CENT, rounding=ROUND_HALF_UP):.2f}"


def parse_decimal_sql(value: object) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def normalize_description(value: str) -> str:
    normalized = (value or "").lower().strip()
    normalized = re.sub(r"[^\w\s]", " ", normalized)
    normalized = " ".join(normalized.split())
    return normalized


def compact_description(value: str) -> str:
    return re.sub(r"\s+", "", normalize_description(value))


def description_tokens(value: str) -> set[str]:
    tokens = {
        token
        for token in normalize_description(value).split()
        if len(token) >= 3 and not token.isdigit()
    }
    return {token for token in tokens if token not in GENERIC_DESCRIPTION_TOKENS}


def token_overlap_ratio(left: str, right: str) -> float:
    left_tokens = description_tokens(left)
    right_tokens = description_tokens(right)
    if not left_tokens or not right_tokens:
        return 0.0
    intersection = len(left_tokens & right_tokens)
    union = len(left_tokens | right_tokens)
    if union == 0:
        return 0.0
    return intersection / union


def description_match_level(left: str, right: str) -> int:
    norm_left = normalize_description(left)
    norm_right = normalize_description(right)
    if not norm_left or not norm_right:
        return DESC_LEVEL_NONE
    if compact_description(norm_left) == compact_description(norm_right):
        return DESC_LEVEL_EXACT
    if norm_left == norm_right:
        return DESC_LEVEL_EXACT
    if norm_left in norm_right or norm_right in norm_left:
        return DESC_LEVEL_CONTAINS
    if description_tokens(norm_left) & description_tokens(norm_right):
        return DESC_LEVEL_TOKEN
    return DESC_LEVEL_NONE


def to_iso_date(value: object, *, field: str, rocket_id: int) -> date:
    raw = str(value or "").strip()
    if raw == "":
        raise ValueError(f"rocket_id {rocket_id}: {field} is blank")
    return date.fromisoformat(raw)


def compute_candidate_score(
    *,
    tx_date: date,
    rm_date: date,
    rm_original_date: date,
    rm_description: str,
    tx_description: str,
    window_days: int,
) -> tuple[int, int, int]:
    desc_level = description_match_level(rm_description, tx_description)
    if desc_level == DESC_LEVEL_NONE:
        return 0, desc_level, 9999

    score = 10  # Amount match is mandatory and pre-filtered in SQL.
    if desc_level == DESC_LEVEL_EXACT:
        score += 8
    elif desc_level == DESC_LEVEL_CONTAINS:
        score += 5
    else:
        score += 2

    overlap = token_overlap_ratio(rm_description, tx_description)
    score += int(round(overlap * 6))

    # Extra tie-break strength for nearly-identical normalized strings.
    similarity = SequenceMatcher(
        a=normalize_description(rm_description),
        b=normalize_description(tx_description),
    ).ratio()
    if similarity >= 0.92:
        score += 2

    delta_date = abs((tx_date - rm_date).days)
    delta_original_date = abs((tx_date - rm_original_date).days)
    min_delta = min(delta_date, delta_original_date)

    # Exact-date bonus is applied at most once even if Date == Original Date.
    if tx_date == rm_date or tx_date == rm_original_date:
        score += 5
    elif min_delta == 1:
        score += 2
    elif min_delta <= window_days:
        score += 1

    return score, desc_level, min_delta


def fetch_rocket_rows(conn: sqlite3.Connection) -> list[RocketRow]:
    rows = conn.execute(
        """
        SELECT
            id,
            rm_date,
            rm_original_date,
            rm_account_name_norm,
            rm_account_mapped,
            rm_amount_raw,
            rm_amount_gowrox,
            rm_description,
            rm_name
        FROM rocketmoney_transactions
        ORDER BY id
        """
    ).fetchall()

    parsed: list[RocketRow] = []
    for row in rows:
        rocket_id = int(row[0])
        parsed.append(
            RocketRow(
                rocket_id=rocket_id,
                rm_date=to_iso_date(row[1], field="rm_date", rocket_id=rocket_id),
                rm_original_date=to_iso_date(row[2], field="rm_original_date", rocket_id=rocket_id),
                rm_account_name_norm=str(row[3] or ""),
                rm_account_mapped=str(row[4] or ""),
                rm_amount_raw=parse_decimal_sql(row[5]),
                rm_amount_gowrox=parse_decimal_sql(row[6]),
                rm_description=str(row[7] or ""),
                rm_name=str(row[8] or "").strip(),
            )
        )
    return parsed


def fetch_account_lookup(conn: sqlite3.Connection) -> dict[str, int]:
    rows = conn.execute("SELECT id, name FROM accounts").fetchall()
    return {str(name): int(account_id) for account_id, name in rows}


def resolve_min_rm_date(conn: sqlite3.Connection, min_rm_date_arg: str | None) -> date | None:
    if min_rm_date_arg is None:
        return None
    if min_rm_date_arg == "ledger-min":
        row = conn.execute("SELECT MIN(date) FROM transactions").fetchone()
        if row is None or row[0] is None:
            raise RuntimeError("Could not resolve ledger-min date: transactions table is empty.")
        return date.fromisoformat(str(row[0]))
    return date.fromisoformat(min_rm_date_arg)


def fetch_candidates(
    conn: sqlite3.Connection,
    *,
    account_id: int,
    rm_amount_gowrox: Decimal,
    rm_date: date,
    rm_original_date: date,
    window_days: int,
) -> list[tuple[int, date, str]]:
    query = """
        SELECT
            t.id,
            t.date,
            t.description
        FROM transactions t
        WHERE t.account_id = ?
          AND t.amount = ?
          AND (
                ABS(julianday(t.date) - julianday(?)) <= ?
                OR ABS(julianday(t.date) - julianday(?)) <= ?
          )
        ORDER BY t.id
    """
    rows = conn.execute(
        query,
        (
            account_id,
            decimal_str(rm_amount_gowrox),  # MUST use inverted amount for matching.
            rm_date.isoformat(),
            window_days,
            rm_original_date.isoformat(),
            window_days,
        ),
    ).fetchall()

    parsed: list[tuple[int, date, str]] = []
    for row in rows:
        parsed.append((int(row[0]), date.fromisoformat(str(row[1])), str(row[2] or "")))
    return parsed


def ensure_required_tables(conn: sqlite3.Connection) -> None:
    required = {
        "rocketmoney_transactions",
        "transactions",
        "accounts",
        "transaction_description_overlays",
    }
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    present = {str(row[0]) for row in rows}
    missing = sorted(required - present)
    if missing:
        raise RuntimeError(f"Missing required tables: {missing}")


def write_report(report_path: Path, rows: list[dict[str, object]]) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "rocket_id",
        "rm_date",
        "rm_original_date",
        "rm_account_name_norm",
        "rm_amount_raw",
        "rm_amount_gowrox",
        "rm_description",
        "rm_name",
        "matched_txn_id",
        "match_score",
        "status",
        "notes",
    ]
    with report_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def run(args: argparse.Namespace) -> tuple[dict[str, int], Path]:
    if args.window_days < 0:
        raise ValueError("--window-days must be >= 0")
    if args.min_margin < 0:
        raise ValueError("--min-margin must be >= 0")

    _backend_dir, db_path, report_path = resolve_paths(args.report)
    if not db_path.exists():
        raise FileNotFoundError(f"DB not found: {db_path}")

    summary = {
        "matched": 0,
        "applied": 0,
        "skipped_existing": 0,
        "ambiguous": 0,
        "unmatched": 0,
        "skipped_account": 0,
        "skipped_out_of_range": 0,
    }
    report_rows: list[dict[str, object]] = []

    conn = sqlite3.connect(db_path)
    try:
        ensure_required_tables(conn)
        account_lookup = fetch_account_lookup(conn)
        rocket_rows = fetch_rocket_rows(conn)
        min_rm_date = resolve_min_rm_date(conn, args.min_rm_date)

        if args.apply:
            conn.execute("BEGIN")

        for rocket in rocket_rows:
            base_report = {
                "rocket_id": rocket.rocket_id,
                "rm_date": rocket.rm_date.isoformat(),
                "rm_original_date": rocket.rm_original_date.isoformat(),
                "rm_account_name_norm": rocket.rm_account_name_norm,
                "rm_amount_raw": decimal_str(rocket.rm_amount_raw),
                "rm_amount_gowrox": decimal_str(rocket.rm_amount_gowrox),
                "rm_description": rocket.rm_description,
                "rm_name": rocket.rm_name,
                "matched_txn_id": "",
                "match_score": "",
                "status": "",
                "notes": "",
            }

            mapped_name = rocket.rm_account_mapped
            if min_rm_date is not None and rocket.rm_date < min_rm_date and rocket.rm_original_date < min_rm_date:
                summary["skipped_out_of_range"] += 1
                report_rows.append(
                    {
                        **base_report,
                        "status": "skipped_out_of_range",
                        "notes": f"rocket row earlier than min_rm_date {min_rm_date.isoformat()}",
                    }
                )
                continue

            if mapped_name in {"", "EXCLUDE"}:
                summary["skipped_account"] += 1
                report_rows.append(
                    {
                        **base_report,
                        "status": "skipped_account",
                        "notes": f"account mapping is {mapped_name or 'NULL'}",
                    }
                )
                continue

            account_id = account_lookup.get(mapped_name)
            if account_id is None:
                summary["skipped_account"] += 1
                report_rows.append(
                    {
                        **base_report,
                        "status": "skipped_account",
                        "notes": f"accounts.name not found for mapping '{mapped_name}'",
                    }
                )
                continue

            raw_candidates = fetch_candidates(
                conn,
                account_id=account_id,
                rm_amount_gowrox=rocket.rm_amount_gowrox,  # ONLY inverted amount is used.
                rm_date=rocket.rm_date,
                rm_original_date=rocket.rm_original_date,
                window_days=args.window_days,
            )

            scored_candidates: list[TxnCandidate] = []
            for txn_id, txn_date, txn_description in raw_candidates:
                overlap_ratio = token_overlap_ratio(rocket.rm_description, txn_description)
                similarity_ratio = SequenceMatcher(
                    a=normalize_description(rocket.rm_description),
                    b=normalize_description(txn_description),
                ).ratio()
                score, desc_level, min_day_delta = compute_candidate_score(
                    tx_date=txn_date,
                    rm_date=rocket.rm_date,
                    rm_original_date=rocket.rm_original_date,
                    rm_description=rocket.rm_description,
                    tx_description=txn_description,
                    window_days=args.window_days,
                )
                if desc_level >= DESC_LEVEL_TOKEN:
                    scored_candidates.append(
                        TxnCandidate(
                            txn_id=txn_id,
                            txn_date=txn_date,
                            txn_description=txn_description,
                            score=score,
                            desc_level=desc_level,
                            overlap_ratio=overlap_ratio,
                            similarity_ratio=similarity_ratio,
                            min_day_delta=min_day_delta,
                        )
                    )

            if not scored_candidates:
                summary["unmatched"] += 1
                report_rows.append(
                    {
                        **base_report,
                        "status": "unmatched",
                        "notes": "no candidate transaction met description token-overlap/contains check",
                    }
                )
                continue

            scored_candidates.sort(
                key=lambda c: (-c.score, c.min_day_delta, c.txn_id),
            )

            best = scored_candidates[0]
            second_score = scored_candidates[1].score if len(scored_candidates) > 1 else None
            margin = best.score - second_score if second_score is not None else best.score

            if best.score < args.min_score:
                summary["unmatched"] += 1
                report_rows.append(
                    {
                        **base_report,
                        "matched_txn_id": best.txn_id,
                        "match_score": best.score,
                        "status": "unmatched",
                        "notes": f"best_score {best.score} below min_score {args.min_score}",
                    }
                )
                continue

            strong_token_overlap = (
                best.desc_level == DESC_LEVEL_TOKEN and best.overlap_ratio >= 0.60
            )
            high_similarity = best.similarity_ratio >= 0.90
            if best.desc_level < DESC_LEVEL_CONTAINS and not strong_token_overlap and not high_similarity:
                summary["unmatched"] += 1
                report_rows.append(
                    {
                        **base_report,
                        "matched_txn_id": best.txn_id,
                        "match_score": best.score,
                        "status": "unmatched",
                        "notes": (
                            "best description match below threshold "
                            f"(desc_level={best.desc_level}, overlap={best.overlap_ratio:.2f}, "
                            f"similarity={best.similarity_ratio:.2f})"
                        ),
                    }
                )
                continue

            if second_score is not None and margin < args.min_margin:
                summary["ambiguous"] += 1
                report_rows.append(
                    {
                        **base_report,
                        "matched_txn_id": best.txn_id,
                        "match_score": best.score,
                        "status": "ambiguous",
                        "notes": (
                            f"best/second margin {margin} below min_margin {args.min_margin} "
                            f"(best={best.score}, second={second_score})"
                        ),
                    }
                )
                continue

            summary["matched"] += 1
            if not args.apply:
                report_rows.append(
                    {
                        **base_report,
                        "matched_txn_id": best.txn_id,
                        "match_score": best.score,
                        "status": "matched",
                        "notes": "dry run: no writes applied",
                    }
                )
                continue

            overlay_row = conn.execute(
                """
                SELECT id, custom_description
                FROM transaction_description_overlays
                WHERE transaction_id = ?
                LIMIT 1
                """,
                (best.txn_id,),
            ).fetchone()

            has_non_empty_overlay = (
                overlay_row is not None
                and overlay_row[1] is not None
                and str(overlay_row[1]).strip() != ""
            )
            if args.only_if_empty and has_non_empty_overlay:
                summary["skipped_existing"] += 1
                report_rows.append(
                    {
                        **base_report,
                        "matched_txn_id": best.txn_id,
                        "match_score": best.score,
                        "status": "skipped_existing",
                        "notes": "existing non-empty custom_description preserved",
                    }
                )
                continue

            now_utc = datetime.utcnow().isoformat(sep=" ", timespec="microseconds")
            if overlay_row is None:
                conn.execute(
                    """
                    INSERT INTO transaction_description_overlays (
                        transaction_id,
                        custom_description,
                        created_at,
                        updated_at
                    ) VALUES (?, ?, ?, ?)
                    """,
                    (
                        best.txn_id,
                        rocket.rm_name,
                        now_utc,
                        now_utc,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE transaction_description_overlays
                    SET custom_description = ?, updated_at = ?
                    WHERE transaction_id = ?
                    """,
                    (
                        rocket.rm_name,
                        now_utc,
                        best.txn_id,
                    ),
                )

            summary["applied"] += 1
            report_rows.append(
                {
                    **base_report,
                    "matched_txn_id": best.txn_id,
                    "match_score": best.score,
                    "status": "applied",
                    "notes": "overlay upserted",
                }
            )

        if args.apply:
            conn.commit()
    except Exception:
        if args.apply:
            conn.rollback()
        raise
    finally:
        conn.close()

    write_report(report_path, report_rows)
    return summary, report_path


def main() -> int:
    try:
        args = parse_args()
        summary, report_path = run(args)
        print(f"matched: {summary['matched']}")
        print(f"applied: {summary['applied']}")
        print(f"skipped_existing: {summary['skipped_existing']}")
        print(f"ambiguous: {summary['ambiguous']}")
        print(f"unmatched: {summary['unmatched']}")
        print(f"skipped_account: {summary['skipped_account']}")
        print(f"skipped_out_of_range: {summary['skipped_out_of_range']}")
        print(f"report_csv: {report_path}")
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
