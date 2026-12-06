"""Verify the workspace and direct attachment upload against dedicated local services."""

import json
import os
import sys
from pathlib import Path
from secrets import token_urlsafe
from uuid import uuid4

import pytest
from playwright.sync_api import expect, sync_playwright
from test_final09_fix_browser import review_student  # noqa: F401
from test_study_browser import ROOT, server, unused_port

from scripts.check_phase03_http import PROFILES, LocalApi
from scripts.local_supabase import DEV_DIR, DEV_ID, status

pytestmark = pytest.mark.skipif(os.getenv("FINAL09_FIX04_EDGE") != "1", reason="dedicated local Edge run")


@pytest.fixture
def planning_student(request):
    if os.getenv("FINAL09_FIX04_OFFICIAL_LOCAL") != "1":
        stack, credentials, profile = request.getfixturevalue("review_student")
        LocalApi(stack).request("PATCH", f"{PROFILES}?id=eq.{profile}", (204,),
                                bearer=stack["SERVICE_ROLE_KEY"], data={"progression_year": 2})
        yield stack, credentials, profile
        return
    stack = status(DEV_DIR, DEV_ID)
    local = LocalApi(stack)
    admin = stack["SERVICE_ROLE_KEY"]
    credentials = {"email": f"fix04-{uuid4().hex}@example.invalid", "password": token_urlsafe(24)}
    account = local.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin,
                            data={**credentials, "email_confirm": True})
    try:
        university, = local.request("GET", "/rest/v1/universities?code=eq.YONSEI&select=id", (200,), bearer=admin)
        profile, = local.request("POST", PROFILES, (201,), bearer=admin, headers={"Prefer": "return=representation"},
                                 data={"user_id": account["id"], "university_id": university["id"],
                                       "admission_year": 2025, "progression_year": 2, "major_type": "single"})
        yield stack, credentials, profile["id"]
    finally:
        local.request("DELETE", f"/auth/v1/admin/users/{account['id']}", (200, 204), bearer=admin)


def test_planning_save_and_restore(planning_student):
    stack, credentials, profile = planning_student
    official_local = os.getenv("FINAL09_FIX04_OFFICIAL_LOCAL") == "1"
    baseline = os.getenv("FINAL09_FIX04_BASELINE") == "1"
    out = ROOT / "artifacts/private/final09-fix-04"
    build_path = out / "build.json" if official_local and not baseline else ROOT / "artifacts/private/final09-fix-03/build.json"
    build = json.loads(build_path.read_text(encoding="utf-8"))
    web = Path(build["web"]).resolve()
    assert build["returncode"] == 0 and web.parent == (ROOT / ".local/w").resolve()
    out = out / ("official-baseline" if official_local and baseline else "official-local" if official_local else "final")
    out.mkdir(exist_ok=True)
    api_port, web_port = build["api_port"], unused_port()
    api, origin = f"http://127.0.0.1:{api_port}", f"http://127.0.0.1:{web_port}"
    web_env = {key: value for key, value in os.environ.items() if not key.startswith(("OPENAI_", "STUDENT_"))}
    web_env.update(APP_ENV="development", STUDENT_API_ORIGIN=api, NEXT_PUBLIC_STUDENT_STORAGE_UPLOAD="1")
    api_env = web_env | {"STUDENT_SUPABASE_URL": stack["API_URL"],
                         "STUDENT_SUPABASE_PUBLISHABLE_KEY": stack["PUBLISHABLE_KEY"],
                         "STUDENT_ROADMAP_SERVICE_KEY": stack["SERVICE_ROLE_KEY"], "LLM_MODE": "BASIC",
                         "ENABLE_EXTERNAL_AI_PROCESSING": "false"}
    node = ["node", "node_modules/next/dist/bin/next"]

    with (
        server([sys.executable, "-m", "uvicorn", "apps.api.main:app", "--host", "127.0.0.1", "--port", str(api_port),
                "--no-access-log"], cwd=ROOT, env=api_env, url=api + "/health"),
        server([*node, "start", "--hostname", "127.0.0.1", "--port", str(web_port)], cwd=web, env=web_env,
               url=origin + "/health"),
        sync_playwright() as playwright,
    ):
        browser = playwright.chromium.launch(channel="msedge")
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page_errors: list[str] = []
            page.on("pageerror", lambda error: page_errors.append(type(error).__name__))
            page.set_default_timeout(15_000)
            page.goto(origin + "/study", wait_until="domcontentloaded")
            page.get_by_label("이메일", exact=True).fill(credentials["email"])
            page.get_by_label("비밀번호", exact=True).fill(credentials["password"])

            with page.expect_response(lambda row: row.url.endswith("/api/v1/session") and row.request.method == "POST") as signed:
                page.get_by_role("button", name="로그인", exact=True).click()
            assert signed.value.ok
            bearer = signed.value.json()["data"]["access_token"]
            headers = {"Authorization": f"Bearer {bearer}"}
            root = f"{api}/v1/student/profiles/{profile}"
            assistant = page.get_by_role("form", name="학사 도우미")
            expect(assistant).to_be_visible()
            prompt = assistant.get_by_label("질문", exact=True)
            outcomes = {}
            for kind, message, resource in (
                ("roadmap", "2026-2 15학점 로드맵 2027-2 졸업 목표", "roadmaps"),
                ("timetable", "2026-2 신촌 경제학부 12학점 시간표 만들어 줘. ECO1101 필수.", "timetables"),
                ("mileage", "2026-2 신촌 경제학부 일반 재학생 마일리지 배분, ECO1101 필수", "mileage-strategy"),
            ):
                if official_local and kind != "mileage":
                    continue
                reset = assistant.get_by_role("button", name="새 대화", exact=True)
                if reset.count():
                    reset.click()
                    expect(reset).to_have_count(0)
                prompt.fill(message)
                with page.expect_response(lambda row: row.url.endswith("/agent/chat")
                                          and row.request.method == "POST", timeout=55_000) as response:
                    assistant.get_by_role("button", name="질문하기", exact=True).click()
                assert response.value.ok
                reply = response.value.json()["data"]
                assert not reply.get("llm_called")
                result = reply.get("result") or {}
                section_rows = result.get("sections", {})
                info = {"outcome": reply.get("planning_outcome"), "scope": (reply.get("registration_scope") or {}).get("type"),
                        "validation_status": result.get("validation_status"), "budget": result.get("mileage_budget"),
                        "required_missing": result.get("missing_required"), "coverage": result.get("data_coverage"),
                        "violations": result.get("violations"), "fixture_year": 2,
                        "eco1101_sections": [row for row in section_rows.values() if row.get("course") == "ECO1101"]
                        if isinstance(section_rows, dict) else [],
                        "draft": bool(reply.get("save_draft"))}
                outcomes[kind] = info
                (out / "planning.json").write_text(json.dumps(outcomes, indent=2), encoding="utf-8")
                if not info["draft"]:
                    continue
                if official_local:
                    expect(assistant.get_by_role("list", name="분반별 마일리지")).to_be_visible()
                    assert not page_errors
                    for edit, setting, amount in (
                        ("ECO1101 7점으로 고정해서 다시 계산해 줘", "locks", 7),
                        ("ECO1101 최소 5점 조건도 반영해 줘", "floors", 5),
                    ):
                        prompt.fill(edit)
                        with page.expect_response(lambda row: row.url.endswith("/agent/chat")
                                                  and row.request.method == "POST", timeout=60_000) as adjusted:
                            assistant.get_by_role("button", name="질문하기", exact=True).click()
                        assert adjusted.value.ok
                        reply = adjusted.value.json()["data"]
                        result = reply["result"]
                        assert reply["save_draft"]
                        required = next(row for row in result["allocation_details"] if row["course"] == "ECO1101")
                        assert required["points"] == 7
                        assert reply["save_draft"]["request"][setting][required["id"]] == amount
                    info["fixed_and_minimum_verified"] = True
                save = page.get_by_role("button", name="이 미리보기 저장", exact=True).last
                expect(save).to_be_visible()
                page.once("dialog", lambda dialog: dialog.accept())
                with page.expect_response(lambda row, endpoint=resource: row.url.endswith("/" + endpoint)
                                          and row.request.method == "POST", timeout=60_000) as saved:
                    save.click()
                info["save_http"] = saved.value.status
                if saved.value.ok:
                    saved_id = saved.value.json()["data"]["id"]
                    rows = page.request.get(f"{root}/{resource}", headers=headers)
                    info["restored"] = rows.ok and any(row["id"] == saved_id for row in rows.json()["data"])
                    if kind == "roadmap":
                        state = page.request.get(f"{root}/roadmaps/workspace", headers=headers).json()["data"]
                        assert state["active_roadmap_id"] is None
                        activated = page.request.post(f"{root}/roadmaps/{saved_id}/activate", headers=headers,
                            data={"confirmation": True, "expected_revision": state["revision"],
                                  "expected_plan": None, "allow_partial": True})
                        info["activate_http"] = activated.status
                        state = page.request.get(f"{root}/roadmaps/workspace", headers=headers).json()["data"]
                        info["active_restored"] = state["active_roadmap_id"] == saved_id
                    if kind == "mileage":
                        assert result["mileage_budget"] == 72
                        assert result["allocation_details"] and all(
                            row["points"] <= row["cap"] for row in result["allocation_details"]
                        )
                        assert info["restored"]
                else:
                    info["save_code"] = saved.value.json().get("code")
                (out / "planning.json").write_text(json.dumps(outcomes, indent=2), encoding="utf-8")
                if official_local:
                    assert info.get("restored"), "Mileage result must save and reload on the official local catalogue"
                    if baseline:
                        continue
                    page.get_by_role("link", name="마일리지 저장 목록과 재검증", exact=True).last.click()
                    page.get_by_text("마일리지 배분 계획 만들기", exact=True).click()
                    page.get_by_role("button", name="저장한 배분 조회").click()
                    page.get_by_role("button", name="저장 배분 불러오기 및 재검증").click()
                    restored = page.get_by_role("region", name="불러온 마일리지 배분")
                    expect(restored).to_be_visible(timeout=45_000)
                    with page.expect_response(lambda row: row.url.endswith("/mileage-strategy/preview")
                                              and row.request.method == "POST", timeout=60_000) as rebid:
                        restored.get_by_role("button", name="저장 조건으로 재배분").click()
                    assert rebid.value.ok and rebid.value.json()["data"]["allocation_details"]
                    assert not page_errors
                    info["restored_conditions_replanned"] = True
                    (out / "planning.json").write_text(json.dumps(outcomes, indent=2), encoding="utf-8")
        finally:
            browser.close()
