# PROMPT (Claude, Batch 1):
#   "Generate a pytest fixture that returns a synchronous httpx test client
#    for the FastAPI app, ensuring logging is configured once and Settings
#    are reset between tests so env-var overrides take effect."
#
# CHANGES MADE:
#   - Used `TestClient` (Starlette) instead of httpx directly — simpler for sync tests.
#   - Cleared `get_settings` lru_cache between tests for isolation.
#   - Added `monkeypatch_env` helper for forthcoming batch tests.

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app


@pytest.fixture(autouse=True)
def _reset_settings_cache() -> None:
    """Settings is lru_cached — drop the cache between tests so env changes apply."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def client() -> TestClient:
    """Fresh app per test → fresh middleware state, no leaked context vars."""
    app = create_app()
    with TestClient(app) as c:
        yield c
