# Backend — FastAPI application

Implements the contract in
`docs/api/API_CONTRACT.md`; configuration keys also honour
`docs/database/SCHEMA_CONTRACT.md` (embedding dimension 384) and
`docs/rag/RAG_WORKFLOW_CONTRACT.md` (response states).

## Layout

```
backend/
├── .env.example              # copy to backend/.env and fill in real values (never commit .env)
├── requirements.txt          # Backend, PostgreSQL, and RAG runtime dependencies
├── requirements-dev.txt      # pytest / httpx / black / sqlglot
└── app/
    ├── __init__.py           # empty (top-level package)
    ├── main.py               # create_app() factory, lifespan, CORS, middleware, router mounting
    ├── errors.py             # APIError + handlers -> {error, code, detail, request_id}
    ├── core/
    │   ├── config.py         # pydantic-settings Settings, get_settings(), validate_runtime_config()
    │   └── middleware.py     # RequestIDMiddleware (pure ASGI), X-Request-ID, access log
    ├── schemas/
    │   ├── common.py         # ErrorResponse
    │   ├── health.py         # HealthResponse
    │   ├── document.py       # DocumentUploadRequest, DocumentResponse, DocumentListResponse,
    │   │                     #   DocumentDeleteResponse, DocumentStatus
    │   └── chat.py           # ChatAskRequest, ChatAskResponse, CitationSource
    └── api/v1/
        ├── router.py         # mounts /documents and /chat
        └── endpoints/
            ├── health.py     # GET /health (+ hidden alias GET /api/v1/health)
            ├── documents.py  # PDF upload / ingestion, list, status, and delete
            └── chat.py       # asynchronous LangGraph retrieval and generation
```

## Configuration

All settings come from the environment (`pydantic-settings`), optionally seeded
from `backend/.env`. **No secret has a default value** — the app refuses to start
if `DATABASE_URL` or `SECRET_KEY` is missing.

| Variable | Required | Default | Notes |
|---|---|---|---|
| `DATABASE_URL` | yes | — | PostgreSQL/pgvector connection string |
| `SECRET_KEY` | yes | — | min 16 chars; generate with `secrets.token_urlsafe(48)` |
| `ENVIRONMENT` | no | `local` | `local`/`development`/`test`/`staging`/`production` |
| `LOG_LEVEL` | no | `INFO` | |
| `BACKEND_CORS_ORIGINS` | no | `http://localhost:5173` | comma-separated or JSON array; trailing slashes stripped |
| `MAX_UPLOAD_SIZE_MB` | no | `20` | 1–200 |
| `ALLOWED_UPLOAD_CONTENT_TYPES` | no | `application/pdf` | comma-separated or JSON array |
| `ALLOWED_UPLOAD_EXTENSIONS` | no | `.pdf` | comma-separated or JSON array |
| `EMBEDDING_MODEL` | no | `sentence-transformers/all-MiniLM-L6-v2` | must match RAG agent |
| `EMBEDDING_DIMENSION` | no | `384` | must match `VECTOR(384)`; startup fails otherwise |
| `GROQ_API_KEY` | no | — | backend-only Groq API key; omit to disable generated answers |
| `GROQ_MODEL` | no | `openai/gpt-oss-120b` | Groq production chat model; see [supported models](https://console.groq.com/docs/models) |

Fixed values: `API_V1_STR="/api/v1"`, `PROJECT_NAME="RAG Document Assistant"`, `VERSION="0.1.0"`.

Startup validation (`validate_runtime_config`, run from `lifespan`) fails fast on:
embedding dimension ≠ 384, empty CORS origins, `"*"` origins in production,
non-PostgreSQL `DATABASE_URL` in production.

When `GROQ_API_KEY` is configured, the backend wires `GroqLLMProvider` into
the existing RAG `LLMProvider` dependency. The selected model is listed by
Groq as a production model. Keep the key in `backend/.env`; never place it in
`frontend/.env` or any `VITE_*` variable.

## Running

```powershell
# from the project root (either form works)
uvicorn app.main:app --app-dir backend --reload
uvicorn backend.app.main:app --reload
```

`import app.main` does **not** require secrets (module-level `app` is created
lazily via PEP 562 `__getattr__`); the configuration error surfaces when the app
is instantiated (i.e. when uvicorn starts).

Docs: `/docs`, `/redoc`, `/openapi.json`.

## Endpoint behaviour

| Endpoint | Current behaviour | Remaining limitation |
|---|---|---|
| `GET /health` | Returns liveness `HealthResponse` (`{"status":"ok","version":"0.1.0"}`); echoes or generates `X-Request-ID` | Does not check database or RAG readiness |
| `GET /api/v1/health` | Same liveness response; hidden from OpenAPI | Does not check database or RAG readiness |
| `POST /api/v1/documents/upload` | Validates and stores a PDF, ingests it off the event loop, and returns `completed` or `failed` status | Uploaded files use local temporary storage, not durable object storage |
| `GET /api/v1/documents` | Returns stored document rows ordered by creation time | — |
| `GET /api/v1/documents/{id}` | Returns a stored document; returns `DOCUMENT_NOT_FOUND` (404) when absent; invalid UUIDs fail request validation (422) | — |
| `DELETE /api/v1/documents/{id}` | Deletes the document and cascaded chunks, then removes only a validated managed upload file | — |
| `POST /api/v1/chat/ask` | Invokes the LangGraph retrieval/generation pipeline asynchronously and returns the answer, status, and ordered citations | — |

Error envelope on every failure: `{"error", "code", "detail", "request_id"}`;
codes used: `VALIDATION_ERROR` (422), `HTTP_<status>` (unmatched route/HTTPException),
`DOCUMENT_NOT_FOUND` (404), `UNSUPPORTED_MEDIA_TYPE` (415), `EMPTY_FILE` (400),
`FILE_TOO_LARGE` (413), `NOT_IMPLEMENTED` (501), `INTERNAL_SERVER_ERROR` (500, no
stack traces or internal paths leaked).

## Integration and tests

The upload endpoint calls `ingest_document(document_id, file_path)` and reports
the resulting document status. Chat invokes the graph asynchronously and returns
the answer, status, and ordered `sources` citations described in the API
contract. The frontend calls the versioned API under `/api/v1`; `/health` stays
at the root.

Run backend, RAG, and database tests from the project root:

```powershell
python -m pytest tests/backend tests/rag_engine tests/database -v
```

The frontend package currently provides development and production-build
scripts; its standalone PDF validation test can be run with
`node --test tests/frontend/test_document_upload_validation.mjs`.
