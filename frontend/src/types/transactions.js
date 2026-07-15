export function normalizeTag(rawTag, index = 0) {
  if (!rawTag) {
    return null;
  }

  if (typeof rawTag === 'string') {
    const name = rawTag.trim();
    if (!name) {
      return null;
    }
    return { id: -(index + 1), name };
  }

  const name = String(rawTag.name || '').trim();
  if (!name) {
    return null;
  }

  const parsedId = Number(rawTag.id);
  const parsedMonsterQuantity = Number(rawTag.monster_quantity);
  return {
    id: Number.isFinite(parsedId) ? parsedId : -(index + 1),
    name,
    monster_quantity: Number.isFinite(parsedMonsterQuantity) && parsedMonsterQuantity > 0
      ? parsedMonsterQuantity
      : null,
  };
}

export function normalizeTags(rawTags) {
  if (!Array.isArray(rawTags)) {
    return [];
  }

  const deduped = new Map();
  rawTags.forEach((rawTag, index) => {
    const tag = normalizeTag(rawTag, index);
    if (!tag) {
      return;
    }
    const key = tag.name.trim().toLowerCase();
    if (!deduped.has(key)) {
      deduped.set(key, tag);
    }
  });

  return Array.from(deduped.values()).sort((a, b) => a.name.localeCompare(b.name));
}

function normalizeNullableNumber(value) {
  if (value === null || value === undefined || value === '') {
    return null;
  }
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function hasText(value) {
  return typeof value === 'string' && value.trim().length > 0;
}

export function normalizeTransaction(rawTransaction) {
  const amount = Number(rawTransaction.amount);
  const description = String(rawTransaction.description || '');
  const customDescription = rawTransaction.custom_description ?? null;
  const effectiveDescription = String(rawTransaction.effective_description || description);
  const notes = rawTransaction.notes ?? null;
  const effectiveNotes = rawTransaction.effective_notes ?? notes;
  const groupName = rawTransaction.group_name ?? null;
  const isTransferGroup =
    String(groupName || '').trim().toLowerCase() === 'transfers & savings';
  const transactionId = Number(rawTransaction.id);
  const splitId =
    rawTransaction.split_id === null || rawTransaction.split_id === undefined
      ? null
      : Number(rawTransaction.split_id);
  const effectiveType = String(rawTransaction.effective_type || 'base');
  const rowKey =
    splitId === null ? `${transactionId}:base:${effectiveType}` : `${transactionId}:split:${splitId}`;

  return {
    id: transactionId,
    account_id: normalizeNullableNumber(rawTransaction.account_id),
    row_key: rowKey,
    split_id: splitId,
    split_idx:
      rawTransaction.split_idx === null || rawTransaction.split_idx === undefined
        ? null
        : Number(rawTransaction.split_idx),
    effective_type: effectiveType,
    parent_transaction_id: normalizeNullableNumber(rawTransaction.parent_transaction_id),
    has_final_splits: Boolean(rawTransaction.has_final_splits),
    date: String(rawTransaction.date || ''),
    account: String(rawTransaction.account || ''),
    amount: Number.isFinite(amount) ? amount : 0,
    source_table: rawTransaction.source_table ?? null,
    source_file: rawTransaction.source_file ?? null,
    source_row: normalizeNullableNumber(rawTransaction.source_row),
    ledger_snapshot_id: normalizeNullableNumber(rawTransaction.ledger_snapshot_id),
    description,
    custom_description: customDescription,
    effective_description: effectiveDescription,
    notes,
    effective_notes: effectiveNotes,
    notes_present:
      typeof rawTransaction.notes_present === 'boolean'
        ? rawTransaction.notes_present
        : hasText(effectiveNotes),
    group_id: normalizeNullableNumber(rawTransaction.group_id),
    category_id:
      rawTransaction.category_id === null || rawTransaction.category_id === undefined
        ? null
        : Number(rawTransaction.category_id),
    category_name: rawTransaction.category_name ?? null,
    group_name: groupName,
    categorized_at: rawTransaction.categorized_at ?? null,
    classification_is_active: Boolean(rawTransaction.classification_is_active),
    category_is_transfer: Boolean(rawTransaction.category_is_transfer) || isTransferGroup,
    is_transfer:
      Boolean(rawTransaction.is_transfer ?? rawTransaction.category_is_transfer) ||
      isTransferGroup,
    merchant: rawTransaction.merchant ?? null,
    is_online: Boolean(rawTransaction.is_online),
    location_name: rawTransaction.location_name ?? null,
    location_address: rawTransaction.location_address ?? null,
    location_city: rawTransaction.location_city ?? null,
    location_state: rawTransaction.location_state ?? null,
    location_zipcode: rawTransaction.location_zipcode ?? null,
    location_country: rawTransaction.location_country ?? null,
    location_raw_coordinates: rawTransaction.location_raw_coordinates ?? null,
    location_latitude: rawTransaction.location_latitude ?? null,
    location_longitude: rawTransaction.location_longitude ?? null,
    tags: normalizeTags(rawTransaction.tags),
  };
}

export function normalizeTransactionList(payload) {
  if (!Array.isArray(payload)) {
    return [];
  }
  return payload.map(normalizeTransaction);
}
