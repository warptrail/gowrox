from __future__ import annotations

import asyncio
import sys
import tempfile
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from db import Base
from imports.schema_bootstrap import apply_schema_bootstrap
from models import (
    Account,
    Category,
    Group,
    LedgerSnapshot,
    Tag,
    Transaction,
    TransactionCategory,
    TransactionDescriptionOverlay,
    TransactionNotesOverlay,
    TransactionTag,
)
from services.transactions import (
    SplitCategoryAssignmentInput,
    SplitItemInput,
    TransactionListFilters,
    assign_transaction_split_categories,
    finalize_transaction_splits,
    get_transaction_splits,
    list_transactions,
    replace_transaction_split_tags,
    replace_transaction_splits,
    reset_transaction_split,
    unsplit_transaction,
    upsert_transaction_split_note,
)


def _expect(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _now_utc() -> datetime:
    return datetime.now(UTC)


async def _seed(session: AsyncSession) -> None:
    unclassified = Group(id=1, name="Unclassified", sort_order=1)
    food = Group(id=2, name="Food", sort_order=2)
    review = Group(id=3, name="Review", sort_order=3)
    session.add_all([unclassified, food, review])

    session.add_all(
        [
            Category(
                id=1,
                group_id=1,
                name="Uncategorized",
                is_transfer=False,
                sort_order=1,
                is_system=True,
                is_locked=True,
            ),
            Category(
                id=2,
                group_id=1,
                name="Deleted Category",
                is_transfer=False,
                sort_order=2,
                is_system=True,
                is_locked=True,
            ),
            Category(id=3, group_id=2, name="Groceries", is_transfer=False, sort_order=1),
            Category(id=4, group_id=2, name="Restaurants", is_transfer=False, sort_order=2),
            Category(id=5, group_id=3, name="Needs review", is_transfer=False, sort_order=1),
        ]
    )

    account = Account(id=1, name="Checking", type="debit")
    snapshot = LedgerSnapshot(
        id=1,
        account_id=1,
        ledger_filename="ledger_test_20260101_20260131.csv",
        ledger_sha256="split-metadata-lifecycle",
        tx_min_date=date(2026, 1, 1),
        tx_max_date=date(2026, 1, 31),
    )
    session.add_all([account, snapshot])
    session.add_all(
        [
            Transaction(
                id=1,
                account_id=1,
                ledger_snapshot_id=1,
                date=date(2026, 1, 10),
                description="Market",
                amount=Decimal("-100.00"),
                source_table="card",
                source_file="ledger.csv",
                source_row=10,
            ),
            Transaction(
                id=2,
                account_id=1,
                ledger_snapshot_id=1,
                date=date(2026, 1, 11),
                description="Cafe",
                amount=Decimal("-80.00"),
                source_table="card",
                source_file="ledger.csv",
                source_row=11,
            ),
        ]
    )
    session.add_all(
        [
            Tag(id=1, name="family", created_at=_now_utc()),
            Tag(id=2, name="split-a", created_at=_now_utc()),
            Tag(id=3, name="split-b", created_at=_now_utc()),
        ]
    )
    session.add_all(
        [
            TransactionTag(txn_id=1, tag_id=1, tagged_at=_now_utc()),
            TransactionTag(txn_id=2, tag_id=1, tagged_at=_now_utc()),
            TransactionNotesOverlay(
                transaction_id=1,
                notes="parent note",
                created_at=_now_utc(),
                updated_at=_now_utc(),
            ),
            TransactionNotesOverlay(
                transaction_id=2,
                notes="reset parent note",
                created_at=_now_utc(),
                updated_at=_now_utc(),
            ),
            TransactionDescriptionOverlay(
                transaction_id=1,
                custom_description="Parent custom",
                created_at=_now_utc(),
                updated_at=_now_utc(),
            ),
            TransactionDescriptionOverlay(
                transaction_id=2,
                custom_description="Reset custom",
                created_at=_now_utc(),
                updated_at=_now_utc(),
            ),
        ]
    )
    await session.commit()

    category_links = (
        await session.execute(
            select(TransactionCategory).where(TransactionCategory.txn_id.in_([1, 2]))
        )
    ).scalars().all()
    for link in category_links:
        link.category_id = 3
        link.is_active = True
        link.assigned_at = _now_utc()
    await session.commit()


async def _exercise_unsplit(session: AsyncSession) -> None:
    draft = await replace_transaction_splits(
        session,
        transaction_id=1,
        items=[
            SplitItemInput(idx=1, description=None, amount=Decimal("-60.00")),
            SplitItemInput(idx=2, description=None, amount=Decimal("-40.00")),
        ],
        status="draft",
    )
    _expect(draft["status"] == "draft", "expected draft split")
    _expect(draft["items"][0]["description"] == "Parent custom", "description should clone")
    _expect(draft["items"][0]["category_id"] == 3, "category should clone")
    _expect(draft["items"][0]["tags"] == ["family"], "tags should clone")
    _expect(draft["items"][0]["note"] == "parent note", "note should clone")

    first_id = int(draft["items"][0]["id"])
    second_id = int(draft["items"][1]["id"])
    await assign_transaction_split_categories(
        session,
        transaction_id=1,
        assignments=[
            SplitCategoryAssignmentInput(split_id=first_id, category_id=3),
            SplitCategoryAssignmentInput(split_id=second_id, category_id=4),
        ],
    )
    await replace_transaction_split_tags(
        session,
        transaction_id=1,
        split_id=first_id,
        tag_names=["family", "split-a"],
        create_missing=True,
    )
    await replace_transaction_split_tags(
        session,
        transaction_id=1,
        split_id=second_id,
        tag_names=["split-b"],
        create_missing=True,
    )
    await upsert_transaction_split_note(
        session,
        transaction_id=1,
        split_id=first_id,
        note="first split note",
    )
    await upsert_transaction_split_note(
        session,
        transaction_id=1,
        split_id=second_id,
        note="second split note",
    )
    await session.commit()

    final = await finalize_transaction_splits(session, transaction_id=1)
    _expect(final["status"] == "final", "expected final split")

    effective_rows = await list_transactions(
        session,
        filters=TransactionListFilters(transaction_id=1, splits_mode="splits_only", limit=20),
    )
    _expect(len(effective_rows) == 2, "finalized parent should be replaced by split rows")
    _expect({row["effective_notes"] for row in effective_rows} == {"first split note", "second split note"}, "effective notes should be split notes")
    _expect({tag["name"] for row in effective_rows for tag in row["tags"]} == {"family", "split-a", "split-b"}, "effective tags should be split tags")

    result = await unsplit_transaction(session, transaction_id=1)
    _expect(result["ok"] is True, "unsplit should succeed")
    parent_rows = await list_transactions(
        session,
        filters=TransactionListFilters(transaction_id=1, splits_mode="base_only", limit=20),
    )
    parent = parent_rows[0]
    _expect(parent["category_name"] == "Needs review", "differing split categories should restore Needs review")
    _expect({tag["name"] for tag in parent["tags"]} == {"family", "split-a", "split-b"}, "unsplit should union tags")
    _expect("Merged from Split 1" in parent["effective_notes"], "distinct notes should merge into markdown sections")


async def _exercise_reset(session: AsyncSession) -> None:
    final = await replace_transaction_splits(
        session,
        transaction_id=2,
        items=[
            SplitItemInput(idx=1, description="Reset A", amount=Decimal("-30.00")),
            SplitItemInput(idx=2, description="Reset B", amount=Decimal("-50.00")),
        ],
        status="final",
    )
    first_id = int(final["items"][0]["id"])
    second_id = int(final["items"][1]["id"])
    await assign_transaction_split_categories(
        session,
        transaction_id=2,
        assignments=[
            SplitCategoryAssignmentInput(split_id=first_id, category_id=4),
            SplitCategoryAssignmentInput(split_id=second_id, category_id=4),
        ],
    )
    await replace_transaction_split_tags(
        session,
        transaction_id=2,
        split_id=first_id,
        tag_names=["split-a"],
        create_missing=True,
    )
    await upsert_transaction_split_note(
        session,
        transaction_id=2,
        split_id=first_id,
        note="reset split note",
    )
    await session.commit()

    reset = await reset_transaction_split(session, transaction_id=2)
    _expect(reset["restored_from_snapshot"] is True, "reset should use snapshot")
    parent_rows = await list_transactions(
        session,
        filters=TransactionListFilters(transaction_id=2, splits_mode="base_only", limit=20),
    )
    parent = parent_rows[0]
    _expect(parent["category_name"] == "Groceries", "reset should restore original category")
    _expect(parent["effective_notes"] == "reset parent note", "reset should restore original notes")
    _expect(parent["custom_description"] == "Reset custom", "reset should restore original custom description")
    _expect([tag["name"] for tag in parent["tags"]] == ["family"], "reset should restore original tags")


async def _run() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "split_metadata_lifecycle.db"
        engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
        session_factory = async_sessionmaker(
            engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await apply_schema_bootstrap(engine)

        async with session_factory() as session:
            await _seed(session)
            await _exercise_unsplit(session)
            await _exercise_reset(session)

        await engine.dispose()

    print("split metadata lifecycle verification passed")


if __name__ == "__main__":
    asyncio.run(_run())
