"""CLI: load `data/pos_transactions.csv` into the DB.

Usage:
    python -m scripts.load_pos                                    # uses ./data/pos_transactions.csv
    python -m scripts.load_pos --path /path/to/file.csv

Idempotent — re-running on the same file inserts 0 new rows.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.core.logging import configure_logging, get_logger
from app.infra.db import session_scope
from app.infra.loaders.pos_loader import POSLoadError, load_pos_csv
from app.infra.repositories.pos_repo import POSRepository

DEFAULT_PATH = Path("data") / "pos_transactions.csv"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load POS transactions into the DB.")
    parser.add_argument("--path", type=Path, default=DEFAULT_PATH)
    args = parser.parse_args(argv)

    configure_logging()
    log = get_logger(__name__)

    if not args.path.exists():
        log.error("pos.file_missing", path=str(args.path))
        print(f"❌ File not found: {args.path}", file=sys.stderr)
        return 2

    try:
        txns = load_pos_csv(args.path)
    except POSLoadError as exc:
        log.error("pos.parse_failed", error=str(exc))
        print(f"❌ Parse error: {exc}", file=sys.stderr)
        return 1

    log.info("pos.parsed", rows=len(txns))

    with session_scope() as sess:
        repo = POSRepository(sess)
        inserted, skipped = repo.upsert_many(txns)

    log.info("pos.loaded", inserted=inserted, skipped=skipped)
    print(f"✅ Loaded {inserted} new POS transactions ({skipped} duplicates skipped).")
    return 0


if __name__ == "__main__":  # pragma: no cover — entrypoint
    raise SystemExit(main())
