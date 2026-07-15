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
from models import Tag, TransactionTag
from services.analytics import cashflow_by_tag, cashflow_summary

CENT = Decimal("0.01")


def _q(value: str | Decimal) -> Decimal:
    decimal_value = value if isinstance(value, Decimal) else Decimal(str(value))
    return decimal_value.quantize(CENT)


def _pick_windows(today: date) -> list[tuple[date | None, date | None]]:
    return [
        (today - timedelta(days=30), today),
        (today - timedelta(days=180), today),
        (None, None),
    ]


async def _pick_tag_id(session) -> int | None:
    q = (
        select(Tag.id)
        .join(TransactionTag, TransactionTag.tag_id == Tag.id)
        .group_by(Tag.id)
        .order_by(func.count(TransactionTag.txn_id).desc(), Tag.id.asc())
        .limit(1)
    )
    return (await session.execute(q)).scalar_one_or_none()


async def _run() -> None:
    async with SessionLocal() as session:
        tag_id = await _pick_tag_id(session)
        if tag_id is None:
            print("No tagged transactions found; skipping by-tag verification")
            print("verify_cashflow_by_tag: PASS")
            return

        today = date.today()
        windows = _pick_windows(today)

        print(f"Running cashflow by-tag verification for tag_id={tag_id}")

        for start_date, end_date in windows:
            for flow in ("both", "inflow", "outflow"):
                summary = await cashflow_summary(
                    session,
                    start_date=start_date,
                    end_date=end_date,
                    flow=flow,
                    include_transfers=False,
                    tag_ids=[tag_id],
                )
                rows = await cashflow_by_tag(
                    session,
                    start_date=start_date,
                    end_date=end_date,
                    flow=flow,
                    include_transfers=False,
                    tag_ids=[tag_id],
                )

                if int(summary["transaction_count"]) == 0:
                    if rows:
                        raise AssertionError("expected no by-tag rows when summary count is 0")
                    print(f"window=({start_date},{end_date}) flow={flow} rows=0 count=0")
                    continue

                if len(rows) != 1:
                    raise AssertionError("expected exactly one by-tag row under single-tag filter")

                row = rows[0]
                if int(row["tag_id"]) != int(tag_id):
                    raise AssertionError("returned row tag_id does not match filter tag_id")
                if int(row["transaction_count"]) != int(summary["transaction_count"]):
                    raise AssertionError("transaction_count mismatch between summary and by-tag")
                if _q(row["inflow_total"]) != _q(summary["inflow_total"]):
                    raise AssertionError("inflow_total mismatch between summary and by-tag")
                if _q(row["outflow_total"]) != _q(summary["outflow_total"]):
                    raise AssertionError("outflow_total mismatch between summary and by-tag")
                if _q(row["net_cashflow"]) != _q(summary["net_cashflow"]):
                    raise AssertionError("net_cashflow mismatch between summary and by-tag")
                if _q(row["inflow_total"]) + _q(row["outflow_total"]) != _q(row["net_cashflow"]):
                    raise AssertionError("row-level totals invariant failed")

                print(
                    f"window=({start_date},{end_date}) flow={flow} "
                    f"rows=1 count={row['transaction_count']} net={_q(row['net_cashflow']):.2f}"
                )

        print("verify_cashflow_by_tag: PASS")


if __name__ == "__main__":
    asyncio.run(_run())
