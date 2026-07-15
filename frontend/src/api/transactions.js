import { apiRequest } from './client';
import { normalizeTags, normalizeTransactionList } from '../types/transactions';

function firstDefined(...values) {
  return values.find((value) => value !== undefined && value !== null);
}

export function buildTransactionsParams({
  filters = {},
  limit,
  offset,
  sortBy,
  sortDir,
  splitsMode,
  splits_mode: splitsModeSnakeCase,
  includeBaseIfSplit,
  include_base_if_split: includeBaseIfSplitSnakeCase,
}) {
  const resolvedSplitsMode = firstDefined(
    splitsMode,
    splitsModeSnakeCase,
    filters.splits_mode,
    filters.splitsMode,
    'base_only',
  );
  const resolvedIncludeBaseIfSplit = firstDefined(
    includeBaseIfSplit,
    includeBaseIfSplitSnakeCase,
    filters.include_base_if_split,
    filters.includeBaseIfSplit,
  );
  const params = {
    limit,
    offset,
    sort_by: sortBy,
    sort_dir: sortDir,
    account: filters.account,
    start: filters.start,
    end: filters.end,
    flow: filters.flow,
    include_transfers: filters.include_transfers,
    description_contains: filters.description_contains,
    notes_contains: filters.notes_contains,
    category_id: filters.category_id,
    group_name: filters.group_name,
    category_name: filters.category_name,
    tag: filters.tag,
    tag_id: filters.tag_id,
    tag_ids: filters.tag_ids,
    tag_match: filters.tag_match,
    magnitude_min: filters.magnitude_min,
    magnitude_max: filters.magnitude_max,
    splits_mode: resolvedSplitsMode,
  };

  if (resolvedIncludeBaseIfSplit !== undefined) {
    params.include_base_if_split = resolvedIncludeBaseIfSplit;
  }

  return params;
}

function buildCountParams(filters, splitOptions = {}) {
  return {
    ...buildTransactionsParams({
      filters,
      limit: undefined,
      offset: undefined,
      sortBy: undefined,
      sortDir: undefined,
      ...splitOptions,
    }),
    include_ids: false,
  };
}

export async function listTransactions({
  filters,
  limit,
  offset,
  sortBy,
  sortDir,
  splitsMode,
  splits_mode,
  includeBaseIfSplit,
  include_base_if_split,
  signal,
}) {
  const payload = await apiRequest('/api/transactions', {
    params: buildTransactionsParams({
      filters,
      limit,
      offset,
      sortBy,
      sortDir,
      splitsMode,
      splits_mode,
      includeBaseIfSplit,
      include_base_if_split,
    }),
    signal,
  });
  return normalizeTransactionList(payload);
}

export async function countTransactions({
  filters,
  splitsMode,
  splits_mode,
  includeBaseIfSplit,
  include_base_if_split,
  signal,
}) {
  const payload = await apiRequest('/api/transactions/count', {
    params: buildCountParams(filters, {
      splitsMode,
      splits_mode,
      includeBaseIfSplit,
      include_base_if_split,
    }),
    signal,
  });
  return Number(payload?.count || 0);
}

export async function updateTransactionDescriptionOverlay(transactionId, customDescription) {
  return apiRequest(`/api/transactions/${transactionId}/description-overlay`, {
    method: 'PUT',
    body: {
      custom_description: customDescription,
    },
  });
}

export async function listTransactionDescriptionAliases({ signal } = {}) {
  return apiRequest('/api/transaction-description-aliases', { signal });
}

export async function upsertTransactionDescriptionAlias(originalDescription, customDescription) {
  return apiRequest('/api/transaction-description-aliases', {
    method: 'PUT',
    body: {
      original_description: originalDescription,
      custom_description: customDescription,
    },
  });
}

export async function deleteTransactionDescriptionAlias(originalDescription) {
  return apiRequest('/api/transaction-description-aliases', {
    method: 'DELETE',
    params: {
      original_description: originalDescription,
    },
  });
}

export async function updateTransactionNotesOverlay(transactionId, notes) {
  return apiRequest(`/api/transactions/${transactionId}/notes-overlay`, {
    method: 'PUT',
    body: {
      notes,
    },
  });
}

export async function updateTransactionMetadataOverlay(transactionId, { monsterQuantity = null } = {}) {
  return apiRequest(`/api/transactions/${transactionId}/metadata-overlay`, {
    method: 'PUT',
    body: {
      monster_quantity: monsterQuantity,
    },
  });
}

export async function updateTransactionMerchantLocationOverlay(transactionId, overlay) {
  return apiRequest(`/api/transactions/${transactionId}/merchant-location-overlay`, {
    method: 'PUT',
    body: overlay,
  });
}

export async function applyMerchantToMatchingTransactions(
  transactionId,
  {
    merchant,
    matchOriginalDescription = false,
    matchCustomDescription = false,
  },
) {
  return apiRequest(`/api/transactions/${transactionId}/merchant-location-overlay/apply-merchant`, {
    method: 'POST',
    body: {
      merchant,
      match_original_description: matchOriginalDescription,
      match_custom_description: matchCustomDescription,
    },
  });
}

export async function deleteTransactionMerchantLocationOverlay(transactionId) {
  return apiRequest(`/api/transactions/${transactionId}/merchant-location-overlay`, {
    method: 'DELETE',
  });
}

export async function getTransactionReceipt(transactionId, { signal } = {}) {
  return apiRequest(`/api/transactions/${transactionId}/receipt`, { signal });
}

export async function upsertTransactionReceipt(transactionId, receipt) {
  return apiRequest(`/api/transactions/${transactionId}/receipt`, {
    method: 'PUT',
    body: {
      receipt,
    },
  });
}

export async function deleteTransactionReceipt(transactionId) {
  return apiRequest(`/api/transactions/${transactionId}/receipt`, {
    method: 'DELETE',
  });
}

export async function patchTransactionCategory(transactionId, categoryId) {
  return apiRequest(`/api/transactions/${transactionId}/category`, {
    method: 'PATCH',
    body: {
      category_id: categoryId,
    },
  });
}

export async function addTagsByNames(transactionId, names, { monsterQuantity = null } = {}) {
  const payload = await apiRequest(`/api/transactions/${transactionId}/tags/by-names`, {
    method: 'POST',
    body: {
      names,
      monster_quantity: monsterQuantity,
    },
  });

  return {
    ...payload,
    tags: normalizeTags(payload?.tags),
  };
}

export async function replaceTransactionTags(transactionId, tagNames, { monsterQuantity = null } = {}) {
  const payload = await apiRequest(`/api/transactions/${transactionId}/tags`, {
    method: 'PUT',
    body: {
      tag_names: tagNames,
      create_missing: true,
      monster_quantity: monsterQuantity,
    },
  });

  return {
    ...payload,
    tags: normalizeTags(payload?.tags),
  };
}

export async function deleteTransactionTag(transactionId, tagId) {
  const payload = await apiRequest(`/api/transactions/${transactionId}/tags/${tagId}`, {
    method: 'DELETE',
  });

  return {
    ...payload,
    tags: normalizeTags(payload?.tags),
  };
}

export async function getTransactionSplits(transactionId, { signal } = {}) {
  return apiRequest(`/api/transactions/${transactionId}/splits`, { signal });
}

export async function replaceTransactionSplits(transactionId, { items, status = 'draft' }) {
  return apiRequest(`/api/transactions/${transactionId}/splits`, {
    method: 'POST',
    body: {
      items,
      status,
    },
  });
}

export async function updateTransactionSplitItem(transactionId, splitId, fields) {
  return apiRequest(`/api/transactions/${transactionId}/splits/items/${splitId}`, {
    method: 'PATCH',
    body: fields,
  });
}

export async function deleteTransactionSplitItem(transactionId, splitId) {
  return apiRequest(`/api/transactions/${transactionId}/splits/items/${splitId}`, {
    method: 'DELETE',
  });
}

export async function finalizeTransactionSplits(transactionId) {
  return apiRequest(`/api/transactions/${transactionId}/splits/finalize`, {
    method: 'POST',
  });
}

export async function unsplitTransaction(transactionId) {
  return apiRequest(`/api/transactions/${transactionId}/splits/unsplit`, {
    method: 'POST',
  });
}

export async function resetTransactionSplit(transactionId) {
  return apiRequest(`/api/transactions/${transactionId}/splits/reset`, {
    method: 'POST',
  });
}

export async function updateTransactionSplitCategory(transactionId, splitId, categoryId) {
  return apiRequest(`/api/transactions/${transactionId}/splits/items/${splitId}/category`, {
    method: 'PATCH',
    body: {
      category_id: categoryId,
    },
  });
}

export async function replaceTransactionSplitTags(transactionId, splitId, tagNames) {
  return apiRequest(`/api/transactions/${transactionId}/splits/items/${splitId}/tags`, {
    method: 'PUT',
    body: {
      tag_names: tagNames,
      create_missing: true,
    },
  });
}

export async function updateTransactionSplitNote(transactionId, splitId, note) {
  return apiRequest(`/api/transactions/${transactionId}/splits/items/${splitId}/note`, {
    method: 'PUT',
    body: {
      note,
    },
  });
}
