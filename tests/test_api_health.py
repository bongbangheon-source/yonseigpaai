from fastapi.testclient import TestClient

from apps.api.main import app


def test_health_without_external_services():
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "api"}


def test_readiness_reports_unconfigured_store_without_echoing_settings(monkeypatch):
    monkeypatch.setenv("STUDENT_SUPABASE_URL", "")
    monkeypatch.setenv("STUDENT_SUPABASE_PUBLISHABLE_KEY", "")
    with TestClient(app) as client:
        result = client.get("/ready")
    assert result.status_code == 503
    assert result.json() == {"status": "unavailable"}
