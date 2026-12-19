# Architecture

The application has two paths: PDF ingestion and question answering. The
diagram shows implemented components; Groq answer generation is optional and
requires `GROQ_API_KEY`.

```mermaid
flowchart LR
    UI[React frontend]
    API[FastAPI REST API]
    DB[(PostgreSQL / Supabase<br/>pgvector)]
    Embed[Sentence Transformers<br/>all-MiniLM-L6-v2<br/>384 dimensions]

    UI -->|Upload PDF or ask question| API

    subgraph Ingestion[PDF ingestion]
        API -->|Validated upload| Temp[Local temporary PDF]
        Temp --> Extract[PyMuPDF extraction<br/>page-aware text]
        Extract --> Chunk[Chunking with configured overlap]
        Chunk --> DocEmbed[Generate chunk embeddings]
        DocEmbed --> Persist[Persist document and chunks]
    end
    Persist -->|Text, page, index, vector| DB
    DocEmbed -. uses .-> Embed

    API -->|Question and optional document IDs| Graph
    subgraph Query[LangGraph query workflow]
        Graph[Retrieve node]
        Check[Check context]
        Generate[Generate grounded answer]
        Fallback[No-context fallback]
        Format[Format answer and ordered sources]
        Graph --> Check
        Check -->|Sufficient context| Generate
        Check -->|No usable context| Fallback
        Generate --> Format
        Fallback --> Format
    end
    Graph -->|Embed query| Embed
    Embed -->|Query vector| DB
    DB -->|Cosine-similar completed-document chunks| Graph
    Generate -->|When configured| LLM[Groq LLM provider]
    LLM --> Generate
    Format -->|Answer, status, citations| API
    API --> UI
```

## Components

- **Ingestion:** The upload endpoint validates a PDF and stores it in local
  temporary storage. PyMuPDF extracts text by page; chunking preserves page and
  chunk metadata, then the sentence-transformer model creates 384-dimensional
  vectors. The document and chunks are persisted through the database adapter.
- **Retrieval and answering:** The chat API invokes the LangGraph workflow
  asynchronously. Retrieval embeds the question, searches pgvector by cosine
  similarity, applies optional document-ID scope and relevance ranking, then
  passes retrieved passages to the context check. The graph generates an answer
  when context is sufficient, otherwise uses its fallback path.
- **Persistence:** PostgreSQL/Supabase stores document records and
  `VECTOR(384)` chunk embeddings. Search functions exclude chunks from documents
  not marked `completed`.
- **API and UI:** FastAPI exposes document upload/list/status/delete, chat, and
  health routes. React provides the chat, citations, document list, and upload
  interface. Citations retain the source document, page, chunk, and retrieved
  content.

See the [API contract](./api/API_CONTRACT.md),
[database contract](./database/SCHEMA_CONTRACT.md), and
[RAG workflow contract](./rag/RAG_WORKFLOW_CONTRACT.md) for details.
