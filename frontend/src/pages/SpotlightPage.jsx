/* eslint-disable react-refresh/only-export-components */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  LabelList,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import styled from 'styled-components';
import {
  addTagsByNames,
  applyMerchantToMatchingTransactions,
  deleteTransactionMerchantLocationOverlay,
  deleteTransactionTag,
  patchTransactionCategory,
  updateTransactionDescriptionOverlay,
  updateTransactionMerchantLocationOverlay,
  updateTransactionMetadataOverlay,
  updateTransactionNotesOverlay,
  upsertTransactionDescriptionAlias,
} from '../api/transactions';
import { listTaxonomyGroups } from '../api/taxonomy';
import { TransactionEditorPanel } from '../components/transactions/TransactionEditorPanel';
import { spotlightReportDateScope } from '../config/reportTypes';
import { usePrivacyMode } from '../privacy/PrivacyModeContext';
import {
  getPrivacyCategoryPath,
  getPrivacyDisplayDescription,
  getPrivacyTags,
  hasPrivateTags,
} from '../utils/privacy';
import { getSpotlightEvidenceKey, moneyToCents } from './spotlight/spotlightReportModel';
import { useSpotlightReportModel } from './spotlight/useSpotlightReportModel';

const MONTHS = [
  { key: '2026-04', label: 'April', short: 'Apr', end: '2026-04-30' },
  { key: '2026-05', label: 'May', short: 'May', end: '2026-05-31' },
  { key: '2026-06', label: 'June', short: 'Jun', end: '2026-06-30' },
  { key: '2026-07', label: 'July', short: 'Jul', end: '2026-07-31' },
];

const CHAPTERS = [
  { id: 'scope', number: '01', label: 'Scope and reliability' },
  { id: 'overview', number: '02', label: 'Four-month overview' },
  { id: 'change', number: '03', label: 'What changed' },
  { id: 'composition', number: '04', label: 'Where outflow went' },
  { id: 'drivers', number: '05', label: 'Major drivers' },
  { id: 'patterns', number: '06', label: 'Observed cost patterns' },
  { id: 'context', number: '07', label: 'Context and attribution' },
  { id: 'evidence', number: '08', label: 'Supporting activity' },
  { id: 'discussion', number: '09', label: 'Worth discussing' },
];

const GROUP_COLORS = [
  '#5eead4',
  '#7dd3fc',
  '#c4b5fd',
  '#fbbf24',
  '#a3e635',
  '#f0abfc',
  '#fb923c',
  '#94a3b8',
  '#67e8f9',
];

const EMPTY_SELECTION = {
  id: 'all',
  label: 'All included April–July activity',
  currentKeys: null,
  comparisonKeys: [],
  claimType: 'Fact',
  source: 'calculated',
};

const dollarFormatter = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const compactDollarFormatter = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  notation: 'compact',
  maximumFractionDigits: 1,
});

function formatCents(cents, { signed = false } = {}) {
  const value = Number(cents || 0) / 100;
  const formatted = dollarFormatter.format(Math.abs(value));
  if (signed) {
    return `${value >= 0 ? '+' : '−'}${formatted}`;
  }
  return value < 0 ? `−${formatted}` : formatted;
}

function formatCompactDollars(value) {
  const number = Number(value || 0);
  if (number === 0) {
    return '$0';
  }
  return `${number < 0 ? '−' : ''}${compactDollarFormatter.format(Math.abs(number))}`;
}

function formatDate(dateValue, options = {}) {
  if (!dateValue) {
    return 'No posted activity';
  }
  const date = new Date(`${dateValue}T12:00:00Z`);
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    ...(options.year === false ? {} : { year: 'numeric' }),
    timeZone: 'UTC',
  }).format(date);
}

function getErrorMessage(error) {
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return typeof error === 'string' && error ? error : 'Unknown error';
}

function rowKey(row) {
  return row?.evidenceKey
    || getSpotlightEvidenceKey(row)
    || row?.row_key
    || `${row?.id}:base:${row?.effective_type || 'base'}`;
}

function getRowCents(row) {
  return Number.isInteger(row?.amountCents) ? row.amountCents : moneyToCents(row?.amount);
}

function isUnclassified(row) {
  const categoryId = row?.category_id ?? row?.categoryId;
  const groupName = row?.group_name ?? row?.groupName;
  const classificationActive = row?.classification_is_active ?? row?.classificationIsActive;
  return !categoryId
    || classificationActive === false
    || String(groupName || '').trim().toLowerCase() === 'unclassified';
}

function distinctPostedCount(rows) {
  return new Set(rows.map((row) => row.id ?? row.postedTransactionId ?? row.transactionId).filter((id) => id !== null && id !== undefined)).size;
}

function summarizeRows(rows) {
  let postedInflowCents = 0;
  let outflowCents = 0;
  let netCents = 0;
  rows.forEach((row) => {
    const cents = getRowCents(row);
    netCents += cents;
    if (cents > 0) {
      postedInflowCents += cents;
    } else if (cents < 0) {
      outflowCents += Math.abs(cents);
    }
  });
  return {
    postedInflowCents,
    outflowCents,
    netCents,
    effectiveLineCount: rows.length,
    postedTransactionCount: distinctPostedCount(rows),
    evidenceKeys: rows.map(rowKey),
  };
}

function percentage(part, whole) {
  if (!whole) {
    return 0;
  }
  return Math.round((part / whole) * 1000) / 10;
}

function groupRows(rows, identity, initializer, accumulator) {
  const map = new Map();
  rows.forEach((row) => {
    const key = identity(row);
    if (!map.has(key)) {
      map.set(key, initializer(row, key));
    }
    accumulator(map.get(key), row);
  });
  return Array.from(map.values());
}

function derivePresentationData(reportModel) {
  const rows = Array.isArray(reportModel?.transactionRows)
    ? reportModel.transactionRows.map((row) => ({ ...row, evidenceKey: getSpotlightEvidenceKey(row) }))
    : Array.isArray(reportModel?.evidenceRows)
      ? reportModel.evidenceRows
    : [];
  const includedRows = rows.filter((row) => (row.is_transfer ?? row.isTransfer) !== true);
  const evidenceByKey = new Map(includedRows.map((row) => [rowKey(row), row]));
  const latestDate = reportModel?.dataThrough
    || includedRows.reduce((latest, row) => String(row.date || '') > latest ? row.date : latest, '');
  const totals = summarizeRows(includedRows);
  const accounts = Array.from(new Set(includedRows.map((row) => row.account).filter(Boolean))).sort();

  const months = MONTHS.map((definition) => {
    const monthRows = includedRows.filter((row) => String(row.date || '').startsWith(definition.key));
    const summary = summarizeRows(monthRows);
    const outflowRows = monthRows.filter((row) => getRowCents(row) < 0);
    const unclassifiedRows = outflowRows.filter(isUnclassified);
    const unclassifiedOutflowCents = summarizeRows(unclassifiedRows).outflowCents;
    const classifiedOutflowCents = Math.max(0, summary.outflowCents - unclassifiedOutflowCents);
    return {
      ...definition,
      ...summary,
      rows: monthRows,
      isPartial: Boolean(latestDate && latestDate.startsWith(definition.key) && latestDate < definition.end),
      coverage: {
        classifiedOutflowCents,
        unclassifiedOutflowCents,
        classifiedLineCount: outflowRows.length - unclassifiedRows.length,
        unclassifiedLineCount: unclassifiedRows.length,
        outflowLineCount: outflowRows.length,
        classifiedShare: percentage(classifiedOutflowCents, summary.outflowCents),
        unclassifiedShare: percentage(unclassifiedOutflowCents, summary.outflowCents),
        unclassifiedKeys: unclassifiedRows.map(rowKey),
      },
    };
  });

  const outflowRows = includedRows.filter((row) => getRowCents(row) < 0);
  const classifiedRows = outflowRows.filter((row) => !isUnclassified(row));
  const unclassifiedRows = outflowRows.filter(isUnclassified);
  const taggedRows = includedRows.filter((row) => (row.tags || []).length > 0);
  const merchantRows = includedRows.filter((row) => String(row.merchant || '').trim());

  const groups = groupRows(
    outflowRows,
    (row) => String(row.group_id ?? 'unclassified'),
    (row, key) => ({
      id: row.group_id ?? null,
      identity: key,
      name: row.group_name || 'Unclassified',
      outflowCents: 0,
      effectiveLineCount: 0,
      evidenceKeys: [],
      months: Object.fromEntries(MONTHS.map((month) => [month.key, {
        outflowCents: 0,
        effectiveLineCount: 0,
        evidenceKeys: [],
      }])),
    }),
    (group, row) => {
      const cents = Math.abs(getRowCents(row));
      const monthKey = String(row.date || '').slice(0, 7);
      group.outflowCents += cents;
      group.effectiveLineCount += 1;
      group.evidenceKeys.push(rowKey(row));
      if (group.months[monthKey]) {
        group.months[monthKey].outflowCents += cents;
        group.months[monthKey].effectiveLineCount += 1;
        group.months[monthKey].evidenceKeys.push(rowKey(row));
      }
    },
  ).sort((a, b) => b.outflowCents - a.outflowCents || a.name.localeCompare(b.name));
  groups.forEach((group, index) => {
    group.color = GROUP_COLORS[index % GROUP_COLORS.length];
  });

  const categories = groupRows(
    outflowRows,
    (row) => String(row.category_id ?? 'unclassified'),
    (row, key) => ({
      id: row.category_id ?? null,
      identity: key,
      name: row.category_name || 'Uncategorized',
      groupId: row.group_id ?? null,
      groupName: row.group_name || 'Unclassified',
      outflowCents: 0,
      effectiveLineCount: 0,
      evidenceKeys: [],
      months: Object.fromEntries(MONTHS.map((month) => [month.key, {
        outflowCents: 0,
        effectiveLineCount: 0,
        evidenceKeys: [],
      }])),
    }),
    (category, row) => {
      const cents = Math.abs(getRowCents(row));
      const monthKey = String(row.date || '').slice(0, 7);
      category.outflowCents += cents;
      category.effectiveLineCount += 1;
      category.evidenceKeys.push(rowKey(row));
      if (category.months[monthKey]) {
        category.months[monthKey].outflowCents += cents;
        category.months[monthKey].effectiveLineCount += 1;
        category.months[monthKey].evidenceKeys.push(rowKey(row));
      }
    },
  ).sort((a, b) => b.outflowCents - a.outflowCents || a.name.localeCompare(b.name));

  const categoriesByMonth = Object.fromEntries(MONTHS.map((month) => [
    month.key,
    categories
      .filter((category) => category.months[month.key].outflowCents > 0)
      .map((category) => ({ ...category, ...category.months[month.key] }))
      .sort((a, b) => b.outflowCents - a.outflowCents || a.name.localeCompare(b.name)),
  ]));

  const deltas = {};
  MONTHS.slice(1).forEach((month, index) => {
    const baselineMonth = MONTHS[index];
    const partialCutoff = latestDate
      && latestDate.startsWith(month.key)
      && latestDate < month.end
      ? Number(latestDate.slice(8, 10))
      : null;
    const currentRows = outflowRows.filter((row) => (
      String(row.date || '').startsWith(month.key)
      && (!partialCutoff || Number(String(row.date).slice(8, 10)) <= partialCutoff)
    ));
    const baselineRows = outflowRows.filter((row) => (
      String(row.date || '').startsWith(baselineMonth.key)
      && (!partialCutoff || Number(String(row.date).slice(8, 10)) <= partialCutoff)
    ));
    const currentByCategory = new Map();
    const baselineByCategory = new Map();
    const indexRows = (target, source) => source.forEach((row) => {
      const key = String(row.category_id ?? 'unclassified');
      if (!target.has(key)) {
        target.set(key, {
          id: row.category_id ?? null,
          name: row.category_name || 'Uncategorized',
          groupId: row.group_id ?? null,
          groupName: row.group_name || 'Unclassified',
          outflowCents: 0,
          effectiveLineCount: 0,
          evidenceKeys: [],
        });
      }
      const item = target.get(key);
      item.outflowCents += Math.abs(getRowCents(row));
      item.effectiveLineCount += 1;
      item.evidenceKeys.push(rowKey(row));
    });
    indexRows(currentByCategory, currentRows);
    indexRows(baselineByCategory, baselineRows);
    const identities = new Set([...currentByCategory.keys(), ...baselineByCategory.keys()]);
    deltas[month.key] = {
      month,
      baselineMonth,
      partialCutoff,
      rows: Array.from(identities).map((identity) => {
        const current = currentByCategory.get(identity);
        const baseline = baselineByCategory.get(identity);
        const item = current || baseline;
        return {
          identity,
          id: item.id,
          name: item.name,
          groupId: item.groupId,
          groupName: item.groupName,
          currentCents: current?.outflowCents || 0,
          baselineCents: baseline?.outflowCents || 0,
          deltaCents: (current?.outflowCents || 0) - (baseline?.outflowCents || 0),
          currentCount: current?.effectiveLineCount || 0,
          baselineCount: baseline?.effectiveLineCount || 0,
          currentKeys: current?.evidenceKeys || [],
          comparisonKeys: baseline?.evidenceKeys || [],
        };
      }).filter((item) => item.deltaCents !== 0)
        .sort((a, b) => Math.abs(b.deltaCents) - Math.abs(a.deltaCents) || a.name.localeCompare(b.name)),
    };
  });

  const patterns = groupRows(
    outflowRows,
    (row) => {
      const merchant = String(row.merchant || '').trim();
      const description = String(row.effective_description || row.description || 'No description').trim();
      return `${merchant ? 'merchant' : 'description'}:${(merchant || description).toLocaleLowerCase()}`;
    },
    (row, key) => ({
      key,
      label: String(row.merchant || '').trim()
        || String(row.effective_description || row.description || 'No description').trim(),
      identityType: String(row.merchant || '').trim() ? 'Merchant overlay' : 'Exact effective description',
      outflowCents: 0,
      effectiveLineCount: 0,
      evidenceKeys: [],
      monthKeys: new Set(),
      months: Object.fromEntries(MONTHS.map((month) => [month.key, 0])),
    }),
    (pattern, row) => {
      const cents = Math.abs(getRowCents(row));
      const monthKey = String(row.date || '').slice(0, 7);
      pattern.outflowCents += cents;
      pattern.effectiveLineCount += 1;
      pattern.evidenceKeys.push(rowKey(row));
      pattern.monthKeys.add(monthKey);
      if (pattern.months[monthKey] !== undefined) {
        pattern.months[monthKey] += cents;
      }
    },
  ).map((pattern) => ({
    ...pattern,
    activeMonthCount: pattern.monthKeys.size,
    activeMonths: Array.from(pattern.monthKeys).sort(),
  })).sort((a, b) => b.outflowCents - a.outflowCents || a.label.localeCompare(b.label));

  const repeated = patterns.filter((pattern) => pattern.activeMonthCount >= 2);
  const single = patterns.filter((pattern) => pattern.effectiveLineCount === 1);
  const largest = [...outflowRows]
    .sort((a, b) => Math.abs(getRowCents(b)) - Math.abs(getRowCents(a)) || String(b.date).localeCompare(String(a.date)))
    .slice(0, 12);
  const context = groupRows(
    taggedRows.flatMap((row) => (row.tags || []).map((tag) => ({ row, tag }))),
    ({ tag }) => String(tag.id ?? tag.name.toLocaleLowerCase()),
    ({ tag }, key) => ({ id: tag.id ?? null, identity: key, name: tag.name, outflowCents: 0, effectiveLineCount: 0, evidenceKeys: [] }),
    (entry, { row }) => {
      const cents = getRowCents(row);
      if (cents < 0) {
        entry.outflowCents += Math.abs(cents);
      }
      entry.effectiveLineCount += 1;
      entry.evidenceKeys.push(rowKey(row));
    },
  ).sort((a, b) => b.outflowCents - a.outflowCents || a.name.localeCompare(b.name));

  const excludedTransferRows = rows.filter((row) => (row.is_transfer ?? row.isTransfer) === true);
  const unclassifiedSummary = summarizeRows(unclassifiedRows);

  return {
    rows: includedRows,
    evidenceByKey,
    totals,
    accounts,
    latestDate,
    months,
    groups,
    categories,
    categoriesByMonth,
    deltas,
    patterns,
    repeated,
    single,
    largest,
    context,
    excludedTransferRows,
    coverage: {
      classifiedOutflowCents: summarizeRows(classifiedRows).outflowCents,
      unclassifiedOutflowCents: unclassifiedSummary.outflowCents,
      unclassifiedLineCount: unclassifiedRows.length,
      unclassifiedKeys: unclassifiedRows.map(rowKey),
      classifiedShare: percentage(summarizeRows(classifiedRows).outflowCents, totals.outflowCents),
      unclassifiedShare: percentage(unclassifiedSummary.outflowCents, totals.outflowCents),
      tagLineCount: taggedRows.length,
      tagShare: percentage(taggedRows.length, includedRows.length),
      merchantLineCount: merchantRows.length,
      merchantShare: percentage(merchantRows.length, includedRows.length),
    },
  };
}

function stripEvidenceForExport(row) {
  return {
    evidence_key: rowKey(row),
    posted_transaction_id: row.id,
    split_id: row.split_id ?? null,
    effective_type: row.effective_type,
    parent_transaction_id: row.parent_transaction_id ?? null,
    date: row.date,
    account: row.account,
    amount_cents: getRowCents(row),
    original_description: row.description,
    effective_description: row.effective_description,
    merchant: row.merchant,
    location: {
      name: row.location_name,
      city: row.location_city,
      state: row.location_state,
      country: row.location_country,
    },
    group_id: row.group_id,
    group_name: row.group_name,
    category_id: row.category_id,
    category_name: row.category_name,
    classification_is_active: row.classification_is_active,
    tags: (row.tags || []).map((tag) => ({ id: tag.id, name: tag.name })),
    note_present: Boolean(row.notes_present || String(row.effective_notes || '').trim()),
    source_file: row.source_file,
    source_row: row.source_row,
    source_table: row.source_table,
  };
}

export const spotlightDecisionPrompts = [
  'Which unclassified items would be most useful to clarify together?',
  'Which repeated costs should we keep, change, or check?',
  'Which large items need shared context before the next close?',
  'What would make the next household review easier to prepare?',
];

export const spotlightPacketMeta = {
  title: 'April–July 2026 Household Finance Report',
  subtitle: 'Guided household close',
  period: 'Apr 1–Jul 31, 2026',
  purpose: 'Understand, discuss, decide',
  summary: 'A live, transfer-excluded report from the captured Gowrox accounts, with every conclusion linked back to supporting ledger activity.',
};

function PacketMetric({ label, value, detail }) {
  return (
    <article className="packet-metric">
      <span>{label}</span>
      <strong>{value}</strong>
      {detail ? <p>{detail}</p> : null}
    </article>
  );
}

function renderPacketScope(reportModel) {
  const data = derivePresentationData(reportModel);
  return (
    <section className="packet-section packet-hero">
      <p className="packet-eyebrow">{spotlightPacketMeta.subtitle}</p>
      <h1>{spotlightPacketMeta.title}</h1>
      <p className="packet-lead">
        Apr 1–Jul 31, 2026 · transfers excluded · posted through {formatDate(data.latestDate)}
      </p>
      <div className="packet-metric-grid">
        <PacketMetric label="Captured accounts" value={String(data.accounts.length)} detail={data.accounts.join(', ') || 'No accounts'} />
        <PacketMetric label="Posted transactions" value={String(data.totals.postedTransactionCount)} detail={`${data.totals.effectiveLineCount} effective lines`} />
        <PacketMetric label="Classified outflow" value={`${data.coverage.classifiedShare}%`} detail={`${data.coverage.unclassifiedShare}% still unclassified`} />
        <PacketMetric label="Data through" value={formatDate(data.latestDate, { year: false })} detail="July remains partial when the latest row is before Jul 31." />
      </div>
      <p className="packet-note">This report covers captured Gowrox accounts, not necessarily the entire household financial position.</p>
    </section>
  );
}

function renderPacketOverview(reportModel) {
  const data = derivePresentationData(reportModel);
  return (
    <section className="packet-section">
      <h2>Four-month overview</h2>
      <div className="packet-metric-grid">
        <PacketMetric label="Posted inflow" value={formatCents(data.totals.postedInflowCents)} />
        <PacketMetric label="Outflow" value={formatCents(data.totals.outflowCents)} />
        <PacketMetric label="Net" value={formatCents(data.totals.netCents, { signed: true })} />
        <PacketMetric label="Posted transactions" value={String(data.totals.postedTransactionCount)} />
      </div>
      <table className="packet-table">
        <thead><tr><th>Month</th><th>Posted inflow</th><th>Outflow</th><th>Net</th><th>Posted / effective</th></tr></thead>
        <tbody>{data.months.map((month) => (
          <tr key={month.key}><td>{month.label}{month.isPartial ? ` · through ${formatDate(data.latestDate, { year: false })}` : ''}</td><td>{formatCents(month.postedInflowCents)}</td><td>{formatCents(month.outflowCents)}</td><td>{formatCents(month.netCents, { signed: true })}</td><td>{month.postedTransactionCount} / {month.effectiveLineCount}</td></tr>
        ))}</tbody>
      </table>
    </section>
  );
}

function renderPacketChanges(reportModel) {
  const data = derivePresentationData(reportModel);
  const selected = data.deltas['2026-05']?.rows.slice(0, 8) || [];
  return (
    <section className="packet-section">
      <h2>What changed</h2>
      <p className="packet-note">May compared with April. July comparisons use matched days only while July is partial.</p>
      <table className="packet-table">
        <thead><tr><th>Category</th><th>April</th><th>May</th><th>Change</th><th>Lines</th></tr></thead>
        <tbody>{selected.map((item) => (
          <tr key={item.identity}><td>{item.groupName} / {item.name}</td><td>{formatCents(item.baselineCents)}</td><td>{formatCents(item.currentCents)}</td><td>{formatCents(item.deltaCents, { signed: true })}</td><td>{item.baselineCount} → {item.currentCount}</td></tr>
        ))}</tbody>
      </table>
    </section>
  );
}

function renderPacketComposition(reportModel) {
  const data = derivePresentationData(reportModel);
  return (
    <section className="packet-section">
      <h2>Where outflow went</h2>
      <table className="packet-table">
        <thead><tr><th>Group</th>{data.months.map((month) => <th key={month.key}>{month.short}</th>)}<th>Total</th></tr></thead>
        <tbody>{data.groups.map((group) => (
          <tr key={group.identity}><td>{group.name}</td>{data.months.map((month) => <td key={month.key}>{formatCents(group.months[month.key].outflowCents)}</td>)}<td>{formatCents(group.outflowCents)}</td></tr>
        ))}</tbody>
      </table>
    </section>
  );
}

function renderPacketPatterns(reportModel) {
  const data = derivePresentationData(reportModel);
  return (
    <section className="packet-section">
      <h2>Major drivers and observed patterns</h2>
      <table className="packet-table">
        <thead><tr><th>Merchant or description</th><th>Observed pattern</th><th>Lines</th><th>Outflow</th></tr></thead>
        <tbody>{data.patterns.slice(0, 12).map((pattern) => (
          <tr key={pattern.key}><td>{pattern.label}</td><td>{pattern.activeMonthCount >= 2 ? `Repeated in ${pattern.activeMonthCount} months` : pattern.effectiveLineCount === 1 ? 'Single occurrence in this range' : `${pattern.effectiveLineCount} occurrences within one month`}</td><td>{pattern.effectiveLineCount}</td><td>{formatCents(pattern.outflowCents)}</td></tr>
        ))}</tbody>
      </table>
      <p className="packet-note">The ledger shows observed repetition only. Recurring, fixed, variable, and one-time status have not been confirmed.</p>
    </section>
  );
}

function renderPacketEvidence(reportModel) {
  const data = derivePresentationData(reportModel);
  return (
    <section className="packet-section">
      <h2>Supporting activity</h2>
      <p className="packet-note">Largest included lines are shown here. The JSON export retains the full supporting set with provenance and without note text.</p>
      <table className="packet-table">
        <thead><tr><th>Date</th><th>Merchant or description</th><th>Group / Category</th><th>Account</th><th>Amount</th></tr></thead>
        <tbody>{data.largest.slice(0, 16).map((row) => (
          <tr key={rowKey(row)}><td>{row.date}</td><td>{row.merchant || row.effective_description || row.effectiveDescription || row.description}</td><td>{row.group_name || row.groupName || 'Unclassified'} / {row.category_name || row.categoryName || 'Uncategorized'}</td><td>{row.account}</td><td>{formatCents(getRowCents(row), { signed: true })}</td></tr>
        ))}</tbody>
      </table>
    </section>
  );
}

function renderPacketDiscussion(reportModel) {
  const data = derivePresentationData(reportModel);
  return (
    <section className="packet-section">
      <h2>Worth discussing</h2>
      <div className="packet-prompt-grid">
        {spotlightDecisionPrompts.map((prompt) => <article className="packet-prompt" key={prompt}><strong>{prompt}</strong><div className="packet-answer-line" /></article>)}
      </div>
      <p className="packet-note">{data.coverage.unclassifiedLineCount} effective lines, totaling {formatCents(data.coverage.unclassifiedOutflowCents)} of outflow, still need classification context.</p>
    </section>
  );
}

export const spotlightMeetingPacketModules = [
  { id: 'scope_and_reliability', title: 'Scope and Reliability', summary: 'Range, captured accounts, transfer treatment, data-through date, and coverage.', confidence: 'Calculated from ledger', includedInReport: true, renderInteractive: renderPacketScope, renderPDF: renderPacketScope, exportJSON: (model) => ({ scope: model?.scope, dataThrough: model?.dataThrough, coverage: model?.coverage, reconciliation: model?.reconciliation }) },
  { id: 'four_month_overview', title: 'Four-Month Overview', summary: 'Posted inflow, outflow, net, and monthly counts.', confidence: 'Calculated from ledger', includedInReport: true, renderInteractive: renderPacketOverview, renderPDF: renderPacketOverview, exportJSON: (model) => ({ totals: model?.totals, months: model?.months }) },
  { id: 'month_to_month_changes', title: 'What Changed', summary: 'Adjacent-month category changes with matched-day July treatment.', confidence: 'Calculated from ledger', includedInReport: true, renderInteractive: renderPacketChanges, renderPDF: renderPacketChanges, exportJSON: (model) => model?.deltas || [] },
  { id: 'outflow_composition', title: 'Where Outflow Went', summary: 'Structural Group and Category composition.', confidence: 'Calculated from ledger', includedInReport: true, renderInteractive: renderPacketComposition, renderPDF: renderPacketComposition, exportJSON: (model) => ({ groups: model?.groups, categories: model?.categories }) },
  { id: 'observed_patterns', title: 'Major Drivers and Patterns', summary: 'Largest activity and exact observed repetition without recurrence claims.', confidence: 'Calculated from ledger', includedInReport: true, renderInteractive: renderPacketPatterns, renderPDF: renderPacketPatterns, exportJSON: (model) => ({ largest: model?.largest, repeated: model?.repeated, single: model?.single }) },
  { id: 'supporting_activity', title: 'Supporting Activity', summary: 'Ledger-linked supporting rows and source provenance.', confidence: 'Calculated from ledger', includedInReport: true, renderInteractive: renderPacketEvidence, renderPDF: renderPacketEvidence, exportJSON: (model) => ({ evidenceCount: model?.evidenceRows?.length || 0 }) },
  { id: 'worth_discussing', title: 'Worth Discussing', summary: 'Unclassified activity and meeting prompts kept separate from conclusions.', confidence: 'Meeting input needed', includedInReport: true, renderInteractive: renderPacketDiscussion, renderPDF: renderPacketDiscussion, exportJSON: () => ({ prompts: spotlightDecisionPrompts }) },
];

export function exportSpotlightMeetingPacketJSON(includedModuleIds = null, reportModel = null, discussionItems = []) {
  const includedSet = includedModuleIds ? new Set(includedModuleIds) : null;
  const model = reportModel || null;
  return {
    meta: {
      ...spotlightPacketMeta,
      generated_at: model?.generatedAt || null,
      data_through: model?.dataThrough || null,
      scope: model?.scope || spotlightReportDateScope,
      publication: model?.publication || { blocked: true, reasons: ['Live report model was not supplied.'] },
    },
    completeness: model?.coverage || null,
    claims: model?.claims || [],
    modules: spotlightMeetingPacketModules
      .filter((module) => includedSet?.has(module.id) ?? module.includedInReport)
      .map((module) => ({ id: module.id, title: module.title, summary: module.summary, confidence: module.confidence, includedInReport: module.includedInReport, data: module.exportJSON(model) })),
    supporting_activity: model ? derivePresentationData(model).rows.map(stripEvidenceForExport) : [],
    session_discussion: discussionItems.map((item) => ({ ...item, saved_to_ledger: false })),
  };
}

const Page = styled.section`
  height: 100%;
  min-height: 0;
  overflow: auto;
  padding: 0 4px 48px 0;
  color: ${({ theme }) => theme.colors.textPrimary};

  ${({ $meeting }) => $meeting ? `
    position: fixed;
    inset: 0;
    z-index: 1000;
    height: 100vh;
    padding: 0;
    background: #090b10;
  ` : ''}

  @media print {
    position: static;
    height: auto;
    overflow: visible;
    padding: 0;
    color: #172033;
    background: #fff;
  }
`;

const MeetingBar = styled.header`
  position: sticky;
  top: 0;
  z-index: 20;
  display: grid;
  grid-template-columns: minmax(220px, 0.7fr) minmax(0, 1.4fr) auto;
  gap: 14px;
  align-items: center;
  border-bottom: 1px solid rgba(148, 163, 184, 0.22);
  background: rgba(9, 11, 16, 0.96);
  backdrop-filter: blur(18px);
  padding: 10px 18px;

  @media (max-width: 900px) {
    position: static;
    grid-template-columns: 1fr;
  }

  @media print { display: none; }
`;

const MeetingTitle = styled.div`
  display: grid;
  gap: 2px;
  min-width: 0;

  strong { font-size: 13px; }
  span { color: ${({ theme }) => theme.colors.textMuted}; font-size: 11px; }
`;

const ChapterNav = styled.nav`
  display: flex;
  gap: 5px;
  min-width: 0;
  overflow-x: auto;
  scrollbar-width: thin;
`;

const ChapterButton = styled.button`
  flex: 0 0 auto;
  border: 1px solid ${({ $active, theme }) => $active ? theme.colors.accent : theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.sm};
  background: ${({ $active }) => $active ? 'rgba(45, 212, 191, 0.16)' : 'rgba(16, 20, 29, 0.7)'};
  color: ${({ $active, theme }) => $active ? theme.colors.textPrimary : theme.colors.textMuted};
  padding: 7px 9px;
  font-size: 11px;
  font-weight: 800;
  cursor: pointer;

  &:focus-visible { outline: 2px solid #7dd3fc; outline-offset: 2px; }
`;

const ActionRow = styled.div`
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
`;

const Button = styled.button`
  border: 1px solid ${({ $primary, theme }) => $primary ? theme.colors.accent : theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.sm};
  background: ${({ $primary }) => $primary ? 'rgba(45, 212, 191, 0.16)' : 'rgba(16, 20, 29, 0.82)'};
  color: ${({ theme }) => theme.colors.textPrimary};
  padding: 8px 11px;
  font-size: 11px;
  font-weight: 800;
  cursor: pointer;

  &:hover:not(:disabled) { border-color: #7dd3fc; background: rgba(125, 211, 252, 0.12); }
  &:focus-visible { outline: 2px solid #7dd3fc; outline-offset: 2px; }
  &:disabled { opacity: 0.46; cursor: not-allowed; }
  @media print { display: none; }
`;

const ReportShell = styled.div`
  width: min(1460px, 100%);
  margin: 0 auto;
  padding: ${({ $meeting }) => $meeting ? '18px 24px 42px' : '0'};
  display: grid;
  gap: 14px;

  @media (max-width: 760px) { padding: ${({ $meeting }) => $meeting ? '12px' : '0'}; }
  @media print { width: 100%; padding: 0; gap: 16px; }
`;

const ReportHeader = styled.header`
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.lg};
  background:
    linear-gradient(115deg, rgba(45, 212, 191, 0.14), transparent 40%),
    rgba(12, 16, 24, 0.94);
  box-shadow: ${({ theme }) => theme.shadow.panel};
  padding: 18px;
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(280px, 0.7fr);
  gap: 18px;
  align-items: end;

  @media (max-width: 880px) { grid-template-columns: 1fr; }
  @media print { border-color: #cbd5e1; background: #fff; box-shadow: none; }
`;

const HeaderCopy = styled.div`
  display: grid;
  gap: 8px;
  max-width: 850px;
`;

const Eyebrow = styled.p`
  margin: 0;
  color: #5eead4;
  font-size: 11px;
  font-weight: 900;
  letter-spacing: 0.12em;
  text-transform: uppercase;

  @media print { color: #0f766e; }
`;

const MainTitle = styled.h1`
  margin: 0;
  font-size: clamp(23px, 3vw, 38px);
  line-height: 1.08;
`;

const Lead = styled.p`
  margin: 0;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 13px;
  line-height: 1.6;
  max-width: 78ch;

  @media print { color: #475569; }
`;

const HeaderActions = styled.div`
  display: grid;
  gap: 9px;
  justify-items: end;

  @media (max-width: 880px) { justify-items: start; }
  @media print { display: none; }
`;

const ScopeLine = styled.div`
  color: #cbd5e1;
  font-size: 11px;
  text-align: right;

  @media (max-width: 880px) { text-align: left; }
`;

const PublicationBanner = styled.div`
  border: 1px solid ${({ $error }) => $error ? 'rgba(251, 146, 60, 0.52)' : 'rgba(45, 212, 191, 0.38)'};
  border-radius: ${({ theme }) => theme.radius.md};
  background: ${({ $error }) => $error ? 'rgba(124, 45, 18, 0.2)' : 'rgba(15, 118, 110, 0.12)'};
  color: ${({ $error }) => $error ? '#fed7aa' : '#ccfbf1'};
  padding: 10px 12px;
  font-size: 12px;
  line-height: 1.5;

  @media print { border-color: #cbd5e1; color: #334155; background: #f8fafc; }
`;

const FocusBar = styled.div`
  position: sticky;
  top: ${({ $meeting }) => $meeting ? '64px' : '0'};
  z-index: 12;
  border: 1px solid rgba(125, 211, 252, 0.24);
  border-radius: ${({ theme }) => theme.radius.md};
  background: rgba(9, 11, 16, 0.94);
  backdrop-filter: blur(12px);
  padding: 9px 11px;
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: center;
  color: #cbd5e1;
  font-size: 11px;

  @media (max-width: 900px) { position: static; align-items: flex-start; flex-direction: column; }
  @media print { display: none; }
`;

const FocusSummary = styled.div`
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;

  strong { color: #e5edf8; }
`;

const TypeBadge = styled.span`
  border: 1px solid ${({ $type }) => $type === 'Uncertainty' ? 'rgba(251, 191, 36, 0.46)' : 'rgba(94, 234, 212, 0.36)'};
  border-radius: 999px;
  background: ${({ $type }) => $type === 'Uncertainty' ? 'rgba(251, 191, 36, 0.1)' : 'rgba(45, 212, 191, 0.1)'};
  color: ${({ $type }) => $type === 'Uncertainty' ? '#fde68a' : '#99f6e4'};
  padding: 3px 7px;
  font-size: 10px;
  font-weight: 900;
  white-space: nowrap;
`;

const MonthControls = styled.div`
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
`;

const MonthButton = styled(Button)`
  background: ${({ $active }) => $active ? 'rgba(125, 211, 252, 0.16)' : 'rgba(16, 20, 29, 0.72)'};
  border-color: ${({ $active, theme }) => $active ? '#7dd3fc' : theme.colors.borderSoft};
  color: ${({ $active, theme }) => $active ? theme.colors.textPrimary : theme.colors.textMuted};
`;

const SectionCard = styled.section`
  display: ${({ $meeting, $active }) => $meeting && !$active ? 'none' : 'grid'};
  gap: 14px;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.lg};
  background: rgba(13, 17, 25, 0.92);
  box-shadow: ${({ theme }) => theme.shadow.panel};
  padding: ${({ $meeting }) => $meeting ? 'clamp(18px, 3vw, 34px)' : '16px'};
  min-width: 0;

  @media print {
    display: grid !important;
    break-inside: avoid;
    border-color: #cbd5e1;
    border-radius: 0;
    background: #fff;
    box-shadow: none;
    padding: 14px 0;
    color: #172033;
  }
`;

const SectionHeader = styled.header`
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 14px;
  align-items: start;

  @media (max-width: 720px) { grid-template-columns: 1fr; }
`;

const SectionHeading = styled.div`
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 10px;
  align-items: start;
`;

const SectionNumber = styled.span`
  color: #5eead4;
  font-size: 11px;
  font-weight: 900;
  padding-top: 4px;
`;

const SectionTitle = styled.h2`
  margin: 0;
  font-size: clamp(17px, 1.8vw, 24px);
  line-height: 1.2;
`;

const SectionQuestion = styled.p`
  margin: 4px 0 0;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 12px;
  line-height: 1.5;
  max-width: 80ch;

  @media print { color: #475569; }
`;

const FactLine = styled.div`
  border-left: 3px solid ${({ $tone }) => $tone === 'uncertainty' ? '#fbbf24' : $tone === 'prompt' ? '#c4b5fd' : '#5eead4'};
  background: rgba(15, 23, 42, 0.55);
  padding: 10px 12px;
  display: grid;
  gap: 4px;
  font-size: 12px;
  line-height: 1.5;

  strong { color: ${({ $tone }) => $tone === 'uncertainty' ? '#fde68a' : $tone === 'prompt' ? '#ddd6fe' : '#99f6e4'}; font-size: 10px; letter-spacing: .06em; text-transform: uppercase; }
  p { margin: 0; color: #d8e2ef; }

  @media print { border-left-color: #64748b; background: #f8fafc; p { color: #334155; } strong { color: #0f172a; } }
`;

const MetricGrid = styled.div`
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 9px;

  @media (max-width: 1040px) { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  @media (max-width: 560px) { grid-template-columns: 1fr; }
`;

const MetricCard = styled.article`
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.md};
  background: rgba(7, 11, 18, 0.54);
  padding: 11px;
  display: grid;
  gap: 5px;
  min-width: 0;

  @media print { border-color: #cbd5e1; background: #fff; }
`;

const MetricLabel = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 10px;
  font-weight: 900;
  letter-spacing: .05em;
  text-transform: uppercase;

  @media print { color: #64748b; }
`;

const MetricValue = styled.strong`
  color: ${({ $tone }) => $tone === 'inflow' ? '#7dd3fc' : $tone === 'outflow' ? '#fbbf24' : '#e5edf8'};
  font-size: clamp(18px, 2vw, 27px);
  line-height: 1.05;

  @media print { color: #0f172a; }
`;

const MetricDetail = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 10px;
  line-height: 1.4;

  @media print { color: #64748b; }
`;

const SplitGrid = styled.div`
  display: grid;
  grid-template-columns: minmax(0, 1.2fr) minmax(280px, 0.8fr);
  gap: 14px;
  align-items: start;

  @media (max-width: 980px) { grid-template-columns: 1fr; }
`;

const ChartFigure = styled.figure`
  margin: 0;
  display: grid;
  gap: 9px;
  min-width: 0;
`;

const ChartTitle = styled.h3`
  margin: 0;
  font-size: 13px;
`;

const ChartCaption = styled.figcaption`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 10px;
  line-height: 1.45;

  @media print { color: #64748b; }
`;

const ChartBox = styled.div`
  height: ${({ $height }) => $height || '300px'};
  min-width: 0;
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.md};
  background: rgba(3, 7, 18, 0.3);
  padding: 8px 4px;

  @media print { border-color: #cbd5e1; background: #fff; }
`;

const TableWrap = styled.div`
  width: 100%;
  overflow-x: auto;
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.md};

  @media print { overflow: visible; border-color: #cbd5e1; border-radius: 0; }
`;

const DataTable = styled.table`
  width: 100%;
  border-collapse: collapse;
  font-size: 11px;

  th, td { border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft}; padding: 8px 9px; text-align: left; vertical-align: top; }
  th { color: ${({ theme }) => theme.colors.textMuted}; background: rgba(15, 23, 42, 0.6); font-size: 9px; letter-spacing: .05em; text-transform: uppercase; white-space: nowrap; }
  tbody tr:last-child td { border-bottom: 0; }
  tbody tr:hover { background: rgba(125, 211, 252, 0.045); }
  td[data-number], th[data-number] { text-align: right; white-space: nowrap; }

  @media print {
    font-size: 9px;
    th, td { border-color: #e2e8f0; padding: 5px 6px; }
    th { color: #475569; background: #f8fafc; }
  }
`;

const TableButton = styled.button`
  width: 100%;
  border: 1px solid ${({ $active, theme }) => $active ? theme.colors.accent : 'transparent'};
  border-radius: 5px;
  background: ${({ $active }) => $active ? 'rgba(45, 212, 191, 0.13)' : 'transparent'};
  color: inherit;
  padding: 5px 6px;
  text-align: inherit;
  font-size: inherit;
  cursor: pointer;

  &:hover { border-color: rgba(125, 211, 252, 0.42); background: rgba(125, 211, 252, 0.08); }
  &:focus-visible { outline: 2px solid #7dd3fc; outline-offset: 1px; }

  @media print { border: 0; padding: 0; }
`;

const CoverageList = styled.div`
  display: grid;
  gap: 9px;
`;

const CoverageRow = styled.button`
  border: 1px solid ${({ $active, theme }) => $active ? theme.colors.accent : theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.md};
  background: rgba(7, 11, 18, 0.48);
  padding: 9px 10px;
  display: grid;
  gap: 7px;
  color: inherit;
  text-align: left;
  cursor: pointer;

  &:focus-visible { outline: 2px solid #7dd3fc; outline-offset: 2px; }
  @media print { border-color: #cbd5e1; background: #fff; }
`;

const CoverageTop = styled.div`
  display: flex;
  justify-content: space-between;
  gap: 10px;
  align-items: baseline;
  font-size: 11px;
  strong { font-size: 12px; }
  span { color: ${({ theme }) => theme.colors.textMuted}; }
`;

const CoverageTrack = styled.div`
  height: 14px;
  display: flex;
  overflow: hidden;
  border: 1px solid rgba(148, 163, 184, 0.22);
  border-radius: 4px;
  background: rgba(15, 23, 42, 0.7);
`;

const ClassifiedBar = styled.span`
  width: ${({ $share }) => `${Math.max(0, Math.min(100, $share))}%`};
  background: rgba(45, 212, 191, 0.72);
`;

const UnclassifiedBar = styled.span`
  flex: 1;
  background: repeating-linear-gradient(135deg, rgba(251, 191, 36, .42), rgba(251, 191, 36, .42) 4px, rgba(15, 23, 42, .35) 4px, rgba(15, 23, 42, .35) 8px);
`;

const MethodList = styled.dl`
  margin: 0;
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.md};
  overflow: hidden;
  font-size: 11px;

  div { display: grid; grid-template-columns: minmax(140px, .45fr) minmax(0, 1fr); gap: 10px; padding: 8px 10px; border-bottom: 1px solid ${({ theme }) => theme.colors.borderSoft}; }
  div:last-child { border-bottom: 0; }
  dt { color: ${({ theme }) => theme.colors.textMuted}; }
  dd { margin: 0; color: ${({ theme }) => theme.colors.textPrimary}; overflow-wrap: anywhere; }

  @media print { border-color: #cbd5e1; div { border-color: #e2e8f0; } dt { color: #64748b; } dd { color: #172033; } }
`;

const InlineTabs = styled.div`
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
`;

const EmptyState = styled.div`
  border: 1px dashed ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.md};
  color: ${({ theme }) => theme.colors.textMuted};
  padding: 18px;
  font-size: 12px;
  line-height: 1.5;
`;

const DetailList = styled.div`
  display: grid;
  gap: 9px;
`;

const DetailCard = styled.article`
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.md};
  padding: 10px;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 10px;
  align-items: start;
  background: rgba(7, 11, 18, 0.42);

  @media (max-width: 620px) { grid-template-columns: 1fr; }
  @media print { border-color: #cbd5e1; background: #fff; }
`;

const DetailCopy = styled.div`
  display: grid;
  gap: 4px;
  min-width: 0;
  strong { font-size: 12px; overflow-wrap: anywhere; }
  span { color: ${({ theme }) => theme.colors.textMuted}; font-size: 10px; line-height: 1.45; }
`;

const DetailAmount = styled.strong`
  color: #fbbf24;
  white-space: nowrap;
  font-size: 14px;

  @media print { color: #0f172a; }
`;

const ContextGrid = styled.div`
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;

  @media (max-width: 800px) { grid-template-columns: 1fr; }
`;

const ContextCard = styled.div`
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.md};
  padding: 12px;
  display: grid;
  gap: 8px;
  background: rgba(7, 11, 18, 0.4);

  h3 { margin: 0; font-size: 13px; }
  p { margin: 0; color: ${({ theme }) => theme.colors.textMuted}; font-size: 11px; line-height: 1.5; }
  @media print { border-color: #cbd5e1; background: #fff; p { color: #475569; } }
`;

const TagList = styled.div`
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
`;

const Tag = styled.span`
  border: 1px solid rgba(196, 181, 253, 0.34);
  border-radius: 999px;
  background: rgba(139, 92, 246, 0.11);
  color: #ddd6fe;
  padding: 3px 7px;
  font-size: 9px;

  @media print { color: #4c1d95; background: #f5f3ff; border-color: #c4b5fd; }
`;

const SourceText = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 9px;
  overflow-wrap: anywhere;
`;

const DiscussionList = styled.ol`
  margin: 0;
  padding-left: 22px;
  display: grid;
  gap: 8px;
`;

const DiscussionItem = styled.li`
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: ${({ theme }) => theme.radius.md};
  padding: 10px 12px;
  color: #d8e2ef;
  font-size: 12px;
  line-height: 1.5;

  small { display: block; margin-top: 4px; color: ${({ theme }) => theme.colors.textMuted}; }
  @media print { border-color: #cbd5e1; color: #334155; small { color: #64748b; } }
`;

const MeetingFooter = styled.footer`
  display: ${({ $meeting }) => $meeting ? 'flex' : 'none'};
  justify-content: space-between;
  gap: 12px;
  align-items: center;
  padding: 4px 0 12px;

  @media print { display: none; }
`;

const DialogBackdrop = styled.div`
  position: fixed;
  inset: 0;
  z-index: 1100;
  display: grid;
  place-items: center;
  padding: 24px;
  background: rgba(3, 7, 18, 0.72);
  backdrop-filter: blur(5px);
`;

const Dialog = styled.section`
  width: min(900px, 100%);
  max-height: calc(100vh - 48px);
  overflow: auto;
  border: 1px solid rgba(125, 211, 252, 0.38);
  border-radius: ${({ theme }) => theme.radius.lg};
  background: ${({ theme }) => theme.colors.backgroundPanel};
  box-shadow: 0 30px 100px rgba(0, 0, 0, .72);
  padding: 16px;
  display: grid;
  gap: 14px;
`;

const DialogHeader = styled.header`
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: flex-start;
  h2 { margin: 0; font-size: 16px; }
  p { margin: 4px 0 0; color: ${({ theme }) => theme.colors.textMuted}; font-size: 11px; }
`;

const DialogGrid = styled.dl`
  margin: 0;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;

  div { border: 1px solid ${({ theme }) => theme.colors.borderSoft}; border-radius: ${({ theme }) => theme.radius.sm}; padding: 8px; min-width: 0; }
  dt { color: ${({ theme }) => theme.colors.textMuted}; font-size: 9px; text-transform: uppercase; letter-spacing: .05em; }
  dd { margin: 4px 0 0; font-size: 11px; line-height: 1.5; overflow-wrap: anywhere; }
  @media (max-width: 620px) { grid-template-columns: 1fr; }
`;

const LoadingPanel = styled.div`
  min-height: 300px;
  display: grid;
  place-items: center;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.lg};
  color: ${({ theme }) => theme.colors.textMuted};
  padding: 28px;
  text-align: center;
  line-height: 1.6;
`;

function ReportSection({ chapter, question, meeting, activeChapter, actions, children }) {
  return (
    <SectionCard
      id={`spotlight-section-${chapter.id}`}
      data-section-id={chapter.id}
      $meeting={meeting}
      $active={!meeting || activeChapter === chapter.id}
      aria-labelledby={`spotlight-title-${chapter.id}`}
    >
      <SectionHeader>
        <SectionHeading>
          <SectionNumber>{chapter.number}</SectionNumber>
          <div>
            <SectionTitle id={`spotlight-title-${chapter.id}`}>{chapter.label}</SectionTitle>
            <SectionQuestion>{question}</SectionQuestion>
          </div>
        </SectionHeading>
        {actions || null}
      </SectionHeader>
      {children}
    </SectionCard>
  );
}

function Metric({ label, value, detail, tone }) {
  return (
    <MetricCard>
      <MetricLabel>{label}</MetricLabel>
      <MetricValue $tone={tone}>{value}</MetricValue>
      {detail ? <MetricDetail>{detail}</MetricDetail> : null}
    </MetricCard>
  );
}

function CashflowTooltip({ active, payload }) {
  if (!active || !payload?.length) {
    return null;
  }
  const month = payload[0]?.payload;
  if (!month) {
    return null;
  }
  return (
    <div style={{ border: '1px solid #334155', borderRadius: 8, background: '#0f172a', color: '#e5edf8', padding: 10, fontSize: 11, lineHeight: 1.5 }}>
      <strong>{month.label}{month.isPartial ? ` · through ${formatDate(month.dataThrough, { year: false })}` : ''}</strong>
      <div>Posted inflow: {formatCents(month.postedInflowCents)}</div>
      <div>Outflow: {formatCents(month.outflowCents)}</div>
      <div>Net: {formatCents(month.netCents, { signed: true })}</div>
      <div>{month.postedTransactionCount} posted transactions · {month.effectiveLineCount} effective lines</div>
      <div>{month.unclassifiedShare}% of outflow unclassified · transfers excluded</div>
    </div>
  );
}

function NetDot({ cx, cy, payload }) {
  if (!Number.isFinite(cx) || !Number.isFinite(cy)) {
    return null;
  }
  const labelAbove = payload.netDollars <= 0;
  return (
    <g>
      <rect x={cx - 4} y={cy - 4} width="8" height="8" transform={`rotate(45 ${cx} ${cy})`} fill="#e2e8f0" stroke="#0f172a" strokeWidth="1" />
      <text x={cx} y={labelAbove ? cy - 11 : cy + 18} fill="#cbd5e1" fontSize="10" textAnchor="middle">{formatCompactDollars(payload.netDollars)}</text>
    </g>
  );
}

function ScopeSection({ data, reportModel, meeting, activeChapter, onSelectEvidence, selection }) {
  return (
    <ReportSection
      chapter={CHAPTERS[0]}
      question="What records are included, how current are they, and where is the picture still incomplete?"
      meeting={meeting}
      activeChapter={activeChapter}
      actions={<TypeBadge $type="Fact">What’s clear · Fact</TypeBadge>}
    >
      <MetricGrid>
        <Metric label="Captured accounts" value={String(data.accounts.length)} detail={data.accounts.join(' · ') || 'No accounts in range'} />
        <Metric label="Posted transactions" value={String(data.totals.postedTransactionCount)} detail={`${data.totals.effectiveLineCount} effective lines`} />
        <Metric label="Classified outflow" value={`${data.coverage.classifiedShare}%`} detail={`${formatCents(data.coverage.classifiedOutflowCents)} of outflow`} />
        <Metric label="Still unclassified" value={`${data.coverage.unclassifiedShare}%`} detail={`${data.coverage.unclassifiedLineCount} effective lines · ${formatCents(data.coverage.unclassifiedOutflowCents)}`} tone="outflow" />
      </MetricGrid>

      <SplitGrid>
        <ChartFigure aria-labelledby="coverage-title">
          <ChartTitle id="coverage-title">Categorization coverage · gross outflow</ChartTitle>
          <CoverageList>
            {data.months.map((month) => (
              <CoverageRow
                key={month.key}
                type="button"
                $active={selection.id === `coverage:${month.key}`}
                onClick={() => onSelectEvidence({
                  id: `coverage:${month.key}`,
                  label: `${month.label} unclassified outflow`,
                  currentKeys: month.coverage.unclassifiedKeys,
                  comparisonKeys: [],
                  claimType: 'Uncertainty',
                  source: 'calculated',
                })}
                aria-label={`Review ${month.label} unclassified activity`}
              >
                <CoverageTop>
                  <strong>{month.label}{month.isPartial ? ' · partial' : ''}</strong>
                  <span>{month.coverage.classifiedShare}% classified · {month.coverage.unclassifiedShare}% unclassified</span>
                </CoverageTop>
                <CoverageTrack aria-hidden="true">
                  <ClassifiedBar $share={month.coverage.classifiedShare} />
                  <UnclassifiedBar />
                </CoverageTrack>
                <CoverageTop>
                  <span>{formatCents(month.coverage.classifiedOutflowCents)} classified</span>
                  <span>{formatCents(month.coverage.unclassifiedOutflowCents)} · {month.coverage.unclassifiedLineCount} {month.coverage.unclassifiedLineCount === 1 ? 'line' : 'lines'} to review</span>
                </CoverageTop>
              </CoverageRow>
            ))}
          </CoverageList>
          <ChartCaption>Solid teal is classified outflow. The hatched portion is Unclassified and remains visible rather than being folded into another category. Select a month to review those exact rows.</ChartCaption>
        </ChartFigure>

        <MethodList>
          <div><dt>Canonical range</dt><dd>Apr 1–Jul 31, 2026</dd></div>
          <div><dt>Data through</dt><dd>{formatDate(data.latestDate)}</dd></div>
          <div><dt>Accounts included</dt><dd>{data.accounts.join(', ') || 'None recorded'}</dd></div>
          <div><dt>Transfer treatment</dt><dd>Excluded from report totals; {reportModel?.excludedTransfers?.effectiveLineCount ?? data.excludedTransferRows.length} effective transfer lines are held outside the report.</dd></div>
          <div><dt>Split treatment</dt><dd>Finalized parents are replaced by effective split lines. Posted and effective counts remain separate.</dd></div>
          <div><dt>Tag coverage</dt><dd>{data.coverage.tagLineCount} lines · {data.coverage.tagShare}% of included effective lines</dd></div>
          <div><dt>Merchant overlays</dt><dd>{data.coverage.merchantLineCount} lines · {data.coverage.merchantShare}% coverage; descriptions fill the remaining identity gaps.</dd></div>
          <div><dt>Reconciliation</dt><dd>{reportModel?.publication?.blocked ? 'Publication is paused until the report reconciles.' : 'Ledger evidence matches the read-only server summaries.'}</dd></div>
        </MethodList>
      </SplitGrid>

      <FactLine $tone="uncertainty">
        <strong>Still taking shape · Uncertainty</strong>
        <p>{data.coverage.unclassifiedShare}% of outflow is still unclassified, including activity through {formatDate(data.latestDate)}. This report covers captured Gowrox accounts, not necessarily the entire household position.</p>
      </FactLine>
    </ReportSection>
  );
}

function OverviewSection({ data, meeting, activeChapter, focusMonth, onFocusMonth, onSelectEvidence }) {
  const chartData = data.months.map((month) => ({
    ...month,
    dataThrough: data.latestDate,
    inflowDollars: month.postedInflowCents / 100,
    outflowDollars: -month.outflowCents / 100,
    netDollars: month.netCents / 100,
    unclassifiedShare: month.coverage.unclassifiedShare,
  }));
  return (
    <ReportSection
      chapter={CHAPTERS[1]}
      question="How much came in, how much went out, and what was the monthly net across the captured accounts?"
      meeting={meeting}
      activeChapter={activeChapter}
      actions={<TypeBadge $type="Fact">What’s clear · Fact</TypeBadge>}
    >
      <MetricGrid>
        <Metric label="Posted inflow" value={formatCents(data.totals.postedInflowCents)} detail="Positive non-transfer postings; not automatically Income" tone="inflow" />
        <Metric label="Outflow" value={formatCents(data.totals.outflowCents)} detail="Gross negative non-transfer effective lines" tone="outflow" />
        <Metric label="Net" value={formatCents(data.totals.netCents, { signed: true })} detail="Posted inflow less outflow" />
        <Metric label="Included activity" value={`${data.totals.postedTransactionCount}`} detail={`${data.totals.effectiveLineCount} effective lines · transfers excluded`} />
      </MetricGrid>

      <ChartFigure aria-labelledby="cashflow-title">
        <ChartTitle id="cashflow-title">Monthly cashflow · signed USD</ChartTitle>
        <ChartBox $height="340px">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={chartData} margin={{ top: 28, right: 28, bottom: 8, left: 8 }}>
              <CartesianGrid stroke="rgba(148, 163, 184, .14)" vertical={false} />
              <ReferenceLine y={0} stroke="rgba(226, 232, 240, .48)" />
              <XAxis dataKey="short" axisLine={false} tickLine={false} tick={{ fill: '#cbd5e1', fontSize: 11 }} />
              <YAxis axisLine={false} tickLine={false} tick={{ fill: '#94a3b8', fontSize: 10 }} tickFormatter={formatCompactDollars} width={62} />
              <Tooltip content={<CashflowTooltip />} cursor={{ fill: 'rgba(125, 211, 252, .05)' }} />
              <Bar dataKey="inflowDollars" name="Posted inflow" fill="#60a5fa" radius={[4, 4, 0, 0]} isAnimationActive={false}>
                {chartData.map((month) => <Cell key={`inflow:${month.key}`} cursor="pointer" fill={month.isPartial ? 'rgba(96,165,250,.56)' : '#60a5fa'} onClick={() => onFocusMonth(month.key)} />)}
              </Bar>
              <Bar dataKey="outflowDollars" name="Outflow" fill="rgba(251,191,36,.18)" stroke="#fbbf24" strokeWidth={1.5} radius={[0, 0, 4, 4]} isAnimationActive={false}>
                {chartData.map((month) => <Cell key={`outflow:${month.key}`} cursor="pointer" fill={month.isPartial ? 'rgba(251,191,36,.08)' : 'rgba(251,191,36,.18)'} onClick={() => onFocusMonth(month.key)} />)}
              </Bar>
              <Line type="linear" dataKey="netDollars" name="Net" stroke="rgba(226,232,240,.46)" strokeWidth={1.4} dot={<NetDot />} activeDot={false} isAnimationActive={false} />
            </ComposedChart>
          </ResponsiveContainer>
        </ChartBox>
        <ChartCaption>Posted inflow is above zero; outflow is below zero; the neutral diamond marks net. July is open through {formatDate(data.latestDate, { year: false })} and is never extrapolated.</ChartCaption>
      </ChartFigure>

      <TableWrap>
        <DataTable>
          <thead><tr><th>Month</th><th data-number>Posted inflow</th><th data-number>Outflow</th><th data-number>Net</th><th data-number>Posted</th><th data-number>Effective</th><th>Coverage</th></tr></thead>
          <tbody>{data.months.map((month) => (
            <tr key={month.key}>
              <td><TableButton type="button" $active={focusMonth === month.key} onClick={() => onFocusMonth(month.key)}>{month.label}{month.isPartial ? ` · through ${formatDate(data.latestDate, { year: false })}` : ''}</TableButton></td>
              <td data-number>{formatCents(month.postedInflowCents)}</td>
              <td data-number>{formatCents(month.outflowCents)}</td>
              <td data-number>{formatCents(month.netCents, { signed: true })}</td>
              <td data-number>{month.postedTransactionCount}</td>
              <td data-number>{month.effectiveLineCount}</td>
              <td><Button type="button" onClick={() => onSelectEvidence({ id: `month:${month.key}`, label: `${month.label} included activity`, currentKeys: month.evidenceKeys, comparisonKeys: [], claimType: 'Fact', source: 'calculated' })}>Review {month.postedTransactionCount} transactions</Button></td>
            </tr>
          ))}</tbody>
        </DataTable>
      </TableWrap>

      <FactLine>
        <strong>What’s clear · Fact</strong>
        <p>From April through July, the captured accounts currently show {formatCents(data.totals.postedInflowCents)} in posted inflow and {formatCents(data.totals.outflowCents)} in outflow across {data.totals.postedTransactionCount} posted transactions.</p>
      </FactLine>
    </ReportSection>
  );
}

function ChangeSection({ data, meeting, activeChapter, focusMonth, onFocusMonth, onSelectEvidence, selection }) {
  const monthKey = focusMonth && focusMonth !== '2026-04' ? focusMonth : '2026-05';
  const comparison = data.deltas[monthKey];
  const chartRows = (comparison?.rows || []).slice(0, 10).map((row) => ({ ...row, deltaDollars: row.deltaCents / 100 }));
  const largestDelta = Math.max(1, ...chartRows.map((row) => Math.abs(row.deltaDollars)));
  const monthLabel = comparison?.month?.label || 'May';
  const baselineLabel = comparison?.baselineMonth?.label || 'April';
  return (
    <ReportSection
      chapter={CHAPTERS[2]}
      question="Which Categories explain the movement from one month to the next?"
      meeting={meeting}
      activeChapter={activeChapter}
      actions={<TypeBadge $type="Comparison">Compared with · Comparison</TypeBadge>}
    >
      <InlineTabs aria-label="Choose month-to-month comparison">
        {MONTHS.slice(1).map((month) => <MonthButton key={month.key} type="button" $active={monthKey === month.key} onClick={() => onFocusMonth(month.key)}>{month.label}</MonthButton>)}
      </InlineTabs>

      {chartRows.length ? (
        <>
          <ChartFigure aria-labelledby="change-chart-title">
            <ChartTitle id="change-chart-title">{monthLabel}{comparison.partialCutoff ? ` days 1–${comparison.partialCutoff}` : ''} compared with {baselineLabel}{comparison.partialCutoff ? ` days 1–${comparison.partialCutoff}` : ''} · Category outflow change</ChartTitle>
            <ChartBox $height={`${Math.max(300, chartRows.length * 38)}px`}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartRows} layout="vertical" margin={{ top: 8, right: 68, bottom: 8, left: 18 }}>
                  <CartesianGrid stroke="rgba(148, 163, 184, .14)" horizontal={false} />
                  <ReferenceLine x={0} stroke="rgba(226,232,240,.5)" />
                  <XAxis type="number" domain={[-largestDelta, largestDelta]} axisLine={false} tickLine={false} tick={{ fill: '#94a3b8', fontSize: 10 }} tickFormatter={formatCompactDollars} />
                  <YAxis type="category" dataKey="name" width={150} axisLine={false} tickLine={false} tick={{ fill: '#cbd5e1', fontSize: 10 }} />
                  <Tooltip formatter={(value) => [dollarFormatter.format(Number(value)), 'Outflow change']} labelFormatter={(label) => label} contentStyle={{ background: '#0f172a', border: '1px solid #334155', borderRadius: 8, color: '#e5edf8', fontSize: 11 }} labelStyle={{ color: '#e5edf8' }} itemStyle={{ color: '#e5edf8' }} />
                  <Bar dataKey="deltaDollars" radius={[4, 4, 4, 4]} isAnimationActive={false}>
                    {chartRows.map((row) => <Cell key={row.identity} cursor="pointer" fill={row.deltaCents >= 0 ? '#fbbf24' : '#7dd3fc'} fillOpacity={selection.id === `delta:${monthKey}:${row.identity}` ? 1 : .78} stroke={selection.id === `delta:${monthKey}:${row.identity}` ? '#fff' : 'transparent'} onClick={() => onSelectEvidence({ id: `delta:${monthKey}:${row.identity}`, label: `${row.name}: ${monthLabel} compared with ${baselineLabel}`, currentKeys: row.currentKeys, comparisonKeys: row.comparisonKeys, claimType: 'Comparison', source: 'calculated' })} />)}
                    <LabelList dataKey="deltaDollars" position="right" formatter={(value) => formatCompactDollars(value)} fill="#cbd5e1" fontSize={10} />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </ChartBox>
            <ChartCaption>Bars to the right mean higher outflow in the current period; bars to the left mean lower outflow. The axis is symmetric, and July uses matched June days only.</ChartCaption>
          </ChartFigure>

          <TableWrap>
            <DataTable>
              <thead><tr><th>Category</th><th data-number>{baselineLabel}</th><th data-number>{monthLabel}</th><th data-number>Change</th><th data-number>Lines</th><th>Supporting activity</th></tr></thead>
              <tbody>{comparison.rows.map((row) => (
                <tr key={row.identity}><td>{row.groupName} / {row.name}</td><td data-number>{formatCents(row.baselineCents)}</td><td data-number>{formatCents(row.currentCents)}</td><td data-number>{formatCents(row.deltaCents, { signed: true })}{row.baselineCents === 0 ? ' · new in period' : ''}</td><td data-number>{row.baselineCount} → {row.currentCount}</td><td><Button type="button" onClick={() => onSelectEvidence({ id: `delta:${monthKey}:${row.identity}`, label: `${row.name}: ${monthLabel} compared with ${baselineLabel}`, currentKeys: row.currentKeys, comparisonKeys: row.comparisonKeys, claimType: 'Comparison', source: 'calculated' })}>Review both sets</Button></td></tr>
              ))}</tbody>
            </DataTable>
          </TableWrap>
        </>
      ) : <EmptyState>No posted outflow change is available for this comparison.</EmptyState>}

      <FactLine>
        <strong>Compared with · Comparison</strong>
        <p>{comparison?.partialCutoff ? `${monthLabel} is compared only through day ${comparison.partialCutoff} with the same days of ${baselineLabel}. No full-month projection is used.` : `${monthLabel} is compared with the adjacent full month of ${baselineLabel}.`} Select a Category to inspect current and baseline rows separately.</p>
      </FactLine>
    </ReportSection>
  );
}

function CompositionSection({ data, meeting, activeChapter, focusMonth, onFocusMonth, onSelectEvidence, selection }) {
  const scopedCategories = focusMonth ? data.categoriesByMonth[focusMonth] || [] : data.categories;
  const explicitUnclassified = scopedCategories.filter((category) => String(category.groupName).toLowerCase() === 'unclassified');
  const classifiedCategories = scopedCategories.filter((category) => String(category.groupName).toLowerCase() !== 'unclassified');
  const topCategories = classifiedCategories.slice(0, 8);
  const tailCategories = classifiedCategories.slice(8);
  const other = tailCategories.length ? {
    identity: 'other-categories',
    name: 'Other categories',
    groupName: 'Multiple Groups',
    outflowCents: tailCategories.reduce((sum, category) => sum + category.outflowCents, 0),
    effectiveLineCount: tailCategories.reduce((sum, category) => sum + category.effectiveLineCount, 0),
    evidenceKeys: tailCategories.flatMap((category) => category.evidenceKeys),
  } : null;
  const categoryRows = [...topCategories, ...(other ? [other] : []), ...explicitUnclassified];
  const chartRows = categoryRows.map((category) => ({ ...category, outflowDollars: category.outflowCents / 100 }));
  const focusLabel = data.months.find((month) => month.key === focusMonth)?.label || 'April–July';
  return (
    <ReportSection
      chapter={CHAPTERS[3]}
      question="Which structural Groups and Categories account for the period’s outflow?"
      meeting={meeting}
      activeChapter={activeChapter}
      actions={<TypeBadge $type="Fact">What’s clear · Fact</TypeBadge>}
    >
      <TableWrap>
        <DataTable>
          <thead><tr><th>Group</th>{data.months.map((month) => <th data-number key={month.key}>{month.short}</th>)}<th data-number>Total</th></tr></thead>
          <tbody>{data.groups.map((group) => (
            <tr key={group.identity}>
              <td><TableButton type="button" $active={selection.id === `group:${group.identity}:all`} onClick={() => onSelectEvidence({ id: `group:${group.identity}:all`, label: `${group.name} across April–July`, currentKeys: group.evidenceKeys, comparisonKeys: [], claimType: 'Fact', source: 'calculated' })}><span style={{ color: group.color }}>●</span> {group.name}<br /><SourceText>{group.effectiveLineCount} effective lines</SourceText></TableButton></td>
              {data.months.map((month) => {
                const cell = group.months[month.key];
                return <td data-number key={month.key}><TableButton type="button" $active={selection.id === `group:${group.identity}:${month.key}`} onClick={() => { onFocusMonth(month.key, { updateEvidence: false }); onSelectEvidence({ id: `group:${group.identity}:${month.key}`, label: `${month.label} · ${group.name}`, currentKeys: cell.evidenceKeys, comparisonKeys: [], claimType: 'Fact', source: 'calculated' }); }}>{cell.outflowCents ? formatCents(cell.outflowCents) : '—'}<br /><SourceText>{cell.effectiveLineCount || ''}</SourceText></TableButton></td>;
              })}
              <td data-number><TableButton type="button" onClick={() => onSelectEvidence({ id: `group:${group.identity}:all`, label: `${group.name} across April–July`, currentKeys: group.evidenceKeys, comparisonKeys: [], claimType: 'Fact', source: 'calculated' })}>{formatCents(group.outflowCents)}</TableButton></td>
            </tr>
          ))}</tbody>
        </DataTable>
      </TableWrap>

      <SplitGrid>
        <ChartFigure aria-labelledby="category-composition-title">
          <ChartTitle id="category-composition-title">Where outflow went · {focusLabel}</ChartTitle>
          <ChartBox $height={`${Math.max(310, chartRows.length * 34)}px`}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartRows} layout="vertical" margin={{ top: 8, right: 66, bottom: 8, left: 18 }}>
                <CartesianGrid stroke="rgba(148, 163, 184, .14)" horizontal={false} />
                <XAxis type="number" domain={[0, 'dataMax']} axisLine={false} tickLine={false} tick={{ fill: '#94a3b8', fontSize: 10 }} tickFormatter={formatCompactDollars} />
                <YAxis type="category" dataKey="name" width={150} axisLine={false} tickLine={false} tick={{ fill: '#cbd5e1', fontSize: 10 }} />
                <Tooltip formatter={(value) => [dollarFormatter.format(Number(value)), 'Gross outflow']} contentStyle={{ background: '#0f172a', border: '1px solid #334155', borderRadius: 8, fontSize: 11 }} />
                <Bar dataKey="outflowDollars" radius={[0, 4, 4, 0]} isAnimationActive={false}>
                  {chartRows.map((category) => <Cell key={category.identity} cursor="pointer" fill={String(category.groupName).toLowerCase() === 'unclassified' ? '#fbbf24' : '#5eead4'} fillOpacity={category.identity === 'other-categories' ? .45 : .78} stroke={selection.id === `category:${focusMonth || 'all'}:${category.identity}` ? '#fff' : 'transparent'} onClick={() => onSelectEvidence({ id: `category:${focusMonth || 'all'}:${category.identity}`, label: `${focusLabel} · ${category.name}`, currentKeys: category.evidenceKeys, comparisonKeys: [], claimType: String(category.groupName).toLowerCase() === 'unclassified' ? 'Uncertainty' : 'Fact', source: 'calculated' })} />)}
                  <LabelList dataKey="outflowDollars" position="right" formatter={(value) => formatCompactDollars(value)} fill="#cbd5e1" fontSize={10} />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </ChartBox>
          <ChartCaption>Top eight classified Categories are shown with an exact reconciling remainder. Unclassified remains separate. The full tail stays available in the table.</ChartCaption>
        </ChartFigure>

        <TableWrap>
          <DataTable>
            <thead><tr><th>Category</th><th data-number>Outflow</th><th data-number>Lines</th><th>Review</th></tr></thead>
            <tbody>{scopedCategories.map((category) => (
              <tr key={category.identity}><td>{category.groupName}<br /><strong>{category.name}</strong></td><td data-number>{formatCents(category.outflowCents)}</td><td data-number>{category.effectiveLineCount}</td><td><Button type="button" onClick={() => onSelectEvidence({ id: `category:${focusMonth || 'all'}:${category.identity}`, label: `${focusLabel} · ${category.name}`, currentKeys: category.evidenceKeys, comparisonKeys: [], claimType: String(category.groupName).toLowerCase() === 'unclassified' ? 'Uncertainty' : 'Fact', source: 'calculated' })}>Show activity</Button></td></tr>
            ))}</tbody>
          </DataTable>
        </TableWrap>
      </SplitGrid>
    </ReportSection>
  );
}

function DriversSection({ data, meeting, activeChapter, focusMonth, onSelectEvidence, privacyModeEnabled }) {
  const scopeRows = focusMonth ? data.rows.filter((row) => String(row.date || '').startsWith(focusMonth)) : data.rows;
  const scopedOutflow = scopeRows.filter((row) => getRowCents(row) < 0)
    .sort((a, b) => Math.abs(getRowCents(b)) - Math.abs(getRowCents(a)) || String(b.date).localeCompare(String(a.date)))
    .slice(0, 12);
  const scopeLabel = data.months.find((month) => month.key === focusMonth)?.label || 'April–July';
  return (
    <ReportSection
      chapter={CHAPTERS[4]}
      question="Which exact postings help explain the largest movements without overstating merchant coverage?"
      meeting={meeting}
      activeChapter={activeChapter}
      actions={<TypeBadge $type="Fact">What’s clear · Fact</TypeBadge>}
    >
      <FactLine $tone="uncertainty">
        <strong>Still taking shape · Uncertainty</strong>
        <p>Merchant overlays cover {data.coverage.merchantShare}% of included effective lines. Until that coverage improves, this section uses “Merchant or description” and does not claim complete merchant concentration.</p>
      </FactLine>
      {scopedOutflow.length ? (
        <DetailList>
          {scopedOutflow.map((row) => {
            const privateRow = privacyModeEnabled && hasPrivateTags(row);
            const description = getPrivacyDisplayDescription(row, privacyModeEnabled);
            const merchant = privateRow ? null : row.merchant;
            return (
              <DetailCard key={rowKey(row)}>
                <DetailCopy>
                  <strong>{merchant || description || 'No description'}</strong>
                  <span>{row.date} · {getPrivacyCategoryPath(row, privacyModeEnabled)} · {row.account || 'No account'}</span>
                  <span>{merchant ? 'Merchant overlay' : 'Effective description'} · A single line here is not automatically a one-time cost.</span>
                  <ActionRow>
                    <Button type="button" onClick={() => onSelectEvidence({ id: `row:${rowKey(row)}`, label: `${scopeLabel} · ${merchant || description}`, currentKeys: [rowKey(row)], comparisonKeys: [], claimType: 'Fact', source: 'calculated' })}>Show supporting activity</Button>
                  </ActionRow>
                </DetailCopy>
                <DetailAmount>{formatCents(Math.abs(getRowCents(row)))}</DetailAmount>
              </DetailCard>
            );
          })}
        </DetailList>
      ) : <EmptyState>No outflow is posted for {scopeLabel}.</EmptyState>}
    </ReportSection>
  );
}

function PatternsSection({ data, meeting, activeChapter, onSelectEvidence, privacyModeEnabled }) {
  const patternLabel = (pattern) => {
    const containsPrivate = pattern.evidenceKeys.some((key) => hasPrivateTags(data.evidenceByKey.get(key)));
    return privacyModeEnabled && containsPrivate ? 'Grocery purchase' : pattern.label;
  };
  return (
    <ReportSection
      chapter={CHAPTERS[5]}
      question="Which exact merchants or descriptions repeat, vary, or appear once within this four-month range?"
      meeting={meeting}
      activeChapter={activeChapter}
      actions={<TypeBadge $type="Inference">Helpful context · Inference</TypeBadge>}
    >
      <TableWrap>
        <DataTable>
          <thead><tr><th>Merchant or exact description</th>{data.months.map((month) => <th data-number key={month.key}>{month.short}</th>)}<th data-number>Total</th><th>Observed pattern</th><th>Review</th></tr></thead>
          <tbody>{data.repeated.slice(0, 20).map((pattern) => (
            <tr key={pattern.key}><td><strong>{patternLabel(pattern)}</strong><br /><SourceText>{pattern.identityType}</SourceText></td>{data.months.map((month) => <td data-number key={month.key}>{pattern.months[month.key] ? formatCents(pattern.months[month.key]) : '—'}</td>)}<td data-number>{formatCents(pattern.outflowCents)}<br /><SourceText>{pattern.effectiveLineCount} lines</SourceText></td><td>Repeated in {pattern.activeMonthCount} months<br /><SourceText>Recurring status not confirmed</SourceText></td><td><Button type="button" onClick={() => onSelectEvidence({ id: `pattern:${pattern.key}`, label: `${patternLabel(pattern)} · repeated in ${pattern.activeMonthCount} months`, currentKeys: pattern.evidenceKeys, comparisonKeys: [], claimType: 'Inference', source: 'interpretation' })}>Review rows</Button></td></tr>
          ))}</tbody>
        </DataTable>
      </TableWrap>
      {data.repeated.length === 0 ? <EmptyState>No exact merchant or description appears in two or more months.</EmptyState> : null}

      <ChartTitle>Single occurrence in this range</ChartTitle>
      <DetailList>
        {data.single.slice(0, 10).map((pattern) => (
          <DetailCard key={pattern.key}><DetailCopy><strong>{patternLabel(pattern)}</strong><span>{pattern.identityType} · 1 effective line</span><span>It appears once in this range; recurrence is not confirmed.</span><ActionRow><Button type="button" onClick={() => onSelectEvidence({ id: `single:${pattern.key}`, label: `${patternLabel(pattern)} · single occurrence in range`, currentKeys: pattern.evidenceKeys, comparisonKeys: [], claimType: 'Inference', source: 'interpretation' })}>Review row</Button></ActionRow></DetailCopy><DetailAmount>{formatCents(pattern.outflowCents)}</DetailAmount></DetailCard>
        ))}
      </DetailList>

      <FactLine>
        <strong>Helpful context · Inference</strong>
        <p>The ledger can show that an exact merchant or description appears in multiple months. Fixed, variable, recurring, and one-time status are not recorded and are not inferred here.</p>
      </FactLine>
    </ReportSection>
  );
}

function ContextSection({ data, meeting, activeChapter, onSelectEvidence }) {
  const supportedNames = new Set(['Health', 'Transportation', 'Food', 'Personal & Lifestyle', 'Equipment']);
  const supportedGroups = data.groups.filter((group) => supportedNames.has(group.name));
  return (
    <ReportSection
      chapter={CHAPTERS[6]}
      question="What structural and explicitly tagged context is recorded, and what attribution is not available?"
      meeting={meeting}
      activeChapter={activeChapter}
      actions={<TypeBadge $type="Uncertainty">Still taking shape · Uncertainty</TypeBadge>}
    >
      <ContextGrid>
        <ContextCard>
          <h3>Structural Groups · mutually exclusive</h3>
          <p>Health, Transportation, Food, Personal &amp; Lifestyle, and Equipment/Software are shown from the ledger taxonomy.</p>
          <DetailList>{supportedGroups.map((group) => <DetailCard key={group.identity}><DetailCopy><strong>{group.name}</strong><span>{group.effectiveLineCount} effective lines</span><ActionRow><Button type="button" onClick={() => onSelectEvidence({ id: `context-group:${group.identity}`, label: `${group.name} structural activity`, currentKeys: group.evidenceKeys, comparisonKeys: [], claimType: 'Fact', source: 'calculated' })}>Review activity</Button></ActionRow></DetailCopy><DetailAmount>{formatCents(group.outflowCents)}</DetailAmount></DetailCard>)}</DetailList>
        </ContextCard>
        <ContextCard>
          <h3>Context tags · overlapping</h3>
          <p>Tags add context without changing Category identity. Because tags can overlap, these values are not an additive part-to-whole chart.</p>
          {data.context.length ? <DetailList>{data.context.map((tag) => <DetailCard key={tag.identity}><DetailCopy><TagList><Tag>{tag.name}</Tag></TagList><span>{tag.effectiveLineCount} tagged effective lines</span><ActionRow><Button type="button" onClick={() => onSelectEvidence({ id: `tag:${tag.identity}`, label: `Tag: ${tag.name}`, currentKeys: tag.evidenceKeys, comparisonKeys: [], claimType: 'Fact', source: 'calculated' })}>Review tagged activity</Button></ActionRow></DetailCopy><DetailAmount>{formatCents(tag.outflowCents)}</DetailAmount></DetailCard>)}</DetailList> : <EmptyState>No context tags are recorded in this range.</EmptyState>}
        </ContextCard>
        <ContextCard>
          <h3>Career and infrastructure</h3>
          <p>Software is recorded under Equipment. Career-development or infrastructure context is shown only when an explicit tag supports it.</p>
          <EmptyState>Not recorded for this range as an authoritative context or attribution.</EmptyState>
        </ContextCard>
        <ContextCard>
          <h3>Household and person attribution</h3>
          <p>Account, merchant, location, Category, and notes are not used to infer who a transaction belongs to.</p>
          <EmptyState>No explicit household/person attribution is recorded for this range.</EmptyState>
        </ContextCard>
      </ContextGrid>
    </ReportSection>
  );
}

function EvidenceRowsTable({ rows, meeting, privacyModeEnabled, onOpenRow, onCircleRow }) {
  return (
    <TableWrap>
      <DataTable>
        <thead><tr><th>Date</th><th>Merchant or description</th><th>Account</th><th>Group / Category</th><th>Tags</th><th>Note</th><th data-number>Amount</th><th>Source</th><th>Actions</th></tr></thead>
        <tbody>{rows.map((row) => {
          const privateRow = privacyModeEnabled && hasPrivateTags(row);
          const displayTags = getPrivacyTags(row.tags, privacyModeEnabled);
          const displayDescription = getPrivacyDisplayDescription(row, privacyModeEnabled);
          const merchant = privateRow ? null : row.merchant;
          return (
            <tr key={rowKey(row)}>
              <td>{row.date}{row.effective_type === 'split' ? <><br /><SourceText>↳ split {row.split_idx ?? row.split_id}</SourceText></> : null}</td>
              <td><strong>{merchant || displayDescription || 'No description'}</strong>{merchant ? <><br /><SourceText>{displayDescription}</SourceText></> : null}</td>
              <td>{row.account || '—'}</td>
              <td>{getPrivacyCategoryPath(row, privacyModeEnabled)}</td>
              <td>{displayTags.length ? <TagList>{displayTags.map((tag) => <Tag key={`${tag.id}:${tag.name}`}>{tag.name}</Tag>)}</TagList> : '—'}</td>
              <td>{row.notes_present || String(row.effective_notes || '').trim() ? 'Present' : '—'}</td>
              <td data-number>{formatCents(getRowCents(row), { signed: true })}</td>
              <td><SourceText>{row.source_file || row.source_table || 'Source unavailable'}{row.source_row !== null && row.source_row !== undefined ? ` · row ${row.source_row}` : ''}</SourceText></td>
              <td><ActionRow><Button type="button" onClick={(event) => onOpenRow(row, event.currentTarget)}>Details</Button><Button type="button" onClick={() => onCircleRow(row)}>Circle</Button>{!meeting ? <Button type="button" onClick={(event) => onOpenRow(row, event.currentTarget, 'edit')}>Edit</Button> : null}</ActionRow></td>
            </tr>
          );
        })}</tbody>
      </DataTable>
    </TableWrap>
  );
}

function EvidenceSection({
  meeting,
  activeChapter,
  selection,
  currentRows,
  comparisonRows,
  privacyModeEnabled,
  evidenceLimit,
  onShowMore,
  onOpenRow,
  onCircleRow,
  onClearSelection,
}) {
  const currentSummary = summarizeRows(currentRows);
  const comparisonSummary = summarizeRows(comparisonRows);
  const visibleCurrent = currentRows.slice(0, evidenceLimit);
  const visibleComparison = comparisonRows.slice(0, evidenceLimit);
  return (
    <ReportSection
      chapter={CHAPTERS[7]}
      question="Which exact ledger rows support the active fact, comparison, or interpretation?"
      meeting={meeting}
      activeChapter={activeChapter}
      actions={<ActionRow><TypeBadge $type={selection.claimType}>{selection.source === 'interpretation' ? 'Interpretation' : 'Calculated from ledger'}</TypeBadge>{selection.id !== 'all' ? <Button type="button" onClick={onClearSelection}>Clear filter</Button> : null}</ActionRow>}
    >
      <FactLine>
        <strong>{selection.claimType === 'Comparison' ? 'Compared with · Comparison' : selection.claimType === 'Inference' ? 'Helpful context · Inference' : selection.claimType === 'Uncertainty' ? 'Still taking shape · Uncertainty' : 'What’s clear · Fact'}</strong>
        <p>{selection.label}. Current set: {currentSummary.postedTransactionCount} posted transactions, {currentSummary.effectiveLineCount} effective lines, {formatCents(currentSummary.netCents, { signed: true })} net ({formatCents(currentSummary.outflowCents)} gross outflow).</p>
      </FactLine>

      <ChartTitle>Current activity</ChartTitle>
      {currentRows.length ? <EvidenceRowsTable rows={visibleCurrent} meeting={meeting} privacyModeEnabled={privacyModeEnabled} onOpenRow={onOpenRow} onCircleRow={onCircleRow} /> : <EmptyState>No supporting rows match this selection. Any claim depending on this set should be treated as unavailable.</EmptyState>}
      {currentRows.length > visibleCurrent.length ? <ActionRow><Button type="button" onClick={onShowMore}>Show more supporting rows</Button><SourceText>{visibleCurrent.length} of {currentRows.length} shown</SourceText></ActionRow> : null}

      {comparisonRows.length ? (
        <>
          <ChartTitle>Comparison activity</ChartTitle>
          <FactLine><strong>Named baseline</strong><p>{comparisonSummary.postedTransactionCount} posted transactions · {comparisonSummary.effectiveLineCount} effective lines · {formatCents(comparisonSummary.outflowCents)} gross outflow. This set remains separate from current activity.</p></FactLine>
          <EvidenceRowsTable rows={visibleComparison} meeting={meeting} privacyModeEnabled={privacyModeEnabled} onOpenRow={onOpenRow} onCircleRow={onCircleRow} />
          {comparisonRows.length > visibleComparison.length ? <Button type="button" onClick={onShowMore}>Show more comparison rows</Button> : null}
        </>
      ) : null}

      <ChartCaption>Effective split lines carry the analytical amounts. Their posted transaction ID remains visible so split children can be traced back to the imported record. Note text is hidden in Meeting View and print; only note presence is shown.</ChartCaption>
    </ReportSection>
  );
}

function DiscussionSection({ data, meeting, activeChapter, discussionItems, onCircleSelection, selection, onRemoveDiscussion }) {
  const prompts = [
    `${data.coverage.unclassifiedLineCount} effective lines totaling ${formatCents(data.coverage.unclassifiedOutflowCents)} remain unclassified. Which would be most useful to clarify together?`,
    data.repeated.length ? `${data.repeated.length} exact merchant or description patterns repeat across months. Which should we keep, change, or check?` : 'No exact merchant or description repeats across multiple months in this range.',
    `${data.largest.length} of the largest included outflow lines are available for shared context without treating any purchase as automatically justified or unnecessary.`,
    'What would make the next household close easier to prepare and easier to revisit?',
  ];
  return (
    <ReportSection
      chapter={CHAPTERS[8]}
      question="What still needs clarification or a shared household decision?"
      meeting={meeting}
      activeChapter={activeChapter}
      actions={<TypeBadge $type="Prompt">Worth discussing · Prompt</TypeBadge>}
    >
      <DiscussionList>{prompts.map((prompt) => <DiscussionItem key={prompt}>{prompt}<small>Prompt, not a conclusion.</small></DiscussionItem>)}</DiscussionList>
      <ActionRow><Button type="button" $primary disabled={selection.id === 'all'} onClick={onCircleSelection}>Circle the active claim for discussion</Button><SourceText>Session only · not saved to the ledger</SourceText></ActionRow>

      <ChartTitle>Session discussion list</ChartTitle>
      {discussionItems.length ? (
        <DiscussionList>{discussionItems.map((item) => <DiscussionItem key={item.id}>{item.label}<small>{item.kind} · {item.detail} · not saved to the ledger</small>{!meeting ? <Button type="button" onClick={() => onRemoveDiscussion(item.id)}>Remove</Button> : null}</DiscussionItem>)}</DiscussionList>
      ) : <EmptyState>Nothing has been circled yet. Rows and claims can be added here without changing Categories, tags, notes, or imported evidence.</EmptyState>}
    </ReportSection>
  );
}

function EvidenceDialog({ row, meeting, privacyModeEnabled, onClose, onEdit, returnFocusRef }) {
  const dialogRef = useRef(null);
  const closeRef = useRef(null);
  useEffect(() => {
    const returnFocusTarget = returnFocusRef.current;
    closeRef.current?.focus();
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key !== 'Tab' || !dialogRef.current) {
        return;
      }
      const focusable = Array.from(dialogRef.current.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])')).filter((node) => !node.disabled);
      if (!focusable.length) {
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('keydown', handleKeyDown);
      window.requestAnimationFrame(() => returnFocusTarget?.focus());
    };
  }, [onClose, returnFocusRef]);

  const privateRow = privacyModeEnabled && hasPrivateTags(row);
  const displayTags = getPrivacyTags(row.tags, privacyModeEnabled);
  const displayDescription = getPrivacyDisplayDescription(row, privacyModeEnabled);
  return (
    <DialogBackdrop onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <Dialog ref={dialogRef} role="dialog" aria-modal="true" aria-labelledby="spotlight-evidence-dialog-title">
        <DialogHeader>
          <div><h2 id="spotlight-evidence-dialog-title">Supporting activity detail</h2><p>Calculated from ledger · {rowKey(row)}</p></div>
          <ActionRow>{!meeting ? <Button type="button" onClick={() => onEdit(row)}>Edit transaction</Button> : null}<Button ref={closeRef} type="button" onClick={onClose}>Close</Button></ActionRow>
        </DialogHeader>
        <MetricGrid>
          <Metric label="Amount" value={formatCents(getRowCents(row), { signed: true })} tone={getRowCents(row) < 0 ? 'outflow' : 'inflow'} />
          <Metric label="Date" value={row.date || '—'} />
          <Metric label="Account" value={row.account || '—'} />
          <Metric label="Effective line" value={row.effective_type || 'base'} detail={row.split_id ? `Split ${row.split_idx ?? row.split_id}` : 'Posted base line'} />
        </MetricGrid>
        <DialogGrid>
          <div><dt>Original description</dt><dd>{privateRow ? 'Private purchase' : row.description || '—'}</dd></div>
          <div><dt>Effective description</dt><dd>{displayDescription || '—'}</dd></div>
          <div><dt>Merchant / location</dt><dd>{privateRow ? 'Hidden in privacy mode' : [row.merchant, row.location_name, row.location_city, row.location_state].filter(Boolean).join(', ') || 'No overlay recorded'}</dd></div>
          <div><dt>Classification</dt><dd>{getPrivacyCategoryPath(row, privacyModeEnabled)}</dd></div>
          <div><dt>Tags</dt><dd>{displayTags.map((tag) => tag.name).join(', ') || 'No tags'}</dd></div>
          <div><dt>Notes</dt><dd>{meeting ? (row.notes_present || String(row.effective_notes || '').trim() ? 'Note present; text hidden in Meeting View' : 'No note recorded') : row.effective_notes || 'No note recorded'}</dd></div>
          <div><dt>Source provenance</dt><dd>{row.source_file || 'Source file unavailable'}{row.source_row !== null && row.source_row !== undefined ? ` · row ${row.source_row}` : ''}{row.source_table ? ` · ${row.source_table}` : ''}</dd></div>
          <div><dt>Posted / split identity</dt><dd>Transaction {row.id}{row.parent_transaction_id ? ` · parent ${row.parent_transaction_id}` : ''}{row.split_id ? ` · split ${row.split_id}` : ''}</dd></div>
        </DialogGrid>
        {getRowCents(row) > 0 && String(row.group_name || row.groupName || '').toLowerCase() !== 'income' ? <FactLine $tone="uncertainty"><strong>Still taking shape · Uncertainty</strong><p>This positive non-transfer row is shown as posted inflow, not Income. No linked refund or reversal information is recorded.</p></FactLine> : null}
      </Dialog>
    </DialogBackdrop>
  );
}

function emptyBatchState() {
  return { label: '', total: 0, completed: 0, errors: [] };
}

export function SpotlightPage() {
  const { privacyModeEnabled } = usePrivacyMode();
  const [searchParams, setSearchParams] = useSearchParams();
  const meeting = searchParams.get('view') === 'meeting';
  const requestedChapter = searchParams.get('section');
  const activeChapter = CHAPTERS.some((chapter) => chapter.id === requestedChapter)
    ? requestedChapter
    : CHAPTERS[0].id;
  const report = useSpotlightReportModel();
  const reportModel = report.reportModel;
  const data = useMemo(() => reportModel ? derivePresentationData(reportModel) : null, [reportModel]);
  const [focusMonth, setFocusMonth] = useState(null);
  const [selection, setSelection] = useState(EMPTY_SELECTION);
  const [discussionItems, setDiscussionItems] = useState([]);
  const [evidenceLimit, setEvidenceLimit] = useState(250);
  const [activeDetailRow, setActiveDetailRow] = useState(null);
  const [activeEditorRow, setActiveEditorRow] = useState(null);
  const [editorError, setEditorError] = useState('');
  const [editorBusy, setEditorBusy] = useState(false);
  const [editorBatchState, setEditorBatchState] = useState(emptyBatchState);
  const evidenceSectionRef = useRef(null);
  const returnFocusRef = useRef(null);
  const savedScrollRef = useRef(0);
  const pageRef = useRef(null);

  const taxonomyQuery = useQuery({
    queryKey: ['taxonomy', 'groups'],
    queryFn: ({ signal }) => listTaxonomyGroups({ signal }),
    enabled: Boolean(activeEditorRow),
    staleTime: 5 * 60 * 1000,
  });

  const setMeetingChapter = useCallback((chapterId) => {
    setSearchParams({ view: 'meeting', section: chapterId });
  }, [setSearchParams]);

  const enterMeeting = useCallback(() => {
    savedScrollRef.current = pageRef.current?.scrollTop ?? window.scrollY;
    setSearchParams({ view: 'meeting', section: CHAPTERS[0].id });
  }, [setSearchParams]);

  const exitMeeting = useCallback(() => {
    setSearchParams({});
    window.requestAnimationFrame(() => window.requestAnimationFrame(() => {
      if (pageRef.current) {
        pageRef.current.scrollTop = savedScrollRef.current;
      }
      window.scrollTo({ top: savedScrollRef.current, behavior: 'auto' });
    }));
  }, [setSearchParams]);

  useEffect(() => {
    if (!meeting || activeDetailRow || activeEditorRow) {
      return undefined;
    }
    const handleEscape = (event) => {
      if (event.key === 'Escape') {
        exitMeeting();
      }
    };
    document.addEventListener('keydown', handleEscape);
    return () => document.removeEventListener('keydown', handleEscape);
  }, [activeDetailRow, activeEditorRow, exitMeeting, meeting]);

  const currentRows = useMemo(() => {
    if (!data) {
      return [];
    }
    const rows = selection.currentKeys
      ? selection.currentKeys.map((key) => data.evidenceByKey.get(key)).filter(Boolean)
      : data.rows;
    return [...rows].sort((a, b) => selection.id === 'all'
      ? String(b.date).localeCompare(String(a.date)) || Math.abs(getRowCents(b)) - Math.abs(getRowCents(a))
      : Math.abs(getRowCents(b)) - Math.abs(getRowCents(a)) || String(b.date).localeCompare(String(a.date)));
  }, [data, selection]);

  const comparisonRows = useMemo(() => {
    if (!data || !selection.comparisonKeys?.length) {
      return [];
    }
    return selection.comparisonKeys.map((key) => data.evidenceByKey.get(key)).filter(Boolean)
      .sort((a, b) => Math.abs(getRowCents(b)) - Math.abs(getRowCents(a)) || String(b.date).localeCompare(String(a.date)));
  }, [data, selection.comparisonKeys]);

  const activeEvidenceSummary = useMemo(() => summarizeRows(currentRows), [currentRows]);

  const handleSelectEvidence = useCallback((nextSelection) => {
    setSelection((current) => current.id === nextSelection.id ? EMPTY_SELECTION : nextSelection);
    setEvidenceLimit(250);
    if (!meeting) {
      window.setTimeout(() => document.getElementById('spotlight-section-evidence')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 0);
    }
  }, [meeting]);

  const handleFocusMonth = useCallback((monthKey, { updateEvidence = true } = {}) => {
    setFocusMonth(monthKey);
    if (!updateEvidence || !data) {
      return;
    }
    const month = data.months.find((entry) => entry.key === monthKey);
    if (month) {
      setSelection({ id: `month:${monthKey}`, label: `${month.label} within Apr–Jul`, currentKeys: month.evidenceKeys, comparisonKeys: [], claimType: 'Fact', source: 'calculated' });
    }
  }, [data]);

  const returnToFourMonths = useCallback(() => {
    setFocusMonth(null);
    setSelection(EMPTY_SELECTION);
    setEvidenceLimit(250);
  }, []);

  const openEvidenceFromFocus = useCallback(() => {
    if (meeting) {
      setMeetingChapter('evidence');
    } else {
      evidenceSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }, [meeting, setMeetingChapter]);

  const handleOpenRow = useCallback((row, trigger, mode = 'preview') => {
    returnFocusRef.current = trigger || document.activeElement;
    setEditorError('');
    if (mode === 'edit' && !meeting) {
      setActiveEditorRow(row);
      return;
    }
    setActiveDetailRow(row);
  }, [meeting]);

  const closeDetail = useCallback(() => setActiveDetailRow(null), []);
  const openEditorFromDetail = useCallback((row) => {
    setActiveDetailRow(null);
    setActiveEditorRow(row);
  }, []);
  const closeEditor = useCallback(() => {
    setActiveEditorRow(null);
    setEditorError('');
    window.requestAnimationFrame(() => returnFocusRef.current?.focus());
  }, []);

  const addDiscussionItem = useCallback((item) => {
    setDiscussionItems((current) => current.some((entry) => entry.id === item.id) ? current : [...current, item]);
  }, []);

  const circleRow = useCallback((row) => {
    const label = getPrivacyDisplayDescription(row, privacyModeEnabled) || row.merchant || 'Transaction';
    addDiscussionItem({ id: `row:${rowKey(row)}`, kind: 'Supporting row', label, detail: `${row.date} · ${formatCents(getRowCents(row), { signed: true })}` });
  }, [addDiscussionItem, privacyModeEnabled]);

  const circleSelection = useCallback(() => {
    if (selection.id === 'all') {
      return;
    }
    addDiscussionItem({ id: `claim:${selection.id}`, kind: selection.claimType, label: selection.label, detail: `${activeEvidenceSummary.postedTransactionCount} posted transactions · ${formatCents(activeEvidenceSummary.outflowCents)} outflow` });
  }, [activeEvidenceSummary, addDiscussionItem, selection]);

  const runEditorBatch = useCallback(async ({ label, ids, worker }) => {
    if (!ids?.length) {
      return [];
    }
    setEditorError('');
    setEditorBusy(true);
    setEditorBatchState({ label, total: ids.length, completed: 0, errors: [] });
    const errors = [];
    let completed = 0;
    await Promise.all(ids.map(async (transactionId) => {
      try {
        await worker(transactionId);
      } catch (error) {
        errors.push({ id: transactionId, message: getErrorMessage(error) });
      } finally {
        completed += 1;
        setEditorBatchState((current) => ({ ...current, completed }));
      }
    }));
    await report.refetch();
    setEditorBusy(false);
    setEditorBatchState((current) => ({ ...current, errors }));
    if (errors.length) {
      setEditorError(`${label}: ${errors.length} failed of ${ids.length}`);
    }
    window.setTimeout(() => setEditorBatchState(emptyBatchState()), 3200);
    return errors;
  }, [report]);

  const applyCustomDescription = useCallback((ids, value) => runEditorBatch({ label: 'Custom name', ids, worker: (id) => updateTransactionDescriptionOverlay(id, value.trim() || null) }), [runEditorBatch]);
  const applyDescriptionAlias = useCallback(async (original, value) => {
    if (!original || !value.trim()) return;
    setEditorBusy(true);
    try {
      await upsertTransactionDescriptionAlias(original, value.trim());
      await report.refetch();
    } catch (error) {
      setEditorError(getErrorMessage(error));
    } finally {
      setEditorBusy(false);
    }
  }, [report]);
  const applyCategory = useCallback((ids, categoryId) => categoryId ? runEditorBatch({ label: 'Category', ids, worker: (id) => patchTransactionCategory(id, categoryId) }) : undefined, [runEditorBatch]);
  const addTags = useCallback((ids, names) => runEditorBatch({ label: 'Add tags', ids, worker: (id) => addTagsByNames(id, names) }), [runEditorBatch]);
  const setMetadata = useCallback((ids, { monsterQuantity = null, label = 'Metadata' } = {}) => runEditorBatch({ label, ids, worker: (id) => updateTransactionMetadataOverlay(id, { monsterQuantity }) }), [runEditorBatch]);
  const setMerchantLocation = useCallback(async (ids, overlay, options = {}) => {
    const errors = await runEditorBatch({ label: 'Merchant/location', ids, worker: (id) => updateTransactionMerchantLocationOverlay(id, overlay) });
    if (!errors.length && ids.length === 1 && overlay.merchant && (options.matchOriginalDescription || options.matchCustomDescription)) {
      try {
        const result = await applyMerchantToMatchingTransactions(ids[0], { merchant: overlay.merchant, matchOriginalDescription: options.matchOriginalDescription, matchCustomDescription: options.matchCustomDescription });
        await report.refetch();
        return result;
      } catch (error) {
        setEditorError(getErrorMessage(error));
      }
    }
    return null;
  }, [report, runEditorBatch]);
  const clearMerchantLocation = useCallback((ids) => runEditorBatch({ label: 'Clear merchant/location', ids, worker: deleteTransactionMerchantLocationOverlay }), [runEditorBatch]);
  const removeSingleTag = useCallback((id, tag) => runEditorBatch({ label: 'Remove tag', ids: [id], worker: (transactionId) => deleteTransactionTag(transactionId, tag.id) }), [runEditorBatch]);
  const setNotes = useCallback((ids, notes) => runEditorBatch({ label: 'Notes', ids, worker: (id) => updateTransactionNotesOverlay(id, notes) }), [runEditorBatch]);
  const clearNotes = useCallback((ids) => runEditorBatch({ label: 'Clear notes', ids, worker: (id) => updateTransactionNotesOverlay(id, null) }), [runEditorBatch]);

  const printReport = useCallback(() => window.print(), []);
  const exportJson = useCallback(() => {
    if (!reportModel || reportModel.publication?.blocked) {
      return;
    }
    const packet = exportSpotlightMeetingPacketJSON(null, reportModel, discussionItems);
    const blob = new Blob([JSON.stringify(packet, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'spotlight-guided-household-close-apr-jul-2026.json';
    link.click();
    URL.revokeObjectURL(url);
  }, [discussionItems, reportModel]);

  if (report.isLoading || (!reportModel && report.isFetching)) {
    return <Page ref={pageRef} $meeting={meeting}><LoadingPanel role="status" aria-live="polite">Loading the April–July effective ledger, transfer audit, and reconciliation checks…</LoadingPanel></Page>;
  }

  if (report.isError || !reportModel || !data) {
    return (
      <Page ref={pageRef} $meeting={meeting}>
        <LoadingPanel role="alert"><div><strong>The live Spotlight report could not be loaded.</strong><br />No stale financial findings are being shown.<br />{getErrorMessage(report.error)}<br /><br /><Button type="button" onClick={() => report.refetch()}>Retry</Button></div></LoadingPanel>
      </Page>
    );
  }

  const publicationBlocked = Boolean(reportModel.publication?.blocked);
  const currentChapterIndex = CHAPTERS.findIndex((chapter) => chapter.id === activeChapter);
  const sourceScope = `Apr 1–Jul 31, 2026 · transfers excluded · posted through ${formatDate(data.latestDate)}`;

  return (
    <Page ref={pageRef} $meeting={meeting}>
      {meeting ? (
        <MeetingBar>
          <MeetingTitle><strong>April–July guided household close</strong><span>{sourceScope}</span></MeetingTitle>
          <ChapterNav aria-label="Meeting chapters">{CHAPTERS.map((chapter) => <ChapterButton key={chapter.id} type="button" $active={activeChapter === chapter.id} aria-current={activeChapter === chapter.id ? 'step' : undefined} onClick={() => setMeetingChapter(chapter.id)}>{chapter.number} {chapter.label}</ChapterButton>)}</ChapterNav>
          <ActionRow><Button type="button" onClick={exitMeeting}>Return to analysis</Button></ActionRow>
        </MeetingBar>
      ) : null}

      <ReportShell className="spotlight-print-root" $meeting={meeting}>
        <ReportHeader>
          <HeaderCopy>
            <Eyebrow>Guided household close · calculated from ledger</Eyebrow>
            <MainTitle>April–July 2026 financial report</MainTitle>
            <Lead>Here is what happened in the captured accounts, what changed, and what is still taking shape. Every figure can be traced to the effective ledger rows behind it.</Lead>
          </HeaderCopy>
          <HeaderActions>
            <ScopeLine>{sourceScope}<br />Captured accounts: {data.accounts.join(', ') || 'none'}</ScopeLine>
            <ActionRow>
              {!meeting ? <Button type="button" $primary disabled={publicationBlocked} onClick={enterMeeting}>Start meeting view</Button> : null}
              <Button type="button" disabled={publicationBlocked} onClick={printReport}>Print / Save PDF</Button>
              <Button type="button" disabled={publicationBlocked} onClick={exportJson}>Export JSON</Button>
            </ActionRow>
          </HeaderActions>
        </ReportHeader>

        <PublicationBanner $error={publicationBlocked} role={publicationBlocked ? 'alert' : 'status'}>
          {publicationBlocked ? <><strong>Publication paused.</strong> {(reportModel.publication?.reasons || []).join(' ') || 'Supporting rows and report totals need to reconcile before claims, Meeting View, print, or export are used.'}</> : <><strong>Report reconciled.</strong> The effective ledger rows match the transfer-excluded cashflow, Group, Category, and monthly rollups. Positive non-transfer rows are called posted inflow unless structurally classified as Income.</>}
        </PublicationBanner>

        <FocusBar $meeting={meeting}>
          <FocusSummary aria-live="polite"><TypeBadge $type={selection.claimType}>{selection.source === 'interpretation' ? 'Interpretation' : 'Calculated from ledger'}</TypeBadge><span><strong>Active view:</strong> {selection.label}</span><span>{activeEvidenceSummary.postedTransactionCount} posted · {activeEvidenceSummary.effectiveLineCount} effective · {formatCents(activeEvidenceSummary.outflowCents)} outflow</span></FocusSummary>
          <ActionRow>
            <MonthControls aria-label="Focus report within April–July">{MONTHS.map((month) => <MonthButton key={month.key} type="button" $active={focusMonth === month.key} onClick={() => handleFocusMonth(month.key)}>{month.label}</MonthButton>)}</MonthControls>
            <Button type="button" onClick={returnToFourMonths}>Return to four-month view</Button>
            <Button type="button" onClick={openEvidenceFromFocus}>Show supporting activity</Button>
          </ActionRow>
        </FocusBar>

        <ScopeSection data={data} reportModel={reportModel} meeting={meeting} activeChapter={activeChapter} onSelectEvidence={handleSelectEvidence} selection={selection} />
        <OverviewSection data={data} meeting={meeting} activeChapter={activeChapter} focusMonth={focusMonth} onFocusMonth={handleFocusMonth} onSelectEvidence={handleSelectEvidence} selection={selection} />
        <ChangeSection data={data} meeting={meeting} activeChapter={activeChapter} focusMonth={focusMonth} onFocusMonth={handleFocusMonth} onSelectEvidence={handleSelectEvidence} selection={selection} />
        <CompositionSection data={data} meeting={meeting} activeChapter={activeChapter} focusMonth={focusMonth} onFocusMonth={handleFocusMonth} onSelectEvidence={handleSelectEvidence} selection={selection} />
        <DriversSection data={data} meeting={meeting} activeChapter={activeChapter} focusMonth={focusMonth} onSelectEvidence={handleSelectEvidence} selection={selection} privacyModeEnabled={privacyModeEnabled} />
        <PatternsSection data={data} meeting={meeting} activeChapter={activeChapter} onSelectEvidence={handleSelectEvidence} privacyModeEnabled={privacyModeEnabled} />
        <ContextSection data={data} meeting={meeting} activeChapter={activeChapter} onSelectEvidence={handleSelectEvidence} />
        <div ref={evidenceSectionRef}>
          <EvidenceSection data={data} meeting={meeting} activeChapter={activeChapter} selection={selection} currentRows={currentRows} comparisonRows={comparisonRows} privacyModeEnabled={privacyModeEnabled} evidenceLimit={evidenceLimit} onShowMore={() => setEvidenceLimit((current) => current + 250)} onOpenRow={handleOpenRow} onCircleRow={circleRow} onClearSelection={() => setSelection(EMPTY_SELECTION)} />
        </div>
        <DiscussionSection data={data} meeting={meeting} activeChapter={activeChapter} discussionItems={discussionItems} onCircleSelection={circleSelection} selection={selection} onRemoveDiscussion={(id) => setDiscussionItems((current) => current.filter((item) => item.id !== id))} />

        <MeetingFooter $meeting={meeting}>
          <Button type="button" disabled={currentChapterIndex <= 0} onClick={() => setMeetingChapter(CHAPTERS[currentChapterIndex - 1]?.id || CHAPTERS[0].id)}>Previous</Button>
          <SourceText>{CHAPTERS[currentChapterIndex]?.number} of {CHAPTERS.length} · {CHAPTERS[currentChapterIndex]?.label}</SourceText>
          {currentChapterIndex === CHAPTERS.length - 1 ? <Button type="button" $primary onClick={exitMeeting}>Return to analysis</Button> : <Button type="button" $primary onClick={() => setMeetingChapter(CHAPTERS[currentChapterIndex + 1]?.id || CHAPTERS.at(-1).id)}>Next</Button>}
        </MeetingFooter>
      </ReportShell>

      {activeDetailRow ? <EvidenceDialog row={activeDetailRow} meeting={meeting} privacyModeEnabled={privacyModeEnabled} onClose={closeDetail} onEdit={openEditorFromDetail} returnFocusRef={returnFocusRef} /> : null}
      {activeEditorRow && !meeting ? (
        <TransactionEditorPanel
          selectedTransactions={[activeEditorRow]}
          taxonomyGroups={taxonomyQuery.data || []}
          batchState={editorBatchState}
          isBusy={editorBusy || taxonomyQuery.isLoading}
          onApplyCustomDescription={applyCustomDescription}
          onApplyDescriptionAlias={applyDescriptionAlias}
          onApplyCategory={applyCategory}
          onAddTags={addTags}
          onSetMetadata={setMetadata}
          onSetMerchantLocation={setMerchantLocation}
          onClearMerchantLocation={clearMerchantLocation}
          onRemoveSingleTag={removeSingleTag}
          onSetNotes={setNotes}
          onClearNotes={clearNotes}
          onReceiptSaved={() => report.refetch()}
          onInvalidCategory={setEditorError}
          poppedOutOnly
          onRequestClose={closeEditor}
          privacyModeEnabled={privacyModeEnabled}
        />
      ) : null}
      {editorError ? <DialogBackdrop><Dialog role="alertdialog" aria-modal="true"><DialogHeader><div><h2>Transaction update needs attention</h2><p>{editorError}</p></div><Button type="button" onClick={() => setEditorError('')}>Close</Button></DialogHeader></Dialog></DialogBackdrop> : null}
    </Page>
  );
}
