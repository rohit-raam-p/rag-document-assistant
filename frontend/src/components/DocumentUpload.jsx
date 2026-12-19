import { useEffect, useRef, useState } from 'react';
import { describeApiError, uploadDocument } from '../api/client.js';
import { MAX_UPLOAD_BYTES } from '../api/types.js';
import { validatePdfFile } from './documentUploadValidation.js';

/**
 * Upload form for POST /api/v1/documents/upload (multipart, field `file`).
 *
 * @param {Object} props
 * @param {(document: import('../api/types.js').DocumentResponse) => void} [props.onUploaded]
 */
export default function DocumentUpload({ onUploaded }) {
  const [file, setFile] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const inputRef = useRef(null);
  const abortRef = useRef(null);

  useEffect(() => () => abortRef.current?.abort(), []);

  const handleFileChange = (event) => {
    const nextFile = event.target.files?.[0] ?? null;
    setFile(nextFile);
    setError('');
    setSuccess('');
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (uploading) return;

    const validationMessage = validatePdfFile(file);
    if (validationMessage) {
      setError(validationMessage);
      setSuccess('');
      return;
    }

    setUploading(true);
    setError('');
    setSuccess('');

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const document = await uploadDocument(file, { signal: controller.signal });
      setSuccess(`Uploaded "${document.filename}" (status: ${document.status}).`);
      setFile(null);
      if (inputRef.current) inputRef.current.value = '';
      onUploaded?.(document);
    } catch (err) {
      if (err?.code === 'aborted') return;
      setError(describeApiError(err, 'Upload failed. Please try again.'));
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
      setUploading(false);
    }
  };

  return (
    <section className="card" aria-labelledby="upload-heading">
      <h2 id="upload-heading" className="text-base font-semibold text-slate-900">
        Upload a document
      </h2>
      <p className="mt-1 text-sm text-slate-500">
        PDF only, up to {Math.round(MAX_UPLOAD_BYTES / (1024 * 1024))} MB. Uploaded documents become
        searchable for questions.
      </p>

      <form className="mt-4 space-y-3" onSubmit={handleSubmit} noValidate>
        <div>
          <label className="label" htmlFor="document-file">
            PDF file
          </label>
          <input
            id="document-file"
            ref={inputRef}
            type="file"
            accept=".pdf,application/pdf"
            onChange={handleFileChange}
            disabled={uploading}
            className="block w-full cursor-pointer rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-700 file:mr-3 file:rounded file:border-0 file:bg-brand-50 file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-brand-700 hover:file:bg-brand-100 disabled:cursor-not-allowed disabled:opacity-60"
          />
          {file && (
            <p className="mt-1 text-xs text-slate-500">
              Selected: {file.name} · {(file.size / 1024).toFixed(1)} KB
            </p>
          )}
        </div>

        <div className="flex items-center gap-3">
          <button type="submit" className="btn-primary" disabled={uploading || !file}>
            {uploading ? 'Uploading…' : 'Upload'}
          </button>
          {uploading && (
            <span className="text-sm text-slate-500" role="status" aria-live="polite">
              Uploading and registering document…
            </span>
          )}
        </div>

        {error && (
          <p
            className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700"
            role="alert"
          >
            {error}
          </p>
        )}
        {success && (
          <p
            className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700"
            role="status"
          >
            {success}
          </p>
        )}
      </form>
    </section>
  );
}
