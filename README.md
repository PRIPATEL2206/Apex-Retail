# Apex Retail · Store Intelligence System

**Real-time analytics for 40 brick-and-mortar stores, computed from raw CCTV.**

End-to-end pipeline: `Raw CCTV → Detection → Event Stream → Intelligence API → Live Dashboard`.
North-star metric: **offline store conversion rate**.

> 🚧 Status: **Batch 1 of 8 — Project Foundation**.
> The API boots, `/health` is live, and `docker compose up` works.
> Detection pipeline, ingestion, and analytics endpoints land in subsequent batches
> (see [BATCH_TRACKER.md](BATCH_TRACKER.md)).

---

## Quick Start (no Docker, no Postgres — uses SQLite)

```powershell
cd "C:\path\to\Apex_Retail"
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
alembic upgrade head                 # creates data/apex.db
uvicorn app.main:app --reload
```

Then:

```powershell
curl http://localhost:8000/health
```

Expected:

```json
{
  "status": "ok",
  "service": "apex-retail-store-intelligence",
  "version": "0.1.0",
  "environment": "local",
  "timestamp": "2026-...",
  "dependencies": [{"name": "postgres", "healthy": true, "detail": null}]
}
```

OpenAPI docs: <http://localhost:8000/docs>

> Note: `dependencies[].name` is `"postgres"` for historical reasons — when
> the SQLite branch is active, the ping still runs against whatever
> `DB_DRIVER` points at. Cosmetic; will be cleaned up in Batch 7.

---

## Acceptance-gate path (Docker — for reviewers)

```bash
docker compose up --build -d
curl http://localhost:8000/health
```

---

## Local Development (without Docker)

The repo ships with a pre-existing `.venv/` (Python 3.11). Activate it and run:

### Windows (PowerShell)
```powershell
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Windows (Git Bash) / macOS / Linux
```bash
source .venv/Scripts/activate    # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Then in another terminal:
```bash
curl http://localhost:8000/health
```

---

## Tests

```bash
pytest -v                                   # run unit tests
coverage run -m pytest && coverage report   # with coverage
```

Coverage target rises to **70%** in Batch 8 (per challenge Part C).

---

## Project Structure

```
apex_retail/
├── app/                          # Intelligence API (Clean Architecture)
│   ├── api/                      # FastAPI routers (presentation)
│   │   └── routes_health.py      # /health
│   ├── core/                     # config, logging, middleware, errors
│   ├── domain/                   # entities + pure rules         (Batch 2+)
│   ├── services/                 # use-cases                     (Batch 3+)
│   ├── infra/                    # DB, repos, adapters           (Batch 2+)
│   └── main.py                   # FastAPI app factory
├── pipeline/                     # Detection pipeline             (Batch 4+)
├── tests/                        # pytest (>=70% by Batch 8)
├── docs/
│   ├── DESIGN.md                 # architecture + AI-assisted decisions
│   └── CHOICES.md                # 3 decisions, fully reasoned
├── data/                         # CCTV clips, POS, layout (gitignored)
├── docker/Dockerfile.api
├── docker-compose.yml            # `docker compose up` from repo root
├── requirements.txt
├── pyproject.toml
├── .env.example
└── BATCH_TRACKER.md              # batch-by-batch progress
```

---

## Configuration

All runtime config flows through `app/core/config.py` (pydantic-settings) and is
sourced from `.env`. See [`.env.example`](.env.example) for every knob.

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `local` | `local` / `dev` / `prod` |
| `LOG_LEVEL` | `INFO` | Standard log levels |
| `LOG_JSON` | `false` | `true` → JSON logs (prod); `false` → human-readable |
| `API_PORT` | `8000` | API listen port |
| `DB_HOST` | `localhost` | Set to `db` inside docker-compose |
| `STALE_FEED_THRESHOLD_MINUTES` | `10` | `/health` STALE_FEED warning threshold |

---

## Acceptance Gate Status (current)

| Check | Status | Notes |
|---|---|---|
| 1. `docker compose up` starts the API | ✅ | Batch 1 |
| 2. README explains how to run detection pipeline | ✅ | Batch 4 — see Demo recipe below |
| 3. `POST /events/ingest` accepts events | ✅ | Batch 3 — idempotent, batch-capped, 503 on DB-down |
| 4. `GET /stores/.../metrics` returns valid JSON | ✅ | Batch 6 — also `/Metrics` capital alias |
| 5. `DESIGN.md` & `CHOICES.md` >250 words each | ✅ | Filled across batches; finalised in Batch 8 |

---

## 90-second Demo Recipe (no Docker, no dataset)

```powershell
# Terminal 1 — start the API
.venv\Scripts\Activate.ps1
copy .env.example .env
alembic upgrade head
uvicorn app.main:app --reload

# Terminal 2 — drive the synthetic Brigade Road scenario into the API
python -m pipeline.run --detector synthetic --api-url http://localhost:8000

# Terminal 2 — query the analytics endpoints
curl http://localhost:8000/stores/ST1008/metrics
curl http://localhost:8000/stores/ST1008/funnel
curl http://localhost:8000/stores/ST1008/heatmap
curl http://localhost:8000/stores/ST1008/anomalies
curl http://localhost:8000/health
```

The synthetic Brigade scenario walks 8 visitors (1 buyer / 2 re-entry tracks
/ 3 group / 1 abandoner / 1 staff) through the 8-zone Brigade Road layout
and exercises every event type — REENTRY, BILLING_QUEUE_JOIN/ABANDON, DWELL,
group entries with `group_size`, and staff exclusion.

---

## License & Data

Challenge artefacts (CCTV clips, POS records, etc.) are **not redistributed**
in this repository — they live under `data/` and are gitignored.
