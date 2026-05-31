"""Health endpoint.

Batch 1: minimal liveness + version. From Batch 7 onwards this also exposes
per-store last-event timestamps and STALE_FEED warnings (>10 min lag).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app import __version__
from app.core.config import get_settings

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    """Health response envelope.

    `status` is the on-call signal — green only when everything is okay.
    Future fields (per_store_lag, stale_feeds) appear in Batch 7.
    """

    status: Literal["ok", "degraded", "down"] = "ok"
    service: str
    version: str
    environment: str
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Server time at response.",
    )


@router.get("/health", response_model=HealthResponse, summary="Liveness probe")
async def health() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        service=settings.app_name,
        version=__version__,
        environment=settings.app_env,
    )
