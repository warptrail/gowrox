from __future__ import annotations

import asyncio
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from db import SessionLocal
from models import Transaction
from services.analytics_net_worth import (
    build_bucket_end_dates,
    get_net_worth_snapshot_statement,
    get_net_worth_timeseries_statement,
)

CENT = Decimal("0.01")


def _q(value: Decimal) -> Decimal:
    return value.quantize(CENT)


def _money(value: Decimal) -> str:
    return f"{_q(value):.2f}"


def _assert_row_invariants(row: dict) -> None:
    expected = _q(row["asset_total"] - row["liability_total"])
    if _q(row["net_worth"]) != expected:
        raise AssertionError(f"net_worth invariant failed for bucket={row['bucket']}")


def _pick_window(today: date, min_txn_date: date | None) -> tuple[date, date]:
    if min_txn_date is None:
        return today - timedelta(days=180), today
    start = max(min_txn_date, today - timedelta(days=180))
    return start, today


async def _run() -> None:
    async with SessionLocal() as session:
        today = date.today()
        min_txn_date = (
            await session.execute(select(func.min(Transaction.date)))
        ).scalar_one_or_none()
        start_date, end_date = _pick_window(today, min_txn_date)

        print("Running net-worth timeseries verification")
        print(f"window: start={start_date.isoformat()} end={end_date.isoformat()}")

        for bucket in ("day", "week", "month"):
            rows = await get_net_worth_timeseries_statement(
                session,
                start_date=start_date,
                end_date=end_date,
                bucket=bucket,
            )
            expected_bucket_ends = build_bucket_end_dates(
                start_date=start_date,
                end_date=end_date,
                bucket=bucket,
            )
            if len(rows) != len(expected_bucket_ends):
                raise AssertionError(f"{bucket}: bucket length mismatch")

            for idx, row in enumerate(rows):
                _assert_row_invariants(row)
                expected_end = expected_bucket_ends[idx]
                if row["as_of"] != expected_end:
                    raise AssertionError(
                        f"{bucket}: row as_of mismatch at index={idx}: {row['as_of']} != {expected_end}"
                    )

            if rows:
                last_row = rows[-1]
                end_snapshot = await get_net_worth_snapshot_statement(session, as_of=end_date)
                if _q(last_row["asset_total"]) != _q(end_snapshot["asset_total"]):
                    raise AssertionError(f"{bucket}: last asset_total != end snapshot")
                if _q(last_row["liability_total"]) != _q(end_snapshot["liability_total"]):
                    raise AssertionError(f"{bucket}: last liability_total != end snapshot")
                if _q(last_row["net_worth"]) != _q(end_snapshot["net_worth"]):
                    raise AssertionError(f"{bucket}: last net_worth != end snapshot")

            print()
            print(f"bucket={bucket} rows={len(rows)}")
            for row in rows[:3]:
                print(
                    f"  bucket={row['bucket']} "
                    f"asset_total={_money(row['asset_total'])} "
                    f"liability_total={_money(row['liability_total'])} "
                    f"net_worth={_money(row['net_worth'])}"
                )

        print()
        print("verify_net_worth_timeseries: PASS")


if __name__ == "__main__":
    asyncio.run(_run())
