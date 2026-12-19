import { useCallback, useEffect, useRef, useState } from 'react';
import { getHealth } from '../api/client.js';

/** Health is polled so the header reflects backend availability without a reload. */
const POLL_INTERVAL_MS = 30_000;

/**
 * Calls GET /health and renders backend availability.
 */
export default function HealthStatus() {
  const [health, setHealth] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const abortRef = useRef(null);

  const check = useCallback(async () => {
    // Cancel any in-flight check before starting a new one.
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    try {
      const data = await getHealth({ signal: controller.signal });
      setHealth(data);
      setError('');
    } catch (err) {
      if (err?.code === 'aborted') return;
      setHealth(null);
      setError(err?.message || 'Unable to reach the API.');
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    check();
    const intervalId = window.setInterval(check, POLL_INTERVAL_MS);
    return () => {
      window.clearInterval(intervalId);
      abortRef.current?.abort();
    };
  }, [check]);

  const isUp = Boolean(health) && !error;

  let dotClass = 'bg-slate-400';
  if (loading && !health) dotClass = 'bg-slate-400 animate-pulse';
  else if (isUp) dotClass = 'bg-emerald-500';
  else if (error) dotClass = 'bg-red-500';

  // Keep showing the last known state while a background re-check is running.
  let label = 'Checking API…';
  if (isUp) label = `API ${health.status} · v${health.version}`;
  else if (error) label = 'API unreachable';

  return (
    <div className="flex items-center gap-2">
      <span
        className="inline-flex items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-700"
        role="status"
        aria-live="polite"
        title={error || 'Backend health endpoint'}
      >
        <span className={`h-2 w-2 rounded-full ${dotClass}`} aria-hidden="true" />
        {label}
      </span>
      <button
        type="button"
        onClick={check}
        disabled={loading}
        className="rounded-md px-2 py-1 text-xs font-medium text-slate-500 hover:bg-slate-100 hover:text-slate-700 disabled:opacity-60"
      >
        {loading ? 'Checking…' : 'Recheck'}
      </button>
    </div>
  );
}
