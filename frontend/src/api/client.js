// Use the same public origin by default so Vite can proxy /api requests locally
// and a single Cloudflare Tunnel can serve both frontend and backend.
export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || window.location.origin;

export class ApiError extends Error {
  constructor(message, status, detail) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

function appendQueryParams(url, params = {}) {
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '') {
      return;
    }
    if (Array.isArray(value)) {
      value.forEach((item) => url.searchParams.append(key, String(item)));
      return;
    }
    if (typeof value === 'boolean') {
      url.searchParams.set(key, value ? 'true' : 'false');
      return;
    }
    url.searchParams.set(key, String(value));
  });
}

function resolveErrorMessage(detail, fallback) {
  if (typeof detail === 'string' && detail.trim()) {
    return detail;
  }
  if (detail && typeof detail === 'object') {
    if (typeof detail.message === 'string') {
      return detail.message;
    }
    if (Array.isArray(detail)) {
      return detail.map((entry) => entry.msg || entry.message || String(entry)).join(', ');
    }
  }
  return fallback;
}

export async function apiRequest(path, options = {}) {
  const { method = 'GET', params, body, signal } = options;
  const url = new URL(path, API_BASE_URL);
  appendQueryParams(url, params);

  const response = await fetch(url.toString(), {
    method,
    headers: {
      'Content-Type': 'application/json',
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  });

  if (response.status === 204) {
    return null;
  }

  let payload = null;
  const text = await response.text();
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = text;
    }
  }

  if (!response.ok) {
    const detail = payload && typeof payload === 'object' ? payload.detail ?? payload : payload;
    const message = resolveErrorMessage(detail, `Request failed with status ${response.status}`);
    throw new ApiError(message, response.status, detail);
  }

  return payload;
}
