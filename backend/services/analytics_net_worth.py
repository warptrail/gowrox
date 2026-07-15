from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal, Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models import Account
from services.transactions import TransactionListFilters, build_effective_rows_query

CENT = Decimal("0.01")
ZERO = Decimal("0.00")

# Canonical liability mapping for net-worth accounting statements.
LIABILITY_ACCOUNT_TYPES = frozenset({"credit", "loan", "mortgage"})


def _quantize_cent(value: Decimal | float | int | str | None) -> Decimal:
    if value is None:
        return ZERO
    decimal_value = value if isinstance(value, Decimal) else Decimal(str(value))
    return decimal_value.quantize(CENT, rounding=ROUND_HALF_UP)


def _decimal_to_money_str(value: Decimal) -> str:
    return f"{_quantize_cent(value):.2f}"


def is_liability_account_type(account_type: str | None) -> bool:
    normalized = (account_type or "").strip().lower()
    return normalized in LIABILITY_ACCOUNT_TYPES


def classify_account_type(account_type: str | None) -> Literal["asset", "liability"]:
    if is_liability_account_type(account_type):
        return "liability"
    return "asset"


async def get_net_worth_snapshot_statement(
    session: AsyncSession,
    *,
    as_of: date,
    account_ids: Sequence[int] | None = None,
) -> dict:
    effective_rows = build_effective_rows_query(
        filters=TransactionListFilters(
            end=as_of,
            include_transfers=True,
            limit=5000,
            offset=0,
        ),
        include_limit_offset=False,
    ).subquery("effective_rows")

    query = (
        select(
            Account.id.label("account_id"),
            Account.name.label("account_name"),
            Account.type.label("account_type"),
            func.coalesce(func.sum(effective_rows.c.amount), 0).label("balance"),
        )
        .select_from(Account)
        .outerjoin(effective_rows, effective_rows.c.account_id == Account.id)
        .group_by(Account.id, Account.name, Account.type)
        .order_by(func.lower(Account.name).asc(), Account.id.asc())
    )
    if account_ids is not None:
        query = query.where(Account.id.in_(list(account_ids)))

    rows = (await session.execute(query)).all()

    asset_total = ZERO
    liability_total = ZERO
    accounts: list[dict] = []

    for row in rows:
        balance = _quantize_cent(row.balance)
        account_class = classify_account_type(row.account_type)

        if account_class == "liability":
            liability_total += -balance
        else:
            asset_total += balance

        accounts.append(
            {
                "id": int(row.account_id),
                "name": row.account_name,
                "type": row.account_type,
                "class": account_class,
                "balance": balance,
            }
        )

    asset_total = _quantize_cent(asset_total)
    liability_total = _quantize_cent(liability_total)
    net_worth = _quantize_cent(asset_total - liability_total)

    return {
        "as_of": as_of,
        "asset_total": asset_total,
        "liability_total": liability_total,
        "net_worth": net_worth,
        "accounts": accounts,
    }


def serialize_net_worth_snapshot_statement(statement: dict) -> dict:
    return {
        "as_of": statement["as_of"],
        "asset_total": _decimal_to_money_str(statement["asset_total"]),
        "liability_total": _decimal_to_money_str(statement["liability_total"]),
        "net_worth": _decimal_to_money_str(statement["net_worth"]),
        "accounts": [
            {
                "id": account["id"],
                "name": account["name"],
                "type": account["type"],
                "class": account["class"],
                "balance": _decimal_to_money_str(account["balance"]),
            }
            for account in statement["accounts"]
        ],
    }


def _month_end(d: date) -> date:
    last_day = calendar.monthrange(d.year, d.month)[1]
    return date(d.year, d.month, last_day)


def _week_end_sunday(d: date) -> date:
    # Monday=0 ... Sunday=6
    return d + timedelta(days=(6 - d.weekday()))


def build_bucket_end_dates(
    *,
    start_date: date,
    end_date: date,
    bucket: Literal["day", "week", "month"],
) -> list[date]:
    if end_date < start_date:
        raise ValueError("end_date must be >= start_date")

    if bucket == "day":
        days = (end_date - start_date).days
        return [start_date + timedelta(days=offset) for offset in range(days + 1)]

    bucket_ends: list[date] = []
    cursor = start_date
    while cursor <= end_date:
        if bucket == "week":
            raw_end = _week_end_sunday(cursor)
        else:
            raw_end = _month_end(cursor)
        bucket_end = min(raw_end, end_date)
        bucket_ends.append(bucket_end)
        cursor = bucket_end + timedelta(days=1)
    return bucket_ends


async def get_net_worth_timeseries_statement(
    session: AsyncSession,
    *,
    start_date: date,
    end_date: date,
    bucket: Literal["day", "week", "month"],
    account_ids: Sequence[int] | None = None,
) -> list[dict]:
    bucket_end_dates = build_bucket_end_dates(
        start_date=start_date,
        end_date=end_date,
        bucket=bucket,
    )
    rows: list[dict] = []
    for bucket_end in bucket_end_dates:
        snapshot = await get_net_worth_snapshot_statement(
            session,
            as_of=bucket_end,
            account_ids=account_ids,
        )
        rows.append(
            {
                "bucket": bucket_end.isoformat(),
                "as_of": snapshot["as_of"],
                "asset_total": snapshot["asset_total"],
                "liability_total": snapshot["liability_total"],
                "net_worth": snapshot["net_worth"],
            }
        )
    return rows


def serialize_net_worth_timeseries_statement(rows: list[dict]) -> list[dict]:
    return [
        {
            "bucket": row["bucket"],
            "as_of": row["as_of"],
            "asset_total": _decimal_to_money_str(row["asset_total"]),
            "liability_total": _decimal_to_money_str(row["liability_total"]),
            "net_worth": _decimal_to_money_str(row["net_worth"]),
        }
        for row in rows
    ]
