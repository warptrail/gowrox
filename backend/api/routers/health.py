from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from db import get_foreign_keys_pragma, get_session

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
async def health_check(session: AsyncSession = Depends(get_session)):
    try:
        await session.execute(text("SELECT 1"))
        foreign_keys = await get_foreign_keys_pragma(session)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database unreachable: {exc}") from exc

    return {
        "status": "ok",
        "api": "reachable",
        "database": "reachable",
        "sqlite_foreign_keys": foreign_keys,
    }
