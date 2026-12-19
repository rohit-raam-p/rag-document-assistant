"""Health endpoint.

Mounted twice by the app factory:
- ``GET /health`` — the contract path used by the frontend and uptime probes.
- ``GET /api/v1/health`` — alias under the versioned prefix (hidden from the
  OpenAPI schema to avoid duplicate operation ids).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from ....core.config import Settings, get_settings
from ....schemas.health import HealthResponse

router = APIRouter()


@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=200,
    summary="Health check",
    tags=["health"],
)
async def health_check(
    settings: Annotated[Settings, Depends(get_settings)]
) -> HealthResponse:
    """Return service liveness and the running version.

    Phase 1 only reports liveness; database and RAG readiness checks are added
    when those layers are wired (see ``lifespan`` in ``app/main.py``).
    """
    return HealthResponse(status="ok", version=settings.VERSION)
