import { useQuery } from '@tanstack/react-query';
import {
  getCashflowByCategory,
  getCashflowByCategoryTimeseries,
  getCashflowByGroup,
  getCashflowByTag,
  getCashflowSummary,
} from '../../api/analytics';
import { countTransactions, listTransactions } from '../../api/transactions';
import {
  buildSpotlightReportModel,
  moneyToCents,
  SPOTLIGHT_REPORT_ROW_LIMIT,
  SPOTLIGHT_REPORT_SCOPE,
} from './spotlightReportModel';

const QUERY_KEY = ['spotlight', 'guided-household-close', SPOTLIGHT_REPORT_SCOPE.from, SPOTLIGHT_REPORT_SCOPE.to];

function absoluteOutflowCents(value) {
  return Math.abs(Math.min(0, moneyToCents(value)));
}

function sumRollup(rows, valueField) {
  return (rows || []).reduce((sum, row) => sum + absoluteOutflowCents(row?.[valueField]), 0);
}

function sumCounts(rows) {
  return (rows || []).reduce((sum, row) => sum + Number(row?.transaction_count || 0), 0);
}

function buildAnalyticsChecks(model, analytics) {
  const checks = [
    {
      id: 'summary-outflow',
      label: 'Cashflow summary outflow',
      expectedCents: model.totals.outflowCents,
      actualCents: absoluteOutflowCents(analytics.summary?.outflow_total),
    },
    {
      id: 'group-outflow',
      label: 'Group rollup outflow',
      expectedCents: model.totals.outflowCents,
      actualCents: sumRollup(analytics.groups, 'outflow_total'),
    },
    {
      id: 'category-outflow',
      label: 'Category rollup outflow',
      expectedCents: model.totals.outflowCents,
      actualCents: sumRollup(analytics.categories, 'outflow_total'),
    },
    {
      id: 'timeseries-outflow',
      label: 'Monthly category rollup outflow',
      expectedCents: model.totals.outflowCents,
      actualCents: sumRollup(analytics.categoryTimeseries, 'outflow_total'),
    },
    {
      id: 'summary-effective-lines',
      label: 'Cashflow summary effective lines',
      expectedCount: model.totals.effectiveLineCount,
      actualCount: Number(analytics.summary?.transaction_count || 0),
    },
    {
      id: 'group-effective-lines',
      label: 'Group rollup effective lines',
      expectedCount: model.totals.effectiveLineCount,
      actualCount: sumCounts(analytics.groups),
    },
  ];

  return checks.map((check) => ({
    ...check,
    matches: check.expectedCents !== undefined
      ? check.expectedCents === check.actualCents
      : check.expectedCount === check.actualCount,
  }));
}

async function fetchSpotlightReport({ signal }) {
  const filters = {
    start: SPOTLIGHT_REPORT_SCOPE.from,
    end: SPOTLIGHT_REPORT_SCOPE.to,
    flow: 'both',
    include_transfers: true,
    splits_mode: 'effective',
    include_base_if_split: false,
  };
  const analyticsInput = {
    start: SPOTLIGHT_REPORT_SCOPE.from,
    end: SPOTLIGHT_REPORT_SCOPE.to,
    includeTransfers: false,
    flow: 'both',
    signal,
  };

  const [
    responseCount,
    rows,
    summary,
    groups,
    categories,
    categoryTimeseries,
    tags,
  ] = await Promise.all([
    countTransactions({ filters, signal }),
    listTransactions({
      filters,
      limit: SPOTLIGHT_REPORT_ROW_LIMIT,
      offset: 0,
      sortBy: 'date',
      sortDir: 'desc',
      signal,
    }),
    getCashflowSummary(analyticsInput),
    getCashflowByGroup(analyticsInput),
    getCashflowByCategory(analyticsInput),
    getCashflowByCategoryTimeseries({ ...analyticsInput, bucket: 'month' }),
    getCashflowByTag(analyticsInput),
  ]);

  const generatedAt = new Date();
  const model = buildSpotlightReportModel({
    rows,
    generatedAt,
    responseCount,
    rowLimit: SPOTLIGHT_REPORT_ROW_LIMIT,
    sourceTotals: {
      inflowCents: moneyToCents(summary?.inflow_total),
      outflowCents: absoluteOutflowCents(summary?.outflow_total),
      netCents: moneyToCents(summary?.net_cashflow),
      effectiveLineCount: Number(summary?.transaction_count || 0),
    },
  });
  const analytics = { summary, groups, categories, categoryTimeseries, tags };
  const analyticsChecks = buildAnalyticsChecks(model, analytics);
  const analyticsMatch = analyticsChecks.every((check) => check.matches);

  return {
    ...model,
    transactionRows: rows,
    analytics,
    reconciliation: {
      ...model.reconciliation,
      analyticsChecks,
      analyticsMatch,
      isValid: Boolean(model.reconciliation?.matches ?? true) && analyticsMatch,
    },
    publication: {
      ...model.publication,
      blocked: Boolean(model.publication?.blocked) || !analyticsMatch,
      reasons: [
        ...(model.publication?.reasons || []),
        ...(!analyticsMatch ? ['Server aggregates and supporting ledger rows do not reconcile.'] : []),
      ],
    },
    claims: analyticsMatch ? model.claims : [],
  };
}

export function useSpotlightReportModel({ enabled = true } = {}) {
  const query = useQuery({
    queryKey: QUERY_KEY,
    queryFn: fetchSpotlightReport,
    enabled,
    staleTime: 30_000,
    refetchOnWindowFocus: false,
  });

  return {
    reportModel: query.data || null,
    isLoading: query.isLoading,
    isFetching: query.isFetching,
    isError: query.isError,
    error: query.error || null,
    refetch: query.refetch,
    queryKey: QUERY_KEY,
  };
}
