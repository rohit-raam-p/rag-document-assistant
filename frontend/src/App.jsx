import { useCallback, useState } from 'react';
import ChatInterface from './components/ChatInterface.jsx';
import DocumentList from './components/DocumentList.jsx';
import DocumentUpload from './components/DocumentUpload.jsx';
import HealthStatus from './components/HealthStatus.jsx';

/**
 * Routing placeholder: two top-level views switched by local state.
 *
 * Decision: no router dependency yet. Phase 1 has two views and no deep-link
 * requirement; adding react-router-dom can happen when routes need URLs.
 * `APP_VIEWS` / `activeView` below is the single seam to swap in real routing.
 */
const APP_VIEWS = /** @type {const} */ ([
  { id: 'chat', label: 'Ask questions' },
  { id: 'documents', label: 'Documents' },
]);

export default function App() {
  const [activeView, setActiveView] = useState('chat');
  // Bumped after an upload so DocumentList refetches without prop drilling.
  const [documentsRefreshKey, setDocumentsRefreshKey] = useState(0);

  const handleUploaded = useCallback(() => {
    setDocumentsRefreshKey((key) => key + 1);
  }, []);

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-4 px-4 py-4">
          <div>
            <h1 className="text-lg font-semibold text-slate-900">RAG Document Assistant</h1>
            <p className="text-sm text-slate-500">Upload PDFs and ask questions with cited answers.</p>
          </div>
          <HealthStatus />
        </div>
        <nav
          className="mx-auto flex max-w-5xl gap-6 px-4"
          aria-label="Primary"
        >
          {APP_VIEWS.map((view) => {
            const isActive = activeView === view.id;
            return (
              <button
                key={view.id}
                type="button"
                onClick={() => setActiveView(view.id)}
                aria-current={isActive ? 'page' : undefined}
                className={`-mb-px border-b-2 px-1 pb-3 text-sm font-medium transition-colors ${
                  isActive
                    ? 'border-brand-600 text-brand-700'
                    : 'border-transparent text-slate-500 hover:border-slate-300 hover:text-slate-700'
                }`}
              >
                {view.label}
              </button>
            );
          })}
        </nav>
      </header>

      <main className="mx-auto max-w-5xl px-4 py-6">
        {activeView === 'chat' && <ChatInterface />}

        {activeView === 'documents' && (
          <div className="space-y-6">
            <DocumentUpload onUploaded={handleUploaded} />
            <DocumentList refreshKey={documentsRefreshKey} />
          </div>
        )}
      </main>

      <footer className="mx-auto max-w-5xl px-4 pb-6 pt-2 text-xs text-slate-400">
        Phase 1 skeleton — API base URL is configured via <code>VITE_API_BASE_URL</code>.
      </footer>
    </div>
  );
}
