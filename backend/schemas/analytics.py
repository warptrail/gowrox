from __future__ import annotations

from datetime import date
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class TaxonomyCountOut(BaseModel):
    group: str
    category: Optional[str]
    tags: Optional[List[str]]  # reserved for future use (no DB yet)
    start: date
    end: date
    count: int


class CountsByCategoryRow(BaseModel):
    category_id: int | None
    category_name: str
    group_id: int | None
    group_name: str | None
    transaction_count: int


class SplitParentsSummaryOut(BaseModel):
    split_transaction_count: int
    parent_transaction_ids: list[int]


class TransferPairTxnOut(BaseModel):
    id: int
    date: date
    amount: float
    account: str
    description: str
    effective_description: str
    category_id: int | None = None
    category_name: str | None = None
    group_id: int | None = None
    group_name: str | None = None


class TransferPairMatchOut(BaseModel):
    anchor_txn: TransferPairTxnOut
    candidate_txn: TransferPairTxnOut
    date_diff_days: int
    abs_amount: str
    applied: bool
    skipped_reason: str | None = None


class TransferPairsApplyOut(BaseModel):
    category_id: int
    from_account: str
    to_account: str
    window_days: int
    amount_tolerance: str
    require_opposite_sign: bool
    dry_run: bool
    matches: list[TransferPairMatchOut]
    unmatched_anchor_txns: list[TransferPairTxnOut]
    unmatched_candidate_txns: list[TransferPairTxnOut]
    applied_count: int
    skipped_count: int


class TransferPairsApplyIn(BaseModel):
    category_id: int = Field(..., ge=1)
    from_account: str = "checking"
    to_account: str = "credit"
    start_date: date | None = None
    end_date: date | None = None
    window_days: int = Field(default=2, ge=0, le=7)
    amount_tolerance: str = "0.00"
    require_opposite_sign: bool = True
    dry_run: bool = True
    only_if_uncategorized: bool = True
    allow_overwrite: bool = False


class TagCountRowOut(BaseModel):
    tag_id: int
    tag_name: str
    transaction_count: int


class MostTaggedTransactionRowOut(BaseModel):
    transaction_id: int
    date: date
    effective_description: str
    amount: float
    tag_count: int
    category_id: int | None
    category_name: str | None
    group_id: int | None
    group_name: str | None


class TagAmountSummaryRowOut(BaseModel):
    category_id: int | None
    category_name: str | None
    tag_id: int
    tag_name: str
    transaction_count: int
    total_amount: float
    avg_amount: float


class TagTimeseriesRowOut(BaseModel):
    bucket: str
    tag_id: int
    tag_name: str
    transaction_count: int
    total_amount: float
    avg_amount: float


class TagTopTransactionRowOut(BaseModel):
    transaction_id: int
    date: date
    effective_description: str
    amount: float
    category_id: int | None
    category_name: str | None
    tag_id: int
    tag_name: str


class TagCooccurrenceRowOut(BaseModel):
    other_tag_id: int
    other_tag_name: str
    cooccurrence_count: int


class TagVelocityOut(BaseModel):
    tag_id: int
    tag_name: str
    transaction_count: int
    active_day_count: int
    active_month_count: int
    first_date: date | None
    last_date: date | None
    transactions_per_week: float
    active_days_per_month: float
    avg_gap_days: float
    min_gap_days: float | None
    max_gap_days: float | None


class TagOverviewOut(BaseModel):
    tag_id: int
    tag_name: str
    transaction_count: int
    active_day_count: int
    active_month_count: int
    first_date: date | None
    last_date: date | None
    total_amount: float
    avg_amount: float
    inflow_total: float
    outflow_total: float
    net_total: float
    transactions_per_week: float
    active_days_per_month: float


class NetWorthSnapshotAccountRowOut(BaseModel):
    id: int
    name: str
    type: str
    account_class: Literal["asset", "liability"] = Field(alias="class")
    balance: str

    model_config = ConfigDict(populate_by_name=True)


class NetWorthSnapshotOut(BaseModel):
    as_of: date
    asset_total: str
    liability_total: str
    net_worth: str
    accounts: list[NetWorthSnapshotAccountRowOut]


class NetWorthTimeseriesRowOut(BaseModel):
    bucket: str
    as_of: date
    asset_total: str
    liability_total: str
    net_worth: str


class CashflowSummaryOut(BaseModel):
    start_date: date | None
    end_date: date | None
    flow: Literal["both", "inflow", "outflow"]
    include_transfers: bool
    transaction_count: int
    inflow_total: str
    outflow_total: str
    net_cashflow: str


class CashflowByCategoryRowOut(BaseModel):
    category_id: int | None
    category_name: str | None
    group_id: int | None
    group_name: str | None
    transaction_count: int
    inflow_total: str
    outflow_total: str
    net_cashflow: str


class CashflowByTagRowOut(BaseModel):
    tag_id: int
    tag_name: str
    transaction_count: int
    inflow_total: str
    outflow_total: str
    net_cashflow: str


class CashflowByGroupRowOut(BaseModel):
    group_id: int | None
    group_name: str | None
    transaction_count: int
    inflow_total: str
    outflow_total: str
    net_cashflow: str
    inflow_share: str
    outflow_share: str


class CashflowByCategoryTimeseriesRowOut(BaseModel):
    bucket: str
    period_start: date
    period_end: date
    group_id: int | None
    group_name: str | None
    category_id: int | None
    category_name: str | None
    transaction_count: int
    inflow_total: str
    outflow_total: str
    net_cashflow: str
    inflow_share_of_bucket: str
    outflow_share_of_bucket: str


class CashflowTagCategoryMatrixRowOut(BaseModel):
    group_id: int | None
    group_name: str | None
    category_id: int | None
    category_name: str | None
    tag_id: int
    tag_name: str
    transaction_count: int
    inflow_total: str
    outflow_total: str
    net_cashflow: str


class TagCategoryShiftRowOut(BaseModel):
    group_id: int | None
    group_name: str | None
    category_id: int | None
    category_name: str | None
    tag_id: int
    tag_name: str
    baseline_transaction_count: int
    comparison_transaction_count: int
    baseline_net_cashflow: str
    comparison_net_cashflow: str
    net_cashflow_delta: str
    baseline_share_of_abs_net: str
    comparison_share_of_abs_net: str
    share_of_abs_net_delta: str


class TagCategoryVolatilityRowOut(BaseModel):
    group_id: int | None
    group_name: str | None
    category_id: int | None
    category_name: str | None
    tag_id: int
    tag_name: str
    bucket_count: int
    active_bucket_count: int
    transaction_count_total: int
    mean_net_cashflow: str
    stddev_net_cashflow: str
    coeff_var_abs: str | None
    min_bucket_net_cashflow: str
    max_bucket_net_cashflow: str


class MonthlyCloseExecutiveSummaryOut(BaseModel):
    year: int
    month: int
    period_start: date
    period_end: date
    money_in: str
    money_out: str
    net_cashflow: str
    transaction_count: int
    prior_month_money_in: str
    prior_month_money_out: str
    prior_month_net_cashflow: str
    same_month_last_year_money_in: str
    same_month_last_year_money_out: str
    same_month_last_year_net_cashflow: str
    money_out_delta_vs_prior_month: str
    money_out_delta_vs_same_month_last_year: str
    net_cashflow_delta_vs_prior_month: str
    net_cashflow_delta_vs_same_month_last_year: str


class MonthlyCloseCategoryVarianceRowOut(BaseModel):
    group_id: int | None
    group_name: str | None
    category_id: int | None
    category_name: str | None
    current_spend: str
    comparison_spend: str
    spend_delta: str
    spend_delta_pct: str | None
    current_transaction_count: int
    comparison_transaction_count: int


class MonthlyCloseCategoryVarianceOut(BaseModel):
    year: int
    month: int
    period_start: date
    period_end: date
    mom_comparison_start: date
    mom_comparison_end: date
    yoy_comparison_start: date
    yoy_comparison_end: date
    mom_variance: list[MonthlyCloseCategoryVarianceRowOut]
    yoy_variance: list[MonthlyCloseCategoryVarianceRowOut]


class MonthlyCloseCategoryMoverRowOut(BaseModel):
    group_id: int | None
    group_name: str | None
    category_id: int | None
    category_name: str | None
    current_spend: str
    prior_spend: str
    spend_delta: str
    spend_delta_pct: str | None
    current_transaction_count: int
    prior_transaction_count: int


class MonthlyCloseTagMoverRowOut(BaseModel):
    tag_id: int
    tag_name: str
    current_spend: str
    prior_spend: str
    spend_delta: str
    spend_delta_pct: str | None
    current_transaction_count: int
    prior_transaction_count: int


class MonthlyCloseLargestMoversOut(BaseModel):
    year: int
    month: int
    period_start: date
    period_end: date
    prior_period_start: date
    prior_period_end: date
    category_movers: list[MonthlyCloseCategoryMoverRowOut]
    tag_movers: list[MonthlyCloseTagMoverRowOut]
