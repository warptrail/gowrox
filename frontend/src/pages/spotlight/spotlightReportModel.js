const MONTHS = [
  { key: '2026-04', label: 'April', shortLabel: 'Apr', startDate: '2026-04-01', endDate: '2026-04-30' },
  { key: '2026-05', label: 'May', shortLabel: 'May', startDate: '2026-05-01', endDate: '2026-05-31' },
  { key: '2026-06', label: 'June', shortLabel: 'Jun', startDate: '2026-06-01', endDate: '2026-06-30' },
  { key: '2026-07', label: 'July', shortLabel: 'Jul', startDate: '2026-07-01', endDate: '2026-07-31' },
];

export const SPOTLIGHT_REPORT_ROW_LIMIT = 5000;

export const SPOTLIGHT_REPORT_SCOPE = Object.freeze({
  from: '2026-04-01',
  to: '2026-07-31',
  startDate: '2026-04-01',
  endDate: '2026-07-31',
  label: 'Apr 1–Jul 31, 2026',
  includeTransfers: false,
  transferTreatment: 'excluded',
  accountCoverage: 'captured Gowrox accounts',
  monthKeys: MONTHS.map((month) => month.key),
});

const normalizeText = (value) => String(value ?? '').trim().replace(/\s+/g, ' ');
const normalizeExactText = (value) => normalizeText(value).toLocaleLowerCase('en-US');

function parseMoney(value) {
  if (value === null || value === undefined || value === '') {
    return { ok: true, cents: 0 };
  }

  if (typeof value === 'number') {
    return Number.isFinite(value)
      ? { ok: true, cents: Math.round(value * 100) }
      : { ok: false, cents: 0 };
  }

  let text = String(value).trim();
  if (!text) {
    return { ok: true, cents: 0 };
  }
  const parenthesized = /^\(.*\)$/.test(text);
  if (parenthesized) {
    text = text.slice(1, -1);
  }
  text = text.replace(/[$,\s]/g, '');
  const match = text.match(/^([+-]?)(\d+)(?:\.(\d+))?$/);
  if (!match) {
    const numeric = Number(text);
    return Number.isFinite(numeric)
      ? { ok: true, cents: Math.round(numeric * 100) }
      : { ok: false, cents: 0 };
  }

  const sign = parenthesized || match[1] === '-' ? -1 : 1;
  const whole = Number(match[2]);
  const fraction = match[3] || '';
  let cents = Number((fraction + '00').slice(0, 2));
  if (Number(fraction[2] || 0) >= 5) {
    cents += 1;
  }
  return { ok: true, cents: sign * (whole * 100 + cents) };
}

export function moneyToCents(value) {
  return parseMoney(value).cents;
}

function optionalNumber(value) {
  if (value === null || value === undefined || value === '') {
    return null;
  }
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function stableIdentifier(value) {
  if (value === null || value === undefined || value === '') {
    return null;
  }
  const parsed = Number(value);
  return Number.isSafeInteger(parsed) ? String(parsed) : normalizeText(value);
}

function isTruthy(value) {
  return value === true || value === 1 || String(value).toLowerCase() === 'true';
}

function isValidDate(value) {
  const date = String(value || '').slice(0, 10);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) {
    return false;
  }
  const parsed = new Date(`${date}T00:00:00Z`);
  return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === date;
}

function dateDay(value) {
  return Number(String(value).slice(8, 10));
}

function currency(cents) {
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
  }).format(Math.abs(cents) / 100);
}

function formatBasisPoints(basisPoints) {
  const percent = basisPoints / 100;
  return Number.isInteger(percent) ? `${percent}%` : `${percent.toFixed(1)}%`;
}

function shareBasisPoints(numerator, denominator) {
  return denominator > 0 ? Math.round((numerator * 10000) / denominator) : 0;
}

export function getSpotlightEvidenceKey(row) {
  const transactionId = stableIdentifier(row?.id ?? row?.transaction_id);
  const splitId = stableIdentifier(row?.split_id);
  const parentId = stableIdentifier(row?.parent_transaction_id) || transactionId;
  const effectiveType = normalizeExactText(row?.effective_type || (splitId ? 'split' : 'base'));
  if (effectiveType === 'split' && splitId && parentId) {
    return `transaction:${parentId}:split:${splitId}`;
  }
  return transactionId ? `transaction:${transactionId}:base` : null;
}

function normalizeTag(rawTag, index) {
  const name = normalizeText(typeof rawTag === 'string' ? rawTag : rawTag?.name);
  if (!name) {
    return null;
  }
  const id = optionalNumber(typeof rawTag === 'object' ? rawTag?.id : null);
  return {
    id,
    key: id !== null ? `tag:${id}` : `tag-name:${normalizeExactText(name)}:${index}`,
    name,
  };
}

function normalizeEvidenceRow(rawRow, index) {
  if (!rawRow || typeof rawRow !== 'object') {
    return { error: `Row ${index + 1} is not an object.` };
  }
  const date = String(rawRow.date || '').slice(0, 10);
  if (!isValidDate(date)) {
    return { error: `Row ${index + 1} has an invalid date.` };
  }
  const parsedMoney = parseMoney(rawRow.amount);
  if (!parsedMoney.ok) {
    return { error: `Row ${index + 1} has an invalid amount.` };
  }
  const evidenceKey = getSpotlightEvidenceKey(rawRow);
  if (!evidenceKey) {
    return { error: `Row ${index + 1} has no stable transaction identity.` };
  }

  const transactionId = optionalNumber(rawRow.id ?? rawRow.transaction_id);
  const splitId = optionalNumber(rawRow.split_id);
  const effectiveType = normalizeExactText(rawRow.effective_type || (splitId !== null ? 'split' : 'base')) === 'split'
    ? 'split'
    : 'base';
  const parentTransactionId = effectiveType === 'split'
    ? optionalNumber(rawRow.parent_transaction_id ?? transactionId)
    : null;
  const postedTransactionId = parentTransactionId ?? transactionId;
  const groupId = optionalNumber(rawRow.group_id);
  const categoryId = optionalNumber(rawRow.category_id);
  const groupName = normalizeText(rawRow.group_name);
  const categoryName = normalizeText(rawRow.category_name);
  const isUnclassified = !categoryId || !groupName || normalizeExactText(groupName) === 'unclassified';
  const groupKey = isUnclassified
    ? 'group:unclassified'
    : (groupId !== null ? `group:${groupId}` : `group-name:${normalizeExactText(groupName)}`);
  const categoryKey = categoryId !== null
    ? `category:${categoryId}`
    : 'category:unclassified';
  const effectiveDescription = normalizeText(
    rawRow.effective_description || rawRow.custom_description || rawRow.description,
  );
  const merchant = normalizeText(rawRow.merchant) || null;
  const merchantOrDescription = merchant || effectiveDescription || 'Description unavailable';
  const patternSource = merchant ? 'merchant' : 'description';
  const patternKey = `${patternSource}:${normalizeExactText(merchantOrDescription)}`;
  const tags = (Array.isArray(rawRow.tags) ? rawRow.tags : [])
    .map(normalizeTag)
    .filter(Boolean)
    .sort((left, right) => left.name.localeCompare(right.name) || String(left.key).localeCompare(String(right.key)));
  const isTransfer = isTruthy(rawRow.is_transfer)
    || isTruthy(rawRow.category_is_transfer)
    || normalizeExactText(groupName) === 'transfers & savings';

  return {
    evidenceKey,
    transactionId,
    postedTransactionId,
    parentTransactionId,
    splitId,
    splitIndex: optionalNumber(rawRow.split_idx),
    effectiveType,
    hasFinalSplits: isTruthy(rawRow.has_final_splits),
    date,
    monthKey: date.slice(0, 7),
    accountId: optionalNumber(rawRow.account_id),
    account: normalizeText(rawRow.account) || 'Account unavailable',
    amountCents: parsedMoney.cents,
    flow: parsedMoney.cents > 0 ? 'posted_inflow' : (parsedMoney.cents < 0 ? 'outflow' : 'zero'),
    description: normalizeText(rawRow.description),
    customDescription: normalizeText(rawRow.custom_description) || null,
    effectiveDescription,
    merchant,
    merchantOrDescription,
    patternKey,
    patternSource,
    groupId,
    groupKey,
    groupName: groupName || 'Unclassified',
    categoryId,
    categoryKey,
    categoryName: categoryName || 'Unclassified',
    isUnclassified,
    isTransfer,
    classificationIsActive: isTruthy(rawRow.classification_is_active),
    tags,
    notePresent: Boolean(normalizeText(rawRow.effective_notes ?? rawRow.notes)) || isTruthy(rawRow.note_present),
    sourceTable: normalizeText(rawRow.source_table) || null,
    sourceFile: normalizeText(rawRow.source_file) || null,
    sourceRow: optionalNumber(rawRow.source_row),
    ledgerSnapshotId: optionalNumber(rawRow.ledger_snapshot_id),
    isOnline: isTruthy(rawRow.is_online),
    locationName: normalizeText(rawRow.location_name) || null,
    locationAddress: normalizeText(rawRow.location_address) || null,
    locationCity: normalizeText(rawRow.location_city) || null,
    locationState: normalizeText(rawRow.location_state) || null,
    locationZipcode: normalizeText(rawRow.location_zipcode) || null,
    locationCountry: normalizeText(rawRow.location_country) || null,
    locationRawCoordinates: normalizeText(rawRow.location_raw_coordinates) || null,
    locationLatitude: optionalNumber(rawRow.location_latitude),
    locationLongitude: optionalNumber(rawRow.location_longitude),
  };
}

function compareEvidence(left, right) {
  return left.date.localeCompare(right.date)
    || String(left.postedTransactionId ?? '').localeCompare(String(right.postedTransactionId ?? ''), undefined, { numeric: true })
    || left.evidenceKey.localeCompare(right.evidenceKey);
}

function moneySummary(rows) {
  let postedInflowCents = 0;
  let outflowCents = 0;
  let netCents = 0;
  let zeroAmountLineCount = 0;
  const postedTransactionIds = new Set();
  const postedInflowTransactionIds = new Set();
  const outflowTransactionIds = new Set();
  const evidenceKeys = [];
  const postedInflowEvidenceKeys = [];
  const outflowEvidenceKeys = [];
  rows.forEach((row) => {
    netCents += row.amountCents;
    if (row.amountCents > 0) {
      postedInflowCents += row.amountCents;
      postedInflowEvidenceKeys.push(row.evidenceKey);
      if (row.postedTransactionId !== null) {
        postedInflowTransactionIds.add(row.postedTransactionId);
      }
    } else if (row.amountCents < 0) {
      outflowCents += Math.abs(row.amountCents);
      outflowEvidenceKeys.push(row.evidenceKey);
      if (row.postedTransactionId !== null) {
        outflowTransactionIds.add(row.postedTransactionId);
      }
    } else {
      zeroAmountLineCount += 1;
    }
    if (row.postedTransactionId !== null) {
      postedTransactionIds.add(row.postedTransactionId);
    }
    evidenceKeys.push(row.evidenceKey);
  });
  return {
    postedInflowCents,
    inflowCents: postedInflowCents,
    outflowCents,
    netCents,
    effectiveLineCount: rows.length,
    postedTransactionCount: postedTransactionIds.size,
    postedInflowEffectiveLineCount: postedInflowEvidenceKeys.length,
    outflowEffectiveLineCount: outflowEvidenceKeys.length,
    postedInflowPostedTransactionCount: postedInflowTransactionIds.size,
    outflowPostedTransactionCount: outflowTransactionIds.size,
    zeroAmountLineCount,
    evidenceKeys,
    postedInflowEvidenceKeys,
    outflowEvidenceKeys,
  };
}

function categorizationCoverage(rows) {
  const outflowRows = rows.filter((row) => row.amountCents < 0);
  const classifiedRows = outflowRows.filter((row) => !row.isUnclassified);
  const unclassifiedRows = outflowRows.filter((row) => row.isUnclassified);
  const denominatorCents = outflowRows.reduce((sum, row) => sum + Math.abs(row.amountCents), 0);
  const classifiedCents = classifiedRows.reduce((sum, row) => sum + Math.abs(row.amountCents), 0);
  const unclassifiedCents = unclassifiedRows.reduce((sum, row) => sum + Math.abs(row.amountCents), 0);
  const distinctPosted = (sourceRows) => new Set(
    sourceRows.map((row) => row.postedTransactionId).filter((id) => id !== null),
  ).size;
  return {
    denominatorCents,
    outflowCents: denominatorCents,
    classifiedCents,
    classifiedOutflowCents: classifiedCents,
    unclassifiedCents,
    unclassifiedOutflowCents: unclassifiedCents,
    effectiveLineCount: outflowRows.length,
    classifiedEffectiveLineCount: classifiedRows.length,
    unclassifiedEffectiveLineCount: unclassifiedRows.length,
    postedTransactionCount: distinctPosted(outflowRows),
    classifiedPostedTransactionCount: distinctPosted(classifiedRows),
    unclassifiedPostedTransactionCount: distinctPosted(unclassifiedRows),
    classifiedShareBasisPoints: shareBasisPoints(classifiedCents, denominatorCents),
    unclassifiedShareBasisPoints: shareBasisPoints(unclassifiedCents, denominatorCents),
    classifiedEvidenceKeys: classifiedRows.map((row) => row.evidenceKey),
    unclassifiedEvidenceKeys: unclassifiedRows.map((row) => row.evidenceKey),
  };
}

function genericCoverage(rows, predicate, centsPredicate = () => true) {
  const eligibleRows = rows.filter(centsPredicate);
  const coveredRows = eligibleRows.filter(predicate);
  const eligibleCents = eligibleRows.reduce((sum, row) => sum + Math.abs(row.amountCents), 0);
  const coveredCents = coveredRows.reduce((sum, row) => sum + Math.abs(row.amountCents), 0);
  const eligiblePostedTransactionCount = new Set(
    eligibleRows.map((row) => row.postedTransactionId).filter((id) => id !== null),
  ).size;
  const coveredPostedTransactionCount = new Set(
    coveredRows.map((row) => row.postedTransactionId).filter((id) => id !== null),
  ).size;
  return {
    denominatorCents: eligibleCents,
    coveredCents,
    effectiveLineCount: eligibleRows.length,
    coveredEffectiveLineCount: coveredRows.length,
    postedTransactionCount: eligiblePostedTransactionCount,
    coveredPostedTransactionCount,
    amountShareBasisPoints: shareBasisPoints(coveredCents, eligibleCents),
    lineShareBasisPoints: shareBasisPoints(coveredRows.length, eligibleRows.length),
    postedTransactionShareBasisPoints: shareBasisPoints(
      coveredPostedTransactionCount,
      eligiblePostedTransactionCount,
    ),
    shareBasisPoints: shareBasisPoints(coveredCents, eligibleCents),
    evidenceKeys: coveredRows.map((row) => row.evidenceKey),
  };
}

function buildAggregate(rows, identity, monthRowsByKey) {
  const base = moneySummary(rows);
  const months = Object.fromEntries(MONTHS.map((month) => {
    const monthRows = (monthRowsByKey?.[month.key] || rows.filter((row) => row.monthKey === month.key));
    return [month.key, moneySummary(monthRows)];
  }));
  return { ...identity, ...base, months };
}

function aggregateStructural(rows, kind) {
  const map = new Map();
  rows.forEach((row) => {
    const isGroup = kind === 'group';
    const key = isGroup ? row.groupKey : row.categoryKey;
    if (!map.has(key)) {
      map.set(key, {
        identity: isGroup
          ? { key, id: row.groupId, name: row.groupName, isUnclassified: row.isUnclassified }
          : {
            key,
            id: row.categoryId,
            name: row.categoryName,
            groupKey: row.groupKey,
            groupId: row.groupId,
            groupName: row.groupName,
            isUnclassified: row.isUnclassified,
          },
        rows: [],
        monthRows: Object.fromEntries(MONTHS.map((month) => [month.key, []])),
      });
    }
    const entry = map.get(key);
    entry.rows.push(row);
    if (entry.monthRows[row.monthKey]) {
      entry.monthRows[row.monthKey].push(row);
    }
    if (entry.identity.id === null && (isGroup ? row.groupId : row.categoryId) !== null) {
      entry.identity.id = isGroup ? row.groupId : row.categoryId;
    }
  });

  return Array.from(map.values())
    .map((entry) => buildAggregate(entry.rows, entry.identity, entry.monthRows))
    .sort((left, right) => right.outflowCents - left.outflowCents
      || String(left.key).localeCompare(String(right.key)));
}

function buildMonths(includedRows, allRows, dataThrough) {
  return MONTHS.map((month) => {
    const rows = includedRows.filter((row) => row.monthKey === month.key);
    const allMonthRows = allRows.filter((row) => row.monthKey === month.key);
    const monthDataThrough = allMonthRows.at(-1)?.date || null;
    const isJuly = month.key === '2026-07';
    const isPartial = isJuly && (!dataThrough || dataThrough < month.endDate);
    return {
      ...month,
      ...moneySummary(rows),
      dataThrough: monthDataThrough,
      hasActivity: rows.length > 0,
      isPartial,
      status: rows.length === 0 ? 'no_activity' : (isPartial ? 'partial' : 'complete'),
      coverage: categorizationCoverage(rows),
    };
  });
}

function buildCategoryDeltas(includedRows, dataThrough) {
  const comparisons = [
    { monthKey: '2026-05', baselineMonthKey: '2026-04', mode: 'full_month', cutoffDay: null },
    { monthKey: '2026-06', baselineMonthKey: '2026-05', mode: 'full_month', cutoffDay: null },
    {
      monthKey: '2026-07',
      baselineMonthKey: '2026-06',
      mode: dataThrough?.startsWith('2026-07') && dataThrough < SPOTLIGHT_REPORT_SCOPE.to
        ? 'matched_days'
        : 'full_month',
      cutoffDay: dataThrough?.startsWith('2026-07') && dataThrough < SPOTLIGHT_REPORT_SCOPE.to
        ? dateDay(dataThrough)
        : null,
    },
  ];

  return comparisons.map((comparison) => {
    const available = comparison.monthKey !== '2026-07' || Boolean(dataThrough?.startsWith('2026-07'));
    const currentRows = available
      ? includedRows.filter((row) => row.monthKey === comparison.monthKey && row.amountCents < 0)
      : [];
    const baselineRows = available
      ? includedRows.filter((row) => row.monthKey === comparison.baselineMonthKey
        && row.amountCents < 0
        && (comparison.cutoffDay === null || dateDay(row.date) <= comparison.cutoffDay))
      : [];
    const byCategory = new Map();
    const addRows = (sourceRows, field) => sourceRows.forEach((row) => {
      if (!byCategory.has(row.categoryKey)) {
        byCategory.set(row.categoryKey, {
          key: row.categoryKey,
          id: row.categoryId,
          name: row.categoryName,
          groupKey: row.groupKey,
          groupId: row.groupId,
          groupName: row.groupName,
          isUnclassified: row.isUnclassified,
          currentRows: [],
          baselineRows: [],
        });
      }
      byCategory.get(row.categoryKey)[field].push(row);
    });
    addRows(currentRows, 'currentRows');
    addRows(baselineRows, 'baselineRows');
    const categories = Array.from(byCategory.values()).map((entry) => {
      const currentOutflowCents = entry.currentRows.reduce((sum, row) => sum + Math.abs(row.amountCents), 0);
      const baselineOutflowCents = entry.baselineRows.reduce((sum, row) => sum + Math.abs(row.amountCents), 0);
      return {
        key: entry.key,
        id: entry.id,
        name: entry.name,
        groupKey: entry.groupKey,
        groupId: entry.groupId,
        groupName: entry.groupName,
        isUnclassified: entry.isUnclassified,
        currentOutflowCents,
        baselineOutflowCents,
        deltaCents: currentOutflowCents - baselineOutflowCents,
        currentEffectiveLineCount: entry.currentRows.length,
        baselineEffectiveLineCount: entry.baselineRows.length,
        currentEvidenceKeys: entry.currentRows.map((row) => row.evidenceKey),
        baselineEvidenceKeys: entry.baselineRows.map((row) => row.evidenceKey),
        changeKind: baselineOutflowCents === 0 && currentOutflowCents > 0 ? 'new_in_period' : 'measured_delta',
      };
    }).sort((left, right) => Math.abs(right.deltaCents) - Math.abs(left.deltaCents)
      || String(left.key).localeCompare(String(right.key)));
    const current = moneySummary(currentRows);
    const baseline = moneySummary(baselineRows);
    return {
      id: `${comparison.monthKey}-vs-${comparison.baselineMonthKey}`,
      ...comparison,
      available,
      currentOutflowCents: current.outflowCents,
      baselineOutflowCents: baseline.outflowCents,
      deltaCents: current.outflowCents - baseline.outflowCents,
      currentEffectiveLineCount: current.effectiveLineCount,
      baselineEffectiveLineCount: baseline.effectiveLineCount,
      currentEvidenceKeys: current.evidenceKeys,
      baselineEvidenceKeys: baseline.evidenceKeys,
      categories,
    };
  });
}

function buildPatterns(rows) {
  const map = new Map();
  rows.filter((row) => row.amountCents < 0).forEach((row) => {
    if (!map.has(row.patternKey)) {
      map.set(row.patternKey, {
        key: row.patternKey,
        label: row.merchantOrDescription,
        source: row.patternSource,
        rows: [],
      });
    }
    map.get(row.patternKey).rows.push(row);
  });
  const patterns = Array.from(map.values()).map((entry) => {
    const monthAmounts = Object.fromEntries(MONTHS.map((month) => [month.key, 0]));
    entry.rows.forEach((row) => {
      monthAmounts[row.monthKey] += Math.abs(row.amountCents);
    });
    const activeMonthKeys = MONTHS.map((month) => month.key).filter((key) => monthAmounts[key] > 0);
    return {
      key: entry.key,
      label: entry.label,
      source: entry.source,
      totalOutflowCents: entry.rows.reduce((sum, row) => sum + Math.abs(row.amountCents), 0),
      effectiveLineCount: entry.rows.length,
      postedTransactionCount: new Set(entry.rows.map((row) => row.postedTransactionId)).size,
      activeMonthCount: activeMonthKeys.length,
      activeMonthKeys,
      monthAmounts,
      evidenceKeys: entry.rows.map((row) => row.evidenceKey),
      recurrenceConfirmed: false,
    };
  });
  const sortPatterns = (left, right) => right.totalOutflowCents - left.totalOutflowCents
    || left.key.localeCompare(right.key);
  return {
    repeated: patterns.filter((pattern) => pattern.activeMonthCount >= 2).sort(sortPatterns),
    single: patterns.filter((pattern) => pattern.effectiveLineCount === 1).sort(sortPatterns),
    other: patterns.filter((pattern) => pattern.activeMonthCount < 2 && pattern.effectiveLineCount > 1).sort(sortPatterns),
    all: patterns.sort(sortPatterns),
  };
}

function buildLargest(rows, patterns, limit = 12) {
  const effectiveLines = rows
    .filter((row) => row.amountCents < 0)
    .slice()
    .sort((left, right) => Math.abs(right.amountCents) - Math.abs(left.amountCents)
      || compareEvidence(left, right))
    .slice(0, limit)
    .map((row) => ({
      evidenceKey: row.evidenceKey,
      postedTransactionId: row.postedTransactionId,
      date: row.date,
      label: row.merchantOrDescription,
      groupKey: row.groupKey,
      groupName: row.groupName,
      categoryKey: row.categoryKey,
      categoryName: row.categoryName,
      outflowCents: Math.abs(row.amountCents),
    }));
  return {
    effectiveLines,
    merchantOrDescriptions: patterns.all.slice(0, limit),
  };
}

function buildContext(rows) {
  const tagMap = new Map();
  rows.forEach((row) => row.tags.forEach((tag) => {
    const key = tag.id !== null ? `tag:${tag.id}` : `tag-name:${normalizeExactText(tag.name)}`;
    if (!tagMap.has(key)) {
      tagMap.set(key, { key, id: tag.id, name: tag.name, rows: [] });
    }
    tagMap.get(key).rows.push(row);
  }));
  const tags = Array.from(tagMap.values()).map((entry) => ({
    key: entry.key,
    id: entry.id,
    name: entry.name,
    ...moneySummary(entry.rows),
  })).sort((left, right) => right.outflowCents - left.outflowCents || left.name.localeCompare(right.name));
  return {
    tags,
    tagCoverage: genericCoverage(rows, (row) => row.tags.length > 0, (row) => row.amountCents < 0),
    dimensions: {
      careerDevelopment: tags.filter((tag) => /career|professional development/i.test(tag.name)),
      infrastructure: tags.filter((tag) => /infrastructure/i.test(tag.name)),
      householdOrPerson: tags.filter((tag) => /household|shared|person:/i.test(tag.name)),
    },
  };
}

function sourceTotalsFrom(payload) {
  if (!payload) {
    return null;
  }
  const cents = (centsNames, dollarNames) => {
    const centsName = centsNames.find((name) => payload[name] !== undefined && payload[name] !== null);
    if (centsName) {
      return Number(payload[centsName]);
    }
    const dollarName = dollarNames.find((name) => payload[name] !== undefined && payload[name] !== null);
    if (!dollarName) {
      return null;
    }
    const parsed = parseMoney(payload[dollarName]);
    return parsed.ok ? parsed.cents : Number.NaN;
  };
  const postedInflowCents = cents(['postedInflowCents', 'inflowCents'], ['inflow_total', 'money_in']);
  const rawOutflowCents = cents(['outflowCents'], ['outflow_total', 'money_out']);
  const netCents = cents(['netCents'], ['net_cashflow', 'net']);
  const effectiveLineCount = optionalNumber(payload.effectiveLineCount ?? payload.transaction_count);
  return {
    postedInflowCents,
    outflowCents: rawOutflowCents === null ? null : Math.abs(rawOutflowCents),
    netCents,
    effectiveLineCount,
  };
}

function buildReconciliation(totals, months, groups, categories, coverage, sourceTotals, errors) {
  const checks = [];
  const addMoneyCheck = (id, label, expectedCents, actualCents) => checks.push({
    id,
    label,
    expectedCents,
    actualCents,
    differenceCents: actualCents - expectedCents,
    matches: expectedCents === actualCents,
  });
  const addCountCheck = (id, label, expectedCount, actualCount) => checks.push({
    id,
    label,
    expectedCount,
    actualCount,
    differenceCount: actualCount - expectedCount,
    matches: expectedCount === actualCount,
  });
  addMoneyCheck('monthly-inflow', 'Monthly posted inflow equals the report total', totals.postedInflowCents,
    months.reduce((sum, month) => sum + month.postedInflowCents, 0));
  addMoneyCheck('monthly-outflow', 'Monthly outflow equals the report total', totals.outflowCents,
    months.reduce((sum, month) => sum + month.outflowCents, 0));
  addMoneyCheck('monthly-net', 'Monthly net equals the report total', totals.netCents,
    months.reduce((sum, month) => sum + month.netCents, 0));
  addCountCheck('monthly-effective-lines', 'Monthly effective lines equal the report total', totals.effectiveLineCount,
    months.reduce((sum, month) => sum + month.effectiveLineCount, 0));
  addMoneyCheck('group-inflow', 'Group posted inflow equals the report total', totals.postedInflowCents,
    groups.reduce((sum, group) => sum + group.postedInflowCents, 0));
  addMoneyCheck('group-outflow', 'Group outflow equals the report total', totals.outflowCents,
    groups.reduce((sum, group) => sum + group.outflowCents, 0));
  addMoneyCheck('group-net', 'Group net equals the report total', totals.netCents,
    groups.reduce((sum, group) => sum + group.netCents, 0));
  addCountCheck('group-effective-lines', 'Group effective lines equal the report total', totals.effectiveLineCount,
    groups.reduce((sum, group) => sum + group.effectiveLineCount, 0));
  addMoneyCheck('category-inflow', 'Category posted inflow equals the report total', totals.postedInflowCents,
    categories.reduce((sum, category) => sum + category.postedInflowCents, 0));
  addMoneyCheck('category-outflow', 'Category outflow equals the report total', totals.outflowCents,
    categories.reduce((sum, category) => sum + category.outflowCents, 0));
  addMoneyCheck('category-net', 'Category net equals the report total', totals.netCents,
    categories.reduce((sum, category) => sum + category.netCents, 0));
  addCountCheck('category-effective-lines', 'Category effective lines equal the report total', totals.effectiveLineCount,
    categories.reduce((sum, category) => sum + category.effectiveLineCount, 0));
  addMoneyCheck('coverage-outflow', 'Classified and unclassified outflow equal the report total', totals.outflowCents,
    coverage.categorization.classifiedOutflowCents + coverage.categorization.unclassifiedOutflowCents);
  addMoneyCheck('signed-net', 'Posted inflow less outflow equals net', totals.netCents,
    totals.postedInflowCents - totals.outflowCents);

  const source = sourceTotalsFrom(sourceTotals);
  if (source) {
    if (source.postedInflowCents !== null) {
      addMoneyCheck('source-inflow', 'Server posted inflow equals supporting rows', totals.postedInflowCents, source.postedInflowCents);
    }
    if (source.outflowCents !== null) {
      addMoneyCheck('source-outflow', 'Server outflow equals supporting rows', totals.outflowCents, source.outflowCents);
    }
    if (source.netCents !== null) {
      addMoneyCheck('source-net', 'Server net equals supporting rows', totals.netCents, source.netCents);
    }
    if (source.effectiveLineCount !== null) {
      addCountCheck(
        'source-effective-lines',
        'Server effective-line count equals supporting rows',
        totals.effectiveLineCount,
        source.effectiveLineCount,
      );
    }
  }
  const matches = errors.length === 0 && checks.every((check) => check.matches);
  return { matches, isValid: matches, checks, errors };
}

function buildClaims(model) {
  if (model.totals.effectiveLineCount === 0) {
    return [{
      id: 'no-posted-activity',
      type: 'uncertainty',
      source: 'calculated',
      label: 'Still taking shape · Uncertainty',
      summary: 'No posted activity is available for Apr 1–Jul 31, 2026 in the captured accounts.',
      amounts: {},
      counts: { postedTransactionCount: 0, effectiveLineCount: 0 },
      currentEvidenceKeys: [],
      comparisonEvidenceKeys: [],
      filters: { range: [model.scope.from, model.scope.to], includeTransfers: false },
      completeness: { partial: true, dataThrough: model.dataThrough },
    }];
  }

  const claims = [{
    id: 'period-summary',
    type: 'fact',
    source: 'calculated',
    label: 'What’s clear · Fact',
    summary: `From April through July, the captured accounts currently show ${currency(model.totals.postedInflowCents)} posted inflow and ${currency(model.totals.outflowCents)} outflow across ${model.totals.postedTransactionCount} posted transactions.`,
    amounts: {
      postedInflowCents: model.totals.postedInflowCents,
      outflowCents: model.totals.outflowCents,
      netCents: model.totals.netCents,
    },
    counts: {
      postedTransactionCount: model.totals.postedTransactionCount,
      effectiveLineCount: model.totals.effectiveLineCount,
    },
    currentEvidenceKeys: model.totals.evidenceKeys,
    comparisonEvidenceKeys: [],
    filters: { range: [model.scope.from, model.scope.to], includeTransfers: false },
    completeness: { partial: model.scope.isPartial, dataThrough: model.dataThrough },
  }];

  if (model.coverage.categorization.unclassifiedOutflowCents > 0) {
    const share = model.coverage.categorization.unclassifiedShareBasisPoints;
    claims.push({
      id: 'unclassified-outflow',
      type: 'uncertainty',
      source: 'calculated',
      label: 'Still taking shape · Uncertainty',
      summary: `${formatBasisPoints(share)} of outflow is still unclassified${model.dataThrough ? `, including activity through ${model.dataThrough}` : ''}.`,
      amounts: { outflowCents: model.coverage.categorization.unclassifiedOutflowCents },
      counts: { effectiveLineCount: model.coverage.categorization.unclassifiedEffectiveLineCount },
      currentEvidenceKeys: model.coverage.categorization.unclassifiedEvidenceKeys,
      comparisonEvidenceKeys: [],
      filters: { classification: 'unclassified', flow: 'outflow' },
      completeness: { partial: model.scope.isPartial, dataThrough: model.dataThrough },
    });
  }

  model.deltas.filter((delta) => delta.available && delta.deltaCents !== 0).forEach((delta) => {
    const currentLabel = MONTHS.find((month) => month.key === delta.monthKey)?.label || delta.monthKey;
    const baselineLabel = MONTHS.find((month) => month.key === delta.baselineMonthKey)?.label || delta.baselineMonthKey;
    const higher = delta.deltaCents > 0;
    const drivers = delta.categories.filter((category) => category.deltaCents !== 0).slice(0, 3);
    const driverText = drivers.length > 0 ? `, primarily reflected in ${drivers.map((driver) => driver.name).join(', ')}` : '';
    claims.push({
      id: `outflow-change-${delta.monthKey}`,
      type: 'comparison',
      source: 'calculated',
      label: 'Compared with · Comparison',
      summary: `Outflow was ${higher ? 'higher' : 'lower'} in ${currentLabel} than ${baselineLabel} by ${currency(delta.deltaCents)}${driverText}.`,
      amounts: {
        currentOutflowCents: delta.currentOutflowCents,
        baselineOutflowCents: delta.baselineOutflowCents,
        deltaCents: delta.deltaCents,
      },
      counts: {
        currentEffectiveLineCount: delta.currentEffectiveLineCount,
        baselineEffectiveLineCount: delta.baselineEffectiveLineCount,
      },
      currentEvidenceKeys: delta.currentEvidenceKeys,
      comparisonEvidenceKeys: delta.baselineEvidenceKeys,
      filters: { month: delta.monthKey, baselineMonth: delta.baselineMonthKey },
      completeness: { partial: delta.mode === 'matched_days', cutoffDay: delta.cutoffDay },
    });
  });
  return claims;
}

export function buildSpotlightReportModel({
  rows = [],
  generatedAt = new Date(),
  responseCount = rows.length,
  rowLimit = SPOTLIGHT_REPORT_ROW_LIMIT,
  sourceTotals = null,
} = {}) {
  const normalizationErrors = [];
  const duplicateEvidenceKeys = [];
  const seenKeys = new Set();
  const normalizedRows = [];
  const transactionRowsByKey = new Map();
  (Array.isArray(rows) ? rows : []).forEach((rawRow, index) => {
    const result = normalizeEvidenceRow(rawRow, index);
    if (result.error) {
      normalizationErrors.push(result.error);
      return;
    }
    if (result.date < SPOTLIGHT_REPORT_SCOPE.from || result.date > SPOTLIGHT_REPORT_SCOPE.to) {
      return;
    }
    if (seenKeys.has(result.evidenceKey)) {
      duplicateEvidenceKeys.push(result.evidenceKey);
      return;
    }
    seenKeys.add(result.evidenceKey);
    normalizedRows.push(result);
    transactionRowsByKey.set(result.evidenceKey, {
      ...rawRow,
      evidenceKey: result.evidenceKey,
    });
  });
  normalizedRows.sort(compareEvidence);

  const suppressedFinalParentRows = normalizedRows.filter(
    (row) => row.effectiveType === 'base' && row.hasFinalSplits,
  );
  const allRows = normalizedRows.filter(
    (row) => row.effectiveType !== 'base' || !row.hasFinalSplits,
  );
  const transactionRows = allRows.map((row) => transactionRowsByKey.get(row.evidenceKey));
  const includedRows = allRows.filter((row) => !row.isTransfer);
  const transferRows = allRows.filter((row) => row.isTransfer);
  const dataThrough = allRows.at(-1)?.date || null;
  const totals = moneySummary(includedRows);
  const months = buildMonths(includedRows, allRows, dataThrough);
  const coverage = {
    categorization: categorizationCoverage(includedRows),
    tags: genericCoverage(includedRows, (row) => row.tags.length > 0, (row) => row.amountCents < 0),
    merchants: genericCoverage(includedRows, (row) => Boolean(row.merchant), (row) => row.amountCents < 0),
    months: Object.fromEntries(months.map((month) => [month.key, month.coverage])),
  };
  const groups = aggregateStructural(includedRows, 'group');
  const categories = aggregateStructural(includedRows, 'category');
  const deltas = buildCategoryDeltas(includedRows, dataThrough);
  const patterns = buildPatterns(includedRows);
  const context = buildContext(includedRows);
  const accounts = aggregateStructural(includedRows.map((row) => ({
    ...row,
    groupKey: row.accountId !== null ? `account:${row.accountId}` : `account-name:${normalizeExactText(row.account)}`,
    groupId: row.accountId,
    groupName: row.account,
    isUnclassified: false,
  })), 'group').map((account) => ({
    key: account.key,
    id: account.id,
    name: account.name,
    postedInflowCents: account.postedInflowCents,
    inflowCents: account.inflowCents,
    outflowCents: account.outflowCents,
    netCents: account.netCents,
    effectiveLineCount: account.effectiveLineCount,
    postedTransactionCount: account.postedTransactionCount,
    evidenceKeys: account.evidenceKeys,
    postedInflowEvidenceKeys: account.postedInflowEvidenceKeys,
    outflowEvidenceKeys: account.outflowEvidenceKeys,
  }));
  const excludedTransfers = {
    label: 'Excluded transfers',
    ...moneySummary(transferRows),
  };
  const limitExceeded = Number(responseCount) > Number(rowLimit) || allRows.length > Number(rowLimit);
  const responseIncomplete = Number(responseCount) > (Array.isArray(rows) ? rows.length : 0);
  const inputErrors = [
    ...normalizationErrors,
    ...duplicateEvidenceKeys.map((key) => `Duplicate evidence key: ${key}`),
  ];
  const reconciliation = buildReconciliation(
    totals,
    months,
    groups,
    categories,
    coverage,
    sourceTotals,
    inputErrors,
  );
  const publicationReasons = [
    ...(limitExceeded ? [`The effective-row count exceeds the ${rowLimit.toLocaleString('en-US')}-row report limit.`] : []),
    ...(responseIncomplete ? ['The transaction response is incomplete for the reported count.'] : []),
    ...(!reconciliation.matches ? ['Supporting ledger rows and report totals do not reconcile.'] : []),
  ];
  const generatedAtIso = generatedAt instanceof Date
    ? generatedAt.toISOString()
    : new Date(generatedAt).toISOString();
  const model = {
    version: 1,
    generatedAt: generatedAtIso,
    scope: {
      ...SPOTLIGHT_REPORT_SCOPE,
      months: MONTHS.map((month) => ({ ...month })),
      isPartial: !dataThrough || dataThrough < SPOTLIGHT_REPORT_SCOPE.to,
    },
    dataThrough,
    accounts,
    totals,
    months,
    coverage,
    groups,
    categories,
    deltas,
    repeated: patterns.repeated,
    single: patterns.single,
    patterns,
    largest: buildLargest(includedRows, patterns),
    context,
    excludedTransfers,
    claims: [],
    transactionRows,
    evidenceRows: includedRows,
    evidenceByKey: Object.fromEntries(allRows.map((row) => [row.evidenceKey, row])),
    includedEvidenceByKey: Object.fromEntries(includedRows.map((row) => [row.evidenceKey, row])),
    excludedTransferRows: transferRows,
    suppressedFinalParentRows,
    reconciliation,
    publication: {
      blocked: publicationReasons.length > 0,
      reasons: publicationReasons,
      rowLimit,
      responseCount: Number(responseCount),
      receivedRowCount: Array.isArray(rows) ? rows.length : 0,
      includedEffectiveLineCount: includedRows.length,
      excludedTransferEffectiveLineCount: transferRows.length,
      suppressedFinalParentEffectiveLineCount: suppressedFinalParentRows.length,
    },
  };
  model.claims = model.publication.blocked ? [] : buildClaims(model);
  return model;
}
