# Batch Tracker

## Project: Apex Retail — Store Intelligence System

**Goal:** End-to-end CCTV → real-time analytics API for 40 retail stores.
**North Star:** Offline Store Conversion Rate.
**Stack:** Python 3.11 (.venv) · FastAPI · PostgreSQL · YOLOv8 · ByteTrack · Docker.

---

### Batch Plan

| # | Batch | Scope | Status |
|---|-------|-------|--------|
| 1 | Project Foundation | Skeleton, config, structured logging, `/health`, docker-compose, smoke tests | ✅ **Completed** |
| 2 | Event Schema & Data Layer | Pydantic event schema, SQLAlchemy models, Alembic migrations, repositories, POS + layout loaders | ⬜ Pending |
| 3 | Ingestion API + Idempotency | `POST /events/ingest`, dedup on `event_id`, partial-success errors, structured access logs, graceful 503 | ⬜ Pending |
| 4 | Detection Pipeline — Core | YOLOv8 + ByteTrack, frame→timestamp, zone mapping, ENTRY/EXIT/ZONE_*/DWELL emission | ⬜ Pending |
| 5 | Detection Pipeline — Intelligence | Re-ID for REENTRY, staff classifier, group entry, queue logic, cross-camera dedup | ⬜ Pending |
| 6 | Intelligence Endpoints | `/metrics`, `/funnel`, `/heatmap` + POS correlation (5-min window) | ⬜ Pending |
| 7 | Anomalies + Health + Polish | `/anomalies`, `/health` (stale feed), graceful degradation | ⬜ Pending |
| 8 | Live Dashboard + Tests + Docs | WebSocket UI, ≥70% test coverage, final `DESIGN.md` + `CHOICES.md`, README polish | ⬜ Pending |

---

### Current Batch

**Batch 1 · Project Foundation — ✅ Completed**

Deliverables shipped:

- `app/` — Clean-Architecture skeleton:
  - `app/main.py` — FastAPI factory with lifespan hooks.
  - `app/core/config.py` — pydantic-settings (12-factor).
  - `app/core/logging.py` — structlog (JSON or console).
  - `app/core/middleware.py` — `trace_id`, `endpoint`, `latency_ms`, `status_code` per request.
  - `app/core/errors.py` — global handlers, structured envelope, no stack-trace leaks, 503 path ready.
  - `app/api/routes_health.py` — `GET /health` (status, service, version, env, timestamp).
- `pipeline/`, `scripts/`, `app/services/`, `app/domain/`, `app/infra/` — empty packages reserved for upcoming batches.
- `docker/Dockerfile.api` — slim Python 3.11, non-root user, healthcheck.
- `docker-compose.yml` (repo root) — `db` (Postgres 16) + `api` services with health-gated startup.
- `requirements.txt`, `pyproject.toml` (pytest + coverage + ruff config).
- `.env.example`, `.gitignore`, `.dockerignore`.
- `tests/conftest.py` + `tests/test_health.py` — fixture, /health happy path, root, 404, sanitised 500.
- `README.md` — 5-command quick-start, dev workflow, structure, acceptance-gate matrix.
- `docs/DESIGN.md`, `docs/CHOICES.md` — placeholders to be filled across batches.
- `data/README.md` — dataset placement instructions.

---

### Notes & Decisions

**B1.1** Using existing `.venv/` at project root (Python expected ≥3.10 — verified at smoke-test step on user's machine).

**B1.2** Using **PostgreSQL 16** (not SQLite) for the API even at dev scale, because:
- Time-window queries on event timestamps benefit from real indexing.
- The challenge expects production-aware behaviour; using prod-ish infra in dev catches bugs earlier.
- docker-compose makes Postgres zero-effort for the reviewer.

**B1.3** Compose at **repo root**, Dockerfile in `docker/` — keeps the acceptance-gate command (`docker compose up`) obvious while keeping image artefacts grouped.

**B1.4** **structlog** chosen over stdlib JSON formatter because per-request context binding (`bind_contextvars`) is the cleanest way to attach `trace_id` / `store_id` / `event_count` to every log line without threading them as args.

**B1.5** **trace_id** generated server-side but honours an inbound `x-trace-id` header so an upstream load balancer / dashboard can propagate.

**B1.6** **Error envelope** is `{"error": {"code", "message", "details"}}` — stable shape across handlers; clients can switch on `code` (e.g. `DEPENDENCY_UNAVAILABLE`) instead of HTTP status alone.

**B1.7** `LOG_JSON=true` is the default inside `docker-compose.yml` (production-ish), `LOG_JSON=false` in `.env.example` for local readability.

**B1.8** **No DB connection in Batch 1.** Postgres service is up, but the API never opens a connection until Batch 2 wires SQLAlchemy. This keeps Batch 1's smoke test runnable even if the DB is unhealthy.

---

### Open Items / Risks Carried Into Next Batch

- **Verify** `.venv` Python version is ≥3.10 on user's machine (smoke-test step).
- **Verify** corporate proxy does not block `pip install -r requirements.txt` and `docker pull postgres:16-alpine` / `python:3.11-slim`.
- Dataset (`data/clips/`, `pos_transactions.csv`, `sample_events.jsonl`, `assertions.py`) **not yet present** — does not block Batches 1–3.
