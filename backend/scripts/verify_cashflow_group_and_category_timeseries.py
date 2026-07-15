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
from services.analytics import cashflow_by_category_timeseries, cashflow_by_group, cashflow_summary

CENT = Decimal("0.01")
R6 = Decimal("0.000001")


def _q(value: str | Decimal) -> Decimal:
    decimal_value = value if isinstance(value, Decimal) else Decimal(str(value))
    return decimal_value.quantize(CENT)


def _r(value: str | Decimal) -> Decimal:
    decimal_value = value if isinstance(value, Decimal) else Decimal(str(value))
    return decimal_value.quantize(R6)


async def _run() -> None:
    async with SessionLocal() as session:
        today = date.today()
        min_txn_date = (
            await session.execute(select(func.min(Transaction.date)))
        ).scalar_one_or_none()

        start_date = (today - timedelta(days=30)) if min_txn_date is None else max(min_txn_date, today - timedelta(days=30))
        end_date = today

        summary = await cashflow_summary(
            session,
            start_date=start_date,
            end_date=end_date,
            flow="both",
            include_transfers=False,
        )
        group_rows = await cashflow_by_group(
            session,
            start_date=start_date,
            end_date=end_date,
            flow="both",
            include_transfers=False,
        )

        group_count = sum(int(row["transaction_count"]) for row in group_rows)
        group_inflow = _q(sum((_q(row["inflow_total"]) for row in group_rows), Decimal("0.00")))
        group_outflow = _q(sum((_q(row["outflow_total"]) for row in group_rows), Decimal("0.00")))
        group_net = _q(sum((_q(row["net_cashflow"]) for row in group_rows), Decimal("0.00")))

        if group_count != int(summary["transaction_count"]):
            raise AssertionError("by-group count does not reconcile to summary")
        if group_inflow != _q(summary["inflow_total"]):
            raise AssertionError("by-group inflow does not reconcile to summary")
        if group_outflow != _q(summary["outflow_total"]):
            raise AssertionError("by-group outflow does not reconcile to summary")
        if group_net != _q(summary["net_cashflow"]):
            raise AssertionError("by-group net does not reconcile to summary")

        total_inflow = _q(summary["inflow_total"])
        total_outflow_abs = abs(_q(summary["outflow_total"]))
        inflow_share_sum = _r(sum((_r(row["inflow_share"]) for row in group_rows), Decimal("0.000000")))
        outflow_share_sum = _r(sum((_r(row["outflow_share"]) for row in group_rows), Decimal("0.000000")))

        if total_inflow == 0:
            if inflow_share_sum != Decimal("0.000000"):
                raise AssertionError("inflow_share sum must be 0 when inflow total is 0")
        else:
            if abs(inflow_share_sum - Decimal("1.000000")) > Decimal("0.000010"):
                raise AssertionError("inflow_share sum must be ~1")

        if total_outflow_abs == 0:
            if outflow_share_sum != Decimal("0.000000"):
                raise AssertionError("outflow_share sum must be 0 when outflow total is 0")
        else:
            if abs(outflow_share_sum - Decimal("1.000000")) > Decimal("0.000010"):
                raise AssertionError("outflow_share sum must be ~1")

        ts_rows = await cashflow_by_category_timeseries(
            session,
            start_date=start_date,
            end_date=end_date,
            bucket="day",
            flow="both",
            include_transfers=False,
        )

        by_day: dict[date, list[dict]] = {}
        for row in ts_rows:
            day = row["period_end"]
            by_day.setdefault(day, []).append(row)

        # Reconcile each bucket to same-day summary
        cursor = start_date
        while cursor <= end_date:
            day_rows = by_day.get(cursor, [])
            day_summary = await cashflow_summary(
                session,
                start_date=cursor,
                end_date=cursor,
                flow="both",
                include_transfers=False,
            )
            day_count = sum(int(r["transaction_count"]) for r in day_rows)
            day_inflow = _q(sum((_q(r["inflow_total"]) for r in day_rows), Decimal("0.00")))
            day_outflow = _q(sum((_q(r["outflow_total"]) for r in day_rows), Decimal("0.00")))
            day_net = _q(sum((_q(r["net_cashflow"]) for r in day_rows), Decimal("0.00")))

            if day_count != int(day_summary["transaction_count"]):
                raise AssertionError(f"timeseries count mismatch for {cursor}")
            if day_inflow != _q(day_summary["inflow_total"]):
                raise AssertionError(f"timeseries inflow mismatch for {cursor}")
            if day_outflow != _q(day_summary["outflow_total"]):
                raise AssertionError(f"timeseries outflow mismatch for {cursor}")
            if day_net != _q(day_summary["net_cashflow"]):
                raise AssertionError(f"timeseries net mismatch for {cursor}")

            cursor += timedelta(days=1)

        print(
            f"window=({start_date},{end_date}) "
            f"groups={len(group_rows)} day_rows={len(ts_rows)}"
        )
        print("verify_cashflow_group_and_category_timeseries: PASS")


if __name__ == "__main__":
    asyncio.run(_run())
