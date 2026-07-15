from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Boolean,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db import Base


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    type: Mapped[str] = mapped_column(String(20))  # debit | credit | etc

    ledger_snapshots: Mapped[list["LedgerSnapshot"]] = relationship(
        back_populates="account",
        cascade="all, delete-orphan",
    )

    transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="account",
        cascade="all, delete-orphan",
    )


class LedgerSnapshot(Base):
    __tablename__ = "ledger_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"),
        index=True,
    )

    ledger_filename: Mapped[str] = mapped_column(String(255))
    ledger_sha256: Mapped[str] = mapped_column(String(64), unique=True, index=True)

    tx_min_date: Mapped[date] = mapped_column(Date)
    tx_max_date: Mapped[date] = mapped_column(Date)

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )

    account: Mapped["Account"] = relationship(back_populates="ledger_snapshots")

    transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="ledger_snapshot",
        cascade="all, delete-orphan",
    )


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"),
        index=True,
    )

    ledger_snapshot_id: Mapped[int] = mapped_column(
        ForeignKey("ledger_snapshots.id", ondelete="CASCADE"),
        index=True,
    )

    date: Mapped[date] = mapped_column(Date, index=True)
    description: Mapped[str] = mapped_column(String(500))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))

    source_table: Mapped[str] = mapped_column(String(100))
    source_file: Mapped[str] = mapped_column(String(200))
    source_row: Mapped[int] = mapped_column(Integer)

    account: Mapped["Account"] = relationship(back_populates="transactions")
    ledger_snapshot: Mapped["LedgerSnapshot"] = relationship(back_populates="transactions")
    split_group: Mapped["TransactionSplitGroup | None"] = relationship(
        back_populates="transaction",
        cascade="all, delete-orphan",
        uselist=False,
    )
    splits: Mapped[list["TransactionSplit"]] = relationship(
        back_populates="transaction",
        cascade="all, delete-orphan",
    )
    description_overlay: Mapped["TransactionDescriptionOverlay | None"] = relationship(
        back_populates="transaction",
        cascade="all, delete-orphan",
        uselist=False,
    )
    notes_overlay: Mapped["TransactionNotesOverlay | None"] = relationship(
        back_populates="transaction",
        cascade="all, delete-orphan",
        uselist=False,
    )
    metadata_overlay: Mapped["TransactionMetadataOverlay | None"] = relationship(
        back_populates="transaction",
        cascade="all, delete-orphan",
        uselist=False,
    )
    merchant_location_overlay: Mapped["TransactionMerchantLocationOverlay | None"] = relationship(
        back_populates="transaction",
        cascade="all, delete-orphan",
        uselist=False,
    )
    receipt: Mapped["TransactionReceipt | None"] = relationship(
        back_populates="transaction",
        cascade="all, delete-orphan",
        uselist=False,
    )
    tag_links: Mapped[list["TransactionTag"]] = relationship(
        back_populates="transaction",
        cascade="all, delete-orphan",
    )
    tags: Mapped[list["Tag"]] = relationship(
        "Tag",
        secondary="transaction_tags",
        back_populates="transactions",
        overlaps="tag_links,transaction_links,transaction,tag",
    )


Index(
    "ix_transactions_account_date",
    Transaction.account_id,
    Transaction.date,
)


class TransactionDescriptionOverlay(Base):
    __tablename__ = "transaction_description_overlays"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    custom_description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )

    transaction: Mapped["Transaction"] = relationship(back_populates="description_overlay")


class TransactionDescriptionAlias(Base):
    __tablename__ = "transaction_description_aliases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    original_description: Mapped[str] = mapped_column(String(1000), nullable=False, unique=True, index=True)
    custom_description: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )


class TransactionNotesOverlay(Base):
    __tablename__ = "transaction_notes_overlays"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    notes: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )

    transaction: Mapped["Transaction"] = relationship(back_populates="notes_overlay")


class TransactionMetadataOverlay(Base):
    __tablename__ = "transaction_metadata_overlays"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    monster_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )

    transaction: Mapped["Transaction"] = relationship(back_populates="metadata_overlay")


class TransactionMerchantLocationOverlay(Base):
    __tablename__ = "transaction_merchant_location_overlays"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    merchant: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_online: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    location_name: Mapped[str | None] = mapped_column(String(300), nullable=True)
    location_address: Mapped[str | None] = mapped_column(String(500), nullable=True)
    location_city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    location_state: Mapped[str | None] = mapped_column(String(120), nullable=True)
    location_zipcode: Mapped[str | None] = mapped_column(String(20), nullable=True)
    location_country: Mapped[str | None] = mapped_column(String(120), nullable=True)
    location_raw_coordinates: Mapped[str | None] = mapped_column(String(120), nullable=True)
    location_latitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7), nullable=True)
    location_longitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )

    transaction: Mapped["Transaction"] = relationship(
        back_populates="merchant_location_overlay"
    )


class TransactionReceipt(Base):
    __tablename__ = "transaction_receipts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    receipt_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )

    transaction: Mapped["Transaction"] = relationship(back_populates="receipt")


class TransactionSplitGroup(Base):
    __tablename__ = "transaction_split_groups"

    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )

    transaction: Mapped["Transaction"] = relationship(back_populates="split_group")


class TransactionSplit(Base):
    __tablename__ = "transaction_splits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    idx: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )

    transaction: Mapped["Transaction"] = relationship(back_populates="splits")
    split_category: Mapped["TransactionSplitCategory | None"] = relationship(
        back_populates="split",
        cascade="all, delete-orphan",
        uselist=False,
    )
    split_tag_links: Mapped[list["TransactionSplitTag"]] = relationship(
        back_populates="split",
        cascade="all, delete-orphan",
    )
    split_tags: Mapped[list["Tag"]] = relationship(
        "Tag",
        secondary="transaction_split_tags",
        back_populates="split_transactions",
        overlaps="split_tag_links,split_links,split,tag",
    )
    split_note: Mapped["TransactionSplitNote | None"] = relationship(
        back_populates="split",
        cascade="all, delete-orphan",
        uselist=False,
    )

    __table_args__ = (
        UniqueConstraint("transaction_id", "idx", name="uq_transaction_splits_transaction_id_idx"),
    )

# --- Classification overlay (v1) ---------------------------------------------

class Group(Base):
    __tablename__ = "groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    categories: Mapped[list["Category"]] = relationship(
        back_populates="group",
        cascade="all, delete-orphan",
    )


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    group_id: Mapped[int] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"),
        index=True,
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)

    # False = normal cashflow classification, True = internal transfer exclusion flag.
    is_transfer: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="0",
    )

    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_locked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )

    group: Mapped["Group"] = relationship(back_populates="categories")
    txn_links: Mapped[list["TransactionCategory"]] = relationship(
        back_populates="category",
        cascade="all, delete-orphan",
    )
    split_links: Mapped[list["TransactionSplitCategory"]] = relationship(
        back_populates="category",
    )

    __table_args__ = (
        UniqueConstraint("group_id", "name", name="uq_categories_group_name"),
    )


class TransactionCategory(Base):
    """
    1:1 assignment: each Transaction gets exactly one Category.
    (Enforced by txn_id being PK.)
    """
    __tablename__ = "transaction_categories"

    txn_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"),
        primary_key=True,
    )

    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"),
        index=True,
        nullable=True,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    assigned_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )

    txn: Mapped["Transaction"] = relationship()
    category: Mapped["Category"] = relationship(back_populates="txn_links")


class TransactionSplitCategory(Base):
    """
    1:1 assignment: each TransactionSplit gets exactly one Category.
    (Enforced by split_id being PK.)
    """
    __tablename__ = "transaction_split_categories"

    split_id: Mapped[int] = mapped_column(
        ForeignKey("transaction_splits.id", ondelete="CASCADE"),
        primary_key=True,
    )

    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )

    assigned_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )

    split: Mapped["TransactionSplit"] = relationship(back_populates="split_category")
    category: Mapped["Category"] = relationship(back_populates="split_links")


# tags ========================

class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False, unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )

    transaction_links: Mapped[list["TransactionTag"]] = relationship(
        back_populates="tag",
        cascade="all, delete-orphan",
    )
    transactions: Mapped[list["Transaction"]] = relationship(
        "Transaction",
        secondary="transaction_tags",
        back_populates="tags",
        overlaps="transaction_links,tag_links,transaction,tag",
    )
    split_links: Mapped[list["TransactionSplitTag"]] = relationship(
        back_populates="tag",
        cascade="all, delete-orphan",
    )
    split_transactions: Mapped[list["TransactionSplit"]] = relationship(
        "TransactionSplit",
        secondary="transaction_split_tags",
        back_populates="split_tags",
        overlaps="split_links,split_tag_links,split,tag",
    )

class TransactionTag(Base):
    __tablename__ = "transaction_tags"
    __table_args__ = (
        UniqueConstraint("txn_id", "tag_id", name="uq_transaction_tags_txn_id_tag_id"),
    )

    txn_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"),
        primary_key=True,
    )

    tag_id: Mapped[int] = mapped_column(
        ForeignKey("tags.id", ondelete="CASCADE"),
        primary_key=True,
    )

    tagged_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )
    monster_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)

    transaction: Mapped["Transaction"] = relationship(
        back_populates="tag_links",
        overlaps="tags,transactions",
    )
    tag: Mapped["Tag"] = relationship(
        back_populates="transaction_links",
        overlaps="tags,transactions",
    )


class TransactionSplitTag(Base):
    __tablename__ = "transaction_split_tags"
    __table_args__ = (
        UniqueConstraint("split_id", "tag_id", name="uq_transaction_split_tags_split_id_tag_id"),
    )

    split_id: Mapped[int] = mapped_column(
        ForeignKey("transaction_splits.id", ondelete="CASCADE"),
        primary_key=True,
    )

    tag_id: Mapped[int] = mapped_column(
        ForeignKey("tags.id", ondelete="CASCADE"),
        primary_key=True,
    )

    tagged_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )

    split: Mapped["TransactionSplit"] = relationship(
        back_populates="split_tag_links",
        overlaps="split_tags,split_transactions",
    )
    tag: Mapped["Tag"] = relationship(
        back_populates="split_links",
        overlaps="split_tags,split_transactions",
    )


class TransactionSplitNote(Base):
    __tablename__ = "transaction_split_notes"

    split_id: Mapped[int] = mapped_column(
        ForeignKey("transaction_splits.id", ondelete="CASCADE"),
        primary_key=True,
    )

    note: Mapped[str] = mapped_column(Text, default="", nullable=False)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )

    split: Mapped["TransactionSplit"] = relationship(back_populates="split_note")


class TransactionSplitMetadataSnapshot(Base):
    __tablename__ = "transaction_split_metadata_snapshots"

    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"),
        nullable=True,
    )
    category_is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    custom_description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    tag_ids_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )


class TransactionNote(Base):
    __tablename__ = "transaction_notes"

    txn_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"),
        primary_key=True,
    )

    note: Mapped[str] = mapped_column(Text, default="", nullable=False)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )

    txn: Mapped["Transaction"] = relationship()


# Helpful indexes for filtering / joins
Index("ix_txn_categories_category_id", TransactionCategory.category_id)
Index("ix_txn_categories_is_active", TransactionCategory.is_active)
Index("ix_txn_split_categories_category_id", TransactionSplitCategory.category_id)
Index("ix_txn_tags_tag_id", TransactionTag.tag_id)
Index("ix_txn_split_tags_tag_id", TransactionSplitTag.tag_id)
Index("ix_txn_notes_updated_at", TransactionNote.updated_at)
Index("ix_txn_split_notes_updated_at", TransactionSplitNote.updated_at)
Index("ix_transaction_splits_transaction_id_idx", TransactionSplit.transaction_id, TransactionSplit.idx)
Index("ix_transaction_split_groups_status", TransactionSplitGroup.status)
