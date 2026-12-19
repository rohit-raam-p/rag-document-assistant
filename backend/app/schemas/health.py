"""Health check schemas."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    """Payload for ``GET /health``."""

    model_config = ConfigDict(
        json_schema_extra={"example": {"status": "ok", "version": "0.1.0"}}
    )

    status: str = Field(default="ok", description='Service status; "ok" when healthy.')
    version: str = Field(..., description="Application version.")
