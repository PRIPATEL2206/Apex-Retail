# Batch Tracker

## Project: Apex Retail — Store Intelligence System

**Goal:** End-to-end CCTV → real-time analytics API for 40 retail stores.
**North Star:** Offline Store Conversion Rate.
**Stack:** Python 3.11 (.venv) · FastAPI · PostgreSQL · YOLOv8 · ByteTrack · Docker.

---

### Batch Plan

| # | Batch | Scope | Status |
|---|-------|-------|--------|
| 1 | Project Foundation | Skeleton, config, structured logging, `/health`, docker-compose, smoke tests | ✅ Completed |
| 2 | Event Schema & Data Layer | Pydantic v2 event schema, SQLAlchemy models, Alembic migration, repositories, POS + layout loaders | ✅ **Completed** |
| 3 | Ingestion API + Idempotency | `POST /events/ingest`, dedup on `event_id`, partial-success errors, structured access logs, graceful 503 | ⬜ Pending |
| 4 | Detection Pipeline — Core | YOLOv8 + ByteTrack, frame→timestamp, zone mapping, ENTRY/EXIT/ZONE_*/DWELL emission | ⬜ Pending |
| 5 | Detection Pipeline — Intelligence | Re-ID for REENTRY, staff classifier, group entry, queue logic, cross-camera dedup | ⬜ Pending |
| 6 | Intelligence Endpoints | `/metrics`, `/funnel`, `/heatmap` + POS correlation (5-min window) | ⬜ Pending |
| 7 | Anomalies + Health + Polish | `/anomalies`, `/health` (stale feed), graceful degradation | ⬜ Pending |
| 8 | Live Dashboard + Tests + Docs | WebSocket UI, ≥70% test coverage, final `DESIGN.md` + `CHOICES.md`, README polish | ⬜ Pending |

---

### Current Batch

**Batch 2 · Event Schema & Data Layer — ✅ Completed**

#### Deliverables

**Domain layer (pure, no I/O):**
- `app/domain/events.py` — `EventType` closed enum + `ZONE_BOUND_EVENTS` /
  `ZONE_FORBIDDEN_EVENTS` / `DURATION_EVENTS` invariants.
- `app/domain/zones.py` — `Zone` / `StoreLayout` dataclasses with point-in-polygon math.

**Schemas:**
- `app/schemas/events.py` — Pydantic v2 `Event` with type-conditional validators
  (zone required/forbidden, duration required for DWELL/BILLING_*, bbox shape,
  UTC enforcement, `extra="allow"` for forward compatibility), plus
  `EventBatchIngestRequest` / `EventBatchIngestResponse` ready for Batch 3.
- `app/schemas/pos.py` — `POSTransaction` with `Decimal` amounts and tz fixup.

**Infrastructure:**
- `app/infra/db.py` — sync SQLAlchemy engine, session factory, `session_scope()`,
  `ping()` (for `/health`), `reset_engine_for_tests()`.
- `app/infra/models.py` — ORM models (events, pos_transactions, store_layouts)
  with the indexes analytics endpoints will need in Batch 6.
- `app/infra/repositories/events_repo.py` — idempotent `insert_many` with
  per-event outcomes and a race-safe duplicate path.
- `app/infra/repositories/pos_repo.py` — composite-key (`store_id`, `txn_id`) upsert.
- `app/infra/repositories/layout_repo.py` — JSON-blob per store.
- `app/infra/loaders/pos_loader.py` — header-alias-tolerant CSV → `POSTransaction`.
- `app/infra/loaders/layout_loader.py` — `store_layout.json` → `StoreLayout`.

**Migrations:**
- `alembic.ini`, `migrations/env.py`, `migrations/script.py.mako`, and the
  baseline migration `migrations/versions/0001_initial.py`. Alembic runs at
  container startup via `docker/entrypoint.sh`.

**API:**
- `/health` upgraded with a `dependencies` array carrying the postgres ping
  outcome — degrades gracefully (`status: degraded`) when DB is unreachable.

**CLIs:**
- `python -m scripts.load_pos` — loads `data/pos_transactions.csv` (idempotent).
- `python -m scripts.load_layout` — loads `data/store_layout.json`.

**Tests (new in this batch):**
- `tests/test_event_schema.py` — closed enum, UTC enforcement, zone/duration
  rules, bbox shape, confidence range, JSON round-trip, extra-field preservation.
- `tests/test_events_repo.py` — happy path, idempotency, mixed batches,
  optional-field persistence, latest-timestamp.
- `tests/test_loaders.py` — POS canonical + alias headers, missing column,
  bad timestamp; layout polygon validation.
- `tests/test_sample_events.py` — every line of `data/sample_events.jsonl`
  validates (skips cleanly when dataset isn't provisioned).
- `tests/test_migrations.py` — Alembic head matches `Base.metadata` (drift detector).
- `tests/test_health.py` — extended for the new `dependencies` field.

**Docs:**
- `docs/DESIGN.md` — current architecture, table layout, idempotency strategy.
- `docs/CHOICES.md` — Decision 2 written up.

---

### Notes & Decisions

**B2.1** **One denormalised events table** with a closed `event_type` enum (full
rationale in `CHOICES.md` · Decision 2). Idempotency is one UNIQUE constraint;
forward-compat lives in a `payload` JSON column.

**B2.2** **UTC enforcement.** Pydantic rejects naïve timestamps. Pipeline producers
must emit ISO-8601 with offset (`Z` or `+00:00`). The brief explicitly penalises
silent data fixups, so we surface, never coerce.

**B2.3** **Race-safe idempotency without ON CONFLICT.** Pre-fetch existing IDs +
UNIQUE constraint catches concurrent producers. Portable to SQLite (used in
tests) and Postgres (prod).

**B2.4** **`pool_pre_ping=True`** on the engine — survives Postgres restarts
without restarting the API.

**B2.5** **Migrations on container start** via `docker/entrypoint.sh` so a
fresh `docker compose up` is self-contained. Acceptance gate stays green.

**B2.6** **Loader robustness.** POS CSV accepts a few header aliases
(`amount`/`total` for `basket_inr`, `time` for `timestamp`). Anything else
fails loud — no silent column dropping.

**B2.7** **Migration-vs-ORM conformance test** (`test_migrations.py`) catches
the most common project-rot pattern: a model field added without a matching
migration. Runs in CI.

---

### Open Items / Risks Carried Into Next Batch

- **Verify** corporate proxy doesn't block `pip install` of `psycopg[binary]`
  and `alembic` (they're pure-wheel; should be fine).
- **Dataset (`data/sample_events.jsonl`) not yet present** — `test_sample_events`
  will skip cleanly until it is.
- **Postgres in docker-compose** — first `docker compose up` has to pull the
  postgres:16-alpine image (~10 MB). On a Lilly proxy that may need allowlisting.
- Batch 3 will wire the ingest route on top of `EventRepository.insert_many`
  and add the response envelope already declared in `schemas/events.py`.
