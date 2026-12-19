# AGENTS.md — RAG-Based Intelligent Document AI Assistant

## Project objective
Build a RAG-based intelligent document assistant that lets users upload documents (PDF), ask questions, and receive answers with cited sources. Architecture: FastAPI backend + React/Vite frontend + PostgreSQL/pgvector (Supabase) + LangChain/LangGraph RAG pipeline.

## Agreed architecture and technology stack
- Backend: FastAPI, Pydantic v2, Python.
- RAG pipeline: PyMuPDF (extraction), Sentence Transformers (embeddings), LangChain/LangGraph (orchestration), pgvector (retrieval).
- Database: PostgreSQL + pgvector via Supabase; SQL schema and migrations.
- Frontend: React, Vite, Tailwind CSS.
- Tests: pytest (backend), Vitest/Jest (frontend).
- OpenCode agents/skills live under `.opencode/`.

## Directory ownership
| Directory | Owner agent | Notes |
|---|---|---|
| `backend/` | backend | FastAPI app, Pydantic schemas, routes, config |
| `rag_engine/` | rag-engineer | extraction, chunking, embedding, retrieval, LangGraph |
| `database/` | database | SQL migrations, schema, pgvector, data-access |
| `frontend/` | frontend | React/Vite/Tailwind components, API client |
| `tests/` | qa-reviewer | all automated tests (QA reviewer exclusive) |
| `.opencode/agents/` | build (orchestrator) | agent definitions |
| `.opencode/skills/` | build (orchestrator) | skill definitions |
| `docs/api/`, `docs/database/` | backend / database | interface contracts |

Rules:
- No agent modifies files owned by another agent without the `build` orchestrator's explicit delegation.
- QA reviewer is read-only outside `tests/` unless explicitly delegated a fix by the orchestrator.

## Coding standards
- Python: Pydantic v2 for schemas; type hints; `black`-compatible formatting; no hardcoded secrets (env via `pydantic-settings`).
- SQL: parameterized queries only; migrations numbered and reversible; pgvector column dimension matches embedding model.
- Frontend: React + Vite + Tailwind; PascalCase components; API base URL via `VITE_API_BASE_URL` env; no secrets in source.
- Error shape (backend): `{error, code, detail, request_id}`.
- All new code must include tests (happy path + at least one failure path).

## API and database contracts
- Backend exposes REST routes under `/api/v1/` (documents, queries, health).
- OpenAPI generated automatically from FastAPI; contract shared with frontend before parallel implementation.
- Database schema contract (table names, columns, embedding dimension) shared between `database`, `rag-engineer`, and `backend` before parallel implementation.
- Interface contracts must be established and agreed before specialists implement in parallel.

## Testing requirements
- Unit + integration tests for every specialist module.
- QA reviewer runs full suite after integration; no regressions.
- Security scan (secrets detection) clean before integration.
- Critical/high review findings resolved before task complete.

## Git safety rules
- Do not run `git init` (repo already initialized).
- Do not commit or push without approval.
- Do not overwrite environment files (`.env`, `.env.local`).
- Never expose API keys in commits.
- Ask before destructive shell commands.

## Requirement to explain nontrivial decisions
Agents must explain any nontrivial implementation decision (chosen chunking strategy, index type, state graph shape, etc.) in a short note alongside the code or in the task summary.

## OpenCode configuration
- Orchestrator: built-in `build` agent.
- Specialist agents (mode: subagent): backend, rag-engineer, database, frontend, qa-reviewer (under `.opencode/agents/`).
- Skills: fastapi-development, rag-pipeline, langgraph-workflows, supabase-pgvector, react-frontend, testing-debugging, code-review-security (under `.opencode/skills/`).
- Models: `opencode/deepseek-v4.1-flash-free` for implementation; `opencode/nemotron-3.5-lightning-free` / `opencode/nemotron-3.5-super-vl-free` for architecture review or debugging where available; inherit parent session model if a configured model is unavailable.

## Parallel execution policy
- Orchestrator delegates independent tasks concurrently.
- No overlapping files assigned to different agents.
- Interface contracts established before parallel implementation.
- Wait for specialist results before integration.
- Run tests after integration.
- Request separate QA review before completion.
- Report which agents completed which tasks.

## How to invoke agents and skills
- Agents are invoked by the `build` orchestrator via the OpenCode subagent mechanism (`.opencode/agents/<name>.md`, `mode: subagent`).
- Skills are referenced by name from `.opencode/skills/<name>/SKILL.md` and guide implementation within an agent's scope.
