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
from services.analytics import cashflow_summary

CENT = Decimal("0.01")


def _q(value: str | Decimal) -> Decimal:
    decimal_value = value if isinstance(value, Decimal) else Decimal(str(value))
    return decimal_value.quantize(CENT)


def _money(value: str | Decimal) -> str:
    return f"{_q(value):.2f}"


def _assert_invariants(payload: dict) -> None:
    inflow = _q(payload["inflow_total"])
    outflow = _q(payload["outflow_total"])
    net = _q(payload["net_cashflow"])
    if inflow + outflow != net:
        raise AssertionError(
            f"invariant failed: inflow({inflow}) + outflow({outflow}) != net({net})"
        )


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


async def _run() -> None:
    async with SessionLocal() as session:
        today = date.today()
        min_txn_date = (
            await session.execute(select(func.min(Transaction.date)))
        ).scalar_one_or_none()
        windows = _pick_windows(today, min_txn_date)

        print("Running cashflow summary verification")
        print(
            "windows:",
            [
                (
                    start.isoformat() if start else None,
                    end.isoformat() if end else None,
                )
                for start, end in windows
            ],
        )

        for start_date, end_date in windows:
            both = await cashflow_summary(
                session,
                start_date=start_date,
                end_date=end_date,
                flow="both",
                include_transfers=False,
            )
            inflow_only = await cashflow_summary(
                session,
                start_date=start_date,
                end_date=end_date,
                flow="inflow",
                include_transfers=False,
            )
            outflow_only = await cashflow_summary(
                session,
                start_date=start_date,
                end_date=end_date,
                flow="outflow",
                include_transfers=False,
            )

            _assert_invariants(both)
            _assert_invariants(inflow_only)
            _assert_invariants(outflow_only)

            if _q(both["inflow_total"]) != _q(inflow_only["inflow_total"]):
                raise AssertionError("inflow mismatch between flow=both and flow=inflow")
            if _q(both["outflow_total"]) != _q(outflow_only["outflow_total"]):
                raise AssertionError("outflow mismatch between flow=both and flow=outflow")

            print()
            print(
                f"window=({start_date},{end_date}) "
                f"count={both['transaction_count']} "
                f"inflow={_money(both['inflow_total'])} "
                f"outflow={_money(both['outflow_total'])} "
                f"net={_money(both['net_cashflow'])}"
            )

        print()
        print("verify_cashflow_summary: PASS")


if __name__ == "__main__":
    asyncio.run(_run())
