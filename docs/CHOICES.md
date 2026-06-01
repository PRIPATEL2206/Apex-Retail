# CHOICES.md

> Three decisions, fully reasoned. Filled out as decisions are made across batches.

---

## Decision 1 — Detection model & tracker (YOLOv8n + ByteTrack, with a synthetic fallback backend)

**Context.** The brief requires a detection-and-tracking pipeline that runs on
1080p15fps CCTV footage from 5 stores × 3 cameras × 20 minutes. The reviewer's
acceptance gate runs on a generic Linux/macOS Docker host (no guaranteed GPU).
The user's local dev machine is a Lilly-issued Windows laptop with no GPU,
no challenge dataset on hand, and corporate-proxy constraints on outbound
network. The detection pipeline must be **(a) accurate enough** to make the
event-driven analytics meaningful, **(b) fast enough** to keep up with 15 fps
on CPU during a live demo, **(c) testable without torch / video / weights**,
and **(d) demoable when no real footage is available**.

**Options considered.**

| Option | Pros | Cons |
|---|---|---|
| **YOLOv8n + ByteTrack (Ultralytics) — primary backend** ✅ | One pip install pulls model+tracker; ~6 MB weights auto-fetch; production-grade person detection on COCO; ByteTrack handles short occlusions; Ultralytics' API exposes track IDs cleanly via `model.track(stream=True, persist=True, tracker='bytetrack.yaml')` | Pulls torch (~200 MB) — heavy on a corporate-proxy laptop; CPU inference ~5–10 fps on a typical i7 → marginal for live 15 fps |
| YOLOv8s + ByteTrack | ~2 mAP better than n | ~3× slower on CPU — kills live demo on laptops |
| YOLOv8n + DeepSORT (separate) | More configurable Re-ID | Extra wiring; ByteTrack matches DeepSORT quality on this use-case (people in retail) and is built-in |
| RT-DETR / YOLOv9 / YOLO-World | Newer, sometimes more accurate | Larger weights, less battle-tested for tracking, heavier API surface |
| **`SyntheticBackend` — companion backend, not a replacement** ✅ | Deterministic events for tests / demo; zero deps; can demo a perfectly-scripted "buyer / abandoner / browser" scenario without any video | Doesn't actually detect anything — only useful where ground-truth scenarios suffice (tests, demo) |

**Decision.** Two backends behind a single `DetectorBackend` protocol:

1. **`YoloBackend`** (production) — Ultralytics YOLOv8n + ByteTrack, lazy-imported
   so `pytest` and the synthetic-only demo path never load torch / cv2. Defaults
   chosen with the brief's hardware budget in mind: `yolov8n.pt`, `conf=0.4`,
   `iou=0.5`, person class only, `tracker=bytetrack.yaml`, CPU device.
2. **`SyntheticBackend`** (demo / test) — produces declarative scenarios with
   linear-interpolated waypoints. The pre-baked `demo_scenario` walks three
   distinct visitor archetypes (buyer, abandoner, browser) through the demo
   layout so every event type fires at least once during the demo.

The CLI exposes `--detector synthetic|yolo`. Tests use `synthetic` (or the
mocked YOLO test in `test_yolo_backend.py`) so the pipeline test surface
runs in <1 second on a vanilla `.venv` with no extra installs.

**Consequences.**

* **Test isolation.** Importing `pipeline.yolo_backend` does NOT import torch
  or cv2. Both are imported at the first call to `frames()`, with friendly
  `RuntimeError`s if they're missing — the user sees "run `pip install -r
  requirements-pipeline.txt`" instead of an opaque `ImportError`.
* **Two requirements files.** `requirements.txt` stays light enough for the
  reviewer's CI; `requirements-pipeline.txt` adds the heavy CV stack.
* **Demo never blocks on dataset availability.** `python -m pipeline.run
  --detector synthetic --dry-run` emits a complete event stream (ENTRY →
  ZONE_ENTER/EXIT → DWELL → BILLING_QUEUE_JOIN/ABANDON → EXIT) that the API,
  analytics endpoints, and live dashboard can consume end-to-end.
* **Real footage is a one-line swap** — `--detector yolo --video path/to.mp4`
  is the only CLI change needed when the dataset arrives.
* **Confidence is preserved**, never silently dropped. Detections below
  `conf=0.4` are filtered at the Ultralytics layer (efficiency); everything
  above flows through with its real confidence written into each event.

---

## Decision 2 — Event schema design

**Context.** The pipeline emits events that the API ingests, the DB stores, and
analytics endpoints aggregate. The schema is the contract between every layer
and is the hardest thing to change later — getting it right early matters.

**Options considered.**

| Option | Pros | Cons |
|---|---|---|
| **Single denormalised event table with closed-set `event_type`** ✅ | Idempotent ingest is trivial (one UNIQUE column, `event_id`); analytics just filter by type; future event types added without migrations; matches the brief's verbs (ENTRY/EXIT/ZONE_*/DWELL/BILLING_*) directly | Some columns (`zone_id`, `duration_s`) are nullable for events that don't use them — makes the table "loose" |
| **Per-type tables** (`entries`, `exits`, `zone_events`, `billing_events`) | Strong typing per row; no nulls | Cross-type analytics need UNIONs; adding a new type means a migration; idempotency dedup spans 4 tables |
| **JSON-only storage** (one column, `payload jsonb`, generated columns) | Maximally flexible; pipeline can emit anything | Expensive indexes; weak validation; brittle aggregation queries; harder for reviewers to read; loses Pydantic-↔-ORM symmetry |

**Decision.** Single denormalised events table with **`event_type` as a closed
enum** in the domain layer. Pydantic enforces the closed set; SQLAlchemy stores
the string value; type-conditional rules (zone_id required iff zone-bound,
duration_s required for DWELL/BILLING_*) are validated in one `model_validator`.
Forward-compatible: pipeline producers may attach extra fields and they land
in `payload` (JSON), so future event attributes (e.g. `track_id`, `is_staff`,
`group_size` — already promoted to first-class columns) don't require a
schema-breaking change.

**Consequences.**

* **Idempotency** is one `UNIQUE(event_id)` constraint; the repository pre-fetches
  existing IDs and falls back to a race-safe re-classification if a concurrent
  producer collides. Works on Postgres and SQLite without dialect-specific SQL.
* **UTC enforcement.** Naïve timestamps are *rejected*, not silently coerced —
  the brief explicitly penalises silent data fixups.
* **`extra="allow"`** keeps producers and consumers loosely coupled while
  keeping the strongly-typed columns the analytics layer depends on.
* **Indexing.** `(store_id, timestamp)` covers most analytics queries;
  `(store_id, zone_id, timestamp)` covers funnel/heatmap; `event_id` is unique
  and indexed for ingest dedup.

---

## Decision 3 — Idempotency at the API layer (not the DB layer alone)

**Context.** The detection pipeline emits events over HTTP. CCTV and edge boxes
are unreliable: a network blip mid-batch can leave the producer unsure whether
its last `POST /events/ingest` actually landed. The natural mitigation is for
producers to retry — but retries must NEVER produce duplicate rows in the
analytics store, because every metric (conversion rate, dwell time, queue
depth) is a count over events.

**Options considered.**

| Option | Pros | Cons |
|---|---|---|
| **Idempotency split: validate + dedup at API layer; UNIQUE constraint as a DB safety net** ✅ | Producer gets per-event feedback (`accepted` vs `duplicate`); race-safe under concurrent producers; portable across SQLite + Postgres; observable (counters in the access log) | Two layers of dedup logic to maintain |
| **DB-only**: rely on `INSERT ... ON CONFLICT DO NOTHING` | Simplest code | Postgres-specific (loses test portability with SQLite); producer can't tell duplicates from accepted writes — every retry returns "all OK" even if the original payload was different |
| **Idempotency-Key header** (Stripe-style) | Industry-standard; client controls retry semantics | Heavier — adds an idempotency-keys table, TTLs, replay-payload comparison; overkill given that `event_id` is already a globally-unique natural key |
| **No idempotency, fix duplicates in analytics with `DISTINCT`** | Trivial ingest path | Every analytics query slows down; metric correctness depends on remembering to dedup everywhere — hostile to onboarding |

**Decision.** **Idempotency at the API/repository layer**, with the UNIQUE constraint
as a race-safety net. Concretely:

1. The repository pre-fetches `event_id`s already in the DB and classifies each
   incoming event as `accepted` or `duplicate` *before* the insert.
2. The remaining "new" rows are inserted in one flush. If two concurrent
   producers race the same `event_id`, the UNIQUE constraint blocks the
   loser; the repo catches the `IntegrityError`, re-runs the existence check,
   and re-classifies the affected rows as `duplicate`. No data loss; no
   duplicates; the API still returns honest per-event statuses.
3. Intra-batch duplicates (same `event_id` twice in the same payload) collapse
   to "first wins, rest are duplicates" — proven by `test_intra_batch_duplicate_event_ids`.

**Consequences.**

* **Honest feedback to producers.** Per-event `status` lets the pipeline
  reconcile "did my last batch reach the API?" without re-emitting rows.
* **Graceful degradation.** When the DB is unreachable, the service raises
  `DependencyUnavailableError`, the route returns **503** with code
  `DEPENDENCY_UNAVAILABLE`, and the response body explicitly tells the
  producer to retry (the operation is idempotent). No partial writes.
* **Portability.** The same code runs against SQLite (in tests) and
  Postgres (in prod) without dialect-specific SQL.
* **Observability.** `event_count`, `accepted`, `duplicates`, and `rejected`
  are bound to the request's structlog contextvars — they appear in the
  trailing `request.completed` access log line alongside `trace_id`,
  `endpoint`, and `latency_ms`. One log line per request, fully reconcilable.
* **Cap.** Batch size is capped at `EVENT_INGEST_BATCH_MAX` (default 500);
  exceeding it returns **413** with code `BATCH_TOO_LARGE` and the actual /
  allowed counts in `details` so callers can adapt without guessing.
