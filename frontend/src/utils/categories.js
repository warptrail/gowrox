function normalizeCategoryText(value) {
  return String(value || '')
    .trim()
    .replace(/\s+/g, ' ')
    .toLowerCase();
}

export function categoryOptionLabel(category) {
  return `${category.group_name} / ${category.category_name}`;
}

export function resolveCategoryInput(inputValue, categories) {
  const query = normalizeCategoryText(inputValue);
  if (!query) {
    return { categoryId: null, error: null };
  }

  const byLabel = categories.find(
    (category) => normalizeCategoryText(categoryOptionLabel(category)) === query,
  );
  if (byLabel) {
    return { categoryId: byLabel.category_id, error: null };
  }

  const byName = categories.filter(
    (category) => normalizeCategoryText(category.category_name) === query,
  );
  if (byName.length === 1) {
    return { categoryId: byName[0].category_id, error: null };
  }
  if (byName.length > 1) {
    return {
      categoryId: null,
      error: 'Category name is ambiguous. Use the full "Group / Category" value.',
    };
  }

  return {
    categoryId: null,
    error: 'Category does not exist. Pick a value from autocomplete.',
  };
}
