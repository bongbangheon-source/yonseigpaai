"""Check the new academic contract over authenticated HTTP from Edge."""

import os
import sys
from contextlib import ExitStack
from decimal import ROUND_CEILING, Decimal

import pytest
from test_study_browser import server, unused_port

from scripts.evaluate_final01_fix import synthetic_student
from scripts.evaluate_final04b_counseling import setup_student
from scripts.local_supabase import ROOT, app_environment


@pytest.mark.skipif(not os.getenv("ROADMAP_BROWSER"), reason="requires local Edge and development data")
def test_final04b_authenticated_edge_flows():
    from playwright.sync_api import sync_playwright

    env = app_environment() | {"LLM_MODE": "BASIC", "ENABLE_EXTERNAL_AI_PROCESSING": "false"}
    port = unused_port()
    origin = f"http://127.0.0.1:{port}"
    with ExitStack() as stack:
        stack.enter_context(server([sys.executable, "-m", "uvicorn", "apps.api.main:app", "--port", str(port)],
                                   cwd=ROOT, url=origin + "/health", env=env))
        owner, _ = stack.enter_context(synthetic_student(False))
        other, _ = stack.enter_context(synthetic_student(False))
        profile = setup_student(owner)
        browser_engine = stack.enter_context(sync_playwright())
        browser = browser_engine.chromium.launch(channel=os.getenv("ROADMAP_BROWSER"), headless=True)
        stack.callback(browser.close)
        page = browser.new_page()
        page.goto(origin + "/health")
        headers = {"Authorization": owner.headers["authorization"]}
        stranger = {"Authorization": other.headers["authorization"]}
        base = f"{origin}/v1/student/profiles/{profile}"
        flows = set()

        def operation(label, method, path, expected=200, **options):
            response = page.request.fetch(path, method=method, headers=options.pop("headers", headers), **options)
            assert response.status == expected, (label, response.status)
            flows.add(label)
            return response.json()["data"] if response.status == 200 else None

        for required in ("3.20", "4.10", "4.30"):
            for credits in (3, 6, 9, 18):
                actual = operation((required, credits), "POST", origin + "/v1/credits/goal", data={
                    "profile_id": profile, "target_gpa": required, "additional_credits": str(credits),
                })
                average = (Decimal(required) * (3 + credits) - 12) / credits
                assert Decimal(actual["required_average"]) == average.quantize(Decimal(".01"), rounding=ROUND_CEILING)
                assert actual["status"] == ("UNREACHABLE" if average > Decimal("4.3") else "CONDITIONAL")
        for route, minimum in (("regular_single", 48), ("minor", 21), ("economics_primary_double", 36)):
            result = operation(route, "GET", f"{base}/roadmaps/current?route={route}")
            major = next(row for row in result["audit"]["assessment"]["children"] if row["id"] == "major")
            assert Decimal(major["target"]) == minimum
            assert Decimal(result["credits"]["earned"]) == 3
        settings = {"target_term": "2026-2", "terms": [{"term": "2026-2", "cap": "6", "minimum": "3"}]}
        phased = operation("minimum_load", "POST", base + "/roadmaps/preview", data=settings)
        assert phased["target_feasibility"]["status"] == "INFEASIBLE"
        assert phased["alternatives"] and all(Decimal(plan["terms"][0]["credits"]) >= 3
                                              for plan in phased["alternatives"])
        operation("scoped_leave", "PUT", base + "/registration-facts",
                  data={"term": "2026-2", "academic_status": "leave"})
        blocked = operation("inactive_term", "POST", base + "/roadmaps/preview", data=settings)
        assert blocked["target_feasibility"]["status"] == "INFEASIBLE"
        assert blocked["reasons"] == ["minimum_exceeds_term_capacity"]
        missing = operation("outside_official_coverage", "POST", base + "/roadmaps/preview",
                            data={"target_term": "2028-1", "terms": [{"term": "2028-1"}]})
        assert missing["target_feasibility"]["status"] == "DATA_UNAVAILABLE"
        operation("peer_scope", "POST", base + "/roadmaps/preview", expected=404, headers=stranger, data=settings)
        operation("anonymous_scope", "POST", base + "/roadmaps/preview", expected=401, headers={}, data=settings)
        chat = operation("basic", "POST", origin + "/v1/agent/chat",
                         data={"message": "내 졸업까지 남은 학점", "profile_id": profile})
        assert chat["provider"]["external_calls"] == 0 and "audit_graduation" in chat["tool_calls"]
        assert len(flows) == 22
        print(f"FINAL-04-B authenticated Edge API flows: {len(flows)}")


@pytest.mark.skipif(not os.getenv("ROADMAP_BROWSER"), reason="requires populated official local evidence")
def test_official_code_change_reaches_owned_credits_and_graduation():
    document = (
        "term,course_code,course_name,credits,grade,status,category,attempt_no,retake_mode\n"
        "2026-1,YCD1102,Synthetic official-course attempt,3,C0,completed,학선,1,\n"
        "2026-2,YCD1105,Synthetic official-course retake,3,B0,completed,학선,2,counted\n"
    ).encode()
    with synthetic_student(False) as (client, _):
        profile = client.post("/v1/student/profiles", json={
            "admission_year": 2025, "progression_year": 2, "major_type": "single",
        })
        profile.raise_for_status()
        key = profile.json()["data"]["id"]
        draft = client.post(f"/v1/imports?profile_id={key}", headers={"Content-Type": "text/csv"}, content=document)
        draft.raise_for_status()
        parsed = draft.json()["data"]
        assert parsed["preview"]["records"][1]["retake_mode"] == "counted"
        verified = client.post(f"/v1/imports/{parsed['id']}/confirm", json={"records": parsed["preview"]["records"]})
        verified.raise_for_status()
        audit = client.get(f"/v1/student/profiles/{key}/roadmaps/current")
        audit.raise_for_status()
        assessment = audit.json()["data"]
        credits = assessment["credits"]
        assert Decimal(credits["earned"]) == Decimal(credits["gpa"]) == 3
        assert any(row.get("equivalence_source") for row in credits["entries"])
        total = next(row for row in assessment["audit"]["assessment"]["children"] if row["id"] == "total")
        assert Decimal(total["current"]) == 3
        result = client.post("/v1/agent/chat", json={"profile_id": key, "message": "내 취득학점과 누적 GPA"})
        result.raise_for_status()
        assert Decimal(result.json()["data"]["result"]["earned"]) == 3
