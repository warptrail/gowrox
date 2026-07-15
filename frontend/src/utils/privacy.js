import { getDisplayDescription, normalizeTagName } from './transactions';

const PRIVATE_TAGS = new Set(['monster']);

export function isPrivateTagName(name) {
  return PRIVATE_TAGS.has(normalizeTagName(name));
}

export function hasPrivateTags(transaction) {
  return (transaction?.tags || []).some((tag) => isPrivateTagName(tag.name));
}

export function getPrivacyDisplayDescription(transaction, privacyModeEnabled) {
  if (!privacyModeEnabled || !hasPrivateTags(transaction)) {
    return getDisplayDescription(transaction);
  }
  return 'Grocery purchase';
}

export function getPrivacyCategoryText(transaction, privacyModeEnabled) {
  if (!privacyModeEnabled || !hasPrivateTags(transaction)) {
    return transaction?.category_name || 'Uncategorized';
  }
  return 'Groceries';
}

export function getPrivacyCategoryPath(transaction, privacyModeEnabled) {
  if (!privacyModeEnabled || !hasPrivateTags(transaction)) {
    if (transaction?.group_name && transaction?.category_name) {
      return `${transaction.group_name} / ${transaction.category_name}`;
    }
    return transaction?.category_name || 'Uncategorized';
  }
  return 'Food / Groceries';
}

export function getPrivacyTags(tags, privacyModeEnabled) {
  if (!privacyModeEnabled) {
    return tags || [];
  }
  return (tags || []).filter((tag) => !isPrivateTagName(tag.name));
}
