# DESIGN.md

> Living document. Filled out incrementally each batch. Final form ships in Batch 8.

## Architecture (current state — Batch 1)

Clean Architecture, four layers:

```
Presentation  →  app/api/        (FastAPI routers — Batch 1: /health, /)
Application   →  app/services/   (use-cases — populated from Batch 3)
Domain        →  app/domain/     (entities + pure rules — populated from Batch 2)
Infrastructure→  app/infra/      (DB, repos, adapters — populated from Batch 2)
                 pipeline/       (detection pipeline — Batches 4 & 5)
```

Cross-cutting:
- `app/core/config.py` — pydantic-settings, the only source of env-driven config.
- `app/core/logging.py` — structlog; per-request fields bound by middleware.
- `app/core/middleware.py` — `trace_id`, `endpoint`, `latency_ms`, `status_code` on every log line.
- `app/core/errors.py` — global exception handlers; never leak stack traces.

## AI-Assisted Decisions

_To be expanded in Batches 4–8 as the interesting decisions land._

1. **(placeholder)** Detection model selection — see `CHOICES.md` Batch 4.
2. **(placeholder)** Re-ID strategy for REENTRY — Batch 5.
3. **(placeholder)** Anomaly detection windowing — Batch 7.
