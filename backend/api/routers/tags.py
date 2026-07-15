from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import get_session
from models import Tag
from schemas.tags import TagCreateIn, TagOut, TagRenameIn, TagRenameOut
from services.tags import (
    TagConflictError,
    create_tag,
    delete_tag,
    list_tags,
    rename_tag_with_merge,
)

router = APIRouter(prefix="/api", tags=["tags"])


@router.get("/tags", response_model=list[TagOut])
async def get_tags(
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> list[TagOut]:
    rows = await list_tags(
        session,
        q=q,
        limit=limit,
        offset=offset,
    )
    return [TagOut(**row) for row in rows]


@router.post("/tags", response_model=TagOut, status_code=status.HTTP_201_CREATED)
async def post_tag(
    payload: TagCreateIn,
    session: AsyncSession = Depends(get_session),
) -> TagOut:
    try:
        created = await create_tag(session, name=payload.name)
        await session.commit()
    except TagConflictError as exc:
        await session.rollback()
        detail: dict[str, object] = {"message": str(exc)}
        if exc.existing_id is not None:
            detail["tag"] = {"id": exc.existing_id, "name": exc.name}
        raise HTTPException(status_code=409, detail=detail) from exc
    except ValueError as exc:
        await session.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        await session.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to create tag: {exc}") from exc

    return TagOut(**created)


@router.delete("/tags/{tag_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_tag(
    tag_id: int,
    session: AsyncSession = Depends(get_session),
) -> Response:
    try:
        existing_tag_id = (
            await session.execute(
                select(Tag.id).where(Tag.id == tag_id).limit(1)
            )
        ).scalar_one_or_none()
        if existing_tag_id is None:
            raise HTTPException(status_code=404, detail=f"Tag does not exist: {tag_id}")

        await delete_tag(session, tag_id=tag_id)
        await session.commit()
    except SQLAlchemyError as exc:
        await session.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to delete tag: {exc}") from exc

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/tags/{tag_id}", response_model=TagRenameOut)
async def rename_tag(
    tag_id: int,
    payload: TagRenameIn,
    session: AsyncSession = Depends(get_session),
) -> TagRenameOut:
    try:
        result = await rename_tag_with_merge(
            session,
            tag_id=tag_id,
            name=payload.name,
        )
        await session.commit()
    except LookupError as exc:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        await session.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        await session.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to rename tag: {exc}") from exc

    return TagRenameOut(**result)
