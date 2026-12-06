"""Opt-in verification against the isolated Supabase development stack."""

import os
from pathlib import Path
from secrets import token_urlsafe
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from apps.api.main import app
from scripts.check_phase03_http import PROFILES, UNIVERSITY, LocalApi, local_status

ROOT = Path(__file__).resolve().parents[1]
CSV = b"term,course_code,course_name,credits,grade,status\n2026-2,SYN1001,Synthetic,0.5,P,completed"


@pytest.mark.skipif(os.getenv("STUDENT_TEST_STACK") != "1", reason="isolated local stack only")
def test_local_auth_upload_preview_confirm_snapshot_and_delete(monkeypatch):
    cli = ROOT / ".venv/supabase-cli/node_modules/@supabase/cli-windows-x64/bin/supabase.exe"
    settings = local_status(cli, ROOT / ".venv/phase03-stack")
    api = LocalApi(settings)
    monkeypatch.setenv("STUDENT_SUPABASE_URL", settings["API_URL"])
    monkeypatch.setenv("STUDENT_SUPABASE_PUBLISHABLE_KEY", settings["PUBLISHABLE_KEY"])
    admin = settings["SERVICE_ROLE_KEY"]
    accounts = []
    try:
        with TestClient(app) as client:
            for _ in range(2):
                credentials = {"email": f"shadow-{uuid4().hex}@example.com", "password": token_urlsafe(24)}
                user = api.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin,
                                   data={**credentials, "email_confirm": True})
                accounts.append(user["id"])
                login = client.post("/v1/session", json=credentials)
                assert login.status_code == 200
                token = login.json()["data"]["access_token"]
                profile = api.request("POST", PROFILES, (201,), bearer=token,
                                      data={"user_id": user["id"], "university_id": UNIVERSITY,
                                            "admission_year": 2026},
                                      headers={"Prefer": "return=representation"})[0]["id"]
                if len(accounts) == 1:
                    owner_headers = {"Authorization": f"Bearer {token}", "Content-Type": "text/csv"}
                    owner_profile = profile
                else:
                    other_headers = {"Authorization": f"Bearer {token}", "Content-Type": "text/csv"}

            route = f"/v1/imports?profile_id={owner_profile}"
            snapshot = f"/v1/student/snapshot?profile_id={owner_profile}"
            assert client.post(route, content=CSV, headers={"Content-Type": "text/csv"}).status_code == 401
            assert client.post(route, content=CSV, headers=other_headers).status_code == 404
            assert client.get(route).status_code == 401
            assert client.get(route, headers=other_headers).status_code == 404
            assert client.post(route, content=b"", headers=owner_headers).status_code == 422
            uploaded = client.post(route, content=CSV, headers=owner_headers)
            assert uploaded.status_code == 200, uploaded.json().get("code")
            draft = uploaded.json()["data"]
            records = draft["preview"]["records"]
            assert records[0]["credits"] == "0.5"
            assert client.get(snapshot, headers=owner_headers).json()["data"]["courses"] == []
            assert client.post(route, content=CSV, headers=owner_headers).json()["data"]["id"] == draft["id"]
            draft_path = f'/v1/imports/{draft["id"]}'
            rest_draft = f'/rest/v1/student_imports?id=eq.{draft["id"]}'
            reviewed = {"records": records}
            owner_json = {"Authorization": owner_headers["Authorization"]}
            other_json = {"Authorization": other_headers["Authorization"]}
            assert client.post(f"{draft_path}/confirm", json=reviewed, headers=other_json).status_code == 404
            assert client.delete(draft_path, headers=other_headers).status_code == 404
            wrong_term = {"records": [records[0], {**records[0], "course_code": "SYN1002", "term": "1900-1"}]}
            assert client.post(f"{draft_path}/confirm", json=wrong_term, headers=owner_json).status_code == 422
            assert client.get(snapshot, headers=owner_headers).json()["data"]["courses"] == []
            api.request("PATCH", rest_draft, (204,), bearer=owner_headers["Authorization"].split(" ", 1)[1],
                        data={"delete_after": "2000-01-01T00:00:00Z"})
            assert client.post(f"{draft_path}/confirm", json=reviewed, headers=owner_json).status_code == 422
            refreshed = client.post(route, content=CSV, headers=owner_headers).json()["data"]
            assert refreshed["id"] != draft["id"]
            assert client.delete(draft_path, headers=owner_headers).status_code == 404
            draft_path = f'/v1/imports/{refreshed["id"]}'
            amended = {"records": [{**records[0], "course_name": "Reviewed synthetic"}],
                       "certificates": {"rc": True}}
            confirmation = client.post(f"{draft_path}/confirm", json=amended, headers=owner_json)
            assert confirmation.status_code == 200, confirmation.json().get("code")
            imports = client.get(route, headers=owner_json).json()["data"]
            assert imports["has_more"] is False and len(imports["items"]) == 1
            metadata = imports["items"][0]
            assert metadata["id"] == refreshed["id"] and metadata["status"] == "confirmed"
            assert metadata["confirmed_at"] and "file_hash" not in metadata and "preview" not in metadata
            assert client.post(f"{draft_path}/confirm", json=reviewed, headers=owner_json).status_code == 200
            saved = client.get(snapshot, headers=owner_headers).json()["data"]
            assert len(saved["courses"]) == 1
            assert saved["courses"][0]["term"] == "2026-2"
            assert saved["certifications"] == [{"certificate_type": "rc", "value": True, "state": "unverified"}]
            payload = {"cohort": 2026, "major_type": "single", "scope": "yonsei_seoul_economics_general",
                       "courses": saved["courses"]}
            diagnosis = client.post("/v1/graduation/audit", json=payload, headers=owner_json).json()["data"]
            assert diagnosis["status"] == "unmet" and diagnosis["rule_status"] == "ADOPTED"
            attempts = [{key: value for key, value in row.items() if key not in {"category", "level"}}
                        for row in saved["courses"]]
            credit = client.post("/v1/credits/calculate", json={"cohort": 2026, "attempts": attempts},
                                 headers=owner_json)
            assert credit.json()["data"]["earned"] == "0.5"
            chat_payload = {"message": "내 확정 학점과 GPA 알려줘", "profile_id": owner_profile}
            assert client.post("/v1/agent/chat", json=chat_payload, headers=other_json).status_code == 404
            answer = client.post("/v1/agent/chat", json=chat_payload, headers=owner_json).json()["data"]
            assert answer["result"]["earned"] == "0.5"
            assert answer["tool_calls"] == ["get_student_snapshot", "calculate_credits"]
            assert client.post("/v1/agent/chat", json={**chat_payload, "message": "저장"},
                               headers=owner_json).json()["data"]["status"] == "confirmation_required"
            recommendation = {"courses": [{"key": "synthetic", "mapping_approved": True,
                                           "reviews": [{"id": "review", "term": "2026-2", "rating": 4}]}],
                              "reference_term": "2026-2"}
            ranked = client.post("/v1/recommendations/scenario", json=recommendation, headers=owner_json)
            assert ranked.json()["data"]["result"][0]["state"] == "ranked"
            assert client.post("/v1/recommendations/scenario", json=recommendation).status_code == 401
            if os.getenv("STUDENT_TEST_PLANNING") == "1":
                plan = {"terms": [{"term": "2027-1", "cap": 3}], "courses": [
                    {"id": "syn-plan", "code": "SYN1001", "term": "2027-1", "credits": 3, "offered": "projected"}],
                    "required": ["SYN1001"], "minimum_credits": 3}
                solved = client.post("/v1/roadmaps/optimize", json=plan, headers=owner_json)
                assert solved.json()["data"]["result"]["status"] == "projected"
                schedule = {"sections": [{"id": "syn-section", "course": "SYN1001", "credits": 3,
                                          "meetings": [{"day": 0, "start": 500, "end": 550, "mode": "live"}]}],
                            "target": 3, "maximum": 3, "travel_minutes": 50}
                assert client.post("/v1/timetables/optimize", json=schedule, headers=owner_json).json()[
                    "data"]["result"]["sections"] == ["syn-section"]
                first = {"choices": [], "term": "2026-2", "stage": "freshman_window", "year": 1}
                assert client.post("/v1/enrollment/first-come", json=first, headers=owner_json).json()[
                    "data"]["result"]["waitlist_reset"]
                mileage = {"policy": {"budget": 72, "maximum_credits": 1800, "maximum_courses": 6,
                                      "maximum_full_cap": 1, "full_cap": 36}, "choices": [
                    {"section": "syn-section", "course": "SYN1001", "cap": 12, "minimum": 12,
                     "credits": 300, "priority": 5, "required": True}]}
                assert client.post("/v1/enrollment/mileage", json=mileage, headers=owner_json).json()[
                    "data"]["result"]["allocation"] == {"syn-section": 12}
            assert client.delete(draft_path, headers=owner_headers).status_code == 200
            after_delete = client.get(snapshot, headers=owner_headers).json()["data"]
            assert after_delete["courses"] == after_delete["certifications"] == []
            assert client.get(route, headers=owner_json).json()["data"]["items"] == []
    finally:
        for account in accounts:
            api.request("DELETE", f"/auth/v1/admin/users/{account}", (200,), bearer=admin)
