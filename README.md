# Apex Retail · Store Intelligence System

**Real-time analytics for brick-and-mortar stores, computed from raw CCTV.**

End-to-end pipeline: `Raw CCTV → Detection → Event Stream → Intelligence API → Live Dashboard`.
**North-star metric:** offline store conversion rate (purchasers ÷ unique visitors).

> ✅ **Status: complete** — all 8 batches shipped. See [`BATCH_TRACKER.md`](BATCH_TRACKER.md).

---

## 90-Second Reviewer Demo (zero infra — no Docker, no dataset)

```powershell
# Terminal 1 — start the API + dashboard
.venv\Scripts\Activate.ps1
copy .env.example .env
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

Open <http://localhost:8000/dashboard?store=ST1008> in a browser.

```powershell
# Terminal 2 — replay the Brigade Road synthetic scenario at 1× speed
.venv\Scripts\Activate.ps1
python -m scripts.replay_events --speed 3
```

You'll see the dashboard update in real time — conversion rate, funnel
drop-off, zone heatmap, anomalies, and per-store stale-feed health all
refreshed via the WebSocket on every event burst.

```powershell
# Terminal 3 — interrogate the analytics endpoints directly
curl http://localhost:8000/stores/ST1008/metrics
curl http://localhost:8000/stores/ST1008/funnel
curl http://localhost:8000/stores/ST1008/heatmap
curl http://localhost:8000/stores/ST1008/anomalies
curl http://localhost:8000/health
```

OpenAPI: <http://localhost:8000/docs>

---

## Acceptance-Gate Path (Docker — for the rubric reviewer)

```bash
docker compose up --build -d
curl http://localhost:8000/health
```

The reviewer's full acceptance path runs without manual intervention:
- Postgres comes up via `docker-compose.yml`.
- The API container runs Alembic migrations on boot via `docker/entrypoint.sh`.
- `/Metrics` (capital M, per the Evaluation Framework) and `/metrics` both
  return identical JSON.

---

## Quick Start (local, no Docker — uses SQLite)

```powershell
cd "C:\path\to\Apex_Retail"
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
alembic upgrade head                 # creates ./data/apex.db
uvicorn app.main:app --reload
```

The default `.env.example` is configured for SQLite — no Postgres needed
locally. Switch to Postgres by uncommenting the bottom block of `.env.example`.

---

## Tests

```powershell
pytest -v                                   # full suite (~160 tests, ≤ 6s)
coverage run -m pytest && coverage report   # ≥ 70% per the rubric
```

Test layout:

| File | What it covers |
|---|---|
| `test_health.py` | `/health` shape + per-store STALE_FEED + sanitised 500 |
| `test_event_schema.py` | Pydantic event validation (closed enum, UTC, zone/duration rules) |
| `test_events_repo.py` | Idempotent insert (single + batch + race-safe) |
| `test_loaders.py` · `test_purplle_pos_loader.py` | POS / layout CSV/JSON loaders |
| `test_ingest_route.py` | `POST /events/ingest` (idempotency, 413, 503, 422) |
| `test_event_builder.py` · `test_brigade_scenario.py` | Per-track FSM (ENTRY/EXIT/ZONE_*/DWELL/BILLING_*) |
| `test_reid.py` · `test_staff_classifier.py` | Re-ID + staff classification |
| `test_emitter.py` · `test_yolo_backend.py` · `test_pipeline_cli.py` | Pipeline emitters + YOLO (mocked) |
| `test_sessions.py` · `test_pos_correlation.py` | Session-based grouping + ±5min POS join |
| `test_metrics_service.py` · `test_funnel_service.py` · `test_heatmap_service.py` | Pure analytics (zero state, conversion math, drop-off, intensity) |
| `test_routes_stores.py` | Route integration with seeded brigade scenario |
| `test_anomaly_rules.py` · `test_anomalies_route.py` | Rules + integration |
| `test_brigade_layout.py` · `test_migrations.py` | Layout + Alembic vs ORM drift detector |
| `test_broadcaster.py` · `test_dashboard_route.py` | WebSocket pub-sub + dashboard HTML |

---

## Project Structure

```
apex_retail/
├── app/                          # Intelligence API (Clean Architecture)
│   ├── api/                      # FastAPI routers (presentation)
│   │   ├── routes_health.py      # /health (per-store stale-feed)
│   │   ├── routes_events.py      # POST /events/ingest
│   │   ├── routes_stores.py      # /stores/{id}/{metrics,funnel,heatmap,anomalies}
│   │   └── routes_dashboard.py   # /dashboard + /ws/stores/{id}
│   ├── core/                     # config, logging, middleware, errors
│   ├── domain/                   # entities + pure rules (events, zones, anomaly)
│   ├── services/                 # use-cases (ingestion, sessions, metrics, funnel,
│   │                             # heatmap, pos_correlation, anomalies, broadcaster)
│   ├── infra/                    # DB, repos, loaders, migrations
│   ├── schemas/                  # Pydantic DTOs
│   ├── static/dashboard.html     # Vanilla JS + Chart.js dashboard
│   └── main.py                   # FastAPI app factory
├── pipeline/                     # Detection pipeline
│   ├── detector.py · event_builder.py · synthetic_backend.py · yolo_backend.py
│   ├── reid.py · staff_classifier.py · emitter.py · run.py
│   ├── layouts/brigade_road.py   # Real Purplle Brigade Road, Bangalore (8 zones)
│   └── scenarios/brigade.py      # 5-archetype 90-second demo scenario
├── tests/                        # pytest (~160 tests, >70% coverage)
├── scripts/                      # CLI utilities (load_pos, load_layout, replay_events)
├── docs/
│   ├── DESIGN.md                 # architecture + AI-assisted decisions
│   └── CHOICES.md                # 5 decisions, fully reasoned
├── data/                         # CCTV clips, POS, layout (gitignored)
├── docker/Dockerfile.api · docker/entrypoint.sh
├── docker-compose.yml
├── alembic.ini · migrations/
├── requirements.txt              # API + tests
├── requirements-pipeline.txt     # Optional: torch + cv2 for real-video YOLO
├── pyproject.toml
├── .env.example
└── BATCH_TRACKER.md
```

---

## Configuration

All runtime config flows through `app/core/config.py` (pydantic-settings).
See [`.env.example`](.env.example) for every knob.

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `local` | `local` / `dev` / `prod` |
| `LOG_LEVEL` | `INFO` | DEBUG / INFO / WARNING / ERROR |
| `LOG_JSON` | `false` | `true` → JSON logs (prod); `false` → human-readable |
| `API_PORT` | `8000` | API listen port |
| `DB_DRIVER` | `sqlite` | `sqlite` (default) or `postgresql+psycopg` |
| `DB_NAME` | `./data/apex.db` | SQLite path or Postgres database name |
| `EVENT_INGEST_BATCH_MAX` | `500` | Max events per `/events/ingest` call |
| `SESSION_GAP_MINUTES` | `10` | Gap that splits one visit into two sessions |
| `POS_CORRELATION_WINDOW_MINUTES` | `5` | ±N min match for billing-zone → POS row |
| `STALE_FEED_THRESHOLD_MINUTES` | `10` | `/health` STALE_FEED warning threshold |

---

## Acceptance Gate Status (final)

| Check | Status | Where |
|---|---|---|
| `docker compose up` starts the API unattended | ✅ | `docker-compose.yml` + `docker/entrypoint.sh` (runs migrations on boot) |
| `/Metrics` endpoint returns valid response | ✅ | `app/api/routes_stores.py` registers both `/metrics` and `/Metrics` |
| Detection pipeline produces structured events | ✅ | `python -m pipeline.run --detector synthetic --dry-run` |
| `DESIGN.md` and `CHOICES.md` present and non-trivial | ✅ | DESIGN ~700 words · CHOICES 5 decisions, ~3,500 words combined |
| System does not crash during basic execution | ✅ | 160 tests, all green |

---

## License & Data

Challenge artefacts (CCTV clips, POS records, layout XLSX) are **not redistributed**
in this repository — they live under `data/` and are gitignored. The
synthetic Brigade Road scenario in `pipeline/scenarios/brigade.py` is the
authored stand-in we use for demos and tests.
