from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# Allow running this file directly via: python3 scripts/resequence_category_ids.py
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from db import SessionLocal
from imports.init_classification import TAXONOMY


UNCATEGORIZED_KEY = ("Unclassified", "Uncategorized")
DELETED_KEY = ("Unclassified", "Deleted Category")


@dataclass(frozen=True)
class GroupRow:
    id: int
    name: str
    sort_order: int


@dataclass(frozen=True)
class CategoryRow:
    id: int
    group_id: int
    group_name: str
    name: str
    sort_order: int


async def _load_groups(session: AsyncSession) -> list[GroupRow]:
    rows = await session.execute(
        text("SELECT id, name, sort_order FROM groups ORDER BY sort_order ASC, id ASC")
    )
    return [
        GroupRow(
            id=int(row.id),
            name=str(row.name),
            sort_order=int(row.sort_order or 0),
        )
        for row in rows
    ]


async def _load_categories(session: AsyncSession) -> list[CategoryRow]:
    rows = await session.execute(
        text(
            """
            SELECT c.id, c.group_id, g.name AS group_name, c.name, c.sort_order
            FROM categories c
            JOIN groups g ON g.id = c.group_id
            ORDER BY c.id ASC
            """
        )
    )
    return [
        CategoryRow(
            id=int(row.id),
            group_id=int(row.group_id),
            group_name=str(row.group_name),
            name=str(row.name),
            sort_order=int(row.sort_order or 0),
        )
        for row in rows
    ]


def _taxonomy_group_order() -> dict[str, int]:
    order: dict[str, int] = {}
    for idx, entry in enumerate(TAXONOMY, start=1):
        group_name = str(entry["group"])
        order[group_name] = idx
    return order


def _build_desired_category_order(
    groups: list[GroupRow],
    categories: list[CategoryRow],
) -> list[CategoryRow]:
    by_group_id: dict[int, list[CategoryRow]] = {}
    for cat in categories:
        by_group_id.setdefault(cat.group_id, []).append(cat)

    group_by_name: dict[str, GroupRow] = {g.name: g for g in groups}
    taxonomy_groups = [str(entry["group"]) for entry in TAXONOMY]
    taxonomy_categories_by_group: dict[str, list[str]] = {
        str(entry["group"]): [str(x) for x in entry["categories"]]  # type: ignore[index]
        for entry in TAXONOMY
    }
    taxonomy_group_order = _taxonomy_group_order()

    ordered: list[CategoryRow] = []

    for group_name in taxonomy_groups:
        group = group_by_name.get(group_name)
        if group is None:
            continue

        group_cats = by_group_id.get(group.id, [])
        matched_ids: set[int] = set()

        for cat_name in taxonomy_categories_by_group[group_name]:
            for cat in group_cats:
                if cat.name == cat_name and cat.id not in matched_ids:
                    ordered.append(cat)
                    matched_ids.add(cat.id)
                    break

        extras = [c for c in group_cats if c.id not in matched_ids]
        extras.sort(
            key=lambda c: (
                c.sort_order,
                c.name.lower(),
                c.id,
            )
        )
        ordered.extend(extras)

    non_taxonomy_groups = [g for g in groups if g.name not in taxonomy_group_order]
    non_taxonomy_groups.sort(key=lambda g: (g.sort_order, g.name.lower(), g.id))
    for group in non_taxonomy_groups:
        group_cats = by_group_id.get(group.id, [])
        group_cats.sort(
            key=lambda c: (
                c.sort_order,
                c.name.lower(),
                c.id,
            )
        )
        ordered.extend(group_cats)

    # If something was missed due to malformed group/category state, append by current id.
    seen = {c.id for c in ordered}
    leftovers = [c for c in categories if c.id not in seen]
    leftovers.sort(key=lambda c: c.id)
    ordered.extend(leftovers)

    return ordered


def _build_mapping(ordered: list[CategoryRow]) -> dict[int, int]:
    return {cat.id: idx for idx, cat in enumerate(ordered, start=1)}


def _validate_sentinel_ids(mapping: dict[int, int], categories: list[CategoryRow]) -> None:
    by_key: dict[tuple[str, str], CategoryRow] = {
        (cat.group_name, cat.name): cat
        for cat in categories
    }

    uncategorized = by_key.get(UNCATEGORIZED_KEY)
    deleted = by_key.get(DELETED_KEY)

    if uncategorized is None or deleted is None:
        raise RuntimeError(
            "Missing sentinel categories in group 'Unclassified': "
            "'Uncategorized' and/or 'Deleted Category'."
        )

    if mapping.get(uncategorized.id) != 1:
        raise RuntimeError(
            "Safety check failed: 'Unclassified / Uncategorized' would not map to id=1."
        )
    if mapping.get(deleted.id) != 2:
        raise RuntimeError(
            "Safety check failed: 'Unclassified / Deleted Category' would not map to id=2."
        )


async def _find_fk_columns_to_categories(session: AsyncSession) -> list[tuple[str, str]]:
    tables_result = await session.execute(
        text(
            """
            SELECT name
            FROM sqlite_master
            WHERE type='table' AND name NOT LIKE 'sqlite_%'
            ORDER BY name ASC
            """
        )
    )
    tables = [str(row.name) for row in tables_result]

    refs: set[tuple[str, str]] = set()
    for table_name in tables:
        fk_rows = await session.execute(text(f"PRAGMA foreign_key_list('{table_name}')"))
        for fk in fk_rows:
            # pragma row has columns: id, seq, table, from, to, ...
            fk_map = fk._mapping
            if str(fk_map["table"]) == "categories":
                refs.add((table_name, str(fk_map["from"])))

    refs.discard(("categories", "id"))
    return sorted(refs)


def _print_plan(
    ordered: list[CategoryRow],
    mapping: dict[int, int],
    fk_refs: list[tuple[str, str]],
    *,
    max_preview: int = 30,
) -> None:
    changed = [(c, mapping[c.id]) for c in ordered if mapping[c.id] != c.id]
    print(f"categories_total={len(ordered)}")
    print(f"id_changes={len(changed)}")
    print("fk_targets=" + ", ".join(f"{tbl}.{col}" for tbl, col in fk_refs))

    if not changed:
        return

    print(f"\nPreview first {min(max_preview, len(changed))} id changes:")
    for cat, new_id in changed[:max_preview]:
        print(
            f"  {cat.id:>4} -> {new_id:>4}  "
            f"[{cat.group_name}] {cat.name}"
        )


async def _apply_remap(
    session: AsyncSession,
    mapping: dict[int, int],
    fk_refs: list[tuple[str, str]],
) -> None:
    changed = [(old_id, new_id) for old_id, new_id in mapping.items() if old_id != new_id]
    if not changed:
        return

    max_id_result = await session.execute(text("SELECT COALESCE(MAX(id), 0) AS max_id FROM categories"))
    max_id = int(max_id_result.scalar_one())
    temp_base = max_id + 100000

    # Two-step remap avoids id collisions (A->B and B->A style swaps).
    # FK checks are temporarily disabled because intermediate ids break references.
    await session.execute(text("PRAGMA foreign_keys=OFF"))
    try:
        for old_id, _new_id in changed:
            temp_id = old_id + temp_base
            await session.execute(
                text("UPDATE categories SET id = :temp_id WHERE id = :old_id"),
                {"temp_id": temp_id, "old_id": old_id},
            )
            for table_name, column_name in fk_refs:
                await session.execute(
                    text(
                        f"UPDATE {table_name} "
                        f"SET {column_name} = :temp_id "
                        f"WHERE {column_name} = :old_id"
                    ),
                    {"temp_id": temp_id, "old_id": old_id},
                )

        for old_id, new_id in changed:
            temp_id = old_id + temp_base
            await session.execute(
                text("UPDATE categories SET id = :new_id WHERE id = :temp_id"),
                {"new_id": new_id, "temp_id": temp_id},
            )
            for table_name, column_name in fk_refs:
                await session.execute(
                    text(
                        f"UPDATE {table_name} "
                        f"SET {column_name} = :new_id "
                        f"WHERE {column_name} = :temp_id"
                    ),
                    {"new_id": new_id, "temp_id": temp_id},
                )
    finally:
        await session.execute(text("PRAGMA foreign_keys=ON"))


async def resequence_category_ids(apply: bool) -> None:
    async with SessionLocal() as session:
        groups = await _load_groups(session)
        categories = await _load_categories(session)

        ordered = _build_desired_category_order(groups, categories)
        mapping = _build_mapping(ordered)
        _validate_sentinel_ids(mapping, categories)
        fk_refs = await _find_fk_columns_to_categories(session)

        _print_plan(ordered, mapping, fk_refs)

        if not apply:
            print("\nDry run only. Re-run with --apply to commit.")
            return

        await _apply_remap(session, mapping, fk_refs)
        await session.commit()

        print("\nApplied category id resequencing successfully.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Resequence categories.id to match init_classification.py order, "
            "while preserving FK references."
        )
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply changes. If omitted, only prints a dry-run plan.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    asyncio.run(resequence_category_ids(apply=args.apply))
