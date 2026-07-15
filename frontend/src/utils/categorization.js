export function normalizeDescriptionCluster(value) {
  return String(value || '')
    .trim()
    .replace(/\s+/g, ' ')
    .toLocaleLowerCase();
}

export function getCategorizationRowKey(row) {
  if (row?.effective_type === 'split' && row?.split_id != null) {
    const parentId = Number(row.parent_transaction_id ?? row.id);
    return `split:${parentId}:${Number(row.split_id)}`;
  }
  return `base:${Number(row?.id)}`;
}

export function compareCategorizationRows(left, right) {
  const leftDescription = String(left?.effective_description || left?.description || '').trim();
  const rightDescription = String(right?.effective_description || right?.description || '').trim();
  const descriptionOrder = rightDescription.localeCompare(leftDescription, undefined, {
    sensitivity: 'base',
    numeric: false,
  });
  if (descriptionOrder !== 0) {
    return descriptionOrder;
  }

  const idOrder = Number(right?.id || 0) - Number(left?.id || 0);
  if (idOrder !== 0) {
    return idOrder;
  }
  return Number(right?.split_id || 0) - Number(left?.split_id || 0);
}

export function prepareCategorizationRows(rows) {
  const deduped = new Map();
  (Array.isArray(rows) ? rows : []).forEach((row) => {
    const triageKey = getCategorizationRowKey(row);
    deduped.set(triageKey, {
      ...row,
      triage_key: triageKey,
      description_cluster_key: normalizeDescriptionCluster(
        row.effective_description || row.description,
      ),
    });
  });
  return Array.from(deduped.values()).sort(compareCategorizationRows);
}

export function filterCategorizationRows(
  rows,
  { search = '', account = '', flow = 'both' } = {},
) {
  const searchText = String(search).trim().toLocaleLowerCase();
  return rows.filter((row) => {
    if (account && row.account !== account) {
      return false;
    }
    if (flow === 'inflow' && Number(row.amount) <= 0) {
      return false;
    }
    if (flow === 'outflow' && Number(row.amount) >= 0) {
      return false;
    }
    if (!searchText) {
      return true;
    }
    const searchable = [
      row.effective_description,
      row.description,
      row.account,
      ...(row.tags || []).map((tag) => tag.name),
    ]
      .filter(Boolean)
      .join(' ')
      .toLocaleLowerCase();
    return searchable.includes(searchText);
  });
}

export function groupCategorizationRows(rows) {
  const groups = [];
  rows.forEach((row) => {
    const key = row.description_cluster_key || normalizeDescriptionCluster(
      row.effective_description || row.description,
    );
    const previous = groups[groups.length - 1];
    if (previous?.key === key) {
      previous.rows.push(row);
      return;
    }
    groups.push({ key, rows: [row] });
  });
  return groups;
}

export function partitionCategorizationRows(rows) {
  const baseRows = [];
  const splitRowsByParent = new Map();

  rows.forEach((row) => {
    if (row.effective_type !== 'split' || row.split_id == null) {
      baseRows.push(row);
      return;
    }
    const parentId = Number(row.parent_transaction_id ?? row.id);
    if (!splitRowsByParent.has(parentId)) {
      splitRowsByParent.set(parentId, []);
    }
    splitRowsByParent.get(parentId).push(row);
  });

  return { baseRows, splitRowsByParent };
}

export function summarizeCategorizationSelection(rows) {
  const total = rows.reduce((sum, row) => sum + Number(row.amount || 0), 0);
  const inflow = rows.reduce(
    (sum, row) => sum + (Number(row.amount || 0) > 0 ? Number(row.amount) : 0),
    0,
  );
  const outflow = rows.reduce(
    (sum, row) => sum + (Number(row.amount || 0) < 0 ? Number(row.amount) : 0),
    0,
  );
  const { baseRows, splitRowsByParent } = partitionCategorizationRows(rows);
  const splitCount = Array.from(splitRowsByParent.values())
    .reduce((sum, splitRows) => sum + splitRows.length, 0);

  return {
    count: rows.length,
    total,
    inflow,
    outflow,
    baseCount: baseRows.length,
    splitCount,
    splitParentCount: splitRowsByParent.size,
  };
}
