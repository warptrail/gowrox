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
from services.analytics_net_worth import get_net_worth_snapshot_statement

CENT = Decimal("0.01")


def _quantize_cent(value: Decimal) -> Decimal:
    return value.quantize(CENT)


def _money(value: Decimal) -> str:
    return f"{_quantize_cent(value):.2f}"


def _assert_invariants(statement: dict) -> None:
    accounts = statement["accounts"]
    asset_sum = _quantize_cent(
        sum((row["balance"] for row in accounts if row["class"] == "asset"), Decimal("0.00"))
    )
    liability_sum = _quantize_cent(
        sum((-row["balance"] for row in accounts if row["class"] == "liability"), Decimal("0.00"))
    )
    expected_net_worth = _quantize_cent(statement["asset_total"] - statement["liability_total"])

    if statement["net_worth"] != expected_net_worth:
        raise AssertionError(
            f"net_worth invariant failed: {statement['net_worth']} != {expected_net_worth}"
        )
    if statement["asset_total"] != asset_sum:
        raise AssertionError(
            f"asset_total invariant failed: {statement['asset_total']} != {asset_sum}"
        )
    if statement["liability_total"] != liability_sum:
        raise AssertionError(
            f"liability_total invariant failed: {statement['liability_total']} != {liability_sum}"
        )


def _pick_dates(*, today: date, min_txn_date: date | None) -> list[date]:
    candidates = [today, today - timedelta(days=30)]
    if min_txn_date is not None:
        candidates.append(min_txn_date)
    else:
        candidates.append(today - timedelta(days=365))

    unique: list[date] = []
    seen: set[date] = set()
    for item in candidates:
        if item in seen:
            continue
        seen.add(item)
        unique.append(item)

    if not any(item < today for item in unique):
        unique.append(today - timedelta(days=1))

    return unique[:3]


async def _run() -> None:
    async with SessionLocal() as session:
        today = date.today()
        min_txn_date = (
            await session.execute(select(func.min(Transaction.date)))
        ).scalar_one_or_none()
        check_dates = _pick_dates(today=today, min_txn_date=min_txn_date)

        print("Running net-worth snapshot verification")
        print(f"Dates: {[d.isoformat() for d in check_dates]}")

        for as_of in check_dates:
            statement = await get_net_worth_snapshot_statement(session, as_of=as_of)
            _assert_invariants(statement)

            print()
            print(f"as_of={as_of.isoformat()}")
            print(
                "totals: "
                f"asset_total={_money(statement['asset_total'])} "
                f"liability_total={_money(statement['liability_total'])} "
                f"net_worth={_money(statement['net_worth'])}"
            )

            preview_limit = 5
            print(f"accounts_preview(first_{preview_limit}):")
            for row in statement["accounts"][:preview_limit]:
                print(
                    f"  id={row['id']} "
                    f"name={row['name']} "
                    f"type={row['type']} "
                    f"class={row['class']} "
                    f"balance={_money(row['balance'])}"
                )

        print()
        print("verify_net_worth_snapshot: PASS")


if __name__ == "__main__":
    asyncio.run(_run())
