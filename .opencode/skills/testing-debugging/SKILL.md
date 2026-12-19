# testing-debugging

## Purpose
Write and run automated tests, debug failures, detect regressions, and verify fixes. Use when adding test coverage, investigating bugs, or validating changes before integration.

## When to use
- Writing unit/integration tests for backend, RAG engine, database, or frontend.
- Debugging a failing test or production issue.
- Running regression checks after integration.
- Verifying a fix before the orchestrator declares a task complete.

## Recommended implementation patterns
- Tests live in `tests/` mirroring source structure (`tests/backend/`, `tests/rag_engine/`, `tests/database/`, `tests/frontend/`).
- Pytest for Python backend/RAG/database; Vitest or Jest for frontend React.
- Fixtures for sample PDF, small document, and expected chunk output; mock external services (embedding model, DB) where appropriate.
- Test both success and failure paths (invalid input, missing file, DB unavailable, embedding mismatch).
- Debugging: reproduce with a minimal test, isolate the failing component, add a regression test after fix.

## Project conventions
- Test file naming: `test_<module>.py` for Python; `<Component>.test.jsx` for frontend.
- Run tests via configured test commands; CI-like verification before integration.
- Do not commit secrets or real credentials in test fixtures.
- QA reviewer owns `tests/`; other agents propose test changes via orchestrator.

## Common failure modes
- Tests dependent on external services (network, DB) that are unavailable; mock or skip gracefully.
- Flaky tests due to timing or ordering; avoid shared mutable state between tests.
- Embedding/model loading slow in tests; use small model or monkeypatch.
- Frontend tests failing due to missing API base URL; set `VITE_API_BASE_URL` in test env.

## Verification requirements
- Full test suite passes (`pytest` and frontend test runner) with no failures.
- New code includes tests covering happy path and at least one failure path.
- Regression test added for every fixed bug before task marked complete.
- Coverage thresholds (if defined) met for changed modules.

## Security considerations
- Test fixtures must not contain real API keys, passwords, or PII.
- Do not log sensitive data during test runs.
- Security tests included for input validation and auth (where applicable).
