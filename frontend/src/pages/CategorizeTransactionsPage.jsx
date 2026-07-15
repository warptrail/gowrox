import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import styled, { css } from 'styled-components';
import {
  assignCategorizationRows,
  listUncategorizedQueue,
} from '../api/categorization';
import { listTaxonomyGroups } from '../api/taxonomy';
import { useToast } from '../components/common/ToastProvider';
import {
  filterCategorizationRows,
  getCategorizationRowKey,
  groupCategorizationRows,
  summarizeCategorizationSelection,
} from '../utils/categorization';
import { formatAmount } from '../utils/transactions';

const RECENT_CATEGORIES_KEY = 'gowrox.categorization.recent-category-ids';
const LARGE_ASSIGNMENT_THRESHOLD = 100;

const Page = styled.section`
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 9px;
  overflow-y: auto;
  outline: none;

  @media (max-width: 760px) {
    height: calc(100vh - 24px);
    min-height: 0;
    overflow-y: auto;
  }
`;

const ProgressHeader = styled.header`
  display: grid;
  grid-template-columns: minmax(210px, auto) minmax(220px, 1fr) auto;
  gap: 14px;
  align-items: center;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.lg};
  background: rgba(16, 20, 29, 0.78);
  padding: 10px 12px;

  h1 {
    margin: 0;
    color: ${({ theme }) => theme.colors.textPrimary};
    font-size: 15px;
    line-height: 1.2;
  }

  p {
    margin: 3px 0 0;
    color: ${({ theme }) => theme.colors.textMuted};
    font-size: 10px;
  }

  @media (max-width: 720px) {
    grid-template-columns: 1fr auto;

    & > :nth-child(2) {
      grid-column: 1 / -1;
      grid-row: 2;
    }
  }
`;

const ProgressTrack = styled.div`
  height: 5px;
  overflow: hidden;
  border-radius: 99px;
  background: ${({ theme }) => theme.colors.borderSoft};
  margin-top: 6px;

  span {
    display: block;
    height: 100%;
    width: ${({ $percent }) => `${$percent}%`};
    background: ${({ theme }) => theme.colors.accent};
    transition: width 180ms ease;
  }
`;

const ProgressStats = styled.div`
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 12px;
  font-size: 10px;
  color: ${({ theme }) => theme.colors.textMuted};
  white-space: nowrap;

  strong {
    display: block;
    color: ${({ theme }) => theme.colors.textPrimary};
    font-size: 15px;
    text-align: right;
  }
`;

const Toolbar = styled.div`
  display: grid;
  grid-template-columns: minmax(220px, 1fr) minmax(130px, 190px) minmax(120px, 160px);
  gap: 8px;
  align-items: end;
  padding: 8px;
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.md};
  background: rgba(16, 20, 29, 0.68);

  & > :last-child {
    grid-column: 1 / -1;
    justify-content: flex-start;
  }

  @media (max-width: 1080px) {
    grid-template-columns: minmax(200px, 1fr) 150px 140px;

    & > :last-child {
      grid-column: 1 / -1;
      justify-content: flex-start;
    }
  }

  @media (max-width: 620px) {
    grid-template-columns: 1fr 1fr;

    & > :first-child,
    & > :last-child {
      grid-column: 1 / -1;
    }
  }
`;

const Field = styled.label`
  display: grid;
  gap: 4px;
  min-width: 0;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 9px;
  letter-spacing: 0.05em;
  text-transform: uppercase;

  input,
  select {
    width: 100%;
    min-width: 0;
    border: 1px solid ${({ theme }) => theme.colors.border};
    border-radius: ${({ theme }) => theme.radius.sm};
    background: ${({ theme }) => theme.colors.backgroundElevated};
    color: ${({ theme }) => theme.colors.textPrimary};
    padding: 7px 8px;
    font-size: 11px;
    outline: none;

    &:focus {
      border-color: ${({ theme }) => theme.colors.accent};
      box-shadow: 0 0 0 2px rgba(45, 212, 191, 0.12);
    }
  }
`;

const ToolbarActions = styled.div`
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
  flex-wrap: wrap;
`;

const Button = styled.button`
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.sm};
  background: ${({ $primary, theme }) => ($primary ? theme.colors.accent : theme.colors.backgroundElevated)};
  color: ${({ $primary, theme }) => ($primary ? '#03231e' : theme.colors.textPrimary)};
  padding: 6px 8px;
  font-size: 10px;
  font-weight: 800;
  line-height: 1.2;
  cursor: pointer;

  &:hover:not(:disabled),
  &:focus-visible {
    outline: none;
    border-color: ${({ theme }) => theme.colors.accent};
    filter: brightness(1.08);
  }

  &:disabled {
    opacity: 0.45;
    cursor: default;
  }
`;

const ToggleLabel = styled.label`
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 10px;
  white-space: nowrap;

  input {
    accent-color: ${({ theme }) => theme.colors.accent};
  }
`;

const Workspace = styled.div`
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(290px, 340px);
  gap: 9px;
  min-height: 0;
  overflow: hidden;

  @media (max-width: 1060px) {
    grid-template-columns: minmax(0, 1fr) 290px;
  }

  @media (max-width: 900px) {
    grid-template-columns: 1fr;
    overflow: visible;
  }
`;

const QueueSurface = styled.section`
  min-height: 0;
  min-width: 0;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  overflow: hidden;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.lg};
  background: rgba(11, 14, 20, 0.82);

  @media (max-width: 900px) {
    min-height: 520px;
    height: min(68vh, 720px);
  }
`;

const QueueHeader = styled.div`
  min-height: 34px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  padding: 6px 9px;
  border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft};
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 10px;

  strong {
    color: ${({ theme }) => theme.colors.textPrimary};
  }
`;

const QueueList = styled.div`
  min-height: 0;
  overflow: auto;
  scrollbar-color: ${({ theme }) => `${theme.colors.border} transparent`};
`;

const LoadMore = styled.div`
  display: flex;
  justify-content: center;
  padding: 9px;
  border-top: 1px solid ${({ theme }) => theme.colors.borderSoft};
`;

const Cluster = styled.section`
  border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft};

  ${({ $grouped, theme }) => $grouped && css`
    border-left: 2px solid ${theme.colors.border};
  `}
`;

const ClusterHeader = styled.div`
  position: sticky;
  top: 0;
  z-index: 2;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 4px 8px 4px 34px;
  background: rgba(20, 26, 37, 0.96);
  border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft};
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 9px;

  span {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
`;

const SelectionRow = styled.div`
  display: grid;
  grid-template-columns: 24px minmax(180px, 1fr) 78px 86px minmax(64px, 90px);
  gap: 8px;
  align-items: center;
  min-width: 0;
  padding: 5px 8px;
  border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft};
  background: ${({ $selected, $active }) => {
    if ($selected && $active) return 'linear-gradient(90deg, rgba(45, 212, 191, 0.23), rgba(125, 211, 252, 0.13))';
    if ($selected) return 'rgba(125, 211, 252, 0.11)';
    if ($active) return 'rgba(45, 212, 191, 0.07)';
    return 'transparent';
  }};
  box-shadow: ${({ $active }) => ($active ? 'inset 3px 0 0 #2dd4bf' : 'none')};
  cursor: pointer;
  outline: none;

  &:hover {
    background: ${({ $selected }) => ($selected ? 'rgba(125, 211, 252, 0.16)' : 'rgba(45, 212, 191, 0.07)')};
  }

  &:focus-visible {
    box-shadow: inset 3px 0 0 #2dd4bf, inset 0 0 0 1px rgba(45, 212, 191, 0.32);
  }

  input[type='checkbox'] {
    accent-color: ${({ theme }) => theme.colors.accent};
    cursor: pointer;
  }

  @media (max-width: 620px) {
    min-width: 0;
    grid-template-columns: 22px minmax(0, 1fr) auto;
    grid-template-areas:
      'check description amount'
      'check date account';
    gap: 4px 7px;
    padding: 7px;

    & > :nth-child(1) { grid-area: check; }
    & > :nth-child(2) { grid-area: description; }
    & > :nth-child(3) { grid-area: date; }
    & > :nth-child(4) { grid-area: amount; }
    & > :nth-child(5) { grid-area: account; }
  }
`;

const DescriptionCell = styled.div`
  min-width: 0;
`;

const PrimaryDescription = styled.div`
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: ${({ theme }) => theme.colors.textPrimary};
  font-size: 11px;
  font-weight: 750;
`;

const RowDetails = styled.div`
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
  margin-top: 2px;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 8px;

  span {
    white-space: nowrap;
  }

  .ledger-description {
    overflow: hidden;
    text-overflow: ellipsis;
  }
`;

const Badge = styled.span`
  display: inline-flex;
  align-items: center;
  border: 1px solid ${({ $split, theme }) => ($split ? 'rgba(52, 211, 153, 0.42)' : theme.colors.borderSoft)};
  border-radius: 99px;
  padding: 1px 4px;
  color: ${({ $split, theme }) => ($split ? '#bbf7d0' : theme.colors.textMuted)};
  background: ${({ $split }) => ($split ? 'rgba(6, 78, 59, 0.18)' : 'rgba(27, 36, 51, 0.62)')};
`;

const DateCell = styled.div`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 9px;
  white-space: nowrap;
`;

const AmountCell = styled.div`
  color: ${({ $amount, theme }) => ($amount >= 0 ? theme.colors.positive : theme.colors.negative)};
  font-size: 11px;
  font-weight: 800;
  text-align: right;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
`;

const AccountCell = styled.div`
  overflow: hidden;
  text-overflow: ellipsis;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 9px;
  white-space: nowrap;
`;

const StatePanel = styled.div`
  display: grid;
  place-items: center;
  min-height: 210px;
  padding: 24px;
  color: ${({ theme }) => theme.colors.textMuted};
  text-align: center;
  font-size: 11px;

  strong {
    display: block;
    color: ${({ theme }) => theme.colors.textPrimary};
    font-size: 13px;
    margin-bottom: 6px;
  }

  p {
    max-width: 460px;
    margin: 0 0 10px;
    line-height: 1.5;
  }
`;

const Skeleton = styled.div`
  height: 34px;
  margin: 6px 8px;
  border-radius: ${({ theme }) => theme.radius.sm};
  background: linear-gradient(90deg, rgba(27, 36, 51, 0.7), rgba(39, 50, 68, 0.9), rgba(27, 36, 51, 0.7));
  background-size: 200% 100%;
`;

const AssignmentPanel = styled.aside`
  min-height: 0;
  overflow: auto;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.lg};
  background: rgba(16, 20, 29, 0.84);
  padding: 10px;
  scrollbar-color: ${({ theme }) => `${theme.colors.border} transparent`};

  @media (max-width: 900px) {
    height: min(720px, 78vh);
    overflow: auto;
  }
`;

const PanelHeading = styled.div`
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 9px;

  h2 {
    margin: 0;
    font-size: 12px;
  }

  span {
    color: ${({ theme }) => theme.colors.textMuted};
    font-size: 9px;
  }
`;

const SelectionSummary = styled.dl`
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 5px;
  margin: 0 0 9px;

  div {
    min-width: 0;
    padding: 6px;
    border: 1px solid ${({ theme }) => theme.colors.borderSoft};
    border-radius: ${({ theme }) => theme.radius.sm};
    background: rgba(9, 11, 16, 0.38);
  }

  dt {
    color: ${({ theme }) => theme.colors.textMuted};
    font-size: 8px;
    text-transform: uppercase;
  }

  dd {
    margin: 3px 0 0;
    color: ${({ theme }) => theme.colors.textPrimary};
    font-size: 11px;
    font-variant-numeric: tabular-nums;
  }
`;

const RecentRow = styled.div`
  display: flex;
  gap: 5px;
  overflow-x: auto;
  padding-bottom: 4px;
  margin-bottom: 7px;
`;

const CategoryGroups = styled.div`
  display: grid;
  gap: 7px;
  margin-top: 8px;
`;

const CategoryGroup = styled.section`
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.sm};
  overflow: hidden;

  & > h3 {
    margin: 0;
    padding: 5px 7px;
    background: rgba(20, 26, 37, 0.78);
    color: ${({ theme }) => theme.colors.textMuted};
    font-size: 9px;
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }
`;

const CategoryButton = styled.button`
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  border: 0;
  border-top: 1px solid ${({ theme }) => theme.colors.borderSoft};
  background: ${({ $active, theme }) => ($active ? theme.colors.accentMuted : 'transparent')};
  color: ${({ $active, theme }) => ($active ? theme.colors.textPrimary : theme.colors.textMuted)};
  padding: 6px 7px;
  font-size: 10px;
  text-align: left;
  cursor: pointer;

  &:hover,
  &:focus-visible {
    outline: none;
    color: ${({ theme }) => theme.colors.textPrimary};
    background: ${({ theme }) => theme.colors.accentMuted};
  }
`;

const AssignmentFooter = styled.div`
  position: sticky;
  bottom: -10px;
  z-index: 3;
  display: grid;
  gap: 6px;
  margin: 10px -10px -10px;
  padding: 9px 10px 10px;
  border-top: 1px solid ${({ theme }) => theme.colors.border};
  background: rgba(16, 20, 29, 0.98);

  ${Button} {
    min-height: 34px;
  }
`;

const Notice = styled.div`
  border: 1px solid ${({ $status, theme }) => {
    if ($status === 'error') return 'rgba(249, 115, 115, 0.52)';
    if ($status === 'success') return 'rgba(34, 197, 94, 0.48)';
    return theme.colors.border;
  }};
  border-radius: ${({ theme }) => theme.radius.sm};
  padding: 7px;
  color: ${({ theme }) => theme.colors.textMuted};
  background: rgba(9, 11, 16, 0.62);
  font-size: 9px;
  line-height: 1.45;

  strong {
    color: ${({ theme }) => theme.colors.textPrimary};
  }

  ul {
    margin: 5px 0 0;
    padding-left: 16px;
  }
`;

const ShortcutDetails = styled.details`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 9px;

  summary {
    cursor: pointer;
  }

  div {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 4px 10px;
    margin-top: 6px;
  }

  kbd {
    color: ${({ theme }) => theme.colors.textPrimary};
  }
`;

const FocusWorkspace = styled.section`
  width: min(100%, 760px);
  margin: 0 auto;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.lg};
  background: rgba(16, 20, 29, 0.84);
  overflow: hidden;
`;

const FocusTransaction = styled.div`
  display: grid;
  gap: 8px;
  padding: 11px 12px 10px;
`;

const FocusTopline = styled.div`
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 9px;
  text-transform: uppercase;
  letter-spacing: 0.05em;
`;

const FocusNavigation = styled.div`
  display: flex;
  align-items: center;
  gap: 5px;
`;

const FocusMain = styled.div`
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 16px;
  align-items: center;

  h2 {
    margin: 0;
    color: ${({ theme }) => theme.colors.textPrimary};
    font-size: clamp(15px, 2vw, 19px);
    line-height: 1.2;
    overflow-wrap: anywhere;
  }

  @media (max-width: 560px) {
    grid-template-columns: 1fr;
    gap: 6px;
  }
`;

const FocusAmount = styled.div`
  color: ${({ $amount, theme }) => ($amount >= 0 ? theme.colors.positive : theme.colors.negative)};
  font-size: 17px;
  font-weight: 850;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
`;

const FocusMeta = styled.div`
  display: flex;
  align-items: center;
  gap: 6px 10px;
  flex-wrap: wrap;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 9px;

  strong {
    color: ${({ theme }) => theme.colors.textPrimary};
  }
`;

const LedgerEvidence = styled.div`
  padding-top: 6px;
  border-top: 1px solid ${({ theme }) => theme.colors.borderSoft};
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 9px;
  overflow-wrap: anywhere;

  span {
    color: ${({ theme }) => theme.colors.textPrimary};
  }
`;

const BatchBar = styled.div`
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  padding: 7px 12px;
  border-top: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft};
  background: rgba(9, 11, 16, 0.34);
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 9px;

  strong {
    color: ${({ theme }) => theme.colors.textPrimary};
  }
`;

const CompactAssignment = styled.div`
  display: grid;
  gap: 8px;
  padding: 10px 12px 12px;

  & > h3 {
    margin: 0;
    color: ${({ theme }) => theme.colors.textPrimary};
    font-size: 11px;
  }
`;

const CategoryActionRow = styled.div`
  display: grid;
  grid-template-columns: minmax(220px, 1fr) auto;
  gap: 8px;
  align-items: end;

  ${Button} {
    min-height: 32px;
  }

  @media (max-width: 560px) {
    grid-template-columns: 1fr;
  }
`;

const CategoryChoiceStatus = styled.div`
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 9px;

  strong {
    color: ${({ theme }) => theme.colors.textPrimary};
  }
`;

const CategoryBrowser = styled.details`
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.sm};
  background: rgba(9, 11, 16, 0.28);

  summary {
    padding: 7px 8px;
    color: ${({ theme }) => theme.colors.textMuted};
    font-size: 9px;
    cursor: pointer;
  }

  ${CategoryGroups} {
    max-height: 220px;
    overflow-y: auto;
    margin: 0;
    padding: 0 7px 7px;
  }
`;

const CategorySearchResults = styled.div`
  max-height: 220px;
  overflow-y: auto;
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.sm};

  ${CategoryGroups} {
    margin: 0;
  }
`;

const QueueDisclosure = styled.section`
  width: 100%;
  min-height: 0;
  display: grid;
  gap: 7px;
`;

const SearchStrip = styled.div`
  display: grid;
  grid-template-columns: minmax(180px, 1fr) auto;
  gap: 7px;
  align-items: center;
  padding: 7px;
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.md};
  background: rgba(16, 20, 29, 0.68);

  input {
    width: 100%;
    min-width: 0;
    border: 1px solid ${({ theme }) => theme.colors.border};
    border-radius: ${({ theme }) => theme.radius.sm};
    background: ${({ theme }) => theme.colors.backgroundElevated};
    color: ${({ theme }) => theme.colors.textPrimary};
    padding: 7px 8px;
    font-size: 11px;
    outline: none;

    &:focus {
      border-color: ${({ theme }) => theme.colors.accent};
      box-shadow: 0 0 0 2px rgba(45, 212, 191, 0.12);
    }
  }
`;

const SecondaryQueueSurface = styled(QueueSurface)`
  flex: 0 0 auto;
  height: min(62vh, 650px);

  @media (max-width: 900px) {
    min-height: 430px;
    height: min(62vh, 650px);
  }
`;

function findUncategorizedCategory(groups) {
  const unclassified = groups.find(
    (group) => group.group_name.trim().toLocaleLowerCase() === 'unclassified',
  );
  if (!unclassified) {
    return null;
  }
  const category = unclassified.categories.find(
    (item) => item.category_name.trim().toLocaleLowerCase() === 'uncategorized',
  );
  return category || null;
}

function readRecentCategoryIds() {
  try {
    const parsed = JSON.parse(window.localStorage.getItem(RECENT_CATEGORIES_KEY) || '[]');
    return Array.isArray(parsed)
      ? parsed.map(Number).filter(Number.isFinite).slice(0, 8)
      : [];
  } catch {
    return [];
  }
}

function descriptionsDiffer(row) {
  return String(row.effective_description || '').trim()
    !== String(row.description || '').trim();
}

function isTextEntry(target) {
  if (!(target instanceof HTMLElement)) {
    return false;
  }
  if (target.isContentEditable || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT') {
    return true;
  }
  if (target.tagName !== 'INPUT') {
    return false;
  }
  return !['checkbox', 'radio', 'button', 'submit'].includes(target.type);
}

function TransactionSelectionRow({
  row,
  active,
  selected,
  onToggle,
  onActivate,
}) {
  return (
    <SelectionRow
      role="row"
      tabIndex={0}
      data-row-key={row.triage_key}
      data-active={active ? 'true' : undefined}
      $active={active}
      $selected={selected}
      onFocus={() => onActivate(row.triage_key)}
      onClick={(event) => {
        const shiftRange = event.shiftKey || event.nativeEvent?.shiftKey;
        onToggle(row, shiftRange);
        event.currentTarget.focus();
      }}
      aria-selected={selected}
    >
      <input
        type="checkbox"
        checked={selected}
        aria-label={`Select ${row.effective_description}`}
        onClick={(event) => event.stopPropagation()}
        onChange={(event) => onToggle(row, event.nativeEvent.shiftKey)}
      />
      <DescriptionCell>
        <PrimaryDescription title={row.effective_description}>
          {row.effective_description}
        </PrimaryDescription>
        <RowDetails>
          {row.effective_type === 'split' ? <Badge $split>split line</Badge> : null}
          {row.effective_notes || row.notes_present ? <Badge>note</Badge> : null}
          {(row.tags || []).map((tag) => <Badge key={tag.id}>{tag.name}</Badge>)}
          {descriptionsDiffer(row) ? (
            <span className="ledger-description" title={row.description}>
              Ledger: {row.description}
            </span>
          ) : null}
          <span>TX {row.id}{row.split_id ? ` · split ${row.split_id}` : ''}</span>
        </RowDetails>
      </DescriptionCell>
      <DateCell>{row.date}</DateCell>
      <AmountCell $amount={row.amount}>{formatAmount(row.amount)}</AmountCell>
      <AccountCell title={row.account}>{row.account}</AccountCell>
    </SelectionRow>
  );
}

export function CategorizeTransactionsPage() {
  const queryClient = useQueryClient();
  const toast = useToast();
  const pageRef = useRef(null);
  const listRef = useRef(null);
  const searchRef = useRef(null);
  const categorySearchRef = useRef(null);
  const lastRangeKeyRef = useRef(null);

  const [search, setSearch] = useState('');
  const [tableExpanded, setTableExpanded] = useState(false);
  const [groupIdentical, setGroupIdentical] = useState(true);
  const [selectedKeys, setSelectedKeys] = useState(() => new Set());
  const [activeKey, setActiveKey] = useState(null);
  const [categorySearch, setCategorySearch] = useState('');
  const [selectedCategoryId, setSelectedCategoryId] = useState(null);
  const [recentCategoryIds, setRecentCategoryIds] = useState(readRecentCategoryIds);
  const [isAssigning, setIsAssigning] = useState(false);
  const [largeConfirmationArmed, setLargeConfirmationArmed] = useState(false);
  const [assignmentNotice, setAssignmentNotice] = useState(null);
  const [sessionInitialTotal, setSessionInitialTotal] = useState(null);
  const [renderLimit, setRenderLimit] = useState(250);

  const taxonomyQuery = useQuery({
    queryKey: ['taxonomy', 'groups'],
    queryFn: ({ signal }) => listTaxonomyGroups({ signal }),
    staleTime: 5 * 60 * 1000,
  });
  const taxonomyGroups = useMemo(
    () => taxonomyQuery.data || [],
    [taxonomyQuery.data],
  );
  const uncategorizedCategory = useMemo(
    () => findUncategorizedCategory(taxonomyGroups),
    [taxonomyGroups],
  );
  const queueQueryKey = useMemo(
    () => ['categorize-transactions', 'queue', uncategorizedCategory?.category_id || null],
    [uncategorizedCategory?.category_id],
  );
  const queueQuery = useQuery({
    queryKey: queueQueryKey,
    queryFn: ({ signal }) => listUncategorizedQueue({
      categoryId: uncategorizedCategory.category_id,
      signal,
    }),
    enabled: Boolean(uncategorizedCategory),
    staleTime: 10 * 1000,
  });

  const queueRows = useMemo(
    () => queueQuery.data?.rows || [],
    [queueQuery.data?.rows],
  );
  const remainingCount = queueQuery.data?.total ?? queueRows.length;
  const visibleRows = useMemo(
    () => filterCategorizationRows(queueRows, { search }),
    [queueRows, search],
  );
  const renderedRows = useMemo(
    () => visibleRows.slice(0, renderLimit),
    [renderLimit, visibleRows],
  );
  const displayGroups = useMemo(
    () => (groupIdentical
      ? groupCategorizationRows(renderedRows)
      : renderedRows.map((row) => ({ key: row.triage_key, rows: [row] }))),
    [groupIdentical, renderedRows],
  );
  const rowByKey = useMemo(
    () => new Map(queueRows.map((row) => [row.triage_key, row])),
    [queueRows],
  );
  const selectedRows = useMemo(
    () => queueRows.filter((row) => selectedKeys.has(row.triage_key)),
    [queueRows, selectedKeys],
  );
  const activeRow = activeKey ? rowByKey.get(activeKey) : null;
  const assignmentRows = useMemo(
    () => (selectedRows.length > 0 ? selectedRows : activeRow ? [activeRow] : []),
    [activeRow, selectedRows],
  );
  const selectionSummary = useMemo(
    () => summarizeCategorizationSelection(assignmentRows),
    [assignmentRows],
  );
  const activeQueueIndex = queueRows.findIndex((row) => row.triage_key === activeKey);
  const activeClusterCount = activeRow
    ? queueRows.filter(
      (row) => row.description_cluster_key === activeRow.description_cluster_key,
    ).length
    : 0;

  useEffect(() => {
    setRenderLimit(250);
  }, [search]);

  useEffect(() => {
    setSessionInitialTotal(null);
  }, [uncategorizedCategory?.category_id]);

  useEffect(() => {
    if (queueQuery.data && sessionInitialTotal === null) {
      setSessionInitialTotal(queueQuery.data.total);
    }
  }, [queueQuery.data, sessionInitialTotal]);

  useEffect(() => {
    const validKeys = new Set(queueRows.map((row) => row.triage_key));
    setSelectedKeys((previous) => {
      const next = new Set(Array.from(previous).filter((key) => validKeys.has(key)));
      return next.size === previous.size ? previous : next;
    });
  }, [queueRows]);

  useEffect(() => {
    if (queueRows.length === 0) {
      setActiveKey(null);
      return;
    }
    if (!queueRows.some((row) => row.triage_key === activeKey)) {
      setActiveKey(queueRows[0].triage_key);
    }
  }, [activeKey, queueRows]);

  useEffect(() => {
    setLargeConfirmationArmed(false);
  }, [selectedCategoryId, selectedKeys]);

  useEffect(() => {
    if (!activeKey) {
      return;
    }
    const escapedKey = typeof CSS !== 'undefined' && CSS.escape
      ? CSS.escape(activeKey)
      : activeKey.replace(/([:"'])/g, '\\$1');
    if (tableExpanded) {
      listRef.current
        ?.querySelector(`[data-row-key="${escapedKey}"]`)
        ?.scrollIntoView({ block: 'nearest' });
    }
  }, [activeKey, tableExpanded]);

  const assignableGroups = useMemo(() => taxonomyGroups
    .map((group) => ({
      ...group,
      categories: group.categories.filter((category) => {
        const name = category.category_name.trim().toLocaleLowerCase();
        return name !== 'uncategorized' && name !== 'deleted category';
      }),
    }))
    .filter((group) => group.categories.length > 0), [taxonomyGroups]);
  const categoryById = useMemo(() => new Map(assignableGroups.flatMap((group) => (
    group.categories.map((category) => [category.category_id, {
      ...category,
      group_name: group.group_name,
    }])
  ))), [assignableGroups]);
  const recentCategories = useMemo(
    () => recentCategoryIds.map((id) => categoryById.get(id)).filter(Boolean),
    [categoryById, recentCategoryIds],
  );
  const filteredCategoryGroups = useMemo(() => {
    const needle = categorySearch.trim().toLocaleLowerCase();
    if (!needle) {
      return assignableGroups;
    }
    return assignableGroups
      .map((group) => ({
        ...group,
        categories: group.categories.filter((category) => (
          `${group.group_name} ${category.category_name}`.toLocaleLowerCase().includes(needle)
        )),
      }))
      .filter((group) => group.categories.length > 0);
  }, [assignableGroups, categorySearch]);
  const selectedCategory = selectedCategoryId ? categoryById.get(selectedCategoryId) : null;

  const progressBase = sessionInitialTotal ?? remainingCount;
  const categorizedThisSession = Math.max(0, progressBase - remainingCount);
  const progressPercent = progressBase > 0
    ? Math.min(100, Math.round((categorizedThisSession / progressBase) * 100))
    : 100;

  const handleToggleRow = useCallback((row, shiftRange = false) => {
    const key = row.triage_key || getCategorizationRowKey(row);
    const lastRangeKey = lastRangeKeyRef.current;
    setActiveKey(key);
    setSelectedKeys((previous) => {
      const next = new Set(previous);
      const shouldSelect = !next.has(key);
      const lastIndex = lastRangeKey
        ? renderedRows.findIndex((item) => item.triage_key === lastRangeKey)
        : -1;
      const currentIndex = renderedRows.findIndex((item) => item.triage_key === key);

      if (shiftRange && lastIndex >= 0 && currentIndex >= 0) {
        const [start, end] = lastIndex < currentIndex
          ? [lastIndex, currentIndex]
          : [currentIndex, lastIndex];
        renderedRows.slice(start, end + 1).forEach((item) => {
          if (shouldSelect) next.add(item.triage_key);
          else next.delete(item.triage_key);
        });
      } else if (shouldSelect) {
        next.add(key);
      } else {
        next.delete(key);
      }

      return next;
    });
    lastRangeKeyRef.current = key;
  }, [renderedRows]);

  const selectDescriptionCluster = useCallback((clusterKey) => {
    const clusterRows = queueRows.filter(
      (row) => row.description_cluster_key === clusterKey,
    );
    setSelectedKeys((previous) => {
      const next = new Set(previous);
      clusterRows.forEach((row) => next.add(row.triage_key));
      return next;
    });
  }, [queueRows]);

  const selectAllVisible = useCallback(() => {
    setSelectedKeys((previous) => {
      const next = new Set(previous);
      renderedRows.forEach((row) => next.add(row.triage_key));
      return next;
    });
  }, [renderedRows]);

  const clearSelection = useCallback(() => {
    setSelectedKeys(new Set());
    lastRangeKeyRef.current = null;
  }, []);

  const rememberCategory = useCallback((categoryId) => {
    setRecentCategoryIds((previous) => {
      const next = [categoryId, ...previous.filter((id) => id !== categoryId)].slice(0, 8);
      window.localStorage.setItem(RECENT_CATEGORIES_KEY, JSON.stringify(next));
      return next;
    });
  }, []);

  const performAssignment = useCallback(async () => {
    if (isAssigning || !selectedCategory || assignmentRows.length === 0) {
      return;
    }
    if (
      assignmentRows.length > LARGE_ASSIGNMENT_THRESHOLD
      && !largeConfirmationArmed
    ) {
      setLargeConfirmationArmed(true);
      return;
    }

    const scrollTop = listRef.current?.scrollTop || 0;
    const activeIndexBefore = queueRows.findIndex((row) => row.triage_key === activeKey);
    setIsAssigning(true);
    setAssignmentNotice(null);
    try {
      const result = await assignCategorizationRows(
        assignmentRows,
        selectedCategory.category_id,
      );
      const failedKeys = new Set(result.failures.map((failure) => failure.key));
      const successfulKeys = result.successfulKeys;

      if (successfulKeys.size > 0) {
        queryClient.setQueryData(queueQueryKey, (existing) => {
          if (!existing?.rows) {
            return existing;
          }
          const rows = existing.rows.filter((row) => !successfulKeys.has(row.triage_key));
          return { ...existing, rows, total: rows.length };
        });
        setSelectedKeys(failedKeys);
        rememberCategory(selectedCategory.category_id);
        void queryClient.invalidateQueries({
          queryKey: ['transactions'],
          refetchType: 'all',
        });

        const remainingRows = queueRows.filter((row) => !successfulKeys.has(row.triage_key));
        const nextActive = remainingRows[Math.min(
          Math.max(activeIndexBefore, 0),
          Math.max(remainingRows.length - 1, 0),
        )];
        setActiveKey(nextActive?.triage_key || null);
        window.requestAnimationFrame(() => {
          if (listRef.current) {
            listRef.current.scrollTop = scrollTop;
          }
        });
      }

      if (result.failures.length > 0) {
        const successfulCount = successfulKeys.size;
        setAssignmentNotice({
          status: 'error',
          title: successfulCount > 0
            ? `${successfulCount} assigned; ${result.failures.length} kept selected`
            : `Assignment failed for ${result.failures.length} row${result.failures.length === 1 ? '' : 's'}`,
          failures: result.failures,
        });
        toast.error(
          successfulCount > 0
            ? `${successfulCount} assigned; ${result.failures.length} need another try.`
            : 'No selected rows were assigned.',
          5000,
        );
      } else {
        setAssignmentNotice({
          status: 'success',
          title: `${successfulKeys.size} row${successfulKeys.size === 1 ? '' : 's'} assigned to ${selectedCategory.category_name}`,
          failures: [],
        });
        toast.success(`Assigned ${successfulKeys.size} to ${selectedCategory.category_name}.`);
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Assignment could not be completed.';
      setAssignmentNotice({ status: 'error', title: message, failures: [] });
      toast.error(message);
    } finally {
      setIsAssigning(false);
      setLargeConfirmationArmed(false);
    }
  }, [
    activeKey,
    assignmentRows,
    isAssigning,
    largeConfirmationArmed,
    queryClient,
    queueRows,
    queueQueryKey,
    rememberCategory,
    selectedCategory,
    toast,
  ]);

  const moveActive = useCallback((delta) => {
    if (queueRows.length === 0) {
      return;
    }
    const currentIndex = queueRows.findIndex((row) => row.triage_key === activeKey);
    const nextIndex = Math.min(
      queueRows.length - 1,
      Math.max(0, (currentIndex < 0 ? 0 : currentIndex) + delta),
    );
    setActiveKey(queueRows[nextIndex].triage_key);
  }, [activeKey, queueRows]);

  const handleKeyboard = useCallback((event) => {
    const editable = isTextEntry(event.target);
    if (editable) {
      if (event.key === 'Escape') {
        event.currentTarget.focus();
        event.target.blur();
      }
      return;
    }

    if (
      tableExpanded
      && (event.metaKey || event.ctrlKey)
      && event.key.toLocaleLowerCase() === 'a'
    ) {
      event.preventDefault();
      selectAllVisible();
      return;
    }
    if (event.key === '/') {
      event.preventDefault();
      searchRef.current?.focus();
      return;
    }
    if (event.key.toLocaleLowerCase() === 'c' && !event.metaKey && !event.ctrlKey) {
      event.preventDefault();
      categorySearchRef.current?.focus();
      return;
    }
    if (event.key === 'ArrowDown' || event.key.toLocaleLowerCase() === 'j') {
      event.preventDefault();
      moveActive(1);
      return;
    }
    if (event.key === 'ArrowUp' || event.key.toLocaleLowerCase() === 'k') {
      event.preventDefault();
      moveActive(-1);
      return;
    }
    if (event.key === ' ' && activeRow) {
      event.preventDefault();
      if (event.shiftKey) {
        selectDescriptionCluster(activeRow.description_cluster_key);
      } else {
        handleToggleRow(activeRow, false);
      }
      return;
    }
    if (event.key === 'Enter' && selectedCategory && assignmentRows.length > 0) {
      event.preventDefault();
      void performAssignment();
      return;
    }
    if (event.key === 'Escape') {
      categorySearchRef.current?.blur();
      setLargeConfirmationArmed(false);
    }
  }, [
    activeRow,
    assignmentRows.length,
    handleToggleRow,
    moveActive,
    performAssignment,
    selectAllVisible,
    selectDescriptionCluster,
    selectedCategory,
    tableExpanded,
  ]);

  useEffect(() => {
    if (queueRows.length > 0) {
      pageRef.current?.focus();
    }
  }, [queueRows.length]);

  const currentPosition = activeQueueIndex >= 0
    ? `${activeQueueIndex + 1} / ${queueRows.length}`
    : `0 / ${queueRows.length}`;

  return (
    <Page ref={pageRef} tabIndex={-1} onKeyDown={handleKeyboard}>
      <ProgressHeader>
        <div>
          <h1>Categorize Transactions</h1>
          <p>Effective rows · Description Z → A</p>
        </div>
        <div>
          <p>
            {activeRow
              ? `${currentPosition} · one transaction at a time`
              : 'Loading the uncategorized queue'}
          </p>
          <ProgressTrack $percent={progressPercent} aria-label={`${progressPercent}% categorized this session`}>
            <span />
          </ProgressTrack>
        </div>
        <ProgressStats>
          <div><strong>{remainingCount}</strong>remaining</div>
          <div><strong>{categorizedThisSession}</strong>this session</div>
        </ProgressStats>
      </ProgressHeader>

      <FocusWorkspace>
        {taxonomyQuery.isLoading || (uncategorizedCategory && queueQuery.isLoading) ? (
          <StatePanel>
            <div>
              <strong>Loading the next transaction…</strong>
            </div>
          </StatePanel>
        ) : taxonomyQuery.isError ? (
          <StatePanel>
            <div>
              <strong>Taxonomy could not be loaded.</strong>
              <p>{taxonomyQuery.error?.message || 'The category structure is unavailable.'}</p>
              <Button type="button" onClick={() => taxonomyQuery.refetch()}>Retry taxonomy</Button>
            </div>
          </StatePanel>
        ) : !uncategorizedCategory ? (
          <StatePanel>
            <div>
              <strong>Uncategorized sentinel not found.</strong>
              <p>The queue needs the protected Unclassified → Uncategorized category.</p>
              <Button type="button" onClick={() => taxonomyQuery.refetch()}>Reload taxonomy</Button>
            </div>
          </StatePanel>
        ) : queueQuery.isError ? (
          <StatePanel>
            <div>
              <strong>The transaction queue is unavailable.</strong>
              <p>{queueQuery.error?.message || 'The backend did not return the uncategorized queue.'}</p>
              <Button type="button" onClick={() => queueQuery.refetch()}>Retry queue</Button>
            </div>
          </StatePanel>
        ) : remainingCount === 0 ? (
          <StatePanel>
            <div>
              <strong>No uncategorized transactions remain.</strong>
              <p>The queue is clear. You can come back when new ledger activity arrives.</p>
            </div>
          </StatePanel>
        ) : activeRow ? (
          <>
            <FocusTransaction>
              <FocusTopline>
                <span>Transaction {currentPosition}</span>
                <FocusNavigation>
                  <Button
                    type="button"
                    onClick={() => moveActive(-1)}
                    disabled={activeQueueIndex <= 0}
                    aria-label="Previous transaction"
                  >
                    ← Previous
                  </Button>
                  <Button
                    type="button"
                    onClick={() => moveActive(1)}
                    disabled={activeQueueIndex < 0 || activeQueueIndex >= queueRows.length - 1}
                    aria-label="Next transaction"
                  >
                    Next →
                  </Button>
                </FocusNavigation>
              </FocusTopline>
              <FocusMain>
                <div>
                  <h2>{activeRow.effective_description}</h2>
                  <FocusMeta>
                    <strong>{activeRow.date}</strong>
                    <span>{activeRow.account}</span>
                    {activeRow.effective_type === 'split' ? <Badge $split>split line</Badge> : null}
                    {activeRow.effective_notes || activeRow.notes_present ? <Badge>note</Badge> : null}
                    {(activeRow.tags || []).map((tag) => <Badge key={tag.id}>{tag.name}</Badge>)}
                    <span>TX {activeRow.id}{activeRow.split_id ? ` · split ${activeRow.split_id}` : ''}</span>
                  </FocusMeta>
                </div>
                <FocusAmount $amount={activeRow.amount}>{formatAmount(activeRow.amount)}</FocusAmount>
              </FocusMain>
              {descriptionsDiffer(activeRow) ? (
                <LedgerEvidence>
                  Original ledger description: <span>{activeRow.description}</span>
                </LedgerEvidence>
              ) : null}
            </FocusTransaction>

            <BatchBar>
              <span>
                {selectedRows.length > 0 ? (
                  <>
                    <strong>{selectionSummary.count} selected</strong>
                    {' · '}{formatAmount(selectionSummary.total)}
                    {' · '}{selectionSummary.baseCount} base / {selectionSummary.splitCount} split
                  </>
                ) : (
                  <>Assigning <strong>this transaction</strong></>
                )}
              </span>
              <FocusNavigation>
                {activeClusterCount > 1 ? (
                  <Button
                    type="button"
                    onClick={() => selectDescriptionCluster(activeRow.description_cluster_key)}
                  >
                    Use all {activeClusterCount} matching
                  </Button>
                ) : null}
                {selectedRows.length > 0 ? (
                  <Button type="button" onClick={clearSelection}>Clear batch</Button>
                ) : null}
              </FocusNavigation>
            </BatchBar>

            <CompactAssignment aria-label="Category assignment panel">
              <h3>Choose a category</h3>
              <CategoryActionRow>
                <Field>
                  Category search
                  <input
                    ref={categorySearchRef}
                    type="search"
                    value={categorySearch}
                    placeholder="Search groups or categories"
                    onChange={(event) => setCategorySearch(event.target.value)}
                  />
                </Field>
                <Button
                  type="button"
                  $primary
                  disabled={isAssigning || assignmentRows.length === 0 || !selectedCategory}
                  onClick={() => void performAssignment()}
                >
                  {isAssigning
                    ? 'Assigning…'
                    : selectedCategory
                      ? `Assign to ${selectedCategory.category_name}`
                      : 'Select a category'}
                </Button>
              </CategoryActionRow>

              <CategoryChoiceStatus>
                <span>
                  {selectedCategory ? (
                    <>Selected: <strong>{selectedCategory.group_name} · {selectedCategory.category_name}</strong></>
                  ) : 'Select a recent category, search, or browse.'}
                </span>
                <span><kbd>Enter</kbd> assigns and moves next</span>
              </CategoryChoiceStatus>

              {categorySearch.trim() ? (
                filteredCategoryGroups.length === 0 ? (
                  <Notice>No assignable categories match this search.</Notice>
                ) : (
                  <CategorySearchResults>
                    <CategoryGroups>
                      {filteredCategoryGroups.map((group) => (
                        <CategoryGroup key={group.group_id}>
                          <h3>{group.group_name}</h3>
                          {group.categories.map((category) => (
                            <CategoryButton
                              key={category.category_id}
                              type="button"
                              $active={selectedCategoryId === category.category_id}
                              aria-pressed={selectedCategoryId === category.category_id}
                              onClick={() => setSelectedCategoryId(category.category_id)}
                            >
                              <span>{category.category_name}</span>
                              {selectedCategoryId === category.category_id ? <span>selected</span> : null}
                            </CategoryButton>
                          ))}
                        </CategoryGroup>
                      ))}
                    </CategoryGroups>
                  </CategorySearchResults>
                )
              ) : (
                <>
                  {recentCategories.length > 0 ? (
                    <RecentRow>
                      {recentCategories.map((category) => (
                        <Button
                          key={category.category_id}
                          type="button"
                          aria-pressed={selectedCategoryId === category.category_id}
                          onClick={() => setSelectedCategoryId(category.category_id)}
                        >
                          {category.category_name}
                        </Button>
                      ))}
                    </RecentRow>
                  ) : null}
                  <CategoryBrowser>
                    <summary>Browse all categories</summary>
                    <CategoryGroups>
                      {assignableGroups.map((group) => (
                        <CategoryGroup key={group.group_id}>
                          <h3>{group.group_name}</h3>
                          {group.categories.map((category) => (
                            <CategoryButton
                              key={category.category_id}
                              type="button"
                              $active={selectedCategoryId === category.category_id}
                              aria-pressed={selectedCategoryId === category.category_id}
                              onClick={() => setSelectedCategoryId(category.category_id)}
                            >
                              <span>{category.category_name}</span>
                              {selectedCategoryId === category.category_id ? <span>selected</span> : null}
                            </CategoryButton>
                          ))}
                        </CategoryGroup>
                      ))}
                    </CategoryGroups>
                  </CategoryBrowser>
                </>
              )}

              {largeConfirmationArmed ? (
                <Notice>
                  <strong>Ready to assign {assignmentRows.length} effective rows?</strong><br />
                  This includes {selectionSummary.baseCount} base transactions and {selectionSummary.splitCount} split lines
                  {selectionSummary.splitParentCount > 0
                    ? ` across ${selectionSummary.splitParentCount} parent transactions`
                    : ''}. Press the assignment button again to continue.
                </Notice>
              ) : null}
              {assignmentNotice ? (
                <Notice $status={assignmentNotice.status} role="status">
                  <strong>{assignmentNotice.title}</strong>
                  {assignmentNotice.failures.length > 0 ? (
                    <ul>
                      {assignmentNotice.failures.slice(0, 4).map((failure) => (
                        <li key={`${failure.key}-${failure.message}`}>
                          {failure.scope}: {failure.message}
                        </li>
                      ))}
                      {assignmentNotice.failures.length > 4 ? (
                        <li>{assignmentNotice.failures.length - 4} more failed rows remain selected.</li>
                      ) : null}
                    </ul>
                  ) : null}
                </Notice>
              ) : null}
              <ShortcutDetails>
                <summary>Keyboard shortcuts</summary>
                <div>
                  <span><kbd>J/K</kbd> or <kbd>↑/↓</kbd> move</span>
                  <span><kbd>C</kbd> category search</span>
                  <span><kbd>Enter</kbd> assign</span>
                  <span><kbd>Space</kbd> add to batch</span>
                  <span><kbd>Shift+Space</kbd> matching rows</span>
                  <span><kbd>/</kbd> table search</span>
                </div>
              </ShortcutDetails>
            </CompactAssignment>
          </>
        ) : null}
      </FocusWorkspace>

      <QueueDisclosure aria-label="Transaction table controls">
        <SearchStrip>
          <input
            ref={searchRef}
            type="search"
            value={search}
            aria-label="Search transaction table"
            placeholder="Search transaction table"
            onChange={(event) => setSearch(event.target.value)}
          />
          <Button
            type="button"
            aria-expanded={tableExpanded}
            onClick={() => setTableExpanded((current) => !current)}
          >
            {tableExpanded ? 'Collapse table' : `Expand table (${visibleRows.length})`}
          </Button>
        </SearchStrip>

        {tableExpanded ? (
          <SecondaryQueueSurface aria-label="Uncategorized transaction queue">
          <QueueHeader>
            <span>
              Showing <strong>{renderedRows.length}</strong> of <strong>{visibleRows.length}</strong> matching
              {' · '}<strong>{remainingCount}</strong> remaining
              {selectedRows.length > renderedRows.filter((row) => selectedKeys.has(row.triage_key)).length
                ? ` · ${selectedRows.length - renderedRows.filter((row) => selectedKeys.has(row.triage_key)).length} selected outside view`
                : ''}
            </span>
            <ToolbarActions>
              <Button type="button" onClick={selectAllVisible} disabled={visibleRows.length === 0}>
                Select visible ({renderedRows.length})
              </Button>
              <Button type="button" onClick={clearSelection} disabled={selectedRows.length === 0}>
                Clear batch
              </Button>
              <ToggleLabel>
                <input
                  type="checkbox"
                  checked={groupIdentical}
                  onChange={(event) => setGroupIdentical(event.target.checked)}
                />
                Group matching
              </ToggleLabel>
              <Button type="button" onClick={() => queueQuery.refetch()} disabled={queueQuery.isFetching}>
                {queueQuery.isFetching ? 'Refreshing…' : 'Refresh'}
              </Button>
            </ToolbarActions>
          </QueueHeader>
          <QueueList
            ref={listRef}
            role="table"
            aria-label="Uncategorized effective transactions"
            onScroll={(event) => {
              const node = event.currentTarget;
              if (node.scrollHeight - node.scrollTop - node.clientHeight < 180) {
                setRenderLimit((current) => Math.min(visibleRows.length, current + 250));
              }
            }}
          >
            {taxonomyQuery.isLoading ? (
              Array.from({ length: 8 }, (_, index) => <Skeleton key={index} />)
            ) : taxonomyQuery.isError ? (
              <StatePanel>
                <div>
                  <strong>Taxonomy could not be loaded.</strong>
                  <p>{taxonomyQuery.error?.message || 'The category structure is unavailable.'}</p>
                  <Button type="button" onClick={() => taxonomyQuery.refetch()}>Retry taxonomy</Button>
                </div>
              </StatePanel>
            ) : !uncategorizedCategory ? (
              <StatePanel>
                <div>
                  <strong>Uncategorized sentinel not found.</strong>
                  <p>The queue needs the protected Unclassified → Uncategorized category.</p>
                  <Button type="button" onClick={() => taxonomyQuery.refetch()}>Reload taxonomy</Button>
                </div>
              </StatePanel>
            ) : queueQuery.isLoading ? (
              Array.from({ length: 10 }, (_, index) => <Skeleton key={index} />)
            ) : queueQuery.isError ? (
              <StatePanel>
                <div>
                  <strong>The transaction queue is unavailable.</strong>
                  <p>{queueQuery.error?.message || 'The backend did not return the uncategorized queue.'}</p>
                  <Button type="button" onClick={() => queueQuery.refetch()}>Retry queue</Button>
                </div>
              </StatePanel>
            ) : remainingCount === 0 ? (
              <StatePanel>
                <div>
                  <strong>No uncategorized transactions remain.</strong>
                  <p>The queue is clear. You can come back when new ledger activity arrives.</p>
                </div>
              </StatePanel>
            ) : visibleRows.length === 0 ? (
              <StatePanel>
                <div>
                  <strong>No transactions match this search.</strong>
                  <p>{remainingCount} uncategorized transactions remain in the full queue.</p>
                  <Button type="button" onClick={() => setSearch('')}>
                    Clear search
                  </Button>
                </div>
              </StatePanel>
            ) : (
              <>
                {displayGroups.map((cluster) => (
                  <Cluster key={cluster.key} $grouped={groupIdentical && cluster.rows.length > 1}>
                    {groupIdentical && cluster.rows.length > 1 ? (
                      <ClusterHeader>
                        <span>{cluster.rows[0].effective_description} · {cluster.rows.length} rows</span>
                        <Button
                          type="button"
                          onClick={() => selectDescriptionCluster(cluster.key)}
                        >
                          Select cluster
                        </Button>
                      </ClusterHeader>
                    ) : null}
                    {cluster.rows.map((row) => (
                      <TransactionSelectionRow
                        key={row.triage_key}
                        row={row}
                        active={row.triage_key === activeKey}
                        selected={selectedKeys.has(row.triage_key)}
                        onToggle={handleToggleRow}
                        onActivate={setActiveKey}
                      />
                    ))}
                  </Cluster>
                ))}
                {renderedRows.length < visibleRows.length ? (
                  <LoadMore>
                    <Button
                      type="button"
                      onClick={() => setRenderLimit((current) => Math.min(visibleRows.length, current + 250))}
                    >
                      Load next {Math.min(250, visibleRows.length - renderedRows.length)} rows
                    </Button>
                  </LoadMore>
                ) : null}
              </>
            )}
          </QueueList>
          </SecondaryQueueSurface>
        ) : null}
      </QueueDisclosure>
    </Page>
  );
}
