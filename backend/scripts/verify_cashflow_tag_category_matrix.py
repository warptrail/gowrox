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
from services.analytics import cashflow_summary, cashflow_tag_category_matrix

CENT = Decimal("0.01")


def _q(value: str | Decimal) -> Decimal:
    decimal_value = value if isinstance(value, Decimal) else Decimal(str(value))
    return decimal_value.quantize(CENT)


async def _pick_tag_id(session) -> int | None:
    q = (
        select(Tag.id)
        .join(TransactionTag, TransactionTag.tag_id == Tag.id)
        .group_by(Tag.id)
        .order_by(func.count(TransactionTag.txn_id).desc(), Tag.id.asc())
        .limit(1)
    )
    return (await session.execute(q)).scalar_one_or_none()


def _pick_windows(today: date) -> list[tuple[date | None, date | None]]:
    return [
        (today - timedelta(days=30), today),
        (today - timedelta(days=180), today),
        (None, None),
    ]


async def _run() -> None:
    async with SessionLocal() as session:
        tag_id = await _pick_tag_id(session)
        if tag_id is None:
            print("No tagged transactions found; skipping tag-category-matrix verification")
            print("verify_cashflow_tag_category_matrix: PASS")
            return

        print(f"Running cashflow tag-category-matrix verification for tag_id={tag_id}")

        for start_date, end_date in _pick_windows(date.today()):
            for flow in ("both", "inflow", "outflow"):
                summary = await cashflow_summary(
                    session,
                    start_date=start_date,
                    end_date=end_date,
                    flow=flow,
                    include_transfers=False,
                    tag_ids=[tag_id],
                )
                rows = await cashflow_tag_category_matrix(
                    session,
                    start_date=start_date,
                    end_date=end_date,
                    flow=flow,
                    include_transfers=False,
                    tag_ids=[tag_id],
                )

                rows_count = sum(int(row["transaction_count"]) for row in rows)
                rows_inflow = _q(sum((_q(row["inflow_total"]) for row in rows), Decimal("0.00")))
                rows_outflow = _q(sum((_q(row["outflow_total"]) for row in rows), Decimal("0.00")))
                rows_net = _q(sum((_q(row["net_cashflow"]) for row in rows), Decimal("0.00")))

                if rows_count != int(summary["transaction_count"]):
                    raise AssertionError("transaction_count mismatch between summary and matrix")
                if rows_inflow != _q(summary["inflow_total"]):
                    raise AssertionError("inflow_total mismatch between summary and matrix")
                if rows_outflow != _q(summary["outflow_total"]):
                    raise AssertionError("outflow_total mismatch between summary and matrix")
                if rows_net != _q(summary["net_cashflow"]):
                    raise AssertionError("net_cashflow mismatch between summary and matrix")

                for row in rows:
                    if int(row["tag_id"]) != int(tag_id):
                        raise AssertionError("row tag_id does not match filter tag_id")
                    if _q(row["inflow_total"]) + _q(row["outflow_total"]) != _q(row["net_cashflow"]):
                        raise AssertionError("row-level invariant failed")

                print(
                    f"window=({start_date},{end_date}) flow={flow} "
                    f"rows={len(rows)} count={rows_count} net={rows_net:.2f}"
                )

        print("verify_cashflow_tag_category_matrix: PASS")


if __name__ == "__main__":
    asyncio.run(_run())
