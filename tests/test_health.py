# PROMPT (Claude, Batch 1, updated Batch 2):
#   "Tests for /health, root, sanitised 500, structured 404 — and (Batch 2)
#    a dependencies array carrying the postgres probe outcome."
#
# CHANGES MADE (B2):
#   - Added an assertion on `dependencies[0].name == 'postgres'`.
#   - With test SQLite, the DB ping succeeds, so status stays 'ok'.

from __future__ import annotations

import re

from fastapi.testclient import TestClient

ISO_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|\+00:00)$")


def test_health_returns_ok(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200

    body = resp.json()
    assert body["status"] in {"ok", "degraded"}  # SQLite test DB → ok
    assert body["service"] == "apex-retail-store-intelligence"
    assert isinstance(body["version"], str) and body["version"]
    assert body["environment"] in {"local", "dev", "prod"}
    assert ISO_UTC_RE.match(body["timestamp"]), body["timestamp"]

    assert isinstance(body["dependencies"], list)
    assert any(d["name"] == "postgres" for d in body["dependencies"])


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
    from app.main import create_app

    app = create_app()

    @app.get("/__boom__", include_in_schema=False)
    async def _boom() -> None:
        raise RuntimeError("internal detail that must not be exposed")

    with TestClient(app, raise_server_exceptions=False) as c:
        resp = c.get("/__boom__")

    assert resp.status_code == 500
    body = resp.json()
    assert body["error"]["code"] == "INTERNAL_ERROR"
    assert "internal detail" not in resp.text
