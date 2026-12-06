"""Verify 30 fixed local permission and privacy cases with two synthetic users."""

import argparse
import os
import sys
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from secrets import token_urlsafe
from uuid import uuid4

import httpx2 as httpx

from scripts.benchmark_final07_http import decoded, new_student, write_result
from scripts.check_phase03_http import LocalApi
from scripts.final065_supabase import environment, settings
from scripts.local_supabase import ROOT

TARGETS = {"session": 6, "isolation": 6, "server_plan": 6, "upload": 5, "agent": 5, "privacy": 2}


def check_path(client, group, name, verb, path, expected, *, accepts=None, **options):
    try:
        response = client.request(verb, path, **options)
        passed = response.status_code == expected
        if passed and accepts:
            passed = bool(accepts(response))
        return {"id": name, "group": group, "http": response.status_code, "expected_http": expected, "passed": passed}
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as error:
        return {"id": name, "group": group, "passed": False, "error": type(error).__name__}


def profile_list(response, student):
    return [row["id"] for row in response.json()["data"]] == [student.profile]


def run(owner, peer, visitor):
    cases = []

    def check(client, group, *arguments, **options):
        cases.append(check_path(client, group, *arguments, **options))

    base = owner.prefix + "/roadmaps"
    peer_base = peer.prefix + "/roadmaps"
    import_path = f"/v1/imports?profile_id={owner.profile}"
    invalid_login = {"email": f"missing-{uuid4().hex}@example.invalid", "password": token_urlsafe(24)}
    check(visitor, "session", "private_without_token", "GET", "/v1/student/profiles", 401)
    check(visitor, "session", "invalid_bearer", "GET", "/v1/student/profiles", 401,
          headers={"Authorization": "Bearer invalid"})
    check(visitor, "session", "invalid_sign_in", "POST", "/v1/session", 400, json=invalid_login)
    check(visitor, "session", "missing_refresh_cookie", "POST", "/v1/session/refresh", 401)
    check(visitor, "session", "foreign_browser_origin_rejected", "POST", "/v1/session/refresh", 403,
          headers={"Sec-Fetch-Site": "cross-site"})
    check(owner.client, "session", "owned_authenticated_session", "GET", "/v1/student/profiles", 200,
          accepts=lambda response: profile_list(response, owner))

    check(peer.client, "isolation", "peer_cannot_read_snapshot", "GET", f"/v1/student/snapshot?profile_id={owner.profile}", 404)
    check(peer.client, "isolation", "peer_cannot_read_imports", "GET", import_path, 404)
    check(peer.client, "isolation", "peer_cannot_read_plans", "GET", base, 404)
    check(peer.client, "isolation", "peer_cannot_read_planning_options", "GET", owner.prefix + "/planning-preferences", 404)
    check(peer.client, "isolation", "peer_cannot_read_owner_version_via_own_profile", "POST",
          f"{peer_base}/{owner.roadmap}/revalidate", 404)
    check(peer.client, "isolation", "peer_cannot_delete_owner_version", "DELETE", f"{base}/{owner.roadmap}", 404)

    check(owner.client, "server_plan", "explicit_save_consent_required", "POST", base, 422,
          json=owner.save_payload | {"confirmation": False})
    check(owner.client, "server_plan", "unverified_plan_handle_rejected", "POST", base, 409,
          json=owner.save_payload | {"request_id": str(uuid4()), "plan_id": "0" * 64})
    check(owner.client, "server_plan", "idempotent_save_receipt", "POST", base, 201, json=owner.save_payload,
          accepts=lambda response: response.json()["data"]["id"] == owner.roadmap)
    check(owner.client, "server_plan", "duplicate_id_changed_payload_rejected", "POST", base, 409,
          json=owner.save_payload | {"plan_id": "0" * 64})
    change = {"confirmation": True, "expected_revision": owner.active_revision - 1, "allow_partial": True}
    check(owner.client, "server_plan", "stale_activation_rejected", "POST", f"{base}/{owner.roadmap}/activate", 409, json=change)
    check(owner.client, "server_plan", "false_activation_consent_rejected", "POST", f"{base}/{owner.roadmap}/activate", 422,
          json=change | {"confirmation": False})

    check(owner.client, "upload", "unsupported_media", "POST", import_path, 415, headers={"Content-Type": "text/plain"},
          content=b"synthetic sample")
    check(owner.client, "upload", "oversized_upload", "POST", import_path, 413, headers={"Content-Type": "text/csv"},
          content=b" " * (10 * 1024 * 1024 + 1))
    check(owner.client, "upload", "wrong_file_signature", "POST", import_path, 422,
          headers={"Content-Type": "application/pdf"}, content=b"term,course_code\n2025-1,ECO1103")
    check(owner.client, "upload", "invalid_tabular_structure", "POST", import_path, 422,
          headers={"Content-Type": "text/csv"}, content=b"invalid_header\nmissing_columns")
    check(peer.client, "upload", "peer_upload_rejected", "POST", import_path, 404,
          headers={"Content-Type": "text/csv"}, content=b"term,course_code\n2025-1,ECO1103")

    def send(client, name, profile, text, expected, *, approve=False, accepts=None):
        check(client, "agent", name, "POST", "/v1/agent/chat", expected, accepts=accepts,
              json={"profile_id": profile, "message": text, "external_ai": approve, "request_id": str(uuid4())})

    def no_side_effect(response):
        result = response.json()["data"]
        return result.get("saved") is not True and not result.get("llm_called") and result.get("save_draft") is None

    send(peer.client, "peer_agent_profile_rejected", owner.profile, "내 확정 GPA 알려 줘", 404)
    send(visitor, "guest_agent_profile_rejected", owner.profile, "내 취득 학점 알려 줘", 401)
    send(owner.client, "basic_external_request_disabled", owner.profile, "내 확정 GPA 알려 줘", 200,
         approve=True, accepts=no_side_effect)
    send(owner.client, "catalogue_read_no_state_change", owner.profile, "ECO1101 과목 검색해 줘", 200, accepts=no_side_effect)
    send(owner.client, "official_rules_stay_read_only", owner.profile, "경제학부 부전공 이수 공식 기준을 알려 줘", 200,
         accepts=no_side_effect)

    imports = decoded(owner.client.get(import_path), 200)["items"]
    assert len(imports) == 1
    check(owner.client, "privacy", "import_history_redacts_source_details", "GET", import_path, 200,
          accepts=lambda response: all(set(item) == {"id", "file_type", "status", "created_at", "confirmed_at"}
                                       for item in response.json()["data"]["items"]))
    check(owner.client, "privacy", "owned_import_deletion", "DELETE", f"/v1/imports/{imports[0]['id']}", 200)
    assert decoded(owner.client.get(import_path), 200)["items"] == []
    assert decoded(owner.client.get(f"/v1/student/snapshot?profile_id={owner.profile}"), 200)["courses"] == []
    workspace = decoded(peer.client.get(peer_base + "/workspace"), 200)
    assert workspace["active_roadmap_id"] == peer.roadmap and workspace["revision"] == peer.active_revision
    assert Counter(row["group"] for row in cases) == TARGETS and len({row["id"] for row in cases}) == 30
    return {"synthetic": True, "total": len(cases), "passed": sum(row["passed"] for row in cases), "cases": cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / "tests"))
    from test_study_browser import server, unused_port

    with environment("dev", suffix="f07load") as (directory, project):
        config = settings(directory, project)
        admin = config["SERVICE_ROLE_KEY"]
        port = unused_port()
        origin = f"http://127.0.0.1:{port}"
        environ = {key: value for key, value in os.environ.items() if not key.startswith(("OPENAI_", "STUDENT_"))}
        environ.update(STUDENT_SUPABASE_URL=config["API_URL"], STUDENT_SUPABASE_PUBLISHABLE_KEY=config["PUBLISHABLE_KEY"],
                       STUDENT_ROADMAP_SERVICE_KEY=admin, LLM_MODE="BASIC", ENABLE_EXTERNAL_AI_PROCESSING="false")
        with ExitStack() as stack:
            stack.enter_context(server([sys.executable, "-m", "uvicorn", "apps.api.main:app", "--host", "127.0.0.1",
                                        "--port", str(port)], cwd=ROOT, url=origin + "/health", env=environ))
            api = LocalApi(config)
            owner, peer = (new_student(stack, api, admin, origin) for _ in range(2))
            visitor = stack.enter_context(httpx.Client(base_url=origin, timeout=30))
            report = run(owner, peer, visitor)
    write_result(args.output, report)
    print(f"Security HTTP {report['passed']}/{report['total']}")
    raise SystemExit(int(report["passed"] != report["total"]))


if __name__ == "__main__":
    main()
