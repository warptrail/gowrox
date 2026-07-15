import { apiRequest } from './client';
import { countTransactions, listTransactions } from './transactions';
import {
  getCategorizationRowKey,
  partitionCategorizationRows,
  prepareCategorizationRows,
} from '../utils/categorization';

export const UNCATEGORIZED_QUEUE_PAGE_SIZE = 1000;

export async function listUncategorizedQueue({ categoryId, signal }) {
  const filters = {
    category_id: categoryId,
    include_transfers: true,
    flow: 'both',
  };
  const total = await countTransactions({
    filters,
    splitsMode: 'splits_only',
    includeBaseIfSplit: false,
    signal,
  });

  const rows = [];
  for (let offset = 0; offset < total; offset += UNCATEGORIZED_QUEUE_PAGE_SIZE) {
    const page = await listTransactions({
      filters,
      limit: UNCATEGORIZED_QUEUE_PAGE_SIZE,
      offset,
      sortBy: 'description',
      sortDir: 'desc',
      splitsMode: 'splits_only',
      includeBaseIfSplit: false,
      signal,
    });
    rows.push(...page);
    if (page.length < UNCATEGORIZED_QUEUE_PAGE_SIZE) {
      break;
    }
  }

  const preparedRows = prepareCategorizationRows(rows);
  return {
    rows: preparedRows,
    total: preparedRows.length,
    reportedTotal: total,
  };
}

export async function bulkAssignBaseTransactions(categoryId, transactionIds) {
  return apiRequest('/api/transactions/categories/bulk-assign', {
    method: 'POST',
    body: {
      category_id: categoryId,
      transaction_ids: transactionIds,
    },
  });
}

export async function bulkAssignSplitCategories(parentTransactionId, items) {
  return apiRequest(`/api/transactions/${parentTransactionId}/splits/categories`, {
    method: 'PATCH',
    body: { items },
  });
}

function errorMessage(error) {
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return String(error || 'Unknown request failure');
}

export async function assignCategorizationRows(
  rows,
  categoryId,
  {
    assignBase = bulkAssignBaseTransactions,
    assignSplits = bulkAssignSplitCategories,
  } = {},
) {
  const { baseRows, splitRowsByParent } = partitionCategorizationRows(rows);
  const successfulKeys = new Set();
  const failures = [];
  const requests = [];

  if (baseRows.length > 0) {
    requests.push((async () => {
      const transactionIds = Array.from(new Set(baseRows.map((row) => Number(row.id))));
      try {
        const result = await assignBase(categoryId, transactionIds);
        const missingIds = new Set(
          (result?.missing_transaction_ids || []).map((id) => Number(id)),
        );
        baseRows.forEach((row) => {
          if (missingIds.has(Number(row.id))) {
            failures.push({
              key: getCategorizationRowKey(row),
              scope: `transaction ${row.id}`,
              message: 'The transaction was not found by the bulk assignment endpoint.',
            });
            return;
          }
          successfulKeys.add(getCategorizationRowKey(row));
        });
      } catch (error) {
        const message = errorMessage(error);
        baseRows.forEach((row) => failures.push({
          key: getCategorizationRowKey(row),
          scope: `transaction ${row.id}`,
          message,
        }));
      }
    })());
  }

  splitRowsByParent.forEach((splitRows, parentId) => {
    requests.push((async () => {
      const items = splitRows.map((row) => ({
        split_id: Number(row.split_id),
        category_id: categoryId,
      }));
      try {
        const result = await assignSplits(parentId, items);
        const returnedIds = Array.isArray(result?.data)
          ? new Set(result.data.map((item) => Number(item.split_id)))
          : null;
        splitRows.forEach((row) => {
          if (returnedIds && !returnedIds.has(Number(row.split_id))) {
            failures.push({
              key: getCategorizationRowKey(row),
              scope: `transaction ${parentId}, split ${row.split_id}`,
              message: 'The split line was not included in the assignment response.',
            });
            return;
          }
          successfulKeys.add(getCategorizationRowKey(row));
        });
      } catch (error) {
        const message = errorMessage(error);
        splitRows.forEach((row) => failures.push({
          key: getCategorizationRowKey(row),
          scope: `transaction ${parentId}, split ${row.split_id}`,
          message,
        }));
      }
    })());
  });

  await Promise.all(requests);

  return {
    successfulKeys,
    failures,
    requestCount: requests.length,
    baseCount: baseRows.length,
    splitCount: Array.from(splitRowsByParent.values())
      .reduce((sum, splitRows) => sum + splitRows.length, 0),
  };
}
