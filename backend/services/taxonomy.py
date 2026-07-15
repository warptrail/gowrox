from __future__ import annotations

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from models import Category, Group, TransactionCategory, TransactionSplitCategory


class CategoryConflictError(ValueError):
    pass


class ProtectedCategoryError(ValueError):
    pass


class SentinelCategoryMissingError(LookupError):
    pass


DELETED_CATEGORY_ID = 2
DELETED_CATEGORY_NAME = "Deleted Category"
UNCATEGORIZED_CATEGORY_ID = 1
PROTECTED_CATEGORY_IDS = frozenset({UNCATEGORIZED_CATEGORY_ID, DELETED_CATEGORY_ID})
TRANSFER_GROUP_NAME = "Transfers & Savings"


def normalize_category_name(name: str) -> str:
    return name.strip()


def normalize_group_name(name: str) -> str:
    return name.strip()


def is_transfer_group_name(name: str | None) -> bool:
    return (name or "").strip().lower() == TRANSFER_GROUP_NAME.lower()


def effective_category_is_transfer(category: Category, group: Group | None = None) -> bool:
    return bool(category.is_transfer or is_transfer_group_name(group.name if group else None))


async def taxonomy_map(session: AsyncSession) -> list[tuple[Group, list[Category]]]:
    # Fetch all groups ordered
    groups = (
        await session.execute(select(Group).order_by(Group.sort_order.asc(), Group.name.asc()))
    ).scalars().all()

    # Fetch all categories ordered
    cats = (
        await session.execute(
            select(Category).order_by(Category.group_id.asc(), Category.sort_order.asc(), Category.name.asc())
        )
    ).scalars().all()

    # Group categories by group_id
    by_gid: dict[int, list[Category]] = {}
    for c in cats:
        by_gid.setdefault(c.group_id, []).append(c)

    return [(g, by_gid.get(g.id, [])) for g in groups]


async def taxonomy_map_filtered(
    session: AsyncSession,
    *,
    group_id: int | None = None,
    group_name: str | None = None,
    search: str | None = None,
) -> list[tuple[Group, list[Category]]]:
    groups_query = select(Group)

    if group_id is not None:
        groups_query = groups_query.where(Group.id == group_id)

    if group_name is not None:
        normalized_group_name = group_name.strip().lower()
        groups_query = groups_query.where(func.lower(Group.name) == normalized_group_name)

    if search is not None:
        normalized_search = search.strip().lower()
        if normalized_search:
            groups_query = groups_query.where(func.lower(Group.name).like(f"%{normalized_search}%"))

    groups_query = groups_query.order_by(Group.name.asc(), Group.id.asc())
    groups = (await session.execute(groups_query)).scalars().all()
    if not groups:
        return []

    group_ids = [g.id for g in groups]
    cats = (
        await session.execute(
            select(Category)
            .where(Category.group_id.in_(group_ids))
            .order_by(Category.group_id.asc(), Category.sort_order.asc(), Category.name.asc())
        )
    ).scalars().all()

    by_gid: dict[int, list[Category]] = {}
    for c in cats:
        by_gid.setdefault(c.group_id, []).append(c)

    return [(g, by_gid.get(g.id, [])) for g in groups]


async def is_protected_category_id(session: AsyncSession, category_id: int) -> bool:
    if category_id in PROTECTED_CATEGORY_IDS:
        return True

    row = (
        await session.execute(
            select(Category.id)
            .where(Category.id == category_id)
            .where((Category.is_system.is_(True)) | (Category.is_locked.is_(True)))
            .limit(1)
        )
    ).scalar_one_or_none()
    return row is not None


async def get_deleted_category_id(session: AsyncSession) -> int:
    deleted_id = (
        await session.execute(
            select(Category.id)
            .where(Category.id == DELETED_CATEGORY_ID)
            .where(Category.name == DELETED_CATEGORY_NAME)
            .limit(1)
        )
    ).scalar_one_or_none()
    if deleted_id is None:
        raise SentinelCategoryMissingError(
            f'Missing sentinel category: id={DELETED_CATEGORY_ID} -> "{DELETED_CATEGORY_NAME}"'
        )
    return int(deleted_id)


async def delete_category_reassign_to_deleted(
    session: AsyncSession,
    *,
    category_id: int,
) -> tuple[int, str, int]:
    category_row = (
        await session.execute(
            select(Category.id, Category.name)
            .where(Category.id == category_id)
            .limit(1)
        )
    ).one_or_none()
    if category_row is None:
        raise LookupError(f"Category does not exist: {category_id}")

    if await is_protected_category_id(session, category_id):
        raise ProtectedCategoryError(f"Category is protected and cannot be deleted: {category_id}")

    deleted_category_id = await get_deleted_category_id(session)

    reassigned = await session.execute(
        update(TransactionCategory)
        .where(TransactionCategory.category_id == category_id)
        .values(category_id=deleted_category_id, assigned_at=func.current_timestamp())
    )
    await session.execute(
        update(TransactionSplitCategory)
        .where(TransactionSplitCategory.category_id == category_id)
        .values(category_id=deleted_category_id, assigned_at=func.current_timestamp())
    )

    await session.execute(delete(Category).where(Category.id == category_id))
    await session.flush()

    return int(reassigned.rowcount or 0), category_row.name, deleted_category_id


async def rename_category(
    session: AsyncSession,
    *,
    category_id: int,
    new_name: str,
) -> tuple[Category, bool]:
    normalized_name = normalize_category_name(new_name)
    if not normalized_name:
        raise ValueError("Category name cannot be empty")

    category = (
        await session.execute(
            select(Category)
            .where(Category.id == category_id)
            .limit(1)
        )
    ).scalar_one_or_none()
    if category is None:
        raise LookupError(f"Category does not exist: {category_id}")

    if await is_protected_category_id(session, category_id):
        raise ProtectedCategoryError(f"Category is protected and cannot be renamed: {category_id}")

    if category.name == normalized_name:
        return category, False

    existing_conflict = (
        await session.execute(
            select(Category.id)
            .where(func.lower(Category.name) == normalized_name.lower())
            .where(Category.id != category_id)
            .limit(1)
        )
    ).scalar_one_or_none()
    if existing_conflict is not None:
        raise CategoryConflictError(f"Category name already exists: {normalized_name}")

    category.name = normalized_name
    await session.flush()
    return category, True


async def move_category_to_group(
    session: AsyncSession,
    *,
    category_id: int,
    target_group_id: int,
    sort_order: int | None = None,
) -> tuple[Category, bool]:
    category = (
        await session.execute(
            select(Category)
            .where(Category.id == category_id)
            .limit(1)
        )
    ).scalar_one_or_none()
    if category is None:
        raise LookupError(f"Category does not exist: {category_id}")

    if await is_protected_category_id(session, category_id):
        raise ProtectedCategoryError(f"Category is protected and cannot be moved: {category_id}")

    target_group = (
        await session.execute(
            select(Group)
            .where(Group.id == target_group_id)
            .limit(1)
        )
    ).scalar_one_or_none()
    if target_group is None:
        raise LookupError(f"Group does not exist: {target_group_id}")

    group_changed = category.group_id != target_group_id
    should_force_transfer = is_transfer_group_name(target_group.name)
    changed = group_changed or (
        should_force_transfer and not category.is_transfer
    )
    if not changed:
        return category, False

    if sort_order is None and group_changed:
        max_sort = (
            await session.execute(
                select(func.coalesce(func.max(Category.sort_order), 0))
                .where(Category.group_id == target_group_id)
            )
        ).scalar_one()
        sort_order = int(max_sort) + 1

    category.group_id = target_group_id
    if sort_order is not None:
        category.sort_order = sort_order
    if should_force_transfer:
        category.is_transfer = True
    await session.flush()
    return category, True


async def set_category_transfer_flag(
    session: AsyncSession,
    *,
    category_id: int,
    is_transfer: bool,
) -> tuple[Category, bool]:
    row = (
        await session.execute(
            select(Category, Group)
            .join(Group, Group.id == Category.group_id)
            .where(Category.id == category_id)
            .limit(1)
        )
    ).one_or_none()
    if row is None:
        raise LookupError(f"Category does not exist: {category_id}")

    category, group = row
    effective_is_transfer = is_transfer or is_transfer_group_name(group.name)

    changed = category.is_transfer != effective_is_transfer
    if not changed:
        return category, False

    category.is_transfer = effective_is_transfer
    await session.flush()
    return category, True


async def create_category_in_existing_group_id(
    session: AsyncSession,
    *,
    group_id: int,
    category_name: str,
    sort_order: int | None = None,
    is_transfer: bool = False,
) -> tuple[Category, bool]:
    cname = normalize_category_name(category_name)
    if not cname:
        raise ValueError("Category name cannot be empty")
    if sort_order is not None and sort_order < 0:
        raise ValueError("sort_order must be >= 0")

    grp = (await session.execute(select(Group).where(Group.id == group_id).limit(1))).scalar_one_or_none()
    if grp is None:
        raise LookupError(f"Group does not exist: {group_id}")

    existing_same_group = (
        await session.execute(
            select(Category)
            .where(Category.group_id == grp.id)
            .where(func.lower(Category.name) == cname.lower())
            .limit(1)
        )
    ).scalar_one_or_none()
    if existing_same_group is not None:
        return existing_same_group, False

    existing_any_group = (
        await session.execute(
            select(Category, Group.name)
            .join(Group, Group.id == Category.group_id)
            .where(func.lower(Category.name) == cname.lower())
            .limit(1)
        )
    ).first()
    if existing_any_group is not None:
        _, other_group_name = existing_any_group
        raise CategoryConflictError(
            f"Category name already exists: {cname} (group: {other_group_name})"
        )

    # Auto sort_order if not provided
    if sort_order is None:
        max_sort = (
            await session.execute(
                select(func.coalesce(func.max(Category.sort_order), 0))
                .where(Category.group_id == grp.id)
            )
        ).scalar_one()
        sort_order = int(max_sort) + 1

    cat = Category(
        group_id=grp.id,
        name=cname,
        sort_order=sort_order,
        is_transfer=is_transfer or is_transfer_group_name(grp.name),
    )
    session.add(cat)
    await session.flush()
    return cat, True


async def create_category_in_existing_group(
    session: AsyncSession,
    *,
    group_name: str,
    category_name: str,
    sort_order: int | None = None,
    is_transfer: bool = False,
) -> tuple[Category, bool]:
    gname = normalize_group_name(group_name)

    grp = (
        await session.execute(select(Group).where(func.lower(Group.name) == gname.lower()).limit(1))
    ).scalar_one_or_none()
    if grp is None:
        raise LookupError(f"Group does not exist: {gname}")

    return await create_category_in_existing_group_id(
        session,
        group_id=grp.id,
        category_name=category_name,
        sort_order=sort_order,
        is_transfer=is_transfer,
    )
