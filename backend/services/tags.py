from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, func, insert, literal, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.tag_normalization import normalize_tag_name
from models import Tag, Transaction, TransactionMetadataOverlay, TransactionTag


MAX_TAG_NAMES_PER_REQUEST = 25


class TagConflictError(ValueError):
    def __init__(self, *, name: str, existing_id: int | None = None) -> None:
        self.name = name
        self.existing_id = existing_id
        super().__init__(f"Tag already exists: {name}")


def _normalized_sql_tag_name(column):  # type: ignore[no-untyped-def]
    normalized = func.trim(column)
    for _ in range(8):
        normalized = func.replace(normalized, "  ", " ")
    return func.lower(normalized)


def _is_unique_violation(exc: IntegrityError) -> bool:
    message = str(getattr(exc, "orig", exc)).lower()
    return "unique constraint failed" in message


def _validate_single_tag_name(name: str) -> str:
    normalized = normalize_tag_name(name)
    if not normalized:
        raise ValueError("Tag name cannot be empty")
    if "," in normalized:
        raise ValueError("Tag names cannot contain ','")
    return normalized


def _is_monster_tag_name(name: str) -> bool:
    return normalize_tag_name(name) == "monster"


def _validate_monster_quantity(monster_quantity: int | None) -> int | None:
    if monster_quantity is None:
        return None
    if monster_quantity < 1:
        raise ValueError("monster_quantity must be >= 1")
    return monster_quantity


def _normalize_bulk_name_inputs(
    names: list[str] | None,
    *,
    max_names: int,
) -> list[dict[str, str]]:
    if not names:
        raise ValueError("names is required and must be a non-empty array")

    deduped_inputs: dict[str, str] = {}
    for raw_name in names:
        normalized_name = normalize_tag_name(raw_name)
        if not normalized_name:
            continue
        if "," in normalized_name:
            raise ValueError("Tag names cannot contain ','")
        if normalized_name in deduped_inputs:
            continue
        deduped_inputs[normalized_name] = str(raw_name)

    normalized_items = [
        {"input": original, "name": normalized}
        for normalized, original in deduped_inputs.items()
    ]

    if not normalized_items:
        raise ValueError("names must include at least one non-empty value after normalization")
    if len(normalized_items) > max_names:
        raise ValueError(f"Too many tag names provided. Maximum allowed is {max_names}.")
    return normalized_items


def _normalize_tag_names(names: list[str] | None) -> list[str]:
    if not names:
        return []

    normalized: list[str] = []
    seen: set[str] = set()
    for raw in names:
        value = _validate_single_tag_name(raw)
        if value in seen:
            continue
        seen.add(value)
        normalized.append(value)
    return normalized


def _dedupe_tag_ids(tag_ids: list[int] | None) -> list[int]:
    if not tag_ids:
        return []
    deduped: list[int] = []
    seen: set[int] = set()
    for tag_id in tag_ids:
        if tag_id in seen:
            continue
        seen.add(tag_id)
        deduped.append(tag_id)
    return deduped


async def _load_transaction_or_404(session: AsyncSession, transaction_id: int) -> None:
    exists = (
        await session.execute(
            select(Transaction.id).where(Transaction.id == transaction_id).limit(1)
        )
    ).scalar_one_or_none()
    if exists is None:
        raise LookupError(f"Transaction does not exist: {transaction_id}")


async def _get_tags_by_ids_or_404(session: AsyncSession, tag_ids: list[int]) -> list[Tag]:
    if not tag_ids:
        return []

    rows = (
        await session.execute(
            select(Tag).where(Tag.id.in_(tag_ids)).order_by(Tag.id.asc())
        )
    ).scalars().all()
    by_id = {row.id: row for row in rows}
    missing = [tag_id for tag_id in tag_ids if tag_id not in by_id]
    if missing:
        if len(missing) == 1:
            raise LookupError(f"Tag does not exist: {missing[0]}")
        raise LookupError(f"Tags do not exist: {missing}")
    return [by_id[tag_id] for tag_id in tag_ids]


async def _get_tags_by_names(session: AsyncSession, names: list[str]) -> dict[str, Tag]:
    if not names:
        return {}
    rows = (
        await session.execute(
            select(Tag)
            .where(_normalized_sql_tag_name(Tag.name).in_(names))
            .order_by(Tag.id.asc())
        )
    ).scalars().all()

    by_name: dict[str, Tag] = {}
    for row in rows:
        by_name.setdefault(normalize_tag_name(row.name), row)
    return by_name


async def _get_tag_by_normalized_name(
    session: AsyncSession,
    *,
    normalized_name: str,
) -> Tag | None:
    return (
        await session.execute(
            select(Tag)
            .where(_normalized_sql_tag_name(Tag.name) == normalized_name)
            .order_by(Tag.id.asc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def _resolve_tags_by_names(
    session: AsyncSession,
    *,
    names: list[str],
    create_missing: bool,
) -> list[Tag]:
    normalized_names = _normalize_tag_names(names)
    if not normalized_names:
        return []

    existing_by_name = await _get_tags_by_names(session, normalized_names)
    missing_names = [name for name in normalized_names if name not in existing_by_name]

    if missing_names and not create_missing:
        raise LookupError(f"Tags do not exist: {missing_names}")

    if missing_names:
        await session.execute(
            insert(Tag).prefix_with("OR IGNORE"),
            [{"name": name} for name in missing_names],
        )
        existing_by_name = await _get_tags_by_names(session, normalized_names)

    return [existing_by_name[name] for name in normalized_names if name in existing_by_name]


async def _get_or_create_tag_by_normalized_name(
    session: AsyncSession,
    *,
    normalized_name: str,
) -> tuple[Tag, bool]:
    tag = await _get_tag_by_normalized_name(
        session,
        normalized_name=normalized_name,
    )
    if tag is not None:
        return tag, False

    created = False
    try:
        async with session.begin_nested():
            await session.execute(insert(Tag).values(name=normalized_name))
        created = True
    except IntegrityError as exc:
        if not _is_unique_violation(exc):
            raise

    tag = await _get_tag_by_normalized_name(
        session,
        normalized_name=normalized_name,
    )
    if tag is None:
        raise RuntimeError(f"Failed to resolve tag after insert: {normalized_name}")

    return tag, created


async def _attach_tag_to_transaction_idempotent(
    session: AsyncSession,
    *,
    transaction_id: int,
    tag_id: int,
    monster_quantity: int | None = None,
    update_monster_quantity: bool = False,
) -> bool:
    try:
        async with session.begin_nested():
            await session.execute(
                insert(TransactionTag).values(
                    txn_id=transaction_id,
                    tag_id=tag_id,
                    tagged_at=datetime.utcnow(),
                    monster_quantity=monster_quantity,
                )
            )
        return True
    except IntegrityError as exc:
        if not _is_unique_violation(exc):
            raise
        if update_monster_quantity:
            await session.execute(
                update(TransactionTag)
                .where(
                    TransactionTag.txn_id == transaction_id,
                    TransactionTag.tag_id == tag_id,
                )
                .values(monster_quantity=monster_quantity)
            )
        return False


async def list_tags(
    session: AsyncSession,
    *,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[dict]:
    stmt = select(Tag.id, Tag.name)
    if q is not None and q.strip():
        pattern = f"%{normalize_tag_name(q)}%"
        stmt = stmt.where(func.lower(Tag.name).like(pattern))

    rows = (
        await session.execute(
            stmt.order_by(func.lower(Tag.name).asc(), Tag.id.asc()).limit(limit).offset(offset)
        )
    ).all()
    return [{"id": int(tag_id), "name": name} for tag_id, name in rows]


async def create_tag(
    session: AsyncSession,
    *,
    name: str,
) -> dict:
    normalized_name = _validate_single_tag_name(name)

    existing = (
        await _get_tags_by_names(session, [normalized_name])
    ).get(normalized_name)
    if existing is not None:
        raise TagConflictError(name=existing.name, existing_id=int(existing.id))

    result = await session.execute(
        insert(Tag).prefix_with("OR IGNORE").values(name=normalized_name)
    )
    if not (result.rowcount or 0):
        existing_again = (await _get_tags_by_names(session, [normalized_name])).get(normalized_name)
        if existing_again is not None:
            raise TagConflictError(name=existing_again.name, existing_id=int(existing_again.id))
        raise RuntimeError(f"Failed to create tag: {normalized_name}")

    created = (await _get_tags_by_names(session, [normalized_name])).get(normalized_name)
    if created is None:
        raise RuntimeError(f"Failed to create tag: {normalized_name}")
    return {"id": int(created.id), "name": created.name}


async def rename_tag_with_merge(
    session: AsyncSession,
    *,
    tag_id: int,
    name: str,
) -> dict:
    async def _merge_source_into_target(*, source_id: int, target: Tag) -> dict:
        await session.execute(
            insert(TransactionTag).prefix_with("OR IGNORE").from_select(
                ["txn_id", "tag_id", "tagged_at"],
                select(
                    TransactionTag.txn_id,
                    literal(target.id),
                    TransactionTag.tagged_at,
                ).where(TransactionTag.tag_id == source_id),
            )
        )
        await session.execute(
            delete(TransactionTag).where(TransactionTag.tag_id == source_id)
        )
        await session.execute(
            delete(Tag).where(Tag.id == source_id)
        )
        await session.flush()
        return {
            "merged": True,
            "from_tag_id": int(source_id),
            "to_tag_id": int(target.id),
            "tag": {
                "id": int(target.id),
                "name": target.name,
            },
        }

    source_tag = (
        await session.execute(
            select(Tag).where(Tag.id == tag_id).limit(1)
        )
    ).scalar_one_or_none()
    if source_tag is None:
        raise LookupError(f"Tag does not exist: {tag_id}")

    normalized_name = _validate_single_tag_name(name)
    if source_tag.name == normalized_name:
        return {
            "merged": False,
            "tag": {
                "id": int(source_tag.id),
                "name": source_tag.name,
            },
        }

    target_tag = (
        await session.execute(
            select(Tag)
            .where(Tag.name == normalized_name)
            .where(Tag.id != source_tag.id)
            .limit(1)
        )
    ).scalar_one_or_none()

    if target_tag is not None:
        return await _merge_source_into_target(source_id=int(source_tag.id), target=target_tag)

    try:
        async with session.begin_nested():
            await session.execute(
                update(Tag)
                .where(Tag.id == source_tag.id)
                .values(name=normalized_name)
            )
    except IntegrityError as exc:
        if not _is_unique_violation(exc):
            raise
        target_after_conflict = (
            await session.execute(
                select(Tag)
                .where(Tag.name == normalized_name)
                .where(Tag.id != source_tag.id)
                .limit(1)
            )
        ).scalar_one_or_none()
        if target_after_conflict is None:
            raise RuntimeError(
                f"Failed to resolve rename conflict for tag_id={source_tag.id} -> {normalized_name}"
            ) from exc
        return await _merge_source_into_target(
            source_id=int(source_tag.id),
            target=target_after_conflict,
        )

    source_tag.name = normalized_name
    return {
        "merged": False,
        "tag": {
            "id": int(source_tag.id),
            "name": source_tag.name,
        },
    }


async def add_tag_to_transaction_by_name(
    session: AsyncSession,
    *,
    transaction_id: int,
    name: str,
    monster_quantity: int | None = None,
) -> dict:
    await _load_transaction_or_404(session, transaction_id)

    normalized_name = _validate_single_tag_name(name)
    quantity = _validate_monster_quantity(monster_quantity)

    tag, created = await _get_or_create_tag_by_normalized_name(
        session,
        normalized_name=normalized_name,
    )
    attached = await _attach_tag_to_transaction_idempotent(
        session,
        transaction_id=transaction_id,
        tag_id=tag.id,
        monster_quantity=quantity if _is_monster_tag_name(tag.name) else None,
        update_monster_quantity=_is_monster_tag_name(tag.name),
    )

    return {
        "transaction_id": transaction_id,
        "tag": {
            "id": int(tag.id),
            "name": tag.name,
        },
        "created": created,
        "attached": attached,
        "tags": await get_transaction_tags(session, transaction_id=transaction_id),
    }


async def add_tags_to_transaction_by_names(
    session: AsyncSession,
    *,
    transaction_id: int,
    names: list[str] | None,
    monster_quantity: int | None = None,
    max_names: int = MAX_TAG_NAMES_PER_REQUEST,
) -> dict:
    await _load_transaction_or_404(session, transaction_id)
    quantity = _validate_monster_quantity(monster_quantity)
    normalized_items = _normalize_bulk_name_inputs(
        names,
        max_names=max_names,
    )

    results: list[dict[str, object]] = []
    for item in normalized_items:
        normalized_name = item["name"]
        tag, created = await _get_or_create_tag_by_normalized_name(
            session,
            normalized_name=normalized_name,
        )
        attached = await _attach_tag_to_transaction_idempotent(
            session,
            transaction_id=transaction_id,
            tag_id=tag.id,
            monster_quantity=quantity if _is_monster_tag_name(tag.name) else None,
            update_monster_quantity=_is_monster_tag_name(tag.name),
        )
        results.append(
            {
                "input": item["input"],
                "name": normalized_name,
                "tag": {
                    "id": int(tag.id),
                    "name": tag.name,
                },
                "created": created,
                "attached": attached,
            }
        )

    return {
        "transaction_id": transaction_id,
        "results": results,
        "tags": await get_transaction_tags(session, transaction_id=transaction_id),
    }


async def delete_tag(
    session: AsyncSession,
    *,
    tag_id: int,
) -> None:
    await session.execute(delete(TransactionTag).where(TransactionTag.tag_id == tag_id))
    await session.execute(delete(Tag).where(Tag.id == tag_id))
    await session.flush()


async def get_transaction_tags(
    session: AsyncSession,
    *,
    transaction_id: int,
) -> list[dict]:
    rows = (
        await session.execute(
            select(Tag.id, Tag.name, TransactionTag.monster_quantity)
            .join(TransactionTag, TransactionTag.tag_id == Tag.id)
            .where(TransactionTag.txn_id == transaction_id)
            .order_by(func.lower(Tag.name).asc(), Tag.id.asc())
        )
    ).all()
    metadata = (
        await session.execute(
            select(TransactionMetadataOverlay.monster_quantity)
            .where(TransactionMetadataOverlay.transaction_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()
    return [
        {
            "id": int(tag_id),
            "name": name,
            "monster_quantity": (
                int(metadata) if metadata is not None else None
            ) if _is_monster_tag_name(name) else (
                int(monster_quantity) if monster_quantity is not None else None
            ),
        }
        for tag_id, name, monster_quantity in rows
    ]


async def attach_tags_to_transaction(
    session: AsyncSession,
    *,
    transaction_id: int,
    tag_ids: list[int] | None = None,
    tag_names: list[str] | None = None,
    create_missing: bool = True,
    monster_quantity: int | None = None,
) -> dict:
    await _load_transaction_or_404(session, transaction_id)
    quantity = _validate_monster_quantity(monster_quantity)

    deduped_ids = _dedupe_tag_ids(tag_ids)
    by_id_tags = await _get_tags_by_ids_or_404(session, deduped_ids)
    by_name_tags = await _resolve_tags_by_names(
        session,
        names=tag_names or [],
        create_missing=create_missing,
    )

    resolved_ids: list[int] = []
    seen: set[int] = set()
    for tag in [*by_id_tags, *by_name_tags]:
        if tag.id in seen:
            continue
        seen.add(tag.id)
        resolved_ids.append(tag.id)

    if not resolved_ids:
        raise ValueError("Provide at least one tag_id or tag_name")

    now = datetime.utcnow()
    await session.execute(
        insert(TransactionTag).prefix_with("OR IGNORE"),
        [
            {
                "txn_id": transaction_id,
                "tag_id": tag_id,
                "tagged_at": now,
                "monster_quantity": (
                    quantity
                    if any(tag.id == tag_id and _is_monster_tag_name(tag.name) for tag in [*by_id_tags, *by_name_tags])
                    else None
                ),
            }
            for tag_id in resolved_ids
        ],
    )
    monster_ids = [
        int(tag.id)
        for tag in [*by_id_tags, *by_name_tags]
        if _is_monster_tag_name(tag.name)
    ]
    if monster_ids:
        await session.execute(
            update(TransactionTag)
            .where(
                TransactionTag.txn_id == transaction_id,
                TransactionTag.tag_id.in_(monster_ids),
            )
            .values(monster_quantity=quantity)
        )
    await session.flush()
    return {
        "transaction_id": transaction_id,
        "tags": await get_transaction_tags(session, transaction_id=transaction_id),
    }


async def detach_tag_from_transaction(
    session: AsyncSession,
    *,
    transaction_id: int,
    tag_id: int,
) -> dict:
    await _load_transaction_or_404(session, transaction_id)
    await session.execute(
        delete(TransactionTag).where(
            TransactionTag.txn_id == transaction_id,
            TransactionTag.tag_id == tag_id,
        )
    )
    await session.flush()
    return {
        "transaction_id": transaction_id,
        "tags": await get_transaction_tags(session, transaction_id=transaction_id),
    }


async def replace_transaction_tags(
    session: AsyncSession,
    *,
    transaction_id: int,
    tag_ids: list[int] | None = None,
    tag_names: list[str] | None = None,
    create_missing: bool = True,
    monster_quantity: int | None = None,
) -> dict:
    await _load_transaction_or_404(session, transaction_id)
    quantity = _validate_monster_quantity(monster_quantity)

    deduped_ids = _dedupe_tag_ids(tag_ids)
    by_id_tags = await _get_tags_by_ids_or_404(session, deduped_ids)
    by_name_tags = await _resolve_tags_by_names(
        session,
        names=tag_names or [],
        create_missing=create_missing,
    )

    desired_ids: set[int] = set()
    for tag in [*by_id_tags, *by_name_tags]:
        desired_ids.add(tag.id)

    existing_ids = set(
        (
            await session.execute(
                select(TransactionTag.tag_id).where(TransactionTag.txn_id == transaction_id)
            )
        ).scalars().all()
    )

    to_remove = existing_ids - desired_ids
    if to_remove:
        await session.execute(
            delete(TransactionTag).where(
                TransactionTag.txn_id == transaction_id,
                TransactionTag.tag_id.in_(sorted(to_remove)),
            )
        )

    to_add = desired_ids - existing_ids
    if to_add:
        now = datetime.utcnow()
        await session.execute(
            insert(TransactionTag).prefix_with("OR IGNORE"),
            [
                {
                    "txn_id": transaction_id,
                    "tag_id": tag_id,
                    "tagged_at": now,
                    "monster_quantity": (
                        quantity
                        if any(tag.id == tag_id and _is_monster_tag_name(tag.name) for tag in [*by_id_tags, *by_name_tags])
                        else None
                    ),
                }
                for tag_id in sorted(to_add)
            ],
        )
    monster_ids = [
        int(tag.id)
        for tag in [*by_id_tags, *by_name_tags]
        if _is_monster_tag_name(tag.name)
    ]
    if monster_ids:
        await session.execute(
            update(TransactionTag)
            .where(
                TransactionTag.txn_id == transaction_id,
                TransactionTag.tag_id.in_(monster_ids),
            )
            .values(monster_quantity=quantity)
        )

    await session.flush()
    return {
        "transaction_id": transaction_id,
        "tags": await get_transaction_tags(session, transaction_id=transaction_id),
    }
