"""Structured logging setup.

We use `structlog` so that every log line in production is a single JSON
object with a stable shape. In local dev we render human-friendly output.

Required fields (per challenge Part C):
    trace_id, store_id, endpoint, latency_ms, event_count, status_code

These are bound contextually by the request middleware — handlers should
just log normally and trust `contextvars` to attach them.
"""

from __future__ import annotations

import logging
import sys

import structlog

from app.core.config import get_settings


def configure_logging() -> None:
    """Idempotently configure structlog + stdlib logging.

    Call once during app startup.
    """
    settings = get_settings()

    # Bridge stdlib logging into structlog (uvicorn, sqlalchemy, etc.)
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=settings.log_level,
    )

    shared_processors: list = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
    ]

    if settings.log_json:
        renderer: structlog.types.Processor = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=True)

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.processors.format_exc_info,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.getLevelName(settings.log_level)
        ),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Return a structlog logger. Prefer module name as `name`."""
    return structlog.get_logger(name)
