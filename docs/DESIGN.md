# DESIGN.md

> Living document. Filled out incrementally each batch. Final form ships in Batch 8.

## Architecture (current state — Batch 5)

Clean Architecture, four layers — each with concrete files now:

```
Presentation  →  app/api/routes_health.py   GET /health  (DB ping + status)
                 app/api/routes_events.py   POST /events/ingest

Application   →  app/services/ingestion.py  IngestionService

Domain        →  app/domain/events.py       EventType enum, zone-bound rules
                 app/domain/zones.py        Zone, StoreLayout, point-in-polygon

Infrastructure→  app/infra/db.py            SQLAlchemy engine + session factory
                 app/infra/models.py        ORM (events, pos_transactions, store_layouts)
                 app/infra/repositories/    EventRepository, POSRepository, StoreLayoutRepository
                 app/infra/loaders/         pos_loader.py · purplle_pos_loader.py · layout_loader.py
                 migrations/                Alembic baseline (0001_initial)

Pipeline      →  pipeline/detector.py            DetectorBackend protocol + Detection / DetectorFrame
                 pipeline/event_builder.py       Per-track FSM → Events (Re-ID + staff + groups)
                 pipeline/synthetic_backend.py   Scripted visitors (demo / tests)
                 pipeline/yolo_backend.py        YOLOv8 + ByteTrack (lazy imports)
                 pipeline/reid.py                ReIDIndex (cosine on 64-D descriptors)
                 pipeline/staff_classifier.py    Labeled / UniformColor / Composite / VLM stub
                 pipeline/emitter.py             DryRunEmitter / HttpEmitter (with retry)
                 pipeline/run.py                 CLI: python -m pipeline.run --detector ...
                 pipeline/layouts/brigade_road.py   Real Brigade Road (Bangalore) 8-zone layout
                 pipeline/scenarios/brigade.py      5-archetype 90s demo (buyer/reentry/group/abandoner/staff)
                 pipeline/demo_layout.py         Compatibility shim → brigade layout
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

_Expanded in Batches 6–8 as the interesting decisions land._

1. **(Batch 4)** Detection model selection — see `CHOICES.md` Decision 1.
2. **(Batch 5)** Re-ID, staff exclusion, group entry — see `CHOICES.md` Decision 4.
3. **(Batch 7)** Anomaly detection windowing.

## Observability

Every request emits one structured log line carrying `trace_id`, `endpoint`,
`method`, `latency_ms`, `status_code` plus any contextvars bound by the
handler. For ingest, this includes `event_count`, `accepted`, `duplicates`,
and `rejected` — one log line tells you everything about what landed.
Exceptions are logged with full traceback server-side; clients receive only
the structured envelope.

## Ingest contract

```
POST /events/ingest
{
  "events": [<Event>, ...]                 // 1..EVENT_INGEST_BATCH_MAX
}

→ 202 Accepted
{
  "accepted": int, "duplicates": int, "rejected": int,
  "results": [{"event_id": "...", "status": "accepted|duplicate|rejected", "reason": null|str}]
}

→ 413 BATCH_TOO_LARGE         (batch size > cap)
→ 422 VALIDATION_ERROR        (any event fails Pydantic schema)
→ 503 DEPENDENCY_UNAVAILABLE  (DB unreachable; retry the same batch — ingest is idempotent)
→ 500 INTERNAL_ERROR          (unexpected; sanitised — never leaks stack)
```
