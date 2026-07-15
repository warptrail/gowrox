import { useCallback, useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import styled from 'styled-components';
import {
  addTagsByNames,
  applyMerchantToMatchingTransactions,
  deleteTransactionTag,
  patchTransactionCategory,
  updateTransactionMetadataOverlay,
  updateTransactionDescriptionOverlay,
  updateTransactionMerchantLocationOverlay,
  updateTransactionNotesOverlay,
  deleteTransactionMerchantLocationOverlay,
  upsertTransactionDescriptionAlias,
} from '../api/transactions';
import { listTagCounts } from '../api/tags';
import { listTaxonomyGroups } from '../api/taxonomy';
import { TransactionsFilterBar } from '../components/transactions/TransactionsFilterBar';
import {
  tableSortingToApi,
  TransactionsTable,
} from '../components/transactions/TransactionsTable';
import { TransactionEditorPanel } from '../components/transactions/TransactionEditorPanel';
import { useToast } from '../components/common/ToastProvider';
import { useTransactionsData } from '../hooks/useTransactionsData';
import { usePrivacyMode } from '../privacy/PrivacyModeContext';
import { flattenTaxonomyCategories } from '../types/taxonomy';
import { isPrivateTagName } from '../utils/privacy';
import { runWithConcurrency } from '../utils/concurrency';
import { resolveCategoryInput } from '../utils/categories';
import {
  addTagsToCollection,
  normalizeTagName,
} from '../utils/transactions';

const Page = styled.section`
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  gap: 10px;
  height: 100%;
  min-height: 0;
  overflow: hidden;

  @media (max-width: 760px) {
    height: auto;
    min-height: 100%;
    overflow: visible;
  }
`;

const TransactionWorkspace = styled.section`
  display: grid;
  gap: 10px;
  grid-template-rows: ${({ $hasEditor, $editorCollapsed }) => {
    if (!$hasEditor) {
      return 'minmax(0, 1fr)';
    }
    if ($editorCollapsed) {
      return 'auto minmax(360px, 1fr)';
    }
    return 'auto minmax(360px, 1fr)';
  }};
  min-height: 0;
  height: 100%;
  overflow: hidden;

  & > * {
    min-width: 0;
    min-height: 0;
  }

  @media (max-height: 820px) and (min-width: 761px) {
    grid-template-rows: ${({ $hasEditor, $editorCollapsed }) => {
      if (!$hasEditor) {
        return 'minmax(0, 1fr)';
      }
      if ($editorCollapsed) {
        return 'auto minmax(320px, 1fr)';
      }
      return 'auto minmax(320px, 1fr)';
    }};
  }

  @media (max-width: 760px) {
    grid-template-rows: auto auto;
    min-height: auto;
    height: auto;
    overflow: visible;
  }
`;

const DEFAULT_DRAFT_FILTERS = {
  description_contains: '',
  notes_contains: '',
  account: '',
  start: '',
  end: '',
  flow: 'both',
  include_transfers: false,
  category_query: '',
  group_name: '',
  category_name: '',
  tag: '',
  tag_id: '',
  tag_ids: '',
  tag_match: 'any',
  magnitude_min: '',
  magnitude_max: '',
};

function draftToApiFilters(draft, resolvedCategoryId) {
  const mapped = {
    description_contains: draft.description_contains.trim() || undefined,
    notes_contains: draft.notes_contains.trim() || undefined,
    account: draft.account || undefined,
    start: draft.start || undefined,
    end: draft.end || undefined,
    flow: draft.flow || 'both',
    include_transfers: Boolean(draft.include_transfers),
    category_id: Number.isFinite(resolvedCategoryId) ? resolvedCategoryId : undefined,
    group_name: draft.group_name.trim() || undefined,
    category_name: draft.category_name.trim() || undefined,
    tag: draft.tag.trim() || undefined,
    tag_id: draft.tag_id.trim() || undefined,
    tag_ids: draft.tag_ids.trim() || undefined,
    tag_match: draft.tag_match || 'any',
    magnitude_min: draft.magnitude_min.trim() || undefined,
    magnitude_max: draft.magnitude_max.trim() || undefined,
  };

  if (mapped.category_id && mapped.group_name) {
    mapped.group_name = undefined;
  }

  return mapped;
}

function getErrorMessage(error) {
  if (!error) {
    return 'Unknown error';
  }
  if (typeof error === 'string') {
    return error;
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return 'Unknown error';
}

function buildEmptyBatchState() {
  return {
    label: '',
    total: 0,
    completed: 0,
    errors: [],
  };
}

export function TransactionsPage() {
  const { privacyModeEnabled } = usePrivacyMode();
  const toast = useToast();
  const queryClient = useQueryClient();

  const [draftFilters, setDraftFilters] = useState(DEFAULT_DRAFT_FILTERS);
  const [filters, setFilters] = useState(() => draftToApiFilters(DEFAULT_DRAFT_FILTERS));
  const [paging, setPaging] = useState({ limit: 100, offset: 0 });
  const [sorting, setSorting] = useState([{ id: 'date', desc: true }]);
  const [selectedIds, setSelectedIds] = useState(() => new Set());
  const [knownAccounts, setKnownAccounts] = useState([]);
  const [batchState, setBatchState] = useState(buildEmptyBatchState);
  const [isMutating, setIsMutating] = useState(false);
  const [isTagBrowserOpen, setIsTagBrowserOpen] = useState(false);
  const [tagBrowserSort, setTagBrowserSort] = useState('frequency');
  const [selectedTagBubbleIds, setSelectedTagBubbleIds] = useState([]);
  const [isEditorCollapsed, setIsEditorCollapsed] = useState(false);
  const [isCompactFilterExpanded, setIsCompactFilterExpanded] = useState(false);
  const [editorPresentation, setEditorPresentation] = useState('docked');

  const sortingApi = useMemo(() => tableSortingToApi(sorting), [sorting]);

  const { listQuery, countQuery, listQueryKey } = useTransactionsData({
    filters,
    paging,
    sorting: sortingApi,
  });

  const taxonomyQuery = useQuery({
    queryKey: ['taxonomy', 'groups'],
    queryFn: ({ signal }) => listTaxonomyGroups({ signal }),
    staleTime: 5 * 60 * 1000,
  });
  const tagCountsQuery = useQuery({
    queryKey: ['tags', 'counts', tagBrowserSort],
    queryFn: ({ signal }) =>
      listTagCounts({
        sortBy: tagBrowserSort === 'alphabetical' ? 'name' : 'count',
        sortDir: tagBrowserSort === 'alphabetical' ? 'asc' : 'desc',
        signal,
      }),
    enabled: isTagBrowserOpen,
    staleTime: 60 * 1000,
  });

  const transactions = listQuery.data || [];
  const totalCount = countQuery.data || 0;

  const taxonomyGroups = taxonomyQuery.data || [];
  const taxonomyCategories = useMemo(
    () => flattenTaxonomyCategories(taxonomyGroups),
    [taxonomyGroups],
  );
  const categoryById = useMemo(
    () =>
      new Map(
        taxonomyCategories.map((category) => [
          category.category_id,
          category,
        ]),
      ),
    [taxonomyCategories],
  );
  const tagBubbleItems = useMemo(
    () => {
      const rows = tagCountsQuery.data || [];
      if (!privacyModeEnabled) {
        return rows;
      }
      return rows.filter((tag) => !isPrivateTagName(tag.tag_name));
    },
    [privacyModeEnabled, tagCountsQuery.data],
  );

  useEffect(() => {
    if (transactions.length === 0) {
      return;
    }

    setKnownAccounts((prev) => {
      const next = new Set(prev);
      transactions.forEach((transaction) => {
        if (transaction.account) {
          next.add(transaction.account);
        }
      });
      return Array.from(next).sort((a, b) => a.localeCompare(b));
    });
  }, [transactions]);

  useEffect(() => {
    const idsOnPage = new Set(transactions.map((transaction) => transaction.id));
    setSelectedIds((prev) => {
      const next = new Set(Array.from(prev).filter((id) => idsOnPage.has(id)));
      return next.size === prev.size ? prev : next;
    });
  }, [transactions]);

  const selectedTransactions = useMemo(
    () => transactions.filter((transaction) => selectedIds.has(transaction.id)),
    [selectedIds, transactions],
  );
  const shouldShowEditor = selectedTransactions.length > 0;
  const shouldShowDockedEditor = shouldShowEditor && editorPresentation !== 'popped';
  const shouldCompactFilters = shouldShowDockedEditor && !isCompactFilterExpanded;

  useEffect(() => {
    if (selectedIds.size > 0) {
      setIsCompactFilterExpanded(false);
    }
  }, [selectedIds]);

  useEffect(() => {
    if (selectedIds.size === 0 && editorPresentation !== 'docked') {
      setEditorPresentation('docked');
    }
  }, [editorPresentation, selectedIds]);

  const replaceRowInCurrentPage = useCallback(
    (transactionId, nextRow) => {
      queryClient.setQueryData(listQueryKey, (existing) => {
        if (!Array.isArray(existing)) {
          return existing;
        }
        return existing.map((row) => (row.id === transactionId ? nextRow : row));
      });
    },
    [queryClient, listQueryKey],
  );

  const patchRowsInCurrentPage = useCallback(
    (ids, patchFn) => {
      const idSet = new Set(ids);
      queryClient.setQueryData(listQueryKey, (existing) => {
        if (!Array.isArray(existing)) {
          return existing;
        }
        return existing.map((row) => {
          if (!idSet.has(row.id)) {
            return row;
          }
          return patchFn(row);
        });
      });
    },
    [queryClient, listQueryKey],
  );

  const handleReceiptSaved = useCallback(
    async () => {
      await listQuery.refetch();
    },
    [listQuery],
  );

  const runBatchMutation = useCallback(
    async ({ label, ids, optimisticPatch, worker, onSuccessRow }) => {
      if (!Array.isArray(ids) || ids.length === 0) {
        return;
      }

      const snapshots = new Map();
      transactions.forEach((transaction) => {
        if (ids.includes(transaction.id)) {
          snapshots.set(transaction.id, transaction);
        }
      });

      if (optimisticPatch) {
        patchRowsInCurrentPage(ids, optimisticPatch);
      }

      setIsMutating(true);
      setBatchState({
        label,
        total: ids.length,
        completed: 0,
        errors: [],
      });

      const errors = [];
      let completed = 0;

      await runWithConcurrency(ids, 5, async (transactionId) => {
        try {
          const result = await worker(transactionId, snapshots.get(transactionId));
          if (onSuccessRow) {
            queryClient.setQueryData(listQueryKey, (existing) => {
              if (!Array.isArray(existing)) {
                return existing;
              }
              return existing.map((row) => {
                if (row.id !== transactionId) {
                  return row;
                }
                return onSuccessRow(row, result);
              });
            });
          }
        } catch (error) {
          errors.push({
            id: transactionId,
            message: getErrorMessage(error),
          });
          const previous = snapshots.get(transactionId);
          if (previous) {
            replaceRowInCurrentPage(transactionId, previous);
          }
        } finally {
          completed += 1;
          setBatchState((prev) => ({
            ...prev,
            completed,
          }));
        }
      });

      setIsMutating(false);
      setBatchState((prev) => ({
        ...prev,
        errors,
      }));

      if (errors.length > 0) {
        toast.error(`${label}: ${errors.length} failed of ${ids.length}`);
      } else {
        toast.success(`${label}: ${ids.length} updated`);
      }

      window.setTimeout(() => {
        setBatchState(buildEmptyBatchState());
      }, 3200);

      queryClient.invalidateQueries({
        queryKey: ['transactions', 'list'],
        refetchType: 'inactive',
      });
    },
    [
      patchRowsInCurrentPage,
      queryClient,
      listQueryKey,
      replaceRowInCurrentPage,
      toast,
      transactions,
    ],
  );

  const applyCustomDescription = useCallback(
    async (ids, rawCustomDescription) => {
      const normalized = rawCustomDescription.trim();
      const customDescription = normalized.length > 0 ? normalized : null;

      await runBatchMutation({
        label: 'Custom name',
        ids,
        optimisticPatch: (row) => ({
          ...row,
          custom_description: customDescription,
          effective_description: customDescription || row.description,
        }),
        worker: (transactionId) =>
          updateTransactionDescriptionOverlay(transactionId, customDescription),
      });
    },
    [runBatchMutation],
  );

  const applyDescriptionAlias = useCallback(
    async (originalDescription, rawCustomDescription) => {
      const customDescription = rawCustomDescription.trim();
      if (!originalDescription || !customDescription) {
        return;
      }

      setIsMutating(true);
      try {
        const alias = await upsertTransactionDescriptionAlias(
          originalDescription,
          customDescription,
        );
        patchRowsInCurrentPage([...(transactions || []).map((transaction) => transaction.id)], (row) => {
          if (row.description !== originalDescription) {
            return row;
          }
          return {
            ...row,
            effective_description: customDescription,
          };
        });
        queryClient.invalidateQueries({
          queryKey: ['transactions', 'list'],
        });
        toast.success(`Alias saved: ${alias.transaction_count || 0} matching transactions`);
      } catch (error) {
        toast.error(getErrorMessage(error));
      } finally {
        setIsMutating(false);
      }
    },
    [patchRowsInCurrentPage, queryClient, toast, transactions],
  );

  const applyCategory = useCallback(
    async (ids, categoryId) => {
      if (!categoryId) {
        return;
      }

      const category = categoryById.get(categoryId);

      await runBatchMutation({
        label: 'Category',
        ids,
        optimisticPatch: (row) => ({
          ...row,
          category_id: categoryId,
          category_name: category ? category.category_name : row.category_name,
          group_name: category ? category.group_name : row.group_name,
        }),
        worker: (transactionId) => patchTransactionCategory(transactionId, categoryId),
      });
    },
    [categoryById, runBatchMutation],
  );

  const addTags = useCallback(
    async (ids, names) => {
      await runBatchMutation({
        label: 'Add tags',
        ids,
        optimisticPatch: (row) => ({
          ...row,
          tags: addTagsToCollection(row.tags || [], names),
        }),
        worker: (transactionId) => addTagsByNames(transactionId, names),
        onSuccessRow: (row, result) => ({
          ...row,
          tags: result.tags || row.tags,
        }),
      });
    },
    [runBatchMutation],
  );

  const setTransactionMetadata = useCallback(
    async (ids, { monsterQuantity = null, label = 'Metadata' } = {}) => {
      await runBatchMutation({
        label,
        ids,
        optimisticPatch: (row) => ({
          ...row,
          tags: (row.tags || []).map((tag) => (
            normalizeTagName(tag.name) === 'monster'
              ? { ...tag, monster_quantity: monsterQuantity }
              : tag
          )),
        }),
        worker: (transactionId) => updateTransactionMetadataOverlay(transactionId, { monsterQuantity }),
        onSuccessRow: (row) => row,
      });
    },
    [runBatchMutation],
  );

  const setMerchantLocation = useCallback(
    async (ids, merchantLocation, applyOptions = {}) => {
      await runBatchMutation({
        label: 'Merchant/location',
        ids,
        optimisticPatch: (row) => ({
          ...row,
          ...merchantLocation,
        }),
        worker: (transactionId) =>
          updateTransactionMerchantLocationOverlay(transactionId, merchantLocation),
        onSuccessRow: (row, response) => ({
          ...row,
          ...response,
        }),
      });

      const shouldApplyMerchant =
        ids.length === 1
        && merchantLocation.merchant
        && (
          applyOptions.matchOriginalDescription
          || applyOptions.matchCustomDescription
        );
      if (!shouldApplyMerchant) {
        return null;
      }

      const result = await applyMerchantToMatchingTransactions(ids[0], {
        merchant: merchantLocation.merchant,
        matchOriginalDescription: applyOptions.matchOriginalDescription,
        matchCustomDescription: applyOptions.matchCustomDescription,
      });
      await listQuery.refetch();
      queryClient.invalidateQueries({
        queryKey: ['transactions', 'list'],
        refetchType: 'inactive',
      });
      return result;
    },
    [listQuery, queryClient, runBatchMutation],
  );

  const clearMerchantLocation = useCallback(
    async (ids) => {
      const emptyMerchantLocation = {
        merchant: null,
        is_online: false,
        location_name: null,
        location_address: null,
        location_city: null,
        location_state: null,
        location_zipcode: null,
        location_country: null,
        location_raw_coordinates: null,
        location_latitude: null,
        location_longitude: null,
      };

      await runBatchMutation({
        label: 'Clear merchant/location',
        ids,
        optimisticPatch: (row) => ({
          ...row,
          ...emptyMerchantLocation,
        }),
        worker: (transactionId) => deleteTransactionMerchantLocationOverlay(transactionId),
        onSuccessRow: (row) => row,
      });
    },
    [runBatchMutation],
  );

  const removeSingleTag = useCallback(
    async (transactionId, tag) => {
      await runBatchMutation({
        label: 'Remove tag',
        ids: [transactionId],
        optimisticPatch: (row) => ({
          ...row,
          tags: (row.tags || []).filter((existing) => existing.id !== tag.id),
        }),
        worker: async (id) => deleteTransactionTag(id, tag.id),
        onSuccessRow: (row, response) => ({
          ...row,
          tags: response.tags || row.tags,
        }),
      });
    },
    [runBatchMutation],
  );

  const setNotes = useCallback(
    async (ids, notes) => {
      await runBatchMutation({
        label: 'Notes',
        ids,
        optimisticPatch: (row) => ({
          ...row,
          notes,
          effective_notes: notes,
        }),
        worker: (transactionId) => updateTransactionNotesOverlay(transactionId, notes),
      });
    },
    [runBatchMutation],
  );

  const clearNotes = useCallback(
    async (ids) => {
      await runBatchMutation({
        label: 'Clear notes',
        ids,
        optimisticPatch: (row) => ({
          ...row,
          notes: null,
          effective_notes: null,
        }),
        worker: (transactionId) => updateTransactionNotesOverlay(transactionId, null),
      });
    },
    [runBatchMutation],
  );

  const toggleRowSelection = useCallback((transactionId) => {
    setEditorPresentation('docked');
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(transactionId)) {
        next.delete(transactionId);
      } else {
        next.add(transactionId);
      }
      return next;
    });
  }, []);

  const activateSingleRowSelection = useCallback((transactionId) => {
    setEditorPresentation('docked');
    setSelectedIds((prev) => {
      if (prev.size === 1 && prev.has(transactionId)) {
        return new Set();
      }
      return new Set([transactionId]);
    });
  }, []);

  const openRowEditor = useCallback((transactionId) => {
    setSelectedIds(new Set([transactionId]));
    setIsEditorCollapsed(false);
    setEditorPresentation('popped');
  }, []);

  const togglePageSelection = useCallback((transactionIds, nextSelected) => {
    setEditorPresentation('docked');
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (nextSelected) {
        transactionIds.forEach((id) => next.add(id));
      } else {
        transactionIds.forEach((id) => next.delete(id));
      }
      return next;
    });
  }, []);

  const handleFilterApply = useCallback(() => {
    const categoryQuery = draftFilters.category_query.trim();
    let resolvedCategoryId;
    if (categoryQuery) {
      const resolved = resolveCategoryInput(categoryQuery, taxonomyCategories);
      if (!resolved.categoryId) {
        toast.error(resolved.error || 'Invalid category filter.');
        return;
      }
      resolvedCategoryId = resolved.categoryId;
    }

    setFilters(draftToApiFilters(draftFilters, resolvedCategoryId));
    setPaging((prev) => ({ ...prev, offset: 0 }));
    setSelectedIds(new Set());
    setEditorPresentation('docked');
  }, [draftFilters, taxonomyCategories, toast]);

  const handleFilterReset = useCallback(() => {
    setDraftFilters(DEFAULT_DRAFT_FILTERS);
    setFilters(draftToApiFilters(DEFAULT_DRAFT_FILTERS));
    setPaging((prev) => ({ ...prev, offset: 0 }));
    setSelectedIds(new Set());
    setEditorPresentation('docked');
    setSelectedTagBubbleIds([]);
    setIsTagBrowserOpen(false);
  }, []);

  const applyBubbleTagFilters = useCallback((nextTagIds) => {
    const nextTagIdsText = nextTagIds.join(',');
    setDraftFilters((prev) => ({
      ...prev,
      tag_ids: nextTagIdsText,
    }));
    setFilters((prev) => ({
      ...prev,
      tag_ids: nextTagIdsText || undefined,
      tag_match: draftFilters.tag_match || 'any',
    }));
    setPaging((prev) => ({ ...prev, offset: 0 }));
  }, [draftFilters.tag_match]);

  const toggleTagBubble = useCallback((tagId) => {
    setSelectedTagBubbleIds((prev) => {
      const exists = prev.includes(tagId);
      const next = exists ? prev.filter((id) => id !== tagId) : [...prev, tagId];
      applyBubbleTagFilters(next);
      return next;
    });
  }, [applyBubbleTagFilters]);

  const clearTagBubbles = useCallback(() => {
    setSelectedTagBubbleIds([]);
    applyBubbleTagFilters([]);
  }, [applyBubbleTagFilters]);

  const handleDraftFiltersChange = useCallback((updater) => {
    setDraftFilters((prev) => {
      const next = typeof updater === 'function' ? updater(prev) : updater;
      return next;
    });
  }, []);

  useEffect(() => {
    if (selectedTagBubbleIds.length === 0) {
      return;
    }

    setFilters((prev) => ({
      ...prev,
      tag_match: draftFilters.tag_match || 'any',
      tag_ids: selectedTagBubbleIds.join(',') || undefined,
    }));
    setPaging((prev) => ({ ...prev, offset: 0 }));
  }, [draftFilters.tag_match, selectedTagBubbleIds]);

  return (
    <Page>
      <TransactionsFilterBar
        draftFilters={draftFilters}
        onDraftChange={handleDraftFiltersChange}
        onApply={handleFilterApply}
        onReset={handleFilterReset}
        accounts={knownAccounts}
        taxonomyGroups={taxonomyGroups}
        taxonomyCategories={taxonomyCategories}
        isLoading={listQuery.isLoading || countQuery.isLoading}
        isTagBrowserOpen={isTagBrowserOpen}
        onToggleTagBrowser={() => setIsTagBrowserOpen((prev) => !prev)}
        tagBrowserSort={tagBrowserSort}
        onChangeTagBrowserSort={setTagBrowserSort}
        tagBubbleItems={tagBubbleItems}
        selectedTagBubbleIds={selectedTagBubbleIds}
        onToggleTagBubble={toggleTagBubble}
        onClearTagBubbles={clearTagBubbles}
        isTagsLoading={tagCountsQuery.isLoading || tagCountsQuery.isFetching}
        tagsError={tagCountsQuery.error ? getErrorMessage(tagCountsQuery.error) : ''}
        compact={shouldCompactFilters}
        onExpandCompact={() => setIsCompactFilterExpanded(true)}
        onCollapseExpanded={shouldShowDockedEditor ? () => setIsCompactFilterExpanded(false) : undefined}
      />

      <TransactionWorkspace $hasEditor={shouldShowDockedEditor} $editorCollapsed={isEditorCollapsed}>
        {shouldShowDockedEditor ? (
          <TransactionEditorPanel
            selectedTransactions={selectedTransactions}
            taxonomyGroups={taxonomyGroups}
            batchState={batchState}
            isBusy={isMutating}
            onApplyCustomDescription={applyCustomDescription}
            onApplyDescriptionAlias={applyDescriptionAlias}
            onApplyCategory={applyCategory}
            onAddTags={addTags}
            onSetMetadata={setTransactionMetadata}
            onSetMerchantLocation={setMerchantLocation}
            onClearMerchantLocation={clearMerchantLocation}
            onRemoveSingleTag={removeSingleTag}
            onSetNotes={setNotes}
            onClearNotes={clearNotes}
            onReceiptSaved={handleReceiptSaved}
            onInvalidCategory={(message) => toast.error(message)}
            isCollapsed={isEditorCollapsed}
            onCollapse={() => setIsEditorCollapsed(true)}
            onExpand={() => {
              setEditorPresentation('docked');
              setIsEditorCollapsed(false);
            }}
            privacyModeEnabled={privacyModeEnabled}
          />
        ) : null}

        <TransactionsTable
          transactions={transactions}
          sorting={sorting}
          onSortingChange={(nextSorting) => {
            setSorting(nextSorting);
            setPaging((prev) => ({ ...prev, offset: 0 }));
            setSelectedIds(new Set());
          }}
          selectedIds={selectedIds}
          onToggleRow={toggleRowSelection}
          onTogglePage={togglePageSelection}
          onActivateSingleRow={activateSingleRowSelection}
          onOpenEditRow={openRowEditor}
          onClearSelection={() => setSelectedIds(new Set())}
          limit={paging.limit}
          offset={paging.offset}
          totalCount={totalCount}
          onLimitChange={(nextLimit) => {
            setPaging({ limit: nextLimit, offset: 0 });
            setSelectedIds(new Set());
          }}
          onPageChange={(nextOffset) => {
            setPaging((prev) => ({ ...prev, offset: nextOffset }));
            setSelectedIds(new Set());
          }}
          isLoading={listQuery.isLoading || listQuery.isFetching}
          isError={Boolean(listQuery.error)}
          errorMessage={getErrorMessage(listQuery.error)}
          compact={shouldShowDockedEditor}
          privacyModeEnabled={privacyModeEnabled}
        />
      </TransactionWorkspace>

      {shouldShowEditor && editorPresentation === 'popped' ? (
        <TransactionEditorPanel
          selectedTransactions={selectedTransactions}
          taxonomyGroups={taxonomyGroups}
          batchState={batchState}
          isBusy={isMutating}
          onApplyCustomDescription={applyCustomDescription}
          onApplyDescriptionAlias={applyDescriptionAlias}
          onApplyCategory={applyCategory}
          onAddTags={addTags}
          onSetMetadata={setTransactionMetadata}
          onSetMerchantLocation={setMerchantLocation}
          onClearMerchantLocation={clearMerchantLocation}
          onRemoveSingleTag={removeSingleTag}
          onSetNotes={setNotes}
          onClearNotes={clearNotes}
          onReceiptSaved={handleReceiptSaved}
          onInvalidCategory={(message) => toast.error(message)}
          poppedOutOnly
          onRequestClose={() => {
            setSelectedIds(new Set());
            setEditorPresentation('docked');
          }}
          privacyModeEnabled={privacyModeEnabled}
        />
      ) : null}
    </Page>
  );
}
