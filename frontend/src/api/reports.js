import { API_BASE_URL, ApiError } from './client';

function parseFilename(contentDisposition) {
  if (!contentDisposition) {
    return 'report.pdf';
  }

  const encodedMatch = contentDisposition.match(/filename\*=UTF-8''([^;]+)/i);
  if (encodedMatch?.[1]) {
    return decodeURIComponent(encodedMatch[1]);
  }

  const basicMatch = contentDisposition.match(/filename="?([^"]+)"?/i);
  if (basicMatch?.[1]) {
    return basicMatch[1];
  }

  return 'report.pdf';
}

async function parseError(response) {
  const text = await response.text();
  if (!text) {
    throw new ApiError(`Request failed with status ${response.status}`, response.status, null);
  }

  let parsed = text;
  try {
    parsed = JSON.parse(text);
  } catch {
    parsed = text;
  }

  const detail =
    parsed && typeof parsed === 'object'
      ? parsed.detail ?? parsed
      : parsed;
  const message =
    typeof detail === 'string'
      ? detail
      : `Request failed with status ${response.status}`;
  throw new ApiError(message, response.status, detail);
}

function downloadBlob(blob, filename) {
  const url = window.URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  window.URL.revokeObjectURL(url);
}

export async function generateReport(payload) {
  const response = await fetch(new URL('/api/reports/generate', API_BASE_URL), {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    await parseError(response);
  }

  const blob = await response.blob();
  const filename = parseFilename(response.headers.get('content-disposition'));
  downloadBlob(blob, filename);

  return {
    ok: true,
    filename,
  };
}
