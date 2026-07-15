export function normalizeTagList(payload) {
  if (!Array.isArray(payload)) {
    return [];
  }

  return payload
    .map((tag) => ({
      id: Number(tag.id),
      name: String(tag.name || ''),
    }))
    .filter((tag) => tag.name.trim().length > 0)
    .sort((a, b) => a.name.localeCompare(b.name));
}

export function normalizeTagCountList(payload) {
  if (!Array.isArray(payload)) {
    return [];
  }

  return payload
    .map((tag) => ({
      tag_id: Number(tag.tag_id),
      tag_name: String(tag.tag_name || ''),
      transaction_count: Number(tag.transaction_count || 0),
    }))
    .filter((tag) => tag.tag_name.trim().length > 0 && Number.isFinite(tag.tag_id));
}
