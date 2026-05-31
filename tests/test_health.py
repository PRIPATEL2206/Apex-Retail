# PROMPT (Claude, Batch 1):
#   "Write pytest tests covering: (1) /health returns 200 with status='ok',
#    service name and version, (2) the root path returns useful pointers,
#    (3) error envelope shape for an unhandled error, (4) 404 envelope shape."
#
# CHANGES MADE:
#   - Asserted ISO-8601 UTC timestamp shape (Z suffix) on /health.
#   - Added a temporary route that raises to verify the global 500 envelope
#     without exposing a public test-only endpoint in the real app.
#   - Tightened key-presence checks to catch shape regressions early.

from __future__ import annotations

import re

from fastapi.testclient import TestClient

ISO_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|\+00:00)$")


def test_health_returns_ok(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200

    body = resp.json()
    assert body["status"] == "ok"
    assert body["service"] == "apex-retail-store-intelligence"
    # Version is sourced from app.__version__ — not hard-coded.
    assert isinstance(body["version"], str) and body["version"]
    assert body["environment"] in {"local", "dev", "prod"}
    assert ISO_UTC_RE.match(body["timestamp"]), body["timestamp"]


def test_root_returns_pointers(client: TestClient) -> None:
    resp = client.get("/")
    assert resp.status_code == 200

    body = resp.json()
    assert body["health"] == "/health"
    assert body["docs"] == "/docs"


def test_unknown_route_returns_structured_404(client: TestClient) -> None:
    resp = client.get("/this-does-not-exist")
    assert resp.status_code == 404

    body = resp.json()
    assert "error" in body
    assert body["error"]["code"] == "HTTP_404"


def test_unhandled_exception_is_sanitised() -> None:
    """A raw exception in a route must NEVER leak a stack trace to the client."""
    from app.main import create_app  # local import — fresh app

    app = create_app()

    @app.get("/__boom__", include_in_schema=False)
    async def _boom() -> None:
        raise RuntimeError("internal detail that must not be exposed")

    with TestClient(app, raise_server_exceptions=False) as c:
        resp = c.get("/__boom__")

    assert resp.status_code == 500
    body = resp.json()
    assert body["error"]["code"] == "INTERNAL_ERROR"
    # Critically: the original error message must not leak.
    assert "internal detail" not in resp.text
