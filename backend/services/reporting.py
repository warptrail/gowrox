from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any, Callable

import pandas as pd
from dateutil.relativedelta import relativedelta
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from schemas.reports import CustomDateScope, ReportGenerateRequest
from services.transactions import (
    AmbiguousTaxonomyFilterError,
    InvalidAmountError,
    InvalidCursorError,
    InvalidFlowError,
    InvalidSortError,
    InvalidTagMatchError,
    TransactionListFilters,
    _attach_tags_to_serialized_transactions,
    build_transactions_query,
    serialize_transaction_row,
)


class ReportValidationError(ValueError):
    pass


class ReportGenerationError(RuntimeError):
    pass


@dataclass(frozen=True)
class ReportDefinition:
    report_type: str
    label: str
    default_title: str
    filename_prefix: str


@dataclass(frozen=True)
class NormalizedReportRequest:
    definition: ReportDefinition
    title: str
    subtitle: str | None
    notes: str | None
    effective_start: date
    effective_end: date
    date_scope_mode: str
    date_scope_label: str
    filters: dict[str, Any]
    rendered_filters: tuple[tuple[str, str], ...]
    sort_field: str
    sort_direction: str
    filename: str


@dataclass(frozen=True)
class ReportTransactionRow:
    transaction_id: int
    transaction_date: date
    merchant: str
    merchant_key: str
    account: str
    category_name: str
    amount_cents: int
    magnitude_cents: int
    effective_type: str
    tags: tuple[str, ...]


@dataclass(frozen=True)
class CategoryAggregateRow:
    category_name: str
    total_amount_cents: int
    tx_count: int
    percent_of_total: Decimal


@dataclass(frozen=True)
class MonthlyAggregateRow:
    month: str
    category_name: str
    total_amount_cents: int


@dataclass(frozen=True)
class ReportMetrics:
    total_amount_cents: int
    transaction_count: int
    unique_merchant_count: int
    generated_at: datetime
    mixed_signs: bool


@dataclass(frozen=True)
class ReportDataBundle:
    request: NormalizedReportRequest
    transactions: tuple[ReportTransactionRow, ...]
    metrics: ReportMetrics
    category_rows: tuple[CategoryAggregateRow, ...]
    monthly_rows: tuple[MonthlyAggregateRow, ...]
    month_labels: tuple[str, ...]


REPORT_REGISTRY: dict[str, ReportDefinition] = {
    "tax_summary": ReportDefinition(
        report_type="tax_summary",
        label="Tax Report",
        default_title="Tax Report",
        filename_prefix="tax-report",
    ),
    "internet_summary": ReportDefinition(
        report_type="internet_summary",
        label="Internet Report",
        default_title="Internet Expense Summary",
        filename_prefix="internet-expense-report",
    ),
}

_FILTER_PARSERS: dict[str, Callable[[Any, str], Any]] = {}


def _register_filter_parser(name: str):
    def decorator(func: Callable[[Any, str], Any]) -> Callable[[Any, str], Any]:
        _FILTER_PARSERS[name] = func
        return func

    return decorator


@_register_filter_parser("transaction_id")
@_register_filter_parser("group_id")
@_register_filter_parser("category_id")
@_register_filter_parser("tag_id")
def _parse_optional_int(value: Any, field_name: str) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ReportValidationError(f"{field_name} must be an integer") from exc


@_register_filter_parser("transaction_ids")
@_register_filter_parser("category_ids")
@_register_filter_parser("tag_ids")
def _parse_optional_int_list(value: Any, field_name: str) -> list[int] | None:
    if value is None or value == "":
        return None

    tokens: list[Any]
    if isinstance(value, str):
        tokens = [part.strip() for part in value.split(",") if part.strip()]
    elif isinstance(value, list):
        tokens = value
    else:
        raise ReportValidationError(f"{field_name} must be a list or comma-separated string")

    parsed: list[int] = []
    for token in tokens:
        try:
            parsed.append(int(token))
        except (TypeError, ValueError) as exc:
            raise ReportValidationError(f"{field_name} must contain only integers") from exc

    deduped: list[int] = []
    seen: set[int] = set()
    for item in parsed:
        if item in seen:
            continue
        seen.add(item)
        deduped.append(item)
    return deduped or None


@_register_filter_parser("start")
@_register_filter_parser("end")
@_register_filter_parser("before_date")
@_register_filter_parser("after_date")
def _parse_optional_date(value: Any, field_name: str) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise ReportValidationError(f"{field_name} must be a YYYY-MM-DD string")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ReportValidationError(f"{field_name} must be a YYYY-MM-DD string") from exc


@_register_filter_parser("before_id")
@_register_filter_parser("after_id")
def _parse_optional_cursor_int(value: Any, field_name: str) -> int | None:
    return _parse_optional_int(value, field_name)


@_register_filter_parser("account")
@_register_filter_parser("source_table")
@_register_filter_parser("description_contains")
@_register_filter_parser("notes_contains")
@_register_filter_parser("amount")
@_register_filter_parser("amount_exact")
@_register_filter_parser("amount_min")
@_register_filter_parser("amount_max")
@_register_filter_parser("group_name")
@_register_filter_parser("category_name")
@_register_filter_parser("tag")
@_register_filter_parser("tag_match")
@_register_filter_parser("flow")
@_register_filter_parser("splits_mode")
def _parse_optional_string(value: Any, field_name: str) -> str | None:
    if value is None:
        return None
    if isinstance(value, (int, float, Decimal)):
        return str(value)
    if not isinstance(value, str):
        raise ReportValidationError(f"{field_name} must be a string")
    trimmed = value.strip()
    return trimmed or None


@_register_filter_parser("include_transfers")
@_register_filter_parser("include_base_if_split")
def _parse_boolean(value: Any, field_name: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes"}:
            return True
        if lowered in {"false", "0", "no"}:
            return False
    raise ReportValidationError(f"{field_name} must be a boolean")


@_register_filter_parser("magnitude_min")
@_register_filter_parser("magnitude_max")
def _parse_decimal(value: Any, field_name: str) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except Exception as exc:
        raise ReportValidationError(f"{field_name} must be a decimal value") from exc


def list_report_types() -> list[ReportDefinition]:
    return list(REPORT_REGISTRY.values())


def validate_report_payload(payload: Any) -> ReportGenerateRequest:
    if not isinstance(payload, dict):
        raise ReportValidationError("Report payload must be an object")
    try:
        return ReportGenerateRequest.model_validate(payload)
    except ValidationError as exc:
        raise ReportValidationError(str(exc)) from exc


def _normalize_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    trimmed = value.strip()
    return trimmed or None


def _default_title_for_definition(
    definition: ReportDefinition,
    *,
    scope_mode: str,
    effective_start: date,
) -> str:
    if definition.report_type == "internet_summary" and scope_mode == "tax_year":
        return f"Internet Expense Summary - {effective_start.year}"
    return definition.default_title


def _build_report_filename(
    definition: ReportDefinition,
    *,
    title: str,
    effective_start: date,
    effective_end: date,
) -> str:
    if definition.report_type == "internet_summary":
        if (
            effective_start.year == effective_end.year
            and effective_start.month == 1
            and effective_start.day == 1
            and effective_end.month == 12
            and effective_end.day == 31
        ):
            return f"{effective_start.year}_internet_expense_report.pdf"
        return (
            "internet_expense_report_"
            f"{effective_start.isoformat()}_{effective_end.isoformat()}.pdf"
        )

    filename_root = _slugify(title or definition.filename_prefix)
    return (
        f"{filename_root}-{effective_start.isoformat()}-to-{effective_end.isoformat()}.pdf"
    )


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "report"


def _derive_scope_bounds(payload: ReportGenerateRequest) -> tuple[date, date, str, str]:
    if payload.date_scope.mode == "tax_year":
        year = int(payload.date_scope.year)
        if year < 1:
            raise ReportValidationError("date_scope.year must be >= 1")
        start = date(year, 1, 1)
        end = date(year, 12, 31)
        return start, end, "tax_year", f"{year}-01-01 to {year}-12-31"

    if not isinstance(payload.date_scope, CustomDateScope):
        raise ReportValidationError("Unsupported date scope")

    start = payload.date_scope.from_date
    end = payload.date_scope.to
    if start > end:
        raise ReportValidationError("date_scope.from must be on or before date_scope.to")
    return start, end, "custom", f"{start.isoformat()} to {end.isoformat()}"


def _normalize_filter_mapping(
    raw_filters: dict[str, Any],
    *,
    scope_start: date,
    scope_end: date,
    sort_field: str,
    sort_direction: str,
) -> tuple[dict[str, Any], tuple[tuple[str, str], ...], TransactionListFilters]:
    if not isinstance(raw_filters, dict):
        raise ReportValidationError("filters must be an object")

    unknown_keys = sorted(set(raw_filters) - set(_FILTER_PARSERS))
    if unknown_keys:
        raise ReportValidationError(f"Unsupported report filters: {', '.join(unknown_keys)}")

    normalized: dict[str, Any] = {}
    for key in sorted(raw_filters):
        normalized[key] = _FILTER_PARSERS[key](raw_filters[key], key)

    effective_start = scope_start
    filter_start = normalized.get("start")
    if filter_start is not None and filter_start > effective_start:
        effective_start = filter_start

    effective_end = scope_end
    filter_end = normalized.get("end")
    if filter_end is not None and filter_end < effective_end:
        effective_end = filter_end

    if effective_start > effective_end:
        raise ReportValidationError("The combined date scope and filters produce an invalid range")

    display_items: list[tuple[str, str]] = []
    for key in sorted(normalized):
        if key in {"start", "end"}:
            continue
        value = normalized[key]
        if value is None:
            continue
        if isinstance(value, bool) and not value:
            continue
        if isinstance(value, list) and not value:
            continue
        if isinstance(value, Decimal):
            rendered_value = format(value, "f")
        elif isinstance(value, date):
            rendered_value = value.isoformat()
        elif isinstance(value, list):
            rendered_value = ", ".join(str(item) for item in value)
        else:
            rendered_value = str(value)
        display_items.append((key, rendered_value))

    filters = TransactionListFilters(
        transaction_id=normalized.get("transaction_id"),
        transaction_ids=normalized.get("transaction_ids"),
        start=effective_start,
        end=effective_end,
        account=normalized.get("account"),
        source_table=normalized.get("source_table"),
        description_contains=normalized.get("description_contains"),
        notes_contains=normalized.get("notes_contains"),
        amount=normalized.get("amount"),
        amount_exact=normalized.get("amount_exact"),
        flow=normalized.get("flow") or "both",
        include_transfers=normalized.get("include_transfers", False),
        amount_min=normalized.get("amount_min"),
        amount_max=normalized.get("amount_max"),
        magnitude_min=normalized.get("magnitude_min"),
        magnitude_max=normalized.get("magnitude_max"),
        group_id=normalized.get("group_id"),
        group_name=normalized.get("group_name"),
        category_id=normalized.get("category_id"),
        category_ids=normalized.get("category_ids"),
        category_name=normalized.get("category_name"),
        tag_id=normalized.get("tag_id"),
        tag=normalized.get("tag"),
        tag_ids=normalized.get("tag_ids"),
        tag_match=normalized.get("tag_match") or "any",
        sort_by=sort_field,
        sort_dir=sort_direction,
        limit=10_000,
        offset=0,
        before_date=normalized.get("before_date"),
        before_id=normalized.get("before_id"),
        after_date=normalized.get("after_date"),
        after_id=normalized.get("after_id"),
        splits_mode=normalized.get("splits_mode") or "splits_only",
        include_base_if_split=normalized.get("include_base_if_split", False),
    )
    normalized["start"] = effective_start
    normalized["end"] = effective_end
    return normalized, tuple(display_items), filters


def normalize_report_request(payload: ReportGenerateRequest) -> tuple[NormalizedReportRequest, TransactionListFilters]:
    definition = REPORT_REGISTRY.get(payload.report_type)
    if definition is None:
        available = ", ".join(sorted(REPORT_REGISTRY))
        raise ReportValidationError(
            f"Unsupported report_type {payload.report_type!r}. Available values: {available}"
        )

    scope_start, scope_end, scope_mode, scope_label = _derive_scope_bounds(payload)
    sort_field = payload.sort.field.strip() if payload.sort.field else "date"
    sort_direction = payload.sort.direction
    normalized_filters, rendered_filters, transaction_filters = _normalize_filter_mapping(
        payload.filters,
        scope_start=scope_start,
        scope_end=scope_end,
        sort_field=sort_field,
        sort_direction=sort_direction,
    )
    title = _normalize_optional_text(payload.title) or _default_title_for_definition(
        definition,
        scope_mode=scope_mode,
        effective_start=transaction_filters.start,
    )
    subtitle = _normalize_optional_text(payload.subtitle)
    notes = _normalize_optional_text(payload.notes)
    filename = _build_report_filename(
        definition,
        title=title,
        effective_start=transaction_filters.start,
        effective_end=transaction_filters.end,
    )

    return (
        NormalizedReportRequest(
            definition=definition,
            title=title,
            subtitle=subtitle,
            notes=notes,
            effective_start=transaction_filters.start,
            effective_end=transaction_filters.end,
            date_scope_mode=scope_mode,
            date_scope_label=scope_label,
            filters=normalized_filters,
            rendered_filters=rendered_filters,
            sort_field=sort_field,
            sort_direction=sort_direction,
            filename=filename,
        ),
        transaction_filters,
    )


def _amount_to_cents(value: Any) -> int:
    return int((Decimal(str(value)) * 100).quantize(Decimal("1")))


def _normalize_merchant_key(value: str | None) -> tuple[str, str]:
    merchant = (value or "").strip() or "Unknown merchant"
    normalized = " ".join(merchant.split()).casefold()
    return merchant, normalized


async def _query_transactions(
    session: AsyncSession,
    *,
    filters: TransactionListFilters,
) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            build_transactions_query(
                filters=filters,
                include_limit_offset=False,
            )
        )
    ).mappings().all()
    serialized_rows = [serialize_transaction_row(row) for row in rows]
    await _attach_tags_to_serialized_transactions(
        session,
        serialized_rows=serialized_rows,
    )
    return serialized_rows


def _build_month_labels(start: date, end: date) -> tuple[str, ...]:
    labels: list[str] = []
    cursor = start.replace(day=1)
    last = end.replace(day=1)
    while cursor <= last:
        labels.append(cursor.strftime("%Y-%m"))
        cursor = cursor + relativedelta(months=1)
    return tuple(labels)


def _build_transactions_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    records: list[dict[str, Any]] = []
    for row in rows:
        transaction_date = date.fromisoformat(str(row["date"]))
        merchant, merchant_key = _normalize_merchant_key(
            row.get("effective_description") or row.get("description")
        )
        category_name = (row.get("category_name") or "").strip() or "Uncategorized"
        amount_cents = _amount_to_cents(row["amount"])
        records.append(
            {
                "transaction_id": int(row["id"]),
                "transaction_date": transaction_date,
                "merchant": merchant,
                "merchant_key": merchant_key,
                "account": row["account"],
                "category_name": category_name,
                "amount_cents": amount_cents,
                "magnitude_cents": abs(amount_cents),
                "effective_type": row["effective_type"],
                "tags": tuple(tag["name"] for tag in row.get("tags", [])),
                "month": transaction_date.strftime("%Y-%m"),
            }
        )

    if not records:
        return pd.DataFrame(
            columns=[
                "transaction_id",
                "transaction_date",
                "merchant",
                "merchant_key",
                "account",
                "category_name",
                "amount_cents",
                "magnitude_cents",
                "effective_type",
                "tags",
                "month",
            ]
        )
    return pd.DataFrame.from_records(records)


def _build_transaction_rows(frame: pd.DataFrame) -> tuple[ReportTransactionRow, ...]:
    if frame.empty:
        return ()

    rows: list[ReportTransactionRow] = []
    for record in frame.to_dict(orient="records"):
        rows.append(
            ReportTransactionRow(
                transaction_id=int(record["transaction_id"]),
                transaction_date=record["transaction_date"],
                merchant=str(record["merchant"]),
                merchant_key=str(record["merchant_key"]),
                account=str(record["account"]),
                category_name=str(record["category_name"]),
                amount_cents=int(record["amount_cents"]),
                magnitude_cents=int(record["magnitude_cents"]),
                effective_type=str(record["effective_type"]),
                tags=tuple(record["tags"]),
            )
        )
    return tuple(rows)


def _build_category_rows(
    frame: pd.DataFrame,
    *,
    total_amount_cents: int,
) -> tuple[CategoryAggregateRow, ...]:
    if frame.empty:
        return ()

    grouped = (
        frame.groupby("category_name", dropna=False)
        .agg(
            total_amount_cents=("magnitude_cents", "sum"),
            tx_count=("transaction_id", "count"),
        )
        .reset_index()
        .sort_values(by=["total_amount_cents", "category_name"], ascending=[False, True])
    )

    rows: list[CategoryAggregateRow] = []
    total_decimal = Decimal(total_amount_cents or 1)
    for record in grouped.to_dict(orient="records"):
        amount_cents = int(record["total_amount_cents"])
        rows.append(
            CategoryAggregateRow(
                category_name=str(record["category_name"]),
                total_amount_cents=amount_cents,
                tx_count=int(record["tx_count"]),
                percent_of_total=Decimal(amount_cents) / total_decimal if total_amount_cents else Decimal("0"),
            )
        )
    return tuple(rows)


def _build_monthly_rows(
    frame: pd.DataFrame,
    *,
    month_labels: tuple[str, ...],
) -> tuple[MonthlyAggregateRow, ...]:
    if not month_labels:
        return ()
    if frame.empty:
        return ()

    grouped = (
        frame.groupby(["month", "category_name"], dropna=False)
        .agg(total_amount_cents=("magnitude_cents", "sum"))
        .reset_index()
    )
    category_names = sorted(str(name) for name in frame["category_name"].dropna().unique().tolist())
    full_index = pd.MultiIndex.from_product(
        [month_labels, category_names],
        names=["month", "category_name"],
    )
    completed = (
        grouped.set_index(["month", "category_name"])
        .reindex(full_index, fill_value=0)
        .reset_index()
    )

    rows: list[MonthlyAggregateRow] = []
    for record in completed.to_dict(orient="records"):
        rows.append(
            MonthlyAggregateRow(
                month=str(record["month"]),
                category_name=str(record["category_name"]),
                total_amount_cents=int(record["total_amount_cents"]),
            )
        )
    return tuple(rows)


def _validate_aggregate_totals(
    *,
    total_amount_cents: int,
    category_rows: tuple[CategoryAggregateRow, ...],
    monthly_rows: tuple[MonthlyAggregateRow, ...],
) -> None:
    category_total = sum(row.total_amount_cents for row in category_rows)
    if abs(category_total - total_amount_cents) > 1:
        raise ReportGenerationError(
            "Category aggregates did not reconcile to the report total"
        )

    monthly_total = sum(row.total_amount_cents for row in monthly_rows)
    if abs(monthly_total - total_amount_cents) > 1:
        raise ReportGenerationError(
            "Monthly aggregates did not reconcile to the report total"
        )


async def build_report_data(
    session: AsyncSession,
    *,
    payload: ReportGenerateRequest,
) -> ReportDataBundle:
    normalized_request, transaction_filters = normalize_report_request(payload)
    rows = await _query_transactions(
        session,
        filters=transaction_filters,
    )
    frame = _build_transactions_frame(rows)
    transaction_rows = _build_transaction_rows(frame)
    total_amount_cents = int(frame["magnitude_cents"].sum()) if not frame.empty else 0
    month_labels = _build_month_labels(
        normalized_request.effective_start,
        normalized_request.effective_end,
    )
    category_rows = _build_category_rows(
        frame,
        total_amount_cents=total_amount_cents,
    )
    monthly_rows = _build_monthly_rows(
        frame,
        month_labels=month_labels,
    )
    _validate_aggregate_totals(
        total_amount_cents=total_amount_cents,
        category_rows=category_rows,
        monthly_rows=monthly_rows,
    )

    return ReportDataBundle(
        request=normalized_request,
        transactions=transaction_rows,
        metrics=ReportMetrics(
            total_amount_cents=total_amount_cents,
            transaction_count=len(transaction_rows),
            unique_merchant_count=len({row.merchant_key for row in transaction_rows}),
            generated_at=datetime.combine(
                normalized_request.effective_end,
                time(0, 0, tzinfo=UTC),
            ),
            mixed_signs=(
                any(row.amount_cents < 0 for row in transaction_rows)
                and any(row.amount_cents > 0 for row in transaction_rows)
            ),
        ),
        category_rows=category_rows,
        monthly_rows=monthly_rows,
        month_labels=month_labels,
    )


def to_report_error(exc: Exception) -> ReportValidationError | ReportGenerationError | Exception:
    if isinstance(
        exc,
        (
            ReportValidationError,
            ReportGenerationError,
        ),
    ):
        return exc
    if isinstance(
        exc,
        (
            InvalidAmountError,
            InvalidSortError,
            AmbiguousTaxonomyFilterError,
            InvalidCursorError,
            InvalidFlowError,
            InvalidTagMatchError,
        ),
    ):
        return ReportValidationError(str(exc))
    return exc
