from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from db import get_session
from schemas.analytics import (
    CashflowByCategoryRowOut,
    CashflowByCategoryTimeseriesRowOut,
    CashflowByGroupRowOut,
    CashflowByTagRowOut,
    CashflowTagCategoryMatrixRowOut,
    CashflowSummaryOut,
    CountsByCategoryRow,
    SplitParentsSummaryOut,
    MonthlyCloseCategoryVarianceOut,
    MonthlyCloseLargestMoversOut,
    MonthlyCloseExecutiveSummaryOut,
    TagCategoryShiftRowOut,
    TagCategoryVolatilityRowOut,
    TransferPairsApplyIn,
    TransferPairsApplyOut,
    TaxonomyCountOut,
)
from services.analytics import (
    cashflow_by_category,
    cashflow_by_category_timeseries,
    cashflow_by_group,
    cashflow_by_tag,
    cashflow_tag_category_matrix,
    cashflow_summary,
    monthly_close_category_variance,
    monthly_close_largest_movers,
    monthly_close_executive_summary,
    tag_category_shift,
    tag_category_volatility,
    apply_transfer_pair_matches,
    resolve_period,
    split_parent_transactions_summary,
    taxonomy_count,
    transaction_counts_by_category,
)
from services.transactions import (
    AmbiguousTaxonomyFilterError,
    InvalidAmountError,
    InvalidFlowError,
    TransactionListFilters,
)

router = APIRouter(prefix="/api/analytics", tags=["analytics"])
legacy_router = APIRouter(prefix="/analytics", tags=["analytics"])


def parse_nonnegative_decimal(value: str) -> Decimal:
    try:
        parsed = Decimal(value.strip())
    except (InvalidOperation, AttributeError) as e:
        raise HTTPException(status_code=400, detail=f"Invalid decimal amount: {value!r}") from e
    if parsed < 0:
        raise HTTPException(status_code=400, detail="Amount must be >= 0")
    return parsed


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


@legacy_router.get("/taxonomy-count", response_model=TaxonomyCountOut)
@router.get("/taxonomy-count", response_model=TaxonomyCountOut)
async def get_taxonomy_count(
    group: str = Query(..., description="Group name, e.g. 'Unclassified'"),
    category: str = Query(..., description="Category name, e.g. 'Uncategorized'"),
    start: date | None = Query(None, description="Inclusive start date (YYYY-MM-DD)"),
    end: date | None = Query(None, description="Exclusive end date (YYYY-MM-DD)"),
    period: str | None = Query(None, description="Preset: this_month, last_month, ytd, year_2025, ..."),
    tags: Optional[List[str]] = Query(None, description="Reserved for future use; ignored for now"),
    session: AsyncSession = Depends(get_session),
) -> TaxonomyCountOut:
    try:
        start_d, end_d = resolve_period(start=start, end=end, period=period)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    count = await taxonomy_count(
        session,
        group=group,
        category=category,
        start=start_d,
        end=end_d,
        tags=tags,
    )

    return TaxonomyCountOut(
        group=group,
        category=category,
        tags=tags,
        start=start_d,
        end=end_d,
        count=count,
    )


@router.get(
    "/transactions/counts_by_category",
    response_model=list[CountsByCategoryRow],
)
async def get_transaction_counts_by_category(
    splits_mode: Literal["effective", "base_only", "splits_only"] = Query(
        default="effective"
    ),
    include_zero: bool = Query(default=False),
    include_uncategorized: bool = Query(default=False),
    start: Optional[date] = Query(default=None),
    end: Optional[date] = Query(default=None),
    account: Optional[str] = Query(default=None),
    flow: str = Query(default="both", description="both | inflow | outflow"),
    include_transfers: bool = Query(default=False),
    group_id: Optional[int] = Query(default=None),
    category_id: Optional[int] = Query(default=None),
    description_contains: Optional[str] = Query(default=None),
    magnitude_min: Optional[str] = Query(default=None),
    magnitude_max: Optional[str] = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> list[CountsByCategoryRow]:
    parsed_magnitude_min = (
        parse_nonnegative_decimal(magnitude_min) if magnitude_min is not None else None
    )
    parsed_magnitude_max = (
        parse_nonnegative_decimal(magnitude_max) if magnitude_max is not None else None
    )
    if (
        parsed_magnitude_min is not None
        and parsed_magnitude_max is not None
        and parsed_magnitude_min > parsed_magnitude_max
    ):
        raise HTTPException(
            status_code=400,
            detail="magnitude_min must be <= magnitude_max",
        )

    try:
        return await transaction_counts_by_category(
            session,
            filters=TransactionListFilters(
                start=start,
                end=end,
                account=account,
                description_contains=description_contains,
                flow=flow,
                include_transfers=include_transfers,
                magnitude_min=parsed_magnitude_min,
                magnitude_max=parsed_magnitude_max,
                group_id=group_id,
                category_id=category_id,
                splits_mode=splits_mode,
            ),
            include_zero=include_zero,
            include_uncategorized=include_uncategorized,
        )
    except InvalidAmountError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except InvalidFlowError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except AmbiguousTaxonomyFilterError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/cashflow/summary", response_model=CashflowSummaryOut)
async def get_cashflow_summary(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    account_ids: list[str] | None = Query(
        default=None,
        description="Account IDs as comma-separated values and/or repeated query params",
    ),
    flow: Literal["both", "inflow", "outflow"] = Query(default="both"),
    include_transfers: bool = Query(default=False),
    category_ids: list[str] | None = Query(
        default=None,
        description="Category IDs as comma-separated values and/or repeated query params",
    ),
    group_ids: list[str] | None = Query(
        default=None,
        description="Group IDs as comma-separated values and/or repeated query params",
    ),
    tag_ids: list[str] | None = Query(
        default=None,
        description="Tag IDs as comma-separated values and/or repeated query params",
    ),
    session: AsyncSession = Depends(get_session),
) -> CashflowSummaryOut:
    if start_date is not None and end_date is not None and end_date < start_date:
        raise HTTPException(status_code=400, detail="end_date must be >= start_date")

    parsed_account_ids = parse_optional_int_list(account_ids, field_name="account_ids")
    parsed_category_ids = parse_optional_int_list(category_ids, field_name="category_ids")
    parsed_group_ids = parse_optional_int_list(group_ids, field_name="group_ids")
    parsed_tag_ids = parse_optional_int_list(tag_ids, field_name="tag_ids")

    payload = await cashflow_summary(
        session,
        start_date=start_date,
        end_date=end_date,
        account_ids=parsed_account_ids,
        flow=flow,
        include_transfers=include_transfers,
        category_ids=parsed_category_ids,
        group_ids=parsed_group_ids,
        tag_ids=parsed_tag_ids,
    )
    return CashflowSummaryOut(**payload)


@router.get("/cashflow/by-category", response_model=list[CashflowByCategoryRowOut])
async def get_cashflow_by_category(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    account_ids: list[str] | None = Query(
        default=None,
        description="Account IDs as comma-separated values and/or repeated query params",
    ),
    flow: Literal["both", "inflow", "outflow"] = Query(default="both"),
    include_transfers: bool = Query(default=False),
    category_ids: list[str] | None = Query(
        default=None,
        description="Category IDs as comma-separated values and/or repeated query params",
    ),
    group_ids: list[str] | None = Query(
        default=None,
        description="Group IDs as comma-separated values and/or repeated query params",
    ),
    tag_ids: list[str] | None = Query(
        default=None,
        description="Tag IDs as comma-separated values and/or repeated query params",
    ),
    session: AsyncSession = Depends(get_session),
) -> list[CashflowByCategoryRowOut]:
    if start_date is not None and end_date is not None and end_date < start_date:
        raise HTTPException(status_code=400, detail="end_date must be >= start_date")

    parsed_account_ids = parse_optional_int_list(account_ids, field_name="account_ids")
    parsed_category_ids = parse_optional_int_list(category_ids, field_name="category_ids")
    parsed_group_ids = parse_optional_int_list(group_ids, field_name="group_ids")
    parsed_tag_ids = parse_optional_int_list(tag_ids, field_name="tag_ids")

    payload = await cashflow_by_category(
        session,
        start_date=start_date,
        end_date=end_date,
        account_ids=parsed_account_ids,
        flow=flow,
        include_transfers=include_transfers,
        category_ids=parsed_category_ids,
        group_ids=parsed_group_ids,
        tag_ids=parsed_tag_ids,
    )
    return [CashflowByCategoryRowOut(**row) for row in payload]


@router.get("/cashflow/by-group", response_model=list[CashflowByGroupRowOut])
async def get_cashflow_by_group(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    account_ids: list[str] | None = Query(
        default=None,
        description="Account IDs as comma-separated values and/or repeated query params",
    ),
    flow: Literal["both", "inflow", "outflow"] = Query(default="both"),
    include_transfers: bool = Query(default=False),
    category_ids: list[str] | None = Query(
        default=None,
        description="Category IDs as comma-separated values and/or repeated query params",
    ),
    group_ids: list[str] | None = Query(
        default=None,
        description="Group IDs as comma-separated values and/or repeated query params",
    ),
    tag_ids: list[str] | None = Query(
        default=None,
        description="Tag IDs as comma-separated values and/or repeated query params",
    ),
    session: AsyncSession = Depends(get_session),
) -> list[CashflowByGroupRowOut]:
    if start_date is not None and end_date is not None and end_date < start_date:
        raise HTTPException(status_code=400, detail="end_date must be >= start_date")

    parsed_account_ids = parse_optional_int_list(account_ids, field_name="account_ids")
    parsed_category_ids = parse_optional_int_list(category_ids, field_name="category_ids")
    parsed_group_ids = parse_optional_int_list(group_ids, field_name="group_ids")
    parsed_tag_ids = parse_optional_int_list(tag_ids, field_name="tag_ids")

    payload = await cashflow_by_group(
        session,
        start_date=start_date,
        end_date=end_date,
        account_ids=parsed_account_ids,
        flow=flow,
        include_transfers=include_transfers,
        category_ids=parsed_category_ids,
        group_ids=parsed_group_ids,
        tag_ids=parsed_tag_ids,
    )
    return [CashflowByGroupRowOut(**row) for row in payload]


@router.get(
    "/cashflow/by-category/timeseries",
    response_model=list[CashflowByCategoryTimeseriesRowOut],
)
async def get_cashflow_by_category_timeseries(
    start_date: date = Query(...),
    end_date: date = Query(...),
    bucket: Literal["day", "week", "month"] = Query(default="month"),
    account_ids: list[str] | None = Query(
        default=None,
        description="Account IDs as comma-separated values and/or repeated query params",
    ),
    flow: Literal["both", "inflow", "outflow"] = Query(default="both"),
    include_transfers: bool = Query(default=False),
    category_ids: list[str] | None = Query(
        default=None,
        description="Category IDs as comma-separated values and/or repeated query params",
    ),
    group_ids: list[str] | None = Query(
        default=None,
        description="Group IDs as comma-separated values and/or repeated query params",
    ),
    tag_ids: list[str] | None = Query(
        default=None,
        description="Tag IDs as comma-separated values and/or repeated query params",
    ),
    session: AsyncSession = Depends(get_session),
) -> list[CashflowByCategoryTimeseriesRowOut]:
    if end_date < start_date:
        raise HTTPException(status_code=400, detail="end_date must be >= start_date")

    parsed_account_ids = parse_optional_int_list(account_ids, field_name="account_ids")
    parsed_category_ids = parse_optional_int_list(category_ids, field_name="category_ids")
    parsed_group_ids = parse_optional_int_list(group_ids, field_name="group_ids")
    parsed_tag_ids = parse_optional_int_list(tag_ids, field_name="tag_ids")

    payload = await cashflow_by_category_timeseries(
        session,
        start_date=start_date,
        end_date=end_date,
        bucket=bucket,
        account_ids=parsed_account_ids,
        flow=flow,
        include_transfers=include_transfers,
        category_ids=parsed_category_ids,
        group_ids=parsed_group_ids,
        tag_ids=parsed_tag_ids,
    )
    return [CashflowByCategoryTimeseriesRowOut(**row) for row in payload]


@router.get("/cashflow/by-tag", response_model=list[CashflowByTagRowOut])
async def get_cashflow_by_tag(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    account_ids: list[str] | None = Query(
        default=None,
        description="Account IDs as comma-separated values and/or repeated query params",
    ),
    flow: Literal["both", "inflow", "outflow"] = Query(default="both"),
    include_transfers: bool = Query(default=False),
    category_ids: list[str] | None = Query(
        default=None,
        description="Category IDs as comma-separated values and/or repeated query params",
    ),
    group_ids: list[str] | None = Query(
        default=None,
        description="Group IDs as comma-separated values and/or repeated query params",
    ),
    tag_ids: list[str] | None = Query(
        default=None,
        description="Tag IDs as comma-separated values and/or repeated query params",
    ),
    session: AsyncSession = Depends(get_session),
) -> list[CashflowByTagRowOut]:
    if start_date is not None and end_date is not None and end_date < start_date:
        raise HTTPException(status_code=400, detail="end_date must be >= start_date")

    parsed_account_ids = parse_optional_int_list(account_ids, field_name="account_ids")
    parsed_category_ids = parse_optional_int_list(category_ids, field_name="category_ids")
    parsed_group_ids = parse_optional_int_list(group_ids, field_name="group_ids")
    parsed_tag_ids = parse_optional_int_list(tag_ids, field_name="tag_ids")

    payload = await cashflow_by_tag(
        session,
        start_date=start_date,
        end_date=end_date,
        account_ids=parsed_account_ids,
        flow=flow,
        include_transfers=include_transfers,
        category_ids=parsed_category_ids,
        group_ids=parsed_group_ids,
        tag_ids=parsed_tag_ids,
    )
    return [CashflowByTagRowOut(**row) for row in payload]


@router.get(
    "/cashflow/tag-category-matrix",
    response_model=list[CashflowTagCategoryMatrixRowOut],
)
async def get_cashflow_tag_category_matrix(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    account_ids: list[str] | None = Query(
        default=None,
        description="Account IDs as comma-separated values and/or repeated query params",
    ),
    flow: Literal["both", "inflow", "outflow"] = Query(default="both"),
    include_transfers: bool = Query(default=False),
    category_ids: list[str] | None = Query(
        default=None,
        description="Category IDs as comma-separated values and/or repeated query params",
    ),
    group_ids: list[str] | None = Query(
        default=None,
        description="Group IDs as comma-separated values and/or repeated query params",
    ),
    tag_ids: list[str] | None = Query(
        default=None,
        description="Tag IDs as comma-separated values and/or repeated query params",
    ),
    session: AsyncSession = Depends(get_session),
) -> list[CashflowTagCategoryMatrixRowOut]:
    if start_date is not None and end_date is not None and end_date < start_date:
        raise HTTPException(status_code=400, detail="end_date must be >= start_date")

    parsed_account_ids = parse_optional_int_list(account_ids, field_name="account_ids")
    parsed_category_ids = parse_optional_int_list(category_ids, field_name="category_ids")
    parsed_group_ids = parse_optional_int_list(group_ids, field_name="group_ids")
    parsed_tag_ids = parse_optional_int_list(tag_ids, field_name="tag_ids")

    payload = await cashflow_tag_category_matrix(
        session,
        start_date=start_date,
        end_date=end_date,
        account_ids=parsed_account_ids,
        flow=flow,
        include_transfers=include_transfers,
        category_ids=parsed_category_ids,
        group_ids=parsed_group_ids,
        tag_ids=parsed_tag_ids,
    )
    return [CashflowTagCategoryMatrixRowOut(**row) for row in payload]


@router.get("/patterns/tag-category-shift", response_model=list[TagCategoryShiftRowOut])
async def get_tag_category_shift(
    baseline_start_date: date = Query(...),
    baseline_end_date: date = Query(...),
    comparison_start_date: date = Query(...),
    comparison_end_date: date = Query(...),
    account_ids: list[str] | None = Query(
        default=None,
        description="Account IDs as comma-separated values and/or repeated query params",
    ),
    flow: Literal["both", "inflow", "outflow"] = Query(default="both"),
    include_transfers: bool = Query(default=False),
    category_ids: list[str] | None = Query(
        default=None,
        description="Category IDs as comma-separated values and/or repeated query params",
    ),
    group_ids: list[str] | None = Query(
        default=None,
        description="Group IDs as comma-separated values and/or repeated query params",
    ),
    tag_ids: list[str] | None = Query(
        default=None,
        description="Tag IDs as comma-separated values and/or repeated query params",
    ),
    session: AsyncSession = Depends(get_session),
) -> list[TagCategoryShiftRowOut]:
    if baseline_end_date < baseline_start_date:
        raise HTTPException(status_code=400, detail="baseline_end_date must be >= baseline_start_date")
    if comparison_end_date < comparison_start_date:
        raise HTTPException(
            status_code=400,
            detail="comparison_end_date must be >= comparison_start_date",
        )

    parsed_account_ids = parse_optional_int_list(account_ids, field_name="account_ids")
    parsed_category_ids = parse_optional_int_list(category_ids, field_name="category_ids")
    parsed_group_ids = parse_optional_int_list(group_ids, field_name="group_ids")
    parsed_tag_ids = parse_optional_int_list(tag_ids, field_name="tag_ids")

    payload = await tag_category_shift(
        session,
        baseline_start_date=baseline_start_date,
        baseline_end_date=baseline_end_date,
        comparison_start_date=comparison_start_date,
        comparison_end_date=comparison_end_date,
        account_ids=parsed_account_ids,
        flow=flow,
        include_transfers=include_transfers,
        category_ids=parsed_category_ids,
        group_ids=parsed_group_ids,
        tag_ids=parsed_tag_ids,
    )
    return [TagCategoryShiftRowOut(**row) for row in payload]


@router.get("/patterns/tag-category-volatility", response_model=list[TagCategoryVolatilityRowOut])
async def get_tag_category_volatility(
    start_date: date = Query(...),
    end_date: date = Query(...),
    bucket: Literal["day", "week", "month"] = Query(default="month"),
    account_ids: list[str] | None = Query(
        default=None,
        description="Account IDs as comma-separated values and/or repeated query params",
    ),
    flow: Literal["both", "inflow", "outflow"] = Query(default="both"),
    include_transfers: bool = Query(default=False),
    category_ids: list[str] | None = Query(
        default=None,
        description="Category IDs as comma-separated values and/or repeated query params",
    ),
    group_ids: list[str] | None = Query(
        default=None,
        description="Group IDs as comma-separated values and/or repeated query params",
    ),
    tag_ids: list[str] | None = Query(
        default=None,
        description="Tag IDs as comma-separated values and/or repeated query params",
    ),
    session: AsyncSession = Depends(get_session),
) -> list[TagCategoryVolatilityRowOut]:
    if end_date < start_date:
        raise HTTPException(status_code=400, detail="end_date must be >= start_date")

    parsed_account_ids = parse_optional_int_list(account_ids, field_name="account_ids")
    parsed_category_ids = parse_optional_int_list(category_ids, field_name="category_ids")
    parsed_group_ids = parse_optional_int_list(group_ids, field_name="group_ids")
    parsed_tag_ids = parse_optional_int_list(tag_ids, field_name="tag_ids")

    payload = await tag_category_volatility(
        session,
        start_date=start_date,
        end_date=end_date,
        bucket=bucket,
        account_ids=parsed_account_ids,
        flow=flow,
        include_transfers=include_transfers,
        category_ids=parsed_category_ids,
        group_ids=parsed_group_ids,
        tag_ids=parsed_tag_ids,
    )
    return [TagCategoryVolatilityRowOut(**row) for row in payload]


@router.get(
    "/close/monthly/executive-summary",
    response_model=MonthlyCloseExecutiveSummaryOut,
)
async def get_monthly_close_executive_summary(
    year: int = Query(..., ge=1900, le=3000),
    month: int = Query(..., ge=1, le=12),
    account_ids: list[str] | None = Query(
        default=None,
        description="Account IDs as comma-separated values and/or repeated query params",
    ),
    include_transfers: bool = Query(default=False),
    category_ids: list[str] | None = Query(
        default=None,
        description="Category IDs as comma-separated values and/or repeated query params",
    ),
    group_ids: list[str] | None = Query(
        default=None,
        description="Group IDs as comma-separated values and/or repeated query params",
    ),
    tag_ids: list[str] | None = Query(
        default=None,
        description="Tag IDs as comma-separated values and/or repeated query params",
    ),
    session: AsyncSession = Depends(get_session),
) -> MonthlyCloseExecutiveSummaryOut:
    parsed_account_ids = parse_optional_int_list(account_ids, field_name="account_ids")
    parsed_category_ids = parse_optional_int_list(category_ids, field_name="category_ids")
    parsed_group_ids = parse_optional_int_list(group_ids, field_name="group_ids")
    parsed_tag_ids = parse_optional_int_list(tag_ids, field_name="tag_ids")

    try:
        payload = await monthly_close_executive_summary(
            session,
            year=year,
            month=month,
            account_ids=parsed_account_ids,
            include_transfers=include_transfers,
            category_ids=parsed_category_ids,
            group_ids=parsed_group_ids,
            tag_ids=parsed_tag_ids,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return MonthlyCloseExecutiveSummaryOut(**payload)


@router.get(
    "/close/monthly/category-variance",
    response_model=MonthlyCloseCategoryVarianceOut,
)
async def get_monthly_close_category_variance(
    year: int = Query(..., ge=1900, le=3000),
    month: int = Query(..., ge=1, le=12),
    account_ids: list[str] | None = Query(
        default=None,
        description="Account IDs as comma-separated values and/or repeated query params",
    ),
    include_transfers: bool = Query(default=False),
    category_ids: list[str] | None = Query(
        default=None,
        description="Category IDs as comma-separated values and/or repeated query params",
    ),
    group_ids: list[str] | None = Query(
        default=None,
        description="Group IDs as comma-separated values and/or repeated query params",
    ),
    tag_ids: list[str] | None = Query(
        default=None,
        description="Tag IDs as comma-separated values and/or repeated query params",
    ),
    session: AsyncSession = Depends(get_session),
) -> MonthlyCloseCategoryVarianceOut:
    parsed_account_ids = parse_optional_int_list(account_ids, field_name="account_ids")
    parsed_category_ids = parse_optional_int_list(category_ids, field_name="category_ids")
    parsed_group_ids = parse_optional_int_list(group_ids, field_name="group_ids")
    parsed_tag_ids = parse_optional_int_list(tag_ids, field_name="tag_ids")

    try:
        payload = await monthly_close_category_variance(
            session,
            year=year,
            month=month,
            account_ids=parsed_account_ids,
            include_transfers=include_transfers,
            category_ids=parsed_category_ids,
            group_ids=parsed_group_ids,
            tag_ids=parsed_tag_ids,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return MonthlyCloseCategoryVarianceOut(**payload)


@router.get(
    "/close/monthly/largest-movers",
    response_model=MonthlyCloseLargestMoversOut,
)
async def get_monthly_close_largest_movers(
    year: int = Query(..., ge=1900, le=3000),
    month: int = Query(..., ge=1, le=12),
    limit: int = Query(default=10, ge=1, le=200),
    account_ids: list[str] | None = Query(
        default=None,
        description="Account IDs as comma-separated values and/or repeated query params",
    ),
    include_transfers: bool = Query(default=False),
    category_ids: list[str] | None = Query(
        default=None,
        description="Category IDs as comma-separated values and/or repeated query params",
    ),
    group_ids: list[str] | None = Query(
        default=None,
        description="Group IDs as comma-separated values and/or repeated query params",
    ),
    tag_ids: list[str] | None = Query(
        default=None,
        description="Tag IDs as comma-separated values and/or repeated query params",
    ),
    session: AsyncSession = Depends(get_session),
) -> MonthlyCloseLargestMoversOut:
    parsed_account_ids = parse_optional_int_list(account_ids, field_name="account_ids")
    parsed_category_ids = parse_optional_int_list(category_ids, field_name="category_ids")
    parsed_group_ids = parse_optional_int_list(group_ids, field_name="group_ids")
    parsed_tag_ids = parse_optional_int_list(tag_ids, field_name="tag_ids")

    try:
        payload = await monthly_close_largest_movers(
            session,
            year=year,
            month=month,
            limit=limit,
            account_ids=parsed_account_ids,
            include_transfers=include_transfers,
            category_ids=parsed_category_ids,
            group_ids=parsed_group_ids,
            tag_ids=parsed_tag_ids,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return MonthlyCloseLargestMoversOut(**payload)


@router.get(
    "/transactions/split_parents",
    response_model=SplitParentsSummaryOut,
)
async def get_split_parent_transactions_summary(
    status: Literal["any", "final", "draft"] = Query(default="any"),
    session: AsyncSession = Depends(get_session),
) -> SplitParentsSummaryOut:
    return SplitParentsSummaryOut(
        **await split_parent_transactions_summary(session, status=status)
    )


@router.post("/transfer_pairs/apply", response_model=TransferPairsApplyOut)
async def apply_transfer_pairs(
    payload: TransferPairsApplyIn,
    session: AsyncSession = Depends(get_session),
) -> TransferPairsApplyOut:
    parsed_tolerance = parse_nonnegative_decimal(payload.amount_tolerance)
    try:
        result = await apply_transfer_pair_matches(
            session,
            category_id=payload.category_id,
            from_account=payload.from_account,
            to_account=payload.to_account,
            start_date=payload.start_date,
            end_date=payload.end_date,
            window_days=payload.window_days,
            amount_tolerance=parsed_tolerance,
            require_opposite_sign=payload.require_opposite_sign,
            dry_run=payload.dry_run,
            only_if_uncategorized=payload.only_if_uncategorized,
            allow_overwrite=payload.allow_overwrite,
        )
        if not payload.dry_run:
            await session.commit()
    except ValueError as e:
        await session.rollback()
        raise HTTPException(status_code=400, detail=str(e)) from e
    except LookupError as e:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(e)) from e
    except Exception:
        await session.rollback()
        raise

    return TransferPairsApplyOut(**result)
