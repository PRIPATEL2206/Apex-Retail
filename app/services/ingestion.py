"""IngestionService.

Orchestrates a single ingest call:

    1. Open a transactional session (or fail fast with `DependencyUnavailableError`
       if the DB is unreachable — surfaced as 503 by the route).
    2. Hand the validated events to `EventRepository.insert_many` for idempotent
       persistence.
    3. Aggregate the per-event outcomes into a stable summary the route returns.

Validation has already happened at the schema layer — this service trusts the
inputs are syntactically valid and focuses on persistence + orchestration.
"""

from __future__ import annotations

from dataclasses import dataclass

import structlog
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from app.core.errors import DependencyUnavailableError
from app.core.logging import get_logger
from app.infra.db import session_scope
from app.infra.repositories.events_repo import EventRepository, IngestOutcome
from app.schemas.events import Event

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class IngestionSummary:
    """Plain DTO returned to the route layer."""

    accepted: int
    duplicates: int
    rejected: int
    outcomes: list[IngestOutcome]


class IngestionService:
    """Single entrypoint for event ingestion."""

    def ingest(self, events: list[Event]) -> IngestionSummary:
        """Persist a batch idempotently and return a per-event summary.

        Raises:
            DependencyUnavailableError: DB is unreachable (route returns 503).
        """
        if not events:
            return IngestionSummary(accepted=0, duplicates=0, rejected=0, outcomes=[])

        try:
            with session_scope() as session:
                repo = EventRepository(session)
                outcomes = repo.insert_many(events)
        except OperationalError as exc:
            # Connection refused / pool exhausted / DB restart mid-flight, etc.
            logger.error("ingest.db_unavailable", error=str(exc))
            raise DependencyUnavailableError(
                "Database is unavailable; events were not persisted.",
                details={"hint": "retry the same batch — ingest is idempotent"},
            ) from exc
        except SQLAlchemyError as exc:
            # Any other ORM-level failure: don't leak SQL to the client; let
            # the global handler turn it into a sanitised 500.
            logger.exception("ingest.db_error")
            raise

        accepted = sum(1 for o in outcomes if o.status == "accepted")
        duplicates = sum(1 for o in outcomes if o.status == "duplicate")
        rejected = sum(1 for o in outcomes if o.status == "rejected")

        # Bind for the access log so the trailing `request.completed` line
        # carries useful counters without the route having to re-log.
        structlog.contextvars.bind_contextvars(
            event_count=len(events),
            accepted=accepted,
            duplicates=duplicates,
            rejected=rejected,
        )
        logger.info(
            "ingest.completed",
            event_count=len(events),
            accepted=accepted,
            duplicates=duplicates,
            rejected=rejected,
        )

        return IngestionSummary(
            accepted=accepted,
            duplicates=duplicates,
            rejected=rejected,
            outcomes=outcomes,
        )
