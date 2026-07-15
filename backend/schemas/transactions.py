from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from typing import Literal

from pydantic import BaseModel, Field


class TransactionCategoryAssignIn(BaseModel):
    category_id: int = Field(..., ge=1)


class TransactionCategoryAssignmentOut(BaseModel):
    txn_id: int
    category_id: int


class TransactionCategoryMutationOut(BaseModel):
    ok: bool = True
    message: str
    created: bool
    data: TransactionCategoryAssignmentOut


class TransactionCategoryBulkAssignIn(BaseModel):
    category_id: int = Field(..., ge=1)
    transaction_ids: list[int] = Field(..., min_length=1, max_length=5000)


class TransactionCategoryBulkAssignOut(BaseModel):
    ok: bool = True
    message: str
    category_id: int
    requested_count: int
    assigned_count: int
    created_count: int
    updated_count: int
    unchanged_count: int
    missing_transaction_ids: list[int] = Field(default_factory=list)


class CreateSplitItem(BaseModel):
    idx: int
    description: str | None = None
    amount: Decimal


class CreateSplitRequest(BaseModel):
    items: list[CreateSplitItem]
    status: Literal["draft", "final"] = "draft"


class AddSplitItemRequest(BaseModel):
    description: str | None = None
    amount: Decimal
    idx: int | None = None


class UpdateSplitItemRequest(BaseModel):
    description: str | None = None
    amount: Decimal | None = None
    idx: int | None = None


class SplitCategoryAssignIn(BaseModel):
    category_id: int = Field(..., ge=1)


class SplitCategoryBulkAssignItemIn(BaseModel):
    split_id: int = Field(..., ge=1)
    category_id: int = Field(..., ge=1)


class SplitCategoryBulkAssignIn(BaseModel):
    items: list[SplitCategoryBulkAssignItemIn]


class SplitCategoryAssignmentOut(BaseModel):
    transaction_id: int
    split_id: int
    category_id: int


class SplitCategoryMutationOut(BaseModel):
    ok: bool = True
    message: str
    created: bool
    data: SplitCategoryAssignmentOut


class SplitCategoryBulkMutationOut(BaseModel):
    ok: bool = True
    message: str
    created_count: int
    updated_count: int
    data: list[SplitCategoryAssignmentOut]


class SplitLineFeatureFlags(BaseModel):
    categories_enabled: bool = True
    tags_enabled: bool = True
    notes_enabled: bool = True


class SplitResponse(BaseModel):
    id: int | None = None
    transaction_id: int
    idx: int
    description: str | None = None
    amount: Decimal
    group_id: int | None = None
    group_name: str | None = None
    category_id: int | None = None
    category_name: str | None = None
    categorized_at: str | None = None
    classification_is_active: bool = False
    tags: list[str] = Field(default_factory=list)
    note: str | None = None


class SplitGroupResponse(BaseModel):
    transaction_id: int
    status: Literal["draft", "final"] | None = None
    items: list[SplitResponse]
    feature_flags: SplitLineFeatureFlags = Field(default_factory=SplitLineFeatureFlags)


class SplitTagsReplaceIn(BaseModel):
    tag_names: list[str] = Field(default_factory=list)
    create_missing: bool = True


class SplitTagsMutationOut(BaseModel):
    ok: bool = True
    transaction_id: int
    split_id: int
    tags: list[str] = Field(default_factory=list)


class SplitNoteUpsertIn(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class SplitNoteMutationOut(BaseModel):
    ok: bool = True
    transaction_id: int
    split_id: int
    note: str | None = None


class SplitLifecycleMutationOut(BaseModel):
    ok: bool = True
    transaction_id: int
    message: str
    restored_from_snapshot: bool = False
    split_group: SplitGroupResponse


class TransactionTagOut(BaseModel):
    id: int
    name: str
    monster_quantity: int | None = None


class TransactionMerchantLocationFields(BaseModel):
    merchant: str | None = Field(default=None, max_length=500)
    is_online: bool = False
    location_name: str | None = Field(default=None, max_length=300)
    location_address: str | None = Field(default=None, max_length=500)
    location_city: str | None = Field(default=None, max_length=120)
    location_state: str | None = Field(default=None, max_length=120)
    location_zipcode: str | None = Field(default=None, max_length=20)
    location_country: str | None = Field(default=None, max_length=120)
    location_raw_coordinates: str | None = Field(default=None, max_length=120)
    location_latitude: Decimal | None = Field(
        default=None,
        ge=Decimal("-90"),
        le=Decimal("90"),
    )
    location_longitude: Decimal | None = Field(
        default=None,
        ge=Decimal("-180"),
        le=Decimal("180"),
    )


class EffectiveTransactionResponse(BaseModel):
    id: int
    account_id: int
    account: str
    date: date
    description: str
    custom_description: str | None = None
    effective_description: str
    notes: str | None = None
    effective_notes: str | None = None
    amount: Decimal
    source_table: str
    source_file: str
    source_row: int
    ledger_snapshot_id: int
    group_id: int | None = None
    group_name: str | None = None
    category_id: int | None = None
    category_name: str | None = None
    category_is_transfer: bool | None = None
    is_transfer: bool | None = None
    categorized_at: str | None = None
    classification_is_active: bool = False
    has_final_splits: bool = False
    effective_type: Literal["base", "split"]
    parent_transaction_id: int | None = None
    split_id: int | None = None
    tags: list[TransactionTagOut] = Field(default_factory=list)
    merchant: str | None = None
    is_online: bool = False
    location_name: str | None = None
    location_address: str | None = None
    location_city: str | None = None
    location_state: str | None = None
    location_zipcode: str | None = None
    location_country: str | None = None
    location_raw_coordinates: str | None = None
    location_latitude: Decimal | None = None
    location_longitude: Decimal | None = None


class TransactionsByIdsResponse(BaseModel):
    found: list[EffectiveTransactionResponse]
    missing_ids: list[int]


class LedgerTransactionResponse(BaseModel):
    id: int
    account_id: int
    account: str
    date: date
    description: str
    amount: Decimal
    source_table: str
    source_file: str
    source_row: int
    ledger_snapshot_id: int


class LedgerTransactionsByIdsResponse(BaseModel):
    found: list[LedgerTransactionResponse]
    missing_ids: list[int]


class LedgerTransactionCountResponse(BaseModel):
    count: int
    transaction_ids: list[int] = Field(default_factory=list)
    ids_offset: int = 0
    ids_limit: int = 200
    ids_returned: int = 0


class TransactionCountResponse(BaseModel):
    count: int
    transaction_ids: list[int] = Field(default_factory=list)
    ids_offset: int = 0
    ids_limit: int = 200
    ids_returned: int = 0


class TransactionDescriptionOverlayUpsertIn(BaseModel):
    custom_description: str | None = Field(default=None, max_length=500)


class TransactionDescriptionOverlayOut(BaseModel):
    id: int
    transaction_id: int
    custom_description: str | None
    created_at: datetime
    updated_at: datetime


class TransactionDescriptionAliasUpsertIn(BaseModel):
    original_description: str = Field(min_length=1, max_length=1000)
    custom_description: str = Field(min_length=1, max_length=500)


class TransactionDescriptionAliasOut(BaseModel):
    id: int
    original_description: str
    custom_description: str
    transaction_count: int = 0
    created_at: datetime
    updated_at: datetime


class TransactionNotesOverlayUpsertIn(BaseModel):
    notes: str | None = Field(default=None, max_length=2000)


class TransactionNotesOverlayOut(BaseModel):
    id: int
    transaction_id: int
    notes: str | None
    created_at: datetime
    updated_at: datetime


class TransactionMetadataOverlayUpsertIn(BaseModel):
    monster_quantity: int | None = Field(default=None, ge=1)


class TransactionMetadataOverlayOut(BaseModel):
    id: int
    transaction_id: int
    monster_quantity: int | None
    created_at: datetime
    updated_at: datetime


class TransactionMerchantLocationOverlayUpsertIn(TransactionMerchantLocationFields):
    pass


class TransactionMerchantLocationOverlayOut(TransactionMerchantLocationFields):
    id: int
    transaction_id: int
    created_at: datetime
    updated_at: datetime


class TransactionMerchantBulkApplyIn(BaseModel):
    merchant: str = Field(..., min_length=1, max_length=500)
    match_original_description: bool = False
    match_custom_description: bool = False


class TransactionMerchantBulkApplyOut(BaseModel):
    merchant: str
    source_transaction_id: int
    matched_count: int
    created_count: int
    updated_count: int
    unchanged_count: int
    skipped_source_count: int
    transaction_ids: list[int] = Field(default_factory=list)


class TransactionReceiptUpsertIn(BaseModel):
    receipt: dict[str, Any] = Field(..., min_length=1)


class TransactionReceiptOut(BaseModel):
    id: int
    transaction_id: int
    receipt: dict[str, Any]
    created_at: datetime
    updated_at: datetime
