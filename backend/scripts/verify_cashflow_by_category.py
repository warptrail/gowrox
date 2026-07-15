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
from services.analytics import cashflow_by_category, cashflow_summary

CENT = Decimal("0.01")


def _q(value: str | Decimal) -> Decimal:
    decimal_value = value if isinstance(value, Decimal) else Decimal(str(value))
    return decimal_value.quantize(CENT)


def _pick_windows(today: date, min_txn_date: date | None) -> list[tuple[date | None, date | None]]:
    if min_txn_date is None:
        return [
            (today - timedelta(days=30), today),
            (today - timedelta(days=90), today),
            (None, None),
        ]
    return [
        (max(min_txn_date, today - timedelta(days=30)), today),
        (max(min_txn_date, today - timedelta(days=180)), today),
        (min_txn_date, today),
    ]


def _sum_rows(rows: list[dict], key: str) -> Decimal:
    return _q(sum((_q(row[key]) for row in rows), Decimal("0.00")))


async def _run() -> None:
    async with SessionLocal() as session:
        today = date.today()
        min_txn_date = (
            await session.execute(select(func.min(Transaction.date)))
        ).scalar_one_or_none()
        windows = _pick_windows(today, min_txn_date)

        print("Running cashflow by-category verification")

        for start_date, end_date in windows:
            for flow in ("both", "inflow", "outflow"):
                summary = await cashflow_summary(
                    session,
                    start_date=start_date,
                    end_date=end_date,
                    flow=flow,
                    include_transfers=False,
                )
                rows = await cashflow_by_category(
                    session,
                    start_date=start_date,
                    end_date=end_date,
                    flow=flow,
                    include_transfers=False,
                )

                rows_count = sum(row["transaction_count"] for row in rows)
                rows_inflow = _sum_rows(rows, "inflow_total")
                rows_outflow = _sum_rows(rows, "outflow_total")
                rows_net = _sum_rows(rows, "net_cashflow")

                if rows_count != int(summary["transaction_count"]):
                    raise AssertionError("transaction_count mismatch between summary and by-category")
                if rows_inflow != _q(summary["inflow_total"]):
                    raise AssertionError("inflow_total mismatch between summary and by-category")
                if rows_outflow != _q(summary["outflow_total"]):
                    raise AssertionError("outflow_total mismatch between summary and by-category")
                if rows_net != _q(summary["net_cashflow"]):
                    raise AssertionError("net_cashflow mismatch between summary and by-category")
                if rows_inflow + rows_outflow != rows_net:
                    raise AssertionError("row-level totals invariant failed")

                print(
                    f"window=({start_date},{end_date}) flow={flow} "
                    f"rows={len(rows)} count={rows_count} net={rows_net:.2f}"
                )

        print("verify_cashflow_by_category: PASS")


if __name__ == "__main__":
    asyncio.run(_run())
