from fastapi.testclient import TestClient

from onboarding.presentation.web import main as app_module
from onboarding.presentation.web.routes import health as health_module
from onboarding.presentation.web.routes.health import Health


def _client(monkeypatch, health: Health) -> TestClient:
    async def fake_check():
        return health

    monkeypatch.setattr(health_module, "check_health", fake_check)
    monkeypatch.setattr(health_module, "queue_depths", lambda *a, **k: None)
    monkeypatch.setattr(health_module, "worker_details", lambda *a, **k: None)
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
    from onboarding.presentation.worker.tasks import ping

    assert ping.apply(args=["hello"]).get() == "pong: hello"


def test_case_page_labels_citations_by_kind():
    from onboarding.presentation.web.dependencies import templates

    finding = {"id": "f1", "risk": "duplicate_supplier", "severity": "high", "message": "m", "source": "check",
               "ref": "a6b1", "citation_kind": "supplier", "citation_text": "Vandermolen Logistics B.V."}  # fmt: skip
    case = {"id": "x", "email_id": "y", "subject": "s", "sender": "a@b", "status": "high_risk",
            "category": None, "confidence": None, "files": [], "checks": [], "chat": [], "decisions": [],
            "open": False, "approval": {"ok": False, "reason": "", "note_required": True},
            "routing_reasons": [], "agent": None,
            "findings": [finding, {**finding, "id": "f2", "citation_kind": "policy", "ref": "§5"}]}  # fmt: skip
    html = templates.get_template("request.html").render(case=case, request=None, error=None)
    assert "Supplier record" in html and "Policy §5" in html and "Policy a6b1" not in html
