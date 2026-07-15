from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from db import get_session
from schemas.analytics import NetWorthSnapshotOut, NetWorthTimeseriesRowOut
from services.analytics_net_worth import (
    get_net_worth_snapshot_statement,
    get_net_worth_timeseries_statement,
    serialize_net_worth_snapshot_statement,
    serialize_net_worth_timeseries_statement,
)

router = APIRouter(prefix="/api/analytics/net-worth", tags=["analytics-net-worth"])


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


@router.get("/snapshot", response_model=NetWorthSnapshotOut)
async def analytics_net_worth_snapshot(
    as_of: date | None = Query(default=None, description="As-of date (YYYY-MM-DD). Defaults to today."),
    account_ids: list[str] | None = Query(
        default=None,
        description="Account IDs as comma-separated values and/or repeated query params",
    ),
    session: AsyncSession = Depends(get_session),
) -> NetWorthSnapshotOut:
    parsed_account_ids = parse_optional_int_list(account_ids, field_name="account_ids")
    statement = await get_net_worth_snapshot_statement(
        session,
        as_of=as_of or date.today(),
        account_ids=parsed_account_ids,
    )
    return NetWorthSnapshotOut(**serialize_net_worth_snapshot_statement(statement))


@router.get("/timeseries", response_model=list[NetWorthTimeseriesRowOut])
async def analytics_net_worth_timeseries(
    start_date: date = Query(..., description="Inclusive start date (YYYY-MM-DD)."),
    end_date: date = Query(..., description="Inclusive end date (YYYY-MM-DD)."),
    bucket: Literal["day", "week", "month"] = Query(default="month"),
    account_ids: list[str] | None = Query(
        default=None,
        description="Account IDs as comma-separated values and/or repeated query params",
    ),
    session: AsyncSession = Depends(get_session),
) -> list[NetWorthTimeseriesRowOut]:
    if end_date < start_date:
        raise HTTPException(status_code=400, detail="end_date must be >= start_date")

    parsed_account_ids = parse_optional_int_list(account_ids, field_name="account_ids")
    rows = await get_net_worth_timeseries_statement(
        session,
        start_date=start_date,
        end_date=end_date,
        bucket=bucket,
        account_ids=parsed_account_ids,
    )
    return [NetWorthTimeseriesRowOut(**row) for row in serialize_net_worth_timeseries_statement(rows)]
