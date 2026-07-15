import { apiRequest } from './client';
import { normalizeTagCountList, normalizeTagList } from '../types/tags';

export async function searchTags({ q, limit = 50, offset = 0, signal } = {}) {
  const payload = await apiRequest('/api/tags', {
    signal,
    params: {
      q,
      limit,
      offset,
    },
  });

  return normalizeTagList(payload);
}

export async function listTagCounts({ sortBy = 'count', sortDir = 'desc', signal } = {}) {
  const payload = await apiRequest('/api/analytics/tags/counts', {
    signal,
    params: {
      sort_by: sortBy,
      sort_dir: sortDir,
    },
  });

  return normalizeTagCountList(payload);
}
