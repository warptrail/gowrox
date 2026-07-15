import { useEffect, useMemo, useRef, useState } from 'react';
import { flexRender, getCoreRowModel, useReactTable } from '@tanstack/react-table';
import styled from 'styled-components';
import { formatAmount } from '../../utils/transactions';
import {
  getPrivacyCategoryText,
  getPrivacyDisplayDescription,
} from '../../utils/privacy';

const Wrap = styled.section`
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.lg};
  background: rgba(16, 20, 29, 0.72);
  display: grid;
  grid-template-rows: auto 1fr auto;
  min-height: 0;
  min-width: 0;
  height: 100%;
  overflow: hidden;
`;

const Header = styled.div`
  padding: ${({ $compact }) => ($compact ? '6px 10px' : '10px 12px')};
  border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft};
  font-size: ${({ $compact }) => ($compact ? '11px' : '12px')};
  color: ${({ theme }) => theme.colors.textMuted};
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex-wrap: wrap;

  & > span {
    min-width: 0;
  }
`;

const HeaderRight = styled.div`
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  min-width: 0;
  flex: 1 1 auto;
  flex-wrap: wrap;
`;

const ControlGroup = styled.label`
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const TableWrap = styled.div`
  min-height: 0;
  min-width: 0;
  overflow-y: auto;
  overflow-x: auto;
`;

const ContextMenu = styled.div`
  position: fixed;
  z-index: 40;
  min-width: 176px;
  max-width: min(280px, calc(100vw - 24px));
  padding: 5px;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.sm};
  background: ${({ theme }) => theme.colors.backgroundPanel};
  box-shadow:
    0 18px 48px rgba(0, 0, 0, 0.5),
    0 0 0 1px rgba(255, 255, 255, 0.035);
`;

const ContextMenuButton = styled.button`
  appearance: none;
  width: 100%;
  border: 0;
  border-radius: ${({ theme }) => theme.radius.sm};
  background: transparent;
  color: ${({ theme }) => theme.colors.textPrimary};
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: flex-start;
  padding: 8px 9px;
  font-size: 12px;
  font-weight: 800;
  line-height: 1.2;
  text-align: left;

  &:hover,
  &:focus-visible {
    outline: none;
    background: ${({ theme }) => theme.colors.accentMuted};
    color: #eaffff;
  }
`;

const StyledTable = styled.table`
  width: max-content;
  min-width: 100%;
  border-collapse: collapse;
  font-size: ${({ $compact }) => ($compact ? '11px' : '12px')};

  th,
  td {
    border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft};
    padding: ${({ $compact }) => ($compact ? '4px 7px' : '7px 8px')};
    vertical-align: middle;
    white-space: nowrap;
  }

  tbody td {
    border-bottom-color: color-mix(in srgb, ${({ theme }) => theme.colors.borderSoft} 84%, var(--row-accent, transparent));
  }

  tbody td:first-child {
    border-left: 3px solid var(--row-accent, transparent);
    box-shadow: inset 8px 0 12px -12px var(--row-accent, transparent);
  }

  th {
    position: sticky;
    top: 0;
    z-index: 1;
    background: ${({ theme }) => theme.colors.backgroundPanel};
    text-align: left;
    color: ${({ theme }) => theme.colors.textMuted};
    font-size: ${({ $compact }) => ($compact ? '10px' : '11px')};
    text-transform: uppercase;
    letter-spacing: 0.35px;
  }

  tbody tr {
    transition:
      background-color 120ms ease,
      box-shadow 120ms ease;
  }

  tbody tr:nth-child(even) {
    ${({ $disableZebra }) => ($disableZebra ? '' : 'background: rgba(148, 163, 184, 0.025);')}
  }
`;

const TableRow = styled.tr`
  cursor: pointer;
  --row-accent: ${({ $accent }) => $accent || 'transparent'};

  && {
    background:
      ${({ $selected, $rowBackground }) => {
        if ($selected && $rowBackground) {
          return `linear-gradient(90deg, rgba(125, 211, 252, 0.34), ${$rowBackground})`;
        }
        if ($selected) {
          return 'rgba(125, 211, 252, 0.13)';
        }
        return $rowBackground || undefined;
      }};
  }

  &&:hover {
    background: linear-gradient(
      90deg,
      rgba(34, 197, 94, 0.2),
      rgba(45, 212, 191, 0.145)
    );
    box-shadow:
      inset 0 0 0 1px rgba(52, 211, 153, 0.18),
      inset 0 0 18px rgba(34, 197, 94, 0.08);
  }
`;

const SortButton = styled.button`
  border: none;
  background: transparent;
  color: inherit;
  font-size: 11px;
  cursor: pointer;
  padding: 0;
  display: inline-flex;
  gap: 5px;
  align-items: center;
`;

const Description = styled.span`
  display: inline-block;
  max-width: ${({ $maxWidth }) => $maxWidth || 'clamp(220px, 34vw, 420px)'};
  overflow: hidden;
  text-overflow: ellipsis;
`;

const DescriptionStack = styled.span`
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
`;

const SplitBadge = styled.span`
  border: 1px solid ${({ $child }) => ($child ? 'rgba(52, 211, 153, 0.46)' : 'rgba(125, 211, 252, 0.42)')};
  border-radius: 999px;
  color: ${({ $child }) => ($child ? '#bbf7d0' : '#7dd3fc')};
  background: ${({ $child }) => ($child ? 'rgba(6, 78, 59, 0.22)' : 'rgba(14, 116, 144, 0.18)')};
  padding: 1px 5px;
  font-size: 9px;
  font-weight: 900;
  letter-spacing: 0.02em;
  text-transform: uppercase;
`;

const Amount = styled.span`
  color: ${({ $amount, theme }) =>
    $amount >= 0 ? theme.colors.positive : theme.colors.negative};
  font-weight: 700;
`;

const Category = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
`;

const Footer = styled.div`
  padding: ${({ $compact }) => ($compact ? '6px 10px' : '10px 12px')};
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  border-top: 1px solid ${({ theme }) => theme.colors.borderSoft};
  font-size: ${({ $compact }) => ($compact ? '11px' : '12px')};
`;

const Pager = styled.div`
  display: flex;
  align-items: center;
  gap: 8px;
`;

const Button = styled.button`
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.backgroundElevated};
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: ${({ $compact }) => ($compact ? '4px 7px' : '6px 9px')};
  cursor: pointer;
  font-size: ${({ $compact }) => ($compact ? '11px' : '12px')};
  line-height: 1.2;
  white-space: nowrap;

  &:disabled {
    opacity: 0.5;
    cursor: default;
  }
`;

const PageSize = styled.select`
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.backgroundElevated};
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: ${({ $compact }) => ($compact ? '4px 7px' : '6px 8px')};
  font-size: ${({ $compact }) => ($compact ? '11px' : '12px')};
`;

const ModeSelect = styled(PageSize)`
  max-width: 136px;
`;

const EmptyState = styled.div`
  padding: 26px;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 13px;
`;

const SORT_COLUMN_MAP = {
  date: 'date',
  description: 'description',
  amount: 'amount',
  category: 'category_name',
};

const SORTABLE_COLUMNS = new Set(['date', 'description', 'amount', 'category']);

const ROW_COLOR_MODES = [
  { value: 'none', label: 'None' },
  { value: 'category', label: 'Category' },
  { value: 'merchant', label: 'Merchant' },
  { value: 'amount', label: 'Amount' },
];

function merchantColorKey(transaction, privacyModeEnabled) {
  if (!privacyModeEnabled) {
    return String(transaction.merchant || '').trim()
      || getPrivacyDisplayDescription(transaction, privacyModeEnabled);
  }
  return getPrivacyDisplayDescription(transaction, privacyModeEnabled);
}

const CORE_ROW_COLORS = [
  '125, 211, 252',
  '45, 212, 191',
  '52, 211, 153',
  '163, 230, 53',
  '250, 204, 21',
  '251, 146, 60',
  '248, 113, 113',
  '244, 114, 182',
  '217, 70, 239',
  '168, 85, 247',
  '129, 140, 248',
  '96, 165, 250',
];

function hashString(value) {
  const text = String(value || '').trim().toLowerCase();
  let hash = 0;
  for (let index = 0; index < text.length; index += 1) {
    hash = ((hash << 5) - hash + text.charCodeAt(index)) | 0;
  }
  return Math.abs(hash);
}

function categoricalAccent(value) {
  const normalized = String(value || '').trim();
  if (!normalized) {
    return 'transparent';
  }
  return `rgba(${CORE_ROW_COLORS[hashString(normalized) % CORE_ROW_COLORS.length]}, 0.42)`;
}

function amountAccent(amount, maxMagnitude) {
  const numericAmount = Number(amount || 0);
  if (!Number.isFinite(numericAmount) || numericAmount === 0 || maxMagnitude <= 0) {
    return 'transparent';
  }
  const intensity = Math.min(1, Math.abs(numericAmount) / maxMagnitude);
  const alpha = 0.18 + intensity * 0.46;
  return numericAmount >= 0
    ? `rgba(34, 197, 94, ${alpha.toFixed(3)})`
    : `rgba(248, 113, 113, ${alpha.toFixed(3)})`;
}

function nextSortingForColumn(currentSorting, columnId) {
  const current = currentSorting[0];
  if (!current || current.id !== columnId) {
    return [{ id: columnId, desc: true }];
  }

  if (current.desc) {
    return [{ id: columnId, desc: false }];
  }

  return [{ id: 'date', desc: true }];
}

function sortIndicator(sortState, columnId) {
  if (!sortState || sortState.id !== columnId) {
    return '·';
  }
  return sortState.desc ? '▼' : '▲';
}

export function TransactionsTable({
  transactions,
  sorting,
  onSortingChange,
  selectedIds,
  onToggleRow,
  onTogglePage,
  onActivateSingleRow,
  onOpenEditRow = onActivateSingleRow,
  onClearSelection = () => {},
  limit,
  offset,
  totalCount,
  onLimitChange,
  onPageChange,
  isLoading,
  isError,
  errorMessage,
  compact = false,
  privacyModeEnabled = false,
  colorModes = ROW_COLOR_MODES,
  defaultColorMode = 'none',
  fullRowColorModes = [],
  getCustomRowAccent,
  getCustomRowBackground,
  accountColumnHeader = 'Account',
  renderAccountCell,
  getAccountColumnValue,
  descriptionMaxWidth,
  hideRowsControl = false,
  hidePagination = false,
}) {
  const sortState = sorting[0];
  const tableWrapRef = useRef(null);
  const contextMenuRef = useRef(null);
  const [rowColorMode, setRowColorMode] = useState(defaultColorMode);
  const [contextMenu, setContextMenu] = useState(null);

  useEffect(() => {
    if (!tableWrapRef.current) {
      return;
    }
    tableWrapRef.current.scrollTo({
      top: 0,
      left: tableWrapRef.current.scrollLeft,
      behavior: 'auto',
    });
  }, [offset]);

  useEffect(() => {
    if (!contextMenu) {
      return undefined;
    }

    const closeMenu = () => setContextMenu(null);
    const handlePointerDown = (event) => {
      if (contextMenuRef.current?.contains(event.target)) {
        return;
      }
      closeMenu();
    };
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        closeMenu();
      }
    };

    window.addEventListener('pointerdown', handlePointerDown);
    window.addEventListener('keydown', handleKeyDown);
    window.addEventListener('scroll', closeMenu, true);
    window.addEventListener('resize', closeMenu);

    return () => {
      window.removeEventListener('pointerdown', handlePointerDown);
      window.removeEventListener('keydown', handleKeyDown);
      window.removeEventListener('scroll', closeMenu, true);
      window.removeEventListener('resize', closeMenu);
    };
  }, [contextMenu]);

  const openRowMenu = (event, transaction) => {
    event.preventDefault();
    event.stopPropagation();

    setContextMenu({
      x: Math.max(12, Math.min(event.clientX, window.innerWidth - 188)),
      y: Math.max(12, Math.min(event.clientY, window.innerHeight - 52)),
      transaction,
    });
  };

  const editContextMenuTransaction = () => {
    if (!contextMenu?.transaction) {
      return;
    }
    onOpenEditRow(contextMenu.transaction.id);
    setContextMenu(null);
  };

  const columns = useMemo(
    () => [
      {
        id: 'select',
        header: ({ table }) => {
          const rows = table.getRowModel().rows;
          const rowIds = Array.from(new Set(rows.map((row) => row.original.id)));
          const hasRows = rowIds.length > 0;
          const allSelected = hasRows && rowIds.every((id) => selectedIds.has(id));

          return (
            <input
              type="checkbox"
              checked={allSelected}
              onChange={() => onTogglePage(rowIds, !allSelected)}
              disabled={!hasRows}
              aria-label="Select all rows on page"
            />
          );
        },
        cell: ({ row }) => (
          <input
            type="checkbox"
            checked={selectedIds.has(row.original.id)}
            onClick={(event) => event.stopPropagation()}
            onChange={() => onToggleRow(row.original.id)}
            aria-label={`Select transaction ${row.original.id}`}
          />
        ),
        size: 40,
      },
      {
        id: 'date',
        accessorFn: (row) => row.date,
        header: 'Date',
        cell: ({ row }) => row.original.date,
      },
      {
        id: 'description',
        accessorFn: (row) => getPrivacyDisplayDescription(row, privacyModeEnabled),
        header: 'Description',
        cell: ({ row }) => {
          const description = getPrivacyDisplayDescription(row.original, privacyModeEnabled);
          return (
            <DescriptionStack>
              {row.original.effective_type === 'split' ? (
                <SplitBadge $child>split {row.original.split_idx || ''}</SplitBadge>
              ) : row.original.has_final_splits ? (
                <SplitBadge>split</SplitBadge>
              ) : null}
              <Description title={description} $maxWidth={descriptionMaxWidth}>
                {description}
              </Description>
            </DescriptionStack>
          );
        },
      },
      {
        id: 'amount',
        accessorFn: (row) => row.amount,
        header: 'Amount',
        cell: ({ row }) => <Amount $amount={row.original.amount}>{formatAmount(row.original.amount)}</Amount>,
      },
      {
        id: 'category',
        accessorFn: (row) => getPrivacyCategoryText(row, privacyModeEnabled),
        header: 'Category',
        cell: ({ row }) => (
          <Category>{getPrivacyCategoryText(row.original, privacyModeEnabled)}</Category>
        ),
      },
      {
        id: 'account',
        accessorFn: (row) => (getAccountColumnValue ? getAccountColumnValue(row) : row.account),
        header: accountColumnHeader,
        cell: ({ row }) => (renderAccountCell ? renderAccountCell(row.original) : row.original.account),
      },
    ],
    [
      accountColumnHeader,
      descriptionMaxWidth,
      getAccountColumnValue,
      onTogglePage,
      onToggleRow,
      privacyModeEnabled,
      renderAccountCell,
      selectedIds,
    ],
  );

  const table = useReactTable({
    data: transactions,
    columns,
    state: {
      sorting,
    },
    getCoreRowModel: getCoreRowModel(),
    manualSorting: true,
    getRowId: (row) => String(row.row_key || row.id),
  });

  const start = totalCount === 0 ? 0 : offset + 1;
  const end = totalCount === 0 ? 0 : Math.min(offset + limit, totalCount);
  const canGoPrev = offset > 0;
  const canGoNext = offset + limit < totalCount;
  const visibleRows = table.getRowModel().rows;
  const maxVisibleMagnitude = useMemo(
    () => visibleRows.reduce(
      (maxMagnitude, row) => Math.max(maxMagnitude, Math.abs(Number(row.original.amount || 0))),
      0,
    ),
    [visibleRows],
  );

  const getRowAccent = (transaction) => {
    const customAccent = getCustomRowAccent?.(transaction, rowColorMode);
    if (customAccent) {
      return customAccent;
    }
    if (rowColorMode === 'category') {
      return categoricalAccent(getPrivacyCategoryText(transaction, privacyModeEnabled));
    }
    if (rowColorMode === 'merchant') {
      return categoricalAccent(merchantColorKey(transaction, privacyModeEnabled));
    }
    if (rowColorMode === 'amount') {
      return amountAccent(transaction.amount, maxVisibleMagnitude);
    }
    return 'transparent';
  };
  const isFullRowColorMode = fullRowColorModes.includes(rowColorMode);
  const getRowBackground = (transaction) => {
    if (!isFullRowColorMode) {
      return undefined;
    }
    return getCustomRowBackground?.(transaction, rowColorMode);
  };

  return (
    <Wrap>
      <Header $compact={compact}>
        <span>
          Showing {start}-{end} of {totalCount}
        </span>
        <HeaderRight>
          <ControlGroup>
            <span>Color</span>
            <ModeSelect
              $compact={compact}
              value={rowColorMode}
              onChange={(event) => setRowColorMode(event.target.value)}
              aria-label="Row color mode"
            >
              {colorModes.map((mode) => (
                <option key={mode.value} value={mode.value}>
                  {mode.label}
                </option>
              ))}
            </ModeSelect>
          </ControlGroup>
          <span>Selected {selectedIds.size}</span>
          {selectedIds.size > 0 ? (
            <Button type="button" $compact={compact} onClick={onClearSelection}>
              Select none
            </Button>
          ) : null}
          {isLoading ? <span>Loading…</span> : null}
        </HeaderRight>
      </Header>

      <TableWrap ref={tableWrapRef}>
        {isError ? <EmptyState>{errorMessage || 'Failed to load transactions.'}</EmptyState> : null}

        {!isError && transactions.length === 0 ? <EmptyState>No transactions for current filters.</EmptyState> : null}

        {!isError && transactions.length > 0 ? (
          <StyledTable $compact={compact} $disableZebra={isFullRowColorMode}>
            <thead>
              {table.getHeaderGroups().map((headerGroup) => (
                <tr key={headerGroup.id}>
                  {headerGroup.headers.map((header) => {
                    const columnId = header.column.id;
                    const isSortable = SORTABLE_COLUMNS.has(columnId);
                    return (
                      <th key={header.id}>
                        {header.isPlaceholder ? null : isSortable ? (
                          <SortButton
                            type="button"
                            onClick={() => onSortingChange(nextSortingForColumn(sorting, columnId))}
                          >
                            {flexRender(header.column.columnDef.header, header.getContext())}
                            <span>{sortIndicator(sortState, columnId)}</span>
                          </SortButton>
                        ) : (
                          flexRender(header.column.columnDef.header, header.getContext())
                        )}
                      </th>
                    );
                  })}
                </tr>
              ))}
            </thead>
            <tbody>
              {visibleRows.map((row) => (
                <TableRow
                  key={row.id}
                  $selected={selectedIds.has(row.original.id)}
                  $accent={getRowAccent(row.original)}
                  $rowBackground={getRowBackground(row.original)}
                  onClick={() => onActivateSingleRow(row.original.id)}
                  onContextMenu={(event) => openRowMenu(event, row.original)}
                >
                  {row.getVisibleCells().map((cell) => (
                    <td key={cell.id}>{flexRender(cell.column.columnDef.cell, cell.getContext())}</td>
                  ))}
                </TableRow>
              ))}
            </tbody>
          </StyledTable>
        ) : null}
      </TableWrap>

      {contextMenu ? (
        <ContextMenu
          ref={contextMenuRef}
          role="menu"
          style={{ left: contextMenu.x, top: contextMenu.y }}
        >
          <ContextMenuButton
            type="button"
            role="menuitem"
            onClick={editContextMenuTransaction}
          >
            Edit transaction
          </ContextMenuButton>
        </ContextMenu>
      ) : null}

      {hidePagination && hideRowsControl ? null : (
        <Footer $compact={compact}>
          {hidePagination ? <span /> : (
            <Pager>
              <Button
                type="button"
                $compact={compact}
                disabled={!canGoPrev || isLoading}
                onClick={() => onPageChange(Math.max(0, offset - limit))}
              >
                Prev
              </Button>
              <Button
                type="button"
                $compact={compact}
                disabled={!canGoNext || isLoading}
                onClick={() => onPageChange(offset + limit)}
              >
                Next
              </Button>
            </Pager>
          )}

          {hideRowsControl ? null : (
            <Pager>
              <span>Rows</span>
              <PageSize
                $compact={compact}
                value={String(limit)}
                onChange={(event) => onLimitChange(Number(event.target.value))}
              >
                <option value="50">50</option>
                <option value="100">100</option>
                <option value="200">200</option>
              </PageSize>
            </Pager>
          )}
        </Footer>
      )}
    </Wrap>
  );
}

export function tableSortingToApi(sorting) {
  const active = sorting[0] || { id: 'date', desc: true };
  return {
    sortBy: SORT_COLUMN_MAP[active.id] || 'date',
    sortDir: active.desc ? 'desc' : 'asc',
  };
}
