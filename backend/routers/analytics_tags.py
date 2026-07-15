from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from db import get_session
from schemas.analytics import (
    MostTaggedTransactionRowOut,
    TagAmountSummaryRowOut,
    TagCooccurrenceRowOut,
    TagCountRowOut,
    TagOverviewOut,
    TagTopTransactionRowOut,
    TagTimeseriesRowOut,
    TagVelocityOut,
)
from services.analytics_tags import (
    get_tag_overview,
    get_tag_velocity,
    health_payload,
    list_tag_analytics,
    list_tag_amount_summary,
    list_tag_counts,
    list_tag_cooccurrence,
    list_most_tagged_transactions,
    list_tag_top_transactions,
    list_tag_timeseries,
    list_tag_transaction_analytics,
)
from services.transactions import AmbiguousTaxonomyFilterError

router = APIRouter(prefix="/api/analytics/tags", tags=["analytics-tags"])


def parse_optional_int_list(raw_values: list[str] | None, *, field_name: str) -> list[int] | None:
    if raw_values is None:
        return None

    parsed_values: list[int] = []
    for raw_value in raw_values:
        for part in raw_value.split(","):
            token = part.strip()
            if not token:
                raise HTTPException(status_code=400, detail=f"{field_name} contains an empty value")
            try:
                parsed = int(token)
            except ValueError as e:
                raise HTTPException(
                    status_code=400,
                    detail=f"{field_name} must be integers. Invalid value: {token!r}",
                ) from e
            if parsed < 1:
                raise HTTPException(status_code=400, detail=f"{field_name} values must be >= 1")
            parsed_values.append(parsed)

    deduped_values: list[int] = []
    seen: set[int] = set()
    for value in parsed_values:
        if value in seen:
            continue
        seen.add(value)
        deduped_values.append(value)

    if not deduped_values:
        raise HTTPException(
            status_code=400,
            detail=f"{field_name} must include at least one integer when provided",
        )
    return deduped_values


@router.get("/health")
async def analytics_tags_health() -> dict[str, str]:
    return health_payload()


@router.get("")
async def analytics_tags(
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    return await list_tag_analytics(session)


@router.get("/counts", response_model=list[TagCountRowOut])
async def analytics_tag_counts(
    sort_by: Literal["count", "name"] = Query(default="count"),
    sort_dir: Literal["asc", "desc"] = Query(default="desc"),
    session: AsyncSession = Depends(get_session),
) -> list[TagCountRowOut]:
    return await list_tag_counts(
        session,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )


@router.get("/amount-summary", response_model=list[TagAmountSummaryRowOut])
async def analytics_tag_amount_summary(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    category_id: int | None = Query(default=None, ge=1),
    category_ids: list[str] | None = Query(
        default=None,
        description="Category IDs as comma-separated values and/or repeated query params",
    ),
    flow: Literal["both", "inflow", "outflow"] = Query(default="both"),
    include_transfers: bool = Query(default=False),
    sort_by: Literal["total", "avg", "count", "tag_name", "category_name"] = Query(default="total"),
    sort_dir: Literal["asc", "desc"] = Query(default="desc"),
    session: AsyncSession = Depends(get_session),
) -> list[TagAmountSummaryRowOut]:
    parsed_category_ids = parse_optional_int_list(category_ids, field_name="category_ids")
    try:
        return await list_tag_amount_summary(
            session,
            start_date=start_date,
            end_date=end_date,
            category_id=category_id,
            category_ids=parsed_category_ids,
            flow=flow,
            include_transfers=include_transfers,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )
    except AmbiguousTaxonomyFilterError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/timeseries", response_model=list[TagTimeseriesRowOut])
async def analytics_tag_timeseries(
    tag_id: int | None = Query(default=None, ge=1),
    tag_name: str | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    category_id: int | None = Query(default=None, ge=1),
    category_ids: list[str] | None = Query(
        default=None,
        description="Category IDs as comma-separated values and/or repeated query params",
    ),
    flow: Literal["both", "inflow", "outflow"] = Query(default="both"),
    include_transfers: bool = Query(default=False),
    bucket: Literal["day", "week", "month"] = Query(default="month"),
    session: AsyncSession = Depends(get_session),
) -> list[TagTimeseriesRowOut]:
    parsed_category_ids = parse_optional_int_list(category_ids, field_name="category_ids")
    try:
        return await list_tag_timeseries(
            session,
            tag_id=tag_id,
            tag_name=tag_name,
            start_date=start_date,
            end_date=end_date,
            category_id=category_id,
            category_ids=parsed_category_ids,
            flow=flow,
            include_transfers=include_transfers,
            bucket=bucket,
        )
    except (ValueError, AmbiguousTaxonomyFilterError) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/top-transactions", response_model=list[TagTopTransactionRowOut])
async def analytics_tag_top_transactions(
    tag_id: int | None = Query(default=None, ge=1),
    tag_name: str | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    category_id: int | None = Query(default=None, ge=1),
    category_ids: list[str] | None = Query(
        default=None,
        description="Category IDs as comma-separated values and/or repeated query params",
    ),
    flow: Literal["both", "inflow", "outflow"] = Query(default="both"),
    include_transfers: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> list[TagTopTransactionRowOut]:
    parsed_category_ids = parse_optional_int_list(category_ids, field_name="category_ids")
    try:
        return await list_tag_top_transactions(
            session,
            tag_id=tag_id,
            tag_name=tag_name,
            start_date=start_date,
            end_date=end_date,
            category_id=category_id,
            category_ids=parsed_category_ids,
            flow=flow,
            include_transfers=include_transfers,
            limit=limit,
            offset=offset,
        )
    except (ValueError, AmbiguousTaxonomyFilterError) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/cooccurrence", response_model=list[TagCooccurrenceRowOut])
async def analytics_tag_cooccurrence(
    tag_id: int | None = Query(default=None, ge=1),
    tag_name: str | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    category_id: int | None = Query(default=None, ge=1),
    category_ids: list[str] | None = Query(
        default=None,
        description="Category IDs as comma-separated values and/or repeated query params",
    ),
    flow: Literal["both", "inflow", "outflow"] = Query(default="both"),
    include_transfers: bool = Query(default=False),
    sort_by: Literal["count", "name"] = Query(default="count"),
    sort_dir: Literal["asc", "desc"] = Query(default="desc"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> list[TagCooccurrenceRowOut]:
    parsed_category_ids = parse_optional_int_list(category_ids, field_name="category_ids")
    try:
        return await list_tag_cooccurrence(
            session,
            tag_id=tag_id,
            tag_name=tag_name,
            start_date=start_date,
            end_date=end_date,
            category_id=category_id,
            category_ids=parsed_category_ids,
            flow=flow,
            include_transfers=include_transfers,
            sort_by=sort_by,
            sort_dir=sort_dir,
            limit=limit,
            offset=offset,
        )
    except (ValueError, AmbiguousTaxonomyFilterError) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/velocity", response_model=TagVelocityOut)
async def analytics_tag_velocity(
    tag_id: int | None = Query(default=None, ge=1),
    tag_name: str | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    category_id: int | None = Query(default=None, ge=1),
    category_ids: list[str] | None = Query(
        default=None,
        description="Category IDs as comma-separated values and/or repeated query params",
    ),
    flow: Literal["both", "inflow", "outflow"] = Query(default="both"),
    include_transfers: bool = Query(default=False),
    session: AsyncSession = Depends(get_session),
) -> TagVelocityOut:
    parsed_category_ids = parse_optional_int_list(category_ids, field_name="category_ids")
    try:
        return await get_tag_velocity(
            session,
            tag_id=tag_id,
            tag_name=tag_name,
            start_date=start_date,
            end_date=end_date,
            category_id=category_id,
            category_ids=parsed_category_ids,
            flow=flow,
            include_transfers=include_transfers,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except AmbiguousTaxonomyFilterError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.get("/overview", response_model=TagOverviewOut)
async def analytics_tag_overview(
    tag_id: int | None = Query(default=None, ge=1),
    tag_name: str | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    category_id: int | None = Query(default=None, ge=1),
    category_ids: list[str] | None = Query(
        default=None,
        description="Category IDs as comma-separated values and/or repeated query params",
    ),
    flow: Literal["both", "inflow", "outflow"] = Query(default="both"),
    include_transfers: bool = Query(default=False),
    session: AsyncSession = Depends(get_session),
) -> TagOverviewOut:
    parsed_category_ids = parse_optional_int_list(category_ids, field_name="category_ids")
    try:
        return await get_tag_overview(
            session,
            tag_id=tag_id,
            tag_name=tag_name,
            start_date=start_date,
            end_date=end_date,
            category_id=category_id,
            category_ids=parsed_category_ids,
            flow=flow,
            include_transfers=include_transfers,
        )
    except (ValueError, AmbiguousTaxonomyFilterError) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.get("/most-tagged", response_model=list[MostTaggedTransactionRowOut])
async def analytics_most_tagged_transactions(
    limit: int = Query(default=20),
    flow: Literal["both", "inflow", "outflow"] = Query(default="both"),
    session: AsyncSession = Depends(get_session),
) -> list[MostTaggedTransactionRowOut]:
    clamped_limit = max(1, min(200, int(limit)))
    return await list_most_tagged_transactions(
        session,
        limit=clamped_limit,
        flow=flow,
    )


@router.get("/transactions")
async def analytics_tags_transactions(
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    return await list_tag_transaction_analytics(session)
