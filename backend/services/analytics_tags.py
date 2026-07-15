from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.tag_normalization import normalize_tag_name
from models import (
    Tag,
    TransactionTag,
)
from services.transactions import (
    TransactionListFilters,
    build_effective_rows_query,
)


def health_payload() -> dict[str, str]:
    return {"status": "ok"}


def _to_cents(value: Decimal | float | int | None) -> float:
    if value is None:
        return 0.0
    if isinstance(value, Decimal):
        decimal_value = value
    else:
        decimal_value = Decimal(str(value))
    return float(decimal_value.quantize(Decimal("0.01")))


async def list_tag_counts(
    session: AsyncSession,
    *,
    sort_by: Literal["count", "name"] = "count",
    sort_dir: Literal["asc", "desc"] = "desc",
) -> list[dict]:
    effective_rows = build_effective_rows_query(
        filters=TransactionListFilters(
            include_transfers=True,
            limit=5000,
            offset=0,
        ),
        include_limit_offset=False,
    ).subquery("effective_rows")
    txn_count_expr = func.count(effective_rows.c.id)

    query = (
        select(
            Tag.id.label("tag_id"),
            Tag.name.label("tag_name"),
            txn_count_expr.label("transaction_count"),
        )
        .outerjoin(TransactionTag, TransactionTag.tag_id == Tag.id)
        .outerjoin(effective_rows, effective_rows.c.id == TransactionTag.txn_id)
        .group_by(Tag.id, Tag.name)
    )

    if sort_by == "name":
        if sort_dir == "asc":
            query = query.order_by(func.lower(Tag.name).asc(), Tag.id.asc())
        else:
            query = query.order_by(func.lower(Tag.name).desc(), Tag.id.desc())
    else:
        if sort_dir == "asc":
            query = query.order_by(txn_count_expr.asc(), func.lower(Tag.name).asc(), Tag.id.asc())
        else:
            query = query.order_by(txn_count_expr.desc(), func.lower(Tag.name).asc(), Tag.id.asc())

    rows = (await session.execute(query)).all()
    return [
        {
            "tag_id": int(row.tag_id),
            "tag_name": row.tag_name,
            "transaction_count": int(row.transaction_count or 0),
        }
        for row in rows
    ]


async def list_most_tagged_transactions(
    session: AsyncSession,
    *,
    limit: int = 20,
    flow: Literal["both", "inflow", "outflow"] = "both",
) -> list[dict]:
    clamped_limit = max(1, min(200, int(limit)))
    effective_rows = build_effective_rows_query(
        filters=TransactionListFilters(
            flow=flow,
            include_transfers=True,
            limit=5000,
            offset=0,
        ),
        include_limit_offset=False,
    ).subquery("effective_rows")
    split_idx_sort = func.coalesce(effective_rows.c.split_idx, -1)
    tag_count_expr = func.count(func.distinct(TransactionTag.tag_id))

    query = (
        select(
            effective_rows.c.id.label("transaction_id"),
            effective_rows.c.date.label("date"),
            effective_rows.c.effective_description.label("effective_description"),
            effective_rows.c.amount.label("amount"),
            tag_count_expr.label("tag_count"),
            effective_rows.c.category_id.label("category_id"),
            effective_rows.c.category_name.label("category_name"),
            effective_rows.c.group_id.label("group_id"),
            effective_rows.c.group_name.label("group_name"),
            split_idx_sort.label("split_idx_sort"),
        )
        .join(TransactionTag, TransactionTag.txn_id == effective_rows.c.id)
        .group_by(
            effective_rows.c.id,
            effective_rows.c.date,
            effective_rows.c.effective_description,
            effective_rows.c.amount,
            effective_rows.c.category_id,
            effective_rows.c.category_name,
            effective_rows.c.group_id,
            effective_rows.c.group_name,
            split_idx_sort,
        )
    )

    rows = (
        await session.execute(
            query.order_by(
                tag_count_expr.desc(),
                effective_rows.c.date.desc(),
                effective_rows.c.id.desc(),
                split_idx_sort.desc(),
            ).limit(clamped_limit)
        )
    ).all()

    return [
        {
            "transaction_id": int(row.transaction_id),
            "date": row.date,
            "effective_description": row.effective_description,
            "amount": float(row.amount) if isinstance(row.amount, Decimal) else row.amount,
            "tag_count": int(row.tag_count or 0),
            "category_id": int(row.category_id) if row.category_id is not None else None,
            "category_name": row.category_name,
            "group_id": int(row.group_id) if row.group_id is not None else None,
            "group_name": row.group_name,
        }
        for row in rows
    ]


async def list_tag_amount_summary(
    session: AsyncSession,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    category_id: int | None = None,
    category_ids: list[int] | None = None,
    flow: Literal["both", "inflow", "outflow"] = "both",
    include_transfers: bool = False,
    sort_by: Literal["total", "avg", "count", "tag_name", "category_name"] = "total",
    sort_dir: Literal["asc", "desc"] = "desc",
) -> list[dict]:
    effective_rows = build_effective_rows_query(
        filters=TransactionListFilters(
            start=start_date,
            end=end_date,
            category_id=category_id,
            category_ids=category_ids,
            flow=flow,
            include_transfers=include_transfers,
            limit=5000,
            offset=0,
        ),
        include_limit_offset=False,
    ).subquery("effective_rows")

    txn_count_expr = func.count()
    total_amount_expr = func.coalesce(func.sum(effective_rows.c.amount), 0)
    avg_amount_expr = func.coalesce(func.avg(effective_rows.c.amount), 0)

    query = (
        select(
            effective_rows.c.category_id.label("category_id"),
            effective_rows.c.category_name.label("category_name"),
            Tag.id.label("tag_id"),
            Tag.name.label("tag_name"),
            txn_count_expr.label("transaction_count"),
            total_amount_expr.label("total_amount"),
            avg_amount_expr.label("avg_amount"),
        )
        .join(TransactionTag, TransactionTag.txn_id == effective_rows.c.id)
        .join(Tag, Tag.id == TransactionTag.tag_id)
        .group_by(
            effective_rows.c.category_id,
            effective_rows.c.category_name,
            Tag.id,
            Tag.name,
        )
    )

    if sort_by == "avg":
        primary_sort = avg_amount_expr
    elif sort_by == "count":
        primary_sort = txn_count_expr
    elif sort_by == "tag_name":
        primary_sort = func.lower(Tag.name)
    elif sort_by == "category_name":
        primary_sort = func.lower(func.coalesce(effective_rows.c.category_name, ""))
    else:
        primary_sort = total_amount_expr

    if sort_dir == "asc":
        query = query.order_by(primary_sort.asc(), func.lower(Tag.name).asc(), Tag.id.asc())
    else:
        query = query.order_by(primary_sort.desc(), func.lower(Tag.name).asc(), Tag.id.asc())

    rows = (await session.execute(query)).all()
    return [
        {
            "category_id": int(row.category_id) if row.category_id is not None else None,
            "category_name": row.category_name,
            "tag_id": int(row.tag_id),
            "tag_name": row.tag_name,
            "transaction_count": int(row.transaction_count or 0),
            "total_amount": _to_cents(row.total_amount),
            "avg_amount": _to_cents(row.avg_amount),
        }
        for row in rows
    ]


async def list_tag_timeseries(
    session: AsyncSession,
    *,
    tag_id: int | None = None,
    tag_name: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    category_id: int | None = None,
    category_ids: list[int] | None = None,
    flow: Literal["both", "inflow", "outflow"] = "both",
    include_transfers: bool = False,
    bucket: Literal["day", "week", "month"] = "month",
) -> list[dict]:
    if tag_id is None and tag_name is None:
        raise ValueError("Provide either tag_id or tag_name")
    if tag_id is not None and tag_name is not None:
        raise ValueError("Provide either tag_id or tag_name, not both")

    normalized_tag_name = None
    if tag_name is not None:
        normalized_tag_name = normalize_tag_name(tag_name)
        if not normalized_tag_name:
            raise ValueError("tag_name cannot be empty")

    effective_rows = build_effective_rows_query(
        filters=TransactionListFilters(
            start=start_date,
            end=end_date,
            category_id=category_id,
            category_ids=category_ids,
            flow=flow,
            include_transfers=include_transfers,
            limit=5000,
            offset=0,
        ),
        include_limit_offset=False,
    ).subquery("effective_rows")

    if bucket == "day":
        bucket_expr = func.strftime("%Y-%m-%d", effective_rows.c.date)
    elif bucket == "week":
        bucket_expr = func.strftime("%Y-W%W", effective_rows.c.date)
    else:
        bucket_expr = func.strftime("%Y-%m", effective_rows.c.date)

    txn_count_expr = func.count()
    total_amount_expr = func.coalesce(func.sum(effective_rows.c.amount), 0)
    avg_amount_expr = func.coalesce(func.avg(effective_rows.c.amount), 0)

    query = (
        select(
            bucket_expr.label("bucket"),
            Tag.id.label("tag_id"),
            Tag.name.label("tag_name"),
            txn_count_expr.label("transaction_count"),
            total_amount_expr.label("total_amount"),
            avg_amount_expr.label("avg_amount"),
        )
        .join(TransactionTag, TransactionTag.txn_id == effective_rows.c.id)
        .join(Tag, Tag.id == TransactionTag.tag_id)
        .group_by(
            bucket_expr,
            Tag.id,
            Tag.name,
        )
        .order_by(bucket_expr.asc(), Tag.id.asc())
    )

    if tag_id is not None:
        query = query.where(Tag.id == tag_id)
    else:
        query = query.where(func.lower(Tag.name) == normalized_tag_name)

    rows = (await session.execute(query)).all()
    return [
        {
            "bucket": row.bucket,
            "tag_id": int(row.tag_id),
            "tag_name": row.tag_name,
            "transaction_count": int(row.transaction_count or 0),
            "total_amount": _to_cents(row.total_amount),
            "avg_amount": _to_cents(row.avg_amount),
        }
        for row in rows
    ]


async def list_tag_top_transactions(
    session: AsyncSession,
    *,
    tag_id: int | None = None,
    tag_name: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    category_id: int | None = None,
    category_ids: list[int] | None = None,
    flow: Literal["both", "inflow", "outflow"] = "both",
    include_transfers: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> list[dict]:
    if tag_id is None and tag_name is None:
        raise ValueError("Provide either tag_id or tag_name")
    if tag_id is not None and tag_name is not None:
        raise ValueError("Provide either tag_id or tag_name, not both")

    normalized_tag_name = None
    if tag_name is not None:
        normalized_tag_name = normalize_tag_name(tag_name)
        if not normalized_tag_name:
            raise ValueError("tag_name cannot be empty")

    effective_rows = build_effective_rows_query(
        filters=TransactionListFilters(
            start=start_date,
            end=end_date,
            category_id=category_id,
            category_ids=category_ids,
            flow=flow,
            include_transfers=include_transfers,
            limit=5000,
            offset=0,
        ),
        include_limit_offset=False,
    ).subquery("effective_rows")

    query = (
        select(
            effective_rows.c.id.label("transaction_id"),
            effective_rows.c.date.label("date"),
            effective_rows.c.effective_description.label("effective_description"),
            effective_rows.c.amount.label("amount"),
            effective_rows.c.category_id.label("category_id"),
            effective_rows.c.category_name.label("category_name"),
            Tag.id.label("tag_id"),
            Tag.name.label("tag_name"),
        )
        .join(TransactionTag, TransactionTag.txn_id == effective_rows.c.id)
        .join(Tag, Tag.id == TransactionTag.tag_id)
    )

    if tag_id is not None:
        query = query.where(Tag.id == tag_id)
    else:
        query = query.where(func.lower(Tag.name) == normalized_tag_name)

    rows = (
        await session.execute(
            query.order_by(
                func.abs(effective_rows.c.amount).desc(),
                effective_rows.c.date.desc(),
                effective_rows.c.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
    ).all()

    return [
        {
            "transaction_id": int(row.transaction_id),
            "date": row.date,
            "effective_description": row.effective_description,
            "amount": float(row.amount) if isinstance(row.amount, Decimal) else float(row.amount),
            "category_id": int(row.category_id) if row.category_id is not None else None,
            "category_name": row.category_name,
            "tag_id": int(row.tag_id),
            "tag_name": row.tag_name,
        }
        for row in rows
    ]


async def list_tag_cooccurrence(
    session: AsyncSession,
    *,
    tag_id: int | None = None,
    tag_name: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    category_id: int | None = None,
    category_ids: list[int] | None = None,
    flow: Literal["both", "inflow", "outflow"] = "both",
    include_transfers: bool = False,
    sort_by: Literal["count", "name"] = "count",
    sort_dir: Literal["asc", "desc"] = "desc",
    limit: int = 50,
    offset: int = 0,
) -> list[dict]:
    if tag_id is None and tag_name is None:
        raise ValueError("Provide either tag_id or tag_name")
    if tag_id is not None and tag_name is not None:
        raise ValueError("Provide either tag_id or tag_name, not both")

    normalized_tag_name = None
    if tag_name is not None:
        normalized_tag_name = normalize_tag_name(tag_name)
        if not normalized_tag_name:
            raise ValueError("tag_name cannot be empty")

    effective_rows = build_effective_rows_query(
        filters=TransactionListFilters(
            start=start_date,
            end=end_date,
            category_id=category_id,
            category_ids=category_ids,
            flow=flow,
            include_transfers=include_transfers,
            limit=5000,
            offset=0,
        ),
        include_limit_offset=False,
    ).subquery("effective_rows")

    selected_txn_ids = (
        select(TransactionTag.txn_id.label("txn_id"))
        .join(Tag, Tag.id == TransactionTag.tag_id)
        .join(effective_rows, effective_rows.c.id == TransactionTag.txn_id)
        .distinct()
    )
    if tag_id is not None:
        selected_txn_ids = selected_txn_ids.where(Tag.id == tag_id)
    else:
        selected_txn_ids = selected_txn_ids.where(func.lower(Tag.name) == normalized_tag_name)

    co_count_expr = func.count(func.distinct(TransactionTag.txn_id))
    query = (
        select(
            Tag.id.label("other_tag_id"),
            Tag.name.label("other_tag_name"),
            co_count_expr.label("cooccurrence_count"),
        )
        .join(Tag, Tag.id == TransactionTag.tag_id)
        .where(TransactionTag.txn_id.in_(selected_txn_ids))
        .group_by(Tag.id, Tag.name)
    )

    if tag_id is not None:
        query = query.where(Tag.id != tag_id)
    else:
        query = query.where(func.lower(Tag.name) != normalized_tag_name)

    if sort_by == "name":
        primary_sort = func.lower(Tag.name)
    else:
        primary_sort = co_count_expr

    if sort_dir == "asc":
        query = query.order_by(primary_sort.asc(), Tag.id.asc())
    else:
        query = query.order_by(primary_sort.desc(), Tag.id.asc())

    rows = (await session.execute(query.limit(limit).offset(offset))).all()
    return [
        {
            "other_tag_id": int(row.other_tag_id),
            "other_tag_name": row.other_tag_name,
            "cooccurrence_count": int(row.cooccurrence_count or 0),
        }
        for row in rows
    ]


async def get_tag_velocity(
    session: AsyncSession,
    *,
    tag_id: int | None = None,
    tag_name: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    category_id: int | None = None,
    category_ids: list[int] | None = None,
    flow: Literal["both", "inflow", "outflow"] = "both",
    include_transfers: bool = False,
) -> dict:
    if tag_id is None and tag_name is None:
        raise ValueError("Provide either tag_id or tag_name")
    if tag_id is not None and tag_name is not None:
        raise ValueError("Provide either tag_id or tag_name, not both")

    normalized_tag_name = None
    if tag_name is not None:
        normalized_tag_name = normalize_tag_name(tag_name)
        if not normalized_tag_name:
            raise ValueError("tag_name cannot be empty")

    effective_rows = build_effective_rows_query(
        filters=TransactionListFilters(
            start=start_date,
            end=end_date,
            category_id=category_id,
            category_ids=category_ids,
            flow=flow,
            include_transfers=include_transfers,
            limit=5000,
            offset=0,
        ),
        include_limit_offset=False,
    ).subquery("effective_rows")

    base_query = (
        select(
            Tag.id.label("tag_id"),
            Tag.name.label("tag_name"),
            effective_rows.c.id.label("txn_id"),
            effective_rows.c.date.label("txn_date"),
        )
        .join(TransactionTag, TransactionTag.txn_id == effective_rows.c.id)
        .join(Tag, Tag.id == TransactionTag.tag_id)
    )
    if tag_id is not None:
        base_query = base_query.where(Tag.id == tag_id)
    else:
        base_query = base_query.where(func.lower(Tag.name) == normalized_tag_name)
    tagged_rows = base_query.subquery("tagged_rows")

    summary_row = (
        await session.execute(
            select(
                tagged_rows.c.tag_id,
                tagged_rows.c.tag_name,
                func.count(tagged_rows.c.txn_id).label("transaction_count"),
                func.count(func.distinct(tagged_rows.c.txn_date)).label("active_day_count"),
                func.count(func.distinct(func.strftime("%Y-%m", tagged_rows.c.txn_date))).label(
                    "active_month_count"
                ),
                func.min(tagged_rows.c.txn_date).label("first_date"),
                func.max(tagged_rows.c.txn_date).label("last_date"),
            )
            .group_by(tagged_rows.c.tag_id, tagged_rows.c.tag_name)
        )
    ).one_or_none()

    if summary_row is None:
        raise LookupError("No transactions found for the selected tag and filters")

    distinct_dates = (
        select(func.distinct(tagged_rows.c.txn_date).label("txn_date"))
        .order_by(tagged_rows.c.txn_date.asc())
        .subquery("distinct_dates")
    )
    lagged_dates = select(
        distinct_dates.c.txn_date.label("txn_date"),
        func.lag(distinct_dates.c.txn_date)
        .over(order_by=distinct_dates.c.txn_date.asc())
        .label("prev_date"),
    ).subquery("lagged_dates")

    gap_row = (
        await session.execute(
            select(
                func.avg(
                    func.julianday(lagged_dates.c.txn_date)
                    - func.julianday(lagged_dates.c.prev_date)
                ).label("avg_gap_days"),
                func.min(
                    func.julianday(lagged_dates.c.txn_date)
                    - func.julianday(lagged_dates.c.prev_date)
                ).label("min_gap_days"),
                func.max(
                    func.julianday(lagged_dates.c.txn_date)
                    - func.julianday(lagged_dates.c.prev_date)
                ).label("max_gap_days"),
            ).where(lagged_dates.c.prev_date.is_not(None))
        )
    ).one()

    transaction_count = int(summary_row.transaction_count or 0)
    active_day_count = int(summary_row.active_day_count or 0)
    active_month_count = int(summary_row.active_month_count or 0)
    first_date = summary_row.first_date
    last_date = summary_row.last_date

    span_days = 0
    if first_date is not None and last_date is not None:
        span_days = max((last_date - first_date).days + 1, 1)

    transactions_per_week = (
        float(transaction_count) / (float(span_days) / 7.0) if span_days > 0 else 0.0
    )
    active_days_per_month = (
        float(active_day_count) / float(active_month_count) if active_month_count > 0 else 0.0
    )

    avg_gap_days = float(gap_row.avg_gap_days) if gap_row.avg_gap_days is not None else 0.0
    min_gap_days = float(gap_row.min_gap_days) if gap_row.min_gap_days is not None else None
    max_gap_days = float(gap_row.max_gap_days) if gap_row.max_gap_days is not None else None

    return {
        "tag_id": int(summary_row.tag_id),
        "tag_name": summary_row.tag_name,
        "transaction_count": transaction_count,
        "active_day_count": active_day_count,
        "active_month_count": active_month_count,
        "first_date": first_date,
        "last_date": last_date,
        "transactions_per_week": round(transactions_per_week, 2),
        "active_days_per_month": round(active_days_per_month, 2),
        "avg_gap_days": round(avg_gap_days, 2),
        "min_gap_days": round(min_gap_days, 2) if min_gap_days is not None else None,
        "max_gap_days": round(max_gap_days, 2) if max_gap_days is not None else None,
    }


async def get_tag_overview(
    session: AsyncSession,
    *,
    tag_id: int | None = None,
    tag_name: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    category_id: int | None = None,
    category_ids: list[int] | None = None,
    flow: Literal["both", "inflow", "outflow"] = "both",
    include_transfers: bool = False,
) -> dict:
    if tag_id is None and tag_name is None:
        raise ValueError("Provide either tag_id or tag_name")
    if tag_id is not None and tag_name is not None:
        raise ValueError("Provide either tag_id or tag_name, not both")

    normalized_tag_name = None
    if tag_name is not None:
        normalized_tag_name = normalize_tag_name(tag_name)
        if not normalized_tag_name:
            raise ValueError("tag_name cannot be empty")

    effective_rows = build_effective_rows_query(
        filters=TransactionListFilters(
            start=start_date,
            end=end_date,
            category_id=category_id,
            category_ids=category_ids,
            flow=flow,
            include_transfers=include_transfers,
            limit=5000,
            offset=0,
        ),
        include_limit_offset=False,
    ).subquery("effective_rows")

    inflow_expr = func.coalesce(
        func.sum(case((effective_rows.c.amount > 0, effective_rows.c.amount), else_=0)),
        0,
    )
    outflow_expr = func.coalesce(
        func.sum(case((effective_rows.c.amount < 0, effective_rows.c.amount), else_=0)),
        0,
    )
    total_expr = func.coalesce(func.sum(effective_rows.c.amount), 0)
    avg_expr = func.coalesce(func.avg(effective_rows.c.amount), 0)

    query = (
        select(
            Tag.id.label("tag_id"),
            Tag.name.label("tag_name"),
            func.count().label("transaction_count"),
            func.count(func.distinct(effective_rows.c.date)).label("active_day_count"),
            func.count(func.distinct(func.strftime("%Y-%m", effective_rows.c.date))).label(
                "active_month_count"
            ),
            func.min(effective_rows.c.date).label("first_date"),
            func.max(effective_rows.c.date).label("last_date"),
            total_expr.label("total_amount"),
            avg_expr.label("avg_amount"),
            inflow_expr.label("inflow_total"),
            outflow_expr.label("outflow_total"),
        )
        .join(TransactionTag, TransactionTag.txn_id == effective_rows.c.id)
        .join(Tag, Tag.id == TransactionTag.tag_id)
        .group_by(Tag.id, Tag.name)
    )
    if tag_id is not None:
        query = query.where(Tag.id == tag_id)
    else:
        query = query.where(func.lower(Tag.name) == normalized_tag_name)

    row = (await session.execute(query)).one_or_none()
    if row is None:
        raise LookupError("No transactions found for the selected tag and filters")

    first_date = row.first_date
    last_date = row.last_date
    span_days = 0
    if first_date is not None and last_date is not None:
        span_days = max((last_date - first_date).days + 1, 1)

    transaction_count = int(row.transaction_count or 0)
    active_day_count = int(row.active_day_count or 0)
    active_month_count = int(row.active_month_count or 0)
    transactions_per_week = (
        float(transaction_count) / (float(span_days) / 7.0) if span_days > 0 else 0.0
    )
    active_days_per_month = (
        float(active_day_count) / float(active_month_count) if active_month_count > 0 else 0.0
    )

    return {
        "tag_id": int(row.tag_id),
        "tag_name": row.tag_name,
        "transaction_count": transaction_count,
        "active_day_count": active_day_count,
        "active_month_count": active_month_count,
        "first_date": first_date,
        "last_date": last_date,
        "total_amount": _to_cents(row.total_amount),
        "avg_amount": _to_cents(row.avg_amount),
        "inflow_total": _to_cents(row.inflow_total),
        "outflow_total": _to_cents(row.outflow_total),
        "net_total": _to_cents(row.total_amount),
        "transactions_per_week": round(transactions_per_week, 2),
        "active_days_per_month": round(active_days_per_month, 2),
    }


async def list_tag_analytics(session: AsyncSession) -> list[dict]:
    effective_rows = build_effective_rows_query(
        filters=TransactionListFilters(
            include_transfers=True,
            limit=5000,
            offset=0,
        ),
        include_limit_offset=False,
    ).subquery("effective_rows")
    txn_count_expr = func.count(effective_rows.c.id)

    rows = (
        await session.execute(
            select(
                Tag.id.label("id"),
                Tag.name.label("name"),
                txn_count_expr.label("txn_count"),
                func.min(TransactionTag.tagged_at).label("first_tagged_at"),
                func.max(TransactionTag.tagged_at).label("last_tagged_at"),
            )
            .outerjoin(TransactionTag, TransactionTag.tag_id == Tag.id)
            .outerjoin(effective_rows, effective_rows.c.id == TransactionTag.txn_id)
            .group_by(Tag.id, Tag.name)
            .order_by(
                txn_count_expr.desc(),
                func.lower(Tag.name).asc(),
                Tag.id.asc(),
            )
        )
    ).all()

    return [
        {
            "id": int(row.id),
            "name": row.name,
            "txn_count": int(row.txn_count or 0),
            "first_tagged_at": row.first_tagged_at,
            "last_tagged_at": row.last_tagged_at,
        }
        for row in rows
    ]


async def list_tag_transaction_analytics(session: AsyncSession) -> list[dict]:
    effective_rows = build_effective_rows_query(
        filters=TransactionListFilters(
            include_transfers=True,
            limit=5000,
            offset=0,
        ),
        include_limit_offset=False,
    ).subquery("effective_rows")

    tag_rows = (
        await session.execute(
            select(
                Tag.id.label("tag_id"),
                Tag.name.label("tag_name"),
                TransactionTag.txn_id.label("txn_id"),
                TransactionTag.tagged_at.label("tagged_at"),
                effective_rows.c.account_id.label("account_id"),
                effective_rows.c.account.label("account"),
                effective_rows.c.date.label("date"),
                effective_rows.c.effective_description.label("effective_description"),
                effective_rows.c.amount.label("amount"),
                effective_rows.c.source_table.label("source_table"),
                effective_rows.c.source_file.label("source_file"),
                effective_rows.c.source_row.label("source_row"),
                effective_rows.c.ledger_snapshot_id.label("ledger_snapshot_id"),
                func.coalesce(effective_rows.c.split_idx, -1).label("split_idx"),
            )
            .join(TransactionTag, TransactionTag.tag_id == Tag.id)
            .join(effective_rows, effective_rows.c.id == TransactionTag.txn_id)
            .order_by(
                func.lower(Tag.name).asc(),
                effective_rows.c.date.asc(),
                effective_rows.c.id.asc(),
                func.coalesce(effective_rows.c.split_idx, -1).asc(),
            )
        )
    ).all()

    if not tag_rows:
        return []

    tag_count_rows = (
        await session.execute(
            select(
                TransactionTag.tag_id.label("tag_id"),
                func.count(effective_rows.c.id).label("txn_count"),
            )
            .join(effective_rows, effective_rows.c.id == TransactionTag.txn_id)
            .group_by(TransactionTag.tag_id)
        )
    ).all()
    txn_count_by_tag_id = {int(row.tag_id): int(row.txn_count or 0) for row in tag_count_rows}

    transaction_ids = sorted({int(row.txn_id) for row in tag_rows})
    all_tag_rows = (
        await session.execute(
            select(
                TransactionTag.txn_id.label("txn_id"),
                Tag.id.label("tag_id"),
                Tag.name.label("tag_name"),
            )
            .join(Tag, Tag.id == TransactionTag.tag_id)
            .where(TransactionTag.txn_id.in_(transaction_ids))
            .order_by(TransactionTag.txn_id.asc(), func.lower(Tag.name).asc(), Tag.id.asc())
        )
    ).all()

    tags_by_txn: dict[int, list[dict]] = {}
    for row in all_tag_rows:
        tags_by_txn.setdefault(int(row.txn_id), []).append(
            {"tag_id": int(row.tag_id), "tag_name": row.tag_name}
        )

    grouped: dict[int, dict] = {}
    ordered_tag_ids: list[int] = []

    for row in tag_rows:
        tag_id = int(row.tag_id)
        if tag_id not in grouped:
            grouped[tag_id] = {
                "tag_id": tag_id,
                "tag_name": row.tag_name,
                "transaction_count": txn_count_by_tag_id.get(tag_id, 0),
                "transactions": [],
            }
            ordered_tag_ids.append(tag_id)

        all_tags = list(tags_by_txn.get(int(row.txn_id), []))
        other_tags = [tag for tag in all_tags if int(tag["tag_id"]) != tag_id]
        amount_value = row.amount
        if isinstance(amount_value, Decimal):
            amount_value = float(amount_value)

        grouped[tag_id]["transactions"].append(
            {
                "tagged_at": row.tagged_at,
                "transaction": {
                    "id": int(row.txn_id),
                    "account_id": int(row.account_id),
                    "account": row.account,
                    "date": row.date.isoformat(),
                    "effective_description": row.effective_description,
                    "amount": amount_value,
                    "source_table": row.source_table,
                    "source_file": row.source_file,
                    "source_row": int(row.source_row),
                    "ledger_snapshot_id": int(row.ledger_snapshot_id),
                },
                "tag_metadata": {
                    "transaction_tag_count": len(all_tags),
                    "all_tags": all_tags,
                    "other_tags": other_tags,
                },
            }
        )

    return [grouped[tag_id] for tag_id in ordered_tag_ids]
