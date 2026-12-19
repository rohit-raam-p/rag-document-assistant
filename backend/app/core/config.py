"""Application configuration.

Every value is read from the process environment, optionally seeded by a
``backend/.env`` file (see ``backend/.env.example``). Secrets deliberately have
**no default value**: if ``DATABASE_URL`` or ``SECRET_KEY`` is missing the
application refuses to start instead of silently running with an insecure
fallback.

The embedding dimension is pinned to 384 because the pgvector column in
``docs/database/SCHEMA_CONTRACT.md`` is declared ``VECTOR(384)``; a mismatch
would make every retrieval query fail at the database level, so it is validated
at startup rather than at query time.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

try:  # pragma: no cover - pydantic-settings >= 2.3
    from pydantic_settings import NoDecode
except ImportError:  # pragma: no cover - fallback for older 2.x releases
    NoDecode = None  # type: ignore[assignment]

# backend/ directory, used to locate the optional .env file regardless of the
# current working directory the process was started from.
BACKEND_DIR: Path = Path(__file__).resolve().parents[2]

# Must match documents.embedding / document_chunks.embedding in the database
# contract and the model used by the rag-engineer agent.
EXPECTED_EMBEDDING_DIMENSION: int = 384
DEFAULT_EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
DEFAULT_GROQ_MODEL: str = "openai/gpt-oss-120b"

# When NoDecode is available, pydantic-settings hands the raw env string to our
# validator instead of trying to JSON-decode it, so both
# `http://a,http://b` and `["http://a", "http://b"]` work.
if NoDecode is not None:  # pragma: no branch
    CsvStringList = Annotated[list[str], NoDecode]
else:  # pragma: no cover
    CsvStringList = list[str]


def _coerce_string_list(value: Any) -> Any:
    """Accept a JSON array, a comma-separated string, or an already-parsed list."""
    if value is None:
        return []
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return []
        if raw.startswith("["):
            decoded = json.loads(raw)
            if not isinstance(decoded, list):
                raise ValueError("expected a JSON array")
            return [str(item).strip() for item in decoded if str(item).strip()]
        return [item.strip() for item in raw.split(",") if item.strip()]
    return value


class Settings(BaseSettings):
    """Typed, environment-driven application settings."""

    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR / ".env", ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Application metadata -------------------------------------------------
    PROJECT_NAME: str = "RAG Document Assistant"
    VERSION: str = "0.1.0"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: Literal["local", "development", "test", "staging", "production"] = (
        "local"
    )
    LOG_LEVEL: str = "INFO"

    # --- Secrets (no defaults: must come from the environment) ----------------
    DATABASE_URL: str = Field(
        ..., min_length=1, description="PostgreSQL/pgvector connection string."
    )
    SECRET_KEY: str = Field(
        ..., min_length=16, description="Application secret used for signing."
    )

    # --- CORS -----------------------------------------------------------------
    BACKEND_CORS_ORIGINS: CsvStringList = Field(
        default_factory=lambda: ["http://localhost:5173"],
        description="Allowed browser origins (comma-separated or JSON array).",
    )

    # --- Embeddings (must stay in sync with the database/RAG contracts) -------
    EMBEDDING_MODEL: str = DEFAULT_EMBEDDING_MODEL
    EMBEDDING_DIMENSION: int = EXPECTED_EMBEDDING_DIMENSION
    GROQ_API_KEY: str | None = Field(
        default=None, description="Optional Groq API key; backend-only."
    )
    GROQ_MODEL: str = Field(
        default=DEFAULT_GROQ_MODEL, min_length=1, description="Groq chat model ID."
    )

    # --- Uploads --------------------------------------------------------------
    MAX_UPLOAD_SIZE_MB: int = Field(default=20, ge=1, le=200)
    ALLOWED_UPLOAD_CONTENT_TYPES: CsvStringList = Field(
        default_factory=lambda: ["application/pdf"]
    )
    ALLOWED_UPLOAD_EXTENSIONS: CsvStringList = Field(default_factory=lambda: [".pdf"])

    @field_validator(
        "BACKEND_CORS_ORIGINS",
        "ALLOWED_UPLOAD_CONTENT_TYPES",
        "ALLOWED_UPLOAD_EXTENSIONS",
        mode="before",
    )
    @classmethod
    def _parse_string_list(cls, value: Any) -> Any:
        return _coerce_string_list(value)

    @field_validator("BACKEND_CORS_ORIGINS", mode="after")
    @classmethod
    def _strip_trailing_slashes(cls, value: list[str]) -> list[str]:
        # Browsers send the Origin header without a trailing slash, so an
        # origin configured as "http://localhost:5173/" would never match.
        return [origin.rstrip("/") if origin != "*" else origin for origin in value]

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def allow_all_origins(self) -> bool:
        return "*" in self.BACKEND_CORS_ORIGINS

    @property
    def max_upload_size_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached settings instance (also usable as a FastAPI dependency)."""
    return Settings()


def validate_runtime_config(settings: Settings) -> None:
    """Fail fast on configuration that would break the contracts at runtime.

    Called from the application lifespan so problems surface at startup instead
    of on the first request.
    """
    problems: list[str] = []

    if settings.EMBEDDING_DIMENSION != EXPECTED_EMBEDDING_DIMENSION:
        problems.append(
            f"EMBEDDING_DIMENSION={settings.EMBEDDING_DIMENSION} does not match the "
            f"database contract (document_chunks.embedding is VECTOR({EXPECTED_EMBEDDING_DIMENSION}))."
        )

    if not settings.BACKEND_CORS_ORIGINS:
        problems.append(
            "BACKEND_CORS_ORIGINS is empty; the frontend origin must be explicitly allowed."
        )

    if settings.is_production and settings.allow_all_origins:
        problems.append(
            'BACKEND_CORS_ORIGINS="*" is not allowed in production; list explicit origins.'
        )

    if settings.is_production and not settings.DATABASE_URL.startswith(
        ("postgresql://", "postgresql+asyncpg://", "postgres://")
    ):
        problems.append(
            "DATABASE_URL must point at PostgreSQL when ENVIRONMENT=production."
        )

    if problems:
        raise RuntimeError("Invalid backend configuration:\n- " + "\n- ".join(problems))
