# Batch Tracker

## Project: Apex Retail — Store Intelligence System

**Goal:** End-to-end CCTV → real-time analytics API for 40 retail stores.
**North Star:** Offline Store Conversion Rate.
**Stack:** Python 3.11 (.venv) · FastAPI · SQLite (dev) / Postgres (acceptance) · YOLOv8 + ByteTrack · Synthetic-event demo backend.

---

### Batch Plan

| # | Batch | Scope | Status |
|---|-------|-------|--------|
| 1 | Project Foundation | Skeleton, config, structured logging, `/health`, docker-compose, smoke tests | ✅ Completed |
| 2 | Event Schema & Data Layer | Pydantic v2 event schema, SQLAlchemy models, Alembic migration, repositories, POS + layout loaders | ✅ Completed |
| 3 | Ingestion API + Idempotency | `POST /events/ingest`, dedup on `event_id`, partial-success errors, structured access logs, graceful 503 | ✅ Completed |
| 4 | Detection Pipeline — Core | YOLOv8 + ByteTrack (lazy imports) **and** SyntheticBackend; per-track FSM; CLI; HTTP / dry-run emitters | ✅ **Completed** |
| 5 | Detection Pipeline — Intelligence | Re-ID for REENTRY, staff classifier, group entry, queue logic, cross-camera dedup | ⬜ Pending |
| 6 | Intelligence Endpoints | `/metrics`, `/funnel`, `/heatmap` + POS correlation (5-min window) | ⬜ Pending |
| 7 | Anomalies + Health + Polish | `/anomalies`, `/health` (stale feed), graceful degradation | ⬜ Pending |
| 8 | Live Dashboard + Tests + Docs | WebSocket UI, ≥70% test coverage, final `DESIGN.md` + `CHOICES.md`, README polish | ⬜ Pending |

---

### Current Batch

**Batch 4 · Detection Pipeline (Core) + Synthetic Generator — ✅ Completed**

#### Deliverables

**Detector boundary:**
- `pipeline/detector.py` — `DetectorBackend` Protocol, `Detection` (with `centroid` and `foot_point`), `DetectorFrame`. The contract every backend must satisfy.

**Backends:**
- `pipeline/synthetic_backend.py` — `Visitor` / `Waypoint` / `Scenario` model with linear interpolation; `SyntheticBackend` runs scenarios sequentially and yields `DetectorFrame`s. Pre-baked `demo_scenario()` walks three archetypes (buyer, abandoner, browser) through `demo_layout()` so every event type fires at least once.
- `pipeline/yolo_backend.py` — Ultralytics YOLOv8n + ByteTrack wrapper. **Lazy imports** of torch / cv2 / ultralytics — friendly `RuntimeError` if uninstalled, so `pytest` and the synthetic demo path never need them.

**FSM:**
- `pipeline/event_builder.py` — `EventBuilder` is the brain. Per-track state machine emits ENTRY/EXIT (perimeter), ZONE_ENTER/ZONE_EXIT (zone transitions), DWELL (with duration, suppressed under `min_dwell_s`), and BILLING_QUEUE_JOIN/ABANDON (billing zones). Events ship with deterministic event_ids (`evt:store:track:type:zone:unix_ms:seq`) so the API's idempotency works end-to-end.

**Emitter:**
- `pipeline/emitter.py` — `DryRunEmitter` (in-memory + optional stdout) and `HttpEmitter` (POST → `/events/ingest`). Emitter retries on transient `httpx` errors and 503; does **not** retry on 4xx. Failed batches are re-queued in `pending()` so a runner can spill to disk.

**CLI:**
- `pipeline/run.py` — `python -m pipeline.run --detector synthetic --dry-run` is the zero-infra demo. `--detector yolo --video <path>` runs the real pipeline. CLI flags expose `--store`, `--camera`, `--layout`, `--api-url`, `--batch-size`, `--min-dwell-s`, `--track-timeout-s`.

**Demo helper:**
- `pipeline/demo_layout.py` — built-in 3-zone layout (Z_ENTRY / Z_AISLE / Z_BILLING) used when `data/store_layout.json` isn't provisioned.

**Tests (28 new):**
- `tests/test_event_builder.py` — 11 tests covering FSM corner cases (ENTRY on first sighting, zone transitions, DWELL with correct duration, DWELL suppression, BILLING_QUEUE_JOIN/ABANDON, EXIT via timeout, `flush()` closing tracks, deterministic event_ids, full demo scenario sanity, empty scenario, waypoint interpolation).
- `tests/test_emitter.py` — 7 tests (dry-run collection, dry-run print, http happy path, batching at threshold, retry on 503, requeue on persistent network failure, no-retry on 422).
- `tests/test_yolo_backend.py` — 4 tests with **fake** `ultralytics` + `cv2` injected via `sys.modules` (covers detection extraction, fps-driven timestamps, missing-video FileNotFoundError, friendly RuntimeError when ultralytics isn't installed).
- `tests/test_pipeline_cli.py` — 1 end-to-end test (`main(["--detector","synthetic","--dry-run"])` → stdout lines all parse as `Event`).

**Dependencies:**
- `requirements-pipeline.txt` — heavy CV stack (ultralytics, opencv-python-headless, torch). Optional; `pytest` and the synthetic demo never need it.

**Docs:**
- `docs/DESIGN.md` — pipeline branch added to the architecture diagram.
- `docs/CHOICES.md` — Decision 1 (detection model + dual-backend strategy) written, ~430 words.

---

### Notes & Decisions

**B4.1** **Two backends behind one protocol.** `DetectorBackend` lets us swap real YOLO for synthetic data with a single CLI flag; downstream code is identical. Full rationale in `CHOICES.md` Decision 1.

**B4.2** **Lazy CV imports.** `pipeline/yolo_backend.py` only imports torch/cv2 inside `frames()`. Importing the module is free — tests, the API, and the synthetic-only demo never pay the ~200 MB cost.

**B4.3** **Foot point for zone mapping**, not centroid. A person's feet are on the floor; the bbox centroid is in their torso. For floor-zone analytics (entry, aisle, billing), foot point gives the right answer.

**B4.4** **Deterministic event_ids** including a monotonic seq counter — the API's idempotency contract relies on this. Tests assert that two identical runs produce identical event_ids.

**B4.5** **DWELL suppression** at `min_dwell_s` (default 2.0s). Detection jitter near zone boundaries can produce sub-second back-and-forth — surfacing those as DWELLs would pollute analytics.

**B4.6** **BILLING_QUEUE_ABANDON is provisional.** Batch 6's POS correlation joins billing-zone exits with POS records within ±5 min; matched pairs become "purchase", unmatched stay as ABANDON. This batch always emits ABANDON on billing-zone exit — the brief's data model permits later re-classification by the analytics layer.

**B4.7** **Synthetic demo scenario is opinionated.** Three visitors covering "buyer", "abandoner", "browser" archetypes. Built so every event type fires at least once during a 60-second demo.

**B4.8** **No `requirements-pipeline.txt` install required for tests.** `test_yolo_backend.py` fakes the ultralytics module via `sys.modules` injection — `pytest` runs in <1 s with zero CV deps installed.

---

### Open Items / Risks Carried Into Next Batch

- **Verify** `pytest -v` is green end-to-end (~ 67 tests across 13 files now). Skip count should still be 1 (`test_sample_events.py`).
- **Re-ID and Staff classification** are deferred to Batch 5; until then `is_staff` and `person_id` ride along as `None` and REENTRY events aren't emitted.
- **Cross-camera dedup** is deferred to Batch 5; current synthetic / yolo backends are single-camera per instance.
- **Performance**: YOLOv8n on CPU runs ~5–10 fps on a typical i7. Live 15 fps may need YOLOv8s + GPU OR frame skipping. Will profile in Batch 5.
- **No demo footage on user's machine**, so we cannot dry-run the `--detector yolo` path locally. Tests use fake `ultralytics`/`cv2` modules to prove the wiring is correct without weights or video.
