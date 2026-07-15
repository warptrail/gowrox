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
from services.analytics import monthly_close_category_variance, monthly_close_executive_summary

CENT = Decimal("0.01")
R6 = Decimal("0.000001")


def _q(value: str | Decimal) -> Decimal:
    decimal_value = value if isinstance(value, Decimal) else Decimal(str(value))
    return decimal_value.quantize(CENT)


def _r(value: str | Decimal) -> Decimal:
    decimal_value = value if isinstance(value, Decimal) else Decimal(str(value))
    return decimal_value.quantize(R6)


def _sum_spend(rows: list[dict], key: str) -> Decimal:
    return _q(sum((_q(row[key]) for row in rows), Decimal("0.00")))


async def _run() -> None:
    today = date.today()
    year = today.year
    month = today.month

    async with SessionLocal() as session:
        summary = await monthly_close_executive_summary(
            session,
            year=year,
            month=month,
            include_transfers=False,
        )
        variance = await monthly_close_category_variance(
            session,
            year=year,
            month=month,
            include_transfers=False,
        )

        money_in = _q(summary["money_in"])
        money_out = _q(summary["money_out"])
        net = _q(summary["net_cashflow"])
        if money_in - money_out != net:
            raise AssertionError("executive invariant failed: money_in - money_out != net_cashflow")

        prior_out = _q(summary["prior_month_money_out"])
        yoy_out = _q(summary["same_month_last_year_money_out"])
        if _q(summary["money_out_delta_vs_prior_month"]) != _q(money_out - prior_out):
            raise AssertionError("money_out_delta_vs_prior_month mismatch")
        if _q(summary["money_out_delta_vs_same_month_last_year"]) != _q(money_out - yoy_out):
            raise AssertionError("money_out_delta_vs_same_month_last_year mismatch")

        prior_net = _q(summary["prior_month_net_cashflow"])
        yoy_net = _q(summary["same_month_last_year_net_cashflow"])
        if _q(summary["net_cashflow_delta_vs_prior_month"]) != _q(net - prior_net):
            raise AssertionError("net_cashflow_delta_vs_prior_month mismatch")
        if _q(summary["net_cashflow_delta_vs_same_month_last_year"]) != _q(net - yoy_net):
            raise AssertionError("net_cashflow_delta_vs_same_month_last_year mismatch")

        mom_rows = variance["mom_variance"]
        yoy_rows = variance["yoy_variance"]

        if _sum_spend(mom_rows, "current_spend") != money_out:
            raise AssertionError("mom_variance current_spend sum mismatch with money_out")
        if _sum_spend(yoy_rows, "current_spend") != money_out:
            raise AssertionError("yoy_variance current_spend sum mismatch with money_out")
        if _sum_spend(mom_rows, "comparison_spend") != prior_out:
            raise AssertionError("mom_variance comparison_spend sum mismatch with prior month money_out")
        if _sum_spend(yoy_rows, "comparison_spend") != yoy_out:
            raise AssertionError("yoy_variance comparison_spend sum mismatch with same month last year money_out")

        for row in mom_rows + yoy_rows:
            current_spend = _q(row["current_spend"])
            comparison_spend = _q(row["comparison_spend"])
            spend_delta = _q(row["spend_delta"])
            if current_spend - comparison_spend != spend_delta:
                raise AssertionError("variance row spend delta mismatch")
            if row["spend_delta_pct"] is not None:
                if comparison_spend == 0:
                    raise AssertionError("spend_delta_pct should be null when comparison_spend is 0")
                expected_ratio = _r((current_spend - comparison_spend) / comparison_spend)
                if _r(row["spend_delta_pct"]) != expected_ratio:
                    raise AssertionError("variance row spend_delta_pct mismatch")

        print(
            f"year={year} month={month} "
            f"money_in={money_in:.2f} money_out={money_out:.2f} net={net:.2f}"
        )
        print(f"mom_rows={len(mom_rows)} yoy_rows={len(yoy_rows)}")
        print("verify_monthly_close_pack: PASS")


if __name__ == "__main__":
    asyncio.run(_run())
