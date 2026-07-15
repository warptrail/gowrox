import assert from 'node:assert/strict';
import test from 'node:test';

import { normalizeTransaction } from './transactions.js';

test('normalizeTransaction preserves effective split evidence and provenance', () => {
  const normalized = normalizeTransaction({
    id: '42',
    account_id: '7',
    account: 'Credit',
    date: '2026-07-14',
    amount: '-12.34',
    description: 'ORIGINAL POSTING',
    custom_description: 'Split line',
    effective_description: 'Split line',
    notes: null,
    effective_notes: 'Reviewed context',
    source_table: 'card',
    source_file: 'ledger.csv',
    source_row: '19',
    ledger_snapshot_id: '3',
    group_id: '9',
    group_name: 'Equipment',
    category_id: '27',
    category_name: 'Software',
    categorized_at: '2026-07-15T08:00:00Z',
    classification_is_active: true,
    effective_type: 'split',
    parent_transaction_id: '42',
    split_id: '88',
    split_idx: '2',
    has_final_splits: true,
    tags: [{ id: '4', name: 'career' }],
  });

  assert.deepEqual(
    {
      id: normalized.id,
      account_id: normalized.account_id,
      row_key: normalized.row_key,
      effective_type: normalized.effective_type,
      parent_transaction_id: normalized.parent_transaction_id,
      split_id: normalized.split_id,
      split_idx: normalized.split_idx,
      has_final_splits: normalized.has_final_splits,
      source_table: normalized.source_table,
      source_file: normalized.source_file,
      source_row: normalized.source_row,
      ledger_snapshot_id: normalized.ledger_snapshot_id,
      group_id: normalized.group_id,
      category_id: normalized.category_id,
      categorized_at: normalized.categorized_at,
      classification_is_active: normalized.classification_is_active,
      notes_present: normalized.notes_present,
    },
    {
      id: 42,
      account_id: 7,
      row_key: '42:split:88',
      effective_type: 'split',
      parent_transaction_id: 42,
      split_id: 88,
      split_idx: 2,
      has_final_splits: true,
      source_table: 'card',
      source_file: 'ledger.csv',
      source_row: 19,
      ledger_snapshot_id: 3,
      group_id: 9,
      category_id: 27,
      categorized_at: '2026-07-15T08:00:00Z',
      classification_is_active: true,
      notes_present: true,
    },
  );
});

test('normalizeTransaction keeps missing evidence nullable and respects explicit note presence', () => {
  const normalized = normalizeTransaction({
    id: 5,
    date: '2026-04-01',
    amount: 25,
    description: 'Posting',
    effective_notes: '   ',
    notes_present: true,
  });

  assert.equal(normalized.row_key, '5:base:base');
  assert.equal(normalized.account_id, null);
  assert.equal(normalized.parent_transaction_id, null);
  assert.equal(normalized.source_row, null);
  assert.equal(normalized.group_id, null);
  assert.equal(normalized.category_id, null);
  assert.equal(normalized.classification_is_active, false);
  assert.equal(normalized.notes_present, true);
});
