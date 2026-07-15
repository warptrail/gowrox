import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { fileURLToPath } from 'node:url';

import { createServer } from 'vite';

const frontendRoot = fileURLToPath(new URL('../..', import.meta.url));
let buildTransactionsParams;
let assignCategorizationRows;
let bulkAssignBaseTransactions;
let bulkAssignSplitCategories;
let countTransactions;
let listUncategorizedQueue;
let listTransactions;
let vite;
const originalFetch = globalThis.fetch;

before(async () => {
  globalThis.window = { location: { origin: 'http://gowrox.test' } };
  vite = await createServer({
    root: frontendRoot,
    configFile: false,
    appType: 'custom',
    optimizeDeps: { noDiscovery: true },
    server: { middlewareMode: true, hmr: false },
  });
  ({
    buildTransactionsParams,
    countTransactions,
    listTransactions,
  } = await vite.ssrLoadModule('/src/api/transactions.js'));
  ({
    assignCategorizationRows,
    bulkAssignBaseTransactions,
    bulkAssignSplitCategories,
    listUncategorizedQueue,
  } = await vite.ssrLoadModule('/src/api/categorization.js'));
});

after(async () => {
  await vite?.close();
  globalThis.fetch = originalFetch;
  delete globalThis.window;
});

test('buildTransactionsParams retains the existing base-only default', () => {
  const params = buildTransactionsParams({
    filters: { include_transfers: false },
    limit: 200,
    offset: 0,
    sortBy: 'date',
    sortDir: 'asc',
  });

  assert.equal(params.splits_mode, 'base_only');
  assert.equal('include_base_if_split' in params, false);
});

test('buildTransactionsParams accepts effective split options from filters', () => {
  const params = buildTransactionsParams({
    filters: {
      splits_mode: 'effective',
      include_base_if_split: false,
    },
  });

  assert.equal(params.splits_mode, 'effective');
  assert.equal(params.include_base_if_split, false);
});

test('top-level split options override filter values', () => {
  const params = buildTransactionsParams({
    filters: {
      splits_mode: 'base_only',
      include_base_if_split: false,
    },
    splitsMode: 'effective',
    includeBaseIfSplit: true,
  });

  assert.equal(params.splits_mode, 'effective');
  assert.equal(params.include_base_if_split, true);
});

test('list and count requests forward the same effective split contract', async () => {
  const requestedUrls = [];
  globalThis.fetch = async (url) => {
    requestedUrls.push(new URL(url));
    const payload = String(url).includes('/count') ? { count: 0 } : [];
    return new Response(JSON.stringify(payload), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  };

  const options = {
    filters: { include_transfers: true },
    splits_mode: 'effective',
    include_base_if_split: false,
  };
  await listTransactions(options);
  await countTransactions(options);

  assert.equal(requestedUrls.length, 2);
  requestedUrls.forEach((url) => {
    assert.equal(url.searchParams.get('splits_mode'), 'effective');
    assert.equal(url.searchParams.get('include_base_if_split'), 'false');
    assert.equal(url.searchParams.get('include_transfers'), 'true');
  });
});

function rawCategorizationRow(id, description) {
  return {
    id,
    account_id: 1,
    account: 'checking',
    date: '2026-01-01',
    description,
    effective_description: description,
    amount: '-1.00',
    source_table: 'transactions',
    source_file: 'test.csv',
    source_row: id,
    ledger_snapshot_id: 1,
    category_id: 77,
    category_name: 'Uncategorized',
    effective_type: 'base',
    tags: [],
  };
}

test('uncategorized queue paginates and sends the effective-row contract on every page', async () => {
  const requestedUrls = [];
  globalThis.fetch = async (url) => {
    const parsed = new URL(url);
    requestedUrls.push(parsed);
    if (parsed.pathname.endsWith('/count')) {
      return Response.json({ count: 1001 });
    }
    const offset = Number(parsed.searchParams.get('offset'));
    const payload = offset === 0
      ? Array.from(
        { length: 1000 },
        (_, index) => rawCategorizationRow(index + 1, `Merchant ${index + 1}`),
      )
      : [rawCategorizationRow(1001, 'Zulu Merchant')];
    return Response.json(payload);
  };

  const result = await listUncategorizedQueue({ categoryId: 77 });

  assert.equal(result.rows.length, 1001);
  assert.equal(requestedUrls.length, 3);
  requestedUrls.forEach((url) => {
    assert.equal(url.searchParams.get('category_id'), '77');
    assert.equal(url.searchParams.get('splits_mode'), 'splits_only');
    assert.equal(url.searchParams.get('include_base_if_split'), 'false');
    assert.equal(url.searchParams.get('include_transfers'), 'true');
  });
  requestedUrls.slice(1).forEach((url) => {
    assert.equal(url.searchParams.get('sort_by'), 'description');
    assert.equal(url.searchParams.get('sort_dir'), 'desc');
    assert.equal(url.searchParams.get('limit'), '1000');
  });
  assert.equal(result.rows[0].effective_description, 'Zulu Merchant');
});

test('mixed assignment sends base ids once and groups split lines by parent', async () => {
  const baseCalls = [];
  const splitCalls = [];
  const rows = [
    { ...rawCategorizationRow(10, 'Base'), triage_key: 'base:10' },
    {
      ...rawCategorizationRow(20, 'Split A'),
      effective_type: 'split',
      parent_transaction_id: 20,
      split_id: 201,
      triage_key: 'split:20:201',
    },
    {
      ...rawCategorizationRow(20, 'Split B'),
      effective_type: 'split',
      parent_transaction_id: 20,
      split_id: 202,
      triage_key: 'split:20:202',
    },
  ];

  const result = await assignCategorizationRows(rows, 123, {
    assignBase: async (categoryId, ids) => {
      baseCalls.push({ categoryId, ids });
      return { missing_transaction_ids: [] };
    },
    assignSplits: async (parentId, items) => {
      splitCalls.push({ parentId, items });
      return { data: items.map((item) => ({ ...item, transaction_id: parentId })) };
    },
  });

  assert.deepEqual(baseCalls, [{ categoryId: 123, ids: [10] }]);
  assert.deepEqual(splitCalls, [{
    parentId: 20,
    items: [
      { split_id: 201, category_id: 123 },
      { split_id: 202, category_id: 123 },
    ],
  }]);
  assert.deepEqual(Array.from(result.successfulKeys).sort(), [
    'base:10',
    'split:20:201',
    'split:20:202',
  ]);
  assert.equal(result.failures.length, 0);
});

test('assignment API helpers use the established base and split bulk endpoints', async () => {
  const requests = [];
  globalThis.fetch = async (url, options) => {
    requests.push({ url: new URL(url), options });
    return Response.json({ ok: true, data: [] });
  };

  await bulkAssignBaseTransactions(123, [10, 11]);
  await bulkAssignSplitCategories(20, [
    { split_id: 201, category_id: 123 },
  ]);

  assert.equal(requests[0].url.pathname, '/api/transactions/categories/bulk-assign');
  assert.equal(requests[0].options.method, 'POST');
  assert.deepEqual(JSON.parse(requests[0].options.body), {
    category_id: 123,
    transaction_ids: [10, 11],
  });
  assert.equal(requests[1].url.pathname, '/api/transactions/20/splits/categories');
  assert.equal(requests[1].options.method, 'PATCH');
  assert.deepEqual(JSON.parse(requests[1].options.body), {
    items: [{ split_id: 201, category_id: 123 }],
  });
});

test('partial assignment keeps only the failed request rows out of the success set', async () => {
  const rows = [
    { ...rawCategorizationRow(10, 'Base'), triage_key: 'base:10' },
    {
      ...rawCategorizationRow(20, 'Split'),
      effective_type: 'split',
      parent_transaction_id: 20,
      split_id: 201,
      triage_key: 'split:20:201',
    },
  ];

  const result = await assignCategorizationRows(rows, 123, {
    assignBase: async () => ({ missing_transaction_ids: [] }),
    assignSplits: async () => { throw new Error('split write rejected'); },
  });

  assert.deepEqual(Array.from(result.successfulKeys), ['base:10']);
  assert.equal(result.failures.length, 1);
  assert.equal(result.failures[0].key, 'split:20:201');
  assert.equal(result.failures[0].message, 'split write rejected');
});
