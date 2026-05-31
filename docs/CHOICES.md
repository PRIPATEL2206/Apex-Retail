# CHOICES.md

> Three decisions, fully reasoned. Filled out as decisions are made across batches.

---

## Decision 1 — Detection model

_To be filled in Batch 4._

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

## Decision 3 — One API architecture choice

_To be filled in Batch 3 or Batch 6._
