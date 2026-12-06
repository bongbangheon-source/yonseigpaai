from fastapi.testclient import TestClient

from apps.api.main import app
from apps.api.student_store import StoreError, StudentStore


def test_signup_uses_public_auth_and_only_returns_the_session(monkeypatch):
    def register(_store, method, path, *, data):
        assert method == "POST" and path == "/auth/v1/signup"
        assert data == {"email": "synthetic@example.com", "password": "synthetic-password"}
        return {"access_token": "fixture-token", "refresh_token": "private", "user": {"id": "private"}}

    monkeypatch.setenv("STUDENT_SUPABASE_URL", "http://127.0.0.1:55321")
    monkeypatch.setenv("STUDENT_SUPABASE_PUBLISHABLE_KEY", "sb_publishable_fixture")
    monkeypatch.setattr(StudentStore, "request", register)
    with TestClient(app) as client:
        result = client.post("/v1/signup", json={"email": "synthetic@example.com", "password": "synthetic-password"})
    assert result.status_code == 201
    assert result.json()["data"] == {"access_token": "fixture-token"}
    assert result.headers["cache-control"] == "no-store"


def test_signup_handles_confirmation_and_rejection_without_echoing_credentials(monkeypatch):
    def register(_store, _method, _path, *, data):
        if data["email"] == "duplicate@example.com":
            raise StoreError(400, "request_rejected")
        return {"id": "private"}

    monkeypatch.setenv("STUDENT_SUPABASE_URL", "http://127.0.0.1:55321")
    monkeypatch.setenv("STUDENT_SUPABASE_PUBLISHABLE_KEY", "sb_publishable_fixture")
    monkeypatch.setattr(StudentStore, "request", register)
    with TestClient(app) as client:
        pending = client.post("/v1/signup", json={"email": "confirm@example.com", "password": "synthetic-password"})
        duplicate = client.post("/v1/signup", json={"email": "duplicate@example.com", "password": "synthetic-password"})
        invalid = client.post("/v1/signup", json={"email": "not-an-email", "password": "secret"})
    assert pending.status_code == 201 and pending.json()["data"] == {"access_token": None}
    assert duplicate.status_code == 400 and duplicate.json()["code"] == "signup_rejected"
    assert invalid.status_code == 422 and "secret" not in invalid.text
