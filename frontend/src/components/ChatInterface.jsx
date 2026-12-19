import { useEffect, useRef, useState } from 'react';
import { askQuestion, describeApiError } from '../api/client.js';
import { CHAT_STATUSES } from '../api/types.js';
import CitationList from './CitationList.jsx';

let messageCounter = 0;
const nextMessageId = () => `msg-${++messageCounter}`;

/** Mirrors backend ChatAskRequest.question max_length (backend/app/schemas/chat.py). */
const MAX_QUESTION_LENGTH = 2000;

const STATUS_BADGES = {
  [CHAT_STATUSES.OK]: { label: 'Answered', className: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  [CHAT_STATUSES.NO_CONTEXT]: {
    label: 'No matching context',
    className: 'bg-amber-50 text-amber-700 border-amber-200',
  },
  [CHAT_STATUSES.ERROR]: { label: 'Error', className: 'bg-red-50 text-red-700 border-red-200' },
};

/**
 * @typedef {Object} ChatMessage
 * @property {string} id
 * @property {'user' | 'assistant'} role
 * @property {string} content
 * @property {string} [status]
 * @property {import('../api/types.js').CitationSource[]} [sources]
 */

/**
 * Chat Q&A against POST /api/v1/chat/ask. Displays the answer, the response
 * status and the cited sources for every assistant turn.
 */
export default function ChatInterface() {
  const [question, setQuestion] = useState('');
  /** @type {[ChatMessage[], React.Dispatch<React.SetStateAction<ChatMessage[]>>]} */
  const [messages, setMessages] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const abortRef = useRef(null);
  const endOfMessagesRef = useRef(null);

  useEffect(() => () => abortRef.current?.abort(), []);

  useEffect(() => {
    // Guarded: jsdom (Vitest) does not implement scrollIntoView.
    endOfMessagesRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'end' });
  }, [messages, loading]);

  const handleSubmit = async (event) => {
    event.preventDefault();
    const trimmed = question.trim();
    if (!trimmed || loading) return;

    const userMessage = { id: nextMessageId(), role: 'user', content: trimmed };
    setMessages((previous) => [...previous, userMessage]);
    setQuestion('');
    setError('');
    setLoading(true);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const response = await askQuestion({ question: trimmed }, { signal: controller.signal });
      setMessages((previous) => [
        ...previous,
        {
          id: nextMessageId(),
          role: 'assistant',
          content: response.answer || '(The assistant returned an empty answer.)',
          status: response.status,
          sources: response.sources,
        },
      ]);
    } catch (err) {
      if (err?.code === 'aborted') return;
      setError(describeApiError(err, 'The question could not be answered. Please try again.'));
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
      setLoading(false);
    }
  };

  const handleKeyDown = (event) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  };

  return (
    <section className="card flex min-h-[28rem] flex-col" aria-labelledby="chat-heading">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="chat-heading" className="text-base font-semibold text-slate-900">
            Ask your documents
          </h2>
          <p className="mt-1 text-sm text-slate-500">
            Answers are grounded in your uploaded documents and include cited sources.
          </p>
        </div>
        {messages.length > 0 && (
          <button
            type="button"
            className="btn-secondary"
            onClick={() => {
              setMessages([]);
              setError('');
            }}
            disabled={loading}
          >
            Clear conversation
          </button>
        )}
      </div>

      <div className="mt-4 flex-1 space-y-4" aria-live="polite" aria-busy={loading}>
        {messages.length === 0 && !loading && (
          <p className="rounded-md border border-dashed border-slate-300 px-3 py-8 text-center text-sm text-slate-500">
            Ask a question about your documents — for example, “What are the main conclusions?”
          </p>
        )}

        {messages.map((message) => {
          if (message.role === 'user') {
            return (
              <div key={message.id} className="flex justify-end">
                <div className="max-w-[85%] rounded-lg rounded-br-none bg-brand-600 px-4 py-2 text-sm text-white">
                  <p className="whitespace-pre-wrap break-words">{message.content}</p>
                </div>
              </div>
            );
          }

          const badge = STATUS_BADGES[message.status] ?? {
            label: message.status || 'unknown',
            className: 'bg-slate-100 text-slate-700 border-slate-200',
          };

          return (
            <div key={message.id} className="flex justify-start">
              <div className="max-w-[90%] rounded-lg rounded-bl-none border border-slate-200 bg-white px-4 py-3 shadow-sm">
                <span
                  className={`mb-2 inline-block rounded-full border px-2 py-0.5 text-xs font-medium ${badge.className}`}
                >
                  {badge.label}
                </span>
                <p className="whitespace-pre-wrap break-words text-sm text-slate-800">
                  {message.content}
                </p>
                <CitationList sources={message.sources ?? []} />
              </div>
            </div>
          );
        })}

        {loading && (
          <div className="flex justify-start">
            <div className="rounded-lg border border-slate-200 bg-white px-4 py-3 text-sm text-slate-500 shadow-sm">
              Searching documents…
            </div>
          </div>
        )}
        <div ref={endOfMessagesRef} />
      </div>

      {error && (
        <p
          className="mt-4 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700"
          role="alert"
        >
          {error}
        </p>
      )}

      <form className="mt-4 border-t border-slate-100 pt-4" onSubmit={handleSubmit}>
        <label className="label" htmlFor="chat-question">
          Your question
        </label>
        <div className="flex items-end gap-2">
          <textarea
            id="chat-question"
            className="input min-h-[3rem] resize-y"
            rows={2}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={handleKeyDown}
            maxLength={MAX_QUESTION_LENGTH}
            placeholder="Ask something about your documents…"
            disabled={loading}
            aria-describedby="chat-hint"
          />
          <button type="submit" className="btn-primary h-10" disabled={loading || !question.trim()}>
            {loading ? 'Asking…' : 'Ask'}
          </button>
        </div>
        <p id="chat-hint" className="mt-1 text-xs text-slate-400">
          Enter to send · Shift+Enter for a new line · {question.length}/{MAX_QUESTION_LENGTH}
        </p>
      </form>
    </section>
  );
}
