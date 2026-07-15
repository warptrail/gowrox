from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal, Sequence

from sqlalchemy import Integer, String, and_, case, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models import (
    Account,
    Category,
    Group,
    Tag,
    Transaction,
    TransactionCategory,
    TransactionDescriptionOverlay,
    TransactionSplit,
    TransactionSplitGroup,
    TransactionTag,
)
from services.transactions import (
    TransactionListFilters,
    build_effective_rows_query,
    build_transactions_query,
)


def _first_day_of_month(d: date) -> date:
    return d.replace(day=1)


def _first_day_next_month(d: date) -> date:
    if d.month == 12:
        return date(d.year + 1, 1, 1)
    return date(d.year, d.month + 1, 1)


def resolve_period(*, start: date | None, end: date | None, period: str | None) -> tuple[date, date]:
    """
    Returns (start_inclusive, end_exclusive) using half-open interval [start, end).

    Precedence:
      1) If period is provided, it wins.
      2) Else start/end must both be provided.
    """
    today = date.today()

    if period:
        p = period.strip().lower()

        if p == "this_month":
            s = _first_day_of_month(today)
            e = _first_day_next_month(today)
            return s, e

        if p == "last_month":
            this_month = _first_day_of_month(today)
            last_month_end = this_month
            last_month_start = _first_day_of_month(last_month_end - timedelta(days=1))
            return last_month_start, last_month_end

        if p == "ytd":
            return date(today.year, 1, 1), date(today.year + 1, 1, 1)

        if p.startswith("year_"):
            year = int(p.split("_", 1)[1])
            return date(year, 1, 1), date(year + 1, 1, 1)

        raise ValueError(f"Unknown period preset: {period!r}")

    if start is None or end is None:
        raise ValueError("Provide either period=... or both start=YYYY-MM-DD and end=YYYY-MM-DD")

    if end <= start:
        raise ValueError("end must be after start")

    return start, end


async def taxonomy_count(
    session: AsyncSession,
    *,
    group: str,
    category: str,
    start: date,
    end: date,
    tags: Sequence[str] | None = None,  # reserved for future use
) -> int:
    """
    Count txns within [start, end) assigned to (group, category).

    `tags` is accepted for forward compatibility but ignored until tags exist in DB.
    """
    _ = tags  # intentionally unused for now

    effective_rows = build_effective_rows_query(
        filters=TransactionListFilters(
            start=start,
            include_transfers=True,
            limit=5000,
            offset=0,
        ),
        include_limit_offset=False,
    ).subquery("effective_rows")

    q = (
        select(func.count())
        .select_from(effective_rows)
        .where(effective_rows.c.group_name == group)
        .where(effective_rows.c.category_name == category)
        .where(effective_rows.c.date < end)
    )
    return int((await session.execute(q)).scalar_one())


async def transaction_counts_by_category(
    session: AsyncSession,
    *,
    filters: TransactionListFilters,
    include_zero: bool = False,
    include_uncategorized: bool = False,
) -> list[dict]:
    if filters.splits_mode == "effective" and not filters.include_base_if_split:
        filtered_rows_query = build_effective_rows_query(
            filters=filters,
            include_limit_offset=False,
        ).order_by(None)
    else:
        filtered_rows_query = build_transactions_query(
            filters=filters,
            include_limit_offset=False,
        ).order_by(None)
    filtered_rows = filtered_rows_query.subquery("filtered_rows")

    category_counts = (
        select(
            filtered_rows.c.category_id.label("category_id"),
            func.count().label("transaction_count"),
        )
        .group_by(filtered_rows.c.category_id)
        .subquery("category_counts")
    )

    if include_zero:
        categorized_rows = (
            select(
                Category.id.label("category_id"),
                Category.name.label("category_name"),
                Group.id.label("group_id"),
                Group.name.label("group_name"),
                func.coalesce(category_counts.c.transaction_count, 0).label(
                    "transaction_count"
                ),
            )
            .select_from(Category)
            .join(Group, Group.id == Category.group_id)
            .outerjoin(category_counts, category_counts.c.category_id == Category.id)
        )
        if filters.group_id is not None:
            categorized_rows = categorized_rows.where(Category.group_id == filters.group_id)
        if filters.category_id is not None:
            categorized_rows = categorized_rows.where(Category.id == filters.category_id)
    else:
        categorized_rows = (
            select(
                Category.id.label("category_id"),
                Category.name.label("category_name"),
                Group.id.label("group_id"),
                Group.name.label("group_name"),
                category_counts.c.transaction_count.label("transaction_count"),
            )
            .select_from(category_counts)
            .join(Category, Category.id == category_counts.c.category_id)
            .join(Group, Group.id == Category.group_id)
            .where(category_counts.c.transaction_count > 0)
        )

    if include_uncategorized:
        uncategorized_count = func.coalesce(
            select(category_counts.c.transaction_count)
            .where(category_counts.c.category_id.is_(None))
            .scalar_subquery(),
            0,
        )
        uncategorized_row = select(
            literal(None, type_=Integer).label("category_id"),
            literal("Uncategorized").label("category_name"),
            literal(None, type_=Integer).label("group_id"),
            literal(None, type_=String).label("group_name"),
            uncategorized_count.label("transaction_count"),
        )
        result_rows = categorized_rows.union_all(uncategorized_row).subquery("result_rows")
        q = (
            select(
                result_rows.c.category_id,
                result_rows.c.category_name,
                result_rows.c.group_id,
                result_rows.c.group_name,
                result_rows.c.transaction_count,
            )
            .order_by(
                result_rows.c.transaction_count.desc(),
                result_rows.c.category_name.asc(),
            )
        )
    else:
        result_rows = categorized_rows.subquery("result_rows")
        q = (
            select(
                result_rows.c.category_id,
                result_rows.c.category_name,
                result_rows.c.group_id,
                result_rows.c.group_name,
                result_rows.c.transaction_count,
            )
            .order_by(
                result_rows.c.transaction_count.desc(),
                result_rows.c.category_name.asc(),
            )
        )

    rows = (await session.execute(q)).mappings().all()
    return [
        {
            "category_id": row["category_id"],
            "category_name": row["category_name"],
            "group_id": row["group_id"],
            "group_name": row["group_name"],
            "transaction_count": int(row["transaction_count"]),
        }
        for row in rows
    ]


def _money_str(value: Decimal | int | float | None) -> str:
    decimal_value = Decimal("0.00") if value is None else Decimal(str(value))
    return f"{decimal_value.quantize(Decimal('0.01')):.2f}"


def _ratio_str(value: Decimal | int | float | None) -> str:
    decimal_value = Decimal("0.000000") if value is None else Decimal(str(value))
    return f"{decimal_value.quantize(Decimal('0.000001')):.6f}"


def _build_cashflow_effective_rows_subquery(
    *,
    start_date: date | None,
    end_date: date | None,
    account_ids: list[int] | None,
    flow: Literal["both", "inflow", "outflow"],
    include_transfers: bool,
    category_ids: list[int] | None,
    group_ids: list[int] | None,
    tag_ids: list[int] | None,
):
    effective_rows_query = build_effective_rows_query(
        filters=TransactionListFilters(
            start=start_date,
            end=end_date,
            flow=flow,
            include_transfers=include_transfers,
            limit=5000,
            offset=0,
        ),
        include_limit_offset=False,
    ).order_by(None)

    effective_rows = effective_rows_query.subquery("effective_rows")
    q = select(effective_rows).select_from(effective_rows)

    if account_ids:
        q = q.where(effective_rows.c.account_id.in_(account_ids))
    if category_ids:
        q = q.where(effective_rows.c.category_id.in_(category_ids))
    if group_ids:
        q = q.where(effective_rows.c.group_id.in_(group_ids))
    if tag_ids:
        tagged_txn_ids = (
            select(TransactionTag.txn_id)
            .where(TransactionTag.tag_id.in_(tag_ids))
            .distinct()
        )
        q = q.where(effective_rows.c.id.in_(tagged_txn_ids))

    return q.subquery("cashflow_rows")


async def cashflow_summary(
    session: AsyncSession,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    account_ids: list[int] | None = None,
    flow: Literal["both", "inflow", "outflow"] = "both",
    include_transfers: bool = False,
    category_ids: list[int] | None = None,
    group_ids: list[int] | None = None,
    tag_ids: list[int] | None = None,
) -> dict:
    cashflow_rows = _build_cashflow_effective_rows_subquery(
        start_date=start_date,
        end_date=end_date,
        account_ids=account_ids,
        flow=flow,
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )

    q = select(
        func.count().label("transaction_count"),
        func.coalesce(
            func.sum(
                case((cashflow_rows.c.amount > 0, cashflow_rows.c.amount), else_=0)
            ),
            0,
        ).label("inflow_total"),
        func.coalesce(
            func.sum(
                case((cashflow_rows.c.amount < 0, cashflow_rows.c.amount), else_=0)
            ),
            0,
        ).label("outflow_total"),
        func.coalesce(func.sum(cashflow_rows.c.amount), 0).label("net_cashflow"),
    ).select_from(cashflow_rows)

    row = (await session.execute(q)).one()
    return {
        "start_date": start_date,
        "end_date": end_date,
        "flow": flow,
        "include_transfers": include_transfers,
        "transaction_count": int(row.transaction_count or 0),
        "inflow_total": _money_str(row.inflow_total),
        "outflow_total": _money_str(row.outflow_total),
        "net_cashflow": _money_str(row.net_cashflow),
    }


async def cashflow_by_category(
    session: AsyncSession,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    account_ids: list[int] | None = None,
    flow: Literal["both", "inflow", "outflow"] = "both",
    include_transfers: bool = False,
    category_ids: list[int] | None = None,
    group_ids: list[int] | None = None,
    tag_ids: list[int] | None = None,
) -> list[dict]:
    cashflow_rows = _build_cashflow_effective_rows_subquery(
        start_date=start_date,
        end_date=end_date,
        account_ids=account_ids,
        flow=flow,
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )

    q = (
        select(
            cashflow_rows.c.category_id.label("category_id"),
            cashflow_rows.c.category_name.label("category_name"),
            cashflow_rows.c.group_id.label("group_id"),
            cashflow_rows.c.group_name.label("group_name"),
            func.count().label("transaction_count"),
            func.coalesce(
                func.sum(case((cashflow_rows.c.amount > 0, cashflow_rows.c.amount), else_=0)),
                0,
            ).label("inflow_total"),
            func.coalesce(
                func.sum(case((cashflow_rows.c.amount < 0, cashflow_rows.c.amount), else_=0)),
                0,
            ).label("outflow_total"),
            func.coalesce(func.sum(cashflow_rows.c.amount), 0).label("net_cashflow"),
        )
        .select_from(cashflow_rows)
        .group_by(
            cashflow_rows.c.category_id,
            cashflow_rows.c.category_name,
            cashflow_rows.c.group_id,
            cashflow_rows.c.group_name,
        )
        .order_by(
            cashflow_rows.c.group_name.asc().nulls_last(),
            cashflow_rows.c.category_name.asc().nulls_last(),
            cashflow_rows.c.category_id.asc().nulls_last(),
        )
    )

    rows = (await session.execute(q)).mappings().all()
    return [
        {
            "category_id": row["category_id"],
            "category_name": row["category_name"],
            "group_id": row["group_id"],
            "group_name": row["group_name"],
            "transaction_count": int(row["transaction_count"] or 0),
            "inflow_total": _money_str(row["inflow_total"]),
            "outflow_total": _money_str(row["outflow_total"]),
            "net_cashflow": _money_str(row["net_cashflow"]),
        }
        for row in rows
    ]


async def cashflow_by_group(
    session: AsyncSession,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    account_ids: list[int] | None = None,
    flow: Literal["both", "inflow", "outflow"] = "both",
    include_transfers: bool = False,
    category_ids: list[int] | None = None,
    group_ids: list[int] | None = None,
    tag_ids: list[int] | None = None,
) -> list[dict]:
    cashflow_rows = _build_cashflow_effective_rows_subquery(
        start_date=start_date,
        end_date=end_date,
        account_ids=account_ids,
        flow=flow,
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )

    q = (
        select(
            cashflow_rows.c.group_id.label("group_id"),
            cashflow_rows.c.group_name.label("group_name"),
            func.count().label("transaction_count"),
            func.coalesce(
                func.sum(case((cashflow_rows.c.amount > 0, cashflow_rows.c.amount), else_=0)),
                0,
            ).label("inflow_total"),
            func.coalesce(
                func.sum(case((cashflow_rows.c.amount < 0, cashflow_rows.c.amount), else_=0)),
                0,
            ).label("outflow_total"),
            func.coalesce(func.sum(cashflow_rows.c.amount), 0).label("net_cashflow"),
        )
        .select_from(cashflow_rows)
        .group_by(cashflow_rows.c.group_id, cashflow_rows.c.group_name)
        .order_by(
            cashflow_rows.c.group_name.asc().nulls_last(),
            cashflow_rows.c.group_id.asc().nulls_last(),
        )
    )

    rows = (await session.execute(q)).mappings().all()
    inflow_grand_total = sum((Decimal(str(row["inflow_total"] or 0)) for row in rows), Decimal("0.00"))
    outflow_abs_grand_total = sum(
        (abs(Decimal(str(row["outflow_total"] or 0))) for row in rows), Decimal("0.00")
    )

    payload: list[dict] = []
    for row in rows:
        inflow_total = Decimal(str(row["inflow_total"] or 0))
        outflow_total = Decimal(str(row["outflow_total"] or 0))
        inflow_share = (
            Decimal("0.00") if inflow_grand_total == 0 else inflow_total / inflow_grand_total
        )
        outflow_share = (
            Decimal("0.00")
            if outflow_abs_grand_total == 0
            else abs(outflow_total) / outflow_abs_grand_total
        )
        payload.append(
            {
                "group_id": row["group_id"],
                "group_name": row["group_name"],
                "transaction_count": int(row["transaction_count"] or 0),
                "inflow_total": _money_str(inflow_total),
                "outflow_total": _money_str(outflow_total),
                "net_cashflow": _money_str(row["net_cashflow"]),
                "inflow_share": _ratio_str(inflow_share),
                "outflow_share": _ratio_str(outflow_share),
            }
        )
    return payload


async def _cashflow_by_category_raw(
    session: AsyncSession,
    *,
    start_date: date,
    end_date: date,
    account_ids: list[int] | None,
    flow: Literal["both", "inflow", "outflow"],
    include_transfers: bool,
    category_ids: list[int] | None,
    group_ids: list[int] | None,
    tag_ids: list[int] | None,
) -> list[dict]:
    cashflow_rows = _build_cashflow_effective_rows_subquery(
        start_date=start_date,
        end_date=end_date,
        account_ids=account_ids,
        flow=flow,
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )

    q = (
        select(
            cashflow_rows.c.category_id.label("category_id"),
            cashflow_rows.c.category_name.label("category_name"),
            cashflow_rows.c.group_id.label("group_id"),
            cashflow_rows.c.group_name.label("group_name"),
            func.count().label("transaction_count"),
            func.coalesce(
                func.sum(case((cashflow_rows.c.amount > 0, cashflow_rows.c.amount), else_=0)),
                0,
            ).label("inflow_total"),
            func.coalesce(
                func.sum(case((cashflow_rows.c.amount < 0, cashflow_rows.c.amount), else_=0)),
                0,
            ).label("outflow_total"),
            func.coalesce(func.sum(cashflow_rows.c.amount), 0).label("net_cashflow"),
        )
        .select_from(cashflow_rows)
        .group_by(
            cashflow_rows.c.category_id,
            cashflow_rows.c.category_name,
            cashflow_rows.c.group_id,
            cashflow_rows.c.group_name,
        )
        .order_by(
            cashflow_rows.c.group_name.asc().nulls_last(),
            cashflow_rows.c.category_name.asc().nulls_last(),
            cashflow_rows.c.category_id.asc().nulls_last(),
        )
    )
    rows = (await session.execute(q)).mappings().all()
    return [
        {
            "category_id": row["category_id"],
            "category_name": row["category_name"],
            "group_id": row["group_id"],
            "group_name": row["group_name"],
            "transaction_count": int(row["transaction_count"] or 0),
            "inflow_total": Decimal(str(row["inflow_total"] or 0)),
            "outflow_total": Decimal(str(row["outflow_total"] or 0)),
            "net_cashflow": Decimal(str(row["net_cashflow"] or 0)),
        }
        for row in rows
    ]


def _bucket_windows(
    *,
    start_date: date,
    end_date: date,
    bucket: Literal["day", "week", "month"],
) -> list[tuple[date, date]]:
    bucket_ends = _bucket_end_dates(start_date=start_date, end_date=end_date, bucket=bucket)
    windows: list[tuple[date, date]] = []
    previous_end: date | None = None
    for bucket_end in bucket_ends:
        bucket_start = start_date if previous_end is None else previous_end + timedelta(days=1)
        windows.append((bucket_start, bucket_end))
        previous_end = bucket_end
    return windows


async def cashflow_by_category_timeseries(
    session: AsyncSession,
    *,
    start_date: date,
    end_date: date,
    bucket: Literal["day", "week", "month"] = "month",
    account_ids: list[int] | None = None,
    flow: Literal["both", "inflow", "outflow"] = "both",
    include_transfers: bool = False,
    category_ids: list[int] | None = None,
    group_ids: list[int] | None = None,
    tag_ids: list[int] | None = None,
) -> list[dict]:
    windows = _bucket_windows(start_date=start_date, end_date=end_date, bucket=bucket)
    payload: list[dict] = []

    for bucket_start, bucket_end in windows:
        rows = await _cashflow_by_category_raw(
            session,
            start_date=bucket_start,
            end_date=bucket_end,
            account_ids=account_ids,
            flow=flow,
            include_transfers=include_transfers,
            category_ids=category_ids,
            group_ids=group_ids,
            tag_ids=tag_ids,
        )
        bucket_inflow_total = sum((row["inflow_total"] for row in rows), Decimal("0.00"))
        bucket_outflow_abs_total = sum((abs(row["outflow_total"]) for row in rows), Decimal("0.00"))

        for row in rows:
            inflow_share = (
                Decimal("0.00")
                if bucket_inflow_total == 0
                else row["inflow_total"] / bucket_inflow_total
            )
            outflow_share = (
                Decimal("0.00")
                if bucket_outflow_abs_total == 0
                else abs(row["outflow_total"]) / bucket_outflow_abs_total
            )
            payload.append(
                {
                    "bucket": bucket_end.isoformat(),
                    "period_start": bucket_start,
                    "period_end": bucket_end,
                    "group_id": row["group_id"],
                    "group_name": row["group_name"],
                    "category_id": row["category_id"],
                    "category_name": row["category_name"],
                    "transaction_count": row["transaction_count"],
                    "inflow_total": _money_str(row["inflow_total"]),
                    "outflow_total": _money_str(row["outflow_total"]),
                    "net_cashflow": _money_str(row["net_cashflow"]),
                    "inflow_share_of_bucket": _ratio_str(inflow_share),
                    "outflow_share_of_bucket": _ratio_str(outflow_share),
                }
            )

    payload.sort(
        key=lambda row: (
            row["period_end"],
            row["group_name"] is None,
            (row["group_name"] or "").lower(),
            row["category_name"] is None,
            (row["category_name"] or "").lower(),
            row["category_id"] is None,
            row["category_id"] or -1,
        )
    )
    return payload


async def cashflow_by_tag(
    session: AsyncSession,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    account_ids: list[int] | None = None,
    flow: Literal["both", "inflow", "outflow"] = "both",
    include_transfers: bool = False,
    category_ids: list[int] | None = None,
    group_ids: list[int] | None = None,
    tag_ids: list[int] | None = None,
) -> list[dict]:
    cashflow_rows = _build_cashflow_effective_rows_subquery(
        start_date=start_date,
        end_date=end_date,
        account_ids=account_ids,
        flow=flow,
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )

    q = (
        select(
            Tag.id.label("tag_id"),
            Tag.name.label("tag_name"),
            func.count().label("transaction_count"),
            func.coalesce(
                func.sum(case((cashflow_rows.c.amount > 0, cashflow_rows.c.amount), else_=0)),
                0,
            ).label("inflow_total"),
            func.coalesce(
                func.sum(case((cashflow_rows.c.amount < 0, cashflow_rows.c.amount), else_=0)),
                0,
            ).label("outflow_total"),
            func.coalesce(func.sum(cashflow_rows.c.amount), 0).label("net_cashflow"),
        )
        .select_from(cashflow_rows)
        .join(TransactionTag, TransactionTag.txn_id == cashflow_rows.c.id)
        .join(Tag, Tag.id == TransactionTag.tag_id)
    )
    if tag_ids:
        q = q.where(Tag.id.in_(tag_ids))

    q = q.group_by(Tag.id, Tag.name).order_by(Tag.name.asc(), Tag.id.asc())

    rows = (await session.execute(q)).mappings().all()
    return [
        {
            "tag_id": int(row["tag_id"]),
            "tag_name": row["tag_name"],
            "transaction_count": int(row["transaction_count"] or 0),
            "inflow_total": _money_str(row["inflow_total"]),
            "outflow_total": _money_str(row["outflow_total"]),
            "net_cashflow": _money_str(row["net_cashflow"]),
        }
        for row in rows
    ]


async def cashflow_tag_category_matrix(
    session: AsyncSession,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    account_ids: list[int] | None = None,
    flow: Literal["both", "inflow", "outflow"] = "both",
    include_transfers: bool = False,
    category_ids: list[int] | None = None,
    group_ids: list[int] | None = None,
    tag_ids: list[int] | None = None,
) -> list[dict]:
    cashflow_rows = _build_cashflow_effective_rows_subquery(
        start_date=start_date,
        end_date=end_date,
        account_ids=account_ids,
        flow=flow,
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )

    q = (
        select(
            cashflow_rows.c.group_id.label("group_id"),
            cashflow_rows.c.group_name.label("group_name"),
            cashflow_rows.c.category_id.label("category_id"),
            cashflow_rows.c.category_name.label("category_name"),
            Tag.id.label("tag_id"),
            Tag.name.label("tag_name"),
            func.count().label("transaction_count"),
            func.coalesce(
                func.sum(case((cashflow_rows.c.amount > 0, cashflow_rows.c.amount), else_=0)),
                0,
            ).label("inflow_total"),
            func.coalesce(
                func.sum(case((cashflow_rows.c.amount < 0, cashflow_rows.c.amount), else_=0)),
                0,
            ).label("outflow_total"),
            func.coalesce(func.sum(cashflow_rows.c.amount), 0).label("net_cashflow"),
        )
        .select_from(cashflow_rows)
        .join(TransactionTag, TransactionTag.txn_id == cashflow_rows.c.id)
        .join(Tag, Tag.id == TransactionTag.tag_id)
    )
    if tag_ids:
        q = q.where(Tag.id.in_(tag_ids))

    q = q.group_by(
        cashflow_rows.c.group_id,
        cashflow_rows.c.group_name,
        cashflow_rows.c.category_id,
        cashflow_rows.c.category_name,
        Tag.id,
        Tag.name,
    ).order_by(
        cashflow_rows.c.group_name.asc().nulls_last(),
        cashflow_rows.c.category_name.asc().nulls_last(),
        cashflow_rows.c.category_id.asc().nulls_last(),
        Tag.name.asc(),
        Tag.id.asc(),
    )

    rows = (await session.execute(q)).mappings().all()
    return [
        {
            "group_id": row["group_id"],
            "group_name": row["group_name"],
            "category_id": row["category_id"],
            "category_name": row["category_name"],
            "tag_id": int(row["tag_id"]),
            "tag_name": row["tag_name"],
            "transaction_count": int(row["transaction_count"] or 0),
            "inflow_total": _money_str(row["inflow_total"]),
            "outflow_total": _money_str(row["outflow_total"]),
            "net_cashflow": _money_str(row["net_cashflow"]),
        }
        for row in rows
    ]


async def _cashflow_tag_category_rollup(
    session: AsyncSession,
    *,
    start_date: date | None,
    end_date: date | None,
    account_ids: list[int] | None,
    flow: Literal["both", "inflow", "outflow"],
    include_transfers: bool,
    category_ids: list[int] | None,
    group_ids: list[int] | None,
    tag_ids: list[int] | None,
) -> list[dict]:
    cashflow_rows = _build_cashflow_effective_rows_subquery(
        start_date=start_date,
        end_date=end_date,
        account_ids=account_ids,
        flow=flow,
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )
    q = (
        select(
            cashflow_rows.c.group_id.label("group_id"),
            cashflow_rows.c.group_name.label("group_name"),
            cashflow_rows.c.category_id.label("category_id"),
            cashflow_rows.c.category_name.label("category_name"),
            Tag.id.label("tag_id"),
            Tag.name.label("tag_name"),
            func.count().label("transaction_count"),
            func.coalesce(func.sum(cashflow_rows.c.amount), 0).label("net_cashflow"),
        )
        .select_from(cashflow_rows)
        .join(TransactionTag, TransactionTag.txn_id == cashflow_rows.c.id)
        .join(Tag, Tag.id == TransactionTag.tag_id)
    )
    if tag_ids:
        q = q.where(Tag.id.in_(tag_ids))

    q = q.group_by(
        cashflow_rows.c.group_id,
        cashflow_rows.c.group_name,
        cashflow_rows.c.category_id,
        cashflow_rows.c.category_name,
        Tag.id,
        Tag.name,
    )
    rows = (await session.execute(q)).mappings().all()
    return [
        {
            "group_id": row["group_id"],
            "group_name": row["group_name"],
            "category_id": row["category_id"],
            "category_name": row["category_name"],
            "tag_id": int(row["tag_id"]),
            "tag_name": row["tag_name"],
            "transaction_count": int(row["transaction_count"] or 0),
            "net_cashflow": Decimal(str(row["net_cashflow"] or 0)),
        }
        for row in rows
    ]


def _tag_category_key(row: dict) -> tuple[int | None, str | None, int | None, str | None, int, str]:
    return (
        row["group_id"],
        row["group_name"],
        row["category_id"],
        row["category_name"],
        row["tag_id"],
        row["tag_name"],
    )


async def tag_category_shift(
    session: AsyncSession,
    *,
    baseline_start_date: date,
    baseline_end_date: date,
    comparison_start_date: date,
    comparison_end_date: date,
    account_ids: list[int] | None = None,
    flow: Literal["both", "inflow", "outflow"] = "both",
    include_transfers: bool = False,
    category_ids: list[int] | None = None,
    group_ids: list[int] | None = None,
    tag_ids: list[int] | None = None,
) -> list[dict]:
    baseline_rows = await _cashflow_tag_category_rollup(
        session,
        start_date=baseline_start_date,
        end_date=baseline_end_date,
        account_ids=account_ids,
        flow=flow,
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )
    comparison_rows = await _cashflow_tag_category_rollup(
        session,
        start_date=comparison_start_date,
        end_date=comparison_end_date,
        account_ids=account_ids,
        flow=flow,
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )

    baseline_by_key = {_tag_category_key(row): row for row in baseline_rows}
    comparison_by_key = {_tag_category_key(row): row for row in comparison_rows}
    all_keys = set(baseline_by_key.keys()) | set(comparison_by_key.keys())

    baseline_abs_total = sum((abs(row["net_cashflow"]) for row in baseline_rows), Decimal("0.00"))
    comparison_abs_total = sum((abs(row["net_cashflow"]) for row in comparison_rows), Decimal("0.00"))

    output: list[dict] = []
    for key in all_keys:
        baseline_row = baseline_by_key.get(key)
        comparison_row = comparison_by_key.get(key)

        baseline_count = int(baseline_row["transaction_count"]) if baseline_row else 0
        comparison_count = int(comparison_row["transaction_count"]) if comparison_row else 0
        baseline_net = baseline_row["net_cashflow"] if baseline_row else Decimal("0.00")
        comparison_net = comparison_row["net_cashflow"] if comparison_row else Decimal("0.00")

        baseline_share = (
            Decimal("0.00")
            if baseline_abs_total == 0
            else abs(baseline_net) / baseline_abs_total
        )
        comparison_share = (
            Decimal("0.00")
            if comparison_abs_total == 0
            else abs(comparison_net) / comparison_abs_total
        )

        output.append(
            {
                "group_id": key[0],
                "group_name": key[1],
                "category_id": key[2],
                "category_name": key[3],
                "tag_id": key[4],
                "tag_name": key[5],
                "baseline_transaction_count": baseline_count,
                "comparison_transaction_count": comparison_count,
                "baseline_net_cashflow": _money_str(baseline_net),
                "comparison_net_cashflow": _money_str(comparison_net),
                "net_cashflow_delta": _money_str(comparison_net - baseline_net),
                "baseline_share_of_abs_net": _ratio_str(baseline_share),
                "comparison_share_of_abs_net": _ratio_str(comparison_share),
                "share_of_abs_net_delta": _ratio_str(comparison_share - baseline_share),
            }
        )

    output.sort(
        key=lambda row: (
            row["group_name"] is None,
            (row["group_name"] or "").lower(),
            row["category_name"] is None,
            (row["category_name"] or "").lower(),
            row["category_id"] is None,
            row["category_id"] or -1,
            row["tag_name"].lower(),
            row["tag_id"],
        )
    )
    return output


def _month_end(d: date) -> date:
    if d.month == 12:
        first_next = date(d.year + 1, 1, 1)
    else:
        first_next = date(d.year, d.month + 1, 1)
    return first_next - timedelta(days=1)


def _week_end_sunday(d: date) -> date:
    return d + timedelta(days=(6 - d.weekday()))


def _bucket_end_dates(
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

    values: list[date] = []
    cursor = start_date
    while cursor <= end_date:
        raw_end = _week_end_sunday(cursor) if bucket == "week" else _month_end(cursor)
        bucket_end = min(raw_end, end_date)
        values.append(bucket_end)
        cursor = bucket_end + timedelta(days=1)
    return values


async def tag_category_volatility(
    session: AsyncSession,
    *,
    start_date: date,
    end_date: date,
    bucket: Literal["day", "week", "month"] = "month",
    account_ids: list[int] | None = None,
    flow: Literal["both", "inflow", "outflow"] = "both",
    include_transfers: bool = False,
    category_ids: list[int] | None = None,
    group_ids: list[int] | None = None,
    tag_ids: list[int] | None = None,
) -> list[dict]:
    bucket_ends = _bucket_end_dates(start_date=start_date, end_date=end_date, bucket=bucket)
    if not bucket_ends:
        return []

    bucket_windows: list[tuple[date, date]] = []
    previous_end: date | None = None
    for bucket_end in bucket_ends:
        bucket_start = start_date if previous_end is None else previous_end + timedelta(days=1)
        bucket_windows.append((bucket_start, bucket_end))
        previous_end = bucket_end

    per_key_amounts: dict[
        tuple[int | None, str | None, int | None, str | None, int, str],
        list[Decimal],
    ] = {}
    per_key_counts: dict[
        tuple[int | None, str | None, int | None, str | None, int, str],
        list[int],
    ] = {}

    for index, (bucket_start, bucket_end) in enumerate(bucket_windows):
        rows = await _cashflow_tag_category_rollup(
            session,
            start_date=bucket_start,
            end_date=bucket_end,
            account_ids=account_ids,
            flow=flow,
            include_transfers=include_transfers,
            category_ids=category_ids,
            group_ids=group_ids,
            tag_ids=tag_ids,
        )
        current_map = {_tag_category_key(row): row for row in rows}
        for key in current_map:
            if key not in per_key_amounts:
                per_key_amounts[key] = [Decimal("0.00")] * len(bucket_windows)
                per_key_counts[key] = [0] * len(bucket_windows)
        for key, row in current_map.items():
            per_key_amounts[key][index] = row["net_cashflow"]
            per_key_counts[key][index] = int(row["transaction_count"])

    output: list[dict] = []
    for key, values in per_key_amounts.items():
        bucket_count = len(values)
        if bucket_count == 0:
            continue
        mean = sum(values, Decimal("0.00")) / Decimal(bucket_count)
        variance = sum(((value - mean) ** 2 for value in values), Decimal("0.00")) / Decimal(bucket_count)
        stddev = variance.sqrt() if variance >= 0 else Decimal("0.00")
        active_bucket_count = sum(1 for value in values if value != 0)
        transaction_count_total = sum(per_key_counts[key])
        coeff_var_abs: Decimal | None = None
        if mean != 0:
            coeff_var_abs = stddev / abs(mean)

        output.append(
            {
                "group_id": key[0],
                "group_name": key[1],
                "category_id": key[2],
                "category_name": key[3],
                "tag_id": key[4],
                "tag_name": key[5],
                "bucket_count": bucket_count,
                "active_bucket_count": active_bucket_count,
                "transaction_count_total": transaction_count_total,
                "mean_net_cashflow": _money_str(mean),
                "stddev_net_cashflow": _money_str(stddev),
                "coeff_var_abs": _ratio_str(coeff_var_abs) if coeff_var_abs is not None else None,
                "min_bucket_net_cashflow": _money_str(min(values)),
                "max_bucket_net_cashflow": _money_str(max(values)),
            }
        )

    output.sort(
        key=lambda row: (
            row["group_name"] is None,
            (row["group_name"] or "").lower(),
            row["category_name"] is None,
            (row["category_name"] or "").lower(),
            row["category_id"] is None,
            row["category_id"] or -1,
            row["tag_name"].lower(),
            row["tag_id"],
        )
    )
    return output


def _month_window(year: int, month: int) -> tuple[date, date]:
    if month < 1 or month > 12:
        raise ValueError("month must be between 1 and 12")
    start = date(year, month, 1)
    last_day = calendar.monthrange(year, month)[1]
    end = date(year, month, last_day)
    return start, end


def _previous_month(year: int, month: int) -> tuple[int, int]:
    if month == 1:
        return year - 1, 12
    return year, month - 1


def _same_month_last_year(year: int, month: int) -> tuple[int, int]:
    return year - 1, month


def _delta_pct_str(current: Decimal, comparison: Decimal) -> str | None:
    if comparison == 0:
        return None
    return _ratio_str((current - comparison) / comparison)


async def monthly_close_executive_summary(
    session: AsyncSession,
    *,
    year: int,
    month: int,
    account_ids: list[int] | None = None,
    include_transfers: bool = False,
    category_ids: list[int] | None = None,
    group_ids: list[int] | None = None,
    tag_ids: list[int] | None = None,
) -> dict:
    period_start, period_end = _month_window(year, month)
    pm_year, pm_month = _previous_month(year, month)
    prior_start, prior_end = _month_window(pm_year, pm_month)
    yoy_year, yoy_month = _same_month_last_year(year, month)
    yoy_start, yoy_end = _month_window(yoy_year, yoy_month)

    current = await cashflow_summary(
        session,
        start_date=period_start,
        end_date=period_end,
        account_ids=account_ids,
        flow="both",
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )
    prior = await cashflow_summary(
        session,
        start_date=prior_start,
        end_date=prior_end,
        account_ids=account_ids,
        flow="both",
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )
    yoy = await cashflow_summary(
        session,
        start_date=yoy_start,
        end_date=yoy_end,
        account_ids=account_ids,
        flow="both",
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )

    current_in = Decimal(current["inflow_total"])
    current_out_abs = abs(Decimal(current["outflow_total"]))
    current_net = Decimal(current["net_cashflow"])

    prior_in = Decimal(prior["inflow_total"])
    prior_out_abs = abs(Decimal(prior["outflow_total"]))
    prior_net = Decimal(prior["net_cashflow"])

    yoy_in = Decimal(yoy["inflow_total"])
    yoy_out_abs = abs(Decimal(yoy["outflow_total"]))
    yoy_net = Decimal(yoy["net_cashflow"])

    return {
        "year": year,
        "month": month,
        "period_start": period_start,
        "period_end": period_end,
        "money_in": _money_str(current_in),
        "money_out": _money_str(current_out_abs),
        "net_cashflow": _money_str(current_net),
        "transaction_count": int(current["transaction_count"]),
        "prior_month_money_in": _money_str(prior_in),
        "prior_month_money_out": _money_str(prior_out_abs),
        "prior_month_net_cashflow": _money_str(prior_net),
        "same_month_last_year_money_in": _money_str(yoy_in),
        "same_month_last_year_money_out": _money_str(yoy_out_abs),
        "same_month_last_year_net_cashflow": _money_str(yoy_net),
        "money_out_delta_vs_prior_month": _money_str(current_out_abs - prior_out_abs),
        "money_out_delta_vs_same_month_last_year": _money_str(current_out_abs - yoy_out_abs),
        "net_cashflow_delta_vs_prior_month": _money_str(current_net - prior_net),
        "net_cashflow_delta_vs_same_month_last_year": _money_str(current_net - yoy_net),
    }


async def _category_outflow_rollup(
    session: AsyncSession,
    *,
    start_date: date,
    end_date: date,
    account_ids: list[int] | None,
    include_transfers: bool,
    category_ids: list[int] | None,
    group_ids: list[int] | None,
    tag_ids: list[int] | None,
) -> list[dict]:
    cashflow_rows = _build_cashflow_effective_rows_subquery(
        start_date=start_date,
        end_date=end_date,
        account_ids=account_ids,
        flow="outflow",
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )
    q = (
        select(
            cashflow_rows.c.group_id.label("group_id"),
            cashflow_rows.c.group_name.label("group_name"),
            cashflow_rows.c.category_id.label("category_id"),
            cashflow_rows.c.category_name.label("category_name"),
            func.count().label("transaction_count"),
            func.coalesce(func.sum(cashflow_rows.c.amount), 0).label("net_outflow"),
        )
        .select_from(cashflow_rows)
        .group_by(
            cashflow_rows.c.group_id,
            cashflow_rows.c.group_name,
            cashflow_rows.c.category_id,
            cashflow_rows.c.category_name,
        )
    )
    rows = (await session.execute(q)).mappings().all()
    return [
        {
            "group_id": row["group_id"],
            "group_name": row["group_name"],
            "category_id": row["category_id"],
            "category_name": row["category_name"],
            "transaction_count": int(row["transaction_count"] or 0),
            "spend": abs(Decimal(str(row["net_outflow"] or 0))),
        }
        for row in rows
    ]


def _category_key(row: dict) -> tuple[int | None, str | None, int | None, str | None]:
    return (
        row["group_id"],
        row["group_name"],
        row["category_id"],
        row["category_name"],
    )


def _build_variance_rows(current_rows: list[dict], comparison_rows: list[dict]) -> list[dict]:
    current_by_key = {_category_key(row): row for row in current_rows}
    comparison_by_key = {_category_key(row): row for row in comparison_rows}
    all_keys = set(current_by_key.keys()) | set(comparison_by_key.keys())

    output: list[dict] = []
    for key in all_keys:
        current = current_by_key.get(key)
        comparison = comparison_by_key.get(key)
        current_spend = current["spend"] if current else Decimal("0.00")
        comparison_spend = comparison["spend"] if comparison else Decimal("0.00")
        delta = current_spend - comparison_spend

        output.append(
            {
                "group_id": key[0],
                "group_name": key[1],
                "category_id": key[2],
                "category_name": key[3],
                "current_spend": _money_str(current_spend),
                "comparison_spend": _money_str(comparison_spend),
                "spend_delta": _money_str(delta),
                "spend_delta_pct": _delta_pct_str(current_spend, comparison_spend),
                "current_transaction_count": int(current["transaction_count"]) if current else 0,
                "comparison_transaction_count": int(comparison["transaction_count"]) if comparison else 0,
            }
        )

    output.sort(
        key=lambda row: (
            -abs(Decimal(row["spend_delta"])),
            row["group_name"] is None,
            (row["group_name"] or "").lower(),
            row["category_name"] is None,
            (row["category_name"] or "").lower(),
            row["category_id"] is None,
            row["category_id"] or -1,
        )
    )
    return output


async def monthly_close_category_variance(
    session: AsyncSession,
    *,
    year: int,
    month: int,
    account_ids: list[int] | None = None,
    include_transfers: bool = False,
    category_ids: list[int] | None = None,
    group_ids: list[int] | None = None,
    tag_ids: list[int] | None = None,
) -> dict:
    period_start, period_end = _month_window(year, month)
    pm_year, pm_month = _previous_month(year, month)
    mom_start, mom_end = _month_window(pm_year, pm_month)
    yoy_year, yoy_month = _same_month_last_year(year, month)
    yoy_start, yoy_end = _month_window(yoy_year, yoy_month)

    current_rows = await _category_outflow_rollup(
        session,
        start_date=period_start,
        end_date=period_end,
        account_ids=account_ids,
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )
    mom_rows = await _category_outflow_rollup(
        session,
        start_date=mom_start,
        end_date=mom_end,
        account_ids=account_ids,
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )
    yoy_rows = await _category_outflow_rollup(
        session,
        start_date=yoy_start,
        end_date=yoy_end,
        account_ids=account_ids,
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )

    return {
        "year": year,
        "month": month,
        "period_start": period_start,
        "period_end": period_end,
        "mom_comparison_start": mom_start,
        "mom_comparison_end": mom_end,
        "yoy_comparison_start": yoy_start,
        "yoy_comparison_end": yoy_end,
        "mom_variance": _build_variance_rows(current_rows, mom_rows),
        "yoy_variance": _build_variance_rows(current_rows, yoy_rows),
    }


async def _tag_outflow_rollup(
    session: AsyncSession,
    *,
    start_date: date,
    end_date: date,
    account_ids: list[int] | None,
    include_transfers: bool,
    category_ids: list[int] | None,
    group_ids: list[int] | None,
    tag_ids: list[int] | None,
) -> list[dict]:
    cashflow_rows = _build_cashflow_effective_rows_subquery(
        start_date=start_date,
        end_date=end_date,
        account_ids=account_ids,
        flow="outflow",
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )

    q = (
        select(
            Tag.id.label("tag_id"),
            Tag.name.label("tag_name"),
            func.count().label("transaction_count"),
            func.coalesce(func.sum(cashflow_rows.c.amount), 0).label("net_outflow"),
        )
        .select_from(cashflow_rows)
        .join(TransactionTag, TransactionTag.txn_id == cashflow_rows.c.id)
        .join(Tag, Tag.id == TransactionTag.tag_id)
    )
    if tag_ids:
        q = q.where(Tag.id.in_(tag_ids))
    q = q.group_by(Tag.id, Tag.name)

    rows = (await session.execute(q)).mappings().all()
    return [
        {
            "tag_id": int(row["tag_id"]),
            "tag_name": row["tag_name"],
            "transaction_count": int(row["transaction_count"] or 0),
            "spend": abs(Decimal(str(row["net_outflow"] or 0))),
        }
        for row in rows
    ]


def _build_category_movers(
    current_rows: list[dict],
    prior_rows: list[dict],
    *,
    limit: int,
) -> list[dict]:
    current_by_key = {_category_key(row): row for row in current_rows}
    prior_by_key = {_category_key(row): row for row in prior_rows}
    all_keys = set(current_by_key.keys()) | set(prior_by_key.keys())

    rows: list[dict] = []
    for key in all_keys:
        current = current_by_key.get(key)
        prior = prior_by_key.get(key)
        current_spend = current["spend"] if current else Decimal("0.00")
        prior_spend = prior["spend"] if prior else Decimal("0.00")
        delta = current_spend - prior_spend
        rows.append(
            {
                "group_id": key[0],
                "group_name": key[1],
                "category_id": key[2],
                "category_name": key[3],
                "current_spend": _money_str(current_spend),
                "prior_spend": _money_str(prior_spend),
                "spend_delta": _money_str(delta),
                "spend_delta_pct": _delta_pct_str(current_spend, prior_spend),
                "current_transaction_count": int(current["transaction_count"]) if current else 0,
                "prior_transaction_count": int(prior["transaction_count"]) if prior else 0,
            }
        )

    rows.sort(
        key=lambda row: (
            -abs(Decimal(row["spend_delta"])),
            row["group_name"] is None,
            (row["group_name"] or "").lower(),
            row["category_name"] is None,
            (row["category_name"] or "").lower(),
            row["category_id"] is None,
            row["category_id"] or -1,
        )
    )
    return rows[:limit]


def _build_tag_movers(
    current_rows: list[dict],
    prior_rows: list[dict],
    *,
    limit: int,
) -> list[dict]:
    current_by_key = {row["tag_id"]: row for row in current_rows}
    prior_by_key = {row["tag_id"]: row for row in prior_rows}
    all_tag_ids = set(current_by_key.keys()) | set(prior_by_key.keys())

    rows: list[dict] = []
    for tag_id in all_tag_ids:
        current = current_by_key.get(tag_id)
        prior = prior_by_key.get(tag_id)
        current_spend = current["spend"] if current else Decimal("0.00")
        prior_spend = prior["spend"] if prior else Decimal("0.00")
        delta = current_spend - prior_spend
        tag_name = (
            current["tag_name"]
            if current is not None
            else prior["tag_name"]
            if prior is not None
            else ""
        )
        rows.append(
            {
                "tag_id": int(tag_id),
                "tag_name": tag_name,
                "current_spend": _money_str(current_spend),
                "prior_spend": _money_str(prior_spend),
                "spend_delta": _money_str(delta),
                "spend_delta_pct": _delta_pct_str(current_spend, prior_spend),
                "current_transaction_count": int(current["transaction_count"]) if current else 0,
                "prior_transaction_count": int(prior["transaction_count"]) if prior else 0,
            }
        )

    rows.sort(
        key=lambda row: (
            -abs(Decimal(row["spend_delta"])),
            row["tag_name"].lower(),
            row["tag_id"],
        )
    )
    return rows[:limit]


async def monthly_close_largest_movers(
    session: AsyncSession,
    *,
    year: int,
    month: int,
    limit: int = 10,
    account_ids: list[int] | None = None,
    include_transfers: bool = False,
    category_ids: list[int] | None = None,
    group_ids: list[int] | None = None,
    tag_ids: list[int] | None = None,
) -> dict:
    if limit < 1:
        raise ValueError("limit must be >= 1")
    if limit > 200:
        raise ValueError("limit must be <= 200")

    period_start, period_end = _month_window(year, month)
    pm_year, pm_month = _previous_month(year, month)
    prior_start, prior_end = _month_window(pm_year, pm_month)

    category_current = await _category_outflow_rollup(
        session,
        start_date=period_start,
        end_date=period_end,
        account_ids=account_ids,
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )
    category_prior = await _category_outflow_rollup(
        session,
        start_date=prior_start,
        end_date=prior_end,
        account_ids=account_ids,
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )

    tag_current = await _tag_outflow_rollup(
        session,
        start_date=period_start,
        end_date=period_end,
        account_ids=account_ids,
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )
    tag_prior = await _tag_outflow_rollup(
        session,
        start_date=prior_start,
        end_date=prior_end,
        account_ids=account_ids,
        include_transfers=include_transfers,
        category_ids=category_ids,
        group_ids=group_ids,
        tag_ids=tag_ids,
    )

    return {
        "year": year,
        "month": month,
        "period_start": period_start,
        "period_end": period_end,
        "prior_period_start": prior_start,
        "prior_period_end": prior_end,
        "category_movers": _build_category_movers(category_current, category_prior, limit=limit),
        "tag_movers": _build_tag_movers(tag_current, tag_prior, limit=limit),
    }


async def split_parent_transactions_summary(
    session: AsyncSession,
    *,
    status: Literal["any", "final", "draft"] = "any",
) -> dict:
    q = (
        select(TransactionSplit.transaction_id)
        .select_from(TransactionSplit)
        .join(
            TransactionSplitGroup,
            TransactionSplitGroup.transaction_id == TransactionSplit.transaction_id,
        )
        .distinct()
        .order_by(TransactionSplit.transaction_id.asc())
    )
    if status != "any":
        q = q.where(TransactionSplitGroup.status == status)

    parent_ids = [int(txn_id) for txn_id in (await session.execute(q)).scalars().all()]
    return {
        "split_transaction_count": len(parent_ids),
        "parent_transaction_ids": parent_ids,
    }


async def apply_transfer_pair_matches(
    session: AsyncSession,
    *,
    category_id: int,
    from_account: str = "checking",
    to_account: str = "credit",
    start_date: date | None = None,
    end_date: date | None = None,
    window_days: int = 2,
    amount_tolerance: Decimal = Decimal("0.00"),
    require_opposite_sign: bool = True,
    dry_run: bool = True,
    only_if_uncategorized: bool = True,
    allow_overwrite: bool = False,
) -> dict:
    from_name = from_account.strip()
    to_name = to_account.strip()
    if not from_name or not to_name:
        raise ValueError("from_account and to_account are required")
    if from_name.lower() == to_name.lower():
        raise ValueError("from_account and to_account must differ")
    if window_days < 0 or window_days > 7:
        raise ValueError("window_days must be between 0 and 7")
    if amount_tolerance < 0:
        raise ValueError("amount_tolerance must be >= 0")
    if start_date is not None and end_date is not None and end_date < start_date:
        raise ValueError("end_date must be >= start_date")

    from_account_id = (
        await session.execute(
            select(Account.id)
            .where(func.lower(Account.name) == from_name.lower())
            .limit(1)
        )
    ).scalar_one_or_none()
    if from_account_id is None:
        raise LookupError(f"Account does not exist: {from_name}")

    to_account_id = (
        await session.execute(
            select(Account.id)
            .where(func.lower(Account.name) == to_name.lower())
            .limit(1)
        )
    ).scalar_one_or_none()
    if to_account_id is None:
        raise LookupError(f"Account does not exist: {to_name}")

    category_exists = (
        await session.execute(select(Category.id).where(Category.id == category_id).limit(1))
    ).scalar_one_or_none()
    if category_exists is None:
        raise LookupError(f"Category does not exist: {category_id}")

    uncategorized_category_id = 1

    anchor = (
        select(
            Transaction.id.label("anchor_id"),
            Transaction.date.label("anchor_date"),
            Transaction.amount.label("anchor_amount"),
            Transaction.description.label("anchor_description"),
            func.coalesce(
                TransactionDescriptionOverlay.custom_description,
                Transaction.description,
            ).label("anchor_effective_description"),
            Category.id.label("anchor_category_id"),
            Category.name.label("anchor_category_name"),
            Group.id.label("anchor_group_id"),
            Group.name.label("anchor_group_name"),
        )
        .join(
            TransactionCategory,
            and_(
                TransactionCategory.txn_id == Transaction.id,
                TransactionCategory.is_active.is_(True),
            ),
        )
        .join(Category, Category.id == TransactionCategory.category_id)
        .join(Group, Group.id == Category.group_id)
        .outerjoin(
            TransactionDescriptionOverlay,
            TransactionDescriptionOverlay.transaction_id == Transaction.id,
        )
        .where(Transaction.account_id == to_account_id)
        .where(TransactionCategory.category_id == category_id)
    )
    if start_date is not None:
        anchor = anchor.where(Transaction.date >= start_date)
    if end_date is not None:
        anchor = anchor.where(Transaction.date <= end_date)
    anchor = anchor.subquery("anchor")

    candidate = (
        select(
            Transaction.id.label("candidate_id"),
            Transaction.date.label("candidate_date"),
            Transaction.amount.label("candidate_amount"),
            Transaction.description.label("candidate_description"),
            func.coalesce(
                TransactionDescriptionOverlay.custom_description,
                Transaction.description,
            ).label("candidate_effective_description"),
            TransactionCategory.category_id.label("candidate_category_id"),
            TransactionCategory.is_active.label("candidate_is_active"),
            Category.id.label("candidate_category_id_resolved"),
            Category.name.label("candidate_category_name"),
            Group.id.label("candidate_group_id"),
            Group.name.label("candidate_group_name"),
        )
        .select_from(Transaction)
        .outerjoin(
            TransactionDescriptionOverlay,
            TransactionDescriptionOverlay.transaction_id == Transaction.id,
        )
        .outerjoin(
            TransactionCategory,
            and_(
                TransactionCategory.txn_id == Transaction.id,
                TransactionCategory.is_active.is_(True),
            ),
        )
        .outerjoin(Category, Category.id == TransactionCategory.category_id)
        .outerjoin(Group, Group.id == Category.group_id)
        .where(Transaction.account_id == from_account_id)
    )
    if not dry_run:
        candidate = candidate.where(
            or_(
                TransactionCategory.category_id.is_(None),
                TransactionCategory.category_id != category_id,
            )
        )
    if start_date is not None:
        candidate = candidate.where(Transaction.date >= start_date)
    if end_date is not None:
        candidate = candidate.where(Transaction.date <= end_date)
    candidate = candidate.subquery("candidate")

    amount_diff_expr = func.abs(func.abs(anchor.c.anchor_amount) - func.abs(candidate.c.candidate_amount))
    date_diff_expr = func.abs(func.julianday(anchor.c.anchor_date) - func.julianday(candidate.c.candidate_date))

    match_query = (
        select(
            anchor.c.anchor_id,
            anchor.c.anchor_date,
            anchor.c.anchor_amount,
            anchor.c.anchor_description,
            anchor.c.anchor_effective_description,
            anchor.c.anchor_category_id,
            anchor.c.anchor_category_name,
            anchor.c.anchor_group_id,
            anchor.c.anchor_group_name,
            candidate.c.candidate_id,
            candidate.c.candidate_date,
            candidate.c.candidate_amount,
            candidate.c.candidate_description,
            candidate.c.candidate_effective_description,
            candidate.c.candidate_category_id,
            candidate.c.candidate_is_active,
            candidate.c.candidate_category_id_resolved,
            candidate.c.candidate_category_name,
            candidate.c.candidate_group_id,
            candidate.c.candidate_group_name,
            date_diff_expr.label("date_diff_days"),
        )
        .select_from(anchor)
        .join(candidate, literal(True))
        .where(amount_diff_expr <= amount_tolerance)
        .where(date_diff_expr <= window_days)
    )

    if require_opposite_sign:
        match_query = match_query.where(anchor.c.anchor_amount * candidate.c.candidate_amount < 0)

    pair_rows = (
        await session.execute(
            match_query.order_by(
                date_diff_expr.asc(),
                anchor.c.anchor_id.asc(),
                candidate.c.candidate_id.asc(),
            )
        )
    ).mappings().all()

    anchor_rows = (
        await session.execute(
            select(
                anchor.c.anchor_id,
                anchor.c.anchor_date,
                anchor.c.anchor_amount,
                anchor.c.anchor_description,
                anchor.c.anchor_effective_description,
                anchor.c.anchor_category_id,
                anchor.c.anchor_category_name,
                anchor.c.anchor_group_id,
                anchor.c.anchor_group_name,
            ).order_by(anchor.c.anchor_id.asc())
        )
    ).mappings().all()
    anchor_by_id = {int(row["anchor_id"]): row for row in anchor_rows}

    candidate_rows = (
        await session.execute(
            select(
                candidate.c.candidate_id,
                candidate.c.candidate_date,
                candidate.c.candidate_amount,
                candidate.c.candidate_description,
                candidate.c.candidate_effective_description,
                candidate.c.candidate_category_id_resolved,
                candidate.c.candidate_category_name,
                candidate.c.candidate_group_id,
                candidate.c.candidate_group_name,
            ).order_by(candidate.c.candidate_id.asc())
        )
    ).mappings().all()
    candidate_by_id = {int(row["candidate_id"]): row for row in candidate_rows}

    # Deterministic greedy 1:1 assignment: closest date first, then stable id ordering.
    used_anchor_ids: set[int] = set()
    used_candidate_ids: set[int] = set()
    chosen_pairs: list[dict] = []
    for row in pair_rows:
        anchor_id = int(row["anchor_id"])
        candidate_id = int(row["candidate_id"])
        if anchor_id in used_anchor_ids or candidate_id in used_candidate_ids:
            continue
        used_anchor_ids.add(anchor_id)
        used_candidate_ids.add(candidate_id)
        chosen_pairs.append(
            {
                "anchor_id": anchor_id,
                "anchor_date": row["anchor_date"],
                "anchor_amount": row["anchor_amount"],
                "anchor_description": row["anchor_description"],
                "anchor_effective_description": row["anchor_effective_description"],
                "anchor_category_id": row["anchor_category_id"],
                "anchor_category_name": row["anchor_category_name"],
                "anchor_group_id": row["anchor_group_id"],
                "anchor_group_name": row["anchor_group_name"],
                "candidate_id": candidate_id,
                "candidate_date": row["candidate_date"],
                "candidate_amount": row["candidate_amount"],
                "candidate_description": row["candidate_description"],
                "candidate_effective_description": row["candidate_effective_description"],
                "candidate_category_id": row["candidate_category_id"],
                "candidate_is_active": bool(row["candidate_is_active"]) if row["candidate_is_active"] is not None else False,
                "candidate_category_id_resolved": row["candidate_category_id_resolved"],
                "candidate_category_name": row["candidate_category_name"],
                "candidate_group_id": row["candidate_group_id"],
                "candidate_group_name": row["candidate_group_name"],
                "date_diff_days": int(float(row["date_diff_days"])),
            }
        )

    candidate_ids = [pair["candidate_id"] for pair in chosen_pairs]
    existing_links = (
        await session.execute(
            select(TransactionCategory).where(TransactionCategory.txn_id.in_(candidate_ids))
        )
    ).scalars().all() if candidate_ids else []
    link_by_txn_id = {int(link.txn_id): link for link in existing_links}

    matches: list[dict] = []
    applied_count = 0
    skipped_count = 0
    assigned_at = datetime.utcnow()

    for pair in chosen_pairs:
        candidate_id = pair["candidate_id"]
        candidate_category_id = pair["candidate_category_id"]
        skipped_reason: str | None = None
        applied = False

        if candidate_category_id == category_id:
            skipped_reason = "already_target_category"
        elif only_if_uncategorized and candidate_category_id not in (None, uncategorized_category_id):
            skipped_reason = "not_uncategorized"
        elif not allow_overwrite and candidate_category_id not in (None, uncategorized_category_id):
            skipped_reason = "overwrite_disabled"

        if dry_run:
            applied = False
            if skipped_reason is not None:
                skipped_count += 1
        elif skipped_reason is not None:
            skipped_count += 1
        else:
            link = link_by_txn_id.get(candidate_id)
            if link is None:
                session.add(
                    TransactionCategory(
                        txn_id=candidate_id,
                        category_id=category_id,
                        is_active=True,
                        assigned_at=assigned_at,
                    )
                )
                applied = True
            else:
                link.category_id = category_id
                link.is_active = True
                link.assigned_at = assigned_at
                applied = True
            if applied:
                applied_count += 1

        matches.append(
            {
                "anchor_txn": {
                    "id": pair["anchor_id"],
                    "date": pair["anchor_date"],
                    "amount": float(pair["anchor_amount"]),
                    "account": to_name,
                    "description": pair["anchor_description"],
                    "effective_description": pair["anchor_effective_description"],
                    "category_id": pair["anchor_category_id"],
                    "category_name": pair["anchor_category_name"],
                    "group_id": pair["anchor_group_id"],
                    "group_name": pair["anchor_group_name"],
                },
                "candidate_txn": {
                    "id": pair["candidate_id"],
                    "date": pair["candidate_date"],
                    "amount": float(pair["candidate_amount"]),
                    "account": from_name,
                    "description": pair["candidate_description"],
                    "effective_description": pair["candidate_effective_description"],
                    "category_id": pair["candidate_category_id_resolved"],
                    "category_name": pair["candidate_category_name"],
                    "group_id": pair["candidate_group_id"],
                    "group_name": pair["candidate_group_name"],
                },
                "date_diff_days": pair["date_diff_days"],
                "abs_amount": f"{abs(Decimal(str(pair['anchor_amount']))):.2f}",
                "applied": applied,
                "skipped_reason": skipped_reason,
            }
        )

    if dry_run:
        applied_count = 0
        skipped_count = sum(1 for m in matches if m["skipped_reason"] is not None)
    else:
        skipped_count = len(matches) - applied_count

    unmatched_anchor_ids = sorted(set(anchor_by_id.keys()) - used_anchor_ids)
    unmatched_candidate_ids = sorted(set(candidate_by_id.keys()) - used_candidate_ids)

    unmatched_anchor_txns = [
        {
            "id": anchor_id,
            "date": anchor_by_id[anchor_id]["anchor_date"],
            "amount": float(anchor_by_id[anchor_id]["anchor_amount"]),
            "account": to_name,
            "description": anchor_by_id[anchor_id]["anchor_description"],
            "effective_description": anchor_by_id[anchor_id]["anchor_effective_description"],
            "category_id": anchor_by_id[anchor_id]["anchor_category_id"],
            "category_name": anchor_by_id[anchor_id]["anchor_category_name"],
            "group_id": anchor_by_id[anchor_id]["anchor_group_id"],
            "group_name": anchor_by_id[anchor_id]["anchor_group_name"],
        }
        for anchor_id in unmatched_anchor_ids
    ]

    unmatched_candidate_txns = [
        {
            "id": candidate_id,
            "date": candidate_by_id[candidate_id]["candidate_date"],
            "amount": float(candidate_by_id[candidate_id]["candidate_amount"]),
            "account": from_name,
            "description": candidate_by_id[candidate_id]["candidate_description"],
            "effective_description": candidate_by_id[candidate_id]["candidate_effective_description"],
            "category_id": candidate_by_id[candidate_id]["candidate_category_id_resolved"],
            "category_name": candidate_by_id[candidate_id]["candidate_category_name"],
            "group_id": candidate_by_id[candidate_id]["candidate_group_id"],
            "group_name": candidate_by_id[candidate_id]["candidate_group_name"],
        }
        for candidate_id in unmatched_candidate_ids
    ]

    return {
        "category_id": category_id,
        "from_account": from_name,
        "to_account": to_name,
        "window_days": window_days,
        "amount_tolerance": f"{amount_tolerance:.2f}",
        "require_opposite_sign": require_opposite_sign,
        "dry_run": dry_run,
        "matches": matches,
        "unmatched_anchor_txns": unmatched_anchor_txns,
        "unmatched_candidate_txns": unmatched_candidate_txns,
        "applied_count": applied_count,
        "skipped_count": skipped_count,
    }
