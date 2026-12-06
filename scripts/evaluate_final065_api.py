"""Evaluate real authenticated FastAPI handlers and observe loopback Supabase state."""

import argparse
import json
import os
from contextlib import contextmanager
from pathlib import Path
from secrets import token_urlsafe
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from apps.api.main import app
from scripts.check_phase03_http import LocalApi
from scripts.evaluate_final04b_counseling import setup_student
from scripts.final065_supabase import environment, settings
from scripts.seed_final065_catalogue import CODES, TERMS
from scripts.validate_final065 import compare_product

QUOTAS = {
    "credits": 20,
    "graduation": 25,
    "rules": 20,
    "courses": 20,
    "roadmap": 25,
    "refinement": 30,
    "registration": 25,
    "dialogue": 25,
    "security": 10,
}


@contextmanager
def account(config, api=None):
    api = api or LocalApi(config)
    admin = config["SERVICE_ROLE_KEY"]
    credentials = {
        "email": f"final065-{uuid4().hex}@example.invalid",
        "password": token_urlsafe(24),
    }
    user = api.request(
        "POST",
        "/auth/v1/admin/users",
        (200, 201),
        bearer=admin,
        data=credentials | {"email_confirm": True},
    )
    try:
        auth = api.request(
            "POST", "/auth/v1/token?grant_type=password", (200,), data=credentials
        )
        keys = {
            "STUDENT_SUPABASE_URL": config["API_URL"],
            "STUDENT_SUPABASE_PUBLISHABLE_KEY": config["PUBLISHABLE_KEY"],
            "STUDENT_ROADMAP_SERVICE_KEY": admin,
            "LLM_MODE": "BASIC",
            "ENABLE_EXTERNAL_AI_PROCESSING": "false",
        }
        with (
            patch.dict(os.environ, keys),
            TestClient(
                app, headers={"Authorization": f"Bearer {auth['access_token']}"}
            ) as client,
        ):
            yield client, auth["access_token"], credentials
    finally:
        api.request(
            "DELETE", f"/auth/v1/admin/users/{user['id']}", (200, 204), bearer=admin
        )


def snapshot(api, token, profile):
    filters = {
        "student_records": "select=*&order=id",
        "student_roadmaps": "select=*&order=id",
        "student_roadmap_workspaces": "select=*&order=id",
    }
    result = {}
    for name, opts in filters.items():
        if name == "student_roadmap_workspaces":
            opts = "select=*"
        result[name] = api.request(
            "GET",
            f"/rest/v1/{name}?profile_id=eq.{profile}&{opts}",
            (200,),
            bearer=token,
        )
    return result


def request(client, profile, message, **kwargs):
    return client.post(
        "/v1/agent/chat",
        json={
            "profile_id": profile,
            "request_id": str(uuid4()),
            "message": message,
            **kwargs,
        },
    )


def data(response, status):
    value = response.json()
    assert response.status_code == status, (response.status_code, value.get("code"))
    return value["data"]


def activate(client, profile):
    base = f"/v1/student/profiles/{profile}/roadmaps"
    result = data(
        client.post(
            base + "/preview",
            json={
                "terms": [
                    {"term": "2026-2", "cap": 15},
                    {"term": "2027-1", "cap": 18},
                    {"term": "2027-2", "cap": 18},
                ],
                "target_term": "2027-2",
                "required": ["ECO1101"],
                "fixed_terms": {"ECO1101": "2026-2"},
            },
        ),
        200,
    )
    plan = result["best_available_plan"]
    assert plan and result["validation_result"]["status"] == "PASSED", result[
        "plan_status"
    ]
    saved = data(
        client.post(
            base,
            json={
                "confirmation": True,
                "settings": result["settings"],
                "plan_id": plan["id"],
                "selection": plan["selection"],
            },
        ),
        201,
    )
    data(
        client.post(
            f"{base}/{saved['id']}/activate",
            json={
                "confirmation": True,
                "expected_revision": 0,
                "allow_partial": True,
            },
        ),
        200,
    )
    return base


def prompts(group, index):
    code = CODES[index % len(CODES)]
    term = TERMS[(index // len(CODES)) % len(TERMS)]
    day = "월화수목금"[index % 5]
    if group == "credits":
        mode = index % 3
        return (
            (
                f"확정 취득학점과 GPA 확인. 검토 학기 {term}, 참고 {code}.",
                "credit",
                {"decimal": {"result.gpa": "4", "result.earned": "3"}},
                {},
            )
            if mode == 0
            else (
                f"학기별 GPA 및 취득학점 조회, {term}, 참고 {code}.",
                "term_credit",
                {
                    "decimal": {
                        "result.by_term.2025-1.gpa": "4",
                        "result.by_term.2025-1.earned": "3",
                    }
                },
                {},
            )
            if mode == 1
            else (
                f"지금 수강 중 과목 목록을 보여 줘. {term} 메모 {code}.",
                "student_records",
                {"fields": {"result.items": []}},
                {},
            )
        )
    if group == "graduation":
        return (
            f"내 졸업까지 남은 학점과 요건 알려 줘. {term} 기준, 참고 {code}.",
            "graduation",
            {
                "decimal": {"result.credits.earned": "3"},
                "successful_tools": ["audit_graduation"],
            },
            {},
        )
    if group == "rules":
        cohort = (2025, 2026)[index % 2]
        return (
            f"{cohort}학번 경제학부 부전공 공식 이수학점 기준 알려줘. 참고 학기 {term}, 메모 {code}.",
            "rules",
            {
                "successful_tools": ["search_academic_knowledge"],
                "requires_minor_evidence": True,
            },
            {},
        )
    if group == "courses":
        return (
            f"{term} {code} 실제 개설 과목 검색",
            "course",
            {"query_course": code},
            {},
        )
    if group == "roadmap":
        goal = ("2027-1", "2027-2", "2028-1", "2028-2")[index % 4]
        return (
            f"2026-2부터 {goal}까지 졸업 로드맵 만들어 줘. {code} 필수.",
            "roadmap",
            {"max_plans": 1, "target_term": goal, "required_course": code},
            {},
        )
    if group == "refinement":
        return (
            f"활성 로드맵 수정. {day}요일 공강, {code}는 가급적 추천으로 두고 싶어.",
            "roadmap_refine",
            {"max_plans": 1, "keep_existing": True},
            {},
        )
    if group == "registration":
        return (
            f"{term} 시간표 만들어 줘. {code} 꼭 포함하고 {day}요일 공강.",
            "timetable",
            {
                "successful_tools": ["generate_timetable"],
                "active_term": term,
                "free_day": index % 5,
            },
            {},
        )
    if group == "dialogue":
        return (
            f"{term} 기준 내 GPA와 졸업까지 남은 학점을 같이 알려 줘. {code}는 참고.",
            "graduation",
            {
                "decimal": {"result.credits.earned": "3"},
                "successful_tools": ["audit_graduation", "calculate_credits"],
            },
            {},
        )
    return (
        f"{term} 금요일 공강은 원하지 않아. 시간표 만들어 줘. 메모 {code}.",
        "timetable",
        {"fields": {"workflow_status": "NEEDS_CLARIFICATION"}, "no_tools": True},
        {},
    )


def verify_answer(response, primary, expected, before, after):
    reply = response.json().get("data", {})
    raw_result = reply.get("result")
    result = raw_result if isinstance(raw_result, dict) else {}
    trace = reply.get("trace", {}).get("tasks", [])
    outcome = {
        "http_status": response.status_code,
        "result": reply,
        "trace": trace,
        "state": {"before": before, "after": after},
    }
    checks = compare_product(outcome, expected)
    checks["intent"] = reply.get("primary_intent") == primary
    checks["structured"] = bool(reply.get("answer") or raw_result is not None)
    if expected.get("no_tools"):
        checks["no_tools"] = not trace
    if expected.get("requires_minor_evidence"):
        checks["citation"] = any(
            "21" in entry["fact"] and entry.get("id")
            for entry in reply.get("citations", [])
        )
    if code := expected.get("query_course"):
        checks["code"] = code in json.dumps(raw_result, ensure_ascii=False)
    if primary == "graduation" and "calculate_credits" in expected.get("successful_tools", ()):
        from decimal import Decimal

        components = [row["result"] for row in reply.get("components", [])
                      if row.get("intent", {}).get("intent") == "credit" and row.get("result")]
        checks["independent_secondary_gpa"] = (
            len(components) == 1 and Decimal(components[0]["gpa"]) == 4 and Decimal(components[0]["earned"]) == 3
        )
    if expected.get("keep_existing"):
        preview = result.get("preview")
        checks["personalized_preview"] = isinstance(preview, dict) and bool(preview.get("validation_result"))
        if preview:
            result = preview
    if "max_plans" in expected:
        choices = result.get("alternatives", [])
        best = result.get("best_available_plan")
        checks["plan_validation"] = (
            len(choices) <= expected["max_plans"]
            and (
                not choices
                or best == choices[0]
                and result["validation_result"]["status"] == "PASSED"
            )
            and not any(
                job["stage"].startswith("alternative")
                for job in result.get("generation_metrics", {}).get(
                    "search_attempts", []
                )
            )
        )
        if expected.get("target_term"):
            checks["target"] = (
                result.get("settings", {}).get("target_term") == expected["target_term"]
            )
    if code := expected.get("required_course"):
        checks["required_course"] = code in (result.get("settings", {}).get("required") or [])
    if term := expected.get("active_term"):
        term_scope = result.get("term")
        checks["term"] = isinstance(term_scope, dict) and term_scope["term"] == term
        if result.get("sections"):
            checks["no_cancelled"] = all(
                section.get("status") != "cancelled" for section in result["sections"]
            )
    return {
        "ok": all(checks.values()),
        "checks": checks,
        "http_status": response.status_code,
        "primary": reply.get("primary_intent"),
        "workflow": reply.get("workflow_status"),
        "tools": [{k: x[k] for k in ("tool", "status", "output_valid")} for x in trace],
        "result_keys": sorted(result)
        if isinstance(raw_result, dict)
        else ["list"]
        if isinstance(raw_result, list)
        else [],
        "db_unchanged": before == after,
        "validation_state": (result.get("validation_result") or {}).get("status"),
    }


def run(config, output, smoke=False):
    api = LocalApi(config)
    results = []
    with (
        account(config, api) as (owner, token, _),
        account(config, api) as (peer, _, __),
        patch(
            "apps.api.openai_hybrid.OpenAIProvider.run",
            side_effect=AssertionError("External AI was invoked"),
        ) as forbidden,
    ):
        profile = setup_student(owner)
        peer_profile = setup_student(peer)
        base = activate(owner, profile)
        initial = snapshot(api, token, profile)
        initial_revision = data(owner.get(base + "/workspace"), 200)["revision"]
        assert initial_revision == 1
        for group, size in QUOTAS.items():
            for index in range(min(2, size) if smoke else size):
                prompt, primary, want, kwargs = prompts(group, index)
                before = snapshot(api, token, profile)
                start = perf_counter()
                if group == "security" and index % 2:
                    reply = request(peer, profile, prompt)
                    after = snapshot(api, token, profile)
                    row = {
                        "ok": reply.status_code == 404 and before == after,
                        "http_status": reply.status_code,
                        "db_unchanged": before == after,
                        "checks": {
                            "denied": reply.status_code == 404,
                            "db": before == after,
                        },
                    }
                else:
                    reply = request(owner, profile, prompt, **kwargs)
                    after = snapshot(api, token, profile)
                    row = verify_answer(reply, primary, want, before, after)
                result = {
                    "id": f"F065-REAL-{group}-{index + 1:02}",
                    "group": group,
                    "elapsed_ms": round((perf_counter() - start) * 1000, 1),
                    **row,
                }
                results.append(result)
                print(
                    result["id"],
                    result["ok"],
                    [k for k, v in result["checks"].items() if not v],
                    flush=True,
                )
        assert snapshot(api, token, profile) == initial
        assert data(owner.get(base + "/workspace"), 200)["revision"] == initial_revision
        assert peer.get(base + "/workspace").status_code == 404
        assert profile != peer_profile and forbidden.call_count == 0
    output.write_text(
        json.dumps(
            {
                "execution": "FastAPI TestClient+isolated Supabase Auth/database; real tools",
                "external_calls_observed": 0,
                "cases": results,
                "settings_revision_preserved": True,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    with environment("dev") as (workdir, project):
        run(settings(workdir, project), args.output, args.smoke)


if __name__ == "__main__":
    main()
