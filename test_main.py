import importlib
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def app_env(tmp_path, monkeypatch):
    """Create a fresh isolated SQLite database and TestClient for every test."""
    db_file = tmp_path / "test_monitor.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)

    import alerts
    import database
    import main

    importlib.reload(alerts)
    importlib.reload(database)
    importlib.reload(main)

    # Track sent Telegram alert messages instead of calling Telegram API
    sent_messages: list[str] = []

    async def fake_send_alert(message: str) -> bool:
        sent_messages.append(message)
        return True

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
    monkeypatch.setattr(main, "send_telegram_alert", fake_send_alert)

    with TestClient(main.app) as test_client:
        yield test_client, main, sent_messages


def test_dashboard_and_health(app_env):
    client, _main, _sent = app_env
    home = client.get("/")
    assert home.status_code == 200
    assert "API Health Monitor" in home.text

    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["total_services"] == 3
    assert body["alerts_enabled"] is False


def test_add_duplicate_and_invalid_service(app_env):
    client, _main, _sent = app_env
    added = client.post("/services", json={"url": "https://httpbin.org/status/200"})
    assert added.status_code == 201
    assert added.json()["total_services"] == 4

    duplicate = client.post("/services", json={"url": "https://httpbin.org/status/200"})
    assert duplicate.status_code == 409

    invalid = client.post("/services", json={"url": "not-a-valid-url"})
    assert invalid.status_code == 422


def test_delete_service_and_missing_404(app_env):
    client, _main, _sent = app_env
    deleted = client.delete("/services", params={"url": "https://example.com"})
    assert deleted.status_code == 200
    assert "https://example.com" not in client.get("/services").json()["services"]

    missing = client.delete("/services", params={"url": "https://missing.example"})
    assert missing.status_code == 404


def test_check_persists_history_and_uptime(app_env):
    client, _main, _sent = app_env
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


def test_websocket_streams_live_snapshot(app_env):
    client, _main, _sent = app_env
    with client.websocket_connect("/ws") as ws:
        payload = ws.receive_json()
        assert payload["total"] == 3
        assert len(payload["results"]) == 3
        assert "uptime_pct" in payload["results"][0]


def test_telegram_alert_triggers_on_status_change_only(app_env, monkeypatch):
    client, main, sent = app_env

    # 1st check establishes baseline -> no alerts
    assert client.get("/check").status_code == 200
    assert sent == []

    # 2nd check with no changes -> still no alerts
    assert client.get("/check").status_code == 200
    assert sent == []

    # Flip example.com from UP -> DOWN
    async def mock_example_down(_client, service_id: int, url: str) -> dict:
        if "example.com" in url:
            return {
                "service_id": service_id,
                "url": url,
                "status": "DOWN",
                "status_code": 503,
                "latency_ms": 95.0,
                "error": None,
            }
        return {
            "service_id": service_id,
            "url": url,
            "status": "UP" if "github" in url else "DOWN",
            "status_code": 200 if "github" in url else None,
            "latency_ms": 40.0,
            "error": None if "github" in url else "Mock error",
        }

    monkeypatch.setattr(main, "check_url_async", mock_example_down)
    assert client.get("/check").status_code == 200
    assert len(sent) == 1
    assert "SERVICE DOWN" in sent[0]
    assert "https://example.com" in sent[0]

    # Repeated DOWN -> no spam!
    assert client.get("/check").status_code == 200
    assert len(sent) == 1

    # Recover example.com back to UP -> recovery alert!
    async def mock_example_up(_client, service_id: int, url: str) -> dict:
        is_down = "invalid" in url
        return {
            "service_id": service_id,
            "url": url,
            "status": "DOWN" if is_down else "UP",
            "status_code": None if is_down else 200,
            "latency_ms": 30.0,
            "error": "Mock error" if is_down else None,
        }

    monkeypatch.setattr(main, "check_url_async", mock_example_up)
    assert client.get("/check").status_code == 200
    assert len(sent) == 2
    assert "SERVICE RECOVERED" in sent[1]
    assert "https://example.com" in sent[1]


def test_test_alert_endpoint(app_env, monkeypatch):
    client, _main, sent = app_env

    # Without env vars configured -> 400
    unconfigured = client.post("/alerts/test")
    assert unconfigured.status_code == 400

    # With env vars configured -> sends test alert
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "dummy-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "123456")
    assert client.get("/health").json()["alerts_enabled"] is True

    ok = client.post("/alerts/test")
    assert ok.status_code == 200
    assert len(sent) == 1