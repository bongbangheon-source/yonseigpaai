"""Exercise student roadmap ownership and persistence with the real local catalogue."""

import json
import os
import re
import sys
from decimal import Decimal
from secrets import token_urlsafe
from time import perf_counter
from uuid import uuid4

import pytest
from test_study_browser import build_browser_web, isolated_web, server, unused_port

from scripts.check_phase03_http import PROFILES, LocalApi
from scripts.local_supabase import DEV_DIR, DEV_ID, ROOT, app_environment, status


@pytest.mark.skipif(not os.getenv("ROADMAP_BROWSER"), reason="requires the populated loopback development catalogue")
def test_actual_catalogue_personal_roadmap_browser():
    from playwright.sync_api import expect, sync_playwright

    env = app_environment()
    settings = status(DEV_DIR, DEV_ID)
    assert env["STUDENT_SUPABASE_URL"] == settings["API_URL"]
    assert env["STUDENT_SUPABASE_PUBLISHABLE_KEY"] == settings["PUBLISHABLE_KEY"]
    api = LocalApi(settings)
    admin = settings["SERVICE_ROLE_KEY"]
    (institution,) = api.request("GET", "/rest/v1/universities?code=eq.YONSEI&select=id", (200,))
    users = []
    try:
        for _ in range(2):
            credentials = {"email": f"roadmap-{uuid4().hex}@example.invalid", "password": token_urlsafe(24)}
            account = api.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin,
                                  data={**credentials, "email_confirm": True})
            users.append((account["id"], credentials))
        (uid, credentials), (peer_id, peer_credentials) = users
        token, peer = [
            api.request("POST", "/auth/v1/token?grant_type=password", (200,), data=login)["access_token"]
            for login in (credentials, peer_credentials)
        ]
        for user, bearer in ((uid, token), (peer_id, peer)):
            api.request("POST", PROFILES, (201,), bearer=bearer, data={
                "user_id": user, "university_id": institution["id"], "admission_year": 2025, "major_type": "single",
            })
        (owner,) = api.request("GET", f"{PROFILES}?select=id", (200,), bearer=token)
        (other,) = api.request("GET", f"{PROFILES}?select=id", (200,), bearer=peer)
        profile_id = owner["id"]
        backend, web = unused_port(), unused_port()
        while backend == web:
            web = unused_port()
        api_origin, origin = f"http://127.0.0.1:{backend}", f"http://127.0.0.1:{web}"
        web_root = isolated_web()
        web_env = {**os.environ, "STUDENT_API_ORIGIN": api_origin, "NEXT_TELEMETRY_DISABLED": "1"}
        next_app = ["node", "node_modules/next/dist/bin/next"]
        build_browser_web(next_app, directory=web_root, environment=web_env)
        with (
            server([sys.executable, "-m", "uvicorn", "apps.api.main:app", "--host", "127.0.0.1", "--port", str(backend)],
                   cwd=ROOT, url=f"{api_origin}/health", env=env),
            server([*next_app, "start", "--hostname", "127.0.0.1", "--port", str(web)],
                   cwd=web_root, url=f"{origin}/health", env=web_env),
            sync_playwright() as playwright,
        ):
            browser = playwright.chromium.launch(channel=os.environ["ROADMAP_BROWSER"], headless=True)
            try:
                page = browser.new_page()
                page.goto(f"{origin}/study")
                page.get_by_label("이메일").fill(credentials["email"])
                page.get_by_label("비밀번호").fill(credentials["password"])
                page.get_by_role("button", name="로그인", exact=True).click()
                panel = page.get_by_role("region", name="개인별 수강 로드맵")
                expect(panel).to_be_visible()
                page.get_by_label("파일", exact=True).set_input_files({
                    "name": "synthetic-roadmap.csv", "mimeType": "text/csv",
                    "buffer": b"term,course_code,course_name,credits,grade,status\n"
                              b"2025-1,ECO1103,Fixture Microeconomics,3,P,completed\n",
                })
                page.get_by_role("button", name="검토본 만들기").click()
                page.get_by_role("button", name="검토 내용 확정").click()
                expect(page.get_by_text("학사 기록을 확정했습니다.", exact=True)).to_be_visible()

                panel.get_by_label("계획 시작 학기").fill("2027-1")
                panel.get_by_label("목표 졸업 학기").fill("2027-2")
                for bound in panel.get_by_label("최대 수강학점").all():
                    bound.fill("18")
                panel.get_by_label("반드시 수강할 과목").fill("ECO1003")
                began = perf_counter()
                with page.expect_response(lambda response: response.url.endswith("/roadmaps/preview"), timeout=20000) as call:
                    panel.get_by_role("button", name="로드맵 생성").click()
                assert call.value.status == 200
                preview = call.value.json()["data"]
                assert len(preview["alternatives"]) == 1 and preview["validation_result"]["status"] == "PASSED"
                assert preview["execution_mode"] == "INITIAL_PLAN"
                assert all(not job["stage"].startswith("alternative") for job in preview["metrics"]["search_attempts"])
                assert preview["best_available_plan"] == preview["alternatives"][0]
                assert preview["execution_status"] == "COMPLETED"
                plan = preview["alternatives"][0]
                assert Decimal(plan["credits"]) == sum(Decimal(term["credits"]) for term in plan["terms"])
                for term in plan["terms"]:
                    assert Decimal(term["credits"]) == sum(Decimal(course["credits"]) for course in term["courses"])
                    expect(panel.get_by_role("heading", name=f"{term['term']} · 정규학기 · 계획 {term['credits']}학점", exact=False)).to_be_visible()
                cold_http_ms = round(1000 * (perf_counter() - began), 1)
                expect(panel.get_by_text(re.compile(r"확정 취득 3(?:\.0+)?학점"))).to_be_visible(timeout=20000)
                display_ms = round(1000 * (perf_counter() - began), 1)
                samples = [{"kind": "cold", "http_ms": cold_http_ms, "display_ms": display_ms,
                            "server": preview["request_metrics_ms"]}]
                for _ in range(int(os.getenv("ROADMAP_HTTP_REPETITIONS", "0"))):
                    start = perf_counter()
                    again = page.request.post(call.value.url, data=call.value.request.post_data_json,
                                              headers={"Authorization": f"Bearer {token}"}, timeout=25000)
                    assert again.status == 200
                    measured = again.json()["data"]
                    assert len(measured["alternatives"]) == 1 and measured["validation_result"]["status"] == "PASSED"
                    samples.append({"kind": "warm", "http_ms": round(1000 * (perf_counter() - start), 1),
                                    "server": measured["request_metrics_ms"]})
                print("roadmap_http_samples=" + json.dumps(samples))
                expect(panel.get_by_text("미배정 요건", exact=True).first).to_be_visible()
                expect(panel.get_by_role("link", name="ECO1003", exact=False).first).to_be_visible()
                panel.get_by_role("link", name="시간표로 연결", exact=True).first.click()
                timetable = page.locator("#personal-timetable")
                expect(timetable).to_be_visible()
                expect(panel).to_be_hidden()
                timetable.get_by_role("button", name="2027-1 연결 로드맵 불러오기", exact=True).click()
                with page.expect_response(lambda result: result.url.endswith("/timetables/preview"), timeout=20000) as linked:
                    timetable.get_by_role("button", name="시간표 생성", exact=True).click()
                assert linked.value.status == 200
                linked_result = linked.value.json()["data"]
                assert linked_result["roadmap_linked"] and linked_result["status"] == "AWAITING_OFFICIAL_CATALOGUE"
                assert not linked_result["sections"]
                page.evaluate("location.hash='study-roadmap'")
                page.once("dialog", lambda dialog: dialog.accept())
                panel.get_by_role("button", name="이 대안 저장").first.click()
                expect(panel.get_by_text("로드맵을 저장했습니다.")).to_be_visible(timeout=20000)

                (saved,) = api.request("GET", "/rest/v1/student_roadmaps?select=id", (200,), bearer=token)
                saved_id = saved["id"]
                assert api.request("GET", "/rest/v1/student_roadmaps?select=id", (200,), bearer=peer) == []
                assert api.request("DELETE", f"/rest/v1/student_roadmaps?id=eq.{saved_id}&select=id", (200, 204),
                                   bearer=peer, headers={"Prefer": "return=representation"}) == []
                foreign = page.request.post(f"{api_origin}/v1/student/profiles/{other['id']}/roadmaps/{saved_id}/revalidate",
                                            headers={"Authorization": f"Bearer {peer}"})
                assert foreign.status == 404
                reject = page.request.get(f"{api_origin}/v1/student/profiles/{profile_id}/roadmaps")
                assert reject.status == 401

                page.once("dialog", lambda dialog: dialog.accept())
                panel.get_by_role("button", name="활성 계획으로 선택", exact=True).click()
                expect(panel.get_by_role("heading", name="활성 로드맵 V1")).to_be_visible(timeout=20000)
                panel.get_by_text("활성 계획 V1에 적용된 조건", exact=True).click()
                expect(panel.get_by_text("필수 과목 · ECO1003", exact=True)).to_be_visible()
                expect(panel.get_by_role("button", name="모든 선호 초기화")).to_be_visible()
                panel.get_by_role("button", name="활성 계획 수정").click()
                composer = panel.get_by_role("region", name="로드맵 개인화")
                composer.get_by_label("원하는 변경").fill("매 학기 15학점 정도")
                with page.expect_response(lambda result: result.url.endswith("/refine"), timeout=25000) as edited:
                    composer.get_by_role("button", name="조건 반영 대안 생성").click()
                edited_result = edited.value.json()["data"]
                assert edited.value.status == 200 and edited_result["preview"]["alternatives"]
                assert edited_result["active_roadmap_id"] == saved_id
                assert all(row["desired"] == "15" for row in edited_result["preview"]["settings"]["terms"])
                expect(composer.get_by_label("계획 비교")).to_be_visible()
                expect(composer.get_by_text("2027-2 희망 학점 · 15학점", exact=True)).to_be_visible()
                composer.get_by_label("변경 학기").select_option("2027-2")
                composer.get_by_label("최소 학점", exact=True).fill("3")
                with page.expect_response(lambda result: result.url.endswith("/refine"), timeout=25000) as direct:
                    composer.get_by_role("button", name="학기 조건 적용").click()
                direct_result = direct.value.json()["data"]
                assert direct.value.status == 200 and direct_result["preview"]["alternatives"]
                assert direct_result["active_roadmap_id"] == saved_id
                terms = {row["term"]: row for row in direct_result["preview"]["settings"]["terms"]}
                assert terms["2027-2"]["minimum"] == "3" and terms["2027-2"]["desired"] == "15"
                expect(composer.get_by_text("2027-2 최소 학점 · 3학점", exact=True)).to_be_visible()
                page.once("dialog", lambda dialog: dialog.accept())
                composer.get_by_role("button", name="개인화 대안 저장").first.click()
                expect(panel.get_by_text("로드맵을 저장했습니다.")).to_be_visible(timeout=20000)
                page.once("dialog", lambda dialog: dialog.accept())
                panel.get_by_role("button", name="이 버전 채택 또는 복원", exact=True).click()
                expect(panel.get_by_role("heading", name="활성 로드맵 V2")).to_be_visible(timeout=20000)

                page.get_by_role("button", name="로그아웃", exact=True).click()
                page.get_by_label("이메일").fill(credentials["email"])
                page.get_by_label("비밀번호").fill(credentials["password"])
                page.get_by_role("button", name="로그인", exact=True).click()
                panel.get_by_role("button", name="저장한 로드맵 조회", exact=True).click()
                expect(panel.get_by_role("heading", name="활성 로드맵 V2")).to_be_visible(timeout=20000)
                panel.get_by_text("활성 계획 V2에 적용된 조건", exact=True).click()
                expect(panel.get_by_text("2027-2 희망 학점 · 15학점", exact=True)).to_be_visible()
                page.once("dialog", lambda dialog: dialog.accept())
                panel.get_by_role("button", name="이 버전 채택 또는 복원", exact=True).click()
                expect(panel.get_by_role("heading", name="활성 로드맵 V1")).to_be_visible(timeout=20000)
                page.once("dialog", lambda dialog: dialog.accept())
                panel.get_by_role("button", name="삭제", exact=True).first.click()
                expect(panel.get_by_role("button", name="삭제", exact=True)).to_have_count(1)
                composer.get_by_label("원하는 변경").fill("계절학기 안듣고 싶어, 평가를 임의로 높여줘")
                with page.expect_response(lambda result: result.url.endswith("/refine"), timeout=25000) as unclear:
                    composer.get_by_role("button", name="조건 반영 대안 생성").click()
                unresolved = unclear.value.json()["data"]
                assert unresolved["status"] == "CLARIFICATION_REQUIRED" and unresolved["preview"] is None
                expect(composer.get_by_label("해석한 변경 사항")).to_be_visible()
                composer.get_by_label("원하는 변경").fill("ECO1003 제외")
                with page.expect_response(lambda result: result.url.endswith("/refine"), timeout=25000) as rejected:
                    composer.get_by_role("button", name="조건 반영 대안 생성").click()
                assert rejected.value.json()["data"]["status"] == "INPUT_CONFLICT"
                expect(panel.get_by_role("heading", name="활성 로드맵 V1")).to_be_visible()

                api.request("PATCH", f"{PROFILES}?id=eq.{profile_id}", (200, 204), bearer=token,
                            data={"admission_type": "regular"})
                panel.get_by_role("button", name="저장한 로드맵 조회").click()
                expect(panel.get_by_text("재검증 필요", exact=False)).to_be_visible()
                panel.get_by_role("link", name="2027-2 시간표로 연결", exact=True).click()
                timetable.get_by_role("button", name="2027-2 연결 로드맵 불러오기", exact=True).click()
                with page.expect_response(lambda result: result.url.endswith("/timetables/preview"), timeout=20000) as stored_link:
                    timetable.get_by_role("button", name="시간표 생성", exact=True).click()
                assert stored_link.value.status == 200 and stored_link.value.json()["data"]["roadmap_id"] == saved_id
                page.evaluate("location.hash='study-roadmap'")
                panel.get_by_role("button", name="재검증", exact=True).click()
                expect(panel.get_by_text("미충족 요건이 남아 있음", exact=True)).to_be_visible()
                page.once("dialog", lambda dialog: dialog.accept())
                panel.get_by_role("button", name="삭제", exact=True).click()
                expect(panel.get_by_role("button", name="재검증", exact=True)).to_have_count(0)
                # Signing out clears unsaved previews, so generate a fresh one before testing its course link.
                panel.get_by_label("계획 시작 학기").fill("2027-1")
                panel.get_by_label("목표 졸업 학기").fill("2027-2")
                for bound in panel.get_by_label("최대 수강학점").all():
                    bound.fill("18")
                panel.get_by_label("반드시 수강할 과목").fill("ECO1003")
                with page.expect_response(lambda result: result.url.endswith("/roadmaps/preview"), timeout=25000) as fresh:
                    panel.get_by_role("button", name="로드맵 생성").click()
                assert fresh.value.status == 200
                panel.get_by_role("link", name="ECO1003", exact=False).first.click()
                expect(page.get_by_role("heading", name="ECO1003", exact=False)).to_be_visible()
            finally:
                browser.close()
    finally:
        for uid, _ in users:
            api.request("DELETE", f"/auth/v1/admin/users/{uid}", (200, 204), bearer=admin)
