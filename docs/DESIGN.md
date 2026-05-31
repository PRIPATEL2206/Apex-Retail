# DESIGN.md

> Living document. Filled out incrementally each batch. Final form ships in Batch 8.

## Architecture (current state — Batch 2)

Clean Architecture, four layers — each with concrete files now:

```
Presentation  →  app/api/                  GET /health
                                           (event ingest in Batch 3)

Application   →  app/services/             (populated from Batch 3)

Domain        →  app/domain/events.py      EventType enum, zone-bound rules
                 app/domain/zones.py       Zone, StoreLayout, point-in-polygon

Infrastructure→  app/infra/db.py           SQLAlchemy engine + session factory
                 app/infra/models.py       ORM (events, pos_transactions, store_layouts)
                 app/infra/repositories/   EventRepository, POSRepository, StoreLayoutRepository
                 app/infra/loaders/        pos_loader.py, layout_loader.py
                 migrations/               Alembic baseline (0001_initial)
```

Cross-cutting:
- `app/core/config.py` — pydantic-settings, the only source of env-driven config (incl. SQLite branch).
- `app/core/logging.py` — structlog (JSON or console).
- `app/core/middleware.py` — `trace_id`, `endpoint`, `latency_ms`, `status_code` per request.
- `app/core/errors.py` — global exception handlers; structured envelope; never leaks stack traces.

## Data Layer

### Tables

| Table | PK / Uniqueness | Indexes | Notes |
|---|---|---|---|
| `events` | `id` (surrogate) · UNIQUE(`event_id`) | `(store_id, timestamp)`, `(store_id, zone_id, timestamp)`, plus per-column on hot filters | Append-only; idempotent on `event_id` |
| `pos_transactions` | `id` (surrogate) · UNIQUE(`store_id`, `txn_id`) | `(store_id, timestamp)` | Idempotent re-load of CSV |
| `store_layouts` | `store_id` (PK) | — | One JSON blob per store |

### Idempotency strategy

* **Events:** pre-fetch existing `event_id`s in the input batch, insert only
  the unseen ones, and rely on the UNIQUE constraint as a race-safety net. If
  a concurrent ingest collides on the unique key, the repo rolls back the
  flush, re-classifies the now-existing IDs as `duplicate`, and reflushes the
  truly-new rows. Portable across SQLite and Postgres (no `ON CONFLICT`).
* **POS:** pre-fetch existing `(store_id, txn_id)` tuples and skip them.

### Dialect portability

The Alembic migration uses dialect-neutral types (`String`, `Integer`,
`DateTime(timezone=True)`, `Numeric`, `JSON`). SQLite ignores tz on
timestamps — fine for unit tests; Postgres preserves it in prod.

## AI-Assisted Decisions

_Expanded in Batches 4–8 as the interesting decisions land._

1. **(Batch 4)** Detection model selection.
2. **(Batch 5)** Re-ID strategy for REENTRY.
3. **(Batch 7)** Anomaly detection windowing.

## Observability

Every request emits one structured log line carrying `trace_id`, `endpoint`,
`method`, `latency_ms`, `status_code` plus any contextvars bound by the
handler (e.g. `store_id`, `event_count` in Batch 3). Exceptions are logged
with full traceback server-side; clients receive only the structured envelope.
