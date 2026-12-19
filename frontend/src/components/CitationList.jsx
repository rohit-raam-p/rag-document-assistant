/**
 * Renders retrieval citations for a chat answer.
 *
 * Content is rendered as React text nodes (auto-escaped), never through
 * dangerouslySetInnerHTML, so document text cannot inject markup.
 *
 * @param {Object} props
 * @param {import('../api/types.js').CitationSource[]} props.sources
 */
export default function CitationList({ sources }) {
  if (!Array.isArray(sources) || sources.length === 0) return null;

  return (
    <div className="mt-3">
      <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
        Sources ({sources.length})
      </h4>
      <ol className="mt-2 space-y-2">
        {sources.map((source, index) => (
          <li
            key={`${source.document_id}-${source.chunk_index}-${index}`}
            className="rounded-md border border-slate-200 bg-slate-50 p-3"
          >
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
              <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-brand-100 px-1.5 font-semibold text-brand-700">
                {index + 1}
              </span>
              <span className="truncate font-medium text-slate-800" title={source.document_filename}>
                {source.document_filename}
              </span>
              <span className="text-slate-400">·</span>
              <span>page {source.page_number}</span>
              <span className="text-slate-400">·</span>
              <span>chunk {source.chunk_index}</span>
            </div>
            <p className="mt-2 whitespace-pre-wrap break-words text-sm text-slate-700">
              {source.content}
            </p>
          </li>
        ))}
      </ol>
    </div>
  );
}
