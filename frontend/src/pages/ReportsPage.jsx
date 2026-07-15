import { useState } from 'react';
import styled, { css } from 'styled-components';
import { generateReport } from '../api/reports';
import { useToast } from '../components/common/ToastProvider';
import {
  getDefaultFilters,
  getReportTypeConfig,
  reportTypes,
  spotlightReportDateScope,
} from '../config/reportTypes';
import {
  exportSpotlightMeetingPacketJSON,
  spotlightMeetingPacketModules,
  spotlightPacketMeta,
} from './SpotlightPage';
import { useSpotlightReportModel } from './spotlight/useSpotlightReportModel';

const DEFAULT_REPORT_TYPE = reportTypes[0]?.value ?? '';
const SPOTLIGHT_REPORT_TYPE = 'spotlight_meeting_packet';
const DEFAULT_REPORT_SORT = {
  field: 'date',
  direction: 'asc',
};
const METADATA_LIMITS = {
  title: 48,
  subtitle: 60,
  notes: 410,
};

const Page = styled.section`
  height: 100%;
  min-height: 0;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  gap: 14px;
  overflow: auto;
  padding-right: 4px;
`;

const Hero = styled.section`
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.lg};
  background:
    linear-gradient(135deg, rgba(45, 212, 191, 0.12), transparent 44%),
    linear-gradient(180deg, rgba(16, 20, 29, 0.92), rgba(10, 13, 19, 0.92));
  padding: 18px;
  box-shadow: ${({ theme }) => theme.shadow.panel};
`;

const Eyebrow = styled.div`
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 0.8px;
  color: ${({ theme }) => theme.colors.accent};
  margin-bottom: 6px;
`;

const Title = styled.h1`
  margin: 0;
  font-size: 28px;
  line-height: 1.05;
`;

const Description = styled.p`
  margin: 10px 0 0;
  max-width: 760px;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 13px;
  line-height: 1.6;
`;

const Content = styled.section`
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(320px, 0.95fr);
  gap: 14px;
  align-items: start;

  @media (max-width: 1120px) {
    grid-template-columns: 1fr;
  }
`;

const Card = styled.section`
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.lg};
  background: rgba(16, 20, 29, 0.78);
  box-shadow: ${({ theme }) => theme.shadow.panel};
  padding: 14px;
  display: grid;
  gap: 14px;
`;

const CardHeader = styled.div`
  display: grid;
  gap: 4px;
`;

const CardTitle = styled.h2`
  margin: 0;
  font-size: 15px;
`;

const CardDescription = styled.p`
  margin: 0;
  font-size: 12px;
  color: ${({ theme }) => theme.colors.textMuted};
  line-height: 1.55;
`;

const Section = styled.section`
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.md};
  background: rgba(9, 13, 19, 0.62);
  padding: 12px;
  display: grid;
  gap: 10px;
`;

const SectionTitle = styled.h3`
  margin: 0;
  font-size: 12px;
  letter-spacing: 0.35px;
  text-transform: uppercase;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const Grid = styled.div`
  display: grid;
  gap: 10px;
  grid-template-columns: repeat(2, minmax(0, 1fr));

  @media (max-width: 760px) {
    grid-template-columns: 1fr;
  }
`;

const Field = styled.label`
  display: grid;
  gap: 4px;
  font-size: 11px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const FieldHeader = styled.div`
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
`;

const FieldLabel = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
`;

const FieldCount = styled.span`
  font-size: 10px;
  color: ${({ $tone, theme }) => {
    if ($tone === 'warning') {
      return theme.colors.accent;
    }
    if ($tone === 'error') {
      return theme.colors.negative;
    }
    return theme.colors.textMuted;
  }};
`;

const InputChrome = css`
  width: 100%;
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.backgroundElevated};
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: 8px 10px;
  font-size: 12px;
  min-height: 40px;

  &:focus {
    outline: none;
    border-color: ${({ theme }) => theme.colors.accent};
    box-shadow: 0 0 0 1px rgba(45, 212, 191, 0.2);
  }
`;

const Input = styled.input`
  ${InputChrome}
`;

const Select = styled.select`
  ${InputChrome}
`;

const Textarea = styled.textarea`
  ${InputChrome}
  min-height: 112px;
  resize: vertical;
`;

const ModeSwitch = styled.div`
  display: inline-grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
`;

const ModeButton = styled.button`
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ $active, theme }) =>
    $active ? theme.colors.accent : theme.colors.border};
  background: ${({ $active, theme }) =>
    $active ? theme.colors.accentMuted : theme.colors.backgroundElevated};
  color: ${({ $active, theme }) =>
    $active ? theme.colors.textPrimary : theme.colors.textMuted};
  padding: 8px 10px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
`;

const InlineNote = styled.div`
  font-size: 12px;
  color: ${({ $tone, theme }) => {
    if ($tone === 'error') {
      return theme.colors.negative;
    }
    if ($tone === 'accent') {
      return theme.colors.accent;
    }
    return theme.colors.textMuted;
  }};
`;

const FilterList = styled.div`
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
`;

const FilterChip = styled.div`
  display: inline-flex;
  gap: 6px;
  align-items: center;
  padding: 6px 9px;
  border-radius: 999px;
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.backgroundElevated};
  font-size: 11px;
  line-height: 1.3;
`;

const FilterKey = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
`;

const SummaryList = styled.div`
  display: grid;
  gap: 10px;
`;

const SummaryItem = styled.div`
  display: grid;
  gap: 4px;
`;

const SummaryLabel = styled.div`
  font-size: 10px;
  letter-spacing: 0.45px;
  text-transform: uppercase;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const SummaryValue = styled.div`
  font-size: 13px;
  line-height: 1.5;
  color: ${({ theme }) => theme.colors.textPrimary};
  word-break: break-word;
`;

const StatusBanner = styled.div`
  border-radius: ${({ theme }) => theme.radius.md};
  border: 1px solid ${({ $status, theme }) => {
    if ($status === 'success') {
      return 'rgba(34, 197, 94, 0.45)';
    }
    if ($status === 'error') {
      return 'rgba(249, 115, 115, 0.45)';
    }
    if ($status === 'loading') {
      return 'rgba(45, 212, 191, 0.45)';
    }
    return theme.colors.borderSoft;
  }};
  background: ${({ $status }) => {
    if ($status === 'success') {
      return 'rgba(34, 197, 94, 0.1)';
    }
    if ($status === 'error') {
      return 'rgba(249, 115, 115, 0.1)';
    }
    if ($status === 'loading') {
      return 'rgba(45, 212, 191, 0.1)';
    }
    return 'rgba(9, 13, 19, 0.62)';
  }};
  padding: 10px 12px;
  font-size: 12px;
  line-height: 1.5;
`;

const ActionRow = styled.div`
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
`;

const ActionNote = styled.div`
  font-size: 11px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const Button = styled.button`
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ $primary, theme }) =>
    $primary ? theme.colors.accent : theme.colors.backgroundElevated};
  color: ${({ $primary, theme }) => ($primary ? '#03231e' : theme.colors.textPrimary)};
  padding: 9px 12px;
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;

  &:disabled {
    opacity: 0.55;
    cursor: default;
  }
`;

const Preview = styled.pre`
  margin: 0;
  padding: 12px;
  border-radius: ${({ theme }) => theme.radius.md};
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  background: rgba(5, 8, 13, 0.88);
  color: #9ef7ea;
  font-size: 11px;
  line-height: 1.6;
  overflow: auto;
`;

const ModuleToggleList = styled.div`
  display: grid;
  gap: 8px;
`;

const ModuleToggle = styled.label`
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.md};
  background: rgba(9, 13, 19, 0.62);
  padding: 10px;
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 10px;
  cursor: pointer;
`;

const Checkbox = styled.input`
  margin-top: 3px;
  accent-color: ${({ theme }) => theme.colors.accent};
`;

const ModuleName = styled.div`
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  color: ${({ theme }) => theme.colors.textPrimary};
  font-size: 12px;
  font-weight: 900;
`;

const ConfidenceBadge = styled.span`
  width: max-content;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: 999px;
  color: ${({ theme }) => theme.colors.textMuted};
  padding: 4px 7px;
  font-size: 10px;
  font-weight: 800;
`;

const ModuleSummary = styled.p`
  margin: 5px 0 0;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 11px;
  line-height: 1.45;
`;

const PacketToolbar = styled.div`
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
`;

const ButtonGroup = styled.div`
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
`;

const PacketPaper = styled.article`
  color: #172033;
  background: #fbfaf7;
  border-radius: ${({ theme }) => theme.radius.md};
  border: 1px solid rgba(15, 23, 42, 0.14);
  box-shadow: 0 18px 42px rgba(0, 0, 0, 0.26);
  padding: 34px;
  display: grid;
  gap: 18px;
  font-family:
    Inter,
    ui-sans-serif,
    system-ui,
    -apple-system,
    BlinkMacSystemFont,
    "Segoe UI",
    sans-serif;

  .packet-section {
    break-inside: avoid;
    border-top: 1px solid rgba(23, 32, 51, 0.18);
    padding-top: 16px;
    display: grid;
    gap: 10px;
  }

  .packet-hero {
    border-top: 0;
    padding: 0 0 8px;
  }

  .packet-eyebrow {
    margin: 0;
    color: #64748b;
    font-size: 10px;
    font-weight: 900;
    letter-spacing: 0.8px;
    text-transform: uppercase;
  }

  h1,
  h2 {
    margin: 0;
    color: #101827;
  }

  h1 {
    font-size: 30px;
    line-height: 1.05;
  }

  h2 {
    font-size: 17px;
  }

  p {
    margin: 0;
    line-height: 1.5;
  }

  .packet-lead {
    margin-top: 10px;
    max-width: 760px;
    color: #334155;
    font-size: 13px;
  }

  .packet-purpose,
  .packet-metric-grid,
  .packet-prompt-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 8px;
  }

  .packet-purpose span,
  .packet-metric,
  .packet-prompt {
    border: 1px solid rgba(23, 32, 51, 0.16);
    border-radius: 8px;
    background: #ffffff;
    padding: 10px;
  }

  .packet-purpose span {
    color: #0f766e;
    font-size: 11px;
    font-weight: 900;
    text-align: center;
    text-transform: uppercase;
  }

  .packet-metric span,
  .packet-driver p,
  .packet-cluster p,
  .packet-cluster small,
  .packet-note {
    color: #475569;
    font-size: 11px;
  }

  .packet-metric strong {
    display: block;
    margin: 4px 0;
    color: #101827;
    font-size: 20px;
  }

  .packet-driver-list,
  .packet-cluster-list {
    display: grid;
    gap: 8px;
  }

  .packet-driver,
  .packet-cluster {
    border: 1px solid rgba(23, 32, 51, 0.14);
    border-radius: 8px;
    background: #ffffff;
    padding: 10px;
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto auto;
    gap: 12px;
    align-items: start;
  }

  .packet-driver span,
  .packet-cluster span {
    color: #b91c1c;
    font-weight: 900;
  }

  .packet-driver em,
  .packet-cluster em {
    color: #0f766e;
    font-size: 11px;
    font-style: normal;
    font-weight: 900;
  }

  .packet-cluster small {
    display: block;
    margin-top: 5px;
  }

  .packet-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 10px;
  }

  .packet-table th,
  .packet-table td {
    border: 1px solid rgba(23, 32, 51, 0.16);
    padding: 7px;
    text-align: left;
    vertical-align: top;
  }

  .packet-table th {
    background: #eef2f7;
    color: #334155;
    font-size: 9px;
    text-transform: uppercase;
    letter-spacing: 0.4px;
  }

  .packet-prompt {
    min-height: 96px;
    display: grid;
    align-content: space-between;
    gap: 18px;
  }

  .packet-prompt strong {
    font-size: 12px;
  }

  .packet-answer-line {
    border-bottom: 1px solid rgba(23, 32, 51, 0.35);
    height: 18px;
  }

  @media (max-width: 760px) {
    padding: 18px;

    .packet-purpose,
    .packet-metric-grid,
    .packet-prompt-grid,
    .packet-driver,
    .packet-cluster {
      grid-template-columns: 1fr;
    }
  }

  @media print {
    box-shadow: none;
    border: 0;
    border-radius: 0;
    padding: 0;
  }
`;

function coerceNullableText(value) {
  return value.trim() ? value : null;
}

function limitMetadataValue(key, value) {
  const maxLength = METADATA_LIMITS[key];
  if (!maxLength || typeof value !== 'string') {
    return value;
  }
  return value.slice(0, maxLength);
}

function getMetadataLength(value) {
  return (value ?? '').length;
}

function getMetadataCountTone(length, limit) {
  if (length > limit) {
    return 'error';
  }
  if (length >= limit - 10) {
    return 'warning';
  }
  return 'default';
}

function createDefaultReportRequest() {
  const isSpotlight = DEFAULT_REPORT_TYPE === SPOTLIGHT_REPORT_TYPE;

  return {
    report_type: DEFAULT_REPORT_TYPE,
    title: isSpotlight ? spotlightPacketMeta.title : null,
    subtitle: isSpotlight ? spotlightPacketMeta.period : null,
    notes: isSpotlight ? spotlightPacketMeta.summary : null,
    filters: getDefaultFilters(DEFAULT_REPORT_TYPE),
    date_scope: {
      ...(isSpotlight
        ? {
            mode: 'custom',
            ...spotlightReportDateScope,
          }
        : {
            mode: 'tax_year',
            year: 2025,
          }),
    },
    sort: DEFAULT_REPORT_SORT,
  };
}

function getEffectiveDateRange(dateScope) {
  if (dateScope.mode === 'tax_year') {
    const year = Number.parseInt(String(dateScope.year), 10);
    if (!Number.isInteger(year)) {
      return {
        from: null,
        to: null,
      };
    }

    return {
      from: `${year}-01-01`,
      to: `${year}-12-31`,
    };
  }

  return {
    from: dateScope.from || null,
    to: dateScope.to || null,
  };
}

function validateDateScope(dateScope) {
  if (dateScope.mode === 'tax_year') {
    const year = Number.parseInt(String(dateScope.year), 10);
    if (!Number.isInteger(year) || year < 1) {
      return 'Tax year mode requires a valid year.';
    }
    return null;
  }

  if (!dateScope.from || !dateScope.to) {
    return 'Custom date scope requires both a start date and an end date.';
  }

  if (dateScope.from > dateScope.to) {
    return 'Custom date scope requires the start date to be on or before the end date.';
  }

  return null;
}

function validateMetadata(request) {
  const metadataFields = [
    ['title', 'Title'],
    ['subtitle', 'Subtitle'],
    ['notes', 'Notes'],
  ];

  for (const [key, label] of metadataFields) {
    const limit = METADATA_LIMITS[key];
    const length = getMetadataLength(request[key]);
    if (length > limit) {
      return `${label} must be ${limit} characters or fewer, including spaces.`;
    }
  }

  return null;
}

function buildPayload(request) {
  const normalizedDateScope =
    request.date_scope.mode === 'tax_year'
      ? {
          mode: 'tax_year',
          year: Number.parseInt(String(request.date_scope.year), 10),
        }
      : {
          mode: 'custom',
          from: request.date_scope.from,
          to: request.date_scope.to,
        };

  return {
    report_type: request.report_type,
    title: coerceNullableText(request.title ?? ''),
    subtitle: coerceNullableText(request.subtitle ?? ''),
    notes: coerceNullableText(request.notes ?? ''),
    filters: request.filters,
    date_scope: normalizedDateScope,
    sort: request.sort,
  };
}

function getActiveFilterEntries(filters) {
  return Object.entries(filters ?? {}).filter(([, value]) => {
    if (value === null || value === undefined) {
      return false;
    }
    if (typeof value === 'string') {
      return value.trim() !== '';
    }
    if (Array.isArray(value)) {
      return value.length > 0;
    }
    if (typeof value === 'object') {
      return Object.keys(value).length > 0;
    }
    return true;
  });
}

function formatFilterValue(value) {
  if (Array.isArray(value)) {
    return value.join(', ');
  }
  if (typeof value === 'object' && value !== null) {
    return JSON.stringify(value);
  }
  return String(value);
}

export function ReportsPage() {
  const toast = useToast();
  const [reportRequest, setReportRequest] = useState(createDefaultReportRequest);
  const [includedSpotlightModules, setIncludedSpotlightModules] = useState(() =>
    spotlightMeetingPacketModules
      .filter((module) => module.includedInReport)
      .map((module) => module.id),
  );
  const [submitStatus, setSubmitStatus] = useState({
    state: 'idle',
    message: 'Select a report type and parameters, then generate the PDF.',
  });

  const selectedReportType = getReportTypeConfig(reportRequest.report_type);
  const isSpotlightPacket = reportRequest.report_type === SPOTLIGHT_REPORT_TYPE;
  const spotlightReport = useSpotlightReportModel({ enabled: isSpotlightPacket });
  const isSpotlightPublicationBlocked = Boolean(
    spotlightReport.reportModel?.publication?.blocked,
  );
  const spotlightPublicationReasons =
    spotlightReport.reportModel?.publication?.reasons?.filter(Boolean) || [];
  const isSpotlightReportReady = Boolean(
    spotlightReport.reportModel &&
      !spotlightReport.isLoading &&
      !spotlightReport.isError &&
      !isSpotlightPublicationBlocked,
  );
  const includedSpotlightModuleSet = new Set(includedSpotlightModules);
  const visibleSpotlightModules = spotlightMeetingPacketModules.filter((module) =>
    includedSpotlightModuleSet.has(module.id),
  );
  const activeFilters = getActiveFilterEntries(reportRequest.filters);
  const effectiveDateRange = getEffectiveDateRange(reportRequest.date_scope);
  const metadataValidationMessage = validateMetadata(reportRequest);
  const dateValidationMessage = validateDateScope(reportRequest.date_scope);
  const submitValidationMessage = metadataValidationMessage ?? dateValidationMessage;
  const payload = buildPayload(reportRequest);

  function updateRequest(updater) {
    setReportRequest((current) => updater(current));
    setSubmitStatus({
      state: 'idle',
      message: 'Changes ready. Generate to download the updated PDF.',
    });
  }

  function handleReportTypeChange(nextType) {
    const isNextSpotlight = nextType === SPOTLIGHT_REPORT_TYPE;

    updateRequest((current) => ({
      ...current,
      report_type: nextType,
      title: isNextSpotlight ? spotlightPacketMeta.title : current.title,
      subtitle: isNextSpotlight ? spotlightPacketMeta.period : current.subtitle,
      notes: isNextSpotlight ? spotlightPacketMeta.summary : current.notes,
      filters: getDefaultFilters(nextType),
      date_scope: isNextSpotlight
        ? {
            mode: 'custom',
            ...spotlightReportDateScope,
          }
        : current.date_scope,
    }));
  }

  function handleMetadataChange(key, value) {
    updateRequest((current) => ({
      ...current,
      [key]: limitMetadataValue(key, value),
    }));
  }

  function handleDateScopeModeChange(mode) {
    updateRequest((current) => ({
      ...current,
      date_scope:
        mode === 'tax_year'
          ? {
              mode: 'tax_year',
              year: 2025,
            }
          : {
              mode: 'custom',
              from: effectiveDateRange.from ?? '',
              to: effectiveDateRange.to ?? '',
            },
    }));
  }

  function handleGenerateClick() {
    const errorMessage = validateMetadata(reportRequest) ?? validateDateScope(reportRequest.date_scope);
    if (errorMessage) {
      setSubmitStatus({
        state: 'error',
        message: errorMessage,
      });
      toast.error(errorMessage);
      return;
    }

    if (isSpotlightPacket) {
      if (!isSpotlightReportReady) {
        const message = isSpotlightPublicationBlocked
          ? 'The current ledger checks did not reconcile, so this packet cannot be printed yet.'
          : spotlightReport.isError
            ? 'The live Spotlight report could not be loaded. Retry before printing.'
            : 'The live Spotlight report is still loading. Print will be available when it is ready.';
        setSubmitStatus({
          state: spotlightReport.isError || isSpotlightPublicationBlocked ? 'error' : 'loading',
          message,
        });
        toast.error(message);
        return;
      }
      setSubmitStatus({
        state: 'success',
        message: 'Packet preview is ready. Use the print dialog to save as PDF.',
      });
      window.print();
      return;
    }

    setSubmitStatus({
      state: 'loading',
      message: 'Generating report PDF...',
    });

    generateReport(payload)
      .then((result) => {
        setSubmitStatus({
          state: 'success',
          message: `Downloaded ${result.filename}`,
        });
        toast.success(`Downloaded ${result.filename}`);
      })
      .catch((error) => {
        const message = error instanceof Error ? error.message : 'Failed to generate report.';
        setSubmitStatus({
          state: 'error',
          message,
        });
        toast.error(message);
      });
  }

  function handleSpotlightModuleToggle(moduleId) {
    setIncludedSpotlightModules((current) => {
      if (current.includes(moduleId)) {
        return current.filter((id) => id !== moduleId);
      }
      return [...current, moduleId];
    });
    setSubmitStatus({
      state: 'idle',
      message: 'Spotlight packet selection updated. Preview reflects the current modules.',
    });
  }

  function handleExportSpotlightJSON() {
    if (!isSpotlightReportReady) {
      const message = isSpotlightPublicationBlocked
        ? 'The current ledger checks did not reconcile, so this packet cannot be exported yet.'
        : spotlightReport.isError
          ? 'The live Spotlight report could not be loaded. Retry before exporting.'
          : 'The live Spotlight report is still loading. Export will be available when it is ready.';
      setSubmitStatus({
        state: spotlightReport.isError || isSpotlightPublicationBlocked ? 'error' : 'loading',
        message,
      });
      toast.error(message);
      return;
    }

    const packet = exportSpotlightMeetingPacketJSON(
      includedSpotlightModules,
      spotlightReport.reportModel,
    );
    const blob = new Blob([JSON.stringify(packet, null, 2)], {
      type: 'application/json',
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'spotlight-meeting-packet-apr-jul-2026.json';
    link.click();
    URL.revokeObjectURL(url);
    toast.success('Exported Spotlight packet JSON');
  }

  return (
    <Page>
      <Hero>
        <Eyebrow>Phase 2</Eyebrow>
        <Title>Reports</Title>
        <Description>
          Build a structured report request from reusable configuration, then generate a printable
          PDF from the backend. Metadata, date scope, and config-derived filters stay generic so
          new report types can plug in without changing the page shape.
        </Description>
      </Hero>

      <Content>
        <Card>
          <CardHeader>
            <CardTitle>Report Builder</CardTitle>
            <CardDescription>
              {isSpotlightPacket
                ? 'Choose the Spotlight modules to include, then print the preview as a polished household finance PDF.'
                : 'Report type drives default filters from configuration. The page only works with a generic filters object so new report definitions can plug in later without changing the builder shape.'}
            </CardDescription>
          </CardHeader>

          <Section>
            <SectionTitle>Report Type</SectionTitle>
            <Field>
              Report definition
              <Select
                value={reportRequest.report_type}
                onChange={(event) => handleReportTypeChange(event.target.value)}
              >
                {reportTypes.map((reportType) => (
                  <option key={reportType.value} value={reportType.value}>
                    {reportType.label}
                  </option>
                ))}
              </Select>
            </Field>
            <InlineNote>
              {selectedReportType?.description ?? 'No report type configuration found.'}
            </InlineNote>
          </Section>

          {isSpotlightPacket ? (
            <Section>
              <SectionTitle>Spotlight Modules</SectionTitle>
              <ModuleToggleList>
                {spotlightMeetingPacketModules.map((module) => (
                  <ModuleToggle key={module.id}>
                    <Checkbox
                      type="checkbox"
                      checked={includedSpotlightModuleSet.has(module.id)}
                      onChange={() => handleSpotlightModuleToggle(module.id)}
                    />
                    <div>
                      <ModuleName>
                        <span>{module.title}</span>
                        <ConfidenceBadge>{module.confidence}</ConfidenceBadge>
                      </ModuleName>
                      <ModuleSummary>{module.summary}</ModuleSummary>
                    </div>
                  </ModuleToggle>
                ))}
              </ModuleToggleList>
              <InlineNote>
                Every module exposes renderInteractive(), renderPDF(), exportJSON(), title, summary,
                confidence, and includedInReport.
              </InlineNote>
            </Section>
          ) : null}

          <Section>
            <SectionTitle>Metadata</SectionTitle>
            <Grid>
              <Field>
                <FieldHeader>
                  <FieldLabel>Title</FieldLabel>
                  <FieldCount
                    $tone={getMetadataCountTone(
                      getMetadataLength(reportRequest.title),
                      METADATA_LIMITS.title,
                    )}
                  >
                    {getMetadataLength(reportRequest.title)}/{METADATA_LIMITS.title}
                  </FieldCount>
                </FieldHeader>
                <Input
                  value={reportRequest.title ?? ''}
                  placeholder="Optional report title"
                  maxLength={METADATA_LIMITS.title}
                  onChange={(event) => handleMetadataChange('title', event.target.value)}
                />
              </Field>
              <Field>
                <FieldHeader>
                  <FieldLabel>Subtitle</FieldLabel>
                  <FieldCount
                    $tone={getMetadataCountTone(
                      getMetadataLength(reportRequest.subtitle),
                      METADATA_LIMITS.subtitle,
                    )}
                  >
                    {getMetadataLength(reportRequest.subtitle)}/{METADATA_LIMITS.subtitle}
                  </FieldCount>
                </FieldHeader>
                <Input
                  value={reportRequest.subtitle ?? ''}
                  placeholder="Optional subtitle"
                  maxLength={METADATA_LIMITS.subtitle}
                  onChange={(event) => handleMetadataChange('subtitle', event.target.value)}
                />
              </Field>
            </Grid>
            <Field>
              <FieldHeader>
                <FieldLabel>Notes</FieldLabel>
                <FieldCount
                  $tone={getMetadataCountTone(
                    getMetadataLength(reportRequest.notes),
                    METADATA_LIMITS.notes,
                  )}
                >
                  {getMetadataLength(reportRequest.notes)}/{METADATA_LIMITS.notes}
                </FieldCount>
              </FieldHeader>
              <Textarea
                value={reportRequest.notes ?? ''}
                placeholder="Optional notes shown in the report context."
                maxLength={METADATA_LIMITS.notes}
                onChange={(event) => handleMetadataChange('notes', event.target.value)}
              />
              <InlineNote>Character limits include spaces to preserve header space in the PDF.</InlineNote>
            </Field>
            {metadataValidationMessage ? (
              <InlineNote $tone="error">{metadataValidationMessage}</InlineNote>
            ) : null}
          </Section>

          <Section>
            <SectionTitle>Date Scope</SectionTitle>
            <ModeSwitch>
              <ModeButton
                type="button"
                $active={reportRequest.date_scope.mode === 'tax_year'}
                onClick={() => handleDateScopeModeChange('tax_year')}
              >
                Tax Year
              </ModeButton>
              <ModeButton
                type="button"
                $active={reportRequest.date_scope.mode === 'custom'}
                onClick={() => handleDateScopeModeChange('custom')}
              >
                Custom Range
              </ModeButton>
            </ModeSwitch>

            {reportRequest.date_scope.mode === 'tax_year' ? (
              <Grid>
                <Field>
                  Year
                  <Input
                    type="number"
                    min="1"
                    step="1"
                    value={reportRequest.date_scope.year}
                    onChange={(event) =>
                      updateRequest((current) => ({
                        ...current,
                        date_scope: {
                          mode: 'tax_year',
                          year:
                            event.target.value === ''
                              ? ''
                              : Number.parseInt(event.target.value, 10),
                        },
                      }))
                    }
                  />
                </Field>
                <Field>
                  Computed range
                  <Input
                    value={
                      effectiveDateRange.from && effectiveDateRange.to
                        ? `${effectiveDateRange.from} -> ${effectiveDateRange.to}`
                        : 'Enter a valid year'
                    }
                    readOnly
                  />
                </Field>
              </Grid>
            ) : (
              <Grid>
                <Field>
                  From
                  <Input
                    type="date"
                    value={reportRequest.date_scope.from}
                    onChange={(event) =>
                      updateRequest((current) => ({
                        ...current,
                        date_scope: {
                          ...current.date_scope,
                          from: event.target.value,
                        },
                      }))
                    }
                  />
                </Field>
                <Field>
                  To
                  <Input
                    type="date"
                    value={reportRequest.date_scope.to}
                    onChange={(event) =>
                      updateRequest((current) => ({
                        ...current,
                        date_scope: {
                          ...current.date_scope,
                          to: event.target.value,
                        },
                      }))
                    }
                  />
                </Field>
              </Grid>
            )}

            <InlineNote $tone={dateValidationMessage ? 'error' : 'accent'}>
              {dateValidationMessage ??
                `Effective range: ${effectiveDateRange.from} -> ${effectiveDateRange.to}`}
            </InlineNote>
          </Section>

          <Section>
            <SectionTitle>Config-Driven Filters</SectionTitle>
            {activeFilters.length ? (
              <FilterList>
                {activeFilters.map(([key, value]) => (
                  <FilterChip key={key}>
                    <FilterKey>{key}</FilterKey>
                    <span>{formatFilterValue(value)}</span>
                  </FilterChip>
                ))}
              </FilterList>
            ) : (
              <InlineNote>No active filters for the selected report type.</InlineNote>
            )}
            <InlineNote>
              Filters are derived from the selected report configuration and stored as a generic
              object on the request payload.
            </InlineNote>
          </Section>

          <ActionRow>
            <div>
              <Button
                type="button"
                $primary
                disabled={
                  submitStatus.state === 'loading' ||
                  Boolean(submitValidationMessage) ||
                  (isSpotlightPacket && !isSpotlightReportReady)
                }
                onClick={handleGenerateClick}
              >
                {isSpotlightPacket && spotlightReport.isLoading
                  ? 'Loading Spotlight…'
                  : submitStatus.state === 'loading'
                  ? 'Generating...'
                  : isSpotlightPacket
                    ? 'Print / Save PDF'
                    : 'Generate PDF'}
              </Button>
              {isSpotlightPacket ? (
                <Button
                  type="button"
                  disabled={!isSpotlightReportReady}
                  onClick={handleExportSpotlightJSON}
                >
                  Export JSON
                </Button>
              ) : null}
            </div>
            <ActionNote>
              {isSpotlightPacket
                ? 'The browser print dialog can save the packet preview as a PDF.'
                : 'The backend responds with a downloadable PDF attachment.'}
            </ActionNote>
          </ActionRow>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>{isSpotlightPacket ? 'Packet Preview' : 'Scope Summary'}</CardTitle>
            <CardDescription>
              {isSpotlightPacket
                ? 'Print-ready view of the included Spotlight modules. This is designed to read like a household meeting packet, not a raw export.'
                : 'Read-only view of the current request envelope and the effective scope it resolves to.'}
            </CardDescription>
          </CardHeader>

          {isSpotlightPacket ? (
            <PacketToolbar>
              <ActionNote>
                {visibleSpotlightModules.length} of {spotlightMeetingPacketModules.length} modules included
              </ActionNote>
              <ButtonGroup>
                <Button
                  type="button"
                  $primary
                  disabled={!isSpotlightReportReady}
                  onClick={handleGenerateClick}
                >
                  Print / Save PDF
                </Button>
                <Button
                  type="button"
                  disabled={!isSpotlightReportReady}
                  onClick={handleExportSpotlightJSON}
                >
                  Export JSON
                </Button>
              </ButtonGroup>
            </PacketToolbar>
          ) : (
            <Section>
              <SummaryList>
                <SummaryItem>
                  <SummaryLabel>Selected report type</SummaryLabel>
                  <SummaryValue>{selectedReportType?.label ?? payload.report_type}</SummaryValue>
                </SummaryItem>
                <SummaryItem>
                  <SummaryLabel>Effective date range</SummaryLabel>
                  <SummaryValue>
                    {effectiveDateRange.from && effectiveDateRange.to
                      ? `${effectiveDateRange.from} -> ${effectiveDateRange.to}`
                      : 'Incomplete date scope'}
                  </SummaryValue>
                </SummaryItem>
                <SummaryItem>
                  <SummaryLabel>Active filters</SummaryLabel>
                  <SummaryValue>
                    {activeFilters.length
                      ? activeFilters
                          .map(([key, value]) => `${key}: ${formatFilterValue(value)}`)
                          .join(', ')
                      : 'None'}
                  </SummaryValue>
                </SummaryItem>
              </SummaryList>
            </Section>
          )}

          <StatusBanner $status={submitStatus.state}>{submitStatus.message}</StatusBanner>

          {isSpotlightPacket ? (
            spotlightReport.isLoading ? (
              <StatusBanner $status="loading" role="status" aria-live="polite">
                Loading the current April–July ledger evidence for this packet…
              </StatusBanner>
            ) : spotlightReport.isError ? (
              <StatusBanner $status="error" role="alert">
                <ActionRow>
                  <span>
                    The live Spotlight report could not be loaded. No stale packet values are being
                    shown.
                    {spotlightReport.error instanceof Error && spotlightReport.error.message
                      ? ` ${spotlightReport.error.message}`
                      : ''}
                  </span>
                  <Button type="button" onClick={() => spotlightReport.refetch()}>
                    Retry
                  </Button>
                </ActionRow>
              </StatusBanner>
            ) : isSpotlightPublicationBlocked ? (
              <StatusBanner $status="error" role="alert">
                <ActionRow>
                  <span>
                    The current ledger checks did not reconcile, so the packet preview, print, and
                    export are paused.
                    {spotlightPublicationReasons.length
                      ? ` ${spotlightPublicationReasons.join(' ')}`
                      : ''}
                  </span>
                  <Button type="button" onClick={() => spotlightReport.refetch()}>
                    Refresh checks
                  </Button>
                </ActionRow>
              </StatusBanner>
            ) : spotlightReport.reportModel ? (
              <PacketPaper className="spotlight-print-root">
                {visibleSpotlightModules.map((module) => (
                  <div key={module.id}>{module.renderPDF(spotlightReport.reportModel)}</div>
                ))}
              </PacketPaper>
            ) : (
              <StatusBanner role="status">
                No live Spotlight report is available for the selected April–July scope.
              </StatusBanner>
            )
          ) : (
            <Section>
              <SectionTitle>Request Payload</SectionTitle>
              <Preview>{JSON.stringify(payload, null, 2)}</Preview>
            </Section>
          )}
        </Card>
      </Content>
    </Page>
  );
}
