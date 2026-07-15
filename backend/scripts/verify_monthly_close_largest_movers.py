from __future__ import annotations

import asyncio
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from db import SessionLocal
from services.analytics import monthly_close_executive_summary, monthly_close_largest_movers

CENT = Decimal("0.01")
R6 = Decimal("0.000001")


def _q(value: str | Decimal) -> Decimal:
    decimal_value = value if isinstance(value, Decimal) else Decimal(str(value))
    return decimal_value.quantize(CENT)


def _r(value: str | Decimal) -> Decimal:
    decimal_value = value if isinstance(value, Decimal) else Decimal(str(value))
    return decimal_value.quantize(R6)


def _assert_movers_rows(rows: list[dict], *, kind: str) -> None:
    previous_abs_delta: Decimal | None = None
    for idx, row in enumerate(rows):
        current_spend = _q(row["current_spend"])
        prior_spend = _q(row["prior_spend"])
        delta = _q(row["spend_delta"])
        if current_spend - prior_spend != delta:
            raise AssertionError(f"{kind}[{idx}] delta invariant failed")

        abs_delta = abs(delta)
        if previous_abs_delta is not None and abs_delta > previous_abs_delta:
            raise AssertionError(f"{kind} rows are not sorted by |delta| descending")
        previous_abs_delta = abs_delta

        pct = row["spend_delta_pct"]
        if pct is None:
            if prior_spend != 0:
                raise AssertionError(f"{kind}[{idx}] pct unexpectedly null")
        else:
            if prior_spend == 0:
                raise AssertionError(f"{kind}[{idx}] pct must be null when prior_spend is 0")
            expected = _r((current_spend - prior_spend) / prior_spend)
            if _r(pct) != expected:
                raise AssertionError(f"{kind}[{idx}] pct invariant failed")


async def _run() -> None:
    today = date.today()
    year = today.year
    month = today.month

    async with SessionLocal() as session:
        movers = await monthly_close_largest_movers(
            session,
            year=year,
            month=month,
            limit=200,
            include_transfers=False,
        )
        summary = await monthly_close_executive_summary(
            session,
            year=year,
            month=month,
            include_transfers=False,
        )

        category_movers = movers["category_movers"]
        tag_movers = movers["tag_movers"]

        _assert_movers_rows(category_movers, kind="category")
        _assert_movers_rows(tag_movers, kind="tag")

        category_current_sum = _q(sum((_q(row["current_spend"]) for row in category_movers), Decimal("0.00")))
        if category_current_sum != _q(summary["money_out"]):
            raise AssertionError("category current spend sum does not reconcile to executive money_out")

        print(
            f"year={year} month={month} "
            f"category_movers={len(category_movers)} tag_movers={len(tag_movers)}"
        )
        print("verify_monthly_close_largest_movers: PASS")


if __name__ == "__main__":
    asyncio.run(_run())
