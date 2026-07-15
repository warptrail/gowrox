import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  filterCategorizationRows,
  getCategorizationRowKey,
  groupCategorizationRows,
  normalizeDescriptionCluster,
  prepareCategorizationRows,
  summarizeCategorizationSelection,
} from './categorization.js';

function baseRow(id, description, amount = -10) {
  return {
    id,
    effective_type: 'base',
    effective_description: description,
    description,
    amount,
    account: id % 2 ? 'checking' : 'credit',
    tags: [],
  };
}

test('categorization row keys keep base rows and sibling split lines distinct', () => {
  assert.equal(getCategorizationRowKey(baseRow(12, 'Base')), 'base:12');
  assert.equal(getCategorizationRowKey({
    id: 12,
    parent_transaction_id: 12,
    split_id: 41,
    effective_type: 'split',
  }), 'split:12:41');
  assert.equal(getCategorizationRowKey({
    id: 12,
    parent_transaction_id: 12,
    split_id: 42,
    effective_type: 'split',
  }), 'split:12:42');
});

test('effective descriptions sort Z to A with transaction id as a stable tie breaker', () => {
  const rows = prepareCategorizationRows([
    baseRow(2, 'Alpha'),
    baseRow(9, 'zebra'),
    baseRow(4, 'alpha'),
    { ...baseRow(7, 'Raw ledger'), effective_description: 'Merchant Beta' },
  ]);

  assert.deepEqual(rows.map((row) => row.id), [9, 7, 4, 2]);
  assert.deepEqual(rows.map((row) => row.triage_key), [
    'base:9',
    'base:7',
    'base:4',
    'base:2',
  ]);
});

test('display grouping only trims, collapses spaces, and ignores case', () => {
  assert.equal(normalizeDescriptionCluster('  SafeWay   Concord '), 'safeway concord');
  const rows = prepareCategorizationRows([
    baseRow(1, 'SafeWay Concord'),
    baseRow(2, ' safeway   concord '),
    baseRow(3, 'Safeway Concord 1234'),
  ]);
  const groups = groupCategorizationRows(rows);
  assert.equal(groups.length, 2);
  assert.equal(groups.find((group) => group.key === 'safeway concord').rows.length, 2);
});

test('queue filters preserve the prepared order and distinguish flow and account', () => {
  const rows = prepareCategorizationRows([
    { ...baseRow(1, 'Zulu Coffee', -8), account: 'checking', tags: [{ id: 1, name: 'morning' }] },
    { ...baseRow(2, 'Alpha Refund', 12), account: 'credit' },
  ]);

  assert.deepEqual(
    filterCategorizationRows(rows, { flow: 'outflow' }).map((row) => row.id),
    [1],
  );
  assert.deepEqual(
    filterCategorizationRows(rows, { account: 'credit', flow: 'inflow' }).map((row) => row.id),
    [2],
  );
  assert.deepEqual(
    filterCategorizationRows(rows, { search: 'morning' }).map((row) => row.id),
    [1],
  );
});

test('selection summary separates base and split lines and both money signs', () => {
  const summary = summarizeCategorizationSelection([
    baseRow(1, 'Outflow', -30),
    {
      ...baseRow(2, 'Split inflow', 10),
      effective_type: 'split',
      parent_transaction_id: 2,
      split_id: 22,
    },
  ]);

  assert.deepEqual(summary, {
    count: 2,
    total: -20,
    inflow: 10,
    outflow: -30,
    baseCount: 1,
    splitCount: 1,
    splitParentCount: 1,
  });
});
