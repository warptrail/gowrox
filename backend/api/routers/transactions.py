from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from db import get_session
from schemas.transactions import (
    AddSplitItemRequest,
    CreateSplitRequest,
    EffectiveTransactionResponse,
    LedgerTransactionCountResponse,
    LedgerTransactionResponse,
    LedgerTransactionsByIdsResponse,
    TransactionCountResponse,
    TransactionDescriptionAliasOut,
    TransactionDescriptionAliasUpsertIn,
    TransactionDescriptionOverlayOut,
    TransactionDescriptionOverlayUpsertIn,
    TransactionMerchantBulkApplyIn,
    TransactionMerchantBulkApplyOut,
    TransactionMerchantLocationOverlayOut,
    TransactionMerchantLocationOverlayUpsertIn,
    TransactionMetadataOverlayOut,
    TransactionMetadataOverlayUpsertIn,
    TransactionNotesOverlayOut,
    TransactionNotesOverlayUpsertIn,
    TransactionReceiptOut,
    TransactionReceiptUpsertIn,
    SplitCategoryAssignIn,
    SplitCategoryAssignmentOut,
    SplitCategoryBulkAssignIn,
    SplitCategoryBulkMutationOut,
    SplitCategoryMutationOut,
    SplitGroupResponse,
    SplitLifecycleMutationOut,
    SplitNoteMutationOut,
    SplitNoteUpsertIn,
    SplitTagsMutationOut,
    SplitTagsReplaceIn,
    TransactionCategoryAssignIn,
    TransactionCategoryAssignmentOut,
    TransactionCategoryBulkAssignIn,
    TransactionCategoryBulkAssignOut,
    TransactionCategoryMutationOut,
    TransactionsByIdsResponse,
    UpdateSplitItemRequest,
)
from schemas.tags import (
    TransactionTagByNameIn,
    TransactionTagByNameOut,
    TransactionTagByNamesIn,
    TransactionTagByNamesOut,
    TransactionTagMutationIn,
    TransactionTagsOut,
)
from services.tags import (
    add_tag_to_transaction_by_name as add_tag_to_transaction_by_name_service,
    add_tags_to_transaction_by_names as add_tags_to_transaction_by_names_service,
    attach_tags_to_transaction as attach_tags_to_transaction_service,
    detach_tag_from_transaction as detach_tag_from_transaction_service,
    replace_transaction_tags as replace_transaction_tags_service,
)
from services.transactions import (
    AmbiguousTaxonomyFilterError,
    CategoryAssignmentConflictError,
    CategoryAssignmentPersistenceError,
    InvalidAmountError,
    InvalidCursorError,
    InvalidFlowError,
    InvalidTagMatchError,
    InvalidSortError,
    LedgerTransactionListFilters,
    SplitCategoryAssignmentConflictError,
    SplitCategoryAssignmentInput,
    SplitCategoryAssignmentPersistenceError,
    SplitItemInput,
    SplitValidationError,
    TransactionListFilters,
    UNSET,
    apply_merchant_to_matching_transactions as apply_merchant_to_matching_transactions_service,
    assign_transaction_split_categories as assign_transaction_split_categories_service,
    assign_transaction_split_category as assign_transaction_split_category_service,
    assign_transaction_categories_bulk as assign_transaction_categories_bulk_service,
    assign_transaction_categories_by_source_table as assign_transaction_categories_by_source_table_service,
    assign_transaction_category as assign_transaction_category_service,
    add_transaction_split_item as add_transaction_split_item_service,
    clear_draft_transaction_splits as clear_draft_transaction_splits_service,
    clear_final_transaction_splits as clear_final_transaction_splits_service,
    count_transactions as count_transactions_service,
    count_ledger_transactions as count_ledger_transactions_service,
    delete_transaction_split_item as delete_transaction_split_item_service,
    delete_transaction_splits as delete_transaction_splits_service,
    finalize_transaction_splits as finalize_transaction_splits_service,
    get_ledger_transactions_by_ids as get_ledger_transactions_by_ids_service,
    get_transaction_merchant_location_overlay as get_transaction_merchant_location_overlay_service,
    get_transaction_by_id as get_transaction_by_id_service,
    get_transactions_by_ids as get_transactions_by_ids_service,
    get_transaction_splits as get_transaction_splits_service,
    list_ledger_transactions as list_ledger_transactions_service,
    list_transactions as list_transactions_service,
    list_transaction_description_aliases as list_transaction_description_aliases_service,
    replace_transaction_split_tags as replace_transaction_split_tags_service,
    replace_transaction_splits as replace_transaction_splits_service,
    reset_transaction_split as reset_transaction_split_service,
    delete_transaction_description_alias as delete_transaction_description_alias_service,
    delete_transaction_merchant_location_overlay as delete_transaction_merchant_location_overlay_service,
    unsplit_transaction as unsplit_transaction_service,
    upsert_transaction_description_alias as upsert_transaction_description_alias_service,
    upsert_transaction_description_overlay as upsert_transaction_description_overlay_service,
    upsert_transaction_merchant_location_overlay as upsert_transaction_merchant_location_overlay_service,
    upsert_transaction_metadata_overlay as upsert_transaction_metadata_overlay_service,
    upsert_transaction_notes_overlay as upsert_transaction_notes_overlay_service,
    upsert_transaction_split_note as upsert_transaction_split_note_service,
    get_transaction_receipt as get_transaction_receipt_service,
    upsert_transaction_receipt as upsert_transaction_receipt_service,
    delete_transaction_receipt as delete_transaction_receipt_service,
    update_transaction_split_item as update_transaction_split_item_service,
)

router = APIRouter(prefix="/api", tags=["transactions"])
MAX_TRANSACTION_IDS = 500


def parse_nonnegative_decimal(value: str) -> Decimal:
    try:
        parsed = Decimal(value.strip())
    except (InvalidOperation, AttributeError) as e:
        raise HTTPException(status_code=400, detail=f"Invalid decimal amount: {value!r}") from e
    if parsed < 0:
        raise HTTPException(status_code=400, detail="Amount must be >= 0")
    return parsed


def parse_transaction_ids(raw_ids: list[str] | None) -> list[int]:
    if not raw_ids:
        raise HTTPException(
            status_code=400,
            detail="ids is required. Provide ids as comma-separated values or repeated query params.",
        )

    parsed_ids: list[int] = []
    for raw_value in raw_ids:
        for part in raw_value.split(","):
            token = part.strip()
            if not token:
                raise HTTPException(status_code=400, detail="ids contains an empty value")
            try:
                parsed_ids.append(int(token))
            except ValueError as e:
                raise HTTPException(status_code=400, detail=f"ids must be integers. Invalid value: {token!r}") from e

    deduped_ids: list[int] = []
    seen: set[int] = set()
    for txn_id in parsed_ids:
        if txn_id in seen:
            continue
        seen.add(txn_id)
        deduped_ids.append(txn_id)

    if not deduped_ids:
        raise HTTPException(status_code=400, detail="ids must include at least one integer")
    if len(deduped_ids) > MAX_TRANSACTION_IDS:
        raise HTTPException(
            status_code=400,
            detail=f"Too many ids provided. Maximum allowed is {MAX_TRANSACTION_IDS}.",
        )
    return deduped_ids


def parse_optional_int_list(raw_values: list[str] | None, *, field_name: str) -> list[int] | None:
    if raw_values is None:
        return None

    parsed_values: list[int] = []
    for raw_value in raw_values:
        for part in raw_value.split(","):
            token = part.strip()
            if not token:
                raise HTTPException(status_code=400, detail=f"{field_name} contains an empty value")
            try:
                parsed = int(token)
            except ValueError as e:
                raise HTTPException(
                    status_code=400,
                    detail=f"{field_name} must be integers. Invalid value: {token!r}",
                ) from e
            if parsed < 1:
                raise HTTPException(status_code=400, detail=f"{field_name} values must be >= 1")
            parsed_values.append(parsed)

    deduped_values: list[int] = []
    seen: set[int] = set()
    for value in parsed_values:
        if value in seen:
            continue
        seen.add(value)
        deduped_values.append(value)

    if not deduped_values:
        raise HTTPException(
            status_code=400,
            detail=f"{field_name} must include at least one integer when provided",
        )
    return deduped_values


@router.get("/transactions", response_model=list[EffectiveTransactionResponse])
async def list_transactions(
    start: Optional[date] = Query(default=None),
    end: Optional[date] = Query(default=None),
    account: Optional[str] = Query(default=None),
    source_table: Optional[str] = Query(default=None),
    description_contains: Optional[str] = Query(default=None),
    notes_contains: Optional[str] = Query(default=None),
    amount: Optional[str] = Query(default=None, description="Positive magnitude bound for amount range"),
    amount_exact: Optional[str] = Query(default=None, description="Positive exact amount magnitude"),
    flow: str = Query(default="both", description="both | inflow | outflow"),
    include_transfers: bool = Query(default=False),
    amount_min: Optional[str] = Query(default=None, description="Minimum amount (inclusive)"),
    amount_max: Optional[str] = Query(default=None, description="Maximum amount (inclusive)"),
    magnitude_min: Optional[str] = Query(default=None, description="Minimum absolute amount (inclusive)"),
    magnitude_max: Optional[str] = Query(default=None, description="Maximum absolute amount (inclusive)"),
    group_id: Optional[int] = Query(default=None),
    group_name: Optional[str] = Query(default=None),
    category_id: Optional[int] = Query(default=None),
    category_ids: Optional[list[int]] = Query(default=None),
    category_name: Optional[str] = Query(default=None),
    tag_id: Optional[int] = Query(default=None, ge=1),
    tag: Optional[str] = Query(default=None),
    tag_ids: list[str] | None = Query(
        default=None,
        description="Tag IDs as comma-separated values and/or repeated query params",
    ),
    tag_match: Literal["any", "all"] = Query(default="any"),
    sort_by: str = Query(default="date"),
    sort_dir: str = Query(default="asc"),
    limit: int = Query(default=200, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
    before_date: Optional[date] = Query(default=None),
    before_id: Optional[int] = Query(default=None, ge=1),
    after_date: Optional[date] = Query(default=None),
    after_id: Optional[int] = Query(default=None, ge=1),
    splits_mode: Literal["effective", "base_only", "splits_only"] = Query(default="splits_only"),
    include_base_if_split: bool = Query(default=False),
    session: AsyncSession = Depends(get_session),
):
    parsed_tag_ids = parse_optional_int_list(tag_ids, field_name="tag_ids")
    parsed_magnitude_min = (
        parse_nonnegative_decimal(magnitude_min) if magnitude_min is not None else None
    )
    parsed_magnitude_max = (
        parse_nonnegative_decimal(magnitude_max) if magnitude_max is not None else None
    )
    if (
        parsed_magnitude_min is not None
        and parsed_magnitude_max is not None
        and parsed_magnitude_min > parsed_magnitude_max
    ):
        raise HTTPException(
            status_code=400,
            detail="magnitude_min must be <= magnitude_max",
        )

    try:
        return await list_transactions_service(
            session,
            filters=TransactionListFilters(
                start=start,
                end=end,
                account=account,
                source_table=source_table,
                description_contains=description_contains,
                notes_contains=notes_contains,
                amount=amount,
                amount_exact=amount_exact,
                flow=flow,
                include_transfers=include_transfers,
                amount_min=amount_min,
                amount_max=amount_max,
                magnitude_min=parsed_magnitude_min,
                magnitude_max=parsed_magnitude_max,
                group_id=group_id,
                group_name=group_name,
                category_id=category_id,
                category_ids=category_ids,
                category_name=category_name,
                tag_id=tag_id,
                tag=tag,
                tag_ids=parsed_tag_ids,
                tag_match=tag_match,
                sort_by=sort_by,
                sort_dir=sort_dir,
                limit=limit,
                offset=offset,
                before_date=before_date,
                before_id=before_id,
                after_date=after_date,
                after_id=after_id,
                splits_mode=splits_mode,
                include_base_if_split=include_base_if_split,
            ),
        )
    except InvalidAmountError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except InvalidSortError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except AmbiguousTaxonomyFilterError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except InvalidCursorError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except InvalidFlowError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except InvalidTagMatchError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/transactions/count", response_model=TransactionCountResponse)
async def count_transactions(
    start: Optional[date] = Query(default=None),
    end: Optional[date] = Query(default=None),
    account: Optional[str] = Query(default=None),
    source_table: Optional[str] = Query(default=None),
    description_contains: Optional[str] = Query(default=None),
    notes_contains: Optional[str] = Query(default=None),
    amount: Optional[str] = Query(default=None, description="Positive magnitude bound for amount range"),
    amount_exact: Optional[str] = Query(default=None, description="Positive exact amount magnitude"),
    flow: str = Query(default="both", description="both | inflow | outflow"),
    include_transfers: bool = Query(default=False),
    amount_min: Optional[str] = Query(default=None, description="Minimum amount (inclusive)"),
    amount_max: Optional[str] = Query(default=None, description="Maximum amount (inclusive)"),
    magnitude_min: Optional[str] = Query(default=None, description="Minimum absolute amount (inclusive)"),
    magnitude_max: Optional[str] = Query(default=None, description="Maximum absolute amount (inclusive)"),
    group_id: Optional[int] = Query(default=None),
    group_name: Optional[str] = Query(default=None),
    category_id: Optional[int] = Query(default=None),
    category_ids: Optional[list[int]] = Query(default=None),
    category_name: Optional[str] = Query(default=None),
    tag_id: Optional[int] = Query(default=None, ge=1),
    tag: Optional[str] = Query(default=None),
    tag_ids: list[str] | None = Query(
        default=None,
        description="Tag IDs as comma-separated values and/or repeated query params",
    ),
    tag_match: Literal["any", "all"] = Query(default="any"),
    before_date: Optional[date] = Query(default=None),
    before_id: Optional[int] = Query(default=None, ge=1),
    after_date: Optional[date] = Query(default=None),
    after_id: Optional[int] = Query(default=None, ge=1),
    splits_mode: Literal["effective", "base_only", "splits_only"] = Query(default="splits_only"),
    include_base_if_split: bool = Query(default=False),
    include_ids: bool = Query(default=False),
    ids_offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> TransactionCountResponse:
    parsed_tag_ids = parse_optional_int_list(tag_ids, field_name="tag_ids")
    parsed_magnitude_min = (
        parse_nonnegative_decimal(magnitude_min) if magnitude_min is not None else None
    )
    parsed_magnitude_max = (
        parse_nonnegative_decimal(magnitude_max) if magnitude_max is not None else None
    )
    if (
        parsed_magnitude_min is not None
        and parsed_magnitude_max is not None
        and parsed_magnitude_min > parsed_magnitude_max
    ):
        raise HTTPException(
            status_code=400,
            detail="magnitude_min must be <= magnitude_max",
        )

    try:
        count, transaction_ids = await count_transactions_service(
            session,
            filters=TransactionListFilters(
                start=start,
                end=end,
                account=account,
                source_table=source_table,
                description_contains=description_contains,
                notes_contains=notes_contains,
                amount=amount,
                amount_exact=amount_exact,
                flow=flow,
                include_transfers=include_transfers,
                amount_min=amount_min,
                amount_max=amount_max,
                magnitude_min=parsed_magnitude_min,
                magnitude_max=parsed_magnitude_max,
                group_id=group_id,
                group_name=group_name,
                category_id=category_id,
                category_ids=category_ids,
                category_name=category_name,
                tag_id=tag_id,
                tag=tag,
                tag_ids=parsed_tag_ids,
                tag_match=tag_match,
                before_date=before_date,
                before_id=before_id,
                after_date=after_date,
                after_id=after_id,
                splits_mode=splits_mode,
                include_base_if_split=include_base_if_split,
            ),
            include_ids=include_ids,
            ids_offset=ids_offset,
        )
    except InvalidAmountError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except InvalidSortError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except AmbiguousTaxonomyFilterError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except InvalidCursorError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except InvalidFlowError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except InvalidTagMatchError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    return TransactionCountResponse(
        count=count,
        transaction_ids=transaction_ids,
        ids_offset=ids_offset,
        ids_limit=200,
        ids_returned=len(transaction_ids),
    )


@router.get("/transactions/by_ids", response_model=TransactionsByIdsResponse)
async def get_transactions_by_ids(
    ids: list[str] | None = Query(
        default=None,
        description="Transaction IDs as comma-separated values and/or repeated query params",
    ),
    splits_mode: Literal["effective", "base_only", "splits_only"] = Query(default="splits_only"),
    session: AsyncSession = Depends(get_session),
) -> TransactionsByIdsResponse:
    requested_ids = parse_transaction_ids(ids)
    found_by_id = await get_transactions_by_ids_service(
        session,
        transaction_ids=requested_ids,
        splits_mode=splits_mode,
    )
    found = []
    for requested_id in requested_ids:
        found.extend(found_by_id.get(requested_id, []))
    missing_ids = [txn_id for txn_id in requested_ids if txn_id not in found_by_id]
    return TransactionsByIdsResponse(found=found, missing_ids=missing_ids)


@router.get("/transactions/{transaction_id}", response_model=list[EffectiveTransactionResponse])
async def get_transaction_by_id(
    transaction_id: int,
    splits_mode: Literal["effective", "base_only", "splits_only"] = Query(default="splits_only"),
    include_base_if_split: bool = Query(default=False),
    session: AsyncSession = Depends(get_session),
) -> list[EffectiveTransactionResponse]:
    try:
        return await get_transaction_by_id_service(
            session,
            transaction_id=transaction_id,
            splits_mode=splits_mode,
            include_base_if_split=include_base_if_split,
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except InvalidSortError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except InvalidCursorError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except InvalidAmountError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except InvalidFlowError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.put(
    "/transactions/{transaction_id}/description-overlay",
    response_model=TransactionDescriptionOverlayOut,
)
async def upsert_transaction_description_overlay(
    transaction_id: int,
    payload: TransactionDescriptionOverlayUpsertIn,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> TransactionDescriptionOverlayOut:
    try:
        overlay, created = await upsert_transaction_description_overlay_service(
            session,
            transaction_id=transaction_id,
            custom_description=payload.custom_description,
        )
        await session.commit()
    except LookupError as e:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(e)) from e
    except RuntimeError as e:
        await session.rollback()
        raise HTTPException(status_code=500, detail=str(e)) from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to upsert description overlay: {e}") from e

    response.status_code = 201 if created else 200
    return TransactionDescriptionOverlayOut(**overlay)


@router.get(
    "/transaction-description-aliases",
    response_model=list[TransactionDescriptionAliasOut],
)
async def list_transaction_description_aliases(
    session: AsyncSession = Depends(get_session),
) -> list[TransactionDescriptionAliasOut]:
    aliases = await list_transaction_description_aliases_service(session)
    return [TransactionDescriptionAliasOut(**alias) for alias in aliases]


@router.put(
    "/transaction-description-aliases",
    response_model=TransactionDescriptionAliasOut,
)
async def upsert_transaction_description_alias(
    payload: TransactionDescriptionAliasUpsertIn,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> TransactionDescriptionAliasOut:
    try:
        alias, created = await upsert_transaction_description_alias_service(
            session,
            original_description=payload.original_description,
            custom_description=payload.custom_description,
        )
        await session.commit()
    except ValueError as e:
        await session.rollback()
        raise HTTPException(status_code=400, detail=str(e)) from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to upsert description alias: {e}") from e

    response.status_code = 201 if created else 200
    return TransactionDescriptionAliasOut(**alias)


@router.delete(
    "/transaction-description-aliases",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_transaction_description_alias(
    original_description: str = Query(..., min_length=1),
    session: AsyncSession = Depends(get_session),
) -> Response:
    try:
        deleted = await delete_transaction_description_alias_service(
            session,
            original_description=original_description,
        )
        await session.commit()
    except ValueError as e:
        await session.rollback()
        raise HTTPException(status_code=400, detail=str(e)) from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to delete description alias: {e}") from e

    if not deleted:
        raise HTTPException(status_code=404, detail="Description alias not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put(
    "/transactions/{transaction_id}/notes-overlay",
    response_model=TransactionNotesOverlayOut,
)
async def upsert_transaction_notes_overlay(
    transaction_id: int,
    payload: TransactionNotesOverlayUpsertIn,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> TransactionNotesOverlayOut:
    try:
        overlay, created = await upsert_transaction_notes_overlay_service(
            session,
            transaction_id=transaction_id,
            notes=payload.notes,
        )
        await session.commit()
    except LookupError as e:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(e)) from e
    except RuntimeError as e:
        await session.rollback()
        raise HTTPException(status_code=500, detail=str(e)) from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to upsert notes overlay: {e}") from e

    response.status_code = 201 if created else 200
    return TransactionNotesOverlayOut(**overlay)


@router.put(
    "/transactions/{transaction_id}/metadata-overlay",
    response_model=TransactionMetadataOverlayOut,
)
async def upsert_transaction_metadata_overlay(
    transaction_id: int,
    payload: TransactionMetadataOverlayUpsertIn,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> TransactionMetadataOverlayOut:
    try:
        overlay, created = await upsert_transaction_metadata_overlay_service(
            session,
            transaction_id=transaction_id,
            monster_quantity=payload.monster_quantity,
        )
        await session.commit()
    except LookupError as e:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        await session.rollback()
        raise HTTPException(status_code=400, detail=str(e)) from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to upsert metadata overlay: {e}") from e

    response.status_code = 201 if created else 200
    return TransactionMetadataOverlayOut(**overlay)


@router.get(
    "/transactions/{transaction_id}/merchant-location-overlay",
    response_model=TransactionMerchantLocationOverlayOut,
)
async def get_transaction_merchant_location_overlay(
    transaction_id: int,
    session: AsyncSession = Depends(get_session),
) -> TransactionMerchantLocationOverlayOut:
    try:
        overlay = await get_transaction_merchant_location_overlay_service(
            session,
            transaction_id=transaction_id,
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e

    if overlay is None:
        raise HTTPException(status_code=404, detail="Merchant/location overlay not found")
    return TransactionMerchantLocationOverlayOut(**overlay)


@router.put(
    "/transactions/{transaction_id}/merchant-location-overlay",
    response_model=TransactionMerchantLocationOverlayOut,
)
async def upsert_transaction_merchant_location_overlay(
    transaction_id: int,
    payload: TransactionMerchantLocationOverlayUpsertIn,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> TransactionMerchantLocationOverlayOut:
    try:
        overlay, created = await upsert_transaction_merchant_location_overlay_service(
            session,
            transaction_id=transaction_id,
            merchant=payload.merchant,
            is_online=payload.is_online,
            location_name=payload.location_name,
            location_address=payload.location_address,
            location_city=payload.location_city,
            location_state=payload.location_state,
            location_zipcode=payload.location_zipcode,
            location_country=payload.location_country,
            location_raw_coordinates=payload.location_raw_coordinates,
            location_latitude=payload.location_latitude,
            location_longitude=payload.location_longitude,
        )
        await session.commit()
    except LookupError as e:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        await session.rollback()
        raise HTTPException(status_code=400, detail=str(e)) from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to upsert merchant/location overlay: {e}",
        ) from e

    response.status_code = 201 if created else 200
    return TransactionMerchantLocationOverlayOut(**overlay)


@router.post(
    "/transactions/{transaction_id}/merchant-location-overlay/apply-merchant",
    response_model=TransactionMerchantBulkApplyOut,
)
async def apply_transaction_merchant_to_matches(
    transaction_id: int,
    payload: TransactionMerchantBulkApplyIn,
    session: AsyncSession = Depends(get_session),
) -> TransactionMerchantBulkApplyOut:
    try:
        result = await apply_merchant_to_matching_transactions_service(
            session,
            transaction_id=transaction_id,
            merchant=payload.merchant,
            match_original_description=payload.match_original_description,
            match_custom_description=payload.match_custom_description,
        )
        await session.commit()
    except LookupError as e:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        await session.rollback()
        raise HTTPException(status_code=400, detail=str(e)) from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to apply merchant to matching transactions: {e}",
        ) from e

    return TransactionMerchantBulkApplyOut(**result)


@router.delete(
    "/transactions/{transaction_id}/merchant-location-overlay",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_transaction_merchant_location_overlay(
    transaction_id: int,
    session: AsyncSession = Depends(get_session),
) -> Response:
    try:
        deleted = await delete_transaction_merchant_location_overlay_service(
            session,
            transaction_id=transaction_id,
        )
        await session.commit()
    except LookupError as e:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(e)) from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to delete merchant/location overlay: {e}",
        ) from e

    if not deleted:
        raise HTTPException(status_code=404, detail="Merchant/location overlay not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/transactions/{transaction_id}/receipt",
    response_model=TransactionReceiptOut,
)
async def get_transaction_receipt(
    transaction_id: int,
    session: AsyncSession = Depends(get_session),
) -> TransactionReceiptOut:
    try:
        receipt = await get_transaction_receipt_service(
            session,
            transaction_id=transaction_id,
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e

    if receipt is None:
        raise HTTPException(status_code=404, detail="Receipt not found")
    return TransactionReceiptOut(**receipt)


@router.put(
    "/transactions/{transaction_id}/receipt",
    response_model=TransactionReceiptOut,
)
async def upsert_transaction_receipt(
    transaction_id: int,
    payload: TransactionReceiptUpsertIn,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> TransactionReceiptOut:
    try:
        receipt, created = await upsert_transaction_receipt_service(
            session,
            transaction_id=transaction_id,
            receipt=payload.receipt,
        )
        await session.commit()
    except LookupError as e:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(e)) from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to upsert receipt: {e}") from e

    response.status_code = 201 if created else 200
    return TransactionReceiptOut(**receipt)


@router.delete(
    "/transactions/{transaction_id}/receipt",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_transaction_receipt(
    transaction_id: int,
    session: AsyncSession = Depends(get_session),
) -> Response:
    try:
        deleted = await delete_transaction_receipt_service(
            session,
            transaction_id=transaction_id,
        )
        await session.commit()
    except LookupError as e:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(e)) from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to delete receipt: {e}") from e

    if not deleted:
        raise HTTPException(status_code=404, detail="Receipt not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/transactions/ledger", response_model=list[LedgerTransactionResponse])
async def list_ledger_transactions(
    start: Optional[date] = Query(default=None),
    end: Optional[date] = Query(default=None),
    account: Optional[str] = Query(default=None),
    source_table: Optional[str] = Query(default=None),
    description_contains: Optional[str] = Query(default=None),
    amount: Optional[str] = Query(default=None, description="Positive magnitude bound for amount range"),
    amount_exact: Optional[str] = Query(default=None, description="Positive exact amount magnitude"),
    flow: str = Query(default="both", description="both | inflow | outflow"),
    amount_min: Optional[str] = Query(default=None, description="Minimum amount (inclusive)"),
    amount_max: Optional[str] = Query(default=None, description="Maximum amount (inclusive)"),
    magnitude_min: Optional[str] = Query(default=None, description="Minimum absolute amount (inclusive)"),
    magnitude_max: Optional[str] = Query(default=None, description="Maximum absolute amount (inclusive)"),
    sort_by: str = Query(default="date"),
    sort_dir: str = Query(default="asc"),
    limit: int = Query(default=200, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
    before_date: Optional[date] = Query(default=None),
    before_id: Optional[int] = Query(default=None, ge=1),
    after_date: Optional[date] = Query(default=None),
    after_id: Optional[int] = Query(default=None, ge=1),
    session: AsyncSession = Depends(get_session),
):
    parsed_magnitude_min = (
        parse_nonnegative_decimal(magnitude_min) if magnitude_min is not None else None
    )
    parsed_magnitude_max = (
        parse_nonnegative_decimal(magnitude_max) if magnitude_max is not None else None
    )
    if (
        parsed_magnitude_min is not None
        and parsed_magnitude_max is not None
        and parsed_magnitude_min > parsed_magnitude_max
    ):
        raise HTTPException(
            status_code=400,
            detail="magnitude_min must be <= magnitude_max",
        )

    try:
        return await list_ledger_transactions_service(
            session,
            filters=LedgerTransactionListFilters(
                start=start,
                end=end,
                account=account,
                source_table=source_table,
                description_contains=description_contains,
                amount=amount,
                amount_exact=amount_exact,
                flow=flow,
                amount_min=amount_min,
                amount_max=amount_max,
                magnitude_min=parsed_magnitude_min,
                magnitude_max=parsed_magnitude_max,
                sort_by=sort_by,
                sort_dir=sort_dir,
                limit=limit,
                offset=offset,
                before_date=before_date,
                before_id=before_id,
                after_date=after_date,
                after_id=after_id,
            ),
        )
    except InvalidAmountError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except InvalidSortError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except InvalidCursorError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except InvalidFlowError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/transactions/ledger/count", response_model=LedgerTransactionCountResponse)
async def count_ledger_transactions(
    start: Optional[date] = Query(default=None),
    end: Optional[date] = Query(default=None),
    account: Optional[str] = Query(default=None),
    source_table: Optional[str] = Query(default=None),
    description_contains: Optional[str] = Query(default=None),
    amount: Optional[str] = Query(default=None, description="Positive magnitude bound for amount range"),
    amount_exact: Optional[str] = Query(default=None, description="Positive exact amount magnitude"),
    flow: str = Query(default="both", description="both | inflow | outflow"),
    amount_min: Optional[str] = Query(default=None, description="Minimum amount (inclusive)"),
    amount_max: Optional[str] = Query(default=None, description="Maximum amount (inclusive)"),
    magnitude_min: Optional[str] = Query(default=None, description="Minimum absolute amount (inclusive)"),
    magnitude_max: Optional[str] = Query(default=None, description="Maximum absolute amount (inclusive)"),
    before_date: Optional[date] = Query(default=None),
    before_id: Optional[int] = Query(default=None, ge=1),
    after_date: Optional[date] = Query(default=None),
    after_id: Optional[int] = Query(default=None, ge=1),
    include_ids: bool = Query(default=False),
    ids_offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> LedgerTransactionCountResponse:
    parsed_magnitude_min = (
        parse_nonnegative_decimal(magnitude_min) if magnitude_min is not None else None
    )
    parsed_magnitude_max = (
        parse_nonnegative_decimal(magnitude_max) if magnitude_max is not None else None
    )
    if (
        parsed_magnitude_min is not None
        and parsed_magnitude_max is not None
        and parsed_magnitude_min > parsed_magnitude_max
    ):
        raise HTTPException(
            status_code=400,
            detail="magnitude_min must be <= magnitude_max",
        )

    try:
        count, transaction_ids = await count_ledger_transactions_service(
            session,
            filters=LedgerTransactionListFilters(
                start=start,
                end=end,
                account=account,
                source_table=source_table,
                description_contains=description_contains,
                amount=amount,
                amount_exact=amount_exact,
                flow=flow,
                amount_min=amount_min,
                amount_max=amount_max,
                magnitude_min=parsed_magnitude_min,
                magnitude_max=parsed_magnitude_max,
                before_date=before_date,
                before_id=before_id,
                after_date=after_date,
                after_id=after_id,
            ),
            include_ids=include_ids,
            ids_offset=ids_offset,
        )
    except InvalidAmountError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except InvalidSortError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except InvalidCursorError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except InvalidFlowError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    return LedgerTransactionCountResponse(
        count=count,
        transaction_ids=transaction_ids,
        ids_offset=ids_offset,
        ids_limit=200,
        ids_returned=len(transaction_ids),
    )


@router.get("/transactions/ledger/by_ids", response_model=LedgerTransactionsByIdsResponse)
async def get_ledger_transactions_by_ids(
    ids: list[str] | None = Query(
        default=None,
        description="Transaction IDs as comma-separated values and/or repeated query params",
    ),
    session: AsyncSession = Depends(get_session),
) -> LedgerTransactionsByIdsResponse:
    requested_ids = parse_transaction_ids(ids)
    found_by_id = await get_ledger_transactions_by_ids_service(
        session,
        transaction_ids=requested_ids,
    )
    found = []
    for requested_id in requested_ids:
        found.extend(found_by_id.get(requested_id, []))
    missing_ids = [txn_id for txn_id in requested_ids if txn_id not in found_by_id]
    return LedgerTransactionsByIdsResponse(found=found, missing_ids=missing_ids)


@router.get("/transactions/ledger/{transaction_id}", response_model=LedgerTransactionResponse)
async def get_ledger_transaction(
    transaction_id: int,
    session: AsyncSession = Depends(get_session),
) -> LedgerTransactionResponse:
    rows = await list_ledger_transactions_service(
        session,
        filters=LedgerTransactionListFilters(
            transaction_id=transaction_id,
            limit=1,
            offset=0,
        ),
    )
    if not rows:
        raise HTTPException(status_code=404, detail=f"Transaction does not exist: {transaction_id}")
    return rows[0]


@router.post("/transactions/{transaction_id}/tags", response_model=TransactionTagsOut)
async def attach_transaction_tags(
    transaction_id: int,
    payload: TransactionTagMutationIn,
    session: AsyncSession = Depends(get_session),
) -> TransactionTagsOut:
    try:
        result = await attach_tags_to_transaction_service(
            session,
            transaction_id=transaction_id,
            tag_ids=payload.tag_ids,
            tag_names=payload.tag_names,
            create_missing=payload.create_missing,
            monster_quantity=payload.monster_quantity,
        )
        await session.commit()
    except LookupError as e:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        await session.rollback()
        raise HTTPException(status_code=400, detail=str(e)) from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to attach transaction tags: {e}") from e

    return TransactionTagsOut(**result)


@router.post("/transactions/{transaction_id}/tags/by-name", response_model=TransactionTagByNameOut)
async def add_transaction_tag_by_name(
    transaction_id: int,
    payload: TransactionTagByNameIn,
    session: AsyncSession = Depends(get_session),
) -> TransactionTagByNameOut:
    try:
        result = await add_tag_to_transaction_by_name_service(
            session,
            transaction_id=transaction_id,
            name=payload.name,
            monster_quantity=payload.monster_quantity,
        )
        await session.commit()
    except LookupError as e:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        await session.rollback()
        raise HTTPException(status_code=400, detail=str(e)) from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to add transaction tag by name: {e}") from e

    return TransactionTagByNameOut(**result)


@router.post("/transactions/{transaction_id}/tags/by-names", response_model=TransactionTagByNamesOut)
async def add_transaction_tags_by_names(
    transaction_id: int,
    payload: TransactionTagByNamesIn,
    session: AsyncSession = Depends(get_session),
) -> TransactionTagByNamesOut:
    try:
        result = await add_tags_to_transaction_by_names_service(
            session,
            transaction_id=transaction_id,
            names=payload.names,
            monster_quantity=payload.monster_quantity,
        )
        await session.commit()
    except LookupError as e:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        await session.rollback()
        raise HTTPException(status_code=400, detail=str(e)) from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to add transaction tags by names: {e}") from e

    return TransactionTagByNamesOut(**result)


@router.put("/transactions/{transaction_id}/tags", response_model=TransactionTagsOut)
async def replace_transaction_tags(
    transaction_id: int,
    payload: TransactionTagMutationIn,
    session: AsyncSession = Depends(get_session),
) -> TransactionTagsOut:
    try:
        result = await replace_transaction_tags_service(
            session,
            transaction_id=transaction_id,
            tag_ids=payload.tag_ids,
            tag_names=payload.tag_names,
            create_missing=payload.create_missing,
            monster_quantity=payload.monster_quantity,
        )
        await session.commit()
    except LookupError as e:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        await session.rollback()
        raise HTTPException(status_code=400, detail=str(e)) from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to replace transaction tags: {e}") from e

    return TransactionTagsOut(**result)


@router.delete("/transactions/{transaction_id}/tags/{tag_id}", response_model=TransactionTagsOut)
async def detach_transaction_tag(
    transaction_id: int,
    tag_id: int,
    session: AsyncSession = Depends(get_session),
) -> TransactionTagsOut:
    try:
        result = await detach_tag_from_transaction_service(
            session,
            transaction_id=transaction_id,
            tag_id=tag_id,
        )
        await session.commit()
    except LookupError as e:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(e)) from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to detach transaction tag: {e}") from e

    return TransactionTagsOut(**result)


@router.post("/transactions/{transaction_id}/splits", response_model=SplitGroupResponse)
async def replace_transaction_splits(
    transaction_id: int,
    payload: CreateSplitRequest,
    session: AsyncSession = Depends(get_session),
) -> SplitGroupResponse:
    try:
        return SplitGroupResponse(
            **await replace_transaction_splits_service(
                session,
                transaction_id=transaction_id,
                items=[
                    SplitItemInput(
                        idx=item.idx,
                        description=item.description,
                        amount=item.amount,
                    )
                    for item in payload.items
                ],
                status=payload.status,
            )
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except SplitValidationError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/transactions/{transaction_id}/splits/items", response_model=SplitGroupResponse)
async def add_transaction_split_item(
    transaction_id: int,
    payload: AddSplitItemRequest,
    session: AsyncSession = Depends(get_session),
) -> SplitGroupResponse:
    try:
        return SplitGroupResponse(
            **await add_transaction_split_item_service(
                session,
                transaction_id=transaction_id,
                description=payload.description,
                amount=payload.amount,
                idx=payload.idx,
            )
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except SplitValidationError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.patch("/transactions/{transaction_id}/splits/items/{split_id}", response_model=SplitGroupResponse)
async def update_transaction_split_item(
    transaction_id: int,
    split_id: int,
    payload: UpdateSplitItemRequest,
    session: AsyncSession = Depends(get_session),
) -> SplitGroupResponse:
    fields = payload.model_dump(exclude_unset=True)
    try:
        return SplitGroupResponse(
            **await update_transaction_split_item_service(
                session,
                transaction_id=transaction_id,
                split_id=split_id,
                amount=fields["amount"] if "amount" in fields else UNSET,
                description=fields["description"] if "description" in fields else UNSET,
                idx=fields["idx"] if "idx" in fields else UNSET,
            )
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except SplitValidationError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.patch(
    "/transactions/{transaction_id}/splits/items/{split_id}/category",
    response_model=SplitCategoryMutationOut,
)
async def assign_transaction_split_category(
    transaction_id: int,
    split_id: int,
    payload: SplitCategoryAssignIn,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> SplitCategoryMutationOut:
    try:
        created, message = await assign_transaction_split_category_service(
            session,
            transaction_id=transaction_id,
            split_id=split_id,
            category_id=payload.category_id,
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except (ValueError, SplitValidationError) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except SplitCategoryAssignmentConflictError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except SplitCategoryAssignmentPersistenceError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e

    response.status_code = 201 if created else 200
    return SplitCategoryMutationOut(
        message=message,
        created=created,
        data=SplitCategoryAssignmentOut(
            transaction_id=transaction_id,
            split_id=split_id,
            category_id=payload.category_id,
        ),
    )


@router.patch(
    "/transactions/{transaction_id}/splits/categories",
    response_model=SplitCategoryBulkMutationOut,
)
async def assign_transaction_split_categories(
    transaction_id: int,
    payload: SplitCategoryBulkAssignIn,
    session: AsyncSession = Depends(get_session),
) -> SplitCategoryBulkMutationOut:
    try:
        result = await assign_transaction_split_categories_service(
            session,
            transaction_id=transaction_id,
            assignments=[
                SplitCategoryAssignmentInput(
                    split_id=item.split_id,
                    category_id=item.category_id,
                )
                for item in payload.items
            ],
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except (ValueError, SplitValidationError) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except SplitCategoryAssignmentConflictError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except SplitCategoryAssignmentPersistenceError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e

    created_count = int(result["created_count"])
    updated_count = int(result["updated_count"])
    total = created_count + updated_count
    items_payload = result.get("items", [])
    if not isinstance(items_payload, list):
        items_payload = []

    return SplitCategoryBulkMutationOut(
        message=f"Split item categories assigned for {total} split line(s)",
        created_count=created_count,
        updated_count=updated_count,
        data=[
            SplitCategoryAssignmentOut(
                transaction_id=int(item["transaction_id"]),
                split_id=int(item["split_id"]),
                category_id=int(item["category_id"]),
            )
            for item in items_payload
            if isinstance(item, dict)
        ],
    )


@router.put(
    "/transactions/{transaction_id}/splits/items/{split_id}/tags",
    response_model=SplitTagsMutationOut,
)
async def replace_transaction_split_tags(
    transaction_id: int,
    split_id: int,
    payload: SplitTagsReplaceIn,
    session: AsyncSession = Depends(get_session),
) -> SplitTagsMutationOut:
    try:
        result = await replace_transaction_split_tags_service(
            session,
            transaction_id=transaction_id,
            split_id=split_id,
            tag_names=payload.tag_names,
            create_missing=payload.create_missing,
        )
        await session.commit()
        return SplitTagsMutationOut(**result)
    except LookupError as e:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        await session.rollback()
        raise HTTPException(status_code=400, detail=str(e)) from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to update split tags: {e}") from e


@router.put(
    "/transactions/{transaction_id}/splits/items/{split_id}/note",
    response_model=SplitNoteMutationOut,
)
async def upsert_transaction_split_note(
    transaction_id: int,
    split_id: int,
    payload: SplitNoteUpsertIn,
    session: AsyncSession = Depends(get_session),
) -> SplitNoteMutationOut:
    try:
        result = await upsert_transaction_split_note_service(
            session,
            transaction_id=transaction_id,
            split_id=split_id,
            note=payload.note,
        )
        await session.commit()
        return SplitNoteMutationOut(**result)
    except LookupError as e:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        await session.rollback()
        raise HTTPException(status_code=400, detail=str(e)) from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to update split note: {e}") from e


@router.delete("/transactions/{transaction_id}/splits/items/{split_id}", response_model=SplitGroupResponse)
async def delete_transaction_split_item(
    transaction_id: int,
    split_id: int,
    session: AsyncSession = Depends(get_session),
) -> SplitGroupResponse:
    try:
        return SplitGroupResponse(
            **await delete_transaction_split_item_service(
                session,
                transaction_id=transaction_id,
                split_id=split_id,
            )
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except SplitValidationError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/transactions/{transaction_id}/splits", response_model=SplitGroupResponse)
async def get_transaction_splits(
    transaction_id: int,
    session: AsyncSession = Depends(get_session),
) -> SplitGroupResponse:
    try:
        return SplitGroupResponse(
            **await get_transaction_splits_service(session, transaction_id=transaction_id)
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.delete("/transactions/{transaction_id}/splits", status_code=status.HTTP_204_NO_CONTENT)
async def delete_transaction_splits(
    transaction_id: int,
    session: AsyncSession = Depends(get_session),
) -> None:
    try:
        await delete_transaction_splits_service(session, transaction_id=transaction_id)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.delete("/transactions/{transaction_id}/splits/draft", response_model=SplitGroupResponse)
async def clear_draft_transaction_splits(
    transaction_id: int,
    session: AsyncSession = Depends(get_session),
) -> SplitGroupResponse:
    try:
        return SplitGroupResponse(
            **await clear_draft_transaction_splits_service(
                session,
                transaction_id=transaction_id,
            )
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except SplitValidationError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.delete("/transactions/{transaction_id}/splits/final", response_model=SplitGroupResponse)
async def clear_final_transaction_splits(
    transaction_id: int,
    session: AsyncSession = Depends(get_session),
) -> SplitGroupResponse:
    try:
        return SplitGroupResponse(
            **await clear_final_transaction_splits_service(
                session,
                transaction_id=transaction_id,
            )
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except SplitValidationError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/transactions/{transaction_id}/splits/finalize", response_model=SplitGroupResponse)
async def finalize_transaction_splits(
    transaction_id: int,
    session: AsyncSession = Depends(get_session),
) -> SplitGroupResponse:
    try:
        return SplitGroupResponse(
            **await finalize_transaction_splits_service(session, transaction_id=transaction_id)
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except SplitValidationError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/transactions/{transaction_id}/splits/unsplit", response_model=SplitLifecycleMutationOut)
async def unsplit_transaction(
    transaction_id: int,
    session: AsyncSession = Depends(get_session),
) -> SplitLifecycleMutationOut:
    try:
        return SplitLifecycleMutationOut(
            **await unsplit_transaction_service(session, transaction_id=transaction_id)
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except SplitValidationError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/transactions/{transaction_id}/splits/reset", response_model=SplitLifecycleMutationOut)
async def reset_transaction_split(
    transaction_id: int,
    session: AsyncSession = Depends(get_session),
) -> SplitLifecycleMutationOut:
    try:
        return SplitLifecycleMutationOut(
            **await reset_transaction_split_service(session, transaction_id=transaction_id)
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except SplitValidationError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.patch("/transactions/{txn_id}/category", response_model=TransactionCategoryMutationOut)
async def assign_transaction_category(
    txn_id: int,
    payload: TransactionCategoryAssignIn,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> TransactionCategoryMutationOut:
    try:
        created, message = await assign_transaction_category_service(
            session,
            txn_id=txn_id,
            category_id=payload.category_id,
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except CategoryAssignmentConflictError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except CategoryAssignmentPersistenceError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e

    response.status_code = 201 if created else 200

    return TransactionCategoryMutationOut(
        message=message,
        created=created,
        data=TransactionCategoryAssignmentOut(txn_id=txn_id, category_id=payload.category_id),
    )


@router.post("/transactions/categories/bulk-assign", response_model=TransactionCategoryBulkAssignOut)
async def assign_transaction_categories_bulk(
    payload: TransactionCategoryBulkAssignIn,
    session: AsyncSession = Depends(get_session),
) -> TransactionCategoryBulkAssignOut:
    try:
        result = await assign_transaction_categories_bulk_service(
            session,
            category_id=payload.category_id,
            transaction_ids=payload.transaction_ids,
        )
        await session.commit()
    except LookupError as e:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        await session.rollback()
        raise HTTPException(status_code=400, detail=str(e)) from e
    except CategoryAssignmentConflictError as e:
        await session.rollback()
        raise HTTPException(status_code=409, detail=str(e)) from e
    except CategoryAssignmentPersistenceError as e:
        await session.rollback()
        raise HTTPException(status_code=500, detail=str(e)) from e

    return TransactionCategoryBulkAssignOut(**result)


@router.post(
    "/transactions/categories/auto-assign-by-source-table",
    response_model=TransactionCategoryBulkAssignOut,
)
async def auto_assign_category_by_source_table(
    category_id: int = Query(..., ge=1),
    source_table: str = Query(...),
    session: AsyncSession = Depends(get_session),
) -> TransactionCategoryBulkAssignOut:
    try:
        result = await assign_transaction_categories_by_source_table_service(
            session,
            category_id=category_id,
            source_table=source_table,
        )
        await session.commit()
    except LookupError as e:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        await session.rollback()
        raise HTTPException(status_code=400, detail=str(e)) from e
    except CategoryAssignmentConflictError as e:
        await session.rollback()
        raise HTTPException(status_code=409, detail=str(e)) from e
    except CategoryAssignmentPersistenceError as e:
        await session.rollback()
        raise HTTPException(status_code=500, detail=str(e)) from e

    return TransactionCategoryBulkAssignOut(**result)
