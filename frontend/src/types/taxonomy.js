export function normalizeTaxonomyGroups(payload) {
  if (!Array.isArray(payload)) {
    return [];
  }

  return payload.map((group) => ({
    group_id: Number(group.group_id),
    group_name: String(group.group_name || ''),
    category_count: Number(group.category_count || 0),
    categories: Array.isArray(group.categories)
      ? group.categories.map((category) => ({
        category_id: Number(category.category_id),
        category_name: String(category.category_name || ''),
        is_transfer: Boolean(category.is_transfer),
        created_at: String(category.created_at || ''),
      }))
      : [],
  }));
}

export function flattenTaxonomyCategories(groups) {
  return groups.flatMap((group) =>
    group.categories.map((category) => ({
      category_id: category.category_id,
      category_name: category.category_name,
      group_name: group.group_name,
      is_transfer: category.is_transfer,
      created_at: category.created_at,
    })),
  );
}
