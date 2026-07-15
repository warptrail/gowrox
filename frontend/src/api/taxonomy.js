import { apiRequest } from './client';
import { normalizeTaxonomyGroups } from '../types/taxonomy';

export async function listTaxonomyGroups({ signal } = {}) {
  const payload = await apiRequest('/api/taxonomy/groups', { signal });
  return normalizeTaxonomyGroups(payload);
}

export async function createTaxonomyCategory(groupId, { name, is_transfer = false, sort_order } = {}) {
  return apiRequest(`/api/taxonomy/groups/${groupId}/categories`, {
    method: 'POST',
    body: {
      name,
      is_transfer,
      sort_order,
    },
  });
}

export async function renameTaxonomyCategory(categoryId, name) {
  return apiRequest(`/api/taxonomy/categories/${categoryId}`, {
    method: 'PATCH',
    body: { name },
  });
}

export async function moveTaxonomyCategory(categoryId, groupId) {
  return apiRequest(`/api/taxonomy/categories/${categoryId}/group`, {
    method: 'PATCH',
    body: { group_id: groupId },
  });
}

export async function setTaxonomyCategoryTransferFlag(categoryId, isTransfer) {
  return apiRequest(`/api/taxonomy/categories/${categoryId}/transfer-flag`, {
    method: 'PATCH',
    body: { is_transfer: isTransfer },
  });
}

export async function deleteTaxonomyCategory(categoryId) {
  return apiRequest(`/api/taxonomy/categories/${categoryId}`, {
    method: 'DELETE',
  });
}
