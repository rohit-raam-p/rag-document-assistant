import { useCallback, useEffect, useRef, useState } from 'react';
import { deleteDocument, describeApiError, listDocuments } from '../api/client.js';
import { DOCUMENT_STATUSES } from '../api/types.js';

const STATUS_BADGE_CLASSES = {
  [DOCUMENT_STATUSES.UPLOADED]: 'bg-slate-100 text-slate-700 border-slate-200',
  [DOCUMENT_STATUSES.PROCESSING]: 'bg-amber-50 text-amber-700 border-amber-200',
  [DOCUMENT_STATUSES.COMPLETED]: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  [DOCUMENT_STATUSES.FAILED]: 'bg-red-50 text-red-700 border-red-200',
};

/** @param {string} value */
function formatTimestamp(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

/**
 * Lists documents from GET /api/v1/documents and supports deletion via
 * DELETE /api/v1/documents/{id}.
 *
 * @param {Object} props
 * @param {number} [props.refreshKey] - change this value to force a refetch
 */
export default function DocumentList({ refreshKey = 0 }) {
  const [documents, setDocuments] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [deletingId, setDeletingId] = useState(null);
  const [confirmingId, setConfirmingId] = useState(null);
  // Monotonic request id: only the latest load may write state, so an aborted
  // or out-of-order response cannot clobber newer results.
  const requestIdRef = useRef(0);

  const load = useCallback(async (signal) => {
    const requestId = ++requestIdRef.current;
    setLoading(true);
    setError('');
    try {
      const data = await listDocuments({ signal });
      if (requestId !== requestIdRef.current) return;
      setDocuments(data.documents);
      setTotal(data.total);
    } catch (err) {
      if (err?.code === 'aborted' || requestId !== requestIdRef.current) return;
      setDocuments([]);
      setTotal(0);
      setError(describeApiError(err, 'Could not load documents.'));
    } finally {
      if (requestId === requestIdRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [load, refreshKey]);

  const handleDelete = async (documentId) => {
    setDeletingId(documentId);
    setError('');
    try {
      const result = await deleteDocument(documentId);
      if (!result.deleted) {
        setError('The backend reported that the document was not deleted.');
        return;
      }
      setConfirmingId(null);
      await load();
    } catch (err) {
      if (err?.code !== 'aborted') {
        setError(describeApiError(err, 'Could not delete the document.'));
      }
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <section className="card" aria-labelledby="documents-heading">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="documents-heading" className="text-base font-semibold text-slate-900">
            Documents
          </h2>
          <p className="mt-1 text-sm text-slate-500">
            {loading ? 'Loading…' : `${total} document${total === 1 ? '' : 's'} indexed`}
          </p>
        </div>
        <button
          type="button"
          className="btn-secondary"
          onClick={() => load()}
          disabled={loading}
        >
          {loading ? 'Refreshing…' : 'Refresh'}
        </button>
      </div>

      {error && (
        <p
          className="mt-4 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700"
          role="alert"
        >
          {error}
        </p>
      )}

      {loading && documents.length === 0 && (
        <ul className="mt-4 space-y-2" aria-hidden="true">
          {[0, 1].map((index) => (
            <li key={index} className="h-14 animate-pulse rounded-md bg-slate-100" />
          ))}
        </ul>
      )}

      {!loading && !error && documents.length === 0 && (
        <p className="mt-4 rounded-md border border-dashed border-slate-300 px-3 py-6 text-center text-sm text-slate-500">
          No documents yet. Upload a PDF to get started.
        </p>
      )}

      {documents.length > 0 && (
        <ul className="mt-4 divide-y divide-slate-100">
          {documents.map((document) => {
            const badgeClass =
              STATUS_BADGE_CLASSES[document.status] ?? 'bg-slate-100 text-slate-700 border-slate-200';
            const isConfirming = confirmingId === document.id;
            const isDeleting = deletingId === document.id;

            return (
              <li key={document.id} className="flex flex-wrap items-start justify-between gap-3 py-3">
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-slate-900" title={document.filename}>
                    {document.filename}
                  </p>
                  <p className="mt-1 text-xs text-slate-500">
                    Uploaded {formatTimestamp(document.created_at)}
                  </p>
                  <p className="mt-1 truncate text-xs text-slate-400" title={document.id}>
                    ID: {document.id}
                  </p>
                </div>

                <div className="flex items-center gap-2">
                  <span
                    className={`rounded-full border px-2 py-0.5 text-xs font-medium ${badgeClass}`}
                  >
                    {document.status}
                  </span>

                  {isConfirming ? (
                    <span className="flex items-center gap-2">
                      <button
                        type="button"
                        className="btn-danger"
                        onClick={() => handleDelete(document.id)}
                        disabled={isDeleting}
                      >
                        {isDeleting ? 'Deleting…' : 'Confirm delete'}
                      </button>
                      <button
                        type="button"
                        className="btn-secondary"
                        onClick={() => setConfirmingId(null)}
                        disabled={isDeleting}
                      >
                        Cancel
                      </button>
                    </span>
                  ) : (
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => setConfirmingId(document.id)}
                      disabled={deletingId !== null}
                    >
                      Delete
                    </button>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
