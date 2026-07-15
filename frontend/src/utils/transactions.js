export function normalizeTagName(name) {
  return String(name || '')
    .trim()
    .replace(/\s+/g, ' ')
    .toLowerCase();
}

export function parseTagInput(value) {
  return String(value || '')
    .split(',')
    .map((entry) => entry.trim())
    .filter(Boolean)
    .filter((entry, index, list) => list.findIndex((other) => normalizeTagName(other) === normalizeTagName(entry)) === index);
}

export function getDisplayDescription(transaction) {
  const custom = String(transaction.custom_description || '').trim();
  if (custom) {
    return custom;
  }

  const effective = String(transaction.effective_description || '').trim();
  if (effective) {
    return effective;
  }

  return String(transaction.description || '');
}

export function addTagsToCollection(existingTags, namesToAdd, { monsterQuantity = null } = {}) {
  const byName = new Map();

  existingTags.forEach((tag) => {
    byName.set(normalizeTagName(tag.name), tag);
  });

  namesToAdd.forEach((name, index) => {
    const normalized = normalizeTagName(name);
    if (!normalized) {
      return;
    }
    if (byName.has(normalized)) {
      if (normalized === 'monster') {
        byName.set(normalized, {
          ...byName.get(normalized),
          monster_quantity: monsterQuantity,
        });
      }
      return;
    }
    byName.set(normalized, {
      id: -Date.now() - index,
      name: name.trim(),
      monster_quantity: normalized === 'monster' ? monsterQuantity : null,
    });
  });

  return Array.from(byName.values()).sort((a, b) => a.name.localeCompare(b.name));
}

export function removeTagsFromCollection(existingTags, namesToRemove) {
  const blacklist = new Set(namesToRemove.map(normalizeTagName));
  return existingTags.filter((tag) => !blacklist.has(normalizeTagName(tag.name)));
}

export function formatAmount(amount) {
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(amount);
}
