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
| 2 | Event Schema & Data Layer | Pydantic v2 event schema, SQLAlchemy models, Alembic migration, repositories, POS + layout loaders | ✅ Completed |
| 3 | Ingestion API + Idempotency | `POST /events/ingest`, dedup on `event_id`, partial-success errors, structured access logs, graceful 503 | ✅ **Completed** |
| 4 | Detection Pipeline — Core | YOLOv8 + ByteTrack, frame→timestamp, zone mapping, ENTRY/EXIT/ZONE_*/DWELL emission | ⬜ Pending |
| 5 | Detection Pipeline — Intelligence | Re-ID for REENTRY, staff classifier, group entry, queue logic, cross-camera dedup | ⬜ Pending |
| 6 | Intelligence Endpoints | `/metrics`, `/funnel`, `/heatmap` + POS correlation (5-min window) | ⬜ Pending |
| 7 | Anomalies + Health + Polish | `/anomalies`, `/health` (stale feed), graceful degradation | ⬜ Pending |
| 8 | Live Dashboard + Tests + Docs | WebSocket UI, ≥70% test coverage, final `DESIGN.md` + `CHOICES.md`, README polish | ⬜ Pending |

---

### Current Batch

**Batch 3 · Ingestion API + Idempotency — ✅ Completed**

#### Deliverables

**API:**
- `app/api/routes_events.py` — `POST /events/ingest` returning 202 with a
  per-event results array. Maps `BatchTooLargeError` → 413, schema errors → 422,
  `DependencyUnavailableError` → 503, anything else → sanitised 500.

**Application service:**
- `app/services/ingestion.py` — `IngestionService.ingest()`. Owns the DB
  transaction boundary, translates `OperationalError` → `DependencyUnavailableError`,
  binds `event_count`/`accepted`/`duplicates`/`rejected` to the request log
  contextvars so the trailing `request.completed` line is fully reconcilable.

**Wiring:**
- `app/main.py` — events router registered alongside health.
- `docs/DESIGN.md` — added the ingest contract section.

**Tests (12 new):**
- `tests/test_ingest_route.py`
  - happy path (3 events → 202, accepted=3, DB rowcount = 3)
  - re-ingest is idempotent (2nd POST → all duplicate, rowcount unchanged)
  - mixed batch (2 dups + 2 new → exact per-event statuses)
  - intra-batch duplicate `event_id` (1 accepted, 1 duplicate)
  - schema violation → 422 + `VALIDATION_ERROR` envelope, no stack leak
  - naive timestamp rejected at the route
  - unknown event type rejected
  - empty events list rejected (`min_length=1`)
  - batch-over-cap → 413 + `BATCH_TOO_LARGE` envelope (cap monkeypatched to 3)
  - DB-down → 503 + `DEPENDENCY_UNAVAILABLE` envelope (session_scope monkeypatched)
  - batch at cap succeeds (200 events, capped for test speed)
  - rich event (DWELL with zone/duration/track_id/is_staff/bbox) round-trips through DB

**Docs:**
- `docs/CHOICES.md` — Decision 3 written (idempotency at API layer + DB safety net).

---

### Notes & Decisions

**B3.1** **HTTP 202 (not 201)** for partial-successful batches. The response
body's per-event `results` array is the source of truth, not the status code.

**B3.2** **Two-layer idempotency.** App-layer dedup gives producers honest
per-event feedback; the DB UNIQUE constraint catches concurrent-producer
races. Full rationale in `CHOICES.md` Decision 3.

**B3.3** **`DependencyUnavailableError` is the only 503 path.** Any other
DB error → sanitised 500 (we don't tell clients to retry on a state we
don't understand).

**B3.4** **Service binds contextvars; route binds `event_count` early.**
That way the access log is informative even if the route returns early
(413 / 422) before the service runs.

**B3.5** **Batch cap enforced at the route, not the schema.** Pydantic
`max_length` would emit a 422; the brief expects "batch too large" semantics
to be distinguishable from "your event is malformed", so we use a 413 with a
dedicated error code and the actual/allowed counts in `details`.

**B3.6** **No FastAPI `Depends`-based DI for the service yet.** Plain
construction (`IngestionService()`) keeps the test surface tiny. We'll
introduce DI in Batch 6 when there are 3+ services and stub-able behaviour
to swap in tests.

---

### Open Items / Risks Carried Into Next Batch

- **Verify** that `pytest -v` is **green end-to-end** on your venv before we
  start Batch 4 (~ 39 tests across 8 files).
- The brief's "rejected" status is reserved for cases where the schema passed
  but a downstream rule failed (e.g. unknown store). For now, schema failure
  emits 422 (whole batch) — we don't currently emit per-event "rejected"
  outcomes. We'll revisit if Batch 6 surfaces the need.
- Detection pipeline (Batch 4) needs the dataset (`data/clips/`,
  `data/store_layout.json`). If it's not on disk yet, we'll generate
  events from `sample_events.jsonl` to keep the pipeline end-to-end testable.
