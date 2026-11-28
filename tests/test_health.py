from fastapi.testclient import TestClient

from onboarding.web import app as app_module
from onboarding.web.health import Health


def _client(monkeypatch, health: Health) -> TestClient:
    async def fake_check():
        return health

    monkeypatch.setattr(app_module, "check_health", fake_check)
    return TestClient(app_module.app)


def test_health_ok_when_everything_is_up(monkeypatch):
    r = _client(monkeypatch, Health(database=True, broker=True, workers=1)).get("/health")
    assert r.status_code == 200
    assert r.json() == {"ok": True, "database": True, "broker": True, "workers": 1}


def test_health_503_when_no_worker(monkeypatch):
    r = _client(monkeypatch, Health(database=True, broker=True, workers=0)).get("/health")
    assert r.status_code == 503
    assert r.json()["ok"] is False


def test_status_page_shows_status(monkeypatch):
    r = _client(monkeypatch, Health(database=True, broker=False, workers=0)).get("/status")
    assert r.status_code == 200
    assert "RabbitMQ" in r.text and "Down" in r.text


def test_ping_task_runs_locally():
    from onboarding.worker.tasks import ping

    assert ping.apply(args=["hello"]).get() == "pong: hello"
