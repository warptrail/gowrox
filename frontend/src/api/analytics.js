import { apiRequest } from './client';

function cashflowParams({ start, end, includeTransfers = false, flow = 'both' }) {
  return {
    start_date: start,
    end_date: end,
    include_transfers: includeTransfers,
    flow,
  };
}

export function getCashflowSummary({ start, end, includeTransfers = false, flow = 'both', signal }) {
  return apiRequest('/api/analytics/cashflow/summary', {
    params: cashflowParams({ start, end, includeTransfers, flow }),
    signal,
  });
}

export function getCashflowByGroup({ start, end, includeTransfers = false, flow = 'both', signal }) {
  return apiRequest('/api/analytics/cashflow/by-group', {
    params: cashflowParams({ start, end, includeTransfers, flow }),
    signal,
  });
}

export function getCashflowByCategory({ start, end, includeTransfers = false, flow = 'both', signal }) {
  return apiRequest('/api/analytics/cashflow/by-category', {
    params: cashflowParams({ start, end, includeTransfers, flow }),
    signal,
  });
}

export function getCashflowByCategoryTimeseries({
  start,
  end,
  includeTransfers = false,
  flow = 'both',
  bucket = 'month',
  signal,
}) {
  return apiRequest('/api/analytics/cashflow/by-category/timeseries', {
    params: {
      ...cashflowParams({ start, end, includeTransfers, flow }),
      bucket,
    },
    signal,
  });
}

export function getCashflowByTag({ start, end, includeTransfers = false, flow = 'both', signal }) {
  return apiRequest('/api/analytics/cashflow/by-tag', {
    params: cashflowParams({ start, end, includeTransfers, flow }),
    signal,
  });
}
