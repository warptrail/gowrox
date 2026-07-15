from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Literal

from sqlalchemy import and_, case, delete, func, insert, literal, or_, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from core.tag_normalization import normalize_tag_name
from models import (
    Account,
    Category,
    Group,
    Tag,
    Transaction,
    TransactionCategory,
    TransactionDescriptionAlias,
    TransactionDescriptionOverlay,
    TransactionMerchantLocationOverlay,
    TransactionMetadataOverlay,
    TransactionTag,
    TransactionNotesOverlay,
    TransactionReceipt,
    TransactionSplit,
    TransactionSplitCategory,
    TransactionSplitGroup,
    TransactionSplitMetadataSnapshot,
    TransactionSplitNote,
    TransactionSplitTag,
)
from services.taxonomy import TRANSFER_GROUP_NAME, is_protected_category_id


class InvalidAmountError(ValueError):
    pass


class InvalidSortError(ValueError):
    pass


class AmbiguousTaxonomyFilterError(ValueError):
    pass


class InvalidCursorError(ValueError):
    pass


class InvalidFlowError(ValueError):
    pass


class InvalidTagMatchError(ValueError):
    pass


class CategoryAssignmentConflictError(ValueError):
    pass


class CategoryAssignmentPersistenceError(RuntimeError):
    pass


class SplitCategoryAssignmentConflictError(ValueError):
    pass


class SplitCategoryAssignmentPersistenceError(RuntimeError):
    pass


class SplitValidationError(ValueError):
    pass


@dataclass
class SplitItemInput:
    idx: int
    description: str | None
    amount: Decimal


@dataclass(frozen=True)
class SplitCategoryAssignmentInput:
    split_id: int
    category_id: int


@dataclass
class TransactionListFilters:
    transaction_id: int | None = None
    transaction_ids: list[int] | None = None
    start: date | None = None
    end: date | None = None
    account: str | None = None
    source_table: str | None = None
    description_contains: str | None = None
    notes_contains: str | None = None
    amount: str | None = None
    amount_exact: str | None = None
    flow: str | None = None
    include_transfers: bool = True
    amount_min: str | None = None
    amount_max: str | None = None
    magnitude_min: Decimal | None = None
    magnitude_max: Decimal | None = None
    group_id: int | None = None
    group_name: str | None = None
    category_id: int | None = None
    category_ids: list[int] | None = None
    category_name: str | None = None
    tag_id: int | None = None
    tag: str | None = None
    tag_ids: list[int] | None = None
    tag_match: Literal["any", "all"] = "any"
    sort_by: str = "date"
    sort_dir: str = "asc"
    limit: int = 200
    offset: int = 0
    before_date: date | None = None
    before_id: int | None = None
    after_date: date | None = None
    after_id: int | None = None
    splits_mode: Literal["effective", "base_only", "splits_only"] = "splits_only"
    include_base_if_split: bool = False


@dataclass
class LedgerTransactionListFilters:
    transaction_id: int | None = None
    transaction_ids: list[int] | None = None
    start: date | None = None
    end: date | None = None
    account: str | None = None
    source_table: str | None = None
    description_contains: str | None = None
    amount: str | None = None
    amount_exact: str | None = None
    flow: str | None = None
    amount_min: str | None = None
    amount_max: str | None = None
    magnitude_min: Decimal | None = None
    magnitude_max: Decimal | None = None
    sort_by: str = "date"
    sort_dir: str = "asc"
    limit: int = 200
    offset: int = 0
    before_date: date | None = None
    before_id: int | None = None
    after_date: date | None = None
    after_id: int | None = None


SPLIT_STATUS_VALUES = {"draft", "final"}
CENT = Decimal("0.01")
UNSET = object()
SPLIT_LINE_FEATURE_FLAGS = {
    "categories_enabled": True,
    "tags_enabled": True,
    "notes_enabled": True,
}
MERCHANT_LOCATION_FIELD_NAMES = (
    "merchant",
    "is_online",
    "location_name",
    "location_address",
    "location_city",
    "location_state",
    "location_zipcode",
    "location_country",
    "location_raw_coordinates",
    "location_latitude",
    "location_longitude",
)
def _split_line_extensions_placeholder() -> dict[str, object]:
    return {
        "tags": [],
        "note": None,
    }


def _split_group_empty_response(transaction_id: int) -> dict:
    return {
        "transaction_id": transaction_id,
        "status": None,
        "items": [],
        "feature_flags": dict(SPLIT_LINE_FEATURE_FLAGS),
    }


def _format_assigned_at(value: datetime | None) -> str | None:
    if value is None:
        return None
    return f"{value.strftime('%Y-%m-%dT%H:%M:%S.%f')}Z"


def parse_decimal(value: str) -> Decimal:
    try:
        return Decimal(value.strip())
    except (InvalidOperation, AttributeError) as e:
        raise InvalidAmountError(f"Invalid decimal amount: {value!r}") from e


def parse_positive_amount_to_cents(value: str, *, field_name: str) -> int:
    amount = parse_decimal(value)
    if amount <= 0:
        raise InvalidAmountError(f"{field_name} must be > 0")
    quantized = amount.quantize(CENT)
    return int(quantized * 100)


def _clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _validate_optional_coordinate(
    value: Decimal | None,
    *,
    field_name: str,
    lower: Decimal,
    upper: Decimal,
) -> Decimal | None:
    if value is None:
        return None
    if value < lower or value > upper:
        raise ValueError(f"{field_name} must be between {lower} and {upper}")
    return value


def _get_nested_value(data: Any, *paths: tuple[str, ...]) -> Any:
    for path in paths:
        current = data
        for key in path:
            if not isinstance(current, dict) or key not in current:
                current = None
                break
            current = current[key]
        if current is not None:
            return current
    return None


def _coerce_optional_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (dict, list, tuple)):
        return None
    return _clean_optional_text(str(value))


def _coerce_optional_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, AttributeError):
        return None


def _normalize_receipt_type(value: Any) -> str:
    return str(value or "").strip().lower().replace("-", "_")


def _receipt_dict_has_any_value(value: Any, keys: tuple[str, ...]) -> bool:
    if not isinstance(value, dict):
        return False
    return any(value.get(key) not in (None, "") for key in keys)


def _receipt_items_have_fuel_signal(receipt: dict[str, Any]) -> bool:
    items = receipt.get("items")
    if not isinstance(items, list):
        return False

    for item in items:
        if not isinstance(item, dict):
            continue

        unit = _normalize_receipt_type(_get_nested_value(item, ("unit",), ("uom",)))
        category = _normalize_receipt_type(
            _get_nested_value(item, ("category",), ("category_hint",))
        )
        description = _normalize_receipt_type(_get_nested_value(item, ("description",)))

        if unit in {"gallon", "gallons", "gal"}:
            return True
        if category in {"fuel", "gas", "gasoline"}:
            return True
        if description in {"fuel", "unleaded_fuel", "gasoline"}:
            return True

    return False


def receipt_has_fuel_signal(receipt: dict[str, Any]) -> bool:
    if _normalize_receipt_type(
        _get_nested_value(receipt, ("receipt_type",), ("receiptType",), ("type",))
    ) == "fuel":
        return True

    fuel = _get_nested_value(receipt, ("fuel",), ("fuel_details",), ("fuelDetails",))
    if _receipt_dict_has_any_value(
        fuel,
        (
            "gallons",
            "gallonQuantity",
            "gallon_quantity",
            "pricePerGallon",
            "price_per_gallon",
            "fuelSale",
            "fuel_sale",
            "pumpNumber",
            "pump_number",
            "product",
        ),
    ):
        return True

    vehicle = _get_nested_value(
        receipt,
        ("vehicle_entry",),
        ("vehicleEntry",),
        ("vehicleMileage",),
        ("vehicle_mileage",),
        ("vehicle",),
    )
    if _receipt_dict_has_any_value(
        vehicle,
        (
            "trip_miles",
            "tripMiles",
            "odometer_miles",
            "odometerMiles",
            "mileage",
            "odometer",
            "manualEntryRequired",
            "manual_entry_required",
            "required",
        ),
    ):
        return True

    transaction = _get_nested_value(receipt, ("transaction",))
    if _receipt_dict_has_any_value(transaction, ("pumpNumber", "pump_number")):
        return True

    return _receipt_items_have_fuel_signal(receipt)


def normalize_transaction_receipt(receipt: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(receipt)
    if receipt_has_fuel_signal(normalized):
        normalized["receipt_type"] = "fuel"
    return normalized


def _extract_coordinate_pair(value: Any) -> tuple[Decimal | None, Decimal | None, str | None]:
    if isinstance(value, dict):
        latitude = _coerce_optional_decimal(
            _get_nested_value(value, ("latitude",), ("lat",))
        )
        longitude = _coerce_optional_decimal(
            _get_nested_value(value, ("longitude",), ("lng",), ("lon",))
        )
        raw = _coerce_optional_text(
            _get_nested_value(value, ("raw",), ("raw_coordinates",), ("coordinates",))
        )
        return latitude, longitude, raw

    if isinstance(value, (list, tuple)) and len(value) >= 2:
        first = _coerce_optional_decimal(value[0])
        second = _coerce_optional_decimal(value[1])
        if first is None or second is None:
            return None, None, _coerce_optional_text(", ".join(str(item) for item in value[:2]))
        # GeoJSON-style coordinates commonly use [longitude, latitude].
        if -180 <= first <= 180 and -90 <= second <= 90:
            return second, first, f"{second}, {first}"
        return first, second, f"{first}, {second}"

    return None, None, _coerce_optional_text(value)


def extract_merchant_location_from_receipt(receipt: dict[str, Any]) -> dict[str, Any]:
    merchant = _get_nested_value(receipt, ("merchant",))
    address = _get_nested_value(
        receipt,
        ("merchant", "address"),
        ("merchant", "location", "address"),
        ("location", "address"),
        ("address",),
    )

    latitude = _coerce_optional_decimal(
        _get_nested_value(
            receipt,
            ("merchant", "location", "latitude"),
            ("merchant", "location", "lat"),
            ("merchant", "address", "latitude"),
            ("merchant", "address", "lat"),
            ("location", "latitude"),
            ("location", "lat"),
            ("latitude",),
            ("lat",),
        )
    )
    longitude = _coerce_optional_decimal(
        _get_nested_value(
            receipt,
            ("merchant", "location", "longitude"),
            ("merchant", "location", "lng"),
            ("merchant", "location", "lon"),
            ("merchant", "address", "longitude"),
            ("merchant", "address", "lng"),
            ("merchant", "address", "lon"),
            ("location", "longitude"),
            ("location", "lng"),
            ("location", "lon"),
            ("longitude",),
            ("lng",),
            ("lon",),
        )
    )
    raw_coordinates = _coerce_optional_text(
        _get_nested_value(
            receipt,
            ("merchant", "location", "raw_coordinates"),
            ("merchant", "location", "rawCoordinates"),
            ("merchant", "address", "raw_coordinates"),
            ("merchant", "address", "rawCoordinates"),
            ("location", "raw_coordinates"),
            ("location", "rawCoordinates"),
            ("raw_coordinates",),
            ("rawCoordinates",),
        )
    )

    coordinate_source = _get_nested_value(
        receipt,
        ("merchant", "location", "coordinates"),
        ("merchant", "address", "coordinates"),
        ("location", "coordinates"),
        ("coordinates",),
    )
    extracted_latitude, extracted_longitude, extracted_raw = _extract_coordinate_pair(
        coordinate_source
    )
    latitude = latitude if latitude is not None else extracted_latitude
    longitude = longitude if longitude is not None else extracted_longitude
    raw_coordinates = raw_coordinates or extracted_raw
    try:
        latitude = _validate_optional_coordinate(
            latitude,
            field_name="location_latitude",
            lower=Decimal("-90"),
            upper=Decimal("90"),
        )
    except ValueError:
        latitude = None
    try:
        longitude = _validate_optional_coordinate(
            longitude,
            field_name="location_longitude",
            lower=Decimal("-180"),
            upper=Decimal("180"),
        )
    except ValueError:
        longitude = None

    values = {
        "merchant": _coerce_optional_text(
            _get_nested_value(
                receipt,
                ("merchant", "name"),
                ("merchant", "merchant_name"),
                ("merchantName",),
                ("merchant_name",),
                ("vendor", "name"),
                ("vendor_name",),
            )
        ),
        "location_name": _coerce_optional_text(
            _get_nested_value(
                receipt,
                ("merchant", "location_name"),
                ("merchant", "locationName"),
                ("merchant", "storeName"),
                ("merchant", "store_name"),
                ("location", "name"),
                ("store", "name"),
            )
        ),
        "location_address": _coerce_optional_text(
            _get_nested_value(
                address,
                ("street",),
                ("street1",),
                ("line1",),
                ("address1",),
                ("address",),
            )
        ),
        "location_city": _coerce_optional_text(
            _get_nested_value(address, ("city",), ("locality",))
        ),
        "location_state": _coerce_optional_text(
            _get_nested_value(address, ("state",), ("region",), ("province",))
        ),
        "location_zipcode": _coerce_optional_text(
            _get_nested_value(
                address,
                ("postalCode",),
                ("postal_code",),
                ("zipcode",),
                ("zipCode",),
                ("zip",),
            )
        ),
        "location_country": _coerce_optional_text(
            _get_nested_value(address, ("country",), ("country_code",), ("countryCode",))
        ),
        "location_raw_coordinates": raw_coordinates,
        "location_latitude": latitude,
        "location_longitude": longitude,
    }
    return {key: value for key, value in values.items() if value is not None}


def _normalized_sql_tag_name(column):  # type: ignore[no-untyped-def]
    normalized = func.trim(column)
    for _ in range(8):
        normalized = func.replace(normalized, "  ", " ")
    return func.lower(normalized)


def is_probable_transfer(_tx: Transaction) -> bool:
    # Future hook: transfer-specific split policy can be added here.
    return False


def quantize_cent_exact(value: Decimal, *, field_name: str) -> Decimal:
    quantized = value.quantize(CENT, rounding=ROUND_HALF_UP)
    if quantized != value:
        raise SplitValidationError(f"{field_name} must have at most 2 decimal places")
    return quantized


def normalize_split_items(items: list[SplitItemInput]) -> list[SplitItemInput]:
    if not items:
        raise SplitValidationError("items cannot be empty")

    seen_idx: set[int] = set()
    normalized: list[SplitItemInput] = []
    for item in items:
        if item.idx < 1:
            raise SplitValidationError("idx must be >= 1")
        if item.idx in seen_idx:
            raise SplitValidationError("idx must be unique per transaction")
        seen_idx.add(item.idx)

        amount = quantize_cent_exact(item.amount, field_name=f"items[{item.idx}].amount")
        if amount == Decimal("0.00"):
            raise SplitValidationError("split amount cannot be 0.00")

        normalized.append(
            SplitItemInput(
                idx=item.idx,
                description=item.description.strip() if item.description is not None else None,
                amount=amount,
            )
        )

    normalized.sort(key=lambda it: it.idx)
    return normalized


async def _load_transaction_or_404(session: AsyncSession, transaction_id: int) -> Transaction:
    tx = (
        await session.execute(
            select(Transaction).where(Transaction.id == transaction_id).limit(1)
        )
    ).scalar_one_or_none()
    if tx is None:
        raise LookupError(f"Transaction does not exist: {transaction_id}")
    return tx


def _receipt_to_dict(receipt: TransactionReceipt) -> dict:
    return {
        "id": receipt.id,
        "transaction_id": receipt.transaction_id,
        "receipt": json.loads(receipt.receipt_json),
        "created_at": receipt.created_at,
        "updated_at": receipt.updated_at,
    }


async def get_transaction_receipt(
    session: AsyncSession,
    *,
    transaction_id: int,
) -> dict | None:
    await _load_transaction_or_404(session, transaction_id)
    receipt = (
        await session.execute(
            select(TransactionReceipt)
            .where(TransactionReceipt.transaction_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()
    return _receipt_to_dict(receipt) if receipt else None


async def upsert_transaction_receipt(
    session: AsyncSession,
    *,
    transaction_id: int,
    receipt: dict[str, Any],
) -> tuple[dict, bool]:
    await _load_transaction_or_404(session, transaction_id)
    now = datetime.utcnow()
    receipt = normalize_transaction_receipt(receipt)
    receipt_json = json.dumps(receipt, sort_keys=True, separators=(",", ":"))
    existing = (
        await session.execute(
            select(TransactionReceipt)
            .where(TransactionReceipt.transaction_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()

    if existing is None:
        existing = TransactionReceipt(
            transaction_id=transaction_id,
            receipt_json=receipt_json,
            created_at=now,
            updated_at=now,
        )
        session.add(existing)
        await session.flush()
        await autofill_transaction_merchant_location_from_receipt(
            session,
            transaction_id=transaction_id,
            receipt=receipt,
        )
        return _receipt_to_dict(existing), True

    existing.receipt_json = receipt_json
    existing.updated_at = now
    await session.flush()
    await autofill_transaction_merchant_location_from_receipt(
        session,
        transaction_id=transaction_id,
        receipt=receipt,
    )
    return _receipt_to_dict(existing), False


async def delete_transaction_receipt(
    session: AsyncSession,
    *,
    transaction_id: int,
) -> bool:
    await _load_transaction_or_404(session, transaction_id)
    result = await session.execute(
        delete(TransactionReceipt).where(TransactionReceipt.transaction_id == transaction_id)
    )
    return bool(result.rowcount)


def _validate_split_sum_for_final(base_amount: Decimal, items: list[SplitItemInput]) -> None:
    if len(items) < 2:
        raise SplitValidationError("final splits require at least 2 items")

    base_quantized = quantize_cent_exact(base_amount, field_name="transaction.amount")
    split_sum = sum((item.amount for item in items), Decimal("0.00")).quantize(CENT)
    if split_sum != base_quantized:
        raise SplitValidationError("sum(split.amount) must equal transaction amount exactly")


def _format_signed_amount(value: Decimal) -> str:
    return f"{value:+.2f}"


def _validate_split_flow_sign(base_amount: Decimal, items: list[SplitItemInput]) -> None:
    parent = quantize_cent_exact(base_amount, field_name="transaction.amount")
    if parent == Decimal("0.00"):
        raise SplitValidationError("Parent transaction amount cannot be 0.00 for splitting")

    for item in items:
        if (parent > 0 and item.amount <= 0) or (parent < 0 and item.amount >= 0):
            raise SplitValidationError(
                "Split amounts must have the same sign as the parent transaction "
                f"(parent={_format_signed_amount(parent)}, split idx {item.idx}={_format_signed_amount(item.amount)})."
            )


async def _deactivate_parent_classification(
    session: AsyncSession,
    *,
    transaction_id: int,
    at: datetime,
) -> None:
    await session.execute(
        update(TransactionCategory)
        .where(TransactionCategory.txn_id == transaction_id)
        .where(TransactionCategory.is_active.is_(True))
        .values(
            is_active=False,
            category_id=None,
            assigned_at=at,
        )
    )


async def _load_parent_effective_description(
    session: AsyncSession,
    *,
    transaction_id: int,
) -> str:
    row = (
        await session.execute(
            select(
                func.coalesce(
                    TransactionDescriptionAlias.custom_description,
                    TransactionDescriptionOverlay.custom_description,
                    Transaction.description,
                )
            )
            .select_from(Transaction)
            .outerjoin(
                TransactionDescriptionOverlay,
                TransactionDescriptionOverlay.transaction_id == Transaction.id,
            )
            .outerjoin(
                TransactionDescriptionAlias,
                TransactionDescriptionAlias.original_description == Transaction.description,
            )
            .where(Transaction.id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()
    return str(row or "")


async def _load_parent_category_link(
    session: AsyncSession,
    *,
    transaction_id: int,
) -> TransactionCategory | None:
    return (
        await session.execute(
            select(TransactionCategory)
            .where(TransactionCategory.txn_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()


async def _load_parent_tag_ids(
    session: AsyncSession,
    *,
    transaction_id: int,
) -> list[int]:
    return [
        int(tag_id)
        for tag_id in (
            await session.execute(
                select(TransactionTag.tag_id)
                .where(TransactionTag.txn_id == transaction_id)
                .order_by(TransactionTag.tag_id.asc())
            )
        ).scalars().all()
    ]


async def _load_parent_notes(
    session: AsyncSession,
    *,
    transaction_id: int,
) -> str | None:
    return (
        await session.execute(
            select(TransactionNotesOverlay.notes)
            .where(TransactionNotesOverlay.transaction_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()


async def _load_parent_custom_description(
    session: AsyncSession,
    *,
    transaction_id: int,
) -> str | None:
    return (
        await session.execute(
            select(TransactionDescriptionOverlay.custom_description)
            .where(TransactionDescriptionOverlay.transaction_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()


async def _ensure_pre_split_metadata_snapshot(
    session: AsyncSession,
    *,
    transaction_id: int,
    at: datetime,
) -> None:
    existing = (
        await session.execute(
            select(TransactionSplitMetadataSnapshot)
            .where(TransactionSplitMetadataSnapshot.transaction_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return

    category_link = await _load_parent_category_link(session, transaction_id=transaction_id)
    tag_ids = await _load_parent_tag_ids(session, transaction_id=transaction_id)
    session.add(
        TransactionSplitMetadataSnapshot(
            transaction_id=transaction_id,
            category_id=(
                int(category_link.category_id)
                if category_link is not None and category_link.category_id is not None
                else None
            ),
            category_is_active=bool(category_link.is_active) if category_link is not None else False,
            notes=await _load_parent_notes(session, transaction_id=transaction_id),
            custom_description=await _load_parent_custom_description(
                session,
                transaction_id=transaction_id,
            ),
            tag_ids_json=json.dumps(tag_ids, separators=(",", ":")),
            created_at=at,
        )
    )
    await session.flush()


async def _clone_parent_metadata_to_splits(
    session: AsyncSession,
    *,
    transaction_id: int,
    split_ids: list[int] | None = None,
    at: datetime,
    overwrite_empty_description: bool = True,
    overwrite_existing_category: bool = False,
) -> None:
    query = select(TransactionSplit).where(TransactionSplit.transaction_id == transaction_id)
    if split_ids is not None:
        query = query.where(TransactionSplit.id.in_(split_ids))
    splits = (await session.execute(query.order_by(TransactionSplit.idx.asc()))).scalars().all()
    if not splits:
        return

    parent_description = await _load_parent_effective_description(
        session,
        transaction_id=transaction_id,
    )
    category_link = await _load_parent_category_link(session, transaction_id=transaction_id)
    category_id = (
        int(category_link.category_id)
        if category_link is not None and category_link.is_active and category_link.category_id is not None
        else None
    )
    parent_note = await _load_parent_notes(session, transaction_id=transaction_id)
    parent_tag_ids = await _load_parent_tag_ids(session, transaction_id=transaction_id)

    target_split_ids = [int(split.id) for split in splits]
    existing_categories = {
        int(link.split_id): link
        for link in (
            await session.execute(
                select(TransactionSplitCategory)
                .where(TransactionSplitCategory.split_id.in_(target_split_ids))
            )
        ).scalars().all()
    }
    existing_note_ids = {
        int(split_id)
        for split_id in (
            await session.execute(
                select(TransactionSplitNote.split_id)
                .where(TransactionSplitNote.split_id.in_(target_split_ids))
            )
        ).scalars().all()
    }
    tagged_split_ids = {
        int(split_id)
        for split_id in (
            await session.execute(
                select(TransactionSplitTag.split_id)
                .where(TransactionSplitTag.split_id.in_(target_split_ids))
                .distinct()
            )
        ).scalars().all()
    }

    for split in splits:
        if overwrite_empty_description and not _clean_optional_text(split.description):
            split.description = parent_description
            split.updated_at = at

        split_id = int(split.id)
        if category_id is not None:
            existing_category = existing_categories.get(split_id)
            if existing_category is None:
                session.add(
                    TransactionSplitCategory(
                        split_id=split_id,
                        category_id=category_id,
                        assigned_at=at,
                    )
                )
            elif overwrite_existing_category:
                existing_category.category_id = category_id
                existing_category.assigned_at = at
        if parent_note and split_id not in existing_note_ids:
            session.add(
                TransactionSplitNote(
                    split_id=split_id,
                    note=parent_note,
                    updated_at=at,
                )
            )
        if parent_tag_ids and split_id not in tagged_split_ids:
            session.add_all(
                [
                    TransactionSplitTag(
                        split_id=split_id,
                        tag_id=tag_id,
                        tagged_at=at,
                    )
                    for tag_id in parent_tag_ids
                ]
            )

    await session.flush()


def _parse_snapshot_tag_ids(snapshot: TransactionSplitMetadataSnapshot) -> list[int]:
    try:
        parsed = json.loads(snapshot.tag_ids_json or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    tag_ids: list[int] = []
    for value in parsed:
        try:
            tag_id = int(value)
        except (TypeError, ValueError):
            continue
        if tag_id > 0 and tag_id not in tag_ids:
            tag_ids.append(tag_id)
    return tag_ids


async def _replace_parent_tag_ids(
    session: AsyncSession,
    *,
    transaction_id: int,
    tag_ids: list[int],
    at: datetime,
) -> None:
    await session.execute(delete(TransactionTag).where(TransactionTag.txn_id == transaction_id))
    deduped_ids = sorted(set(int(tag_id) for tag_id in tag_ids if int(tag_id) > 0))
    if deduped_ids:
        await session.execute(
            insert(TransactionTag).prefix_with("OR IGNORE"),
            [
                {
                    "txn_id": transaction_id,
                    "tag_id": tag_id,
                    "tagged_at": at,
                }
                for tag_id in deduped_ids
            ],
        )


async def _set_parent_notes(
    session: AsyncSession,
    *,
    transaction_id: int,
    notes: str | None,
    at: datetime,
) -> None:
    normalized_notes = _clean_optional_text(notes)
    existing = (
        await session.execute(
            select(TransactionNotesOverlay)
            .where(TransactionNotesOverlay.transaction_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()
    if normalized_notes is None:
        if existing is not None:
            await session.delete(existing)
        return
    if existing is None:
        session.add(
            TransactionNotesOverlay(
                transaction_id=transaction_id,
                notes=normalized_notes,
                created_at=at,
                updated_at=at,
            )
        )
        return
    existing.notes = normalized_notes
    existing.updated_at = at


async def _set_parent_custom_description(
    session: AsyncSession,
    *,
    transaction_id: int,
    custom_description: str | None,
    at: datetime,
) -> None:
    normalized_description = _clean_optional_text(custom_description)
    existing = (
        await session.execute(
            select(TransactionDescriptionOverlay)
            .where(TransactionDescriptionOverlay.transaction_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()
    if normalized_description is None:
        if existing is not None:
            await session.delete(existing)
        return
    if existing is None:
        session.add(
            TransactionDescriptionOverlay(
                transaction_id=transaction_id,
                custom_description=normalized_description,
                created_at=at,
                updated_at=at,
            )
        )
        return
    existing.custom_description = normalized_description
    existing.updated_at = at


async def _set_parent_category_state(
    session: AsyncSession,
    *,
    transaction_id: int,
    category_id: int | None,
    is_active: bool,
    at: datetime,
) -> None:
    existing = await _load_parent_category_link(session, transaction_id=transaction_id)
    if existing is None:
        session.add(
            TransactionCategory(
                txn_id=transaction_id,
                category_id=category_id,
                is_active=is_active,
                assigned_at=at,
            )
        )
        return
    existing.category_id = category_id
    existing.is_active = is_active
    existing.assigned_at = at


async def _restore_parent_from_snapshot(
    session: AsyncSession,
    *,
    snapshot: TransactionSplitMetadataSnapshot,
    at: datetime,
) -> None:
    transaction_id = int(snapshot.transaction_id)
    await _set_parent_category_state(
        session,
        transaction_id=transaction_id,
        category_id=int(snapshot.category_id) if snapshot.category_id is not None else None,
        is_active=bool(snapshot.category_is_active),
        at=at,
    )
    await _set_parent_notes(
        session,
        transaction_id=transaction_id,
        notes=snapshot.notes,
        at=at,
    )
    await _set_parent_custom_description(
        session,
        transaction_id=transaction_id,
        custom_description=snapshot.custom_description,
        at=at,
    )
    await _replace_parent_tag_ids(
        session,
        transaction_id=transaction_id,
        tag_ids=_parse_snapshot_tag_ids(snapshot),
        at=at,
    )


async def _find_review_category_id(session: AsyncSession) -> int | None:
    return (
        await session.execute(
            select(Category.id)
            .where(func.lower(Category.name).in_(["needs review", "needs-review"]))
            .order_by(Category.id.asc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def _delete_split_group_and_rows(
    session: AsyncSession,
    *,
    transaction_id: int,
) -> None:
    await session.execute(
        delete(TransactionSplit).where(TransactionSplit.transaction_id == transaction_id)
    )
    await session.execute(
        delete(TransactionSplitGroup).where(TransactionSplitGroup.transaction_id == transaction_id)
    )


async def replace_transaction_splits(
    session: AsyncSession,
    *,
    transaction_id: int,
    items: list[SplitItemInput],
    status: str = "draft",
) -> dict:
    tx = await _load_transaction_or_404(session, transaction_id)
    existing_group = (
        await session.execute(
            select(TransactionSplitGroup)
            .where(TransactionSplitGroup.transaction_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()
    if existing_group is not None and existing_group.status == "final":
        raise SplitValidationError(
            "Cannot overwrite finalized splits; delete splits first to return to draft editing"
        )

    normalized_items = normalize_split_items(items)

    status_value = status.strip().lower()
    if status_value not in SPLIT_STATUS_VALUES:
        raise SplitValidationError("status must be one of: draft, final")

    if is_probable_transfer(tx):
        # Reserved for a future transfer-specific gate.
        pass

    _validate_split_flow_sign(tx.amount, normalized_items)

    if status_value == "final":
        _validate_split_sum_for_final(tx.amount, normalized_items)

    now = datetime.utcnow()

    try:
        await _ensure_pre_split_metadata_snapshot(
            session,
            transaction_id=transaction_id,
            at=now,
        )
        await _delete_split_group_and_rows(session, transaction_id=transaction_id)

        await session.execute(
            insert(TransactionSplitGroup).values(
                transaction_id=transaction_id,
                status=status_value,
                created_at=now,
                updated_at=now,
            )
        )

        await session.execute(
            insert(TransactionSplit),
            [
                {
                    "transaction_id": transaction_id,
                    "idx": item.idx,
                    # Keep per-line split description (typically product name).
                    "description": item.description,
                    "amount": item.amount,
                    "created_at": now,
                    "updated_at": now,
                }
                for item in normalized_items
            ],
        )
        await _clone_parent_metadata_to_splits(
            session,
            transaction_id=transaction_id,
            at=now,
            overwrite_existing_category=True,
        )

        if status_value == "final":
            await _deactivate_parent_classification(
                session,
                transaction_id=transaction_id,
                at=now,
            )

        await session.commit()
    except IntegrityError as e:
        await session.rollback()
        raise SplitValidationError(f"failed to persist splits: {e}") from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise RuntimeError(f"failed to persist splits: {e}") from e

    return await get_transaction_splits(session, transaction_id=transaction_id)


async def get_transaction_splits(session: AsyncSession, *, transaction_id: int) -> dict:
    await _load_transaction_or_404(session, transaction_id)

    group = (
        await session.execute(
            select(TransactionSplitGroup)
            .where(TransactionSplitGroup.transaction_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()

    if group is None:
        return _split_group_empty_response(transaction_id)

    split_rows = (
        await session.execute(
            select(TransactionSplit, TransactionSplitCategory, Category, Group)
            .outerjoin(
                TransactionSplitCategory,
                TransactionSplitCategory.split_id == TransactionSplit.id,
            )
            .outerjoin(Category, Category.id == TransactionSplitCategory.category_id)
            .outerjoin(Group, Group.id == Category.group_id)
            .where(TransactionSplit.transaction_id == transaction_id)
            .order_by(TransactionSplit.idx.asc(), TransactionSplit.id.asc())
        )
    ).all()

    split_ids = [int(split.id) for split, _, _, _ in split_rows]

    split_tags_map: dict[int, list[str]] = {}
    if split_ids:
        split_tag_rows = (
            await session.execute(
                select(
                    TransactionSplitTag.split_id,
                    Tag.name,
                )
                .join(Tag, Tag.id == TransactionSplitTag.tag_id)
                .where(TransactionSplitTag.split_id.in_(split_ids))
                .order_by(
                    TransactionSplitTag.split_id.asc(),
                    func.lower(Tag.name).asc(),
                    Tag.id.asc(),
                )
            )
        ).all()
        for split_id, tag_name in split_tag_rows:
            split_tags_map.setdefault(int(split_id), []).append(str(tag_name))

    split_notes_map: dict[int, str | None] = {}
    if split_ids:
        split_note_rows = (
            await session.execute(
                select(
                    TransactionSplitNote.split_id,
                    TransactionSplitNote.note,
                )
                .where(TransactionSplitNote.split_id.in_(split_ids))
                .order_by(TransactionSplitNote.split_id.asc())
            )
        ).all()
        split_notes_map = {
            int(split_id): str(note_text)
            for split_id, note_text in split_note_rows
        }

    return {
        "transaction_id": transaction_id,
        "status": group.status,
        "feature_flags": dict(SPLIT_LINE_FEATURE_FLAGS),
        "items": [
            {
                "id": split.id,
                "transaction_id": split.transaction_id,
                "idx": split.idx,
                "description": split.description,
                "amount": split.amount,
                "group_id": category_group.id if category_group is not None else None,
                "group_name": category_group.name if category_group is not None else None,
                "category_id": category.id if category is not None else None,
                "category_name": category.name if category is not None else None,
                "categorized_at": _format_assigned_at(
                    split_category.assigned_at if split_category is not None else None
                ),
                "classification_is_active": split_category is not None,
                "tags": list(split_tags_map.get(int(split.id), [])),
                "note": split_notes_map.get(int(split.id)),
            }
            for split, split_category, category, category_group in split_rows
        ],
    }


async def _load_split_group(
    session: AsyncSession, *, transaction_id: int
) -> TransactionSplitGroup | None:
    return (
        await session.execute(
            select(TransactionSplitGroup)
            .where(TransactionSplitGroup.transaction_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()


def _assert_group_is_editable(group: TransactionSplitGroup | None) -> None:
    if group is not None and group.status == "final":
        raise SplitValidationError("Cannot edit split items while split group is final")


async def _ensure_draft_group(
    session: AsyncSession, *, transaction_id: int
) -> TransactionSplitGroup:
    group = await _load_split_group(session, transaction_id=transaction_id)
    _assert_group_is_editable(group)
    if group is not None:
        return group

    now = datetime.utcnow()
    await _ensure_pre_split_metadata_snapshot(
        session,
        transaction_id=transaction_id,
        at=now,
    )
    new_group = TransactionSplitGroup(
        transaction_id=transaction_id,
        status="draft",
        created_at=now,
        updated_at=now,
    )
    session.add(new_group)
    await session.flush()
    return new_group


async def add_transaction_split_item(
    session: AsyncSession,
    *,
    transaction_id: int,
    amount: Decimal,
    description: str | None = None,
    idx: int | None = None,
) -> dict:
    tx = await _load_transaction_or_404(session, transaction_id)
    await _ensure_draft_group(session, transaction_id=transaction_id)

    quantized_amount = quantize_cent_exact(amount, field_name="amount")
    if quantized_amount == Decimal("0.00"):
        raise SplitValidationError("split amount cannot be 0.00")

    existing_splits = (
        await session.execute(
            select(TransactionSplit)
            .where(TransactionSplit.transaction_id == transaction_id)
            .order_by(TransactionSplit.idx.asc())
        )
    ).scalars().all()

    if idx is None:
        target_idx = (max((split.idx for split in existing_splits), default=0) + 1)
    else:
        target_idx = idx
        if target_idx < 1:
            raise SplitValidationError("idx must be >= 1")
        if any(split.idx == target_idx for split in existing_splits):
            raise SplitValidationError("idx must be unique per transaction")

    normalized_item = SplitItemInput(
        idx=target_idx,
        description=description.strip() if description is not None else None,
        amount=quantized_amount,
    )
    _validate_split_flow_sign(tx.amount, [normalized_item])

    now = datetime.utcnow()
    split = TransactionSplit(
        transaction_id=transaction_id,
        idx=target_idx,
        # Keep per-line split description (typically product name).
        description=normalized_item.description,
        amount=normalized_item.amount,
        created_at=now,
        updated_at=now,
    )
    session.add(split)
    await session.flush()
    await _clone_parent_metadata_to_splits(
        session,
        transaction_id=transaction_id,
        split_ids=[int(split.id)],
        at=now,
        overwrite_existing_category=True,
    )

    try:
        await session.commit()
    except IntegrityError as e:
        await session.rollback()
        raise SplitValidationError(f"failed to add split item: {e}") from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise RuntimeError(f"failed to add split item: {e}") from e

    return await get_transaction_splits(session, transaction_id=transaction_id)


async def update_transaction_split_item(
    session: AsyncSession,
    *,
    transaction_id: int,
    split_id: int,
    amount: Decimal | object = UNSET,
    description: str | None | object = UNSET,
    idx: int | object = UNSET,
) -> dict:
    tx = await _load_transaction_or_404(session, transaction_id)
    group = await _load_split_group(session, transaction_id=transaction_id)
    _assert_group_is_editable(group)

    split = (
        await session.execute(
            select(TransactionSplit)
            .where(
                TransactionSplit.transaction_id == transaction_id,
                TransactionSplit.id == split_id,
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if split is None:
        raise LookupError(f"Split item does not exist: {split_id}")

    if amount is not UNSET:
        if amount is None:
            raise SplitValidationError("amount cannot be null")
        quantized_amount = quantize_cent_exact(amount, field_name="amount")
        if quantized_amount == Decimal("0.00"):
            raise SplitValidationError("split amount cannot be 0.00")
        split.amount = quantized_amount

    if description is not UNSET:
        split.description = description.strip() if description is not None else None

    if idx is not UNSET and idx != split.idx:
        if idx is None or idx < 1:
            raise SplitValidationError("idx must be >= 1")
        idx_taken = (
            await session.execute(
                select(TransactionSplit.id)
                .where(
                    TransactionSplit.transaction_id == transaction_id,
                    TransactionSplit.idx == idx,
                    TransactionSplit.id != split_id,
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        if idx_taken is not None:
            raise SplitValidationError("idx must be unique per transaction")
        split.idx = idx

    normalized_item = SplitItemInput(
        idx=split.idx,
        description=split.description,
        amount=split.amount,
    )
    _validate_split_flow_sign(tx.amount, [normalized_item])

    split.updated_at = datetime.utcnow()
    try:
        await session.commit()
    except IntegrityError as e:
        await session.rollback()
        raise SplitValidationError(f"failed to update split item: {e}") from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise RuntimeError(f"failed to update split item: {e}") from e

    return await get_transaction_splits(session, transaction_id=transaction_id)


async def delete_transaction_split_item(
    session: AsyncSession,
    *,
    transaction_id: int,
    split_id: int,
) -> dict:
    await _load_transaction_or_404(session, transaction_id)
    group = await _load_split_group(session, transaction_id=transaction_id)
    _assert_group_is_editable(group)

    split = (
        await session.execute(
            select(TransactionSplit)
            .where(
                TransactionSplit.transaction_id == transaction_id,
                TransactionSplit.id == split_id,
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if split is None:
        raise LookupError(f"Split item does not exist: {split_id}")

    await session.delete(split)
    await session.flush()

    remaining_count = (
        await session.execute(
            select(func.count(TransactionSplit.id)).where(
                TransactionSplit.transaction_id == transaction_id
            )
        )
    ).scalar_one()

    if remaining_count == 0 and group is not None:
        await session.delete(group)

    try:
        await session.commit()
    except SQLAlchemyError as e:
        await session.rollback()
        raise RuntimeError(f"failed to delete split item: {e}") from e

    return await get_transaction_splits(session, transaction_id=transaction_id)


async def delete_transaction_splits(session: AsyncSession, *, transaction_id: int) -> None:
    await _load_transaction_or_404(session, transaction_id)

    await session.execute(
        delete(TransactionSplit).where(TransactionSplit.transaction_id == transaction_id)
    )
    await session.execute(
        delete(TransactionSplitGroup).where(TransactionSplitGroup.transaction_id == transaction_id)
    )
    await session.commit()


async def clear_draft_transaction_splits(
    session: AsyncSession,
    *,
    transaction_id: int,
) -> dict:
    await _load_transaction_or_404(session, transaction_id)
    group = await _load_split_group(session, transaction_id=transaction_id)

    if group is None:
        return _split_group_empty_response(transaction_id)
    if group.status != "draft":
        raise SplitValidationError("Split group is final; use finalized clear endpoint")

    await session.execute(
        delete(TransactionSplit).where(TransactionSplit.transaction_id == transaction_id)
    )
    await session.execute(
        delete(TransactionSplitGroup).where(TransactionSplitGroup.transaction_id == transaction_id)
    )
    await session.commit()
    return _split_group_empty_response(transaction_id)


async def clear_final_transaction_splits(
    session: AsyncSession,
    *,
    transaction_id: int,
) -> dict:
    await _load_transaction_or_404(session, transaction_id)
    group = await _load_split_group(session, transaction_id=transaction_id)

    if group is None:
        return _split_group_empty_response(transaction_id)
    if group.status != "final":
        raise SplitValidationError("Split group is draft; use draft clear endpoint")

    await session.execute(
        delete(TransactionSplit).where(TransactionSplit.transaction_id == transaction_id)
    )
    await session.execute(
        delete(TransactionSplitGroup).where(TransactionSplitGroup.transaction_id == transaction_id)
    )
    await session.commit()
    return _split_group_empty_response(transaction_id)


async def finalize_transaction_splits(session: AsyncSession, *, transaction_id: int) -> dict:
    tx = await _load_transaction_or_404(session, transaction_id)

    group = (
        await session.execute(
            select(TransactionSplitGroup)
            .where(TransactionSplitGroup.transaction_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()
    if group is None:
        raise SplitValidationError("No split group found for transaction")

    split_rows = (
        await session.execute(
            select(TransactionSplit)
            .where(TransactionSplit.transaction_id == transaction_id)
            .order_by(TransactionSplit.idx.asc())
        )
    ).scalars().all()

    items = [
        SplitItemInput(
            idx=split.idx,
            description=split.description,
            amount=split.amount,
        )
        for split in split_rows
    ]
    normalized_items = normalize_split_items(items)
    _validate_split_flow_sign(tx.amount, normalized_items)
    _validate_split_sum_for_final(tx.amount, normalized_items)

    group.status = "final"
    now = datetime.utcnow()
    group.updated_at = now
    await _ensure_pre_split_metadata_snapshot(
        session,
        transaction_id=transaction_id,
        at=now,
    )
    await _clone_parent_metadata_to_splits(
        session,
        transaction_id=transaction_id,
        at=now,
    )
    await _deactivate_parent_classification(
        session,
        transaction_id=transaction_id,
        at=now,
    )
    await session.commit()
    return await get_transaction_splits(session, transaction_id=transaction_id)


async def unsplit_transaction(session: AsyncSession, *, transaction_id: int) -> dict:
    await _load_transaction_or_404(session, transaction_id)
    group = await _load_split_group(session, transaction_id=transaction_id)
    if group is None:
        raise SplitValidationError("No split group found for transaction")

    split_rows = (
        await session.execute(
            select(TransactionSplit)
            .where(TransactionSplit.transaction_id == transaction_id)
            .order_by(TransactionSplit.idx.asc(), TransactionSplit.id.asc())
        )
    ).scalars().all()
    if not split_rows:
        raise SplitValidationError("No split rows found for transaction")

    split_ids = [int(split.id) for split in split_rows]
    split_category_ids = [
        int(category_id)
        for category_id in (
            await session.execute(
                select(TransactionSplitCategory.category_id)
                .where(TransactionSplitCategory.split_id.in_(split_ids))
                .order_by(TransactionSplitCategory.split_id.asc())
            )
        ).scalars().all()
        if category_id is not None
    ]
    if split_category_ids and len(set(split_category_ids)) == 1:
        parent_category_id = split_category_ids[0]
    else:
        parent_category_id = await _find_review_category_id(session)
        if parent_category_id is None:
            raise SplitValidationError(
                "Split categories differ and no 'Needs review' category exists for parent restore"
            )

    split_tag_ids = [
        int(tag_id)
        for tag_id in (
            await session.execute(
                select(TransactionSplitTag.tag_id)
                .where(TransactionSplitTag.split_id.in_(split_ids))
            )
        ).scalars().all()
    ]
    original_parent_tag_ids = await _load_parent_tag_ids(session, transaction_id=transaction_id)
    merged_tag_ids = sorted(set(original_parent_tag_ids + split_tag_ids))

    note_rows = (
        await session.execute(
            select(TransactionSplitNote.split_id, TransactionSplitNote.note)
            .where(TransactionSplitNote.split_id.in_(split_ids))
        )
    ).all()
    notes_by_split_id = {
        int(split_id): _clean_optional_text(note)
        for split_id, note in note_rows
    }
    ordered_notes = [
        notes_by_split_id.get(int(split.id))
        for split in split_rows
        if notes_by_split_id.get(int(split.id))
    ]
    unique_notes = list(dict.fromkeys(ordered_notes))
    if not unique_notes:
        merged_notes = None
    elif len(unique_notes) == 1:
        merged_notes = unique_notes[0]
    else:
        sections = []
        for split in split_rows:
            note = notes_by_split_id.get(int(split.id))
            if not note:
                continue
            sections.append(f"## Merged from Split {split.idx}\n\n{note}")
        merged_notes = "\n\n---\n\n".join(sections)

    split_descriptions = [
        _clean_optional_text(split.description)
        for split in split_rows
        if _clean_optional_text(split.description)
    ]
    unique_descriptions = list(dict.fromkeys(split_descriptions))
    existing_parent_custom_description = await _load_parent_custom_description(
        session,
        transaction_id=transaction_id,
    )
    if len(unique_descriptions) == 1:
        parent_custom_description = unique_descriptions[0]
    else:
        parent_custom_description = existing_parent_custom_description

    now = datetime.utcnow()
    try:
        await _set_parent_category_state(
            session,
            transaction_id=transaction_id,
            category_id=parent_category_id,
            is_active=True,
            at=now,
        )
        await _replace_parent_tag_ids(
            session,
            transaction_id=transaction_id,
            tag_ids=merged_tag_ids,
            at=now,
        )
        await _set_parent_notes(
            session,
            transaction_id=transaction_id,
            notes=merged_notes,
            at=now,
        )
        await _set_parent_custom_description(
            session,
            transaction_id=transaction_id,
            custom_description=parent_custom_description,
            at=now,
        )
        await _delete_split_group_and_rows(session, transaction_id=transaction_id)
        await session.execute(
            delete(TransactionSplitMetadataSnapshot).where(
                TransactionSplitMetadataSnapshot.transaction_id == transaction_id
            )
        )
        await session.commit()
    except SQLAlchemyError as e:
        await session.rollback()
        raise RuntimeError(f"failed to unsplit transaction: {e}") from e

    return {
        "ok": True,
        "transaction_id": transaction_id,
        "message": "Transaction unsplit; split metadata merged back onto parent",
        "restored_from_snapshot": False,
        "split_group": _split_group_empty_response(transaction_id),
    }


async def reset_transaction_split(session: AsyncSession, *, transaction_id: int) -> dict:
    await _load_transaction_or_404(session, transaction_id)
    group = await _load_split_group(session, transaction_id=transaction_id)
    if group is None:
        return {
            "ok": True,
            "transaction_id": transaction_id,
            "message": "No split group found; nothing was reset",
            "restored_from_snapshot": False,
            "split_group": _split_group_empty_response(transaction_id),
        }

    snapshot = (
        await session.execute(
            select(TransactionSplitMetadataSnapshot)
            .where(TransactionSplitMetadataSnapshot.transaction_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()
    now = datetime.utcnow()
    try:
        await _delete_split_group_and_rows(session, transaction_id=transaction_id)
        restored_from_snapshot = snapshot is not None
        if snapshot is not None:
            await _restore_parent_from_snapshot(session, snapshot=snapshot, at=now)
            await session.delete(snapshot)
            message = "Split reset; original parent metadata snapshot restored"
        else:
            message = "Split reset; no pre-split snapshot existed, so parent overlays were left untouched"
        await session.commit()
    except SQLAlchemyError as e:
        await session.rollback()
        raise RuntimeError(f"failed to reset split: {e}") from e

    return {
        "ok": True,
        "transaction_id": transaction_id,
        "message": message,
        "restored_from_snapshot": restored_from_snapshot,
        "split_group": _split_group_empty_response(transaction_id),
    }


def serialize_transaction_row(row: Any) -> dict:
    serialized = {
        "id": row["id"],
        "account_id": row["account_id"],
        "account": row["account"],
        "date": row["date"].isoformat(),
        "description": row["description"],
        "custom_description": row["custom_description"],
        "effective_description": row["effective_description"],
        "notes": row["notes"],
        "effective_notes": row["effective_notes"],
        "amount": row["amount"],
        "source_table": row["source_table"],
        "source_file": row["source_file"],
        "source_row": row["source_row"],
        "ledger_snapshot_id": row["ledger_snapshot_id"],
        "group_id": row["group_id"],
        "group_name": row["group_name"],
        "category_id": row["category_id"],
        "category_name": row["category_name"],
        "category_is_transfer": row["category_is_transfer"],
        "is_transfer": row["category_is_transfer"],
        "categorized_at": row["categorized_at"],
        "classification_is_active": bool(row["classification_is_active"]),
        "has_final_splits": bool(row["has_final_splits"]),
        "effective_type": row["effective_type"],
        "parent_transaction_id": row["parent_transaction_id"],
        "split_id": row["split_id"],
        "split_idx": row["split_idx"],
        "tags": [],
    }
    for field_name in MERCHANT_LOCATION_FIELD_NAMES:
        serialized[field_name] = row[field_name]
    return serialized


def serialize_transaction_description_overlay(
    row: TransactionDescriptionOverlay,
) -> dict:
    return {
        "id": row.id,
        "transaction_id": row.transaction_id,
        "custom_description": row.custom_description,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def serialize_transaction_description_alias(
    row: Any,
    *,
    transaction_count: int = 0,
) -> dict:
    return {
        "id": row.id,
        "original_description": row.original_description,
        "custom_description": row.custom_description,
        "transaction_count": transaction_count,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def serialize_transaction_notes_overlay(
    row: TransactionNotesOverlay,
) -> dict:
    return {
        "id": row.id,
        "transaction_id": row.transaction_id,
        "notes": row.notes,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def serialize_transaction_metadata_overlay(
    row: TransactionMetadataOverlay,
) -> dict:
    return {
        "id": row.id,
        "transaction_id": row.transaction_id,
        "monster_quantity": row.monster_quantity,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def serialize_transaction_merchant_location_overlay(
    row: TransactionMerchantLocationOverlay,
) -> dict:
    serialized = {
        "id": row.id,
        "transaction_id": row.transaction_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }
    for field_name in MERCHANT_LOCATION_FIELD_NAMES:
        serialized[field_name] = getattr(row, field_name)
    return serialized


def serialize_ledger_transaction_row(row: Any) -> dict:
    return {
        "id": row["id"],
        "account_id": row["account_id"],
        "account": row["account"],
        "date": row["date"].isoformat(),
        "description": row["description"],
        "amount": row["amount"],
        "source_table": row["source_table"],
        "source_file": row["source_file"],
        "source_row": row["source_row"],
        "ledger_snapshot_id": row["ledger_snapshot_id"],
    }


async def _build_tags_map_for_transaction_ids(
    session: AsyncSession,
    *,
    transaction_ids: list[int],
) -> dict[int, list[dict[str, object]]]:
    if not transaction_ids:
        return {}

    rows = (
        await session.execute(
            select(
                TransactionTag.txn_id,
                Tag.id,
                Tag.name,
                TransactionTag.monster_quantity,
            )
            .join(Tag, Tag.id == TransactionTag.tag_id)
            .where(TransactionTag.txn_id.in_(transaction_ids))
            .order_by(
                TransactionTag.txn_id.asc(),
                func.lower(Tag.name).asc(),
                Tag.id.asc(),
            )
        )
    ).all()

    tags_map: dict[int, list[dict[str, object]]] = {}
    for txn_id, tag_id, tag_name, monster_quantity in rows:
        tags_map.setdefault(int(txn_id), []).append(
            {
                "id": int(tag_id),
                "name": tag_name,
                "monster_quantity": int(monster_quantity) if monster_quantity is not None else None,
            }
        )
    metadata_rows = (
        await session.execute(
            select(
                TransactionMetadataOverlay.transaction_id,
                TransactionMetadataOverlay.monster_quantity,
            ).where(TransactionMetadataOverlay.transaction_id.in_(transaction_ids))
        )
    ).all()
    quantity_by_txn = {
        int(transaction_id): int(monster_quantity) if monster_quantity is not None else None
        for transaction_id, monster_quantity in metadata_rows
    }
    for txn_id, monster_quantity in quantity_by_txn.items():
        for tag in tags_map.get(txn_id, []):
            if normalize_tag_name(str(tag["name"])) == "monster":
                tag["monster_quantity"] = monster_quantity
    return tags_map


async def _build_tags_map_for_split_ids(
    session: AsyncSession,
    *,
    split_ids: list[int],
) -> dict[int, list[dict[str, object]]]:
    if not split_ids:
        return {}

    rows = (
        await session.execute(
            select(
                TransactionSplitTag.split_id,
                Tag.id,
                Tag.name,
            )
            .join(Tag, Tag.id == TransactionSplitTag.tag_id)
            .where(TransactionSplitTag.split_id.in_(split_ids))
            .order_by(
                TransactionSplitTag.split_id.asc(),
                func.lower(Tag.name).asc(),
                Tag.id.asc(),
            )
        )
    ).all()

    tags_map: dict[int, list[dict[str, object]]] = {}
    for split_id, tag_id, tag_name in rows:
        tags_map.setdefault(int(split_id), []).append(
            {
                "id": int(tag_id),
                "name": tag_name,
                "monster_quantity": None,
            }
        )
    return tags_map


async def _attach_tags_to_serialized_transactions(
    session: AsyncSession,
    *,
    serialized_rows: list[dict],
) -> None:
    if not serialized_rows:
        return

    transaction_ids = [
        int(row["id"])
        for row in serialized_rows
        if row.get("effective_type") != "split"
    ]
    split_ids = [
        int(row["split_id"])
        for row in serialized_rows
        if row.get("effective_type") == "split" and row.get("split_id") is not None
    ]
    deduped_transaction_ids: list[int] = []
    seen: set[int] = set()
    for transaction_id in transaction_ids:
        if transaction_id in seen:
            continue
        seen.add(transaction_id)
        deduped_transaction_ids.append(transaction_id)

    tags_by_txn = await _build_tags_map_for_transaction_ids(
        session,
        transaction_ids=deduped_transaction_ids,
    )
    tags_by_split = await _build_tags_map_for_split_ids(
        session,
        split_ids=sorted(set(split_ids)),
    )
    for row in serialized_rows:
        if row.get("effective_type") == "split" and row.get("split_id") is not None:
            tags = list(tags_by_split.get(int(row["split_id"]), []))
        else:
            tags = list(tags_by_txn.get(int(row["id"]), []))
        tags.sort(key=lambda tag: (str(tag["name"]).lower(), int(tag["id"])))
        row["tags"] = tags


def build_transactions_query(
    *,
    filters: TransactionListFilters,
    include_limit_offset: bool = True,
):
    if (filters.group_id is not None or filters.group_name is not None) and (
        filters.category_id is not None
        or (filters.category_ids is not None and len(filters.category_ids) > 0)
        or filters.category_name is not None
    ):
        raise AmbiguousTaxonomyFilterError(
            "Provide either group filter or category filter, not both"
        )
    if filters.category_id is not None and filters.category_ids is not None:
        raise AmbiguousTaxonomyFilterError(
            "Provide either category_id or category_ids, not both"
        )
    if filters.splits_mode not in {"effective", "base_only", "splits_only"}:
        raise InvalidSortError("splits_mode must be one of: effective, base_only, splits_only")
    if filters.sort_by not in {
        "date",
        "amount",
        "description",
        "account",
        "source_table",
        "source_file",
        "source_row",
        "ledger_snapshot_id",
        "group_name",
        "category_name",
        "categorized_at",
    }:
        raise InvalidSortError(f"Invalid sort_by: {filters.sort_by}")
    if filters.sort_dir not in {"asc", "desc"}:
        raise InvalidSortError("sort_dir must be 'asc' or 'desc'")
    if filters.sort_by != "date" and any(
        value is not None
        for value in (
            filters.before_date,
            filters.before_id,
            filters.after_date,
            filters.after_id,
        )
    ):
        raise InvalidCursorError("Cursor pagination is only supported when sort_by='date'")
    if filters.before_id is not None and filters.before_date is None:
        raise InvalidCursorError("before_id requires before_date")
    if filters.after_id is not None and filters.after_date is None:
        raise InvalidCursorError("after_id requires after_date")
    if filters.before_date is not None and filters.after_date is not None:
        raise InvalidCursorError("Cannot use before_* and after_* in the same request")
    if filters.amount is not None and filters.amount_exact is not None:
        raise InvalidAmountError("amount and amount_exact are mutually exclusive")
    flow = (filters.flow or "both").strip().lower()
    if flow not in {"both", "inflow", "outflow"}:
        raise InvalidFlowError("flow must be one of: both, inflow, outflow")
    tag_match = (filters.tag_match or "any").strip().lower()
    if tag_match not in {"any", "all"}:
        raise InvalidTagMatchError("tag_match must be one of: any, all")

    categorized_at_expr = case(
        (
            TransactionCategory.is_active.is_(True),
            func.strftime("%Y-%m-%dT%H:%M:%fZ", TransactionCategory.assigned_at),
        ),
        else_=None,
    )
    classification_is_active_expr = func.coalesce(TransactionCategory.is_active, False)
    has_final_splits_expr = case(
        (TransactionSplitGroup.transaction_id.is_not(None), True),
        else_=False,
    )
    effective_description_expr = func.coalesce(
        TransactionDescriptionAlias.custom_description,
        TransactionDescriptionOverlay.custom_description,
        Transaction.description,
    )
    split_effective_description_expr = func.coalesce(
        TransactionSplit.description,
        TransactionDescriptionAlias.custom_description,
        TransactionDescriptionOverlay.custom_description,
        Transaction.description,
    )
    effective_notes_expr = TransactionNotesOverlay.notes
    split_effective_notes_expr = TransactionSplitNote.note
    split_category = aliased(Category)
    split_group = aliased(Group)
    transfer_group_name = TRANSFER_GROUP_NAME.lower()
    split_category_id_expr = func.coalesce(split_category.id, Category.id)
    split_category_name_expr = func.coalesce(split_category.name, Category.name)
    split_group_id_expr = func.coalesce(split_group.id, Group.id)
    split_group_name_expr = func.coalesce(split_group.name, Group.name)
    base_category_is_transfer_expr = case(
        (
            or_(
                Category.is_transfer.is_(True),
                func.lower(Group.name) == transfer_group_name,
            ),
            True,
        ),
        else_=False,
    )
    split_category_is_transfer_expr = case(
        (
            or_(
                func.coalesce(split_category.is_transfer, Category.is_transfer).is_(True),
                func.lower(split_group_name_expr) == transfer_group_name,
            ),
            True,
        ),
        else_=False,
    )
    split_categorized_at_expr = case(
        (
            TransactionSplitCategory.assigned_at.is_not(None),
            func.strftime("%Y-%m-%dT%H:%M:%fZ", TransactionSplitCategory.assigned_at),
        ),
        else_=categorized_at_expr,
    )
    split_classification_is_active_expr = case(
        (TransactionSplitCategory.split_id.is_not(None), True),
        else_=classification_is_active_expr,
    )

    # NOTE: This is an overlay-aware query. Raw ledger views should bypass
    # TransactionCategory/Category joins entirely.
    base_select = (
        select(
            Transaction.id.label("id"),
            Transaction.account_id.label("account_id"),
            Account.name.label("account"),
            Transaction.date.label("date"),
            Transaction.description.label("description"),
            TransactionDescriptionOverlay.custom_description.label("custom_description"),
            effective_description_expr.label("effective_description"),
            TransactionNotesOverlay.notes.label("notes"),
            effective_notes_expr.label("effective_notes"),
            Transaction.amount.label("amount"),
            Transaction.source_table.label("source_table"),
            Transaction.source_file.label("source_file"),
            Transaction.source_row.label("source_row"),
            Transaction.ledger_snapshot_id.label("ledger_snapshot_id"),
            Group.id.label("group_id"),
            Group.name.label("group_name"),
            Category.id.label("category_id"),
            Category.name.label("category_name"),
            base_category_is_transfer_expr.label("category_is_transfer"),
            categorized_at_expr.label("categorized_at"),
            classification_is_active_expr.label("classification_is_active"),
            has_final_splits_expr.label("has_final_splits"),
            literal("base").label("effective_type"),
            literal(None).label("parent_transaction_id"),
            literal(None).label("split_id"),
            literal(None).label("split_idx"),
            TransactionSplitGroup.transaction_id.label("final_split_transaction_id"),
            TransactionMerchantLocationOverlay.merchant.label("merchant"),
            func.coalesce(TransactionMerchantLocationOverlay.is_online, False).label("is_online"),
            TransactionMerchantLocationOverlay.location_name.label("location_name"),
            TransactionMerchantLocationOverlay.location_address.label("location_address"),
            TransactionMerchantLocationOverlay.location_city.label("location_city"),
            TransactionMerchantLocationOverlay.location_state.label("location_state"),
            TransactionMerchantLocationOverlay.location_zipcode.label("location_zipcode"),
            TransactionMerchantLocationOverlay.location_country.label("location_country"),
            TransactionMerchantLocationOverlay.location_raw_coordinates.label(
                "location_raw_coordinates"
            ),
            TransactionMerchantLocationOverlay.location_latitude.label("location_latitude"),
            TransactionMerchantLocationOverlay.location_longitude.label("location_longitude"),
        )
        .join(Account, Transaction.account_id == Account.id)
        .outerjoin(TransactionCategory, TransactionCategory.txn_id == Transaction.id)
        .outerjoin(Category, Category.id == TransactionCategory.category_id)
        .outerjoin(Group, Group.id == Category.group_id)
        .outerjoin(
            TransactionDescriptionOverlay,
            TransactionDescriptionOverlay.transaction_id == Transaction.id,
        )
        .outerjoin(
            TransactionDescriptionAlias,
            TransactionDescriptionAlias.original_description == Transaction.description,
        )
        .outerjoin(
            TransactionNotesOverlay,
            TransactionNotesOverlay.transaction_id == Transaction.id,
        )
        .outerjoin(
            TransactionMerchantLocationOverlay,
            TransactionMerchantLocationOverlay.transaction_id == Transaction.id,
        )
        .outerjoin(
            TransactionSplitGroup,
            and_(
                TransactionSplitGroup.transaction_id == Transaction.id,
                TransactionSplitGroup.status == "final",
            ),
        )
    )

    split_select = (
        select(
            Transaction.id.label("id"),
            Transaction.account_id.label("account_id"),
            Account.name.label("account"),
            Transaction.date.label("date"),
            Transaction.description.label("description"),
            TransactionSplit.description.label("custom_description"),
            split_effective_description_expr.label("effective_description"),
            TransactionSplitNote.note.label("notes"),
            split_effective_notes_expr.label("effective_notes"),
            TransactionSplit.amount.label("amount"),
            Transaction.source_table.label("source_table"),
            Transaction.source_file.label("source_file"),
            Transaction.source_row.label("source_row"),
            Transaction.ledger_snapshot_id.label("ledger_snapshot_id"),
            split_group_id_expr.label("group_id"),
            split_group_name_expr.label("group_name"),
            split_category_id_expr.label("category_id"),
            split_category_name_expr.label("category_name"),
            split_category_is_transfer_expr.label("category_is_transfer"),
            split_categorized_at_expr.label("categorized_at"),
            split_classification_is_active_expr.label("classification_is_active"),
            literal(True).label("has_final_splits"),
            literal("split").label("effective_type"),
            Transaction.id.label("parent_transaction_id"),
            TransactionSplit.id.label("split_id"),
            TransactionSplit.idx.label("split_idx"),
            Transaction.id.label("final_split_transaction_id"),
            TransactionMerchantLocationOverlay.merchant.label("merchant"),
            func.coalesce(TransactionMerchantLocationOverlay.is_online, False).label("is_online"),
            TransactionMerchantLocationOverlay.location_name.label("location_name"),
            TransactionMerchantLocationOverlay.location_address.label("location_address"),
            TransactionMerchantLocationOverlay.location_city.label("location_city"),
            TransactionMerchantLocationOverlay.location_state.label("location_state"),
            TransactionMerchantLocationOverlay.location_zipcode.label("location_zipcode"),
            TransactionMerchantLocationOverlay.location_country.label("location_country"),
            TransactionMerchantLocationOverlay.location_raw_coordinates.label(
                "location_raw_coordinates"
            ),
            TransactionMerchantLocationOverlay.location_latitude.label("location_latitude"),
            TransactionMerchantLocationOverlay.location_longitude.label("location_longitude"),
        )
        .join(Account, Transaction.account_id == Account.id)
        .join(
            TransactionSplitGroup,
            and_(
                TransactionSplitGroup.transaction_id == Transaction.id,
                TransactionSplitGroup.status == "final",
            ),
        )
        .join(TransactionSplit, TransactionSplit.transaction_id == Transaction.id)
        .outerjoin(TransactionSplitCategory, TransactionSplitCategory.split_id == TransactionSplit.id)
        .outerjoin(split_category, split_category.id == TransactionSplitCategory.category_id)
        .outerjoin(split_group, split_group.id == split_category.group_id)
        .outerjoin(
            TransactionDescriptionOverlay,
            TransactionDescriptionOverlay.transaction_id == Transaction.id,
        )
        .outerjoin(
            TransactionDescriptionAlias,
            TransactionDescriptionAlias.original_description == Transaction.description,
        )
        .outerjoin(
            TransactionNotesOverlay,
            TransactionNotesOverlay.transaction_id == Transaction.id,
        )
        .outerjoin(TransactionSplitNote, TransactionSplitNote.split_id == TransactionSplit.id)
        .outerjoin(
            TransactionMerchantLocationOverlay,
            TransactionMerchantLocationOverlay.transaction_id == Transaction.id,
        )
        .outerjoin(TransactionCategory, TransactionCategory.txn_id == Transaction.id)
        .outerjoin(Category, Category.id == TransactionCategory.category_id)
        .outerjoin(Group, Group.id == Category.group_id)
    )

    transaction_id_predicates = []
    if filters.transaction_id is not None:
        transaction_id_predicates.append(Transaction.id == filters.transaction_id)
    if filters.transaction_ids:
        transaction_id_predicates.append(Transaction.id.in_(filters.transaction_ids))
    if transaction_id_predicates:
        base_select = base_select.where(*transaction_id_predicates)
        split_select = split_select.where(*transaction_id_predicates)

    if filters.splits_mode == "base_only":
        effective_subq = base_select.subquery("effective_rows")
    elif filters.splits_mode == "effective":
        # Canonical effective semantics: finalized parents are excluded; split rows replace them.
        base_no_final = base_select.where(TransactionSplitGroup.transaction_id.is_(None))
        if filters.include_base_if_split:
            # Optional compatibility override: include parent base rows alongside finalized split rows.
            effective_subq = base_select.union_all(split_select).subquery("effective_rows")
        else:
            effective_subq = base_no_final.union_all(split_select).subquery("effective_rows")
    else:
        # splits_only mirrors effective semantics for analytics/reference usage.
        base_no_final = base_select.where(TransactionSplitGroup.transaction_id.is_(None))
        effective_subq = base_no_final.union_all(split_select).subquery("effective_rows")

    q = select(effective_subq)

    if filters.account:
        q = q.where(effective_subq.c.account == filters.account)
    if filters.start:
        q = q.where(effective_subq.c.date >= filters.start)
    if filters.end:
        q = q.where(effective_subq.c.date <= filters.end)
    if filters.source_table:
        q = q.where(effective_subq.c.source_table == filters.source_table)

    if filters.description_contains:
        pattern = f"%{filters.description_contains.strip().lower()}%"
        q = q.where(func.lower(effective_subq.c.effective_description).like(pattern))
    if filters.notes_contains:
        pattern = f"%{filters.notes_contains.strip().lower()}%"
        q = q.where(func.lower(effective_subq.c.effective_notes).like(pattern))

    if flow == "inflow":
        q = q.where(effective_subq.c.amount > 0)
    elif flow == "outflow":
        q = q.where(effective_subq.c.amount < 0)

    if not filters.include_transfers:
        q = q.where(
            or_(
                effective_subq.c.category_is_transfer.is_(None),
                effective_subq.c.category_is_transfer.is_(False),
            )
        )

    if filters.amount is not None:
        amount_mag = parse_decimal(filters.amount)
        if amount_mag <= 0:
            raise InvalidAmountError("amount must be > 0")
        q = q.where(effective_subq.c.amount >= -amount_mag).where(
            effective_subq.c.amount <= amount_mag
        )
    if filters.amount_exact is not None:
        amount_exact_cents = parse_positive_amount_to_cents(
            filters.amount_exact,
            field_name="amount_exact",
        )
        amount_cents_expr = func.round(effective_subq.c.amount * 100)
        q = q.where(
            or_(
                amount_cents_expr == amount_exact_cents,
                amount_cents_expr == -amount_exact_cents,
            )
        )
    if filters.amount_min is not None:
        q = q.where(effective_subq.c.amount >= parse_decimal(filters.amount_min))
    if filters.amount_max is not None:
        q = q.where(effective_subq.c.amount <= parse_decimal(filters.amount_max))
    if filters.magnitude_min is not None:
        q = q.where(func.abs(effective_subq.c.amount) >= filters.magnitude_min)
    if filters.magnitude_max is not None:
        q = q.where(func.abs(effective_subq.c.amount) <= filters.magnitude_max)
    if filters.group_id is not None:
        q = q.where(effective_subq.c.group_id == filters.group_id)
    if filters.group_name is not None:
        q = q.where(effective_subq.c.group_name == filters.group_name)
    if filters.category_id is not None:
        q = q.where(effective_subq.c.category_id == filters.category_id)
    if filters.category_ids is not None:
        q = q.where(effective_subq.c.category_id.in_(filters.category_ids))
    if filters.category_name is not None:
        q = q.where(effective_subq.c.category_name == filters.category_name)
    if filters.tag_id is not None:
        q = q.where(
            or_(
                and_(
                    effective_subq.c.effective_type != "split",
                    effective_subq.c.id.in_(
                        select(TransactionTag.txn_id).where(TransactionTag.tag_id == filters.tag_id)
                    ),
                ),
                and_(
                    effective_subq.c.effective_type == "split",
                    effective_subq.c.split_id.in_(
                        select(TransactionSplitTag.split_id).where(
                            TransactionSplitTag.tag_id == filters.tag_id
                        )
                    ),
                ),
            )
        )
    if filters.tag is not None:
        normalized_tag_name = normalize_tag_name(filters.tag)
        if not normalized_tag_name:
            raise InvalidTagMatchError("tag cannot be empty")
        q = q.where(
            or_(
                and_(
                    effective_subq.c.effective_type != "split",
                    effective_subq.c.id.in_(
                        select(TransactionTag.txn_id)
                        .join(Tag, Tag.id == TransactionTag.tag_id)
                        .where(_normalized_sql_tag_name(Tag.name) == normalized_tag_name)
                    ),
                ),
                and_(
                    effective_subq.c.effective_type == "split",
                    effective_subq.c.split_id.in_(
                        select(TransactionSplitTag.split_id)
                        .join(Tag, Tag.id == TransactionSplitTag.tag_id)
                        .where(_normalized_sql_tag_name(Tag.name) == normalized_tag_name)
                    ),
                ),
            )
        )
    if filters.tag_ids:
        deduped_tag_ids = sorted(set(filters.tag_ids))
        if any(tag_id <= 0 for tag_id in deduped_tag_ids):
            raise InvalidTagMatchError("tag_ids values must be >= 1")
        if tag_match == "all":
            q = q.where(
                or_(
                    and_(
                        effective_subq.c.effective_type != "split",
                        effective_subq.c.id.in_(
                            select(TransactionTag.txn_id)
                            .where(TransactionTag.tag_id.in_(deduped_tag_ids))
                            .group_by(TransactionTag.txn_id)
                            .having(
                                func.count(func.distinct(TransactionTag.tag_id))
                                == len(deduped_tag_ids)
                            )
                        ),
                    ),
                    and_(
                        effective_subq.c.effective_type == "split",
                        effective_subq.c.split_id.in_(
                            select(TransactionSplitTag.split_id)
                            .where(TransactionSplitTag.tag_id.in_(deduped_tag_ids))
                            .group_by(TransactionSplitTag.split_id)
                            .having(
                                func.count(func.distinct(TransactionSplitTag.tag_id))
                                == len(deduped_tag_ids)
                            )
                        ),
                    ),
                )
            )
        else:
            q = q.where(
                or_(
                    and_(
                        effective_subq.c.effective_type != "split",
                        effective_subq.c.id.in_(
                            select(TransactionTag.txn_id).where(
                                TransactionTag.tag_id.in_(deduped_tag_ids)
                            )
                        ),
                    ),
                    and_(
                        effective_subq.c.effective_type == "split",
                        effective_subq.c.split_id.in_(
                            select(TransactionSplitTag.split_id).where(
                                TransactionSplitTag.tag_id.in_(deduped_tag_ids)
                            )
                        ),
                    ),
                )
            )
    if filters.before_date is not None:
        if filters.before_id is None:
            q = q.where(effective_subq.c.date <= filters.before_date)
        else:
            q = q.where(
                or_(
                    effective_subq.c.date < filters.before_date,
                    and_(
                        effective_subq.c.date == filters.before_date,
                        effective_subq.c.id < filters.before_id,
                    ),
                )
            )
    if filters.after_date is not None:
        if filters.after_id is None:
            q = q.where(effective_subq.c.date >= filters.after_date)
        else:
            q = q.where(
                or_(
                    effective_subq.c.date > filters.after_date,
                    and_(
                        effective_subq.c.date == filters.after_date,
                        effective_subq.c.id > filters.after_id,
                    ),
                )
            )

    sort_map = {
        "date": effective_subq.c.date,
        "amount": effective_subq.c.amount,
        "description": func.lower(effective_subq.c.description),
        "account": effective_subq.c.account,
        "source_table": effective_subq.c.source_table,
        "source_file": effective_subq.c.source_file,
        "source_row": effective_subq.c.source_row,
        "ledger_snapshot_id": effective_subq.c.ledger_snapshot_id,
        "group_name": effective_subq.c.group_name,
        "category_name": effective_subq.c.category_name,
        "categorized_at": effective_subq.c.categorized_at,
    }

    if filters.sort_by == "date" and filters.sort_dir == "desc":
        q = q.order_by(
            effective_subq.c.date.desc(),
            effective_subq.c.id.desc(),
            func.coalesce(effective_subq.c.split_idx, -1).desc(),
        )
    elif filters.sort_by == "date":
        q = q.order_by(
            effective_subq.c.date.asc(),
            effective_subq.c.id.asc(),
            func.coalesce(effective_subq.c.split_idx, -1).asc(),
        )
    elif filters.sort_dir == "desc":
        primary = sort_map[filters.sort_by]
        if filters.sort_by == "amount" and flow != "both":
            primary = func.abs(effective_subq.c.amount)
        q = q.order_by(primary.desc(), effective_subq.c.id.desc())
    else:
        primary = sort_map[filters.sort_by]
        if filters.sort_by == "amount" and flow != "both":
            primary = func.abs(effective_subq.c.amount)
        q = q.order_by(primary.asc(), effective_subq.c.id.asc())

    if include_limit_offset:
        q = q.limit(filters.limit).offset(filters.offset)

    return q


def build_effective_rows_query(
    *,
    filters: TransactionListFilters,
    include_limit_offset: bool = True,
):
    """
    Canonical effective rows:
      - finalized split parents excluded
      - finalized split rows included
      - unsplit base rows included
    """
    normalized_filters = replace(
        filters,
        splits_mode="effective",
        include_base_if_split=False,
    )
    return build_transactions_query(
        filters=normalized_filters,
        include_limit_offset=include_limit_offset,
    )


def build_ledger_transactions_query(
    *,
    filters: LedgerTransactionListFilters,
    include_limit_offset: bool = True,
):
    if filters.sort_by not in {
        "date",
        "amount",
        "description",
        "account",
        "source_table",
        "source_file",
        "source_row",
        "ledger_snapshot_id",
    }:
        raise InvalidSortError(f"Invalid sort_by: {filters.sort_by}")
    if filters.sort_dir not in {"asc", "desc"}:
        raise InvalidSortError("sort_dir must be 'asc' or 'desc'")
    if filters.sort_by != "date" and any(
        value is not None
        for value in (
            filters.before_date,
            filters.before_id,
            filters.after_date,
            filters.after_id,
        )
    ):
        raise InvalidCursorError("Cursor pagination is only supported when sort_by='date'")
    if filters.before_id is not None and filters.before_date is None:
        raise InvalidCursorError("before_id requires before_date")
    if filters.after_id is not None and filters.after_date is None:
        raise InvalidCursorError("after_id requires after_date")
    if filters.before_date is not None and filters.after_date is not None:
        raise InvalidCursorError("Cannot use before_* and after_* in the same request")
    if filters.amount is not None and filters.amount_exact is not None:
        raise InvalidAmountError("amount and amount_exact are mutually exclusive")

    flow = (filters.flow or "both").strip().lower()
    if flow not in {"both", "inflow", "outflow"}:
        raise InvalidFlowError("flow must be one of: both, inflow, outflow")

    q = (
        select(
            Transaction.id.label("id"),
            Transaction.account_id.label("account_id"),
            Account.name.label("account"),
            Transaction.date.label("date"),
            Transaction.description.label("description"),
            Transaction.amount.label("amount"),
            Transaction.source_table.label("source_table"),
            Transaction.source_file.label("source_file"),
            Transaction.source_row.label("source_row"),
            Transaction.ledger_snapshot_id.label("ledger_snapshot_id"),
        )
        .join(Account, Transaction.account_id == Account.id)
    )

    if filters.transaction_id is not None:
        q = q.where(Transaction.id == filters.transaction_id)
    if filters.transaction_ids:
        q = q.where(Transaction.id.in_(filters.transaction_ids))
    if filters.account:
        q = q.where(Account.name == filters.account)
    if filters.start:
        q = q.where(Transaction.date >= filters.start)
    if filters.end:
        q = q.where(Transaction.date <= filters.end)
    if filters.source_table:
        q = q.where(Transaction.source_table == filters.source_table)
    if filters.description_contains:
        pattern = f"%{filters.description_contains.strip().lower()}%"
        q = q.where(func.lower(Transaction.description).like(pattern))

    if flow == "inflow":
        q = q.where(Transaction.amount > 0)
    elif flow == "outflow":
        q = q.where(Transaction.amount < 0)

    if filters.amount is not None:
        amount_mag = parse_decimal(filters.amount)
        if amount_mag <= 0:
            raise InvalidAmountError("amount must be > 0")
        q = q.where(Transaction.amount >= -amount_mag).where(Transaction.amount <= amount_mag)
    if filters.amount_exact is not None:
        amount_exact_cents = parse_positive_amount_to_cents(
            filters.amount_exact,
            field_name="amount_exact",
        )
        amount_cents_expr = func.round(Transaction.amount * 100)
        q = q.where(
            or_(
                amount_cents_expr == amount_exact_cents,
                amount_cents_expr == -amount_exact_cents,
            )
        )
    if filters.amount_min is not None:
        q = q.where(Transaction.amount >= parse_decimal(filters.amount_min))
    if filters.amount_max is not None:
        q = q.where(Transaction.amount <= parse_decimal(filters.amount_max))
    if filters.magnitude_min is not None:
        q = q.where(func.abs(Transaction.amount) >= filters.magnitude_min)
    if filters.magnitude_max is not None:
        q = q.where(func.abs(Transaction.amount) <= filters.magnitude_max)

    if filters.before_date is not None:
        if filters.before_id is None:
            q = q.where(Transaction.date <= filters.before_date)
        else:
            q = q.where(
                or_(
                    Transaction.date < filters.before_date,
                    and_(
                        Transaction.date == filters.before_date,
                        Transaction.id < filters.before_id,
                    ),
                )
            )
    if filters.after_date is not None:
        if filters.after_id is None:
            q = q.where(Transaction.date >= filters.after_date)
        else:
            q = q.where(
                or_(
                    Transaction.date > filters.after_date,
                    and_(
                        Transaction.date == filters.after_date,
                        Transaction.id > filters.after_id,
                    ),
                )
            )

    sort_map = {
        "date": Transaction.date,
        "amount": Transaction.amount,
        "description": func.lower(Transaction.description),
        "account": Account.name,
        "source_table": Transaction.source_table,
        "source_file": Transaction.source_file,
        "source_row": Transaction.source_row,
        "ledger_snapshot_id": Transaction.ledger_snapshot_id,
    }
    if filters.sort_by == "date" and filters.sort_dir == "desc":
        q = q.order_by(Transaction.date.desc(), Transaction.id.desc())
    elif filters.sort_by == "date":
        q = q.order_by(Transaction.date.asc(), Transaction.id.asc())
    elif filters.sort_dir == "desc":
        primary = sort_map[filters.sort_by]
        if filters.sort_by == "amount" and flow != "both":
            primary = func.abs(Transaction.amount)
        q = q.order_by(primary.desc(), Transaction.id.desc())
    else:
        primary = sort_map[filters.sort_by]
        if filters.sort_by == "amount" and flow != "both":
            primary = func.abs(Transaction.amount)
        q = q.order_by(primary.asc(), Transaction.id.asc())

    if include_limit_offset:
        q = q.limit(filters.limit).offset(filters.offset)

    return q


async def list_transactions(session: AsyncSession, *, filters: TransactionListFilters) -> list[dict]:
    rows = (await session.execute(build_transactions_query(filters=filters))).mappings().all()
    serialized_rows = [serialize_transaction_row(row) for row in rows]
    await _attach_tags_to_serialized_transactions(
        session,
        serialized_rows=serialized_rows,
    )
    return serialized_rows


async def count_transactions(
    session: AsyncSession,
    *,
    filters: TransactionListFilters,
    include_ids: bool = False,
    ids_offset: int = 0,
) -> tuple[int, list[int]]:
    filtered_rows = build_transactions_query(
        filters=filters,
        include_limit_offset=False,
    ).order_by(None).subquery("filtered_rows")
    count_query = select(func.count()).select_from(filtered_rows)
    count = int((await session.execute(count_query)).scalar_one())
    if not include_ids:
        return count, []
    ids_query = (
        select(filtered_rows.c.id)
        .where(filtered_rows.c.id.is_not(None))
        .distinct()
        .order_by(filtered_rows.c.id.asc())
        .limit(200)
        .offset(ids_offset)
    )
    transaction_ids = [int(value) for value in (await session.execute(ids_query)).scalars().all()]
    return count, transaction_ids


async def get_transaction_by_id(
    session: AsyncSession,
    *,
    transaction_id: int,
    splits_mode: Literal["effective", "base_only", "splits_only"] = "splits_only",
    include_base_if_split: bool = False,
) -> list[dict]:
    await _load_transaction_or_404(session, transaction_id)
    return await list_transactions(
        session,
        filters=TransactionListFilters(
            transaction_id=transaction_id,
            splits_mode=splits_mode,
            include_base_if_split=include_base_if_split,
            limit=5000,
            offset=0,
        ),
    )


async def list_ledger_transactions(
    session: AsyncSession,
    *,
    filters: LedgerTransactionListFilters,
) -> list[dict]:
    rows = (await session.execute(build_ledger_transactions_query(filters=filters))).mappings().all()
    return [serialize_ledger_transaction_row(row) for row in rows]


async def count_ledger_transactions(
    session: AsyncSession,
    *,
    filters: LedgerTransactionListFilters,
    include_ids: bool = False,
    ids_offset: int = 0,
) -> tuple[int, list[int]]:
    filtered_rows = build_ledger_transactions_query(
        filters=filters,
        include_limit_offset=False,
    ).order_by(None).subquery("ledger_filtered_rows")
    count_query = select(func.count()).select_from(filtered_rows)
    count = int((await session.execute(count_query)).scalar_one())
    if not include_ids:
        return count, []
    ids_query = (
        select(filtered_rows.c.id)
        .where(filtered_rows.c.id.is_not(None))
        .distinct()
        .order_by(filtered_rows.c.id.asc())
        .limit(200)
        .offset(ids_offset)
    )
    transaction_ids = [int(value) for value in (await session.execute(ids_query)).scalars().all()]
    return count, transaction_ids


async def get_transactions_by_ids(
    session: AsyncSession,
    *,
    transaction_ids: list[int],
    splits_mode: Literal["effective", "base_only", "splits_only"] = "splits_only",
) -> dict[int, list[dict]]:
    if not transaction_ids:
        return {}

    query = build_transactions_query(
        filters=TransactionListFilters(
            transaction_ids=transaction_ids,
            splits_mode=splits_mode,
        ),
        include_limit_offset=False,
    )
    rows = (await session.execute(query)).mappings().all()
    serialized_rows = [serialize_transaction_row(row) for row in rows]
    await _attach_tags_to_serialized_transactions(
        session,
        serialized_rows=serialized_rows,
    )

    found_by_id: dict[int, list[dict]] = {}
    for serialized in serialized_rows:
        found_by_id.setdefault(int(serialized["id"]), []).append(serialized)
    return found_by_id


async def get_ledger_transactions_by_ids(
    session: AsyncSession,
    *,
    transaction_ids: list[int],
) -> dict[int, list[dict]]:
    if not transaction_ids:
        return {}

    query = build_ledger_transactions_query(
        filters=LedgerTransactionListFilters(
            transaction_ids=transaction_ids,
        ),
        include_limit_offset=False,
    )
    rows = (await session.execute(query)).mappings().all()
    found_by_id: dict[int, list[dict]] = {}
    for row in rows:
        serialized = serialize_ledger_transaction_row(row)
        found_by_id.setdefault(serialized["id"], []).append(serialized)
    return found_by_id


async def upsert_transaction_custom_description(
    db: AsyncSession,
    *,
    transaction_id: int,
    custom_description: str | None,
) -> tuple[dict, bool]:
    await _load_transaction_or_404(db, transaction_id)

    overlay = (
        await db.execute(
            select(TransactionDescriptionOverlay)
            .where(TransactionDescriptionOverlay.transaction_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()

    if overlay is None:
        overlay = TransactionDescriptionOverlay(
            transaction_id=transaction_id,
            custom_description=custom_description,
        )
        db.add(overlay)
        await db.flush()
        return serialize_transaction_description_overlay(overlay), True

    overlay.custom_description = custom_description
    overlay.updated_at = datetime.utcnow()
    await db.flush()
    return serialize_transaction_description_overlay(overlay), False


async def upsert_transaction_description_overlay(
    session: AsyncSession,
    *,
    transaction_id: int,
    custom_description: str | None,
) -> tuple[dict, bool]:
    return await upsert_transaction_custom_description(
        session,
        transaction_id=transaction_id,
        custom_description=custom_description,
    )


async def list_transaction_description_aliases(session: AsyncSession) -> list[dict]:
    count_subq = (
        select(
            Transaction.description.label("original_description"),
            func.count(Transaction.id).label("transaction_count"),
        )
        .group_by(Transaction.description)
        .subquery()
    )
    rows = (
        await session.execute(
            select(
                TransactionDescriptionAlias,
                func.coalesce(count_subq.c.transaction_count, 0).label("transaction_count"),
            )
            .outerjoin(
                count_subq,
                count_subq.c.original_description == TransactionDescriptionAlias.original_description,
            )
            .order_by(func.lower(TransactionDescriptionAlias.custom_description).asc())
        )
    ).all()

    return [
        serialize_transaction_description_alias(alias, transaction_count=int(transaction_count or 0))
        for alias, transaction_count in rows
    ]


async def upsert_transaction_description_alias(
    session: AsyncSession,
    *,
    original_description: str,
    custom_description: str,
) -> tuple[dict, bool]:
    normalized_original = original_description.strip()
    normalized_custom = custom_description.strip()
    if not normalized_original:
        raise ValueError("original_description is required")
    if not normalized_custom:
        raise ValueError("custom_description is required")

    alias = (
        await session.execute(
            select(TransactionDescriptionAlias)
            .where(TransactionDescriptionAlias.original_description == normalized_original)
            .limit(1)
        )
    ).scalar_one_or_none()

    created = alias is None
    if alias is None:
        alias = TransactionDescriptionAlias(
            original_description=normalized_original,
            custom_description=normalized_custom,
        )
        session.add(alias)
    else:
        alias.custom_description = normalized_custom
        alias.updated_at = datetime.utcnow()

    await session.flush()
    transaction_count = (
        await session.execute(
            select(func.count(Transaction.id)).where(Transaction.description == normalized_original)
        )
    ).scalar_one()
    return (
        serialize_transaction_description_alias(
            alias,
            transaction_count=int(transaction_count or 0),
        ),
        created,
    )


async def delete_transaction_description_alias(
    session: AsyncSession,
    *,
    original_description: str,
) -> bool:
    normalized_original = original_description.strip()
    if not normalized_original:
        raise ValueError("original_description is required")

    result = await session.execute(
        delete(TransactionDescriptionAlias).where(
            TransactionDescriptionAlias.original_description == normalized_original,
        )
    )
    return bool(result.rowcount)


async def upsert_transaction_notes_overlay(
    session: AsyncSession,
    *,
    transaction_id: int,
    notes: str | None,
) -> tuple[dict, bool]:
    await _load_transaction_or_404(session, transaction_id)

    overlay = (
        await session.execute(
            select(TransactionNotesOverlay)
            .where(TransactionNotesOverlay.transaction_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()

    if overlay is None:
        overlay = TransactionNotesOverlay(
            transaction_id=transaction_id,
            notes=notes,
        )
        session.add(overlay)
        await session.flush()
        return serialize_transaction_notes_overlay(overlay), True

    overlay.notes = notes
    overlay.updated_at = datetime.utcnow()
    await session.flush()
    return serialize_transaction_notes_overlay(overlay), False


async def upsert_transaction_metadata_overlay(
    session: AsyncSession,
    *,
    transaction_id: int,
    monster_quantity: int | None,
) -> tuple[dict, bool]:
    await _load_transaction_or_404(session, transaction_id)

    if monster_quantity is not None and monster_quantity < 1:
        raise ValueError("monster_quantity must be >= 1")

    overlay = (
        await session.execute(
            select(TransactionMetadataOverlay)
            .where(TransactionMetadataOverlay.transaction_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()

    if overlay is None:
        overlay = TransactionMetadataOverlay(
            transaction_id=transaction_id,
            monster_quantity=monster_quantity,
        )
        session.add(overlay)
        await session.flush()
        return serialize_transaction_metadata_overlay(overlay), True

    overlay.monster_quantity = monster_quantity
    overlay.updated_at = datetime.utcnow()
    await session.flush()
    return serialize_transaction_metadata_overlay(overlay), False


async def get_transaction_merchant_location_overlay(
    session: AsyncSession,
    *,
    transaction_id: int,
) -> dict | None:
    await _load_transaction_or_404(session, transaction_id)
    overlay = (
        await session.execute(
            select(TransactionMerchantLocationOverlay)
            .where(TransactionMerchantLocationOverlay.transaction_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()
    return serialize_transaction_merchant_location_overlay(overlay) if overlay else None


async def autofill_transaction_merchant_location_from_receipt(
    session: AsyncSession,
    *,
    transaction_id: int,
    receipt: dict[str, Any],
) -> dict | None:
    extracted_values = extract_merchant_location_from_receipt(receipt)
    if not extracted_values:
        return None

    overlay = (
        await session.execute(
            select(TransactionMerchantLocationOverlay)
            .where(TransactionMerchantLocationOverlay.transaction_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()

    if overlay is None:
        overlay = TransactionMerchantLocationOverlay(
            transaction_id=transaction_id,
            **extracted_values,
        )
        session.add(overlay)
        await session.flush()
        return serialize_transaction_merchant_location_overlay(overlay)

    changed = False
    for field_name, extracted_value in extracted_values.items():
        current_value = getattr(overlay, field_name)
        if current_value is not None:
            continue
        setattr(overlay, field_name, extracted_value)
        changed = True

    if not changed:
        return serialize_transaction_merchant_location_overlay(overlay)

    overlay.updated_at = datetime.utcnow()
    await session.flush()
    return serialize_transaction_merchant_location_overlay(overlay)


async def upsert_transaction_merchant_location_overlay(
    session: AsyncSession,
    *,
    transaction_id: int,
    merchant: str | None = None,
    is_online: bool = False,
    location_name: str | None = None,
    location_address: str | None = None,
    location_city: str | None = None,
    location_state: str | None = None,
    location_zipcode: str | None = None,
    location_country: str | None = None,
    location_raw_coordinates: str | None = None,
    location_latitude: Decimal | None = None,
    location_longitude: Decimal | None = None,
) -> tuple[dict, bool]:
    await _load_transaction_or_404(session, transaction_id)

    values = {
        "merchant": _clean_optional_text(merchant),
        "is_online": bool(is_online),
        "location_name": _clean_optional_text(location_name),
        "location_address": _clean_optional_text(location_address),
        "location_city": _clean_optional_text(location_city),
        "location_state": _clean_optional_text(location_state),
        "location_zipcode": _clean_optional_text(location_zipcode),
        "location_country": _clean_optional_text(location_country),
        "location_raw_coordinates": _clean_optional_text(location_raw_coordinates),
        "location_latitude": _validate_optional_coordinate(
            location_latitude,
            field_name="location_latitude",
            lower=Decimal("-90"),
            upper=Decimal("90"),
        ),
        "location_longitude": _validate_optional_coordinate(
            location_longitude,
            field_name="location_longitude",
            lower=Decimal("-180"),
            upper=Decimal("180"),
        ),
    }
    if values["is_online"]:
        for field_name in MERCHANT_LOCATION_FIELD_NAMES:
            if field_name not in {"merchant", "is_online"}:
                values[field_name] = None

    overlay = (
        await session.execute(
            select(TransactionMerchantLocationOverlay)
            .where(TransactionMerchantLocationOverlay.transaction_id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()

    if overlay is None:
        overlay = TransactionMerchantLocationOverlay(
            transaction_id=transaction_id,
            **values,
        )
        session.add(overlay)
        await session.flush()
        return serialize_transaction_merchant_location_overlay(overlay), True

    for field_name, value in values.items():
        setattr(overlay, field_name, value)
    overlay.updated_at = datetime.utcnow()
    await session.flush()
    return serialize_transaction_merchant_location_overlay(overlay), False


async def apply_merchant_to_matching_transactions(
    session: AsyncSession,
    *,
    transaction_id: int,
    merchant: str,
    match_original_description: bool = False,
    match_custom_description: bool = False,
) -> dict:
    source_transaction = await _load_transaction_or_404(session, transaction_id)
    merchant_value = _clean_optional_text(merchant)
    if merchant_value is None:
        raise ValueError("merchant is required")

    source_custom_description = (
        await session.execute(
            select(
                func.coalesce(
                    TransactionDescriptionOverlay.custom_description,
                    TransactionDescriptionAlias.custom_description,
                )
            )
            .select_from(Transaction)
            .outerjoin(
                TransactionDescriptionOverlay,
                TransactionDescriptionOverlay.transaction_id == Transaction.id,
            )
            .outerjoin(
                TransactionDescriptionAlias,
                TransactionDescriptionAlias.original_description == Transaction.description,
            )
            .where(Transaction.id == transaction_id)
            .limit(1)
        )
    ).scalar_one_or_none()
    source_custom_description = _clean_optional_text(source_custom_description)

    match_conditions = []
    if match_original_description:
        match_conditions.append(Transaction.description == source_transaction.description)
    if match_custom_description and source_custom_description is not None:
        match_conditions.append(
            func.coalesce(
                TransactionDescriptionOverlay.custom_description,
                TransactionDescriptionAlias.custom_description,
            ) == source_custom_description
        )
    if not match_conditions:
        raise ValueError("At least one merchant auto-apply match option is required")

    matched_ids = [
        int(row[0])
        for row in (
            await session.execute(
                select(Transaction.id)
                .outerjoin(
                    TransactionDescriptionOverlay,
                    TransactionDescriptionOverlay.transaction_id == Transaction.id,
                )
                .outerjoin(
                    TransactionDescriptionAlias,
                    TransactionDescriptionAlias.original_description == Transaction.description,
                )
                .where(Transaction.id != transaction_id)
                .where(or_(*match_conditions))
                .order_by(Transaction.id.asc())
            )
        ).all()
    ]

    if not matched_ids:
        return {
            "merchant": merchant_value,
            "source_transaction_id": transaction_id,
            "matched_count": 0,
            "created_count": 0,
            "updated_count": 0,
            "unchanged_count": 0,
            "skipped_source_count": 1,
            "transaction_ids": [],
        }

    existing_overlays = (
        await session.execute(
            select(TransactionMerchantLocationOverlay)
            .where(TransactionMerchantLocationOverlay.transaction_id.in_(matched_ids))
        )
    ).scalars().all()
    overlays_by_transaction_id = {
        int(overlay.transaction_id): overlay
        for overlay in existing_overlays
    }

    created_count = 0
    updated_count = 0
    unchanged_count = 0
    for matched_id in matched_ids:
        overlay = overlays_by_transaction_id.get(matched_id)
        if overlay is None:
            session.add(
                TransactionMerchantLocationOverlay(
                    transaction_id=matched_id,
                    merchant=merchant_value,
                )
            )
            created_count += 1
            continue
        if overlay.merchant == merchant_value:
            unchanged_count += 1
            continue
        overlay.merchant = merchant_value
        overlay.updated_at = datetime.utcnow()
        updated_count += 1

    await session.flush()
    return {
        "merchant": merchant_value,
        "source_transaction_id": transaction_id,
        "matched_count": len(matched_ids),
        "created_count": created_count,
        "updated_count": updated_count,
        "unchanged_count": unchanged_count,
        "skipped_source_count": 1,
        "transaction_ids": matched_ids,
    }


async def delete_transaction_merchant_location_overlay(
    session: AsyncSession,
    *,
    transaction_id: int,
) -> bool:
    await _load_transaction_or_404(session, transaction_id)
    result = await session.execute(
        delete(TransactionMerchantLocationOverlay).where(
            TransactionMerchantLocationOverlay.transaction_id == transaction_id
        )
    )
    return bool(result.rowcount)


async def assign_transaction_category(
    session: AsyncSession,
    *,
    txn_id: int,
    category_id: int,
) -> tuple[bool, str]:
    txn_exists = (
        await session.execute(select(Transaction.id).where(Transaction.id == txn_id).limit(1))
    ).scalar_one_or_none()
    if txn_exists is None:
        raise LookupError(f"Transaction does not exist: {txn_id}")

    category_exists = (
        await session.execute(select(Category.id).where(Category.id == category_id).limit(1))
    ).scalar_one_or_none()
    if category_exists is None:
        raise LookupError(f"Category does not exist: {category_id}")

    if await is_protected_category_id(session, category_id):
        raise ValueError(f"Protected categories cannot be assigned manually: {category_id}")

    try:
        existing_link = (
            await session.execute(
                select(TransactionCategory)
                .where(TransactionCategory.txn_id == txn_id)
                .limit(1)
            )
        ).scalar_one_or_none()

        if existing_link is None:
            session.add(
                TransactionCategory(
                    txn_id=txn_id,
                    category_id=category_id,
                    is_active=True,
                    assigned_at=datetime.utcnow(),
                )
            )
            created = True
            message = "Transaction category assigned"
        else:
            existing_link.category_id = category_id
            existing_link.is_active = True
            existing_link.assigned_at = datetime.utcnow()
            created = False
            message = "Transaction category updated"

        await session.commit()
        return created, message
    except IntegrityError as e:
        await session.rollback()
        raise CategoryAssignmentConflictError(f"Category assignment conflict: {e}") from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise CategoryAssignmentPersistenceError(f"Failed to assign transaction category: {e}") from e


async def assign_transaction_categories_bulk(
    session: AsyncSession,
    *,
    category_id: int,
    transaction_ids: list[int],
) -> dict[str, Any]:
    # Keep one-request semantics while staying under SQLite host-parameter limits.
    chunk_size = 900

    deduped_ids: list[int] = []
    seen_ids: set[int] = set()
    for txn_id in transaction_ids:
        if txn_id in seen_ids:
            continue
        seen_ids.add(txn_id)
        deduped_ids.append(txn_id)

    category_exists = (
        await session.execute(select(Category.id).where(Category.id == category_id).limit(1))
    ).scalar_one_or_none()
    if category_exists is None:
        raise LookupError(f"Category does not exist: {category_id}")
    if await is_protected_category_id(session, category_id):
        raise ValueError(f"Protected categories cannot be assigned manually: {category_id}")

    try:
        existing_txn_ids: set[int] = set()
        for idx in range(0, len(deduped_ids), chunk_size):
            chunk = deduped_ids[idx : idx + chunk_size]
            rows = (
                await session.execute(
                    select(Transaction.id).where(Transaction.id.in_(chunk))
                )
            ).scalars().all()
            existing_txn_ids.update(int(row) for row in rows)

        missing_transaction_ids = [txn_id for txn_id in deduped_ids if txn_id not in existing_txn_ids]
        assignable_txn_ids = [txn_id for txn_id in deduped_ids if txn_id in existing_txn_ids]

        existing_links_by_txn_id: dict[int, TransactionCategory] = {}
        for idx in range(0, len(assignable_txn_ids), chunk_size):
            chunk = assignable_txn_ids[idx : idx + chunk_size]
            links = (
                await session.execute(
                    select(TransactionCategory).where(TransactionCategory.txn_id.in_(chunk))
                )
            ).scalars().all()
            for link in links:
                existing_links_by_txn_id[int(link.txn_id)] = link

        now = datetime.utcnow()
        created_count = 0
        updated_count = 0
        unchanged_count = 0

        for txn_id in assignable_txn_ids:
            existing_link = existing_links_by_txn_id.get(txn_id)
            if existing_link is None:
                session.add(
                    TransactionCategory(
                        txn_id=txn_id,
                        category_id=category_id,
                        is_active=True,
                        assigned_at=now,
                    )
                )
                created_count += 1
                continue

            if existing_link.category_id == category_id and existing_link.is_active:
                unchanged_count += 1
                continue

            existing_link.category_id = category_id
            existing_link.is_active = True
            existing_link.assigned_at = now
            updated_count += 1

        await session.flush()
    except IntegrityError as e:
        await session.rollback()
        raise CategoryAssignmentConflictError(f"Category assignment conflict: {e}") from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise CategoryAssignmentPersistenceError(f"Failed to assign transaction categories in bulk: {e}") from e

    assigned_count = created_count + updated_count
    return {
        "message": "Bulk category assignment completed",
        "category_id": category_id,
        "requested_count": len(deduped_ids),
        "assigned_count": assigned_count,
        "created_count": created_count,
        "updated_count": updated_count,
        "unchanged_count": unchanged_count,
        "missing_transaction_ids": missing_transaction_ids,
    }


async def assign_transaction_categories_by_source_table(
    session: AsyncSession,
    *,
    category_id: int,
    source_table: str,
) -> dict[str, Any]:
    normalized_source_table = source_table.strip()
    if not normalized_source_table:
        raise ValueError("source_table cannot be empty")

    transaction_ids = (
        await session.execute(
            select(Transaction.id)
            .where(Transaction.source_table == normalized_source_table)
            .order_by(Transaction.id.asc())
        )
    ).scalars().all()

    result = await assign_transaction_categories_bulk(
        session,
        category_id=category_id,
        transaction_ids=[int(txn_id) for txn_id in transaction_ids],
    )
    result["message"] = (
        f"Bulk category assignment completed for source_table={normalized_source_table}"
    )
    return result


def _normalize_split_category_assignments(
    assignments: list[SplitCategoryAssignmentInput],
) -> list[SplitCategoryAssignmentInput]:
    if not assignments:
        raise SplitValidationError("items cannot be empty")

    seen_split_ids: set[int] = set()
    normalized: list[SplitCategoryAssignmentInput] = []
    for item in assignments:
        if item.split_id < 1:
            raise SplitValidationError("split_id must be >= 1")
        if item.category_id < 1:
            raise SplitValidationError("category_id must be >= 1")
        if item.split_id in seen_split_ids:
            raise SplitValidationError("split_id must be unique per request")
        seen_split_ids.add(item.split_id)
        normalized.append(item)

    return normalized


async def _validate_split_ids_for_transaction(
    session: AsyncSession,
    *,
    transaction_id: int,
    split_ids: list[int],
) -> None:
    existing_split_ids = {
        int(row[0])
        for row in (
            await session.execute(
                select(TransactionSplit.id).where(
                    TransactionSplit.transaction_id == transaction_id,
                    TransactionSplit.id.in_(split_ids),
                )
            )
        ).all()
    }
    missing_split_ids = [split_id for split_id in split_ids if split_id not in existing_split_ids]
    if missing_split_ids:
        if len(missing_split_ids) == 1:
            raise LookupError(f"Split item does not exist: {missing_split_ids[0]}")
        raise LookupError(f"Split items do not exist: {missing_split_ids}")


async def _validate_assignable_category_ids(
    session: AsyncSession,
    *,
    category_ids: list[int],
) -> None:
    existing_category_ids = {
        int(row[0])
        for row in (
            await session.execute(select(Category.id).where(Category.id.in_(category_ids)))
        ).all()
    }
    missing_category_ids = [category_id for category_id in category_ids if category_id not in existing_category_ids]
    if missing_category_ids:
        if len(missing_category_ids) == 1:
            raise LookupError(f"Category does not exist: {missing_category_ids[0]}")
        raise LookupError(f"Categories do not exist: {missing_category_ids}")

    for category_id in sorted(set(category_ids)):
        if await is_protected_category_id(session, category_id):
            raise ValueError(f"Protected categories cannot be assigned manually: {category_id}")


async def assign_transaction_split_categories(
    session: AsyncSession,
    *,
    transaction_id: int,
    assignments: list[SplitCategoryAssignmentInput],
) -> dict[str, object]:
    await _load_transaction_or_404(session, transaction_id)
    normalized = _normalize_split_category_assignments(assignments)

    split_ids = [item.split_id for item in normalized]
    category_ids = [item.category_id for item in normalized]

    await _validate_split_ids_for_transaction(
        session,
        transaction_id=transaction_id,
        split_ids=split_ids,
    )
    await _validate_assignable_category_ids(session, category_ids=category_ids)

    now = datetime.utcnow()
    created_count = 0
    updated_count = 0

    try:
        existing_links = {
            link.split_id: link
            for link in (
                await session.execute(
                    select(TransactionSplitCategory).where(
                        TransactionSplitCategory.split_id.in_(split_ids)
                    )
                )
            ).scalars().all()
        }

        for item in normalized:
            existing_link = existing_links.get(item.split_id)
            if existing_link is None:
                session.add(
                    TransactionSplitCategory(
                        split_id=item.split_id,
                        category_id=item.category_id,
                        assigned_at=now,
                    )
                )
                created_count += 1
                continue

            existing_link.category_id = item.category_id
            existing_link.assigned_at = now
            updated_count += 1

        await session.commit()
    except IntegrityError as e:
        await session.rollback()
        raise SplitCategoryAssignmentConflictError(f"Split category assignment conflict: {e}") from e
    except SQLAlchemyError as e:
        await session.rollback()
        raise SplitCategoryAssignmentPersistenceError(
            f"Failed to assign split category: {e}"
        ) from e

    return {
        "created_count": created_count,
        "updated_count": updated_count,
        "items": [
            {
                "transaction_id": transaction_id,
                "split_id": item.split_id,
                "category_id": item.category_id,
            }
            for item in normalized
        ],
    }


async def assign_transaction_split_category(
    session: AsyncSession,
    *,
    transaction_id: int,
    split_id: int,
    category_id: int,
) -> tuple[bool, str]:
    result = await assign_transaction_split_categories(
        session,
        transaction_id=transaction_id,
        assignments=[SplitCategoryAssignmentInput(split_id=split_id, category_id=category_id)],
    )
    created = int(result["created_count"]) > 0
    message = "Split item category assigned" if created else "Split item category updated"
    return created, message


def _normalize_split_tag_names(names: list[str] | None) -> list[str]:
    if not names:
        return []

    normalized: list[str] = []
    seen: set[str] = set()
    for raw_name in names:
        normalized_name = normalize_tag_name(raw_name)
        if not normalized_name:
            continue
        if "," in normalized_name:
            raise ValueError("Tag names cannot contain ','")
        if normalized_name in seen:
            continue
        seen.add(normalized_name)
        normalized.append(normalized_name)
    return normalized


async def _load_split_for_transaction_or_404(
    session: AsyncSession,
    *,
    transaction_id: int,
    split_id: int,
) -> TransactionSplit:
    split = (
        await session.execute(
            select(TransactionSplit)
            .where(
                TransactionSplit.transaction_id == transaction_id,
                TransactionSplit.id == split_id,
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if split is None:
        raise LookupError(f"Split item does not exist: {split_id}")
    return split


async def list_transaction_split_tags(
    session: AsyncSession,
    *,
    transaction_id: int,
    split_id: int,
) -> list[str]:
    await _load_split_for_transaction_or_404(
        session,
        transaction_id=transaction_id,
        split_id=split_id,
    )

    rows = (
        await session.execute(
            select(Tag.name)
            .join(TransactionSplitTag, TransactionSplitTag.tag_id == Tag.id)
            .where(TransactionSplitTag.split_id == split_id)
            .order_by(func.lower(Tag.name).asc(), Tag.id.asc())
        )
    ).all()
    return [str(tag_name) for (tag_name,) in rows]


async def replace_transaction_split_tags(
    session: AsyncSession,
    *,
    transaction_id: int,
    split_id: int,
    tag_names: list[str] | None,
    create_missing: bool = True,
) -> dict:
    await _load_split_for_transaction_or_404(
        session,
        transaction_id=transaction_id,
        split_id=split_id,
    )

    normalized_names = _normalize_split_tag_names(tag_names)
    existing_by_name: dict[str, Tag] = {}
    if normalized_names:
        existing_rows = (
            await session.execute(
                select(Tag)
                .where(_normalized_sql_tag_name(Tag.name).in_(normalized_names))
                .order_by(Tag.id.asc())
            )
        ).scalars().all()
        existing_by_name = {
            normalize_tag_name(tag.name): tag
            for tag in existing_rows
        }

    missing_names = [name for name in normalized_names if name not in existing_by_name]
    if missing_names and not create_missing:
        raise LookupError(f"Tags do not exist: {missing_names}")

    if missing_names:
        await session.execute(
            insert(Tag).prefix_with("OR IGNORE"),
            [{"name": name} for name in missing_names],
        )
        existing_rows = (
            await session.execute(
                select(Tag)
                .where(_normalized_sql_tag_name(Tag.name).in_(normalized_names))
                .order_by(Tag.id.asc())
            )
        ).scalars().all()
        existing_by_name = {
            normalize_tag_name(tag.name): tag
            for tag in existing_rows
        }

    desired_tag_ids = {
        int(existing_by_name[name].id)
        for name in normalized_names
        if name in existing_by_name
    }
    existing_tag_ids = {
        int(tag_id)
        for tag_id in (
            await session.execute(
                select(TransactionSplitTag.tag_id)
                .where(TransactionSplitTag.split_id == split_id)
            )
        ).scalars().all()
    }

    to_remove = sorted(existing_tag_ids - desired_tag_ids)
    if to_remove:
        await session.execute(
            delete(TransactionSplitTag).where(
                TransactionSplitTag.split_id == split_id,
                TransactionSplitTag.tag_id.in_(to_remove),
            )
        )

    to_add = sorted(desired_tag_ids - existing_tag_ids)
    if to_add:
        now = datetime.utcnow()
        await session.execute(
            insert(TransactionSplitTag).prefix_with("OR IGNORE"),
            [
                {
                    "split_id": split_id,
                    "tag_id": tag_id,
                    "tagged_at": now,
                }
                for tag_id in to_add
            ],
        )

    await session.flush()
    return {
        "transaction_id": transaction_id,
        "split_id": split_id,
        "tags": await list_transaction_split_tags(
            session,
            transaction_id=transaction_id,
            split_id=split_id,
        ),
    }


async def upsert_transaction_split_note(
    session: AsyncSession,
    *,
    transaction_id: int,
    split_id: int,
    note: str | None,
) -> dict:
    await _load_split_for_transaction_or_404(
        session,
        transaction_id=transaction_id,
        split_id=split_id,
    )

    existing_note = (
        await session.execute(
            select(TransactionSplitNote)
            .where(TransactionSplitNote.split_id == split_id)
            .limit(1)
        )
    ).scalar_one_or_none()

    normalized_note = note
    if normalized_note is not None:
        normalized_note = normalized_note.strip()
        if len(normalized_note) > 2000:
            raise ValueError("split note cannot exceed 2000 characters")

    if not normalized_note:
        if existing_note is not None:
            await session.delete(existing_note)
            await session.flush()
        return {
            "transaction_id": transaction_id,
            "split_id": split_id,
            "note": None,
        }

    if existing_note is None:
        session.add(
            TransactionSplitNote(
                split_id=split_id,
                note=normalized_note,
            )
        )
        await session.flush()
        return {
            "transaction_id": transaction_id,
            "split_id": split_id,
            "note": normalized_note,
        }

    existing_note.note = normalized_note
    existing_note.updated_at = datetime.utcnow()
    await session.flush()
    return {
        "transaction_id": transaction_id,
        "split_id": split_id,
        "note": normalized_note,
    }
