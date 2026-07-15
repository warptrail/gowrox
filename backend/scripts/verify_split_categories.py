from __future__ import annotations

import asyncio
import sys
import tempfile
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from db import Base
from imports.schema_bootstrap import apply_schema_bootstrap
from models import Account, Category, Group, LedgerSnapshot, Transaction, TransactionSplit, TransactionSplitGroup
from services.transactions import (
    SplitCategoryAssignmentInput,
    TransactionListFilters,
    assign_transaction_split_categories,
    assign_transaction_split_category,
    get_transaction_splits,
    list_transactions,
    replace_transaction_split_tags,
    upsert_transaction_split_note,
)


def _expect(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _now_utc() -> datetime:
    return datetime.now(UTC)


async def _seed(session: AsyncSession) -> int:
    unclassified = Group(id=1, name="Unclassified", sort_order=1)
    food = Group(id=2, name="Food", sort_order=2)
    session.add_all([unclassified, food])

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
            Category(
                id=3,
                group_id=2,
                name="Groceries",
                is_transfer=False,
                sort_order=1,
            ),
            Category(
                id=4,
                group_id=2,
                name="Restaurants",
                is_transfer=False,
                sort_order=2,
            ),
        ]
    )

    account = Account(id=1, name="Checking", type="debit")
    snapshot = LedgerSnapshot(
        id=1,
        account_id=1,
        ledger_filename="ledger_test_20260101_20260131.csv",
        ledger_sha256="abc123",
        tx_min_date=date(2026, 1, 1),
        tx_max_date=date(2026, 1, 31),
    )
    txn = Transaction(
        id=1,
        account_id=1,
        ledger_snapshot_id=1,
        date=date(2026, 1, 10),
        description="Apple.com/Bill",
        amount=Decimal("-100.00"),
        source_table="card",
        source_file="ledger.csv",
        source_row=10,
    )

    session.add_all([account, snapshot, txn])
    session.add(
        TransactionSplitGroup(
            transaction_id=1,
            status="final",
            created_at=_now_utc(),
            updated_at=_now_utc(),
        )
    )
    session.add_all(
        [
            TransactionSplit(
                transaction_id=1,
                idx=1,
                description="Line A",
                amount=Decimal("-60.00"),
                created_at=_now_utc(),
                updated_at=_now_utc(),
            ),
            TransactionSplit(
                transaction_id=1,
                idx=2,
                description="Line B",
                amount=Decimal("-40.00"),
                created_at=_now_utc(),
                updated_at=_now_utc(),
            ),
        ]
    )
    await session.commit()
    return 1


async def _run() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "split_categories_verify.db"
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
            transaction_id = await _seed(session)

            initial = await get_transaction_splits(session, transaction_id=transaction_id)
            _expect(initial["status"] == "final", "expected final split group")
            _expect(len(initial["items"]) == 2, "expected two split lines")
            _expect(initial["feature_flags"]["categories_enabled"] is True, "categories feature should be enabled")
            _expect(initial["feature_flags"]["tags_enabled"] is True, "tags should be enabled")
            _expect(initial["feature_flags"]["notes_enabled"] is True, "notes should be enabled")

            first_split_id = int(initial["items"][0]["id"])
            second_split_id = int(initial["items"][1]["id"])

            _expect(
                int(initial["items"][0]["category_id"]) == 1,
                "default split category should be Uncategorized",
            )

            created, _ = await assign_transaction_split_category(
                session,
                transaction_id=transaction_id,
                split_id=first_split_id,
                category_id=3,
            )
            _expect(created is False, "existing default split category link should update")

            bulk_result = await assign_transaction_split_categories(
                session,
                transaction_id=transaction_id,
                assignments=[
                    SplitCategoryAssignmentInput(split_id=first_split_id, category_id=4),
                    SplitCategoryAssignmentInput(split_id=second_split_id, category_id=3),
                ],
            )
            _expect(int(bulk_result["updated_count"]) == 2, "bulk update should update two split lines")

            split_tags_result = await replace_transaction_split_tags(
                session,
                transaction_id=transaction_id,
                split_id=first_split_id,
                tag_names=["Streaming", "Music"],
                create_missing=True,
            )
            _expect(
                sorted(split_tags_result["tags"]) == ["music", "streaming"],
                "split tags should normalize and persist",
            )
            split_note_result = await upsert_transaction_split_note(
                session,
                transaction_id=transaction_id,
                split_id=first_split_id,
                note="line note",
            )
            _expect(split_note_result["note"] == "line note", "split note should persist")
            await session.commit()

            try:
                await assign_transaction_split_category(
                    session,
                    transaction_id=transaction_id,
                    split_id=999999,
                    category_id=3,
                )
                raise AssertionError("expected missing split assignment to fail")
            except LookupError:
                pass

            try:
                await assign_transaction_split_category(
                    session,
                    transaction_id=transaction_id,
                    split_id=first_split_id,
                    category_id=999999,
                )
                raise AssertionError("expected missing category assignment to fail")
            except LookupError:
                pass

            try:
                await assign_transaction_split_category(
                    session,
                    transaction_id=transaction_id,
                    split_id=first_split_id,
                    category_id=1,
                )
                raise AssertionError("expected protected category assignment to fail")
            except ValueError:
                pass

            updated = await get_transaction_splits(session, transaction_id=transaction_id)
            _expect(
                updated["items"][0]["category_name"] == "Restaurants",
                "first split line should resolve Restaurants category",
            )
            _expect(
                updated["items"][1]["category_name"] == "Groceries",
                "second split line should resolve Groceries category",
            )
            _expect(
                sorted(updated["items"][0]["tags"]) == ["music", "streaming"],
                "first split line should return split tags",
            )
            _expect(
                updated["items"][0]["note"] == "line note",
                "first split line should return split note",
            )

            split_rows = await list_transactions(
                session,
                filters=TransactionListFilters(
                    transaction_id=transaction_id,
                    splits_mode="splits_only",
                    limit=100,
                    offset=0,
                ),
            )
            _expect(len(split_rows) == 2, "splits_only should return two rows")
            category_names = {row["category_name"] for row in split_rows}
            _expect(
                category_names == {"Restaurants", "Groceries"},
                "effective split rows should expose split-level categories",
            )

        await engine.dispose()

    print("split category verification passed")


if __name__ == "__main__":
    asyncio.run(_run())
