# fastapi-development

## Purpose
Implement FastAPI backend services: app factory, routers, Pydantic v2 schemas, middleware, dependency injection, and API contracts. Use when adding or modifying REST API endpoints, request/response validation, or backend configuration.

## When to use
- Creating new API routes or modifying existing ones.
- Defining or changing Pydantic request/response models.
- Adding middleware (CORS, error handling, request tracing).
- Configuring the FastAPI application (settings, lifespan, exception handlers).

## Recommended implementation patterns
- App factory pattern: `create_app()` in `backend/app.py`, routers mounted via `app.include_router()`.
- Pydantic v2 models with `BaseModel`, `Field`, `ConfigDict`; separate `Request`/`Response` schemas per endpoint.
- Dependency injection with `Depends()` for DB sessions, auth, and RAG service clients.
- Centralized exception handlers returning consistent JSON error shape: `{error, code, detail, request_id}`.
- Settings loaded from environment via `pydantic-settings` (`BaseSettings`); no hardcoded secrets.
- Lifespan context manager for startup/shutdown (e.g., verify DB and RAG service availability).

## Project conventions
- All backend code lives in `backend/`.
- Route modules in `backend/app/api/v1/`; schemas in `backend/app/schemas/`.
- One router per domain resource (documents, queries, health).
- API contract documented via FastAPI auto OpenAPI; do not maintain a separate hand-written spec unless required.
- Error responses use the project-wide JSON error shape defined in `backend/app/errors.py`.

## Common failure modes
- Circular imports between routers and dependencies; resolve by placing shared deps in `backend/app/deps.py`.
- Pydantic v1 vs v2 syntax mismatches; use v2 exclusively (`model_validator`, `field_validator`).
- Missing CORS config blocking frontend calls; configure `CORSMiddleware` with allowed origins from env.
- Unhandled exceptions leaking 500s without request ID; register global exception handler.

## Verification requirements
- `uvicorn backend.app:app --reload` starts and `/health` returns 200.
- Pydantic schemas validate sample payloads (valid and invalid).
- OpenAPI schema (`/openapi.json`) generates without errors.
- Each route returns correct status codes and JSON error shape for invalid input.

## Security considerations
- Never hardcode API keys, database credentials, or secrets; read from environment.
- Validate all input via Pydantic; do not trust raw request bodies.
- Sanitize error messages to avoid leaking stack traces or internal paths.
- Enforce CORS allowed origins strictly; avoid wildcard origins in production config.
