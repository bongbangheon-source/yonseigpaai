from uuid import uuid4

from fastapi.testclient import TestClient

from apps.api.main import app
from apps.api.student_store import StudentStore


def test_preference_edit_preserves_legacy_rows_and_requires_current_revision(monkeypatch):
    profile = str(uuid4())
    revision = "2026-12-04T06:00:00+00:00"
    row = {"admission_year": 2025, "admission_semester": None, "target_term": None, "preferred_credits": None,
           "preferred_campus": None, "default_free_days": [], "default_preferred_free_days": [],
           "default_avoid_morning": False, "updated_at": revision}

    def request(_store, method, path, *, bearer=None, data=None):
        assert bearer == "Bearer " + "x" * 24
        assert f"id=eq.{profile}" in path
        if method == "GET":
            return [row.copy()]
        assert method == "PATCH" and "updated_at=eq." in path
        assert "user_id" not in data and "admission_year" not in data
        if "06%3A00%3A00" not in path or row["updated_at"] != revision:
            return []
        row.update(data, updated_at="2026-12-04T06:01:00+00:00")
        return [row.copy()]

    monkeypatch.setenv("STUDENT_SUPABASE_URL", "http://127.0.0.1:55321")
    monkeypatch.setenv("STUDENT_SUPABASE_PUBLISHABLE_KEY", "sb_publishable_fixture")
    monkeypatch.setattr(StudentStore, "request", request)
    path = f"/v1/student/profiles/{profile}/planning-preferences"
    values = {"admission_semester": 2, "target_term": "2029-2", "preferred_credits": "15.5", "preferred_campus": "sinchon",
              "default_free_days": [4], "default_preferred_free_days": [0], "default_avoid_morning": True,
              "revision": revision}
    headers = {"Authorization": "Bearer " + "x" * 24}
    with TestClient(app) as client:
        assert client.get(path).status_code == 401
        initial = client.get(path, headers=headers).json()["data"]
        assert initial["target_term"] is None and initial["admission_semester"] is None
        assert client.put(path, headers=headers, json=values | {"target_term": "2024-2"}).status_code == 422
        assert client.put(path, headers=headers, json=values | {"default_preferred_free_days": [4]}).status_code == 422
        updated = client.put(path, headers=headers, json=values)
        assert updated.status_code == 200
        assert client.get(path, headers=headers).json()["data"] == updated.json()["data"]
        assert updated.json()["data"]["target_term"] == "2029-2"
        assert client.put(path, headers=headers, json=values).status_code == 409
