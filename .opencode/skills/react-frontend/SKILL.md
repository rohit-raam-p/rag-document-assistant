# react-frontend

## Purpose
Build the React + Vite frontend with Tailwind CSS: components, state, routing, and backend API integration. Use when creating or modifying UI screens, API client code, or frontend styling.

## When to use
- Creating new pages or components (upload, chat, citations, health).
- Adding or modifying API client calls to the backend.
- Styling with Tailwind CSS classes.
- Managing frontend state (form state, API loading/error, chat history).

## Recommended implementation patterns
- Vite + React scaffold; components in `frontend/src/components/`, pages in `frontend/src/pages/`.
- API client in `frontend/src/api/` using `fetch` or `axios` with base URL from env (`VITE_API_BASE_URL`); no hardcoded URLs.
- Typed request/response matching backend Pydantic schemas (shared contract).
- React state for form inputs, chat messages, loading/error flags; display errors inline.
- Tailwind utility classes for styling; no inline styles unless dynamic.
- Document upload: `FormData` with file field; chat: POST query with streaming or polling as supported by backend.

## Project conventions
- Code lives in `frontend/`; entry `frontend/index.html`, `frontend/src/main.jsx`.
- Components named in PascalCase; one component per file.
- API base URL and feature flags via `VITE_*` env variables; example `.env.example` only (no real values).
- Citation display component renders chunk text + document source + page.

## Common failure modes
- CORS errors when frontend calls backend; ensure backend `CORSMiddleware` allows frontend origin.
- API base URL mismatch between dev and production; use env variable.
- Unhandled promise rejections from failed API calls; wrap in try/catch and set error state.
- Large file upload blocking UI; handle in background or show progress.

## Verification requirements
- `npm run dev` (or configured dev command) starts without errors.
- Document upload and chat forms submit to backend API contract endpoints.
- Loading and error states displayed correctly in UI.
- Citations from retrieval results render with source and page.

## Security considerations
- No secrets, API keys, or credentials in frontend source or `VITE_*` env values exposed to browser.
- Sanitize user-generated content before rendering (prevent XSS in chat/citations).
- Validate API responses before rendering; do not trust backend output blindly.
- Do not store authentication tokens in localStorage without evaluating risk; prefer httpOnly cookies if auth added.
