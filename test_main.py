import importlib
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """Create a fresh isolated SQLite database and TestClient for every test."""
    db_file = tmp_path / "test_monitor.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")

    import database
    import main

    importlib.reload(database)
    importlib.reload(main)

    # Mock outbound HTTP calls so tests are fast and work offline
    async def fake_check_url(_client, service_id: int, url: str) -> dict:
        if "down" in url or "invalid" in url:
            return {
                "service_id": service_id,
                "url": url,
                "status": "DOWN",
                "status_code": None,
                "latency_ms": 12.5,
                "error": "Mock connection error",
            }
        return {
            "service_id": service_id,
            "url": url,
            "status": "UP",
            "status_code": 200,
            "latency_ms": 45.0,
            "error": None,
        }

    monkeypatch.setattr(main, "check_url_async", fake_check_url)

    with TestClient(main.app) as test_client:
        yield test_client


def test_dashboard_and_health(client):
    home = client.get("/")
    assert home.status_code == 200
    assert "API Health Monitor" in home.text

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["total_services"] == 3


def test_add_duplicate_and_invalid_service(client):
    added = client.post("/services", json={"url": "https://httpbin.org/status/200"})
    assert added.status_code == 201
    assert added.json()["total_services"] == 4

    duplicate = client.post("/services", json={"url": "https://httpbin.org/status/200"})
    assert duplicate.status_code == 409

    invalid = client.post("/services", json={"url": "not-a-valid-url"})
    assert invalid.status_code == 422


def test_delete_service_and_missing_404(client):
    deleted = client.delete("/services", params={"url": "https://example.com"})
    assert deleted.status_code == 200
    assert "https://example.com" not in client.get("/services").json()["services"]

    missing = client.delete("/services", params={"url": "https://missing.example"})
    assert missing.status_code == 404


def test_check_persists_history_and_uptime(client):
    first = client.get("/check")
    assert first.status_code == 200
    data = first.json()
    assert data["total"] == 3
    assert data["up"] == 2
    assert data["down"] == 1

    by_url = {item["url"]: item for item in data["results"]}
    assert by_url["https://example.com"]["uptime_pct"] == 100.0
    assert by_url["https://nonexistent.invalid"]["uptime_pct"] == 0.0

    history = client.get("/history", params={"url": "https://example.com", "limit": 5})
    assert history.status_code == 200
    assert history.json()["count"] == 1
    assert history.json()["history"][0]["status"] == "UP"


def test_websocket_streams_live_snapshot(client):
    with client.websocket_connect("/ws") as ws:
        payload = ws.receive_json()
        assert payload["total"] == 3
        assert len(payload["results"]) == 3
        assert "uptime_pct" in payload["results"][0]