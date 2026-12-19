/**
 * API client for the RAG document assistant backend.
 *
 * Contract: docs/api/API_CONTRACT.md + docs/frontend/FRONTEND_CONTRACT.md
 *
 * Decisions:
 * - Uses the built-in `fetch` API (no axios dependency). It handles JSON and
 *   multipart/FormData natively and keeps the browser bundle small.
 * - The base URL comes exclusively from `import.meta.env.VITE_API_BASE_URL`
 *   (no hardcoded fallback URL). If it is missing, calls fail fast with a
 *   clear, user-displayable configuration error instead of silently hitting
 *   the wrong origin.
 * - Errors are normalised into a single `ApiError` carrying the backend error
 *   shape `{error, code, detail, request_id}` plus transport-level codes
 *   (`network_error`, `timeout`, `aborted`, `missing_config`,
 *   `invalid_response`). The UI only ever renders `error.message`/`detail` as
 *   plain text, never stack traces.
 * - Responses are validated against the contract schemas before being
 *   returned to components.
 */

import {
  isChatAskResponse,
  isDocumentDeleteResponse,
  isDocumentListResponse,
  isDocumentResponse,
  isHealthResponse,
} from './types.js';

const API_PREFIX = '/api/v1';
const DEFAULT_TIMEOUT_MS = 30_000;
const UPLOAD_TIMEOUT_MS = 120_000;

/**
 * Normalised API/transport error. `message` is safe to show to end users.
 */
export class ApiError extends Error {
  /**
   * @param {Object} args
   * @param {string} args.message
   * @param {string} [args.code]
   * @param {string} [args.detail]
   * @param {string} [args.requestId]
   * @param {number | null} [args.status]
   */
  constructor({ message, code = 'unknown_error', detail = '', requestId = '', status = null }) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.detail = detail;
    this.requestId = requestId;
    this.status = status;
  }
}

/**
 * Read `VITE_API_BASE_URL` and strip trailing slashes.
 * Throws an `ApiError` when the variable is not configured.
 * @returns {string}
 */
export function getApiBaseUrl() {
  const raw = (import.meta.env?.VITE_API_BASE_URL ?? '').trim();
  if (!raw) {
    throw new ApiError({
      message:
        'API base URL is not configured. Set VITE_API_BASE_URL in frontend/.env (see .env.example).',
      code: 'missing_config',
    });
  }
  return raw.replace(/\/+$/, '');
}

/**
 * Coerce arbitrary backend error bodies into a readable string.
 * @param {unknown} body
 * @returns {string}
 */
function describeErrorBody(body) {
  if (!body) return '';
  if (typeof body === 'string') return body;
  if (typeof body === 'object') {
    const record = /** @type {Record<string, unknown>} */ (body);
    if (typeof record.detail === 'string') return record.detail;
    if (typeof record.error === 'string') return record.error;
    if (typeof record.message === 'string') return record.message;
    // FastAPI 422 validation errors arrive as `detail: [{loc, msg, type}, ...]`.
    if (Array.isArray(record.detail)) {
      const parts = record.detail
        .map((item) =>
          item && typeof item === 'object' && typeof item.msg === 'string'
            ? item.msg
            : null
        )
        .filter(Boolean);
      if (parts.length > 0) return parts.join('; ');
    }
    try {
      return JSON.stringify(body);
    } catch {
      return '';
    }
  }
  return String(body);
}

/**
 * Parse a response body as JSON, returning `null` when empty or not JSON.
 * @param {Response} response
 * @returns {Promise<unknown>}
 */
async function safeReadJson(response) {
  try {
    const text = await response.text();
    if (!text) return null;
    return JSON.parse(text);
  } catch {
    return null;
  }
}

/**
 * Low-level fetch wrapper: resolves the base URL, applies a timeout and an
 * optional external AbortSignal, normalises errors, and returns parsed JSON.
 *
 * @param {string} path - path beginning with '/' (e.g. '/health')
 * @param {Object} [options]
 * @param {'GET'|'POST'|'DELETE'} [options.method]
 * @param {RequestInit['body']} [options.body]
 * @param {Record<string, string>} [options.headers]
 * @param {AbortSignal} [options.signal] - caller-owned cancellation (e.g. on unmount)
 * @param {number} [options.timeoutMs]
 * @returns {Promise<unknown>}
 */
async function request(path, { method = 'GET', body, headers, signal, timeoutMs = DEFAULT_TIMEOUT_MS } = {}) {
  const baseUrl = getApiBaseUrl();
  const controller = new AbortController();
  let timedOut = false;

  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  const onExternalAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) controller.abort();
    else signal.addEventListener('abort', onExternalAbort, { once: true });
  }

  try {
    /** @type {Response} */
    let response;
    try {
      response = await fetch(`${baseUrl}${path}`, {
        method,
        body,
        headers,
        signal: controller.signal,
        // Never send cookies/credentials cross-origin; the API is stateless here.
        credentials: 'omit',
        mode: 'cors',
      });
    } catch (err) {
      if (err?.name === 'AbortError') {
        if (timedOut) {
          throw new ApiError({
            message: `The request to ${path} timed out after ${Math.round(timeoutMs / 1000)}s.`,
            code: 'timeout',
          });
        }
        throw new ApiError({ message: 'The request was cancelled.', code: 'aborted' });
      }
      throw new ApiError({
        message:
          'Could not reach the backend API. Check that the server is running and that CORS allows this origin.',
        code: 'network_error',
        detail: err?.message ?? '',
      });
    }

    const payload = await safeReadJson(response);

    if (!response.ok) {
      const record = payload && typeof payload === 'object' ? /** @type {Record<string, unknown>} */ (payload) : {};
      const detail = describeErrorBody(payload);
      const status = response.status;
      throw new ApiError({
        message: detail || `Request failed with HTTP ${status}.`,
        code: typeof record.code === 'string' ? record.code : `http_${status}`,
        detail,
        requestId: typeof record.request_id === 'string' ? record.request_id : '',
        status,
      });
    }

    if (response.status === 204) return null;
    if (payload === null) {
      throw new ApiError({
        message: 'The API returned an empty or non-JSON response.',
        code: 'invalid_response',
        status: response.status,
      });
    }
    return payload;
  } finally {
    clearTimeout(timer);
    if (signal) signal.removeEventListener('abort', onExternalAbort);
  }
}

/**
 * @param {unknown} payload
 * @param {(value: unknown) => boolean} guard
 * @param {string} label
 */
function ensureShape(payload, guard, label) {
  if (!guard(payload)) {
    throw new ApiError({
      message: `The API returned a malformed ${label} payload.`,
      code: 'invalid_response',
    });
  }
  return payload;
}

/**
 * GET /health
 * @param {Object} [opts]
 * @param {AbortSignal} [opts.signal]
 * @returns {Promise<import('./types.js').HealthResponse>}
 */
export async function getHealth({ signal } = {}) {
  const payload = await request('/health', { signal, timeoutMs: 10_000 });
  return /** @type {import('./types.js').HealthResponse} */ (
    ensureShape(payload, isHealthResponse, 'HealthResponse')
  );
}

/**
 * POST /api/v1/documents/upload (multipart/form-data, field name `file`)
 * @param {File} file
 * @param {Object} [opts]
 * @param {AbortSignal} [opts.signal]
 * @returns {Promise<import('./types.js').DocumentResponse>}
 */
export async function uploadDocument(file, { signal } = {}) {
  const formData = new FormData();
  formData.append('file', file, file.name);
  // Do not set Content-Type manually: the browser must add the multipart boundary.
  const payload = await request(`${API_PREFIX}/documents/upload`, {
    method: 'POST',
    body: formData,
    signal,
    timeoutMs: UPLOAD_TIMEOUT_MS,
  });
  return /** @type {import('./types.js').DocumentResponse} */ (
    ensureShape(payload, isDocumentResponse, 'DocumentResponse')
  );
}

/**
 * GET /api/v1/documents
 * @param {Object} [opts]
 * @param {AbortSignal} [opts.signal]
 * @returns {Promise<import('./types.js').DocumentListResponse>}
 */
export async function listDocuments({ signal } = {}) {
  const payload = await request(`${API_PREFIX}/documents`, { signal });
  return /** @type {import('./types.js').DocumentListResponse} */ (
    ensureShape(payload, isDocumentListResponse, 'DocumentListResponse')
  );
}

/**
 * GET /api/v1/documents/{document_id}
 * @param {string} documentId
 * @param {Object} [opts]
 * @param {AbortSignal} [opts.signal]
 * @returns {Promise<import('./types.js').DocumentResponse>}
 */
export async function getDocument(documentId, { signal } = {}) {
  const payload = await request(`${API_PREFIX}/documents/${encodeURIComponent(documentId)}`, { signal });
  return /** @type {import('./types.js').DocumentResponse} */ (
    ensureShape(payload, isDocumentResponse, 'DocumentResponse')
  );
}

/**
 * DELETE /api/v1/documents/{document_id}
 * @param {string} documentId
 * @param {Object} [opts]
 * @param {AbortSignal} [opts.signal]
 * @returns {Promise<import('./types.js').DocumentDeleteResponse>}
 */
export async function deleteDocument(documentId, { signal } = {}) {
  const payload = await request(`${API_PREFIX}/documents/${encodeURIComponent(documentId)}`, {
    method: 'DELETE',
    signal,
  });
  return /** @type {import('./types.js').DocumentDeleteResponse} */ (
    ensureShape(payload, isDocumentDeleteResponse, 'DocumentDeleteResponse')
  );
}

/**
 * POST /api/v1/chat/ask
 * @param {import('./types.js').ChatAskRequest} askRequest
 * @param {Object} [opts]
 * @param {AbortSignal} [opts.signal]
 * @returns {Promise<import('./types.js').ChatAskResponse>}
 */
export async function askQuestion(askRequest, { signal } = {}) {
  const question = typeof askRequest?.question === 'string' ? askRequest.question.trim() : '';
  if (!question) {
    throw new ApiError({ message: 'Please enter a question before asking.', code: 'invalid_input' });
  }
  /** @type {{question: string, document_ids?: string[]}} */
  const body = { question };
  if (Array.isArray(askRequest.document_ids) && askRequest.document_ids.length > 0) {
    body.document_ids = askRequest.document_ids;
  }

  const payload = await request(`${API_PREFIX}/chat/ask`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
    timeoutMs: 60_000,
  });
  return /** @type {import('./types.js').ChatAskResponse} */ (
    ensureShape(payload, isChatAskResponse, 'ChatAskResponse')
  );
}

/**
 * Build a plain-text, user-displayable message from an unknown error value.
 * Appends the backend `request_id` when present so users can quote it when
 * reporting a failure (the backend exposes `X-Request-ID` for correlation).
 *
 * @param {unknown} error
 * @param {string} [fallback]
 * @returns {string}
 */
export function describeApiError(error, fallback = 'Something went wrong. Please try again.') {
  const message = typeof error?.message === 'string' && error.message ? error.message : fallback;
  const requestId = typeof error?.requestId === 'string' ? error.requestId : '';
  return requestId ? `${message} (request ID: ${requestId})` : message;
}

export default {
  getHealth,
  uploadDocument,
  listDocuments,
  getDocument,
  deleteDocument,
  askQuestion,
  getApiBaseUrl,
  describeApiError,
  ApiError,
};
