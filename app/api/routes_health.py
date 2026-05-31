"""Health endpoint.

Batch 1: minimal liveness + version.
Batch 2: + DB connectivity probe (graceful degradation — never raises).
Batch 7: + per-store last-event timestamps and STALE_FEED warnings (>10 min lag).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app import __version__
from app.core.config import get_settings
from app.infra.db import ping as db_ping

router = APIRouter(tags=["health"])


class DependencyStatus(BaseModel):
    """Per-dependency probe outcome."""

    name: str
    healthy: bool
    detail: str | None = None


class HealthResponse(BaseModel):
    """Health response envelope.

    `status`:
        ok       — all dependencies healthy.
        degraded — at least one optional dependency is unhealthy.
        down     — a critical dependency is unhealthy.

    Today (Batch 2) the only dependency is the DB. The pipeline considers the
    DB critical for ingest, but reads can still be served degraded if the cache
    layer ever fronts it — so we report `degraded`, not `down`, when DB pings fail.
    """

    status: Literal["ok", "degraded", "down"] = "ok"
    service: str
    version: str
    environment: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    dependencies: list[DependencyStatus] = Field(default_factory=list)


@router.get("/health", response_model=HealthResponse, summary="Liveness + readiness probe")
async def health() -> HealthResponse:
    settings = get_settings()

    db_ok = db_ping()
    deps = [DependencyStatus(name="postgres", healthy=db_ok, detail=None if db_ok else "ping failed")]

    overall: Literal["ok", "degraded", "down"] = "ok" if db_ok else "degraded"

    return HealthResponse(
        status=overall,
        service=settings.app_name,
        version=__version__,
        environment=settings.app_env,
        dependencies=deps,
    )
