# Frontend/Backend Communication Contract

**Owner:** frontend agent (with backend contract)<br>
**Status:** Authoritative for Phase 1<br>

## Transport
- React + Vite frontend communicates with FastAPI over REST (HTTP)
- Base URL configured via `VITE_API_BASE_URL` environment variable
- No privileged Supabase or LLM credentials in frontend source
- No secrets or API keys in frontend source or `VITE_*` env values exposed to browser

## Endpoints Used

| Frontend Action | Method | Path | Body | Response |
|-----------------|--------|------|------|----------|
| Health check | GET | `/health` | None | `HealthResponse` |
| Upload document | POST | `/api/v1/documents/upload` | multipart/form-data (file) | `DocumentResponse` |
| List documents | GET | `/api/v1/documents` | None | `DocumentListResponse` |
| Get document | GET | `/api/v1/documents/{id}` | None | `DocumentResponse` |
| Delete document | DELETE | `/api/v1/documents/{id}` | None | `DocumentDeleteResponse` |
| Ask question | POST | `/api/v1/chat/ask` | `ChatAskRequest` (JSON) | `ChatAskResponse` |

## Chat Response Display
Chat responses must include and display:
- `answer`: string
- `status`: "ok" \| "no_context" \| "error"
- `sources`: array of `{ document_id, document_filename, page_number, chunk_index, content }`

## Error Handling
- Display API error messages inline (not stack traces)
- Handle loading states for all async operations
- Handle network failures gracefully

## Implementation Notes
- React + Vite + Tailwind CSS
- PascalCase components; one component per file
- API client in `frontend/src/api/` using `fetch` or `axios`
- Request/response types match backend Pydantic schemas
