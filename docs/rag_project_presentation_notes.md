# RAG-Based Intelligent Document Assistant

## Project Walkthrough & Interview Notes

**Technical discussion \| Project reference notes**

Repository: https://github.com/rohit-raam-p/rag-document-assistant

------------------------------------------------------------------------

# 1. Opening

### Project in one sentence

A web application that lets users upload PDF documents and ask questions
about their contents, using retrieval-augmented generation to ground
answers in the uploaded material.

### Opening explanation

The project is a document question-answering application. A user uploads
a PDF, the backend processes its contents and stores searchable
representations of the text. When a question is submitted, the
application retrieves relevant passages and uses them as context for
generating an answer.

The main objective was to build and evaluate the complete
document-to-answer workflow rather than just connect a chat interface to
a language model.

------------------------------------------------------------------------

# 2. System overview

``` text
                  DOCUMENT PROCESSING

 PDF upload
     |
     v
 React frontend
     |
     v
 FastAPI
     |
     v
 PyMuPDF - extract text
     |
     v
 Chunking - split text into segments
     |
     v
 Sentence Transformers - create embeddings
     |
     v
 PostgreSQL + pgvector - store chunks and vectors


                   QUESTION ANSWERING

 User question
     |
     v
 FastAPI
     |
     v
 Embed the question
     |
     v
 Retrieve relevant chunks from pgvector
     |
     v
 Apply lexical relevance checks
     |
     v
 LangGraph - check context sufficiency
     |
     +---- Enough context ----> LLM answer generation
     |
     +---- Not enough context -> Fallback response
     |
     v
 Format answer and source information
     |
     v
 React frontend
```

### Main components

  -----------------------------------------------------------------------
  Component               Technology              Role
  ----------------------- ----------------------- -----------------------
  Frontend                React, Vite, Tailwind   User interface
                          CSS                     

  API                     FastAPI, Uvicorn        Request handling

  PDF processing          PyMuPDF                 Extract text

  Embeddings              Sentence Transformers   Convert text into
                                                  vectors

  Vector search           PostgreSQL, pgvector    Store and retrieve
                                                  embeddings

  Workflow                LangGraph               Coordinate retrieval
                                                  and generation

  LLM inference           Configured Groq         Generate answers from
                          provider                retrieved context
  -----------------------------------------------------------------------

**Keep this distinction clear:** Sentence Transformers creates
embeddings. Groq is the LLM inference provider; it does not generate the
embeddings.

------------------------------------------------------------------------

# 3. Walkthrough: document ingestion

### Flow

`PDF → Extract → Chunk → Embed → Store`

1.  The user selects and uploads a PDF through the frontend.
2.  The FastAPI endpoint validates the upload and creates a document
    identifier.
3.  The backend saves the uploaded file and starts ingestion.
4.  PyMuPDF extracts the document text.
5.  The chunking component splits the text into smaller segments.
6.  Sentence Transformers converts each segment into a 384-dimensional
    vector.
7.  The chunks, vectors and document metadata are stored in PostgreSQL
    with pgvector.
8.  The document status is updated as processing succeeds or fails.

### How to explain it

The document is not sent to the language model as one large block. It is
first converted into smaller text segments. Each segment gets an
embedding, which gives the system a way to search for semantically
related content later.

### If asked why chunking is necessary

A complete document may be too large and too broad to use as context for
every question. Smaller chunks make retrieval more focused. Overlap
between adjacent chunks helps retain context when related information
falls near a chunk boundary.

------------------------------------------------------------------------

# 4. Walkthrough: question answering

### Flow

`Question → Embed → Retrieve → Check → Generate / Fallback`

1.  The user submits a question.
2.  The question is embedded using the same Sentence Transformers model.
3.  PostgreSQL/pgvector retrieves candidate chunks based on vector
    similarity.
4.  The retrieval component applies lexical coverage checks and ranks
    the candidates.
5.  LangGraph checks whether the retrieved material is sufficient.
6.  If the context is sufficient, the configured LLM generates an answer
    using that context.
7.  If the context is insufficient, the workflow follows a fallback
    path.
8.  The response is formatted with source information and returned to
    the frontend.

### How to explain it

The important part is that the application retrieves evidence before
generating an answer. The language model is not expected to answer every
question from its general knowledge. The workflow checks the retrieved
context and has a fallback path when the evidence is not sufficient.

------------------------------------------------------------------------

# 5. Key implementation choices

## Embedding model

**Model:** `all-MiniLM-L6-v2`\
**Vector size:** 384 dimensions

An embedding represents text as a numerical vector. Texts with related
meanings can have vectors that are close in the embedding space.

The same embedding model is used for document chunks and user questions
so their vectors are comparable.

## PostgreSQL and pgvector

PostgreSQL stores the document-related data. The pgvector extension adds
vector storage and similarity search.

The SQL search function uses:

``` sql
1 - (dc.embedding <=> query_embedding)
```

The `<=>` operator calculates cosine distance. The expression converts
that distance into a cosine-similarity-style score.

## Retrieval approach

The current retrieval process has two stages:

-   **Dense retrieval:** use embedding similarity to find candidate
    chunks.
-   **Lexical relevance check:** evaluate whether important query terms
    appear in the candidate text, then use that information when
    filtering and ranking.

This is dense retrieval with lexical filtering/ranking. It is not a full
BM25-plus-vector hybrid search implementation.

## LangGraph

The graph keeps the query workflow organized into separate steps:

``` text
START
  |
retrieve
  |
check_context
  |
  +---- sufficient ----> generate
  |
  +---- insufficient -> fallback
             |
      format_response
             |
            END
```

This makes the decision between generation and fallback explicit.

## Dependency injection

The dependency layer connects the RAG workflow to database-backed
services through adapters such as `DatabaseChunkStore` and
`DatabaseDocumentRegistry`.

This keeps the retrieval and workflow logic from being tightly coupled
to a particular database implementation, and makes components easier to
test.

------------------------------------------------------------------------

# 6. Code map

Use this as a navigation aid if the interviewer asks where a particular
part is implemented.

  ------------------------------------------------------------------------------------
  File                                             Area
  ------------------------------------------------ -----------------------------------
  `backend/app/main.py`                            FastAPI application setup and
                                                   router registration

  `backend/app/core/config.py`                     Application settings

  `backend/app/core/rag_dependencies.py`           Dependency wiring and database
                                                   adapters

  `backend/app/api/v1/endpoints/documents.py`      Upload endpoint and ingestion
                                                   lifecycle

  `backend/app/api/v1/endpoints/chat.py`           Chat endpoint

  `frontend/src/api/client.js`                     Frontend API requests and error
                                                   handling

  `rag_engine/extract.py`                          PDF text extraction

  `rag_engine/chunk.py`                            Text chunking

  `rag_engine/embed.py`                            Embedding generation

  `rag_engine/ingest.py`                           Ingestion pipeline

  `rag_engine/retrieve.py`                         Candidate retrieval and ranking

  `rag_engine/graph.py`                            LangGraph workflow

  `rag_engine/interfaces.py`                       Interfaces and graph-node behavior

  `rag_engine/state.py`                            Workflow state and source
                                                   structures

  `database/data_access.py`                        Database operations

  `database/functions/match_document_chunks.sql`   Vector similarity search
  ------------------------------------------------------------------------------------

### If asked to trace the code

-   **Upload:** `documents.py` → `ingest.py`
-   **Ingestion:** `extract.py` → `chunk.py` → `embed.py` → database
    persistence
-   **Question:** `chat.py` → `retrieve.py` → `graph.py`
-   **Vector query:** `data_access.py` and `match_document_chunks.sql`
-   **Frontend request:** `frontend/src/api/client.js`

------------------------------------------------------------------------

# 7. Questions likely to come up

Use the key points as prompts. Explain them in your own words rather
than trying to recite a paragraph.

### Why RAG?

It retrieves relevant information from the uploaded documents and
supplies it to the language model. This helps ground answers in the
user's material and allows the document collection to change without
retraining the model.

### Why not send the whole PDF to the LLM?

Large documents can exceed context limits and contain much more
information than a particular question needs. Retrieval selects relevant
passages first.

### What is an embedding?

A numerical vector representation of text. It allows the system to
compare semantic similarity between a question and document passages.

### Why use the same embedding model for both?

The query and document vectors need to be in the same vector space to
make their similarity scores meaningful.

### What is cosine similarity?

A measure based on the angle between two vectors. It is commonly used to
compare text embeddings. In this project, the SQL query uses pgvector's
cosine-distance operator and converts the distance into a
similarity-style score.

### Why pgvector?

It adds vector search to PostgreSQL, so document metadata and embeddings
can be managed within the same database system.

### Is this BM25 hybrid search?

Not currently. It uses dense vector candidate retrieval followed by
lexical coverage filtering and ranking. A dedicated BM25 or full-text
retriever could be added as a future improvement.

### Why LangGraph?

It separates retrieval, context checking, generation, fallback and
response formatting into explicit workflow nodes. Conditional
transitions determine which path is taken.

### How do you reduce hallucinations?

The application retrieves document context and checks whether it is
sufficient before generation. When evidence is insufficient, the
workflow can return a fallback response. This reduces unsupported
answers but does not eliminate hallucinations.

### What happens if the answer is not in the document?

If retrieval does not provide sufficient evidence, the graph follows its
fallback path rather than treating the LLM's general knowledge as proof
of what the document says.

### What is dependency injection?

It supplies components with the services they need instead of having
each component construct its own dependencies. Here it helps separate
the RAG workflow from concrete database services and supports testing.

### Why FastAPI?

It provides typed API endpoints, request validation, OpenAPI
documentation and asynchronous request handling. It also fits naturally
with the Python-based processing pipeline.

### Why use `async` and `await`?

They allow asynchronous operations to wait without blocking the event
loop. Blocking operations still need suitable handling, such as running
them in a thread pool.

### What is Pydantic used for?

It validates and structures data against declared models, helping keep
API inputs and configuration consistent.

------------------------------------------------------------------------

# 8. Evaluation and what it revealed

The application was evaluated using a manually prepared set of questions
based on the uploaded documents. Answers were checked against the source
material, with attention to retrieval relevance, factual correctness,
abstention and citations.

### Main observations

  -----------------------------------------------------------------------
  Area                                Observation
  ----------------------------------- -----------------------------------
  Chunk boundaries                    Some course details were associated
                                      with the wrong course when related
                                      information was split across chunks

  Retrieval precision                 Some questions returned irrelevant
                                      chunks along with useful ones

  Broad queries                       A broad synthesis question did not
                                      consistently retrieve enough useful
                                      context

  Citations                           Internal citation markers appeared
                                      in some responses

  Conflicting documents               Some records disagreed, and the
                                      answer did not always make the
                                      conflict clear

  Abstention                          Some unsupported questions were
                                      correctly declined
  -----------------------------------------------------------------------

### How to discuss the results

The evaluation was useful because it showed where the pipeline needs
improvement, not just whether the application runs. In particular, it
exposed the effect of chunk boundaries on structured information such as
course prerequisites, and showed that retrieving semantically related
text is not always enough to answer a precise question correctly.

### What I would improve next

1.  **Structure-aware chunking:** preserve the relationship between
    headings and the details that follow them.
2.  **Citation validation:** standardize source references before
    returning the answer.
3.  **Contradiction handling:** identify when two documents provide
    different values for the same fact.
4.  **Retrieval tuning:** improve candidate selection and the
    precision/recall balance.
5.  **Lexical retrieval:** add a dedicated full-text or BM25 retriever
    and evaluate whether combining it with dense retrieval improves
    results.
6.  **Regression tests:** retain the evaluation questions and run them
    after retrieval changes.

### Be accurate about evaluation

-   The manual benchmark is not a formal proof of production-level
    accuracy.
-   No valid RAGAS score was obtained; do not quote a RAGAS metric.
-   A correct abstention is preferable to an unsupported answer when the
    document contains no evidence.
-   If the relevant passage is not retrieved, the generation stage
    cannot reliably answer from that passage.

------------------------------------------------------------------------

# 9. Why is it not hosted?

### Main answer

The assignment focused on implementing and evaluating the core RAG
workflow: document ingestion, embedding generation, vector retrieval,
context checking, answer generation and source handling. I prioritized
getting those components working together and testing their behavior
locally before adding deployment infrastructure.

Hosting is the next step. Before treating the application as a
production service, I would address persistent document storage, secure
configuration, database access controls, HTTPS, CORS, authentication and
operational monitoring.

The current application runs locally; it has not been deployed as a
hosted production service.

### If asked what deployment would look like

``` text
React frontend
      |
      v
Hosted frontend service
      |
      v
FastAPI backend
      |
      +------> PostgreSQL + pgvector
      |
      +------> Persistent PDF/object storage
      |
      +------> LLM provider API
```

### What would need to be added?

-   Authentication and authorization.
-   User-level document isolation and database access policies.
-   Persistent storage for uploaded PDFs.
-   Secure management of API keys and other secrets.
-   HTTPS and appropriate CORS settings.
-   Upload size limits and validation.
-   Background processing for longer ingestion jobs.
-   Logging, monitoring and error reporting.
-   Backups, recovery and resource limits.

**Avoid describing the current version as production-ready or already
hosted.**

------------------------------------------------------------------------

# 10. Live demonstration plan

## Before the call

-   Start the backend and frontend in separate terminals.
-   Open the frontend in the browser.
-   Check the backend API documentation at `/docs`.
-   Keep a small, text-based PDF ready.
-   Use a question whose answer is clearly stated in that PDF.
-   Have a second question ready whose answer is not present, to
    demonstrate fallback behavior.

## Start the backend

From the project root in Windows Command Prompt:

``` cmd
cd /d C:\Users\rohit\Documents\projects_declared\RAG-BASED-DOCUMENT-ASSISTANT
.venv\Scripts\activate.bat
python -m uvicorn backend.app.main:app --reload
```

## Start the frontend

Open a second terminal:

``` cmd
cd /d C:\Users\rohit\Documents\projects_declared\RAG-BASED-DOCUMENT-ASSISTANT\frontend
npm run dev
```

Open the URL printed by Vite. The port may differ if the default port is
already in use.

## Demonstration sequence

  -----------------------------------------------------------------------
  Order                   Action                  Explain
  ----------------------- ----------------------- -----------------------
  1                       Open the app            Frontend and backend
                                                  are running

  2                       Upload a PDF            File upload and
                                                  validation

  3                       Wait for processing     Extraction, chunking,
                                                  embedding and storage

  4                       Ask a document-specific Retrieval and answer
                          question                generation

  5                       Show the source         Where the answer's
                          information             evidence came from

  6                       Ask an unsupported      Context check and
                          question                fallback
  -----------------------------------------------------------------------

For the first question, choose something with a short, unambiguous
answer. The purpose of the first demonstration is to show the pipeline
clearly, not to test an edge case.

------------------------------------------------------------------------

# 11. Closing summary

The project brings together a document-ingestion pipeline and a
retrieval-based question-answering workflow. The implementation uses
PyMuPDF for extraction, Sentence Transformers for embeddings, PostgreSQL
with pgvector for vector search, LangGraph for workflow control, FastAPI
for the backend and React for the frontend.

The evaluation identified specific areas to improve, especially
structure-aware chunking, retrieval quality, citation consistency and
conflicting information across documents. Those findings form the next
development priorities.

------------------------------------------------------------------------

# Quick reference: details to remember

  -----------------------------------------------------------------------
  Item                                Detail
  ----------------------------------- -----------------------------------
  Embedding model                     `all-MiniLM-L6-v2`

  Embedding dimension                 384

  PDF extraction                      PyMuPDF

  Vector database                     PostgreSQL + pgvector

  Backend                             FastAPI

  ASGI server                         Uvicorn

  Frontend                            React + Vite + Tailwind CSS

  RAG orchestration                   LangGraph

  LLM provider                        Configured Groq provider

  Ingestion sequence                  Extract → Chunk → Embed → Persist

  Query sequence                      Retrieve → Check context → Generate
                                      / Fallback → Format

  Current deployment                  Runs locally; not hosted
  -----------------------------------------------------------------------

------------------------------------------------------------------------

## Presenter reminder

Use this document as a navigation aid, not as a script to read word for
word. Start with the user problem, explain the two workflows, then open
the relevant code only when it helps answer a question. Be clear about
what is implemented, what the evaluation showed and what remains future
work.
