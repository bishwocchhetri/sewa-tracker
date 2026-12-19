// API client: in-memory access token, automatic refresh on 401, safe retries, downloads and uploads.
const API_BASE = '/api/v1';

let accessToken = null;
let refreshing = null;

export class ApiError extends Error {
  constructor(status, data = {}, meta = {}) {
    super(data.detail || data.message || `Request failed (${status})`);
    this.name = 'ApiError';
    this.status = status;
    this.code = data.code || (status === 0 ? 'NETWORK_ERROR' : 'ERROR');
    this.detail = data.detail || '';
    this.errors = data.errors || {};
    this.meta = meta;
  }
}

export function setAccessToken(token) { accessToken = token || null; }
export function getAccessToken() { return accessToken; }
export function clearAccessToken() { accessToken = null; }

export function getCookie(name) {
  const match = document.cookie.match(new RegExp(`(?:^|; )${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : '';
}
export function getCsrf() { return getCookie('sewa_csrf'); }

export function qs(params = {}) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '' || value === false) return;
    search.set(key, value === true ? 'true' : String(value));
  });
  const text = search.toString();
  return text ? `?${text}` : '';
}

export function newIdempotencyKey(prefix = 'web') {
  const random = (crypto.randomUUID && crypto.randomUUID()) || `${Date.now()}-${Math.random().toString(16).slice(2)}`;
  return `${prefix}-${random}`;
}

export async function refreshSession() {
  if (refreshing) return refreshing;
  refreshing = (async () => {
    try {
      const response = await fetch(`${API_BASE}/auth/refresh`, {
        method: 'POST', credentials: 'include', headers: { 'X-CSRF-Token': getCsrf() },
      });
      if (!response.ok) { accessToken = null; return null; }
      const data = await response.json();
      accessToken = data.access_token || null;
      return data;
    } catch {
      accessToken = null;
      return null;
    } finally {
      refreshing = null;
    }
  })();
  return refreshing;
}

function buildHeaders(options, hasJsonBody) {
  const headers = { Accept: 'application/json', ...(options.headers || {}) };
  if (hasJsonBody) headers['Content-Type'] = 'application/json';
  if (options.auth !== false && accessToken) headers.Authorization = `Bearer ${accessToken}`;
  if (options.idempotencyKey) headers['Idempotency-Key'] = options.idempotencyKey;
  return headers;
}

async function parseResponse(response) {
  const type = response.headers.get('content-type') || '';
  if (response.status === 204) return null;
  if (type.includes('application/json')) {
    try { return await response.json(); } catch { return null; }
  }
  return await response.text();
}

/**
 * Call the JSON API.
 * @param {string} path - path after /api/v1, e.g. "/requests/mine"
 */
export async function api(path, options = {}) {
  const { method = 'GET', body, auth = true, retry = true, signal } = options;
  const isForm = typeof FormData !== 'undefined' && body instanceof FormData;
  const hasJsonBody = body !== undefined && body !== null && !isForm;
  const url = path.startsWith('/api/') ? path : `${API_BASE}${path}`;
  let response;
  try {
    response = await fetch(url, {
      method, credentials: 'include', signal,
      headers: buildHeaders(options, hasJsonBody),
      body: isForm ? body : (hasJsonBody ? JSON.stringify(body) : undefined),
    });
  } catch (error) {
    if (error && error.name === 'AbortError') throw error;
    // One safe retry for GETs on flaky mobile networks; idempotent submits use Idempotency-Key.
    if (retry && method === 'GET') return api(path, { ...options, retry: false });
    if (retry && options.idempotencyKey && (method === 'POST' || method === 'PUT')) return api(path, { ...options, retry: false });
    throw new ApiError(0, { code: 'NETWORK_ERROR' });
  }

  if (response.status === 401 && auth && retry && !path.startsWith('/auth/login') && !path.startsWith('/auth/register')) {
    const refreshed = await refreshSession();
    if (refreshed && refreshed.access_token) return api(path, { ...options, retry: false });
    window.dispatchEvent(new CustomEvent('sewa:unauthorized'));
  }

  let data = await parseResponse(response);
  if (response.status === 429) {
    const wait = response.headers.get('retry-after');
    throw new ApiError(429, typeof data === 'object' && data ? data : { detail: 'Too many requests' }, { retryAfter: wait });
  }
  if (!response.ok) {
    if (typeof data !== 'object' || data === null) data = { detail: String(data || '') };
    const error = new ApiError(response.status, data, { retryAfter: response.headers.get('retry-after') });
    if (response.status === 428) window.dispatchEvent(new CustomEvent('sewa:password-change-required'));
    throw error;
  }
  return data;
}

export async function apiDownload(path, filename) {
  const url = path.startsWith('/api/') ? path : `${API_BASE}${path}`;
  const doFetch = () => fetch(url, {
    credentials: 'include',
    headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
  });
  let response = await doFetch();
  if (response.status === 401) {
    const refreshed = await refreshSession();
    if (refreshed && refreshed.access_token) response = await doFetch();
  }
  if (!response.ok) {
    let data = {};
    try { data = await response.json(); } catch { /* not json */ }
    throw new ApiError(response.status, data);
  }
  const blob = await response.blob();
  let name = filename;
  if (!name) {
    const disposition = response.headers.get('content-disposition') || '';
    const utf = /filename\*=UTF-8''([^;]+)/i.exec(disposition);
    const plain = /filename="?([^";]+)"?/i.exec(disposition);
    name = utf ? decodeURIComponent(utf[1]) : (plain ? plain[1] : 'download');
  }
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = objectUrl;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(objectUrl), 15000);
}

/** Multipart upload with progress (XMLHttpRequest gives upload progress events). */
export function apiUpload(path, formData, { onProgress } = {}) {
  const url = path.startsWith('/api/') ? path : `${API_BASE}${path}`;
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', url);
    xhr.withCredentials = true;
    if (accessToken) xhr.setRequestHeader('Authorization', `Bearer ${accessToken}`);
    xhr.upload.onprogress = (event) => {
      if (onProgress && event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100));
    };
    xhr.onload = () => {
      let data = {};
      try { data = JSON.parse(xhr.responseText || '{}'); } catch { data = { detail: xhr.responseText }; }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data);
      else reject(new ApiError(xhr.status, data));
    };
    xhr.onerror = () => reject(new ApiError(0, { code: 'NETWORK_ERROR' }));
    xhr.onabort = () => reject(new ApiError(0, { code: 'NETWORK_ERROR' }));
    xhr.send(formData);
  });
}

/** Submit an online gateway form via POST (eSewa / Khalti redirect flows). */
export function postToGateway(action, fields) {
  const form = document.createElement('form');
  form.method = 'POST';
  form.action = action;
  form.style.display = 'none';
  Object.entries(fields || {}).forEach(([key, value]) => {
    const input = document.createElement('input');
    input.type = 'hidden';
    input.name = key;
    input.value = value === null || value === undefined ? '' : String(value);
    form.appendChild(input);
  });
  document.body.appendChild(form);
  form.submit();
}

export async function downloadAndSave(path, filename) {
  return apiDownload(path, filename);
}
