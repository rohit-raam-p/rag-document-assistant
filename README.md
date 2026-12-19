# RAG Document Assistant

A document question-answering application that ingests PDFs, retrieves relevant
passages, and returns answers with source citations.

## Features

- Upload, list, inspect, and delete PDF documents.
- Extract page-aware text with PyMuPDF, split it into overlapping chunks, and
  create 384-dimensional embeddings with
  `sentence-transformers/all-MiniLM-L6-v2`.
- Store documents, chunks, and vectors in PostgreSQL with pgvector (Supabase
  supported).
- Retrieve by vector similarity with query-term reranking and optional document
  scope.
- Orchestrate retrieval, context checking, answer generation, and fallback with
  LangGraph.
- Return citations containing the source document, page, chunk, and retrieved
  text.

## Architecture and technology

| Area | Technology |
|---|---|
| API | FastAPI, Pydantic, Uvicorn |
| PDF and RAG pipeline | PyMuPDF, Sentence Transformers, LangGraph |
| Persistence and retrieval | PostgreSQL, Supabase, pgvector |
| Answer generation | Optional Groq provider |
| Web client | React, Vite, Tailwind CSS |

PDF ingestion follows **extract → chunk → embed → persist**. The query graph
follows **retrieve → check context → generate or fallback → format response**.
Vector search uses cosine similarity and only returns chunks belonging to
completed documents.

## Repository layout

```text
backend/       FastAPI application, configuration, and dependency manifests
rag_engine/    PDF extraction, chunking, embeddings, retrieval, and graph
database/      PostgreSQL access, pgvector functions, schema, and migrations
frontend/      React/Vite user interface and API client
tests/         Backend, database, RAG, and frontend validation tests
docs/          API, database, frontend, and RAG contracts
.opencode/     Project agent and skill definitions
```

## Prerequisites

- Python 3.11 or newer
- Node.js 18 or newer and npm
- A PostgreSQL database with pgvector; Supabase is supported
- Optional: a Groq API key for generated answers

## Backend setup

Run from the repository root in PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend\requirements-dev.txt
```

On first setup only, create the backend environment file and fill in its
required values:

```powershell
Copy-Item backend\.env.example backend\.env
```

Set `DATABASE_URL` to the PostgreSQL connection string and `SECRET_KEY` to a
random value of at least 16 characters. `GROQ_API_KEY` is optional;
`GROQ_MODEL` defaults to `openai/gpt-oss-120b`. Keep secrets in
`backend/.env`, never in the frontend environment.

Apply these SQL files to the target database in order, for example through the
Supabase SQL editor:

1. `database/migrations/0001_initial.sql`
2. `database/functions/match_document_chunks.sql`
3. `database/migrations/0002_completed_documents_only.sql`

Start the API from the repository root:

```powershell
python -m uvicorn backend.app.main:app --reload
```

The API is available at `http://localhost:8000`; interactive documentation is
at `http://localhost:8000/docs`.

## Frontend setup

In another PowerShell terminal:

```powershell
cd frontend
npm ci
```

The frontend environment template sets the API URL to
`http://localhost:8000`. If it needs changing, copy `.env.example` to
`.env.local` and set `VITE_API_BASE_URL` (first setup only). Start the client:

```powershell
npm run dev
```

Vite prints the local URL when the development server starts. To build for
production, run `npm run build` from `frontend/`.

## API and citations

- `GET /health`
- `POST /api/v1/documents/upload`
- `GET /api/v1/documents`
- `GET /api/v1/documents/{id}`
- `DELETE /api/v1/documents/{id}`
- `POST /api/v1/chat/ask`

Chat requests may optionally include document IDs to scope retrieval. Responses
include an answer, status, and ordered `sources` citations with document ID,
filename, page number, chunk index, and cited content. Uploaded PDFs are
currently stored in local temporary storage.

## Tests

From the repository root, with the Python environment activated:

```powershell
python -m pytest tests/backend tests/rag_engine tests/database -v
node --test tests/frontend/test_document_upload_validation.mjs
```

RAGAS evaluation was attempted, but no metric scores were produced because of
an evaluator integration incompatibility. See
[RAGAS_EVALUATION_REPORT.md](./RAGAS_EVALUATION_REPORT.md).
