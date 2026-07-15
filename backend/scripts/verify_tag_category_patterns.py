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
from services.analytics import cashflow_summary, tag_category_shift, tag_category_volatility

CENT = Decimal("0.01")


def _q(value: str | Decimal) -> Decimal:
    decimal_value = value if isinstance(value, Decimal) else Decimal(str(value))
    return decimal_value.quantize(CENT)


def _r(value: str | Decimal) -> Decimal:
    decimal_value = value if isinstance(value, Decimal) else Decimal(str(value))
    return decimal_value.quantize(Decimal("0.000001"))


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
            print("No tagged transactions found; skipping pattern analytics verification")
            print("verify_tag_category_patterns: PASS")
            return

        today = date.today()
        baseline_start = today - timedelta(days=180)
        baseline_end = today - timedelta(days=91)
        comparison_start = today - timedelta(days=90)
        comparison_end = today

        print(f"Running tag-category pattern verification for tag_id={tag_id}")
        shift_rows = await tag_category_shift(
            session,
            baseline_start_date=baseline_start,
            baseline_end_date=baseline_end,
            comparison_start_date=comparison_start,
            comparison_end_date=comparison_end,
            flow="both",
            include_transfers=False,
            tag_ids=[tag_id],
        )

        baseline_sum = Decimal("0.00")
        comparison_sum = Decimal("0.00")
        for row in shift_rows:
            b = _q(row["baseline_net_cashflow"])
            c = _q(row["comparison_net_cashflow"])
            d = _q(row["net_cashflow_delta"])
            if c - b != d:
                raise AssertionError("shift delta invariant failed")
            sb = _r(row["baseline_share_of_abs_net"])
            sc = _r(row["comparison_share_of_abs_net"])
            sd = _r(row["share_of_abs_net_delta"])
            if sc - sb != sd:
                raise AssertionError("shift share delta invariant failed")
            if sb < 0 or sb > 1 or sc < 0 or sc > 1:
                raise AssertionError("shift share must be within [0, 1]")
            if int(row["tag_id"]) != int(tag_id):
                raise AssertionError("shift row tag_id does not match filter")
            baseline_sum += b
            comparison_sum += c

        baseline_summary = await cashflow_summary(
            session,
            start_date=baseline_start,
            end_date=baseline_end,
            flow="both",
            include_transfers=False,
            tag_ids=[tag_id],
        )
        comparison_summary = await cashflow_summary(
            session,
            start_date=comparison_start,
            end_date=comparison_end,
            flow="both",
            include_transfers=False,
            tag_ids=[tag_id],
        )

        if _q(baseline_summary["net_cashflow"]) != _q(baseline_sum):
            raise AssertionError("shift baseline sum does not reconcile to cashflow_summary")
        if _q(comparison_summary["net_cashflow"]) != _q(comparison_sum):
            raise AssertionError("shift comparison sum does not reconcile to cashflow_summary")

        print(
            f"shift rows={len(shift_rows)} baseline_net={baseline_sum:.2f} comparison_net={comparison_sum:.2f}"
        )

        volatility_rows = await tag_category_volatility(
            session,
            start_date=today - timedelta(days=180),
            end_date=today,
            bucket="month",
            flow="both",
            include_transfers=False,
            tag_ids=[tag_id],
        )

        for row in volatility_rows:
            if int(row["tag_id"]) != int(tag_id):
                raise AssertionError("volatility row tag_id does not match filter")
            if int(row["bucket_count"]) <= 0:
                raise AssertionError("bucket_count must be > 0")
            if int(row["active_bucket_count"]) > int(row["bucket_count"]):
                raise AssertionError("active_bucket_count cannot exceed bucket_count")
            if _q(row["stddev_net_cashflow"]) < 0:
                raise AssertionError("stddev must be >= 0")
            if _q(row["min_bucket_net_cashflow"]) > _q(row["max_bucket_net_cashflow"]):
                raise AssertionError("min_bucket_net_cashflow cannot exceed max_bucket_net_cashflow")
            if row["coeff_var_abs"] is not None and _r(row["coeff_var_abs"]) < 0:
                raise AssertionError("coeff_var_abs must be >= 0 when present")

        print(f"volatility rows={len(volatility_rows)}")
        print("verify_tag_category_patterns: PASS")


if __name__ == "__main__":
    asyncio.run(_run())
