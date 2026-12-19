/**
 * Frontend type definitions and runtime guards.
 *
 * These mirror the backend Pydantic v2 schemas in docs/api/API_CONTRACT.md.
 * The JSDoc typedefs give editor/type-checking support in plain JS; the guard
 * functions validate API payloads at runtime before the UI renders them
 * (see docs/frontend/FRONTEND_CONTRACT.md -> "Error Handling").
 */

/**
 * @typedef {Object} HealthResponse
 * @property {string} status   - expected "ok"
 * @property {string} version
 */

/**
 * @typedef {'uploaded' | 'processing' | 'completed' | 'failed'} DocumentStatus
 */

/**
 * @typedef {Object} DocumentResponse
 * @property {string} id            - UUID
 * @property {string} filename
 * @property {string} file_path
 * @property {DocumentStatus | string} status
 * @property {string} created_at    - ISO-8601 datetime
 * @property {string} updated_at    - ISO-8601 datetime
 */

/**
 * @typedef {Object} DocumentListResponse
 * @property {DocumentResponse[]} documents
 * @property {number} total
 */

/**
 * @typedef {Object} DocumentDeleteResponse
 * @property {string} id      - UUID
 * @property {boolean} deleted
 */

/**
 * @typedef {Object} ChatAskRequest
 * @property {string} question                    - min 1 char
 * @property {string[] | null} [document_ids]     - optional UUID scope
 */

/**
 * @typedef {'ok' | 'no_context' | 'error'} ChatStatus
 */

/**
 * @typedef {Object} CitationSource
 * @property {string} document_id       - UUID
 * @property {string} document_filename
 * @property {number} page_number
 * @property {number} chunk_index
 * @property {string} content           - snippet
 */

/**
 * @typedef {Object} ChatAskResponse
 * @property {string} answer
 * @property {ChatStatus | string} status
 * @property {CitationSource[]} sources
 */

/**
 * @typedef {Object} ApiErrorPayload
 * @property {string} error
 * @property {string} code
 * @property {string} detail
 * @property {string} request_id     - UUID
 */

/** @type {Readonly<Record<string, string>>} */
export const CHAT_STATUSES = Object.freeze({
  OK: 'ok',
  NO_CONTEXT: 'no_context',
  ERROR: 'error',
});

/** @type {Readonly<Record<string, string>>} */
export const DOCUMENT_STATUSES = Object.freeze({
  UPLOADED: 'uploaded',
  PROCESSING: 'processing',
  COMPLETED: 'completed',
  FAILED: 'failed',
});

/** PDF content type used for the upload form part. */
export const PDF_MIME_TYPE = 'application/pdf';

/**
 * Client-side upload guard for immediate feedback. Mirrors the backend default
 * `MAX_UPLOAD_SIZE_MB = 20` (backend/app/core/config.py). The backend limit is
 * configurable and remains authoritative: if it is lowered, the API's 413
 * error is surfaced inline by the upload form.
 */
export const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;

/** @param {unknown} value */
const isObject = (value) =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

/** @param {unknown} value */
const isString = (value) => typeof value === 'string';

/** @param {unknown} value */
const isFiniteNumber = (value) =>
  typeof value === 'number' && Number.isFinite(value);

/** @param {Record<string, unknown>} obj @param {string} key */
const hasString = (obj, key) => isString(obj[key]);

/**
 * @param {unknown} value
 * @returns {value is HealthResponse}
 */
export function isHealthResponse(value) {
  return isObject(value) && hasString(value, 'status') && hasString(value, 'version');
}

/**
 * @param {unknown} value
 * @returns {value is DocumentResponse}
 */
export function isDocumentResponse(value) {
  return (
    isObject(value) &&
    hasString(value, 'id') &&
    hasString(value, 'filename') &&
    hasString(value, 'file_path') &&
    hasString(value, 'status') &&
    hasString(value, 'created_at') &&
    hasString(value, 'updated_at')
  );
}

/**
 * @param {unknown} value
 * @returns {value is DocumentListResponse}
 */
export function isDocumentListResponse(value) {
  return (
    isObject(value) &&
    Array.isArray(value.documents) &&
    value.documents.every(isDocumentResponse) &&
    isFiniteNumber(value.total)
  );
}

/**
 * @param {unknown} value
 * @returns {value is DocumentDeleteResponse}
 */
export function isDocumentDeleteResponse(value) {
  return (
    isObject(value) &&
    hasString(value, 'id') &&
    typeof value.deleted === 'boolean'
  );
}

/**
 * @param {unknown} value
 * @returns {value is CitationSource}
 */
export function isCitationSource(value) {
  return (
    isObject(value) &&
    hasString(value, 'document_id') &&
    hasString(value, 'document_filename') &&
    isFiniteNumber(value.page_number) &&
    isFiniteNumber(value.chunk_index) &&
    hasString(value, 'content')
  );
}

/**
 * @param {unknown} value
 * @returns {value is ChatAskResponse}
 */
export function isChatAskResponse(value) {
  return (
    isObject(value) &&
    hasString(value, 'answer') &&
    hasString(value, 'status') &&
    Array.isArray(value.sources) &&
    value.sources.every(isCitationSource)
  );
}
