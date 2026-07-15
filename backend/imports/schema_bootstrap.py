# backend/imports/schema_bootstrap.py
from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncEngine

from core.tag_normalization import normalize_tag_name

logger = logging.getLogger(__name__)

UNCATEGORIZED_CATEGORY_ID = 1
DELETED_CATEGORY_ID = 2

DEFAULT_UNCATEGORIZED_TRIGGER_NAME = "trg_transactions_default_uncategorized"
DEFAULT_UNCATEGORIZED_TRIGGER_SQL = """
CREATE TRIGGER IF NOT EXISTS trg_transactions_default_uncategorized
AFTER INSERT ON transactions
FOR EACH ROW
WHEN NOT EXISTS (SELECT 1 FROM transaction_categories tc WHERE tc.txn_id = NEW.id)
BEGIN
  INSERT INTO transaction_categories (txn_id, category_id, is_active, assigned_at)
  SELECT NEW.id, c.id, 1, CURRENT_TIMESTAMP
  FROM categories c
  JOIN groups g ON g.id = c.group_id
  WHERE g.name = 'Unclassified' AND c.name = 'Uncategorized'
  LIMIT 1;
END;
"""

DEFAULT_SPLIT_UNCATEGORIZED_TRIGGER_NAME = "trg_transaction_splits_default_uncategorized"
DEFAULT_SPLIT_UNCATEGORIZED_TRIGGER_SQL = """
CREATE TRIGGER IF NOT EXISTS trg_transaction_splits_default_uncategorized
AFTER INSERT ON transaction_splits
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM transaction_split_categories tsc WHERE tsc.split_id = NEW.id
)
BEGIN
  INSERT INTO transaction_split_categories (split_id, category_id, assigned_at)
  SELECT NEW.id, c.id, CURRENT_TIMESTAMP
  FROM categories c
  JOIN groups g ON g.id = c.group_id
  WHERE g.name = 'Unclassified' AND c.name = 'Uncategorized'
  LIMIT 1;
END;
"""

SQL_STATEMENTS: list[str] = [
    # --- Make imported transaction fields immutable -------------------------
    """
    CREATE TRIGGER IF NOT EXISTS trg_transactions_immutable_imported
    BEFORE UPDATE ON transactions
    FOR EACH ROW
    WHEN
      NEW.account_id         != OLD.account_id OR
      NEW.ledger_snapshot_id != OLD.ledger_snapshot_id OR
      NEW.date               != OLD.date OR
      NEW.description        != OLD.description OR
      NEW.amount             != OLD.amount OR
      NEW.source_table       != OLD.source_table OR
      NEW.source_file        != OLD.source_file OR
      NEW.source_row         != OLD.source_row
    BEGIN
      SELECT RAISE(ABORT, 'transactions are immutable: imported fields cannot be updated');
    END;
    """,

    # --- Optional: make transactions append-only (no deletes) ----------------
    """
    CREATE TRIGGER IF NOT EXISTS trg_transactions_no_delete
    BEFORE DELETE ON transactions
    FOR EACH ROW
    BEGIN
      SELECT RAISE(ABORT, 'transactions are append-only: deletes are not allowed');
    END;
    """,

    # --- Helpful indexes ----------------------------------------------------
    # You already have:
    #   - index=True on account_id, ledger_snapshot_id, date
    #   - explicit composite Index("ix_transactions_account_date", account_id, date)
    # So this one is optional; keep it if you query snapshot->transactions often.
    "CREATE INDEX IF NOT EXISTS ix_transactions_ledger_snapshot_id ON transactions(ledger_snapshot_id);",

    # This MUST be txn_id (PK) in your schema, not transaction_id.
    "CREATE INDEX IF NOT EXISTS ix_transaction_categories_txn_id ON transaction_categories(txn_id);",
    "CREATE INDEX IF NOT EXISTS ix_transaction_categories_category_id ON transaction_categories(category_id);",
    "CREATE INDEX IF NOT EXISTS ix_transaction_categories_is_active ON transaction_categories(is_active);",

    # --- Split-line category overlay ---------------------------------------
    """
    CREATE TABLE IF NOT EXISTS transaction_split_categories (
      split_id INTEGER PRIMARY KEY REFERENCES transaction_splits(id) ON DELETE CASCADE,
      category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE RESTRICT,
      assigned_at DATETIME NOT NULL
    );
    """,
    "CREATE INDEX IF NOT EXISTS ix_transaction_split_categories_split_id ON transaction_split_categories(split_id);",
    "CREATE INDEX IF NOT EXISTS ix_transaction_split_categories_category_id ON transaction_split_categories(category_id);",
    """
    CREATE TABLE IF NOT EXISTS transaction_split_tags (
      split_id INTEGER NOT NULL REFERENCES transaction_splits(id) ON DELETE CASCADE,
      tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
      tagged_at DATETIME NOT NULL,
      PRIMARY KEY (split_id, tag_id)
    );
    """,
    "CREATE INDEX IF NOT EXISTS ix_transaction_split_tags_tag_id ON transaction_split_tags(tag_id);",
    """
    CREATE TABLE IF NOT EXISTS transaction_split_notes (
      split_id INTEGER PRIMARY KEY REFERENCES transaction_splits(id) ON DELETE CASCADE,
      note TEXT NOT NULL DEFAULT '',
      updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    """,
    "CREATE INDEX IF NOT EXISTS ix_transaction_split_notes_updated_at ON transaction_split_notes(updated_at);",
    """
    CREATE TABLE IF NOT EXISTS transaction_split_metadata_snapshots (
      transaction_id INTEGER PRIMARY KEY REFERENCES transactions(id) ON DELETE CASCADE,
      category_id INTEGER REFERENCES categories(id) ON DELETE RESTRICT,
      category_is_active BOOLEAN NOT NULL DEFAULT 0,
      notes TEXT,
      custom_description VARCHAR(500),
      tag_ids_json TEXT NOT NULL DEFAULT '[]',
      created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    """,
    "CREATE INDEX IF NOT EXISTS ix_transaction_split_metadata_snapshots_category_id ON transaction_split_metadata_snapshots(category_id);",

    # --- Protected taxonomy categories cannot be deleted --------------------
    """
    CREATE TRIGGER IF NOT EXISTS trg_categories_protect_sentinel_delete
    BEFORE DELETE ON categories
    FOR EACH ROW
    WHEN OLD.id IN (1, 2)
      OR OLD.is_system = 1
      OR OLD.is_locked = 1
    BEGIN
      SELECT RAISE(ABORT, 'protected category cannot be deleted');
    END;
    """,

    """
    CREATE TRIGGER IF NOT EXISTS trg_categories_protect_sentinel_update
    BEFORE UPDATE ON categories
    FOR EACH ROW
    WHEN OLD.id IN (1, 2)
      OR OLD.is_system = 1
      OR OLD.is_locked = 1
    BEGIN
      SELECT RAISE(ABORT, 'protected category cannot be updated');
    END;
    """,

    # --- Ensure every transaction has a category assignment -----------------
    f"DROP TRIGGER IF EXISTS {DEFAULT_UNCATEGORIZED_TRIGGER_NAME};",
    DEFAULT_UNCATEGORIZED_TRIGGER_SQL,

    # --- Ensure every split line has a category assignment ------------------
    f"DROP TRIGGER IF EXISTS {DEFAULT_SPLIT_UNCATEGORIZED_TRIGGER_NAME};",
    DEFAULT_SPLIT_UNCATEGORIZED_TRIGGER_SQL,

    # Backfill existing transactions missing category assignment (idempotent).
    """
    INSERT INTO transaction_categories (txn_id, category_id, is_active, assigned_at)
    SELECT t.id, c.id, 1, CURRENT_TIMESTAMP
    FROM transactions t
    JOIN groups g ON g.name = 'Unclassified'
    JOIN categories c ON c.group_id = g.id AND c.name = 'Uncategorized'
    LEFT JOIN transaction_categories tc ON tc.txn_id = t.id
    WHERE tc.txn_id IS NULL;
    """,

    # Backfill existing split lines missing category assignment (idempotent).
    """
    INSERT INTO transaction_split_categories (split_id, category_id, assigned_at)
    SELECT ts.id, c.id, CURRENT_TIMESTAMP
    FROM transaction_splits ts
    JOIN groups g ON g.name = 'Unclassified'
    JOIN categories c ON c.group_id = g.id AND c.name = 'Uncategorized'
    LEFT JOIN transaction_split_categories tsc ON tsc.split_id = ts.id
    WHERE tsc.split_id IS NULL;
    """,
]


async def apply_schema_bootstrap(engine: AsyncEngine) -> None:
    async with engine.connect() as conn:
        await _migrate_categories_overlay(conn)
        await _migrate_categories_created_at(conn)
        await _migrate_transaction_categories_overlay(conn)
        await _migrate_tags_canonicalization(conn)
        await _migrate_tags_created_at(conn)
        await _migrate_transaction_tags_monster_quantity(conn)
        await _migrate_transaction_metadata_overlays(conn)
        await _migrate_transaction_merchant_location_overlays(conn)
        for stmt in SQL_STATEMENTS:
            await conn.exec_driver_sql(stmt)
        await conn.commit()


async def _migrate_categories_overlay(conn) -> None:  # type: ignore[no-untyped-def]
    """
    Ensure categories no longer uses soft-delete and has protection flags.
    - Removes is_deleted if present
    - Adds is_system/is_locked if missing
    - Preserves IDs and core taxonomy fields
    """
    table_names = {
        row[0]
        for row in (
            await conn.exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('categories', 'categories_new')"
            )
        ).all()
    }
    has_categories = "categories" in table_names
    has_categories_new = "categories_new" in table_names

    if not has_categories:
        if has_categories_new:
            await conn.exec_driver_sql("ALTER TABLE categories_new RENAME TO categories;")
        return

    table_info = (await conn.exec_driver_sql("PRAGMA table_info(categories)")).all()
    columns = {row[1]: row for row in table_info}
    has_is_deleted = "is_deleted" in columns
    has_is_system = "is_system" in columns
    has_is_locked = "is_locked" in columns
    has_created_at = "created_at" in columns

    needs_migration = has_is_deleted or not (has_is_system and has_is_locked)
    if not needs_migration:
        if has_categories_new:
            await conn.exec_driver_sql("DROP TABLE IF EXISTS categories_new;")
        return

    system_expr = (
        f"COALESCE(is_system, CASE WHEN id IN ({UNCATEGORIZED_CATEGORY_ID}, {DELETED_CATEGORY_ID}) THEN 1 ELSE 0 END)"
        if has_is_system
        else f"CASE WHEN id IN ({UNCATEGORIZED_CATEGORY_ID}, {DELETED_CATEGORY_ID}) THEN 1 ELSE 0 END"
    )
    locked_expr = (
        f"COALESCE(is_locked, CASE WHEN id IN ({UNCATEGORIZED_CATEGORY_ID}, {DELETED_CATEGORY_ID}) THEN 1 ELSE 0 END)"
        if has_is_locked
        else f"CASE WHEN id IN ({UNCATEGORIZED_CATEGORY_ID}, {DELETED_CATEGORY_ID}) THEN 1 ELSE 0 END"
    )

    await conn.commit()
    await conn.exec_driver_sql("PRAGMA foreign_keys=OFF;")
    await conn.exec_driver_sql("BEGIN IMMEDIATE;")
    try:
        await conn.exec_driver_sql("DROP TRIGGER IF EXISTS trg_categories_protect_sentinel_delete;")
        await conn.exec_driver_sql("DROP TRIGGER IF EXISTS trg_categories_protect_sentinel_update;")

        await conn.exec_driver_sql("DROP TABLE IF EXISTS categories_new;")
        await conn.exec_driver_sql(
            """
            CREATE TABLE categories_new (
                id INTEGER NOT NULL PRIMARY KEY,
                group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
                name VARCHAR(120) NOT NULL,
                is_transfer BOOLEAN NOT NULL DEFAULT 0,
                sort_order INTEGER NOT NULL DEFAULT 0,
                is_system BOOLEAN NOT NULL DEFAULT 0,
                is_locked BOOLEAN NOT NULL DEFAULT 0,
                created_at DATETIME,
                CONSTRAINT uq_categories_group_name UNIQUE (group_id, name)
            );
            """
        )

        await conn.exec_driver_sql(
            f"""
            INSERT INTO categories_new (
                id,
                group_id,
                name,
                is_transfer,
                sort_order,
                is_system,
                is_locked,
                created_at
            )
            SELECT
                id,
                group_id,
                name,
                CASE
                    WHEN COALESCE(report_class, 'auto') = 'transfer' THEN 1
                    ELSE 0
                END,
                COALESCE(sort_order, 0),
                {system_expr},
                {locked_expr},
                {"COALESCE(created_at, CURRENT_TIMESTAMP)" if has_created_at else "CURRENT_TIMESTAMP"}
            FROM categories;
            """
        )

        await conn.exec_driver_sql("DROP TABLE categories;")
        await conn.exec_driver_sql("ALTER TABLE categories_new RENAME TO categories;")

        await conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_categories_name ON categories(name);")
        await conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_categories_group_id ON categories(group_id);"
        )
        await conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_categories_created_at ON categories(created_at);"
        )

        await conn.exec_driver_sql("COMMIT;")
    except Exception:
        await conn.exec_driver_sql("ROLLBACK;")
        raise
    finally:
        await conn.exec_driver_sql("PRAGMA foreign_keys=ON;")


async def _migrate_categories_created_at(conn) -> None:  # type: ignore[no-untyped-def]
    table_info = (await conn.exec_driver_sql("PRAGMA table_info(categories)")).all()
    columns = {row[1] for row in table_info}
    if "created_at" not in columns:
        await conn.exec_driver_sql("ALTER TABLE categories ADD COLUMN created_at DATETIME;")

    null_count = (
        await conn.exec_driver_sql("SELECT COUNT(*) FROM categories WHERE created_at IS NULL;")
    ).scalar_one()
    if not null_count:
        await conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_categories_created_at ON categories(created_at);"
        )
        return

    await conn.exec_driver_sql("DROP TRIGGER IF EXISTS trg_categories_protect_sentinel_update;")
    await conn.exec_driver_sql(
        "UPDATE categories SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL;"
    )
    await conn.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_categories_created_at ON categories(created_at);"
    )


async def _migrate_transaction_categories_overlay(conn) -> None:  # type: ignore[no-untyped-def]
    """
    Ensure transaction_categories supports classification deactivation.
    - Adds is_active (default true)
    - Makes category_id nullable so finalize can clear category_id

    SQLite trigger safety:
    - Temporarily drops trg_transactions_default_uncategorized
    - Rebuilds table
    - Recreates trigger
    """
    table_names = {
        row[0]
        for row in (
            await conn.exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('transaction_categories', 'transaction_categories_new')"
            )
        ).all()
    }
    has_transaction_categories = "transaction_categories" in table_names
    has_transaction_categories_new = "transaction_categories_new" in table_names

    if not has_transaction_categories:
        if has_transaction_categories_new:
            # Retry safety for a previously interrupted migration.
            await conn.exec_driver_sql("ALTER TABLE transaction_categories_new RENAME TO transaction_categories;")
        return

    table_info = (await conn.exec_driver_sql("PRAGMA table_info(transaction_categories)")).all()
    columns = {row[1]: row for row in table_info}
    has_is_active = "is_active" in columns
    category_is_not_null = bool(columns.get("category_id", [None, None, None, 0])[3])

    needs_migration = not (has_is_active and not category_is_not_null)
    if not needs_migration:
        if has_transaction_categories_new:
            await conn.exec_driver_sql("DROP TABLE IF EXISTS transaction_categories_new;")
        return

    trigger_row = (
        await conn.exec_driver_sql(
            "SELECT sql FROM sqlite_master WHERE type='trigger' AND name='trg_transactions_default_uncategorized'"
        )
    ).first()
    trigger_sql = trigger_row[0] if trigger_row and trigger_row[0] else DEFAULT_UNCATEGORIZED_TRIGGER_SQL

    await conn.commit()
    await conn.exec_driver_sql("PRAGMA foreign_keys=OFF;")
    await conn.exec_driver_sql("BEGIN IMMEDIATE;")
    try:
        await conn.exec_driver_sql(
            f"DROP TRIGGER IF EXISTS {DEFAULT_UNCATEGORIZED_TRIGGER_NAME};"
        )
        logger.info(
            "schema bootstrap migration: dropped trigger %s",
            DEFAULT_UNCATEGORIZED_TRIGGER_NAME,
        )

        await conn.exec_driver_sql("DROP TABLE IF EXISTS transaction_categories_new;")
        await conn.exec_driver_sql(
            """
            CREATE TABLE transaction_categories_new (
                txn_id INTEGER PRIMARY KEY REFERENCES transactions(id) ON DELETE CASCADE,
                category_id INTEGER REFERENCES categories(id) ON DELETE RESTRICT,
                is_active BOOLEAN NOT NULL DEFAULT 1,
                assigned_at DATETIME NOT NULL
            );
            """
        )

        if has_is_active:
            await conn.exec_driver_sql(
                """
                INSERT INTO transaction_categories_new (txn_id, category_id, is_active, assigned_at)
                SELECT txn_id, category_id, COALESCE(is_active, 1), assigned_at
                FROM transaction_categories;
                """
            )
        else:
            await conn.exec_driver_sql(
                """
                INSERT INTO transaction_categories_new (txn_id, category_id, is_active, assigned_at)
                SELECT txn_id, category_id, 1, assigned_at
                FROM transaction_categories;
                """
            )

        await conn.exec_driver_sql("DROP TABLE transaction_categories;")
        await conn.exec_driver_sql(
            "ALTER TABLE transaction_categories_new RENAME TO transaction_categories;"
        )

        # Recreate key indexes immediately for safety.
        await conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_transaction_categories_txn_id ON transaction_categories(txn_id);"
        )
        await conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_transaction_categories_category_id ON transaction_categories(category_id);"
        )
        await conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_transaction_categories_is_active ON transaction_categories(is_active);"
        )

        await conn.exec_driver_sql(trigger_sql)
        logger.info(
            "schema bootstrap migration: recreated trigger %s",
            DEFAULT_UNCATEGORIZED_TRIGGER_NAME,
        )

        await conn.exec_driver_sql("COMMIT;")
    except Exception:
        await conn.exec_driver_sql("ROLLBACK;")
        raise
    finally:
        await conn.exec_driver_sql("PRAGMA foreign_keys=ON;")


async def _migrate_tags_created_at(conn) -> None:  # type: ignore[no-untyped-def]
    table_names = {
        row[0]
        for row in (
            await conn.exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='tags'"
            )
        ).all()
    }
    if "tags" not in table_names:
        return

    table_info = (await conn.exec_driver_sql("PRAGMA table_info(tags)")).all()
    columns = {row[1] for row in table_info}
    if "created_at" in columns:
        return

    await conn.exec_driver_sql("ALTER TABLE tags ADD COLUMN created_at DATETIME;")
    await conn.exec_driver_sql(
        "UPDATE tags SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL;"
    )


async def _migrate_transaction_tags_monster_quantity(conn) -> None:  # type: ignore[no-untyped-def]
    table_names = {
        row[0]
        for row in (
            await conn.exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='transaction_tags'"
            )
        ).all()
    }
    if "transaction_tags" not in table_names:
        return

    table_info = (await conn.exec_driver_sql("PRAGMA table_info(transaction_tags)")).all()
    columns = {row[1] for row in table_info}
    if "monster_quantity" in columns:
        return

    await conn.exec_driver_sql("ALTER TABLE transaction_tags ADD COLUMN monster_quantity INTEGER;")


async def _migrate_transaction_metadata_overlays(conn) -> None:  # type: ignore[no-untyped-def]
    await conn.exec_driver_sql(
        """
        CREATE TABLE IF NOT EXISTS transaction_metadata_overlays (
          id INTEGER PRIMARY KEY,
          transaction_id INTEGER NOT NULL UNIQUE REFERENCES transactions(id) ON DELETE CASCADE,
          monster_quantity INTEGER,
          created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    await conn.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_transaction_metadata_overlays_transaction_id "
        "ON transaction_metadata_overlays(transaction_id);"
    )

    table_info = (await conn.exec_driver_sql("PRAGMA table_info(transaction_metadata_overlays)")).all()
    columns = {row[1] for row in table_info}
    if "monster_quantity" not in columns:
        await conn.exec_driver_sql(
            "ALTER TABLE transaction_metadata_overlays ADD COLUMN monster_quantity INTEGER;"
        )
    await conn.exec_driver_sql(
        """
        INSERT OR IGNORE INTO transaction_metadata_overlays (
          transaction_id,
          monster_quantity,
          created_at,
          updated_at
        )
        SELECT tt.txn_id, tt.monster_quantity, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
        FROM transaction_tags tt
        JOIN tags t ON t.id = tt.tag_id
        WHERE lower(trim(t.name)) = 'monster'
          AND tt.monster_quantity IS NOT NULL;
        """
    )


async def _migrate_transaction_merchant_location_overlays(conn) -> None:  # type: ignore[no-untyped-def]
    await conn.exec_driver_sql(
        """
        CREATE TABLE IF NOT EXISTS transaction_merchant_location_overlays (
          id INTEGER PRIMARY KEY,
          transaction_id INTEGER NOT NULL UNIQUE REFERENCES transactions(id) ON DELETE CASCADE,
          merchant VARCHAR(500),
          is_online BOOLEAN NOT NULL DEFAULT 0,
          location_name VARCHAR(300),
          location_address VARCHAR(500),
          location_city VARCHAR(120),
          location_state VARCHAR(120),
          location_zipcode VARCHAR(20),
          location_country VARCHAR(120),
          location_raw_coordinates VARCHAR(120),
          location_latitude NUMERIC(10, 7),
          location_longitude NUMERIC(10, 7),
          created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    await conn.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_transaction_merchant_location_overlays_transaction_id "
        "ON transaction_merchant_location_overlays(transaction_id);"
    )
    await conn.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_transaction_merchant_location_overlays_merchant "
        "ON transaction_merchant_location_overlays(merchant);"
    )
    await conn.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_transaction_merchant_location_overlays_city_state "
        "ON transaction_merchant_location_overlays(location_city, location_state);"
    )

    table_info = (
        await conn.exec_driver_sql(
            "PRAGMA table_info(transaction_merchant_location_overlays)"
        )
    ).all()
    columns = {row[1] for row in table_info}
    additive_columns = {
        "merchant": "VARCHAR(500)",
        "is_online": "BOOLEAN NOT NULL DEFAULT 0",
        "location_name": "VARCHAR(300)",
        "location_address": "VARCHAR(500)",
        "location_city": "VARCHAR(120)",
        "location_state": "VARCHAR(120)",
        "location_zipcode": "VARCHAR(20)",
        "location_country": "VARCHAR(120)",
        "location_raw_coordinates": "VARCHAR(120)",
        "location_latitude": "NUMERIC(10, 7)",
        "location_longitude": "NUMERIC(10, 7)",
    }
    for column_name, column_type in additive_columns.items():
        if column_name not in columns:
            await conn.exec_driver_sql(
                f"ALTER TABLE transaction_merchant_location_overlays "
                f"ADD COLUMN {column_name} {column_type};"
            )


async def _migrate_tags_canonicalization(conn) -> None:  # type: ignore[no-untyped-def]
    table_names = {
        row[0]
        for row in (
            await conn.exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('tags', 'transaction_tags')"
            )
        ).all()
    }
    if "tags" not in table_names:
        return

    has_transaction_tags = "transaction_tags" in table_names

    raw_tags = (
        await conn.exec_driver_sql(
            "SELECT id, name FROM tags ORDER BY id ASC;"
        )
    ).all()
    if not raw_tags:
        await conn.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_tags_name ON tags(name);"
        )
        return

    groups: dict[str, list[tuple[int, str]]] = {}
    for row in raw_tags:
        tag_id = int(row[0])
        tag_name = row[1] if row[1] is not None else ""
        canonical = normalize_tag_name(str(tag_name))
        groups.setdefault(canonical, []).append((tag_id, str(tag_name)))

    for canonical_name, members in groups.items():
        members.sort(key=lambda item: item[0])
        winner_id = members[0][0]
        losing_ids = [tag_id for tag_id, _ in members[1:]]

        if losing_ids and has_transaction_tags:
            for losing_id in losing_ids:
                await conn.exec_driver_sql(
                    """
                    INSERT OR IGNORE INTO transaction_tags (txn_id, tag_id, tagged_at)
                    SELECT txn_id, ?, tagged_at
                    FROM transaction_tags
                    WHERE tag_id = ?;
                    """,
                    (winner_id, losing_id),
                )
                await conn.exec_driver_sql(
                    "DELETE FROM transaction_tags WHERE tag_id = ?;",
                    (losing_id,),
                )

        for losing_id in losing_ids:
            await conn.exec_driver_sql(
                "DELETE FROM tags WHERE id = ?;",
                (losing_id,),
            )

        winner_name = members[0][1]
        if winner_name != canonical_name:
            await conn.exec_driver_sql(
                "UPDATE tags SET name = ? WHERE id = ?;",
                (canonical_name, winner_id),
            )

    await conn.exec_driver_sql(
        "CREATE UNIQUE INDEX IF NOT EXISTS ix_tags_name ON tags(name);"
    )
