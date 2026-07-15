import assert from 'node:assert/strict';
import test from 'node:test';

import {
  buildSpotlightReportModel,
  getSpotlightEvidenceKey,
  moneyToCents,
  SPOTLIGHT_REPORT_ROW_LIMIT,
} from './spotlightReportModel.js';

function row({
  id,
  date,
  amount,
  description = `Transaction ${id}`,
  effectiveDescription = description,
  merchant = null,
  account = 'checking',
  accountId = 1,
  groupId = 10,
  groupName = 'Food',
  categoryId = 115,
  categoryName = 'Groceries',
  isTransfer = false,
  tags = [],
  effectiveType = 'base',
  parentTransactionId = null,
  splitId = null,
  hasFinalSplits = effectiveType === 'split',
  sourceRow = id,
} = {}) {
  return {
    id,
    account_id: accountId,
    account,
    date,
    amount,
    description,
    effective_description: effectiveDescription,
    merchant,
    group_id: groupId,
    group_name: groupName,
    category_id: categoryId,
    category_name: categoryName,
    category_is_transfer: isTransfer,
    is_transfer: isTransfer,
    classification_is_active: !isTransfer,
    has_final_splits: hasFinalSplits,
    effective_type: effectiveType,
    parent_transaction_id: parentTransactionId,
    split_id: splitId,
    tags,
    source_table: 'purchases',
    source_file: 'fixture.csv',
    source_row: sourceRow,
  };
}

function build(rows, options = {}) {
  const includedRows = rows.filter((item) => !item.is_transfer);
  const postedInflowCents = includedRows.reduce(
    (sum, item) => sum + Math.max(0, moneyToCents(item.amount)),
    0,
  );
  const outflowCents = includedRows.reduce(
    (sum, item) => sum + Math.abs(Math.min(0, moneyToCents(item.amount))),
    0,
  );
  return buildSpotlightReportModel({
    rows,
    generatedAt: '2026-07-15T12:00:00.000Z',
    responseCount: rows.length,
    sourceTotals: {
      postedInflowCents,
      outflowCents,
      netCents: postedInflowCents - outflowCents,
      effectiveLineCount: includedRows.length,
    },
    ...options,
  });
}

test('converts money only at the model boundary and keeps cents integral', () => {
  assert.equal(moneyToCents('-3.56'), -356);
  assert.equal(moneyToCents('$1,234.50'), 123450);
  assert.equal(moneyToCents('(10.25)'), -1025);
  assert.equal(moneyToCents(0.1 + 0.2), 30);
});

test('creates stable evidence keys for base and split effective rows', () => {
  assert.equal(getSpotlightEvidenceKey({ id: 42, effective_type: 'base' }), 'transaction:42:base');
  assert.equal(
    getSpotlightEvidenceKey({ id: 42, parent_transaction_id: 42, effective_type: 'split', split_id: 9 }),
    'transaction:42:split:9',
  );
});

test('calculates transfer-excluded totals without calling posted inflow income', () => {
  const model = build([
    row({ id: 1, date: '2026-04-01', amount: '-10.25' }),
    row({
      id: 2,
      date: '2026-04-02',
      amount: '25.00',
      groupId: 1,
      groupName: 'Unclassified',
      categoryId: 1,
      categoryName: 'Uncategorized',
    }),
    row({
      id: 3,
      date: '2026-04-03',
      amount: '-100.00',
      groupId: 20,
      groupName: 'Transfers & Savings',
      categoryId: 160,
      categoryName: 'Credit card payment',
      isTransfer: true,
    }),
  ]);

  assert.equal(model.totals.postedInflowCents, 2500);
  assert.equal(model.totals.outflowCents, 1025);
  assert.equal(model.totals.netCents, 1475);
  assert.equal(model.totals.effectiveLineCount, 2);
  assert.equal(model.excludedTransfers.outflowCents, 10000);
  assert.equal(model.evidenceByKey['transaction:3:base'].isTransfer, true);
  assert.match(model.claims[0].summary, /posted inflow/);
  assert.doesNotMatch(model.claims[0].summary, /income/i);
  assert.equal(model.reconciliation.matches, true);
});

test('keeps positive category postings visible without reducing gross outflow', () => {
  const model = build([
    row({ id: 10, date: '2026-05-01', amount: '-80.00' }),
    row({ id: 11, date: '2026-05-02', amount: '20.00' }),
  ]);
  const groceries = model.categories.find((category) => category.id === 115);
  assert.equal(groceries.outflowCents, 8000);
  assert.equal(groceries.postedInflowCents, 2000);
  assert.equal(groceries.netCents, -6000);
  assert.equal(model.totals.outflowCents, 8000);
});

test('keeps editor rows separate from sanitized evidence rows', () => {
  const source = {
    ...row({ id: 12, date: '2026-05-03', amount: '-12.00' }),
    effective_notes: 'private normal-mode note',
  };
  const model = build([source]);
  assert.equal(model.transactionRows[0].effective_notes, 'private normal-mode note');
  assert.equal(model.evidenceRows[0].notePresent, true);
  assert.equal('effectiveNotes' in model.evidenceRows[0], false);
  assert.equal('effective_notes' in model.evidenceRows[0], false);
});

test('reconciles classified and unclassified outflow by amount and effective-line count', () => {
  const model = build([
    row({ id: 20, date: '2026-04-01', amount: '-30.00' }),
    row({
      id: 21,
      date: '2026-04-02',
      amount: '-10.00',
      groupId: 1,
      groupName: 'Unclassified',
      categoryId: 5,
      categoryName: 'Needs review',
    }),
    row({
      id: 22,
      date: '2026-04-03',
      amount: '-10.00',
      groupId: null,
      groupName: null,
      categoryId: null,
      categoryName: null,
    }),
  ]);
  const coverage = model.coverage.categorization;
  assert.equal(coverage.denominatorCents, 5000);
  assert.equal(coverage.classifiedOutflowCents, 3000);
  assert.equal(coverage.unclassifiedOutflowCents, 2000);
  assert.equal(coverage.classifiedEffectiveLineCount, 1);
  assert.equal(coverage.unclassifiedEffectiveLineCount, 2);
  assert.equal(coverage.unclassifiedShareBasisPoints, 4000);
  assert.equal(model.reconciliation.matches, true);
});

test('uses matched June days for a partial July comparison without extrapolation', () => {
  const model = build([
    row({ id: 30, date: '2026-06-05', amount: '-10.00' }),
    row({ id: 31, date: '2026-06-14', amount: '-20.00' }),
    row({ id: 32, date: '2026-06-20', amount: '-90.00' }),
    row({ id: 33, date: '2026-07-05', amount: '-15.00' }),
    row({ id: 34, date: '2026-07-14', amount: '-25.00' }),
  ]);
  const july = model.deltas.find((delta) => delta.monthKey === '2026-07');
  assert.equal(july.mode, 'matched_days');
  assert.equal(july.cutoffDay, 14);
  assert.equal(july.currentOutflowCents, 4000);
  assert.equal(july.baselineOutflowCents, 3000);
  assert.equal(july.deltaCents, 1000);
  assert.equal(july.baselineEvidenceKeys.includes('transaction:32:base'), false);
  assert.equal(model.months.find((month) => month.key === '2026-07').isPartial, true);
});

test('uses exact merchant or exact effective description for observed patterns', () => {
  const model = build([
    row({ id: 40, date: '2026-04-01', amount: '-5.00', merchant: 'Cafe One', description: 'A' }),
    row({ id: 41, date: '2026-05-01', amount: '-6.00', merchant: 'Cafe One', description: 'B' }),
    row({ id: 42, date: '2026-04-02', amount: '-7.00', description: 'Exact Charge' }),
    row({ id: 43, date: '2026-06-02', amount: '-8.00', description: 'Exact  Charge' }),
    row({ id: 44, date: '2026-07-02', amount: '-9.00', description: 'Exact Charge 2' }),
  ]);
  const cafe = model.repeated.find((pattern) => pattern.key === 'merchant:cafe one');
  const exact = model.repeated.find((pattern) => pattern.key === 'description:exact charge');
  assert.equal(cafe.activeMonthCount, 2);
  assert.equal(cafe.totalOutflowCents, 1100);
  assert.equal(exact.activeMonthCount, 2);
  assert.equal(model.single.some((pattern) => pattern.key === 'description:exact charge 2'), true);
  assert.equal(model.repeated.some((pattern) => pattern.key.includes('charge 2')), false);
});

test('counts finalized split children as effective lines and one posted transaction', () => {
  const rows = [
    row({
      id: 50,
      date: '2026-06-01',
      amount: '-30.00',
      effectiveType: 'split',
      parentTransactionId: 50,
      splitId: 501,
      categoryId: 115,
    }),
    row({
      id: 50,
      date: '2026-06-01',
      amount: '-20.00',
      effectiveType: 'split',
      parentTransactionId: 50,
      splitId: 502,
      groupId: 13,
      groupName: 'Health',
      categoryId: 129,
      categoryName: 'Mental health care',
    }),
  ];
  const model = build(rows);
  assert.equal(model.totals.outflowCents, 5000);
  assert.equal(model.totals.effectiveLineCount, 2);
  assert.equal(model.totals.postedTransactionCount, 1);
  assert.deepEqual(model.totals.evidenceKeys, [
    'transaction:50:split:501',
    'transaction:50:split:502',
  ]);
});

test('defensively suppresses a finalized base parent when split children are also supplied', () => {
  const rows = [
    row({ id: 55, date: '2026-06-02', amount: '-50.00', hasFinalSplits: true }),
    row({
      id: 55,
      date: '2026-06-02',
      amount: '-30.00',
      effectiveType: 'split',
      parentTransactionId: 55,
      splitId: 551,
    }),
    row({
      id: 55,
      date: '2026-06-02',
      amount: '-20.00',
      effectiveType: 'split',
      parentTransactionId: 55,
      splitId: 552,
    }),
  ];
  const model = buildSpotlightReportModel({
    rows,
    generatedAt: '2026-07-15T12:00:00.000Z',
    responseCount: 3,
    sourceTotals: {
      postedInflowCents: 0,
      outflowCents: 5000,
      netCents: -5000,
      effectiveLineCount: 2,
    },
  });
  assert.equal(model.totals.outflowCents, 5000);
  assert.equal(model.totals.effectiveLineCount, 2);
  assert.equal(model.totals.postedTransactionCount, 1);
  assert.equal(model.suppressedFinalParentRows.length, 1);
  assert.equal(model.publication.suppressedFinalParentEffectiveLineCount, 1);
  assert.equal(model.reconciliation.matches, true);
});

test('blocks claims when source totals do not reconcile', () => {
  const model = buildSpotlightReportModel({
    rows: [row({ id: 60, date: '2026-04-01', amount: '-10.00' })],
    generatedAt: '2026-07-15T12:00:00.000Z',
    responseCount: 1,
    sourceTotals: {
      postedInflowCents: 0,
      outflowCents: 999,
      netCents: -999,
      effectiveLineCount: 1,
    },
  });
  assert.equal(model.reconciliation.matches, false);
  assert.equal(model.publication.blocked, true);
  assert.deepEqual(model.claims, []);
  assert.equal(model.reconciliation.checks.find((check) => check.id === 'source-outflow').matches, false);
});

test('blocks publication when the effective response exceeds the client limit', () => {
  const model = buildSpotlightReportModel({
    rows: [row({ id: 70, date: '2026-04-01', amount: '-10.00' })],
    generatedAt: '2026-07-15T12:00:00.000Z',
    responseCount: SPOTLIGHT_REPORT_ROW_LIMIT + 1,
    rowLimit: SPOTLIGHT_REPORT_ROW_LIMIT,
  });
  assert.equal(model.publication.blocked, true);
  assert.match(model.publication.reasons.join(' '), /exceeds the 5,000-row report limit/);
  assert.deepEqual(model.claims, []);
});

test('returns an honest empty model with no fabricated activity', () => {
  const model = build([]);
  assert.equal(model.dataThrough, null);
  assert.equal(model.totals.outflowCents, 0);
  assert.equal(model.totals.postedInflowCents, 0);
  assert.equal(model.months.every((month) => month.status === 'no_activity'), true);
  assert.equal(model.scope.isPartial, true);
  assert.equal(model.claims.length, 1);
});
