"""Exercise scoped official rules in a real Edge process on the isolated local data path."""

import os
import sys
from contextlib import ExitStack
from uuid import uuid4

import pytest
from test_study_browser import server, unused_port

from scripts.check_phase03_http import PROFILES, LocalApi
from scripts.evaluate_final01_fix import synthetic_student
from scripts.local_supabase import DEV_DIR, DEV_ID, ROOT, app_environment, status


@pytest.mark.skipif(not os.getenv("TIMETABLE_BROWSER"), reason="requires the local catalogue and Edge")
def test_registration_rules_in_edge():
    from playwright.sync_api import sync_playwright

    dev = status(DEV_DIR, DEV_ID)
    db = LocalApi(dev)
    institution, = db.request("GET", "/rest/v1/universities?code=eq.YONSEI&select=id", (200,))
    departments = db.request("GET", "/rest/v1/departments?select=id,code", (200,))
    codes = {row["code"]: row["id"] for row in departments}
    alternate = f"QA_{uuid4().hex[:8]}"
    subjects = {
        "primary": (3, {"primary": "ECON"}),
        "secondary": (3, {"primary": alternate, "secondary": "ECON"}),
        "minor": (3, {"primary": alternate, "minor": "ECON"}),
        "first_year": (1, {}),
    }
    with ExitStack() as stack:
        admin = dev["SERVICE_ROLE_KEY"]
        created, = db.request("POST", "/rest/v1/departments", (201,), bearer=admin, data={
            "university_id": institution["id"], "code": alternate, "name": "Synthetic department",
        }, headers={"Prefer": "return=representation"})
        codes[alternate] = created["id"]
        stack.callback(db.request, "DELETE", f"/rest/v1/departments?id=eq.{created['id']}", (200, 204), bearer=admin)
        env = app_environment()
        env["LLM_MODE"] = "BASIC"
        env["ENABLE_EXTERNAL_AI_PROCESSING"] = "false"
        port = unused_port()
        origin = f"http://127.0.0.1:{port}"
        stack.enter_context(server([sys.executable, "-m", "uvicorn", "apps.api.main:app", "--host",
                                    "127.0.0.1", "--port", str(port)], cwd=ROOT, url=f"{origin}/health", env=env))
        engine = stack.enter_context(sync_playwright())
        browser = engine.chromium.launch(channel=os.environ["TIMETABLE_BROWSER"], headless=True)
        stack.callback(browser.close)
        page = browser.new_page()
        tokens, profiles = {}, {}
        for label, (year, majors) in subjects.items():
            client, account = stack.enter_context(synthetic_student(False))
            tokens[label] = client.headers["authorization"]
            token = tokens[label].split(" ", 1)[1]
            db.request("POST", PROFILES, (201,), bearer=token, data={
                "user_id": str(account), "university_id": institution["id"],
                "primary_department_id": codes["ECON"], "admission_year": 2025,
                "progression_year": year, "major_type": "single",
            })
            row, = db.request("GET", f"{PROFILES}?select=id", (200,), bearer=token)
            profiles[label] = row["id"]
            for role, code in majors.items():
                db.request("POST", "/rest/v1/student_majors", (201,), bearer=token, data={
                    "user_id": str(account), "profile_id": row["id"], "university_id": institution["id"],
                    "department_id": codes[code], "major_role": role, "status": "confirmed",
                })

        loaded = page.request.get(origin + "/v1/catalog/sections?term=2026-2&history=true").json()["data"]["items"]
        by_code = {(row["course_code"], row["section"]): row["id"] for row in loaded if row["lab"] == "00"
                   and row["campus"] == "sinchon"}
        cases = (
            ("major_ok", "primary", "econ_priority", "ECO3101", "03", "econ-priority-major", False),
            ("secondary_denied", "secondary", "econ_priority", "ECO3101", "03", "econ-priority-major", True),
            ("minor_denied", "minor", "econ_priority", "ECO3101", "03", "econ-priority-major", True),
            ("secondary_regular", "secondary", "general_mileage", "ECO3101", "03", "econ-priority-major", False),
            ("priority_level", "primary", "econ_priority", "ECO2102", "03", "econ-priority-course-level", True),
            ("freshman_regular", "first_year", "general_mileage", "ECO3101", "03", "year_restriction", True),
            ("freshman_separate", "first_year", "freshman_separate", "ECO3101", "03", "year_restriction", False),
            ("upper_separate", "primary", "freshman_separate", "ECO3101", "03", "year_restriction", True),
            ("micro_precondition", "primary", None, "ECO2102", "03", "prerequisite_missing", True),
            ("other_micro_section", "primary", None, "ECO2102", "02", "prerequisite_missing", False),
            ("game_recommendation", "primary", None, "ECO3101", "03", "prerequisite_missing", False),
            ("labour_precondition", "primary", None, "ECO3106", "02", "prerequisite_missing", True),
            ("finance_precondition", "primary", None, "ECO4126", "01", "prerequisite_missing", True),
            ("unresolved_codes", "primary", None, "ECO3104", "01", "prerequisite_missing", False),
        )
        base = f"{origin}/v1/student/profiles"
        for label, subject, phase, code, division, reason, present in cases:
            response = page.request.post(f"{base}/{profiles[subject]}/timetables/validate",
                                         headers={"Authorization": tokens[subject]}, data={
                                             "settings": {"term": "2026-2", "registration_phase": phase},
                                             "section_ids": [by_code[code, division]],
                                         })
            assert response.ok, (label, response.status)
            access = response.json()["data"]["sections"][0]["registration_eligibility"]
            assert (reason in access["reasons"]) == present, (label, access)
            expected_uic = phase == "econ_priority" and code == "ECO3101" and division == "03"
            assert ("econ-priority-uic" in access["reasons"]) is expected_uic
            assert access["phase"] == phase and access["status"] == (
                "INELIGIBLE" if present or expected_uic else "UNKNOWN"
            )
            if present:
                assert access["official_evidence"]
            if label == "game_recommendation":
                assert access["recommended_conditions"]
        denied = page.request.get(f"{base}/{profiles['primary']}/timetables",
                                  headers={"Authorization": tokens["secondary"]})
        assert denied.status == 404
        mine = f"{base}/{profiles['primary']}"
        headers = {"Authorization": tokens["primary"]}
        update = {"term": "2026-2", "over_term": True, "return_status": "returning",
                  "return_requested": True, "return_approved": True, "return_approved_on": "2026-08-10",
                  "transcript_complete": True}
        assert page.request.put(mine + "/registration-facts", headers=headers, data=update).status == 200
        assert page.request.put(mine + "/registration-facts", headers={"Authorization": tokens["secondary"]},
                                data=update).status == 404
        for day, hour, window in ((10, 18, "BEFORE"), (11, 8, "BEFORE"), (11, 9, "OPEN"), (11, 17, "CLOSED")):
            valid = page.request.post(mine + "/timetables/validate", headers=headers, data={
                "settings": {"term": "2026-2", "registration_phase": "general_mileage",
                             "registration_at": f"2026-08-{day}T{hour:02d}:00:00+09:00"},
                "section_ids": [by_code["ECO3101", "03"]],
            })
            assert valid.ok
            assert valid.json()["data"]["sections"][0]["registration_eligibility"]["registration_window_status"] == window
        section_id = by_code["ECO3101", "03"]
        for awarded, balance in (([], 72), ([section_id], 60)):
            plan = page.request.post(mine + "/mileage-strategy/priority-summary", headers=headers, data={
                "settings": {"term": "2026-2"}, "requested_sections": [section_id],
                "awarded_sections": awarded, "available_budget": 72,
            })
            assert plan.ok and plan.json()["data"]["remaining_budget"] == balance
        for day, hour, minute, expected in (
            (29, 23, 59, "BEFORE"), (30, 9, 59, "BEFORE"), (30, 10, 0, "OPEN"),
            (30, 14, 59, "OPEN"), (30, 15, 0, "CLOSED"), (31, 10, 0, "CLOSED"),
        ):
            response = page.request.post(mine + "/timetables/validate", headers=headers, data={
                "settings": {"term": "2026-2", "registration_phase": "econ_priority",
                             "registration_at": f"2026-07-{day}T{hour:02d}:{minute:02d}:00+09:00"},
                "section_ids": [section_id],
            })
            assert response.ok
            assert response.json()["data"]["sections"][0]["registration_eligibility"]["registration_window_status"] == expected
        naive = page.request.post(mine + "/timetables/validate", headers=headers, data={
            "settings": {"term": "2026-2", "registration_at": "2026-07-30T10:00:00"},
            "section_ids": [section_id],
        })
        assert naive.status == 422
        for inputs, expected in (
            ({"settings": {"term": "2027-1"}}, "POLICY_UNVERIFIED"),
            ({"requested_sections": [section_id, section_id]}, 422),
            ({"awarded_sections": [by_code["ECO2102", "02"]]}, 422),
            ({"requested_sections": [section_id] * 6}, 422),
        ):
            response = page.request.post(mine + "/mileage-strategy/priority-summary", headers=headers, data={
                "settings": {"term": "2026-2"}, "requested_sections": [section_id],
                "available_budget": 72, **inputs,
            })
            if isinstance(expected, int):
                assert response.status == expected
            else:
                assert response.ok and response.json()["data"]["status"] == expected
        assert page.request.put(mine + "/registration-facts", data=update).status == 401
        print(f"Edge authenticated API flows: {len(cases) + 21}")
