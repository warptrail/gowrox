import { useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import styled from 'styled-components';
import { ApiError } from '../../api/client';
import { searchTags } from '../../api/tags';
import {
  deleteTransactionReceipt,
  deleteTransactionSplitItem,
  finalizeTransactionSplits,
  getTransactionSplits,
  getTransactionReceipt,
  replaceTransactionSplitTags,
  replaceTransactionSplits,
  resetTransactionSplit,
  unsplitTransaction,
  updateTransactionSplitCategory,
  updateTransactionSplitItem,
  updateTransactionSplitNote,
  upsertTransactionReceipt,
} from '../../api/transactions';
import { useDebouncedValue } from '../../hooks/useDebouncedValue';
import { CategoryPicker } from '../taxonomy/CategoryPicker';
import { ReceiptPreview } from '../receipts/ReceiptPreview';
import { formatAmount, normalizeTagName, parseTagInput } from '../../utils/transactions';
import {
  getPrivacyCategoryPath,
  getPrivacyDisplayDescription,
  getPrivacyTags,
  hasPrivateTags,
  isPrivateTagName,
} from '../../utils/privacy';

const Panel = styled.section`
  ${({ $poppedOut }) => ($poppedOut ? `
    position: fixed;
    top: 24px;
    left: 50%;
    transform: translateX(-50%);
    z-index: 25;
    width: min(980px, calc(100vw - 48px));
    height: auto;
    max-height: calc(100vh - 48px);
    border-color: rgba(125, 211, 252, 0.32);
    box-shadow:
      0 30px 110px rgba(0, 0, 0, 0.72),
      0 0 0 1px rgba(255, 255, 255, 0.045),
      0 0 42px rgba(45, 212, 191, 0.08);
  ` : '')}
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.lg};
  background: ${({ $poppedOut, theme }) =>
    $poppedOut ? theme.colors.backgroundPanel : 'rgba(16, 20, 29, 0.76)'};
  padding: ${({ $poppedOut }) => ($poppedOut ? '14px' : '10px')};
  display: flex;
  flex-direction: column;
  gap: ${({ $poppedOut }) => ($poppedOut ? '12px' : '8px')};
  min-height: 0;
  min-width: 0;
  height: auto;
  max-height: ${({ $poppedOut, $collapsed }) =>
    ($poppedOut ? 'calc(100vh - 48px)' : $collapsed ? 'none' : '100%')};
  overflow: hidden;
`;

const EditorBackdrop = styled.div`
  position: fixed;
  inset: 0;
  z-index: 24;
  background:
    radial-gradient(circle at 50% 16%, rgba(45, 212, 191, 0.06), transparent 38%),
    rgba(3, 7, 18, 0.58);
  backdrop-filter: blur(5px) saturate(0.86);
`;

const Header = styled.div`
  display: flex;
  justify-content: ${({ $poppedOut }) => ($poppedOut ? 'space-between' : 'flex-end')};
  align-items: center;
  gap: 12px;
  border-bottom: ${({ $poppedOut, theme }) => ($poppedOut ? `1px solid ${theme.colors.borderSoft}` : '0')};
  padding-bottom: ${({ $poppedOut }) => ($poppedOut ? '8px' : '0')};
  margin-bottom: 0;
  min-width: 0;

  @media (max-width: 640px) {
    align-items: flex-start;
    flex-direction: column;
  }
`;

const HeaderActions = styled.div`
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex-wrap: wrap;
`;

const HeaderButton = styled.button`
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  background: ${({ $active, theme }) =>
    $active ? theme.colors.accentMuted : theme.colors.backgroundElevated};
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: 5px 8px;
  font-size: 11px;
  font-weight: 800;
  line-height: 1.1;
  cursor: pointer;
  white-space: nowrap;

  &:hover {
    border-color: ${({ theme }) => theme.colors.accent};
  }
`;

const CollapsedEditorBar = styled.div`
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 10px;
  align-items: center;
  min-width: 0;

  @media (max-width: 640px) {
    grid-template-columns: 1fr;
  }
`;

const CollapsedSummary = styled.div`
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 12px;
`;

const StrongValue = styled.span`
  color: ${({ theme }) => theme.colors.textPrimary};
  font-weight: 800;
`;

const Title = styled.h3`
  margin: 0;
  font-size: ${({ $poppedOut }) => ($poppedOut ? '16px' : '14px')};
`;

const Subtle = styled.span`
  font-size: 12px;
  color: ${({ theme }) => theme.colors.textMuted};
  min-width: 0;
  overflow-wrap: anywhere;
`;

const TabBar = styled.div`
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  flex: 0 0 auto;
  min-width: 0;
  width: max-content;
  max-width: 100%;
  align-self: flex-start;
  box-sizing: border-box;
  padding: 2px;
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.md};
  background: rgba(9, 11, 16, 0.62);
  overflow: visible;
  grid-column: 1 / -1;
  margin: 0 0 8px;
  position: relative;
  z-index: 0;

  @media (max-width: 640px) {
    display: grid;
    width: 100%;
    grid-template-columns: 1fr;
    overflow: visible;
  }
`;

const TabButton = styled.button`
  appearance: none;
  box-sizing: border-box;
  flex: 0 0 auto;
  min-width: clamp(72px, 9vw, 92px);
  min-height: 26px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ $active, theme }) => ($active ? theme.colors.accent : 'transparent')};
  background: ${({ $active, theme }) => ($active ? theme.colors.accentMuted : theme.colors.backgroundElevated)};
  color: ${({ $active, theme }) => ($active ? theme.colors.textPrimary : theme.colors.textMuted)};
  padding: 5px 9px;
  font-size: clamp(10px, 0.72vw, 11px);
  font-weight: 700;
  line-height: 1;
  cursor: pointer;
  white-space: nowrap;

  @media (max-width: 640px) {
    width: 100%;
    min-width: 0;
    padding: 9px 10px;
  }

  &:disabled {
    opacity: 0.45;
    cursor: default;
  }
`;

const DockedActionButton = styled(TabButton)`
  border-color: ${({ theme }) => theme.colors.borderSoft};
  background: ${({ theme }) => theme.colors.backgroundElevated};
  color: ${({ theme }) => theme.colors.textPrimary};
  min-width: clamp(72px, 9vw, 92px);

  &:hover {
    border-color: ${({ theme }) => theme.colors.accent};
    background: rgba(45, 212, 191, 0.16);
    color: #eaffff;
  }
`;

const DockedPreviewControls = styled.div`
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  min-width: 0;
  grid-column: 1 / -1;

  ${TabBar} {
    margin: 0;
  }

  ${HeaderActions} {
    margin-left: auto;
  }

  @media (max-width: 640px) {
    align-items: stretch;
    flex-direction: column;

    ${HeaderActions} {
      margin-left: 0;
      justify-content: flex-start;
    }
  }
`;

const EffectiveDescription = styled.span`
  font-size: clamp(12px, 0.95vw, 14px);
  font-weight: 700;
  color: #7dd3fc;
  line-height: 1.35;
  overflow-wrap: anywhere;
`;

const HeaderSummary = styled.div`
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex-wrap: wrap;
`;

const HeaderMetric = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 11px;
  font-weight: 800;
  white-space: nowrap;
`;

const SummarySection = styled.section`
  position: relative;
  z-index: 0;
  display: grid;
  gap: 10px 14px;
  margin-top: 0;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.md};
  padding: 9px 10px;
  background:
    linear-gradient(135deg, rgba(45, 212, 191, 0.1), transparent 46%),
    rgba(11, 15, 23, 0.72);

  @media (min-width: 1180px) {
    grid-template-columns: minmax(300px, 0.72fr) minmax(0, 1.28fr);
    align-items: stretch;
    min-height: 170px;
  }

  @media (min-width: 1500px) {
    grid-template-columns: minmax(420px, 0.76fr) minmax(560px, 1.24fr);
  }
`;

const AmountBlock = styled.div`
  display: grid;
  gap: 6px;
  align-items: start;
  min-width: 0;
`;

const TransactionKind = styled.span`
  width: fit-content;
  border: 1px solid ${({ $isIncome, $isTransfer }) => {
    if ($isTransfer) {
      return 'rgba(45, 212, 191, 0.54)';
    }
    return $isIncome ? 'rgba(34, 197, 94, 0.45)' : 'rgba(249, 115, 115, 0.45)';
  }};
  border-radius: ${({ theme }) => theme.radius.sm};
  background: ${({ $isIncome, $isTransfer }) => {
    if ($isTransfer) {
      return 'rgba(45, 212, 191, 0.14)';
    }
    return $isIncome ? 'rgba(34, 197, 94, 0.12)' : 'rgba(249, 115, 115, 0.12)';
  }};
  color: ${({ $isIncome, $isTransfer, theme }) => {
    if ($isTransfer) {
      return '#ccfbf1';
    }
    return $isIncome ? theme.colors.positive : theme.colors.negative;
  }};
  padding: 3px 7px;
  font-size: 10px;
  font-weight: 800;
  text-transform: uppercase;
`;

const HeroAmount = styled.div`
  color: ${({ $isIncome, theme }) => ($isIncome ? theme.colors.positive : theme.colors.negative)};
  font-size: clamp(28px, 3.3vw, 46px);
  font-weight: 900;
  line-height: 0.98;
  letter-spacing: 0;
  overflow-wrap: anywhere;

  @media (max-width: 760px) {
    font-size: 34px;
  }

  @media (min-width: 980px) {
    font-size: clamp(24px, 2.15vw, 30px);
  }

  @media (min-width: 1320px) {
    font-size: 28px;
  }
`;

const SummaryMetaGrid = styled.div`
  display: grid;
  gap: 0;
  width: 100%;
  justify-content: start;
  justify-self: stretch;
  grid-column: 2;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.sm};
  background: rgba(3, 7, 18, 0.22);
  overflow: hidden;

  > div {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr);
    align-items: baseline;
    gap: 8px;
    min-width: 0;
    padding: 5px 7px;
  }

  > div:nth-child(even) {
    border-left: 1px solid ${({ theme }) => theme.colors.borderSoft};
  }

  > div:nth-child(n + 3) {
    border-top: 1px solid ${({ theme }) => theme.colors.borderSoft};
  }

  > div > :first-child {
    white-space: nowrap;
  }

  > div > :last-child {
    min-width: 0;
    text-align: right;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  @media (min-width: 1180px) {
    justify-self: stretch;
    align-self: start;
  }

  @media (max-width: 760px) {
    grid-template-columns: 1fr;

    > div:nth-child(even) {
      border-left: 0;
    }

    > div + div {
      border-top: 1px solid ${({ theme }) => theme.colors.borderSoft};
    }
  }
`;

const SummarySideColumn = styled.div`
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  grid-template-rows: auto auto minmax(0, 1fr);
  gap: 8px 10px;
  min-width: 0;
  align-content: start;
  align-self: stretch;

  @media (min-width: 1180px) {
    grid-column: 2;
  }
`;

const IdentityBlock = styled.div`
  position: relative;
  display: grid;
  gap: 8px;
  min-width: 0;
  align-content: start;

  @media (min-width: 1180px) {
    padding-right: 14px;
    border-right: 1px solid rgba(125, 211, 252, 0.16);
  }
`;

const IdentityName = styled.div`
  position: relative;
  max-width: 100%;
  color: #7dd3fc;
  font-size: clamp(13px, 1vw, 15px);
  font-weight: 900;
  line-height: 1.2;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;

  &:hover::after {
    content: attr(data-full);
    position: absolute;
    left: 0;
    top: calc(100% + 6px);
    z-index: 50;
    width: max-content;
    max-width: min(72ch, 78vw);
    border: 1px solid rgba(125, 211, 252, 0.38);
    border-radius: ${({ theme }) => theme.radius.sm};
    background: rgba(3, 7, 18, 0.96);
    box-shadow: 0 18px 50px rgba(0, 0, 0, 0.42);
    color: ${({ theme }) => theme.colors.textPrimary};
    padding: 7px 9px;
    font-size: 11px;
    line-height: 1.35;
    white-space: normal;
    overflow-wrap: anywhere;
    pointer-events: none;
  }
`;

const IdentityDate = styled.div`
  display: grid;
  gap: 2px;
  width: fit-content;
  min-width: 0;
`;

const CategoryStack = styled.div`
  display: grid;
  gap: 3px;
  min-width: 0;
`;

const CategoryGroup = styled.div`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 10px;
  font-weight: 850;
  letter-spacing: 0.35px;
  text-transform: uppercase;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
`;

const CategoryTitle = styled.div`
  width: fit-content;
  max-width: 100%;
  border-left: 3px solid ${({ theme }) => theme.colors.accent};
  color: #ccfbf1;
  background: rgba(45, 212, 191, 0.1);
  padding: 5px 8px;
  font-size: clamp(12px, 0.92vw, 14px);
  font-weight: 900;
  line-height: 1.2;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
`;

const LedgerLine = styled.div`
  position: relative;
  display: grid;
  gap: 3px;
  min-width: 0;

  &:hover::after {
    content: attr(data-full);
    position: absolute;
    left: 0;
    top: calc(100% + 6px);
    z-index: 50;
    width: max-content;
    max-width: min(72ch, 78vw);
    border: 1px solid rgba(125, 211, 252, 0.38);
    border-radius: ${({ theme }) => theme.radius.sm};
    background: rgba(3, 7, 18, 0.96);
    box-shadow: 0 18px 50px rgba(0, 0, 0, 0.42);
    color: ${({ theme }) => theme.colors.textPrimary};
    padding: 7px 9px;
    font-size: 11px;
    line-height: 1.35;
    white-space: normal;
    overflow-wrap: anywhere;
    pointer-events: none;
  }
`;

const LedgerValue = styled.span`
  display: block;
  max-width: 100%;
  color: ${({ theme }) => theme.colors.textPrimary};
  font-size: clamp(11px, 0.82vw, 12px);
  line-height: 1.25;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
`;

const SummaryMetaItem = styled.div`
  display: grid;
  gap: 2px;
  min-width: 0;
`;

const SummaryTagsPanel = styled.div`
  display: grid;
  gap: 6px;
  min-width: 0;
  align-self: start;
  grid-column: 1 / -1;
  grid-row: 2;
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.sm};
  background: rgba(3, 7, 18, 0.16);
  padding: 6px 7px;
`;

const SummaryTagList = styled.div`
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
`;

const SummaryEmptyMeta = styled.span`
  width: fit-content;
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.42);
  color: ${({ theme }) => theme.colors.textMuted};
  padding: 4px 8px;
  font-size: 11px;
`;

const MultiSummarySection = styled(SummarySection)`
  @media (min-width: 1100px) {
    grid-template-columns: minmax(150px, 0.45fr) minmax(0, 1fr);
  }
`;

const MultiMetricGrid = styled.div`
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 12px;

  @media (min-width: 1100px) {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
`;

const DescriptionBlock = styled.div`
  display: grid;
  gap: 4px;
`;

const Section = styled.section`
  display: grid;
  gap: 5px;
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.md};
  padding: 8px;
  align-content: start;
  min-width: 0;
  grid-column: ${({ $wide }) => ($wide ? '1 / -1' : 'auto')};
`;

const Field = styled.label`
  display: grid;
  gap: 4px;
  font-size: 11px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const Input = styled.input`
  width: 100%;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.backgroundElevated};
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: 6px 8px;
  font-size: 12px;
`;

const NumberInput = styled(Input)`
  appearance: textfield;

  &::-webkit-outer-spin-button,
  &::-webkit-inner-spin-button {
    appearance: none;
    margin: 0;
  }
`;

const Textarea = styled.textarea`
  width: 100%;
  min-height: 58px;
  min-width: 0;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.backgroundElevated};
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: 6px 8px;
  font-size: 12px;
`;

const JsonTextarea = styled(Textarea)`
  min-height: 260px;
  max-height: 42vh;
  resize: vertical;
  line-height: 1.5;
`;

const MerchantLocationGrid = styled.div`
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 7px;
  grid-column: 1 / -1;

  @media (max-width: 980px) {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  @media (max-width: 640px) {
    grid-template-columns: 1fr;
  }
`;

const MerchantLocationWideField = styled(Field)`
  grid-column: span 2;

  @media (max-width: 640px) {
    grid-column: auto;
  }
`;

const Row = styled.div`
  display: flex;
  gap: 6px;
  align-items: center;
  flex-wrap: wrap;
`;

const CompactSection = styled(Section)`
  @media (min-width: 1180px) {
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: end;
  }
`;

const CategorySection = styled(Section)`
  @media (min-width: 980px) {
    grid-template-columns: minmax(0, 1fr);
  }

  @media (min-width: 1500px) {
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: end;
  }
`;

const TagSection = styled(Section)`
  grid-template-columns: minmax(0, auto) 32px;
  align-items: end;
  justify-content: start;
  gap: 6px;

  @media (max-width: 640px) {
    grid-template-columns: minmax(0, 1fr) 32px;
  }
`;

const TagActionRow = styled.div`
  display: grid;
  grid-template-columns: minmax(0, auto) 32px;
  align-items: end;
  justify-content: start;
  gap: 6px;
  grid-column: 1 / -1;
`;

const CompactWide = styled(CompactSection)`
  @media (min-width: 1100px) {
    grid-column: ${({ $full }) => ($full ? '1 / -1' : 'span 2')};
    grid-template-columns: minmax(0, 1fr) auto;
  }
`;

const SectionMeta = styled.div`
  display: grid;
  gap: 5px;
  grid-column: 1 / -1;
`;

const CheckboxLabel = styled.label`
  display: flex;
  align-items: flex-start;
  gap: 7px;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 11px;
  line-height: 1.35;
  grid-column: 1 / -1;

  input {
    margin-top: 1px;
  }
`;

const MerchantLocationToggle = styled(CheckboxLabel)`
  align-self: end;
  padding: 6px 0;
`;

const Button = styled.button`
  justify-self: start;
  width: fit-content;
  max-width: 100%;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ $danger, theme }) =>
    $danger ? 'rgba(248, 113, 113, 0.62)' : theme.colors.border};
  background: ${({ $danger, $primary, theme }) => {
    if ($danger) {
      return 'rgba(127, 29, 29, 0.42)';
    }
    return $primary ? theme.colors.accent : theme.colors.backgroundElevated;
  }};
  color: ${({ $danger, $primary, theme }) => {
    if ($danger) {
      return '#fecaca';
    }
    return $primary ? '#03231e' : theme.colors.textPrimary;
  }};
  padding: 6px 8px;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.2;
  cursor: pointer;
  white-space: nowrap;

  @media (max-width: 640px) {
    width: 100%;
    justify-self: stretch;
    white-space: normal;
  }

  &:disabled {
    opacity: 0.5;
    cursor: default;
  }
`;

const DangerPrompt = styled.span`
  color: #fecaca;
  font-size: 11px;
  font-weight: 800;
  line-height: 1.2;
`;

const SplitPanel = styled.section`
  grid-column: 1 / -1;
  border: 1px solid rgba(125, 211, 252, 0.22);
  border-radius: ${({ theme }) => theme.radius.md};
  background:
    linear-gradient(135deg, rgba(45, 212, 191, 0.1), transparent 42%),
    rgba(8, 13, 20, 0.84);
  padding: 10px;
  display: grid;
  gap: 10px;
`;

const SplitHeader = styled.div`
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 10px;
  flex-wrap: wrap;
`;

const SplitTitle = styled.div`
  display: grid;
  gap: 3px;
`;

const SplitMetrics = styled.div`
  display: flex;
  gap: 7px;
  flex-wrap: wrap;
  justify-content: flex-end;
`;

const SplitMetric = styled.span`
  border: 1px solid ${({ $bad }) => ($bad ? 'rgba(248, 113, 113, 0.56)' : 'rgba(52, 211, 153, 0.38)')};
  border-radius: ${({ theme }) => theme.radius.sm};
  background: ${({ $bad }) => ($bad ? 'rgba(127, 29, 29, 0.28)' : 'rgba(6, 78, 59, 0.28)')};
  color: ${({ $bad }) => ($bad ? '#fecaca' : '#bbf7d0')};
  padding: 4px 6px;
  font-size: 11px;
  font-weight: 800;
`;

const SplitContextGrid = styled.div`
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 6px;

  @media (max-width: 980px) {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
`;

const SplitLineList = styled.div`
  display: grid;
  gap: 8px;
`;

const SplitLineCard = styled.div`
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.md};
  background: rgba(16, 20, 29, 0.72);
  padding: 8px;
  display: grid;
  gap: 7px;
`;

const SplitLineTop = styled.div`
  display: grid;
  grid-template-columns: 48px minmax(160px, 1.2fr) minmax(110px, 0.5fr) minmax(180px, 1fr) auto;
  gap: 7px;
  align-items: end;

  @media (max-width: 1180px) {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
`;

const SplitLineBottom = styled.div`
  display: grid;
  grid-template-columns: minmax(160px, 0.75fr) minmax(220px, 1.25fr);
  gap: 7px;

  @media (max-width: 900px) {
    grid-template-columns: 1fr;
  }
`;

const SplitIndex = styled.div`
  border: 1px solid rgba(45, 212, 191, 0.34);
  border-radius: ${({ theme }) => theme.radius.sm};
  color: #7dd3fc;
  font-size: 11px;
  font-weight: 900;
  padding: 7px 8px;
  text-align: center;
`;

const Select = styled.select`
  width: 100%;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.backgroundElevated};
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: 7px 8px;
  font-size: 12px;
  min-width: 0;
`;

const SplitStatus = styled.div`
  color: ${({ $error, theme }) => ($error ? '#fecaca' : theme.colors.textMuted)};
  font-size: 12px;
`;

const SplitActions = styled.div`
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
`;

const AddTagButton = styled.button`
  width: 32px;
  height: 32px;
  display: inline-grid;
  place-items: center;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.accent};
  color: #03231e;
  padding: 0;
  font-size: 18px;
  font-weight: 900;
  line-height: 1;
  cursor: pointer;

  &:disabled {
    opacity: 0.5;
    cursor: default;
  }
`;

const CloseButton = styled.button`
  width: 26px;
  height: 26px;
  display: inline-grid;
  place-items: center;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  background: ${({ theme }) => theme.colors.backgroundElevated};
  color: ${({ theme }) => theme.colors.textMuted};
  padding: 0;
  font-size: 16px;
  line-height: 1;
  cursor: pointer;

  &:hover {
    color: ${({ theme }) => theme.colors.textPrimary};
    border-color: ${({ theme }) => theme.colors.border};
  }
`;

const TagList = styled.div`
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
`;

const TagComposerShell = styled.div`
  display: grid;
  gap: 6px;
  width: fit-content;
  max-width: min(100%, 440px);
  min-width: 0;
`;

const TagComposerLabel = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 11px;
`;

const TagComposerBox = styled.div`
  width: fit-content;
  min-width: 180px;
  max-width: 100%;
  min-height: 34px;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.sm};
  background: ${({ theme }) => theme.colors.backgroundElevated};
  padding: 5px;

  &:focus-within {
    border-color: ${({ theme }) => theme.colors.accent};
    box-shadow: 0 0 0 2px rgba(45, 212, 191, 0.12);
  }
`;

const TagPill = styled.span`
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 7px;
  border-radius: 999px;
  border: 1px solid ${({ $special, theme }) =>
    $special ? 'rgba(251, 146, 60, 0.65)' : theme.colors.border};
  background: ${({ $special, theme }) =>
    $special ? 'rgba(251, 146, 60, 0.16)' : theme.colors.backgroundElevated};
  color: ${({ $special, theme }) => ($special ? '#fed7aa' : theme.colors.textPrimary)};
  font-size: 11px;
`;

const DraftTagPill = styled.button`
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-height: 22px;
  border: 1px solid ${({ theme }) => theme.colors.accent};
  border-radius: 999px;
  background: ${({ theme }) => theme.colors.accentMuted};
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: 3px 7px;
  font-size: 11px;
  font-weight: 800;
  cursor: pointer;
`;

const TagEntryInput = styled.input`
  width: 11ch;
  min-width: 8ch;
  max-width: 16ch;
  flex: 0 1 13ch;
  border: 0;
  outline: 0;
  background: transparent;
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: 3px 2px;
  font-size: 12px;
`;

const TagSuggestionList = styled.div`
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  max-width: 440px;
  grid-column: 1 / -1;
`;

const TagSuggestion = styled.button`
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: 999px;
  background: transparent;
  color: ${({ theme }) => theme.colors.textMuted};
  padding: 3px 7px;
  font-size: 11px;
  cursor: pointer;

  &:hover {
    border-color: ${({ theme }) => theme.colors.accent};
    color: ${({ theme }) => theme.colors.textPrimary};
  }
`;

const TagMeta = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
  font-weight: 700;
`;

const SpecialTagPanel = styled.div`
  display: grid;
  gap: 6px;
  grid-column: 1 / -1;
  border: 1px solid rgba(251, 146, 60, 0.45);
  border-radius: ${({ theme }) => theme.radius.md};
  background: rgba(251, 146, 60, 0.08);
  padding: 8px;
`;

const SpecialTagHeader = styled.div`
  display: flex;
  justify-content: space-between;
  gap: 8px;
  align-items: center;
  color: #fed7aa;
  font-size: 11px;
  font-weight: 800;
`;

const QuantityRow = styled.div`
  display: flex;
  align-items: center;
  gap: 7px;
  flex-wrap: wrap;
`;

const QuantityInput = styled(NumberInput)`
  width: 64px;
  text-align: center;
`;

const QuantityControl = styled.div`
  display: inline-flex;
  align-items: center;
  gap: 5px;
`;

const DisclosureButton = styled.button`
  width: 20px;
  height: 20px;
  display: inline-grid;
  place-items: center;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid rgba(251, 146, 60, 0.55);
  background: rgba(251, 146, 60, 0.12);
  color: #fed7aa;
  padding: 0;
  font-size: 10px;
  line-height: 1;
  cursor: pointer;
`;

const QuantityActions = styled.div`
  display: ${({ $open }) => ($open ? 'inline-flex' : 'none')};
  align-items: center;
  gap: 5px;
`;

const TinyButton = styled(Button)`
  width: auto;
  padding: 5px 8px;
  font-size: 11px;
`;

const TagButton = styled.button`
  border: none;
  background: transparent;
  color: ${({ theme }) => theme.colors.negative};
  font-weight: 700;
  cursor: pointer;
  padding: 0;
`;

const ProgressBar = styled.div`
  width: 100%;
  height: 6px;
  border-radius: 999px;
  background: ${({ theme }) => theme.colors.backgroundElevated};
  overflow: hidden;
`;

const ProgressFill = styled.div`
  height: 100%;
  width: ${({ $pct }) => `${$pct}%`};
  background: ${({ theme }) => theme.colors.accent};
  transition: width 100ms linear;
`;

const ErrorList = styled.ul`
  margin: 0;
  padding-left: 18px;
  font-size: 11px;
  color: ${({ theme }) => theme.colors.negative};
`;

const StatusText = styled.div`
  font-size: 11px;
  color: ${({ $tone, theme }) => {
    if ($tone === 'error') {
      return theme.colors.negative;
    }
    if ($tone === 'success') {
      return theme.colors.positive;
    }
    return theme.colors.textMuted;
  }};
`;

const Empty = styled.div`
  font-size: 13px;
  color: ${({ theme }) => theme.colors.textMuted};
  border: 1px dashed ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.md};
  padding: 14px;
`;

const ReferenceGrid = styled.div`
  display: grid;
  gap: 6px;

  @media (min-width: 1320px) {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
`;

const ReferenceItem = styled.div`
  display: grid;
  gap: 3px;
`;

const ReferenceLabel = styled.span`
  font-size: 10px;
  text-transform: uppercase;
  letter-spacing: 0.4px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const ReferenceValue = styled.span`
  font-size: clamp(11px, 0.85vw, 12px);
  color: ${({ theme }) => theme.colors.textPrimary};
  overflow-wrap: anywhere;
`;

const CopyableReferenceValue = styled.button`
  position: relative;
  border: 0;
  background: transparent;
  padding: 0;
  font: inherit;
  font-size: clamp(11px, 0.85vw, 12px);
  color: ${({ theme }) => theme.colors.textPrimary};
  cursor: copy;

  &:hover,
  &:focus-visible {
    color: #cffafe;
  }

  &:focus-visible {
    outline: 1px solid rgba(45, 212, 191, 0.74);
    outline-offset: 2px;
  }

  &:hover::after,
  &:focus-visible::after {
    content: attr(data-full-address);
    position: absolute;
    right: 0;
    top: calc(100% + 6px);
    z-index: 60;
    width: max-content;
    max-width: min(72ch, 60vw);
    border: 1px solid rgba(125, 211, 252, 0.38);
    border-radius: ${({ theme }) => theme.radius.sm};
    background: rgba(3, 7, 18, 0.96);
    box-shadow: 0 18px 50px rgba(0, 0, 0, 0.42);
    color: ${({ theme }) => theme.colors.textPrimary};
    padding: 7px 9px;
    font-size: 11px;
    line-height: 1.35;
    text-align: left;
    white-space: normal;
    overflow-wrap: anywhere;
    pointer-events: none;
  }
`;

const NotesStatusPill = styled.span`
  width: fit-content;
  border: 1px solid rgba(45, 212, 191, 0.36);
  border-radius: 999px;
  background: rgba(45, 212, 191, 0.1);
  color: #ccfbf1;
  padding: 3px 7px;
  font-size: 10px;
  font-weight: 850;
  text-transform: uppercase;
`;

const SummaryNotesPanel = styled.div`
  display: grid;
  gap: 7px;
  min-width: 0;
  align-self: stretch;
  grid-column: 1 / -1;
  grid-row: 3;
`;

const SummaryNotesHeader = styled.div`
  display: flex;
  align-items: center;
  justify-content: flex-start;
  gap: 6px;
  flex-wrap: wrap;
  min-width: 0;
`;

const ReferenceAction = styled.button`
  justify-self: start;
  width: fit-content;
  min-height: 24px;
  border: 1px solid rgba(125, 211, 252, 0.38);
  border-radius: ${({ theme }) => theme.radius.sm};
  background: rgba(14, 165, 233, 0.14);
  color: #bae6fd;
  padding: 5px 9px;
  font-size: 11px;
  font-weight: 850;
  line-height: 1;
  cursor: pointer;

  &:hover {
    border-color: rgba(45, 212, 191, 0.58);
    background: rgba(45, 212, 191, 0.16);
    color: #eaffff;
  }
`;

const ScrollBody = styled.div`
  flex: 1 1 auto;
  min-height: 0;
  min-width: 0;
  overflow-y: auto;
  overflow-x: hidden;
  display: grid;
  gap: ${({ $poppedOut }) => ($poppedOut ? '12px' : '8px')};
  grid-auto-rows: max-content;
  align-content: start;
  align-items: start;
  padding-right: 2px;
  -webkit-overflow-scrolling: touch;

  ${({ $poppedOut }) => (!$poppedOut ? `
    @media (min-width: 1100px) {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }

    @media (min-width: 1320px) {
      grid-template-columns: repeat(3, minmax(0, 1fr));
    }

    @media (min-width: 1500px) {
      grid-template-columns: repeat(4, minmax(0, 1fr));
    }
  ` : `
    grid-template-columns: minmax(0, 1fr);
  `)}

  > ${SummarySection},
  > ${MultiSummarySection} {
    grid-column: 1 / -1;
  }

  ${({ $poppedOut }) => ($poppedOut ? `
    > ${TabBar},
    > ${CompactWide},
    > ${CategorySection},
    > ${TagSection},
    > ${CompactSection},
    > ${Section},
    > ${Empty},
    > ${ReceiptPreviewFrame} {
      grid-column: 1;
    }
  ` : '')}
`;

const ReceiptPreviewFrame = styled.div`
  display: grid;
  justify-items: center;
  min-width: 0;
  grid-column: 1 / -1;

  article {
    width: 100%;
  }
`;

const ModalBackdrop = styled.div`
  position: fixed;
  inset: 0;
  z-index: 40;
  display: grid;
  place-items: center;
  padding: 28px;
  background: rgba(3, 7, 18, 0.72);
`;

const NotesWindow = styled.section`
  width: min(1120px, 94vw);
  height: min(760px, 86vh);
  display: grid;
  grid-template-rows: auto minmax(0, 1fr) auto;
  gap: 10px;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.lg};
  background: ${({ theme }) => theme.colors.backgroundPanel};
  box-shadow: 0 24px 80px rgba(0, 0, 0, 0.55);
  padding: 12px;
`;

const SplitWindow = styled(NotesWindow)`
  width: min(1180px, 96vw);
  height: min(860px, 90vh);
`;

const NotesWindowHeader = styled.header`
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  min-width: 0;
  border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft};
  padding-bottom: 8px;
`;

const NotesWindowTitle = styled.div`
  display: grid;
  gap: 2px;
  min-width: 0;
`;

const ModalTitle = styled.h3`
  margin: 0;
  font-size: 14px;
`;

const NotesModeBar = styled.div`
  display: inline-flex;
  gap: 4px;
  padding: 3px;
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.md};
  background: rgba(9, 11, 16, 0.62);
`;

const NotesModeButton = styled.button`
  appearance: none;
  min-height: 26px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ $active, theme }) => ($active ? theme.colors.accent : 'transparent')};
  background: ${({ $active, theme }) => ($active ? theme.colors.accentMuted : 'transparent')};
  color: ${({ $active, theme }) => ($active ? theme.colors.textPrimary : theme.colors.textMuted)};
  padding: 5px 9px;
  font-size: 11px;
  font-weight: 800;
  line-height: 1;
  cursor: pointer;
`;

const NotesWindowBody = styled.div`
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
`;

const SplitWindowBody = styled(NotesWindowBody)`
  overflow: auto;
  padding-right: 4px;
`;

const NotesPane = styled.div`
  min-height: 0;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  gap: 6px;
`;

const NotesModalTextarea = styled(Textarea)`
  min-height: 12rem;
  height: 100%;
  resize: vertical;
  line-height: 1.45;
  font-family: inherit;
`;

const NotesEditorTextarea = styled(Textarea)`
  min-height: 12rem;
  width: 100%;
  resize: vertical;
  line-height: 1.45;
  font-family: inherit;
  background: rgba(2, 6, 23, 0.72);
  box-shadow: inset 0 0 0 1px rgba(45, 212, 191, 0.05);
`;

const MarkdownPreviewFrame = styled.div`
  min-height: 0;
  overflow: auto;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.sm};
  background: ${({ theme }) => theme.colors.backgroundElevated};
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: 12px;
  font-family: inherit;
  font-size: 13px;
  line-height: 1.55;

  h1,
  h2,
  h3,
  p,
  ul,
  ol,
  pre,
  hr {
    min-width: 0;
  }

  h1 {
    margin: 0 0 12px;
    color: #eaffff;
    font-size: 22px;
    line-height: 1.12;
    font-weight: 900;
  }

  h2 {
    margin: 16px 0 7px;
    color: #ccfbf1;
    font-size: 17px;
    line-height: 1.18;
    font-weight: 850;
  }

  h3 {
    margin: 14px 0 6px;
    color: #bae6fd;
    font-size: 15px;
    line-height: 1.22;
    font-weight: 800;
  }

  p {
    margin: 7px 0 12px;
  }

  ul,
  ol {
    margin: 6px 0 13px 18px;
    padding-left: 12px;
  }

  li {
    margin: 4px 0;
  }

  strong {
    color: #eaffff;
    font-weight: 900;
  }

  em {
    color: #bae6fd;
  }

  a {
    color: #67e8f9;
    text-decoration-color: rgba(103, 232, 249, 0.46);
  }

  hr {
    border: 0;
    border-top: 1px solid rgba(120, 255, 230, 0.18);
    margin: 16px 0;
  }

  code {
    border: 1px solid ${({ theme }) => theme.colors.borderSoft};
    border-radius: ${({ theme }) => theme.radius.sm};
    background: rgba(0, 0, 0, 0.24);
    padding: 1px 4px;
  }

  pre {
    overflow: auto;
    border: 1px solid ${({ theme }) => theme.colors.borderSoft};
    border-radius: ${({ theme }) => theme.radius.sm};
    background: rgba(2, 6, 23, 0.64);
    padding: 10px;
    line-height: 1.45;
    white-space: pre-wrap;
  }
`;

const EditorNotePreview = styled(MarkdownPreviewFrame)`
  max-height: 144px;
  overflow: hidden;
  position: relative;
  padding: 10px;
  font-size: 12px;

  &::after {
    content: "";
    position: absolute;
    left: 0;
    right: 0;
    bottom: 0;
    height: 32px;
    background: linear-gradient(
      to bottom,
      rgba(16, 20, 29, 0),
      ${({ theme }) => theme.colors.backgroundElevated}
    );
    pointer-events: none;
  }
`;

const SummaryNotesPreview = styled(EditorNotePreview)`
  max-height: 126px;
  min-height: 68px;
  height: 100%;
  border-color: rgba(45, 212, 191, 0.16);
  background:
    linear-gradient(135deg, rgba(45, 212, 191, 0.075), transparent 52%),
    rgba(2, 6, 23, 0.42);
  padding: 9px 10px;
  font-size: 11px;

  h1 {
    font-size: 15px;
    margin-bottom: 6px;
  }

  h2 {
    font-size: 13px;
    margin: 8px 0 4px;
  }

  h3,
  p,
  li {
    font-size: 11px;
  }

  p {
    margin: 4px 0 7px;
  }
`;

const NotesWindowFooter = styled.footer`
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  border-top: 1px solid ${({ theme }) => theme.colors.borderSoft};
  padding-top: 8px;
`;

function normalizeNullableText(value) {
  const normalized = String(value || '').trim();
  return normalized.length > 0 ? normalized : null;
}

async function copyTextToClipboard(text) {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return;
    } catch {
      // Fall through to the selection-based copy path below.
    }
  }

  const textarea = document.createElement('textarea');
  textarea.value = text;
  textarea.setAttribute('readonly', '');
  textarea.style.position = 'fixed';
  textarea.style.top = '-1000px';
  textarea.style.left = '-1000px';
  document.body.appendChild(textarea);
  textarea.select();

  try {
    const didCopy = document.execCommand('copy');
    if (!didCopy) {
      throw new Error('Unable to copy address.');
    }
  } finally {
    document.body.removeChild(textarea);
  }
}

function compactLocationText(transaction) {
  const city = normalizeNullableText(transaction?.location_city);
  const state = normalizeNullableText(transaction?.location_state);
  const zipcode = normalizeNullableText(transaction?.location_zipcode);
  const country = normalizeNullableText(transaction?.location_country);
  const rawCoordinates = normalizeNullableText(transaction?.location_raw_coordinates);
  const latitude = normalizeNullableText(transaction?.location_latitude);
  const longitude = normalizeNullableText(transaction?.location_longitude);
  const coordinateText = rawCoordinates || (latitude && longitude ? `${latitude}, ${longitude}` : null);
  const cityState = [city, state].filter(Boolean).join(', ');
  const placeParts = [cityState, zipcode, country].filter(Boolean);

  if (placeParts.length > 0 && coordinateText) {
    return `${placeParts.join(' ')} | ${coordinateText}`;
  }
  if (placeParts.length > 0) {
    return placeParts.join(' ');
  }
  return coordinateText;
}

function locationGlanceText(transaction) {
  const city = normalizeNullableText(transaction?.location_city);
  const state = normalizeNullableText(transaction?.location_state);
  const cityState = [city, state].filter(Boolean).join(', ');

  return cityState || compactLocationText(transaction);
}

function physicalAddressText(transaction) {
  const address = normalizeNullableText(transaction?.location_address);
  const city = normalizeNullableText(transaction?.location_city);
  const state = normalizeNullableText(transaction?.location_state);
  const zipcode = normalizeNullableText(transaction?.location_zipcode);
  const country = normalizeNullableText(transaction?.location_country);
  const cityState = [city, state].filter(Boolean).join(', ');
  const cityStateZip = [cityState, zipcode].filter(Boolean).join(' ');
  const addressParts = [address, cityStateZip, country].filter(Boolean);

  return addressParts.length > 0 ? addressParts.join(', ') : null;
}

function merchantLocationSummary(transaction, privacyModeEnabled) {
  if (!transaction) {
    return {
      merchant: null,
      location: null,
      fullAddress: null,
      hasData: false,
      title: 'No merchant/location overlay',
    };
  }

  if (privacyModeEnabled && hasPrivateTags(transaction)) {
    return {
      merchant: 'Private merchant',
      location: 'Private location',
      fullAddress: null,
      hasData: true,
      title: 'Private merchant and location',
    };
  }

  const merchant = normalizeNullableText(transaction.merchant);
  const isOnline = Boolean(transaction.is_online);
  const locationName = normalizeNullableText(transaction.location_name);
  const glanceLocation = locationGlanceText(transaction);
  const fullAddress = isOnline ? null : physicalAddressText(transaction);
  const fallbackLocation = [locationName, fullAddress || glanceLocation].filter(Boolean).join(' - ');
  const location = isOnline ? 'online' : glanceLocation || fallbackLocation;
  const hasData = Boolean(merchant || location);
  const titleLocation = isOnline ? location : fullAddress || fallbackLocation || location;

  return {
    merchant,
    location,
    fullAddress,
    hasData,
    title: [merchant, titleLocation].filter(Boolean).join(' | ') || 'No merchant/location overlay',
  };
}

const MERCHANT_LOCATION_FIELDS = [
  'merchant',
  'is_online',
  'location_name',
  'location_address',
  'location_city',
  'location_state',
  'location_zipcode',
  'location_country',
  'location_raw_coordinates',
  'location_latitude',
  'location_longitude',
];

function buildMerchantLocationDraft(transaction) {
  return {
    merchant: transaction?.merchant || '',
    is_online: Boolean(transaction?.is_online),
    location_name: transaction?.location_name || '',
    location_address: transaction?.location_address || '',
    location_city: transaction?.location_city || '',
    location_state: transaction?.location_state || '',
    location_zipcode: transaction?.location_zipcode || '',
    location_country: transaction?.location_country || '',
    location_raw_coordinates: transaction?.location_raw_coordinates || '',
    location_latitude: transaction?.location_latitude || '',
    location_longitude: transaction?.location_longitude || '',
  };
}

function buildMerchantLocationPayload(draft) {
  const isOnline = Boolean(draft.is_online);
  return MERCHANT_LOCATION_FIELDS.reduce((payload, fieldName) => {
    if (fieldName === 'is_online') {
      payload[fieldName] = isOnline;
      return payload;
    }
    if (isOnline && fieldName !== 'merchant') {
      payload[fieldName] = null;
      return payload;
    }
    payload[fieldName] = normalizeNullableText(draft[fieldName]);
    return payload;
  }, {});
}

function merchantLocationPayloadChanged(payload, transaction) {
  return MERCHANT_LOCATION_FIELDS.some((fieldName) => {
    const currentValue = fieldName === 'is_online'
      ? Boolean(transaction?.[fieldName])
      : normalizeNullableText(transaction?.[fieldName]);
    return payload[fieldName] !== currentValue;
  });
}

function createEditorDraft(selectionKey) {
  return {
    selectionKey,
    customDescriptionInput: '',
    categoryId: null,
    addTagsInput: '',
    monsterQuantityInput: '',
    monsterQuantityActionsOpen: false,
    merchantLocationInput: null,
    applyMerchantToOriginalDescription: false,
    applyMerchantToCustomDescription: false,
    notesInput: '',
    receiptJsonInput: '',
    applyCustomNameAsAlias: false,
  };
}

function flattenTaxonomyGroups(groups = []) {
  return groups.flatMap((group) =>
    (group.categories || []).map((category) => ({
      ...category,
      group_id: group.group_id,
      group_name: group.group_name,
    })),
  );
}

function formatSplitInputAmount(value) {
  const amount = Number(value || 0);
  return Number.isFinite(amount) ? amount.toFixed(2) : '0.00';
}

function tagNamesFromValues(values = []) {
  return values
    .map((value) => (typeof value === 'string' ? value : value?.name))
    .filter(Boolean)
    .join(', ');
}

function createSplitDraftFromTransaction(transaction) {
  const amountText = formatSplitInputAmount(transaction?.amount || 0);
  return [
    {
      id: null,
      idx: 1,
      description: transaction?.effective_description || transaction?.description || '',
      amount: amountText,
      categoryId: transaction?.category_id || '',
      tagsInput: tagNamesFromValues(transaction?.tags || []),
      note: transaction?.effective_notes || '',
    },
    {
      id: null,
      idx: 2,
      description: transaction?.effective_description || transaction?.description || '',
      amount: '',
      categoryId: transaction?.category_id || '',
      tagsInput: tagNamesFromValues(transaction?.tags || []),
      note: transaction?.effective_notes || '',
    },
  ];
}

function createSplitDraftFromGroup(group, transaction) {
  if (!group?.items?.length) {
    return createSplitDraftFromTransaction(transaction);
  }
  return group.items.map((item, index) => ({
    id: item.id || null,
    idx: item.idx || index + 1,
    description: item.description || '',
    amount: formatSplitInputAmount(item.amount),
    categoryId: item.category_id || '',
    tagsInput: tagNamesFromValues(item.tags || []),
    note: item.note || '',
  }));
}

function normalizeSplitDraftRows(rows) {
  return rows.map((row, index) => ({
    ...row,
    idx: index + 1,
  }));
}

function parseSplitDraftAmount(value) {
  const amount = Number(String(value || '').trim());
  return Number.isFinite(amount) ? amount : 0;
}

function buildSplitItemsForApi(rows) {
  return normalizeSplitDraftRows(rows)
    .map((row) => ({
      idx: row.idx,
      description: normalizeNullableText(row.description),
      amount: Number(parseSplitDraftAmount(row.amount).toFixed(2)),
    }))
    .filter((item) => item.amount !== 0);
}

function amountSignIsValid(parentAmount, amount) {
  if (amount === 0) {
    return true;
  }
  return parentAmount > 0 ? amount > 0 : amount < 0;
}

function formatJson(value) {
  return JSON.stringify(value, null, 2);
}

function getErrorMessage(error) {
  if (error instanceof ApiError && error.message) {
    return error.message;
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return 'Unknown error';
}

function getReceiptSaveErrorMessage(error) {
  if (error instanceof ApiError && error.status === 404) {
    return 'Receipt save endpoint was not found. Restart the backend so the receipt API is available.';
  }
  return getErrorMessage(error);
}

function currentCategoryText(transaction, privacyModeEnabled) {
  return getPrivacyCategoryPath(transaction, privacyModeEnabled);
}

function categoryParts(transaction, privacyModeEnabled) {
  const text = currentCategoryText(transaction, privacyModeEnabled);
  const [group, ...categoryPartsValue] = String(text || '').split('/').map((part) => part.trim());
  return {
    group: group || 'Uncategorized',
    category: categoryPartsValue.join(' / ') || group || 'Uncategorized',
    text,
  };
}

function transactionKindLabel(transaction) {
  if (transaction.is_transfer || transaction.category_is_transfer) {
    return 'Transfer';
  }
  return transaction.amount >= 0 ? 'Income' : 'Expense';
}

function selectedDateRangeText(transactions) {
  const dates = transactions
    .map((transaction) => transaction.date)
    .filter(Boolean)
    .sort();

  if (dates.length === 0) {
    return 'No dates';
  }

  const firstDate = dates[0];
  const lastDate = dates[dates.length - 1];
  return firstDate === lastDate ? firstDate : `${firstDate} - ${lastDate}`;
}

function summarizeMarkdown(markdownText) {
  const lines = String(markdownText || '')
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);

  const firstContentLine = lines.find((line) =>
    !line.startsWith('```')
    && !/^(-{3,}|\*{3,}|_{3,})$/.test(line)
    && !/^\s*[-*]\s+$/.test(line)
  );

  if (!firstContentLine) {
    return '';
  }

  return firstContentLine
    .replace(/^#{1,6}\s+/, '')
    .replace(/^\s*[-*]\s+/, '')
    .replace(/^\s*\d+\.\s+/, '')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/\*([^*]+)\*/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\[([^\]]+)\]\(https?:\/\/[^)\s]+\)/g, '$1')
    .trim();
}

function renderInlineMarkdown(text, keyPrefix) {
  const parts = [];
  const pattern = /(`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*|\[[^\]]+\]\(https?:\/\/[^)\s]+\))/g;
  let lastIndex = 0;
  let match;

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push(text.slice(lastIndex, match.index));
    }

    const token = match[0];
    const key = `${keyPrefix}-${match.index}`;
    if (token.startsWith('`')) {
      parts.push(<code key={key}>{token.slice(1, -1)}</code>);
    } else if (token.startsWith('**')) {
      parts.push(<strong key={key}>{token.slice(2, -2)}</strong>);
    } else if (token.startsWith('*')) {
      parts.push(<em key={key}>{token.slice(1, -1)}</em>);
    } else {
      const linkMatch = token.match(/^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/);
      parts.push(
        <a key={key} href={linkMatch[2]} target="_blank" rel="noreferrer">
          {linkMatch[1]}
        </a>,
      );
    }
    lastIndex = pattern.lastIndex;
  }

  if (lastIndex < text.length) {
    parts.push(text.slice(lastIndex));
  }

  return parts;
}

function renderMarkdown(markdownText) {
  const lines = String(markdownText || '').split(/\r?\n/);
  const blocks = [];
  let index = 0;

  while (index < lines.length) {
    const line = lines[index];
    if (!line.trim()) {
      index += 1;
      continue;
    }

    if (line.trim().startsWith('```')) {
      const codeLines = [];
      index += 1;
      while (index < lines.length && !lines[index].trim().startsWith('```')) {
        codeLines.push(lines[index]);
        index += 1;
      }
      index += 1;
      blocks.push(
        <pre key={`code-${index}`}>
          <code>{codeLines.join('\n')}</code>
        </pre>,
      );
      continue;
    }

    if (/^(-{3,}|\*{3,}|_{3,})$/.test(line.trim())) {
      blocks.push(<hr key={`hr-${index}`} />);
      index += 1;
      continue;
    }

    const heading = line.match(/^(#{1,3})\s+(.+)$/);
    if (heading) {
      const HeadingTag = `h${heading[1].length}`;
      blocks.push(
        <HeadingTag key={`heading-${index}`}>
          {renderInlineMarkdown(heading[2], `heading-${index}`)}
        </HeadingTag>,
      );
      index += 1;
      continue;
    }

    if (/^\s*\d+\.\s+/.test(line)) {
      const items = [];
      while (index < lines.length && /^\s*\d+\.\s+/.test(lines[index])) {
        items.push(lines[index].replace(/^\s*\d+\.\s+/, ''));
        index += 1;
      }
      blocks.push(
        <ol key={`ordered-list-${index}`}>
          {items.map((item, itemIndex) => (
            <li key={`${index}-${itemIndex}`}>
              {renderInlineMarkdown(item, `oli-${index}-${itemIndex}`)}
            </li>
          ))}
        </ol>,
      );
      continue;
    }

    if (/^\s*[-*]\s+/.test(line)) {
      const items = [];
      while (index < lines.length && /^\s*[-*]\s+/.test(lines[index])) {
        items.push(lines[index].replace(/^\s*[-*]\s+/, ''));
        index += 1;
      }
      blocks.push(
        <ul key={`list-${index}`}>
          {items.map((item, itemIndex) => (
            <li key={`${index}-${itemIndex}`}>
              {renderInlineMarkdown(item, `li-${index}-${itemIndex}`)}
            </li>
          ))}
        </ul>,
      );
      continue;
    }

    const paragraphLines = [line];
    index += 1;
    while (
      index < lines.length
      && lines[index].trim()
      && !lines[index].trim().startsWith('```')
      && !/^(#{1,3})\s+/.test(lines[index])
      && !/^\s*[-*]\s+/.test(lines[index])
    ) {
      paragraphLines.push(lines[index]);
      index += 1;
    }
    blocks.push(
      <p key={`paragraph-${index}`}>
        {renderInlineMarkdown(paragraphLines.join('\n'), `paragraph-${index}`)}
      </p>,
    );
  }

  return blocks.length > 0 ? blocks : <p>No notes yet.</p>;
}

function MarkdownPreview({ children, compact = false, summary = false }) {
  const Frame = summary ? SummaryNotesPreview : compact ? EditorNotePreview : MarkdownPreviewFrame;
  return <Frame>{renderMarkdown(children)}</Frame>;
}

function TagComposer({ value, disabled, onChange, onSearchChange }) {
  const [entry, setEntry] = useState('');
  const tags = useMemo(() => parseTagInput(value), [value]);
  const normalizedTagSet = useMemo(
    () => new Set(tags.map((tag) => normalizeTagName(tag))),
    [tags],
  );

  const setTags = (nextTags) => {
    onChange(nextTags.join(', '));
  };

  const setEntryValue = (nextEntry) => {
    setEntry(nextEntry);
    onSearchChange(nextEntry.trim());
  };

  const addTagsFromText = (text) => {
    const nextNames = parseTagInput(text).filter(
      (tag) => !normalizedTagSet.has(normalizeTagName(tag)),
    );
    if (nextNames.length === 0) {
      setEntryValue('');
      return;
    }
    setTags([...tags, ...nextNames]);
    setEntryValue('');
  };

  const removeTag = (tagName) => {
    setTags(tags.filter((tag) => normalizeTagName(tag) !== normalizeTagName(tagName)));
  };

  return (
    <TagComposerShell>
      <TagComposerLabel>Add tags</TagComposerLabel>
      <TagComposerBox>
        {tags.map((tag) => (
          <DraftTagPill
            key={tag}
            type="button"
            disabled={disabled}
            onClick={() => removeTag(tag)}
            aria-label={`Remove ${tag}`}
          >
            {tag}
            <span>x</span>
          </DraftTagPill>
        ))}
        <TagEntryInput
          value={entry}
          disabled={disabled}
          aria-label="Add tag"
          onChange={(event) => {
            const nextValue = event.target.value;
            if (nextValue.includes(',')) {
              addTagsFromText(nextValue);
              return;
            }
            setEntryValue(nextValue);
          }}
          onKeyDown={(event) => {
            if (['Enter', ',', 'Tab'].includes(event.key) && entry.trim()) {
              event.preventDefault();
              addTagsFromText(entry);
            }
            if (event.key === 'Backspace' && !entry && tags.length > 0) {
              removeTag(tags[tags.length - 1]);
            }
          }}
          onBlur={() => {
            if (entry.trim()) {
              addTagsFromText(entry);
            }
          }}
        />
      </TagComposerBox>
    </TagComposerShell>
  );
}

export function TransactionEditorPanel({
  selectedTransactions,
  taxonomyGroups,
  batchState,
  isBusy,
  onApplyCustomDescription,
  onApplyDescriptionAlias,
  onApplyCategory,
  onAddTags,
  onSetMetadata,
  onSetMerchantLocation,
  onClearMerchantLocation,
  onRemoveSingleTag,
  onSetNotes,
  onClearNotes,
  onReceiptSaved,
  onInvalidCategory,
  isCollapsed = false,
  onCollapse,
  onExpand,
  poppedOutOnly = false,
  onRequestClose,
  privacyModeEnabled = false,
}) {
  const queryClient = useQueryClient();
  const activeTransaction = selectedTransactions[0] || null;
  const selectedIds = useMemo(
    () => selectedTransactions.map((transaction) => transaction.id),
    [selectedTransactions],
  );
  const selectionKey = useMemo(() => selectedIds.join(','), [selectedIds]);
  const [editorDraft, setEditorDraft] = useState(() => createEditorDraft(''));
  const [activeTabState, setActiveTabState] = useState({ selectionKey: '', tab: 'details' });
  const [receiptStatusState, setReceiptStatusState] = useState({
    selectionKey: '',
    tone: 'muted',
    message: '',
  });
  const [merchantLocationStatusState, setMerchantLocationStatusState] = useState({
    selectionKey: '',
    tone: 'muted',
    message: '',
  });
  const [tagSearchInput, setTagSearchInput] = useState('');
  const [tagComposerClearToken, setTagComposerClearToken] = useState(0);
  const [isNotesWindowOpen, setIsNotesWindowOpen] = useState(false);
  const [inlineNotesMode, setInlineNotesMode] = useState('preview');
  const [notesMode, setNotesMode] = useState('preview');
  const [confirmClearNotes, setConfirmClearNotes] = useState(false);
  const [isEditorPoppedOut, setIsEditorPoppedOut] = useState(poppedOutOnly);
  const [isSplitWindowOpen, setIsSplitWindowOpen] = useState(false);
  const [splitRowsState, setSplitRowsState] = useState({ transactionId: null, rows: [] });
  const [splitError, setSplitError] = useState('');
  const [splitBusy, setSplitBusy] = useState(false);
  const activeDraft =
    editorDraft.selectionKey === selectionKey ? editorDraft : createEditorDraft(selectionKey);
  const activeTab =
    activeTabState.selectionKey === selectionKey ? activeTabState.tab : 'details';
  const receiptStatus =
    receiptStatusState.selectionKey === selectionKey
      ? receiptStatusState
      : { tone: 'muted', message: '' };
  const merchantLocationStatus =
    merchantLocationStatusState.selectionKey === selectionKey
      ? merchantLocationStatusState
      : { tone: 'muted', message: '' };

  useEffect(() => {
    if (poppedOutOnly) {
      setIsEditorPoppedOut(true);
    }
  }, [poppedOutOnly, selectionKey]);

  const setDraftField = (fieldName, value) => {
    if (fieldName === 'notesInput') {
      setConfirmClearNotes(false);
    }
    setEditorDraft((currentDraft) => ({
      ...(currentDraft.selectionKey === selectionKey
        ? currentDraft
        : createEditorDraft(selectionKey)),
      [fieldName]: value,
    }));
  };

  const customDescriptionInput = activeDraft.customDescriptionInput;
  const categoryId = activeDraft.categoryId;
  const addTagsInput = activeDraft.addTagsInput;
  const monsterQuantityInput = activeDraft.monsterQuantityInput;
  const monsterQuantityActionsOpen = activeDraft.monsterQuantityActionsOpen;
  const notesInput = activeDraft.notesInput;
  const applyCustomNameAsAlias = activeDraft.applyCustomNameAsAlias;
  const applyMerchantToOriginalDescription = activeDraft.applyMerchantToOriginalDescription;
  const applyMerchantToCustomDescription = activeDraft.applyMerchantToCustomDescription;

  const suggestionQueryText = useDebouncedValue(tagSearchInput.trim(), 250);
  const tagsQuery = useQuery({
    queryKey: ['tags', 'search', suggestionQueryText],
    queryFn: ({ signal }) => searchTags({ q: suggestionQueryText, signal }),
    enabled: suggestionQueryText.length > 0,
    staleTime: 30_000,
  });
  const tagSuggestions = useMemo(
    () => {
      const rows = tagsQuery.data || [];
      if (!privacyModeEnabled) {
        return rows;
      }
      return rows.filter((tag) => !isPrivateTagName(tag.name));
    },
    [privacyModeEnabled, tagsQuery.data],
  );
  const hasSelection = selectedTransactions.length > 0;
  const isSingle = selectedTransactions.length === 1;
  const activeTransactionIsPrivate = isSingle && hasPrivateTags(activeTransaction);
  const hidePrivateReceiptDetails = privacyModeEnabled && activeTransactionIsPrivate;
  const activeDisplayDescription = activeTransaction
    ? getPrivacyDisplayDescription(activeTransaction, privacyModeEnabled)
    : '';
  const activeCategoryParts = activeTransaction
    ? categoryParts(activeTransaction, privacyModeEnabled)
    : { group: '', category: '', text: '' };
  const activeDisplayTags = activeTransaction
    ? getPrivacyTags(activeTransaction.tags, privacyModeEnabled)
    : [];
  const activeMerchantLocation = merchantLocationSummary(activeTransaction, privacyModeEnabled);
  const merchantLocationInput =
    activeDraft.merchantLocationInput || buildMerchantLocationDraft(activeTransaction);
  const merchantLocationIsOnline = Boolean(merchantLocationInput.is_online);
  const merchantLocationPayload = buildMerchantLocationPayload(merchantLocationInput);
  const canApplyMerchantToCustomDescription = Boolean(
    normalizeNullableText(activeTransaction?.effective_description)
      && normalizeNullableText(activeTransaction?.effective_description)
        !== normalizeNullableText(activeTransaction?.description),
  );
  const merchantBulkApplySelected = Boolean(
    merchantLocationPayload.merchant
      && (
        applyMerchantToOriginalDescription
        || (applyMerchantToCustomDescription && canApplyMerchantToCustomDescription)
      ),
  );
  const merchantLocationChanged =
    isSingle && merchantLocationPayloadChanged(merchantLocationPayload, activeTransaction);
  const hasMerchantLocationOverlay = isSingle && MERCHANT_LOCATION_FIELDS.some(
    (fieldName) => (
      fieldName === 'is_online'
        ? Boolean(activeTransaction?.[fieldName])
        : normalizeNullableText(activeTransaction?.[fieldName]) !== null
    ),
  );
  const activeTransactionId = isSingle ? activeTransaction.id : null;
  const categoryOptions = useMemo(
    () => flattenTaxonomyGroups(taxonomyGroups),
    [taxonomyGroups],
  );
  const selectedSummary = useMemo(() => {
    const amounts = selectedTransactions.map((transaction) => Number(transaction.amount || 0));
    const netAmount = amounts.reduce((sum, amount) => sum + amount, 0);
    const inflowAmount = amounts
      .filter((amount) => amount > 0)
      .reduce((sum, amount) => sum + amount, 0);
    const outflowAmount = amounts
      .filter((amount) => amount < 0)
      .reduce((sum, amount) => sum + amount, 0);
    const accountCount = new Set(
      selectedTransactions.map((transaction) => transaction.account).filter(Boolean),
    ).size;

    return {
      count: selectedTransactions.length,
      dateRange: selectedDateRangeText(selectedTransactions),
      netAmount,
      inflowAmount,
      outflowAmount,
      accountCount,
    };
  }, [selectedTransactions]);
  const receiptQuery = useQuery({
    queryKey: ['transactions', activeTransactionId, 'receipt'],
    queryFn: async ({ signal }) => {
      try {
        return await getTransactionReceipt(activeTransactionId, { signal });
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) {
          return null;
        }
        throw error;
      }
    },
    enabled: Boolean(activeTransactionId),
    retry: false,
  });
  const splitQuery = useQuery({
    queryKey: ['transactions', activeTransactionId, 'splits'],
    queryFn: ({ signal }) => getTransactionSplits(activeTransactionId, { signal }),
    enabled: Boolean(activeTransactionId),
    retry: false,
  });
  const splitGroup = splitQuery.data || null;
  const splitRows =
    splitRowsState.transactionId === activeTransactionId
      ? splitRowsState.rows
      : createSplitDraftFromGroup(splitGroup, activeTransaction);
  const splitStatus = splitGroup?.status || null;
  const splitIsFinal = splitStatus === 'final';
  const splitHasSavedRows = Boolean(splitGroup?.items?.length);
  const splitAllocatedAmount = splitRows.reduce(
    (sum, row) => sum + parseSplitDraftAmount(row.amount),
    0,
  );
  const splitRemainingAmount = Number(((activeTransaction?.amount || 0) - splitAllocatedAmount).toFixed(2));
  const splitIsBalanced = Math.abs(splitRemainingAmount) < 0.005;
  const splitSignIsValid = splitRows.every((row) =>
    amountSignIsValid(activeTransaction?.amount || 0, parseSplitDraftAmount(row.amount)));
  const splitPersistableItems = buildSplitItemsForApi(splitRows);
  const canSaveSplitDraft =
    isSingle && !splitIsFinal && splitPersistableItems.length >= 1 && splitSignIsValid;
  const canFinalizeSplit =
    isSingle
    && !splitIsFinal
    && splitPersistableItems.length >= 2
    && splitIsBalanced
    && splitSignIsValid;

  useEffect(() => {
    if (!activeTransactionId || splitQuery.isLoading) {
      return;
    }
    setSplitRowsState({
      transactionId: activeTransactionId,
      rows: createSplitDraftFromGroup(splitGroup, activeTransaction),
    });
    setSplitError('');
  }, [activeTransactionId, activeTransaction, splitGroup, splitQuery.isLoading]);

  useEffect(() => {
    if (!isSingle) {
      setIsSplitWindowOpen(false);
    }
  }, [isSingle]);

  const updateSplitRow = (rowIndex, patch) => {
    setSplitError('');
    setSplitRowsState((current) => {
      const currentRows =
        current.transactionId === activeTransactionId
          ? current.rows
          : createSplitDraftFromGroup(splitGroup, activeTransaction);
      return {
        transactionId: activeTransactionId,
        rows: currentRows.map((row, index) => (index === rowIndex ? { ...row, ...patch } : row)),
      };
    });
  };

  const addSplitDraftLine = () => {
    setSplitRowsState((current) => {
      const currentRows =
        current.transactionId === activeTransactionId
          ? current.rows
          : createSplitDraftFromGroup(splitGroup, activeTransaction);
      return {
        transactionId: activeTransactionId,
        rows: normalizeSplitDraftRows([
          ...currentRows,
          {
            id: null,
            idx: currentRows.length + 1,
            description: activeTransaction?.effective_description || activeTransaction?.description || '',
            amount: '',
            categoryId: activeTransaction?.category_id || '',
            tagsInput: tagNamesFromValues(activeTransaction?.tags || []),
            note: activeTransaction?.effective_notes || '',
          },
        ]),
      };
    });
  };

  const removeSplitDraftLine = (rowIndex) => {
    setSplitRowsState((current) => {
      const currentRows =
        current.transactionId === activeTransactionId
          ? current.rows
          : createSplitDraftFromGroup(splitGroup, activeTransaction);
      return {
        transactionId: activeTransactionId,
        rows: normalizeSplitDraftRows(currentRows.filter((_, index) => index !== rowIndex)),
      };
    });
  };

  const refreshAfterSplitMutation = async () => {
    await splitQuery.refetch();
    await queryClient.invalidateQueries({ queryKey: ['transactions', 'list'] });
    await queryClient.invalidateQueries({ queryKey: ['transactions', 'count'] });
  };

  const saveSplitDraft = async ({ finalize = false } = {}) => {
    if (!activeTransactionId) {
      return;
    }
    if (finalize && !canFinalizeSplit) {
      setSplitError('Finalize is disabled until at least two non-zero lines balance exactly.');
      return;
    }
    if (!finalize && !canSaveSplitDraft) {
      setSplitError('Add at least one non-zero split line with the same sign as the parent.');
      return;
    }

    setSplitBusy(true);
    setSplitError('');
    try {
      const savedGroup = await replaceTransactionSplits(activeTransactionId, {
        items: splitPersistableItems,
        status: finalize ? 'final' : 'draft',
      });
      const savedByIdx = new Map((savedGroup.items || []).map((item) => [item.idx, item]));
      for (const row of normalizeSplitDraftRows(splitRows)) {
        const saved = savedByIdx.get(row.idx);
        if (!saved?.id) {
          continue;
        }
        if (row.categoryId && Number(row.categoryId) !== Number(saved.category_id || 0)) {
          await updateTransactionSplitCategory(activeTransactionId, saved.id, Number(row.categoryId));
        }
        await replaceTransactionSplitTags(
          activeTransactionId,
          saved.id,
          parseTagInput(row.tagsInput),
        );
        await updateTransactionSplitNote(activeTransactionId, saved.id, row.note || null);
      }
      if (finalize && savedGroup.status !== 'final') {
        await finalizeTransactionSplits(activeTransactionId);
      }
      await refreshAfterSplitMutation();
    } catch (error) {
      setSplitError(getErrorMessage(error));
    } finally {
      setSplitBusy(false);
    }
  };

  const mutateFinalSplitLifecycle = async (action) => {
    if (!activeTransactionId) {
      return;
    }
    setSplitBusy(true);
    setSplitError('');
    try {
      const result = action === 'unsplit'
        ? await unsplitTransaction(activeTransactionId)
        : await resetTransactionSplit(activeTransactionId);
      await refreshAfterSplitMutation();
      setSplitError(result?.message || '');
    } catch (error) {
      setSplitError(getErrorMessage(error));
    } finally {
      setSplitBusy(false);
    }
  };

  const deleteSavedSplitLine = async (row, index) => {
    if (!row.id) {
      removeSplitDraftLine(index);
      return;
    }
    setSplitBusy(true);
    setSplitError('');
    try {
      await deleteTransactionSplitItem(activeTransactionId, row.id);
      await refreshAfterSplitMutation();
    } catch (error) {
      setSplitError(getErrorMessage(error));
    } finally {
      setSplitBusy(false);
    }
  };
  const savedReceipt = receiptQuery.data?.receipt || null;
  const receiptJsonInput = activeDraft.receiptJsonInput || (savedReceipt ? formatJson(savedReceipt) : '');
  const normalizedCustomDescriptionInput = normalizeNullableText(customDescriptionInput);
  const addTagNames = useMemo(() => parseTagInput(addTagsInput), [addTagsInput]);
  const tagMatchOptions = useMemo(() => {
    if (!suggestionQueryText) {
      return [];
    }
    const selectedTagNames = new Set(addTagNames.map((tag) => normalizeTagName(tag)));
    return tagSuggestions
      .filter((tag) => !selectedTagNames.has(normalizeTagName(tag.name)))
      .slice(0, 4);
  }, [addTagNames, suggestionQueryText, tagSuggestions]);
  const selectedMonsterTag = selectedTransactions
    .flatMap((transaction) => transaction.tags || [])
    .find((tag) => normalizeTagName(tag.name) === 'monster');
  const shouldShowMonsterQuantity = Boolean(selectedMonsterTag);
  const monsterQuantityInputValue = monsterQuantityInput || (
    selectedMonsterTag?.monster_quantity ? String(selectedMonsterTag.monster_quantity) : ''
  );
  const parsedMonsterQuantity = Number(monsterQuantityInputValue);
  const monsterQuantity = monsterQuantityInputValue.trim() !== ''
    && Number.isInteger(parsedMonsterQuantity)
    && parsedMonsterQuantity > 0
    ? parsedMonsterQuantity
    : null;
  const tagNamesToSave = addTagNames;
  const canSaveMonsterQuantity = Boolean(selectedMonsterTag)
    && monsterQuantity !== null
    && selectedMonsterTag.monster_quantity !== monsterQuantity;
  const canClearMonsterQuantity = Boolean(selectedMonsterTag)
    && (
      selectedMonsterTag.monster_quantity !== null
      || monsterQuantityInputValue.trim() !== ''
    );
  const normalizedNotesInput = notesInput.trim();
  const inlineNotesPreviewText = isSingle
    ? notesInput || activeTransaction.effective_notes || ''
    : notesInput;
  const activeNotesSummary = summarizeMarkdown(activeTransaction?.effective_notes);

  const customDescriptionChanged = hasSelection
    && normalizedCustomDescriptionInput !== null
    && selectedTransactions.some(
      (transaction) => normalizeNullableText(transaction.custom_description) !== normalizedCustomDescriptionInput,
    );
  const descriptionAliasChanged = isSingle
    && applyCustomNameAsAlias
    && normalizedCustomDescriptionInput !== null;
  const canSaveCustomDescription = applyCustomNameAsAlias
    ? descriptionAliasChanged
    : customDescriptionChanged;
  const canClearCustomDescription = hasSelection
    && selectedTransactions.some((transaction) => normalizeNullableText(transaction.custom_description) !== null);
  const categoryChanged = hasSelection
    && categoryId
    && selectedTransactions.some((transaction) => transaction.category_id !== categoryId);
  const canAddTags = hasSelection
    && tagNamesToSave.length > 0
    && selectedTransactions.some((transaction) => {
      const existingTagsByName = new Map(
        (transaction.tags || []).map((tag) => [normalizeTagName(tag.name), tag]),
      );
      return tagNamesToSave.some((name) => {
        const normalizedName = normalizeTagName(name);
        const existingTag = existingTagsByName.get(normalizedName);
        if (!existingTag) {
          return true;
        }
        return normalizedName === 'monster' && existingTag.monster_quantity !== monsterQuantity;
      });
    });
  const notesChanged = hasSelection
    && normalizedNotesInput.length > 0
    && selectedTransactions.some(
      (transaction) => String(transaction.notes || '') !== notesInput,
    );
  const canClearNotes = hasSelection
    && selectedTransactions.some((transaction) => normalizeNullableText(transaction.notes) !== null);

  const progressPercent =
    batchState.total > 0 ? Math.round((batchState.completed / batchState.total) * 100) : 0;

  const setActiveTab = (tab) => {
    setActiveTabState({ selectionKey, tab });
  };

  const setReceiptStatus = (nextStatus) => {
    setReceiptStatusState({ selectionKey, ...nextStatus });
  };

  const setMerchantLocationStatus = (nextStatus) => {
    setMerchantLocationStatusState({ selectionKey, ...nextStatus });
  };

  const copyActiveLocationAddress = async (event) => {
    if (event?.type === 'keydown' && event.key !== 'Enter' && event.key !== ' ') {
      return;
    }

    event?.preventDefault();

    if (!activeMerchantLocation.fullAddress) {
      return;
    }

    try {
      await copyTextToClipboard(activeMerchantLocation.fullAddress);
      setMerchantLocationStatus({ tone: 'success', message: 'Address copied.' });
    } catch (error) {
      setMerchantLocationStatus({ tone: 'error', message: getErrorMessage(error) });
    }
  };

  const setMerchantLocationDraftField = (fieldName, value) => {
    setMerchantLocationStatus({ tone: 'muted', message: '' });
    setDraftField('merchantLocationInput', {
      ...merchantLocationInput,
      [fieldName]: value,
    });
  };

  const saveMerchantLocation = async () => {
    try {
      const bulkResult = await onSetMerchantLocation(
        [activeTransactionId],
        merchantLocationPayload,
        {
          matchOriginalDescription: applyMerchantToOriginalDescription,
          matchCustomDescription:
            applyMerchantToCustomDescription && canApplyMerchantToCustomDescription,
        },
      );
      setDraftField('merchantLocationInput', merchantLocationInput);
      if (bulkResult) {
        setMerchantLocationStatus({
          tone: 'success',
          message: bulkResult.matched_count > 0
            ? `Merchant/location saved. Merchant applied to ${bulkResult.matched_count} matching transactions.`
            : 'Merchant/location saved. No matching transactions found.',
        });
      } else {
        setMerchantLocationStatus({ tone: 'success', message: 'Merchant/location saved.' });
      }
    } catch (error) {
      setMerchantLocationStatus({ tone: 'error', message: getErrorMessage(error) });
    }
  };

  const clearMerchantLocation = async () => {
    try {
      await onClearMerchantLocation([activeTransactionId]);
      setDraftField('merchantLocationInput', buildMerchantLocationDraft(null));
      setMerchantLocationStatus({ tone: 'success', message: 'Merchant/location cleared.' });
    } catch (error) {
      setMerchantLocationStatus({ tone: 'error', message: getErrorMessage(error) });
    }
  };

  const saveReceiptJson = async () => {
    setReceiptStatus({ tone: 'muted', message: '' });
    let parsedReceipt;
    try {
      parsedReceipt = JSON.parse(receiptJsonInput);
    } catch (error) {
      setReceiptStatus({ tone: 'error', message: `Invalid JSON: ${error.message}` });
      return;
    }

    if (!parsedReceipt || Array.isArray(parsedReceipt) || typeof parsedReceipt !== 'object') {
      setReceiptStatus({ tone: 'error', message: 'Receipt JSON must be an object.' });
      return;
    }

    try {
      await upsertTransactionReceipt(activeTransactionId, parsedReceipt);
      await receiptQuery.refetch();
      await onReceiptSaved?.(activeTransactionId);
      setReceiptStatus({ tone: 'success', message: `Receipt saved to transaction #${activeTransactionId}.` });
      setActiveTab('receipt-preview');
    } catch (error) {
      setReceiptStatus({ tone: 'error', message: getReceiptSaveErrorMessage(error) });
    }
  };

  const clearReceiptJson = async () => {
    try {
      await deleteTransactionReceipt(activeTransactionId);
      setDraftField('receiptJsonInput', '');
      await receiptQuery.refetch();
      setReceiptStatus({ tone: 'success', message: 'Receipt cleared.' });
      setActiveTab('receipt-json');
    } catch (error) {
      setReceiptStatus({ tone: 'error', message: getErrorMessage(error) });
    }
  };

  const openNotesWindow = () => {
    if (isSingle && notesInput.trim() === '' && activeTransaction.effective_notes) {
      setDraftField('notesInput', activeTransaction.effective_notes);
    }
    setConfirmClearNotes(false);
    setNotesMode('preview');
    setIsNotesWindowOpen(true);
  };
  const displayedTab = isEditorPoppedOut || activeTab === 'receipt-preview' ? activeTab : 'details';

  if (hasSelection && isCollapsed && !isEditorPoppedOut) {
    return (
      <Panel $collapsed>
        <CollapsedEditorBar>
          <CollapsedSummary>
            <StrongValue>{selectedSummary.count} selected</StrongValue>
            <span>{selectedSummary.dateRange}</span>
            <span>
              Net <StrongValue>{formatAmount(selectedSummary.netAmount)}</StrongValue>
            </span>
            <span>
              Out <StrongValue>{formatAmount(selectedSummary.outflowAmount)}</StrongValue>
            </span>
          </CollapsedSummary>
          <HeaderActions>
            <HeaderButton type="button" onClick={onExpand}>
              Expand
            </HeaderButton>
            <HeaderButton
              type="button"
              $active
              onClick={() => {
                onExpand?.();
                setIsEditorPoppedOut(true);
              }}
            >
              Pop out editor
            </HeaderButton>
          </HeaderActions>
        </CollapsedEditorBar>
      </Panel>
    );
  }

  return (
    <>
    {isEditorPoppedOut ? <EditorBackdrop /> : null}
    <Panel $poppedOut={isEditorPoppedOut}>
      {isEditorPoppedOut ? (
      <Header $poppedOut={isEditorPoppedOut}>
        {isEditorPoppedOut ? (
          <HeaderSummary>
            <Title $poppedOut={isEditorPoppedOut}>Editor</Title>
            {hasSelection ? (
              <>
                <HeaderMetric>{selectedSummary.count} selected</HeaderMetric>
                <HeaderMetric>{selectedSummary.dateRange}</HeaderMetric>
                <HeaderMetric>Net {formatAmount(selectedSummary.netAmount)}</HeaderMetric>
              </>
            ) : (
              <HeaderMetric>No selection</HeaderMetric>
            )}
          </HeaderSummary>
        ) : null}
        <HeaderActions>
          {isSingle ? (
            <HeaderButton
              type="button"
              onClick={() => setIsSplitWindowOpen(true)}
            >
              Split
            </HeaderButton>
          ) : null}
          {poppedOutOnly ? (
            <HeaderButton
              type="button"
              $active={isEditorPoppedOut}
              onClick={onRequestClose}
            >
              Close editor
            </HeaderButton>
          ) : (
            <HeaderButton
              type="button"
              $active={isEditorPoppedOut}
              onClick={() => setIsEditorPoppedOut((prev) => !prev)}
            >
              {isEditorPoppedOut ? 'Dock editor' : 'Pop out editor'}
            </HeaderButton>
          )}
          {onCollapse && !isEditorPoppedOut ? (
            <CloseButton type="button" aria-label="Collapse editor" onClick={onCollapse}>
              x
            </CloseButton>
          ) : null}
        </HeaderActions>
      </Header>
      ) : null}
      <ScrollBody $poppedOut={isEditorPoppedOut}>
        {!hasSelection ? <Empty>Select one or more rows to edit details.</Empty> : null}

        {hasSelection ? (
          <>
          {isSingle && !isEditorPoppedOut ? (
            <DockedPreviewControls>
              <TabBar>
                <TabButton
                  type="button"
                  $active={displayedTab === 'details'}
                  onClick={() => setActiveTab('details')}
                >
                  Preview
                </TabButton>
                <TabButton
                  type="button"
                  $active={displayedTab === 'receipt-preview'}
                  disabled={!savedReceipt || hidePrivateReceiptDetails}
                  onClick={() => setActiveTab('receipt-preview')}
                >
                  Receipt
                </TabButton>
              </TabBar>
              <HeaderActions>
                <DockedActionButton
                  type="button"
                  onClick={() => setIsEditorPoppedOut(true)}
                >
                  Editor
                </DockedActionButton>
                {onCollapse ? (
                  <CloseButton type="button" aria-label="Collapse editor" onClick={onCollapse}>
                    x
                  </CloseButton>
                ) : null}
              </HeaderActions>
            </DockedPreviewControls>
          ) : null}

          {isSingle && isEditorPoppedOut ? (
            <TabBar>
              <TabButton
                type="button"
                $active={displayedTab === 'details'}
                onClick={() => setActiveTab('details')}
              >
                Details
              </TabButton>
              <TabButton
                type="button"
                $active={displayedTab === 'receipt-json'}
                disabled={hidePrivateReceiptDetails}
                onClick={() => setActiveTab('receipt-json')}
              >
                Receipt JSON
              </TabButton>
              <TabButton
                type="button"
                $active={displayedTab === 'receipt-preview'}
                disabled={!savedReceipt || hidePrivateReceiptDetails}
                onClick={() => setActiveTab('receipt-preview')}
              >
                Preview
              </TabButton>
            </TabBar>
          ) : null}

          {displayedTab === 'details' ? (
          <>
          {!isEditorPoppedOut && isSingle ? (
            <SummarySection>
              <IdentityBlock>
                <AmountBlock>
                  <TransactionKind
                    $isIncome={activeTransaction.amount >= 0}
                    $isTransfer={activeTransaction.is_transfer || activeTransaction.category_is_transfer}
                  >
                    {transactionKindLabel(activeTransaction)}
                  </TransactionKind>
                  <HeroAmount $isIncome={activeTransaction.amount >= 0}>
                    {formatAmount(activeTransaction.amount)}
                  </HeroAmount>
                </AmountBlock>
                <IdentityName title={activeDisplayDescription} data-full={activeDisplayDescription}>
                  {activeDisplayDescription}
                </IdentityName>
                <IdentityDate>
                  <ReferenceLabel>Date</ReferenceLabel>
                  <ReferenceValue>{activeTransaction.date}</ReferenceValue>
                </IdentityDate>
                <CategoryStack>
                  <CategoryGroup title={activeCategoryParts.group}>
                    Group: {activeCategoryParts.group}
                  </CategoryGroup>
                  <CategoryTitle title={activeCategoryParts.text}>
                    Category: {activeCategoryParts.category}
                  </CategoryTitle>
                </CategoryStack>
                <LedgerLine
                  data-full={privacyModeEnabled ? activeDisplayDescription : activeTransaction.description || 'None'}
                >
                  <ReferenceLabel>Original ledger</ReferenceLabel>
                  <LedgerValue title={privacyModeEnabled ? activeDisplayDescription : activeTransaction.description || 'None'}>
                    {privacyModeEnabled ? activeDisplayDescription : activeTransaction.description || 'None'}
                  </LedgerValue>
                </LedgerLine>
              </IdentityBlock>

              <SummarySideColumn>
                <SummaryMetaGrid>
                  <SummaryMetaItem>
                    <ReferenceLabel>Account</ReferenceLabel>
                    <ReferenceValue>{activeTransaction.account}</ReferenceValue>
                  </SummaryMetaItem>
                  <SummaryMetaItem>
                    <ReferenceLabel>Transaction ID</ReferenceLabel>
                    <ReferenceValue>{activeTransaction.id}</ReferenceValue>
                  </SummaryMetaItem>
                  <SummaryMetaItem>
                    <ReferenceLabel>Merchant</ReferenceLabel>
                    <ReferenceValue title={activeMerchantLocation.title}>
                      {activeMerchantLocation.merchant || 'No merchant'}
                    </ReferenceValue>
                  </SummaryMetaItem>
                  <SummaryMetaItem>
                    <ReferenceLabel>Location</ReferenceLabel>
                    {activeMerchantLocation.fullAddress ? (
                      <CopyableReferenceValue
                        type="button"
                        title={activeMerchantLocation.fullAddress}
                        data-full-address={activeMerchantLocation.fullAddress}
                        aria-label={`Copy address ${activeMerchantLocation.fullAddress}`}
                        onMouseDown={copyActiveLocationAddress}
                        onKeyDown={copyActiveLocationAddress}
                      >
                        {activeMerchantLocation.location || 'No saved location'}
                      </CopyableReferenceValue>
                    ) : (
                      <ReferenceValue title={activeMerchantLocation.title}>
                        {activeMerchantLocation.location || (activeTransaction.is_online ? 'online' : 'No saved location')}
                      </ReferenceValue>
                    )}
                  </SummaryMetaItem>
                </SummaryMetaGrid>

                <SummaryTagsPanel>
                  <ReferenceLabel>Tags</ReferenceLabel>
                  {activeDisplayTags.length === 0 ? (
                    <SummaryEmptyMeta>No tags</SummaryEmptyMeta>
                  ) : (
                    <SummaryTagList>
                      {activeDisplayTags.map((tag) => (
                        <TagPill
                          key={`${tag.id}-${tag.name}`}
                          $special={normalizeTagName(tag.name) === 'monster'}
                          title={tag.name}
                        >
                          {tag.name}
                          {normalizeTagName(tag.name) === 'monster' && tag.monster_quantity ? (
                            <TagMeta>x{tag.monster_quantity}</TagMeta>
                          ) : null}
                        </TagPill>
                      ))}
                    </SummaryTagList>
                  )}
                </SummaryTagsPanel>

                <SummaryNotesPanel>
                  <SummaryNotesHeader>
                    <NotesStatusPill>
                      {activeTransaction.effective_notes ? 'Notes present' : 'No notes'}
                    </NotesStatusPill>
                    <ReferenceAction type="button" onClick={openNotesWindow}>
                      Open notes
                    </ReferenceAction>
                  </SummaryNotesHeader>
                  <MarkdownPreview summary>
                    {activeTransaction.effective_notes || activeNotesSummary || 'No saved note text'}
                  </MarkdownPreview>
                </SummaryNotesPanel>
              </SummarySideColumn>
	            </SummarySection>
	          ) : null}

	          {!isEditorPoppedOut && !isSingle ? (
	            <MultiSummarySection>
	              <AmountBlock>
	                <TransactionKind $isIncome={selectedSummary.netAmount >= 0}>
	                  Selection
	                </TransactionKind>
	                <HeroAmount $isIncome={selectedSummary.netAmount >= 0}>
	                  {formatAmount(selectedSummary.netAmount)}
	                </HeroAmount>
	              </AmountBlock>

	              <MultiMetricGrid>
	                <SummaryMetaItem>
	                  <ReferenceLabel>Selected</ReferenceLabel>
	                  <ReferenceValue>{selectedSummary.count} transactions</ReferenceValue>
	                </SummaryMetaItem>
	                <SummaryMetaItem>
	                  <ReferenceLabel>Date range</ReferenceLabel>
	                  <ReferenceValue>{selectedSummary.dateRange}</ReferenceValue>
	                </SummaryMetaItem>
	                <SummaryMetaItem>
	                  <ReferenceLabel>Inflow</ReferenceLabel>
	                  <ReferenceValue>{formatAmount(selectedSummary.inflowAmount)}</ReferenceValue>
	                </SummaryMetaItem>
	                <SummaryMetaItem>
	                  <ReferenceLabel>Outflow</ReferenceLabel>
	                  <ReferenceValue>{formatAmount(selectedSummary.outflowAmount)}</ReferenceValue>
	                </SummaryMetaItem>
	                <SummaryMetaItem>
	                  <ReferenceLabel>Accounts</ReferenceLabel>
	                  <ReferenceValue>{selectedSummary.accountCount}</ReferenceValue>
	                </SummaryMetaItem>
	              </MultiMetricGrid>
	            </MultiSummarySection>
	          ) : null}

          {isEditorPoppedOut ? (
          <>
          <CompactWide>
            <Field>
              Custom name
              <Input
                value={customDescriptionInput}
                onChange={(event) => setDraftField('customDescriptionInput', event.target.value)}
                placeholder={isSingle ? activeDisplayDescription : 'Set a custom name for all selected'}
              />
            </Field>
            <Row>
              <Button
                type="button"
                $primary
                disabled={isBusy || !canSaveCustomDescription}
                onClick={async () => {
                  if (applyCustomNameAsAlias && isSingle) {
                    await onApplyDescriptionAlias(activeTransaction.description, customDescriptionInput);
                  } else {
                    await onApplyCustomDescription(selectedIds, customDescriptionInput);
                  }
                  setDraftField('customDescriptionInput', '');
                }}
              >
                {applyCustomNameAsAlias ? 'Save alias' : isSingle ? 'Save custom name' : 'Apply to selected'}
              </Button>
              <Button
                type="button"
                disabled={isBusy || !canClearCustomDescription}
                onClick={async () => {
                  await onApplyCustomDescription(selectedIds, '');
                  setDraftField('customDescriptionInput', '');
                }}
              >
                Clear
              </Button>
            </Row>
            {isSingle ? (
              <CheckboxLabel>
                <input
                  type="checkbox"
                  checked={applyCustomNameAsAlias}
                  onChange={(event) =>
                    setDraftField('applyCustomNameAsAlias', event.target.checked)}
                />
                Apply this custom name to every transaction with the same original ledger description.
              </CheckboxLabel>
            ) : null}
          </CompactWide>

          <CategorySection>
            <CategoryPicker
              groups={taxonomyGroups}
              selectedCategoryId={categoryId}
              currentCategoryId={isSingle ? activeTransaction.category_id : null}
              placeholder={isSingle ? 'Select a new category' : 'Select category for selected'}
              disabled={isBusy}
              onSelectCategory={(nextCategoryId) => setDraftField('categoryId', nextCategoryId)}
            />
            <Button
              type="button"
              $primary
              disabled={isBusy || !categoryChanged}
              onClick={async () => {
                if (!categoryId) {
                  onInvalidCategory('Category is required.');
                  return;
                }
                await onApplyCategory(selectedIds, categoryId);
                setDraftField('categoryId', null);
              }}
            >
              {isSingle ? 'Set category' : 'Apply category to selected'}
            </Button>
          </CategorySection>

          <TagSection>
            <TagActionRow>
              <TagComposer
                key={tagComposerClearToken}
                value={addTagsInput}
                disabled={isBusy}
                onChange={(nextTags) => setDraftField('addTagsInput', nextTags)}
                onSearchChange={setTagSearchInput}
              />
              <AddTagButton
                type="button"
                aria-label={isSingle ? 'Add tags' : 'Add tags to selected'}
                disabled={isBusy || !canAddTags}
                onClick={async () => {
                  if (tagNamesToSave.length === 0) {
                    return;
                  }
                  await onAddTags(selectedIds, tagNamesToSave);
                  setDraftField('addTagsInput', '');
                  setTagSearchInput('');
                  setTagComposerClearToken((token) => token + 1);
                  setDraftField('monsterQuantityInput', '');
                }}
              >
                +
              </AddTagButton>
            </TagActionRow>

            {tagMatchOptions.length > 0 ? (
              <TagSuggestionList aria-label="Matching tags">
                {tagMatchOptions.map((tag) => (
                  <TagSuggestion
                    key={tag.id}
                    type="button"
                    disabled={isBusy}
                    onClick={() => {
                      setDraftField('addTagsInput', [...tagNamesToSave, tag.name].join(', '));
                      setTagSearchInput('');
                      setTagComposerClearToken((token) => token + 1);
                    }}
                  >
                    {tag.name}
                  </TagSuggestion>
                ))}
              </TagSuggestionList>
            ) : null}

            {isSingle ? (
              <SectionMeta>
                <Subtle>Current tags</Subtle>
                {activeDisplayTags.length === 0 ? (
                  <Subtle>None</Subtle>
                ) : (
                  <TagList>
                    {activeDisplayTags.map((tag) => (
                      <TagPill
                        key={`${tag.id}-${tag.name}`}
                        $special={normalizeTagName(tag.name) === 'monster'}
                      >
                        {tag.name}
                        {normalizeTagName(tag.name) === 'monster' && tag.monster_quantity ? (
                          <TagMeta>x{tag.monster_quantity}</TagMeta>
                        ) : null}
                        <TagButton type="button" onClick={() => onRemoveSingleTag(activeTransaction.id, tag)}>
                          x
                        </TagButton>
                      </TagPill>
                    ))}
                  </TagList>
                )}
              </SectionMeta>
            ) : null}

            {shouldShowMonsterQuantity ? (
              <SpecialTagPanel>
                <SpecialTagHeader>
                  <span>Triggered by monster tag</span>
                  <span>Count purchased</span>
                </SpecialTagHeader>
                <QuantityRow>
                  <Field>
                    Quantity
                    <QuantityControl>
                      <QuantityInput
                        type="number"
                        min="1"
                        max="99"
                        step="1"
                        value={monsterQuantityInputValue}
                        onChange={(event) => setDraftField('monsterQuantityInput', event.target.value)}
                        aria-label="Monster quantity"
                      />
                      <DisclosureButton
                        type="button"
                        aria-label={monsterQuantityActionsOpen ? 'Hide quantity actions' : 'Show quantity actions'}
                        aria-expanded={monsterQuantityActionsOpen}
                        onClick={() => setDraftField('monsterQuantityActionsOpen', !monsterQuantityActionsOpen)}
                      >
                        {monsterQuantityActionsOpen ? '▾' : '▸'}
                      </DisclosureButton>
                    </QuantityControl>
                  </Field>
                  <QuantityActions $open={monsterQuantityActionsOpen}>
                    <TinyButton
                      type="button"
                      $primary
                      disabled={isBusy || !canSaveMonsterQuantity}
                      onClick={async () => {
                        await onSetMetadata(selectedIds, {
                          monsterQuantity,
                          label: 'Monster count saved',
                        });
                      }}
                    >
                      Save
                    </TinyButton>
                    <TinyButton
                      type="button"
                      disabled={isBusy || !canClearMonsterQuantity}
                      onClick={async () => {
                        await onSetMetadata(selectedIds, {
                          monsterQuantity: null,
                          label: 'Monster count cleared',
                        });
                        setDraftField('monsterQuantityInput', '');
                      }}
                    >
                      Clear
                    </TinyButton>
                  </QuantityActions>
                </QuantityRow>
              </SpecialTagPanel>
            ) : null}
          </TagSection>

          <CompactWide $full>
            <SectionMeta>
              <Row>
                <ReferenceLabel>Notes</ReferenceLabel>
                <NotesModeBar aria-label="Inline notes mode">
                  <NotesModeButton
                    type="button"
                    $active={inlineNotesMode === 'preview'}
                    onClick={() => setInlineNotesMode('preview')}
                  >
                    Preview
                  </NotesModeButton>
                  <NotesModeButton
                    type="button"
                    $active={inlineNotesMode === 'edit'}
                    onClick={() => {
                      if (isSingle && notesInput.trim() === '' && activeTransaction.effective_notes) {
                        setDraftField('notesInput', activeTransaction.effective_notes);
                      }
                      setInlineNotesMode('edit');
                    }}
                  >
                    Edit
                  </NotesModeButton>
                </NotesModeBar>
              </Row>
              {inlineNotesMode === 'edit' ? (
                <>
                <ReferenceLabel>Markdown Editor</ReferenceLabel>
                <NotesEditorTextarea
                  value={notesInput}
                  onChange={(event) => setDraftField('notesInput', event.target.value)}
                  placeholder={isSingle ? activeTransaction.effective_notes || 'No notes' : 'Set notes for selected'}
                />
                </>
              ) : (
                <>
                <ReferenceLabel>Rendered Preview</ReferenceLabel>
                <MarkdownPreview compact>
                  {inlineNotesPreviewText || 'No notes yet.'}
                </MarkdownPreview>
                </>
              )}
            </SectionMeta>
            <Row>
              <Button
                type="button"
                onClick={openNotesWindow}
              >
                Pop out
              </Button>
              <Button
                type="button"
                $primary
                disabled={isBusy || !notesChanged || inlineNotesMode !== 'edit'}
                onClick={async () => {
                  await onSetNotes(selectedIds, notesInput);
                  setDraftField('notesInput', '');
                  setInlineNotesMode('preview');
                }}
              >
                {isSingle ? 'Save notes' : 'Set notes for selected'}
              </Button>
              <Button
                type="button"
                $danger={confirmClearNotes}
                disabled={isBusy || !canClearNotes}
                onClick={async () => {
                  if (!confirmClearNotes) {
                    setConfirmClearNotes(true);
                    return;
                  }
                  await onClearNotes(selectedIds);
                  setDraftField('notesInput', '');
                  setInlineNotesMode('preview');
                  setConfirmClearNotes(false);
                }}
              >
                {confirmClearNotes ? 'Yes, clear notes' : 'Clear notes'}
              </Button>
              {confirmClearNotes ? <DangerPrompt>Are you sure?</DangerPrompt> : null}
            </Row>
          </CompactWide>

          {batchState.total > 0 ? (
            <Section>
              <Subtle>
                {batchState.label}: {batchState.completed}/{batchState.total}
              </Subtle>
              <ProgressBar>
                <ProgressFill $pct={progressPercent} />
              </ProgressBar>
              {batchState.errors.length > 0 ? (
                <ErrorList>
                  {batchState.errors.slice(0, 5).map((error) => (
                    <li key={`${error.id}-${error.message}`}>
                      #{error.id}: {error.message}
                    </li>
                  ))}
                </ErrorList>
              ) : null}
            </Section>
          ) : null}

          {isSingle ? (
            <Section $wide>
              <SectionMeta>
                <ReferenceLabel>Merchant & location</ReferenceLabel>
              </SectionMeta>
              <MerchantLocationGrid>
                <MerchantLocationWideField>
                  Merchant
                  <Input
                    value={merchantLocationInput.merchant}
                    disabled={isBusy}
                    onChange={(event) =>
                      setMerchantLocationDraftField('merchant', event.target.value)}
                  />
                </MerchantLocationWideField>
                <MerchantLocationToggle>
                  <input
                    type="checkbox"
                    checked={merchantLocationIsOnline}
                    disabled={isBusy}
                    onChange={(event) =>
                      setMerchantLocationDraftField('is_online', event.target.checked)}
                  />
                  Online transaction
                </MerchantLocationToggle>
                <CheckboxLabel>
                  <input
                    type="checkbox"
                    checked={applyMerchantToOriginalDescription}
                    disabled={isBusy || !merchantLocationPayload.merchant}
                    onChange={(event) =>
                      setDraftField('applyMerchantToOriginalDescription', event.target.checked)}
                  />
                  Same original ledger description
                </CheckboxLabel>
                {canApplyMerchantToCustomDescription ? (
                  <CheckboxLabel>
                    <input
                      type="checkbox"
                      checked={applyMerchantToCustomDescription}
                      disabled={isBusy || !merchantLocationPayload.merchant}
                      onChange={(event) =>
                        setDraftField('applyMerchantToCustomDescription', event.target.checked)}
                    />
                    Same custom short description
                  </CheckboxLabel>
                ) : null}
                {!merchantLocationIsOnline ? (
                  <>
                  <MerchantLocationWideField>
                    Location name
                    <Input
                      value={merchantLocationInput.location_name}
                      disabled={isBusy}
                      onChange={(event) =>
                        setMerchantLocationDraftField('location_name', event.target.value)}
                    />
                  </MerchantLocationWideField>
                  <MerchantLocationWideField>
                    Address
                    <Input
                      value={merchantLocationInput.location_address}
                      disabled={isBusy}
                      onChange={(event) =>
                        setMerchantLocationDraftField('location_address', event.target.value)}
                    />
                  </MerchantLocationWideField>
                  <Field>
                    City
                    <Input
                      value={merchantLocationInput.location_city}
                      disabled={isBusy}
                      onChange={(event) =>
                        setMerchantLocationDraftField('location_city', event.target.value)}
                    />
                  </Field>
                  <Field>
                    State
                    <Input
                      value={merchantLocationInput.location_state}
                      disabled={isBusy}
                      onChange={(event) =>
                        setMerchantLocationDraftField('location_state', event.target.value)}
                    />
                  </Field>
                  <Field>
                    Zipcode
                    <Input
                      value={merchantLocationInput.location_zipcode}
                      disabled={isBusy}
                      onChange={(event) =>
                        setMerchantLocationDraftField('location_zipcode', event.target.value)}
                    />
                  </Field>
                  <Field>
                    Country
                    <Input
                      value={merchantLocationInput.location_country}
                      disabled={isBusy}
                      onChange={(event) =>
                        setMerchantLocationDraftField('location_country', event.target.value)}
                    />
                  </Field>
                  <MerchantLocationWideField>
                    Raw coordinates
                    <Input
                      value={merchantLocationInput.location_raw_coordinates}
                      disabled={isBusy}
                      onChange={(event) =>
                        setMerchantLocationDraftField('location_raw_coordinates', event.target.value)}
                    />
                  </MerchantLocationWideField>
                  <Field>
                    Latitude
                    <NumberInput
                      type="number"
                      step="any"
                      value={merchantLocationInput.location_latitude}
                      disabled={isBusy}
                      onChange={(event) =>
                        setMerchantLocationDraftField('location_latitude', event.target.value)}
                    />
                  </Field>
                  <Field>
                    Longitude
                    <NumberInput
                      type="number"
                      step="any"
                      value={merchantLocationInput.location_longitude}
                      disabled={isBusy}
                      onChange={(event) =>
                        setMerchantLocationDraftField('location_longitude', event.target.value)}
                    />
                  </Field>
                  </>
                ) : null}
              </MerchantLocationGrid>
              <Row>
                <Button
                  type="button"
                  $primary
                  disabled={isBusy || (!merchantLocationChanged && !merchantBulkApplySelected)}
                  onClick={saveMerchantLocation}
                >
                  Save merchant/location
                </Button>
                <Button
                  type="button"
                  disabled={isBusy || !hasMerchantLocationOverlay}
                  onClick={clearMerchantLocation}
                >
                  Clear
                </Button>
                {merchantLocationStatus.message ? (
                  <StatusText $tone={merchantLocationStatus.tone}>
                    {merchantLocationStatus.message}
                  </StatusText>
                ) : null}
              </Row>
            </Section>
          ) : null}
          </>
          ) : null}
          </>
          ) : null}

          {isSingle && displayedTab === 'receipt-json' && hidePrivateReceiptDetails ? (
            <Empty>Receipt details hidden in privacy mode.</Empty>
          ) : null}

          {isSingle && displayedTab === 'receipt-json' && !hidePrivateReceiptDetails ? (
            <Section $wide>
              <Field>
                Receipt JSON
                <JsonTextarea
                  value={receiptJsonInput}
                  onChange={(event) => setDraftField('receiptJsonInput', event.target.value)}
                  placeholder='{"merchant":{"name":"CVS Pharmacy"},"items":[],"totals":{"total":3.56}}'
                  spellCheck="false"
                />
              </Field>
              <Row>
                <Button
                  type="button"
                  $primary
                  disabled={isBusy || receiptQuery.isFetching || receiptJsonInput.trim().length === 0}
                  onClick={saveReceiptJson}
                >
                  Save receipt
                </Button>
                <Button
                  type="button"
                  disabled={isBusy || receiptQuery.isFetching || !savedReceipt}
                  onClick={clearReceiptJson}
                >
                  Clear receipt
                </Button>
              </Row>
              {receiptQuery.isFetching ? <StatusText>Loading receipt...</StatusText> : null}
              {receiptStatus.message ? (
                <StatusText $tone={receiptStatus.tone}>{receiptStatus.message}</StatusText>
              ) : null}
            </Section>
          ) : null}

          {isSingle && displayedTab === 'receipt-preview' && hidePrivateReceiptDetails ? (
            <Empty>Receipt details hidden in privacy mode.</Empty>
          ) : null}

          {isSingle && displayedTab === 'receipt-preview' && !hidePrivateReceiptDetails ? (
            savedReceipt ? (
              <ReceiptPreviewFrame>
                <ReceiptPreview receipt={savedReceipt} />
              </ReceiptPreviewFrame>
            ) : (
              <Empty>No receipt JSON saved for this transaction.</Empty>
            )
          ) : null}
          </>
        ) : null}
      </ScrollBody>
    </Panel>
    {isSplitWindowOpen && isSingle ? (
      <ModalBackdrop>
        <SplitWindow role="dialog" aria-modal="true" aria-label="Split transaction">
          <NotesWindowHeader>
            <NotesWindowTitle>
              <ModalTitle>Split</ModalTitle>
              <Subtle>Transaction #{activeTransaction.id}</Subtle>
            </NotesWindowTitle>
            <CloseButton
              type="button"
              aria-label="Close split window"
              onClick={() => setIsSplitWindowOpen(false)}
            >
              x
            </CloseButton>
          </NotesWindowHeader>

          <SplitWindowBody>
            <SplitPanel>
              <SplitHeader>
                <SplitTitle>
                  <Title>Transaction Breakdown</Title>
                  <Subtle>
                    {splitStatus === 'final'
                      ? 'Final split'
                      : splitHasSavedRows ? 'Draft split' : 'No saved split'}
                  </Subtle>
                </SplitTitle>
                <SplitMetrics>
                  <SplitMetric>Original {formatAmount(activeTransaction.amount)}</SplitMetric>
                  <SplitMetric>Allocated {formatAmount(splitAllocatedAmount)}</SplitMetric>
                  <SplitMetric $bad={!splitIsBalanced}>
                    Remaining {formatAmount(splitRemainingAmount)}
                  </SplitMetric>
                  <SplitMetric $bad={!splitSignIsValid}>
                    {splitIsBalanced && splitSignIsValid ? 'Balanced' : 'Needs balance'}
                  </SplitMetric>
                </SplitMetrics>
              </SplitHeader>

              <SplitContextGrid>
                <SummaryMetaItem>
                  <ReferenceLabel>Date</ReferenceLabel>
                  <ReferenceValue>{activeTransaction.date}</ReferenceValue>
                </SummaryMetaItem>
                <SummaryMetaItem>
                  <ReferenceLabel>Account</ReferenceLabel>
                  <ReferenceValue>{activeTransaction.account}</ReferenceValue>
                </SummaryMetaItem>
                <SummaryMetaItem>
                  <ReferenceLabel>Merchant</ReferenceLabel>
                  <ReferenceValue>{activeMerchantLocation.merchant || 'No merchant'}</ReferenceValue>
                </SummaryMetaItem>
                <SummaryMetaItem>
                  <ReferenceLabel>Transaction ID</ReferenceLabel>
                  <ReferenceValue>{activeTransaction.id}</ReferenceValue>
                </SummaryMetaItem>
                <SummaryMetaItem>
                  <ReferenceLabel>Ledger</ReferenceLabel>
                  <ReferenceValue title={privacyModeEnabled ? activeDisplayDescription : activeTransaction.description}>
                    {privacyModeEnabled ? activeDisplayDescription : activeTransaction.description}
                  </ReferenceValue>
                </SummaryMetaItem>
              </SplitContextGrid>

              <SplitLineList>
                {splitRows.map((row, index) => (
                  <SplitLineCard key={`${row.id || 'draft'}-${index}`}>
                    <SplitLineTop>
                      <SplitIndex>#{index + 1}</SplitIndex>
                      <Field>
                        Description
                        <Input
                          value={row.description}
                          disabled={splitIsFinal || splitBusy}
                          onChange={(event) => updateSplitRow(index, { description: event.target.value })}
                        />
                      </Field>
                      <Field>
                        Amount
                        <Input
                          type="number"
                          step="0.01"
                          value={row.amount}
                          disabled={splitIsFinal || splitBusy}
                          onChange={(event) => updateSplitRow(index, { amount: event.target.value })}
                        />
                      </Field>
                      <Field>
                        Category
                        <Select
                          value={row.categoryId || ''}
                          disabled={splitIsFinal || splitBusy}
                          onChange={(event) => updateSplitRow(index, { categoryId: event.target.value })}
                        >
                          <option value="">Inherited</option>
                          {categoryOptions.map((category) => (
                            <option key={category.category_id} value={category.category_id}>
                              {category.group_name} / {category.category_name}
                            </option>
                          ))}
                        </Select>
                      </Field>
                      {!splitIsFinal ? (
                        <Button
                          type="button"
                          disabled={splitBusy || splitRows.length <= 1}
                          onClick={() => deleteSavedSplitLine(row, index)}
                        >
                          Delete
                        </Button>
                      ) : null}
                    </SplitLineTop>
                    <SplitLineBottom>
                      <Field>
                        Tags
                        <Input
                          value={row.tagsInput}
                          disabled={splitIsFinal || splitBusy}
                          onChange={(event) => updateSplitRow(index, { tagsInput: event.target.value })}
                        />
                      </Field>
                      <Field>
                        Notes
                        <Textarea
                          value={row.note}
                          disabled={splitIsFinal || splitBusy}
                          onChange={(event) => updateSplitRow(index, { note: event.target.value })}
                        />
                      </Field>
                    </SplitLineBottom>
                  </SplitLineCard>
                ))}
              </SplitLineList>

              {splitQuery.isError ? (
                <SplitStatus $error>{getErrorMessage(splitQuery.error)}</SplitStatus>
              ) : null}
              {splitError ? (
                <SplitStatus $error={splitError.toLowerCase().includes('failed') || splitError.toLowerCase().includes('error')}>
                  {splitError}
                </SplitStatus>
              ) : null}

              <SplitActions>
                {!splitIsFinal ? (
                  <>
                    <Button type="button" disabled={splitBusy} onClick={addSplitDraftLine}>
                      Add line
                    </Button>
                    <Button
                      type="button"
                      disabled={splitBusy || !canSaveSplitDraft}
                      onClick={() => saveSplitDraft({ finalize: false })}
                    >
                      Save draft
                    </Button>
                    <Button
                      type="button"
                      $primary
                      disabled={splitBusy || !canFinalizeSplit}
                      onClick={() => saveSplitDraft({ finalize: true })}
                    >
                      Finalize
                    </Button>
                  </>
                ) : (
                  <Button
                    type="button"
                    $primary
                    disabled={splitBusy}
                    onClick={() => mutateFinalSplitLifecycle('unsplit')}
                  >
                    Unsplit Transaction
                  </Button>
                )}
                <Button
                  type="button"
                  $danger={splitHasSavedRows || splitIsFinal}
                  disabled={splitBusy || !splitHasSavedRows}
                  onClick={() => mutateFinalSplitLifecycle('reset')}
                >
                  Reset Split
                </Button>
              </SplitActions>
            </SplitPanel>
          </SplitWindowBody>
        </SplitWindow>
      </ModalBackdrop>
    ) : null}
    {isNotesWindowOpen ? (
      <ModalBackdrop>
        <NotesWindow role="dialog" aria-modal="true" aria-label="Edit transaction notes">
          <NotesWindowHeader>
            <NotesWindowTitle>
              <ModalTitle>Notes</ModalTitle>
              <Subtle>
                {isSingle ? `Transaction #${activeTransaction.id}` : `${selectedTransactions.length} selected transactions`}
              </Subtle>
            </NotesWindowTitle>
            <HeaderActions>
              <NotesModeBar>
                <NotesModeButton
                  type="button"
                  $active={notesMode === 'preview'}
                  onClick={() => setNotesMode('preview')}
                >
                  Preview
                </NotesModeButton>
                <NotesModeButton
                  type="button"
                  $active={notesMode === 'edit'}
                  onClick={() => setNotesMode('edit')}
                >
                  Edit
                </NotesModeButton>
              </NotesModeBar>
              <CloseButton
                type="button"
                aria-label="Close notes window"
                onClick={() => {
                  setConfirmClearNotes(false);
                  setIsNotesWindowOpen(false);
                }}
              >
                x
              </CloseButton>
            </HeaderActions>
          </NotesWindowHeader>

          <NotesWindowBody>
            {notesMode === 'edit' ? (
              <NotesPane>
                <ReferenceLabel>Markdown Editor</ReferenceLabel>
                <NotesModalTextarea
                  value={notesInput}
                  onChange={(event) => setDraftField('notesInput', event.target.value)}
                  placeholder="Use Markdown: # Heading, - list item, **bold**, `code`, links"
                  spellCheck="true"
                />
              </NotesPane>
            ) : (
              <NotesPane>
              <ReferenceLabel>Rendered Preview</ReferenceLabel>
              <MarkdownPreview>{notesInput}</MarkdownPreview>
            </NotesPane>
            )}
          </NotesWindowBody>

          <NotesWindowFooter>
            <Subtle>Notes are stored as raw Markdown text.</Subtle>
            <Row>
              <Button
                type="button"
                $danger={confirmClearNotes}
                disabled={isBusy || !canClearNotes}
                onClick={async () => {
                  if (!confirmClearNotes) {
                    setConfirmClearNotes(true);
                    return;
                  }
                  await onClearNotes(selectedIds);
                  setDraftField('notesInput', '');
                  setInlineNotesMode('preview');
                  setNotesMode('preview');
                  setConfirmClearNotes(false);
                  setIsNotesWindowOpen(false);
                }}
              >
                {confirmClearNotes ? 'Yes, clear notes' : 'Clear notes'}
              </Button>
              {confirmClearNotes ? <DangerPrompt>Are you sure?</DangerPrompt> : null}
              <Button
                type="button"
                onClick={() => {
                  setConfirmClearNotes(false);
                  setIsNotesWindowOpen(false);
                }}
              >
                Done
              </Button>
              <Button
                type="button"
                $primary
                disabled={isBusy || !notesChanged || notesMode !== 'edit'}
                onClick={async () => {
                  await onSetNotes(selectedIds, notesInput);
                  setDraftField('notesInput', '');
                  setInlineNotesMode('preview');
                  setNotesMode('preview');
                  setConfirmClearNotes(false);
                  setIsNotesWindowOpen(false);
                }}
              >
                Save notes
              </Button>
            </Row>
          </NotesWindowFooter>
        </NotesWindow>
      </ModalBackdrop>
    ) : null}
    </>
  );
}
