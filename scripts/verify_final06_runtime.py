"""Exercise actual BASIC API and owned local Supabase paths with synthetic records."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from decimal import Decimal
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from scripts.evaluate_final01_fix import synthetic_student
from scripts.evaluate_final04b_counseling import setup_student


def checked(response, status=200):
    content = response.json()
    assert response.status_code == status, (response.status_code, content.get("code"))
    return content.get("data")


def workflow(client, profile):
    records = {}

    def query(label, message, **arguments):
        start = perf_counter()
        result = checked(client.post("/v1/agent/chat", json={
            "profile_id": profile, "request_id": str(uuid4()), "message": message, **arguments,
        }))
        trace = result.get("trace", {}).get("tasks", [])
        records[label] = {"intent": result.get("primary_intent"), "workflow": result["workflow_status"],
                          "trace": trace, "response_ms": round((perf_counter() - start) * 1000, 1)}
        assert result.get("saved") is not True and result.get("provider", {}).get("external_calls", 0) == 0
        return result

    summary = query("credits_and_degree", "내 GPA와 졸업까지 남은 학점을 알려 줘")
    assert summary["primary_intent"] == "graduation" and summary["secondary_intents"] == ["credit"]
    assert Decimal(summary["components"][0]["result"]["gpa"]) == 4
    assert Decimal(summary["result"]["credits"]["earned"]) == 3
    term = query("term_gpa", "학기별 GPA를 보여 줘")
    assert Decimal(term["result"]["by_term"]["2025-1"]["gpa"]) == 4
    degree = query("official_citation", "2025학번 경제학부 부전공 공식 이수학점 기준 알려줘")
    assert degree["primary_intent"] == "rules" and degree["citations"]
    assert any("21" in row["fact"] for row in degree["citations"])
    evidence = query("portal_values", "B01 B02 학점을 대조해 줘",
                     portal_summary=[{"area": "total", "source_row": 2, "confirmed": "3", "required": "126"}],
                     portal_history=[{"term": "2025-1", "attempted": "3", "earned": "3", "gpa": "4.00"}])
    assert evidence["result"]["status"] == "SCOPE_REVIEW_REQUIRED"
    assert all(item["state"] == "MATCH" for item in evidence["result"]["history_comparison"][0]["fields"].values())
    assert evidence["result"]["summary_comparison"]["rows"][0]["fields"]["confirmed"]["state"] == "MATCH"
    ranked = query("interest_recommendation", "2026-2 경제학 전공선택이 부족해 금융 관련 과목 위주로 추천해 줘")
    assert ranked["primary_intent"] == "recommendation" and ranked["result"]["interest_scope"]["requested"] == ["finance"]
    asked = query("ambiguous_request", "2026-2 금요일 공강은 싫어 시간표 만들어 줘")
    assert asked["workflow_status"] == "NEEDS_CLARIFICATION" and not asked["executed_tools"]
    fallback_message = "2026-2 신촌 경제학부 12학점 시간표. ECO1101 꼭 포함, 금요일 공강."
    baseline = query("fallback_baseline", fallback_message)
    with (patch("apps.api.agent.configured_mode", return_value="HYBRID_OPENAI"),
          patch("apps.api.agent.permitted", return_value=True),
          patch("apps.api.openai_hybrid.OpenAIProvider.run", return_value={
              "status": "OPENAI_TIMEOUT", "external_calls": 0, "model": "gpt-6-luna",
          }) as fake):
        fallback = query(
            "mock_timeout", fallback_message, context={"morning": True}, external_ai=True,
        )
        assert (fake.call_count, fallback["provider"]["route"]) == (1, "BASIC_FALLBACK")
        assert "generate_timetable" in fallback["executed_tools"]
        assert fallback["workflow_status"] not in {"BLOCKED", "ERROR", "NEEDS_CLARIFICATION"}
        assert fallback["result"] and baseline["result"]

    session = checked(client.post("/v1/agent/sessions", json={"profile_id": profile}), 201)
    base = f"/v1/student/profiles/{profile}/roadmaps"
    for code in ("ECO1104", "ECO1101"):
        initial = checked(client.post(base + "/preview", json={
            "terms": [{"term": "2026-2", "cap": 15}, {"term": "2027-1", "cap": 18}, {"term": "2027-2", "cap": 18}],
            "target_term": "2027-2", "required": [code], "fixed_terms": {code: "2026-2"},
        }))
        plan = initial["best_available_plan"]
        if plan and initial["validation_result"]["status"] == "PASSED":
            break
    assert plan and initial["validation_result"]["status"] == "PASSED"
    saved = checked(client.post(base, json={
        "confirmation": True, "settings": initial["settings"], "plan_id": plan["id"], "selection": plan["selection"],
    }), 201)
    checked(client.post(f"{base}/{saved['id']}/activate", json={
        "confirmation": True, "expected_revision": 0, "allow_partial": True,
    }))
    linked = query("linked_timetable_and_registration", "2026-2 활성 로드맵에서 시간표와 수강신청 전략을 짜 줘",
                   session_id=session["id"])
    lookup = {row["id"]: row for row in linked["trace"]["tasks"]}
    assert {"profile", "catalogue"}.issubset(lookup["linked_roadmap"]["dependencies"])
    assert "timetable" in lookup["main"]["dependencies"]
    assert any(item.get("result", {}).get("roadmap_id") == saved["id"] for item in linked["components"]
               if isinstance(item.get("result"), dict))
    conditions = query("active_conditions", "현재 로드맵 조건을 보여 줘", session_id=session["id"])
    assert conditions["result"]["active_roadmap_id"] == saved["id"]
    state = checked(client.get(base + "/workspace"))
    assert state["active"]["id"] == saved["id"] and state["revision"] == 1
    return records, session["id"]


def load_test():
    values = []
    with ExitStack() as stack:
        users = []
        for _ in range(20):
            client, _ = stack.enter_context(synthetic_student(False))
            users.append((client, setup_student(client)))

        def one(pair):
            client, profile = pair
            start = perf_counter()
            response = client.post("/v1/agent/chat", json={"profile_id": profile, "message": "내 확정 GPA 알려 줘"})
            result = response.json().get("data", {})
            grade = (result.get("result") or {}).get("gpa")
            return (round((perf_counter() - start) * 1000, 1),
                    response.status_code == 200 and grade is not None and Decimal(grade) == 4)

        for size in (1, 5, 10, 20):
            with ThreadPoolExecutor(max_workers=size) as pool:
                samples = list(pool.map(one, users[:size]))
            times = sorted(value for value, _ in samples)
            values.append({"users": size, "requests": size, "successes": sum(flag for _, flag in samples),
                           "p50_ms": median(times), "p95_ms": times[(95 * size + 99) // 100 - 1],
                           "max_ms": max(times)})
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--load", action="store_true")
    args = parser.parse_args()
    if args.load:
        result = {"kind": "local_api_independent_synthetic_owners", "samples": load_test(), "external_calls": 0}
    else:
        with synthetic_student(False) as (owner, _), synthetic_student(False) as (peer, _):
            profile = setup_student(owner)
            traces, session_id = workflow(owner, profile)
            assert peer.get(f"/v1/agent/sessions/{session_id}").status_code == 404
            assert peer.post("/v1/agent/chat", json={"profile_id": profile, "message": "내 학점"}).status_code == 404
        result = {"kind": "local_api_synthetic_owner", "checks": traces, "peer_denied": 2, "external_calls": 0}
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
