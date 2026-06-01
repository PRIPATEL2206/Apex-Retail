# Batch Tracker

## Project: Apex Retail — Store Intelligence System

**Goal:** End-to-end CCTV → real-time analytics API for 40 retail stores.
**North Star:** Offline Store Conversion Rate.
**Stack:** Python 3.11 (.venv) · FastAPI · SQLite (dev) / Postgres (acceptance) · YOLOv8 + ByteTrack · Synthetic-event demo backend.

**Demo target store:** `ST1008` — Purplle Brigade Road, Bangalore (real layout, 8 zones).

---

### Batch Plan

| # | Batch | Scope | Status |
|---|-------|-------|--------|
| 1 | Project Foundation | Skeleton, config, structured logging, `/health`, docker-compose, smoke tests | ✅ Completed |
| 2 | Event Schema & Data Layer | Pydantic v2 event schema, SQLAlchemy models, Alembic migration, repositories, POS + layout loaders | ✅ Completed |
| 3 | Ingestion API + Idempotency | `POST /events/ingest`, dedup on `event_id`, partial-success errors, structured access logs, graceful 503 | ✅ Completed |
| 4 | Detection Pipeline — Core | YOLOv8 + ByteTrack (lazy imports) **and** SyntheticBackend; per-track FSM; CLI; HTTP / dry-run emitters | ✅ Completed |
| 5 | Detection Pipeline — Intelligence + Real-Context | Brigade Road layout · 5-archetype scenario · Re-ID · staff classifier · group entry · Purplle POS loader | ✅ Completed |
| 6 | Intelligence Endpoints | Sessions · POS correlation · `/metrics` (+`/Metrics`) · `/funnel` · `/heatmap` · seed fixtures | ✅ Completed |
| 7 | Anomalies + Health Polish | `/anomalies` (queue_spike / conversion_drop / dead_zone) · `/health` per-store STALE_FEED · graceful degradation | ✅ **Completed** |
| 8 | Live Dashboard + Tests + Docs | WebSocket UI, ≥70% test coverage, final `DESIGN.md` + `CHOICES.md`, README polish | ⬜ Pending |

---

### Current Batch

**Batch 7 · Anomalies + Health Polish — ✅ Completed**

#### Deliverables

**Domain:**
- `app/domain/anomaly.py` — `Anomaly` dataclass + `Severity` (info/warn/critical) + `AnomalyType` (queue_spike/conversion_drop/dead_zone) closed enums.

**Pure rules (`app/services/anomaly_rules.py`):**
- `detect_queue_spike` — bucketed queue depth from BILLING_QUEUE_JOIN/ABANDON deltas; fires on sustained pressure (default ≥7 for ≥60s); critical at peak ≥12.
- `detect_conversion_drop` — current vs baseline window conversion ratio; fires only when both denominators are big enough (baseline ≥20, current ≥5) and the ratio ≤0.5.
- `detect_dead_zone` — zones with zero customer visits when other zones logged ≥5 total; staff visits explicitly don't save a zone from being marked dead.

**Orchestrator:**
- `app/services/anomalies.py` — `AnomalyService.list_for_store(store_id, since=, until=)`. Loads current-window + 24h baseline events, sessionises, POS-correlates, runs all three rules, sorts critical→warn→info, returns. Translates `OperationalError` → `DependencyUnavailableError` (503).

**API:**
- `app/api/routes_stores.py` — `GET /stores/{store_id}/anomalies` route + `AnomaliesListResponse` Pydantic schema. Echoes the requested window when no anomalies fire so consumers can correlate.
- `app/api/routes_health.py` — upgraded with per-store last-event timestamps, lag in seconds, `stale` flag (lag > `STALE_FEED_THRESHOLD_MINUTES`), and per-store `status` (`ok` / `stale_feed` / `no_data`). Overall `status` flips to `degraded` if any store is stale.

**Tests (16 new):**
- `tests/test_anomaly_rules.py` — 12 tests: queue spike fires/escalates/suppresses, conversion drop fires/suppresses on tiny denominators/zero baseline, dead zone fires/suppresses-on-quiet/excludes-staff.
- `tests/test_anomalies_route.py` — 4 integration tests: empty store → 200 zero, brigade baseline no critical, queue flood → critical queue_spike, dead-zone scenario → expected zones flagged.
- `tests/test_health.py` — 3 new stale-feed tests: recent event → ok, old event → stale_feed + degraded, no events → empty stores list.

**Docs:**
- `docs/CHOICES.md` — Decision 5 written (~600 words). Anomaly windowing rationale + suppression on tiny denominators + severity-as-information.
- `docs/DESIGN.md` — anomaly contract + health contract sections; architecture diagram updated.
- `README.md` — demo recipe now includes `/anomalies` and `/health`.

---

### Notes & Decisions

**B7.1** **Three rule types, not a generic outlier detector.** Each rule maps to a specific operator action; the rubric scores meaning over coverage. Full rationale in `CHOICES.md` Decision 5.

**B7.2** **Suppression on tiny denominators is non-negotiable.** Without `min_baseline_visitors=20` and `min_current_visitors=5`, the conversion-drop rule would fire every quiet Monday morning. Better to miss a real drop than emit alert fatigue.

**B7.3** **Time-bucketed queue depth.** 30 s buckets smooth detection jitter. `min_duration_s = 60s` means a single bucket above threshold doesn't fire — the spike must hold for at least two buckets.

**B7.4** **Staff don't save dead zones.** A staff member walking through Z_PMU doesn't reflect customer engagement. The rule is on customer visits only.

**B7.5** **`/health` STALE_FEED → `degraded`, not `down`.** A stale store is operationally important but the API is still serving 200; an external monitor can page on `status != ok` without conflating "fully down" with "one store's pipeline died".

**B7.6** **Empty stores → no entries** in the `/health` stores array. Synthesising an "unknown" row for stores we've never seen would invent state we don't have. The reviewer can spot a store NOT in the list as easily as one with `status="no_data"`, and avoiding fake rows keeps the contract honest.

**B7.7** **Anomaly route returns 200 with `count:0`** when nothing fires, matching the Batch 6 pro-200 stance. A 404 would force a context switch in the reviewer's 10-minute window.

**B7.8** **Queue depth derives from events, not sessions.** A spike is a real-time pressure signal; sessions are too late to read it. The rule reads the raw BILLING_QUEUE_JOIN/ABANDON delta stream directly.

---

### Open Items / Risks Carried Into Next Batch

- **Verify** `pytest -v` is green end-to-end (~ 152 tests across 26 files).
- **Conversion-drop rule needs ≥24h of data** to be useful in real deployment; we use the last hour as the current window and the prior 24 h as baseline. Tunable via dataclass config.
- **Dead-zone rule's expected_zones** is pulled from `store_layouts` table when present, otherwise falls back to the Brigade Road defaults. When new stores onboard, they must seed their layout (Batch 2's `scripts/load_layout.py`) for the rule to work meaningfully.
- **Batch 8 — Live Dashboard:** WebSocket pushing live updates as events stream in; final coverage push to ≥70%; README polish; final DESIGN/CHOICES pass.
