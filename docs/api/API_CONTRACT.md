# Backend API Contract

**Owner:** backend agent<br>
**Status:** Authoritative for Phase 1<br>
**Prefix:** `/api/v1`

## Endpoints

| Method | Path | Description | Request Schema | Response Schema |
|--------|------|-------------|----------------|-----------------|
| GET | `/health` | Health check | None | `HealthResponse` |
| POST | `/api/v1/documents/upload` | Upload a document (PDF) | `DocumentUploadRequest` (multipart) | `DocumentResponse` |
| GET | `/api/v1/documents` | List all documents | None | `DocumentListResponse` |
| GET | `/api/v1/documents/{document_id}` | Get document details | None | `DocumentResponse` |
| DELETE | `/api/v1/documents/{document_id}` | Delete a document | None | `DocumentDeleteResponse` |
| POST | `/api/v1/chat/ask` | Ask a question (RAG) | `ChatAskRequest` | `ChatAskResponse` |

## Pydantic Schemas (v2)

### HealthResponse
```python
class HealthResponse(BaseModel):
    status: str  # "ok"
    version: str
```

### DocumentUploadRequest (multipart/form-data)
- `file`: UploadFile (PDF only, max size configurable)

### DocumentResponse
```python
class DocumentResponse(BaseModel):
    id: UUID
    filename: str
    file_path: str
    status: str  # "uploaded" | "processing" | "completed" | "failed"
    created_at: datetime
    updated_at: datetime
```

### DocumentListResponse
```python
class DocumentListResponse(BaseModel):
    documents: List[DocumentResponse]
    total: int
```

### DocumentDeleteResponse
```python
class DocumentDeleteResponse(BaseModel):
    id: UUID
    deleted: bool
```

### ChatAskRequest
```python
class ChatAskRequest(BaseModel):
    question: str  # min 1 char
    document_ids: Optional[List[UUID]] = None  # optional scope
```

### ChatAskResponse
```python
class ChatAskResponse(BaseModel):
    answer: str
    status: str  # "ok" | "no_context" | "error"
    sources: List[CitationSource]
```

### CitationSource
```python
class CitationSource(BaseModel):
    document_id: UUID
    document_filename: str
    page_number: int
    chunk_index: int
    content: str  # snippet
```

## Error Shape
All errors return JSON:
```json
{
  "error": "string",
  "code": "string",
  "detail": "string",
  "request_id": "uuid"
}
```

## Content Negotiation
- Request: `application/json` or `multipart/form-data` (upload)
- Response: `application/json`

## CORS
Configured via environment; frontend origin must be explicitly allowed.

## Implementation Notes
- App factory: `create_app()` in `backend/app/main.py`
- Routers mounted under `/api/v1`
- Lifespan: verify DB and RAG service availability on startup
- No hardcoded secrets; all config via `pydantic-settings` `BaseSettings`
