"""Run the official academic chat in Edge against the development index."""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from secrets import token_urlsafe
from time import perf_counter
from uuid import UUID, uuid4

import httpx2 as httpx
import pytest
from test_study_browser import build_browser_web, isolated_web, server, unused_port

from scripts.check_phase03_http import LocalApi
from scripts.local_supabase import DEV_DIR, DEV_ID, ROOT, configured_values, status


@pytest.mark.skipif(not os.getenv("ACADEMIC_CHAT_BROWSER"), reason="local development index and Edge required")
def test_official_chat_browser(tmp_path):
    from playwright.sync_api import expect, sync_playwright

    settings = status(DEV_DIR, DEV_ID)
    api = LocalApi(settings)
    admin = settings["SERVICE_ROLE_KEY"]
    university, = api.request("GET", "/rest/v1/universities?code=eq.YONSEI&select=id", (200,))
    creds = {"email": f"chat-browser-{uuid4().hex}@example.com", "password": token_urlsafe(24)}
    account = api.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin, data=creds | {"email_confirm": True})
    new_creds = None
    live_openai = os.getenv("FINAL01_OPENAI_BROWSER") == "1"
    try:
        owner_token = api.request("POST", "/auth/v1/token?grant_type=password", (200,), data=creds)["access_token"]
        profile, = api.request("POST", "/rest/v1/student_profiles", (201,), bearer=admin,
                               headers={"Prefer": "return=representation"},
                               data={"user_id": account["id"], "university_id": university["id"],
                                     "admission_year": 2025, "major_type": "single", "progression_year": 2})
        backend, frontend = unused_port(), unused_port()
        while frontend == backend:
            frontend = unused_port()
        back, front = f"http://127.0.0.1:{backend}", f"http://127.0.0.1:{frontend}"
        web = isolated_web()
        web_env = {k: v for k, v in os.environ.items() if not k.startswith("OPENAI_") and k != "AI_LEDGER_SERVICE_KEY"}
        web_env.update(STUDENT_API_ORIGIN=back, NEXT_TELEMETRY_DISABLED="1")
        env = {**web_env,
               "STUDENT_SUPABASE_URL": settings["API_URL"], "STUDENT_SUPABASE_PUBLISHABLE_KEY": settings["PUBLISHABLE_KEY"],
               "ACADEMIC_EMBEDDING_DIR": "missing-for-browser-lexical-proof"}
        if live_openai:
            key = os.getenv("OPENAI_API_KEY") or configured_values().get("OPENAI_API_KEY")
            assert key, "missing synthetic OpenAI test key"
            env.update(LLM_MODE="HYBRID_OPENAI", OPENAI_API_KEY=key, OPENAI_MODEL="gpt-6-luna",
                       OPENAI_BUDGET_SCOPE="final01_test", OPENAI_SYNTHETIC_ACCOUNT=account["id"],
                       AI_LEDGER_SERVICE_KEY=admin, ENABLE_EXTERNAL_AI_PROCESSING="true")
        node = ["node", "node_modules/next/dist/bin/next"]
        build_browser_web(node, directory=web, environment=web_env)
        with (server([sys.executable, "-m", "uvicorn", "apps.api.main:app", "--port", back.rsplit(":", 1)[1]],
                     cwd=ROOT, url=f"{back}/health", env=env),
              server([*node, "start", "--hostname", "127.0.0.1", "--port", front.rsplit(":", 1)[1]],
                     cwd=web, url=f"{front}/health", env=web_env), sync_playwright() as playwright):
            browser = playwright.chromium.launch(channel=os.environ["ACADEMIC_CHAT_BROWSER"])
            context = browser.new_context()
            context.set_default_timeout(15_000)
            context.set_default_navigation_timeout(20_000)
            try:
                page = context.new_page()
                page.goto(f"{front}/study")
                page.get_by_label("이메일").fill(creds["email"])
                page.get_by_label("비밀번호").fill(creds["password"])
                page.get_by_role("button", name="로그인", exact=True).click()
                form = page.get_by_role("form", name="학사 도우미")
                response_timeout = 30000 if live_openai else 5000
                form.get_by_label("질문").fill("2025학번 경제학 부전공 필요 학점")
                form.get_by_role("button", name="질문하기").click()
                expect(form.get_by_text("21학점 이상", exact=False)).to_be_visible(timeout=response_timeout)
                expect(form.get_by_role("link", name="부전공", exact=False)).to_be_visible()
                form.get_by_label("질문").fill("2026학년도 2학기 마일리지 동점자 처리")
                form.get_by_role("button", name="질문하기").click()
                expect(form.get_by_text("특수교육대상자", exact=False)).to_be_visible(timeout=response_timeout)
                expect(form.get_by_text("21학점 이상", exact=False)).to_be_visible()
                form.get_by_role("button", name="대화 지우기").click()
                expect(form.get_by_text("21학점 이상", exact=False)).to_have_count(0)
                def ask(message):
                    form.get_by_label("질문").fill(message)
                    form.get_by_role("button", name="질문하기").click()
                    turn = form.get_by_role("article").last
                    expect(turn.get_by_text(message, exact=True)).to_be_visible(timeout=30000)
                    return turn

                def paid_rows():
                    owner_id = UUID(account["id"])
                    sql = ("select count(*) from private.openai_attempts "
                           f"where scope='final01_test' and account_id='{owner_id}'")
                    return int(subprocess.check_output(
                        ["docker", "exec", f"supabase_db_{DEV_ID}", "psql", "-U", "postgres", "-Atc", sql],
                        timeout=8,
                    ).strip())

                if live_openai:
                    consent = form.get_by_role("checkbox", name="필요할 때 OpenAI", exact=False)
                    expect(consent).not_to_be_checked()
                    initial = ask("2026-2 12학점 시간표, 금요일 공강. 오전 수업 제외.")
                    expect(initial.get_by_label("적용한 시간표 조건")).to_contain_text("금요일 공강")
                    expect(initial.get_by_role("region", name="학업 계획 검증")).to_be_visible()
                    assert paid_rows() == 0
                    consent.check()
                    with page.expect_response(lambda res: res.url.endswith("/agent/chat"), timeout=30000) as exchange:
                        paid = ask("금요일 공강을 목요일 공강으로 바꿔. 오전 제한만 해제.")
                    data = exchange.value.json()["data"]
                    assert data["provider"]["external_calls"] == 1 and data["provider"]["ledger"] == "settled"
                    expect(paid.get_by_text("HYBRID · OpenAI 해석과 공식 학사 도구", exact=True)).to_be_visible()
                    expect(paid.get_by_label("적용한 시간표 조건")).to_contain_text("목요일 공강")
                    assert data["context"]["free_days"] == [3] and data["context"]["morning"] is False
                    page.screenshot(path=tmp_path / "synthetic-openai-assistant.png")
                    assert data["provider"]["route"] == "HYBRID_CONFIRMED"
                    assert paid_rows() == 1
                    message = "졸업까지 이수할 과목을 여러 학기에 나눠 담고 공강 시간표도 볼 수 있을까? 이번 학기는 15학점."
                    consent.uncheck()
                    with page.expect_response(lambda res: res.url.endswith("/agent/chat")) as basic_exchange:
                        ask(message)
                    basic = basic_exchange.value.json()["data"]
                    assert basic["primary_intent"] == "timetable"
                    assert paid_rows() == 1
                    consent.check()
                    with page.expect_response(lambda res: res.url.endswith("/agent/chat"), timeout=30000) as luna_exchange:
                        accepted = ask(message)
                    hybrid = luna_exchange.value.json()["data"]
                    assert hybrid["provider"]["route"] == "HYBRID_ACCEPTED"
                    assert hybrid["provider"]["ledger"] == "settled"
                    assert hybrid["primary_intent"] == "roadmap"
                    assert any(task["tool"] == "generate_roadmap" for task in hybrid["trace"]["tasks"])
                    assert hybrid["context"]["free_days"] == [3]
                    assert hybrid["context"]["target"] == 15 and hybrid["context"]["target_term"] is None
                    expect(accepted.get_by_text("확인할 정보 · 목표 졸업 학기", exact=True)).to_be_visible()
                    expect(accepted.get_by_label("적용한 시간표 조건")).to_contain_text("목요일 공강")
                    assert hybrid["planning_outcome"]["plan_status"] in {"CONDITIONAL", "NEEDS_INFORMATION"}
                    assert paid_rows() == 2
                    expect(accepted.get_by_text("OpenAI 해석을 검증하고 공식 계산 도구에 반영했습니다.")).to_be_visible()
                    consent.uncheck()
                    form.get_by_role("button", name="대화 지우기").click()
                    expect(form.get_by_role("article")).to_have_count(0)
                    ask("2026-2 12학점 시간표, 금요일 공강. 오전 수업 제외.")
                    assert paid_rows() == 2
                    form.get_by_role("button", name="대화 지우기").click()
                    expect(form.get_by_role("article")).to_have_count(0)
                else:
                    expect(form.get_by_role("checkbox", name="필요할 때 OpenAI", exact=False)).to_have_count(0)

                diagnosis = ask("내 졸업까지 남은 학점")
                expect(diagnosis.get_by_text("확정 학적과 채택된 규칙", exact=False)).to_be_visible()
                empty_terms = ask("학기별 GPA를 보여 줘")
                expect(empty_terms.get_by_text("먼저 확인된 학사 기록을 등록해 주세요.")).to_be_visible()
                headers = {"Authorization": f"Bearer {owner_token}"}
                uploaded = httpx.post(f"{back}/v1/imports", params={"profile_id": profile["id"]},
                                      headers=headers | {"Content-Type": "text/csv"}, content=(
                                          b"term,course_code,course_name,credits,grade,status\n"
                                          b"2025-1,ECO1103,Synthetic,3,A0,completed\n"
                                      )).raise_for_status().json()["data"]
                httpx.post(f"{back}/v1/imports/{uploaded['id']}/confirm", headers=headers,
                           json={"records": uploaded["preview"]["records"]}).raise_for_status()
                terms = ask("학기별 GPA를 보여 줘")
                term_table = terms.get_by_role("table", name="학기별 학점과 GPA")
                expect(term_table.get_by_role("rowheader", name="2025-1")).to_be_visible()
                plan = ask("2026-2 신촌 경제학부 12학점 시간표와 마일리지 배분. ECO1101 꼭 포함, 금요일 무조건 공강.")
                expect(plan.get_by_label("적용한 시간표 조건")).to_contain_text("금요일 공강")
                expect(plan.get_by_label("분반별 마일리지")).to_contain_text("ECO1101")
                update = ask("ECO1101 7점으로 고정해 줘")
                expect(update.get_by_label("적용한 시간표 조건")).to_contain_text("금요일 공강")
                expect(update.get_by_label("분반별 마일리지").get_by_text("ECO1101", exact=False)).to_contain_text("7점")
                page.once("dialog", lambda dialog: dialog.dismiss())
                update.get_by_role("button", name="이 미리보기 저장").click()
                path = f"/rest/v1/student_mileage_strategies?profile_id=eq.{profile['id']}&select=id"
                assert api.request("GET", path, (200,), bearer=owner_token) == []
                page.once("dialog", lambda dialog: dialog.accept())
                update.get_by_role("button", name="이 미리보기 저장").click()
                expect(page.get_by_text("미리보기를 저장했습니다.", exact=True)).to_be_visible()
                page.get_by_text("마일리지 배분 계획 만들기", exact=True).click()
                page.get_by_role("button", name="저장한 배분 조회").click()
                page.get_by_role("button", name="저장 배분 재검증").click()
                expect(page.get_by_text("저장 배분 한도 검증 통과", exact=False)).to_be_visible()
                recovery = ask("ECO1101 신청 실패라 다시 계산해 줘")
                expect(recovery.get_by_text("수강변경용 대체 시간표", exact=False)).to_be_visible()
                expect(recovery.get_by_role("button", name="이 미리보기 저장")).to_have_count(0)

                nav = page.get_by_role("navigation", name="학사관리 메뉴")
                nav.get_by_role("link", name="저장한 계획", exact=True).click()
                shelf = page.get_by_role("region", name="저장한 학사계획")
                expect(shelf.get_by_text("저장 배분", exact=False)).to_be_visible()
                shelf.get_by_role("button", name="재검증", exact=True).click()
                expect(shelf.get_by_text("조건부 배분", exact=False)).to_be_visible()
                page.once("dialog", lambda dialog: dialog.accept())
                shelf.get_by_role("button", name="삭제", exact=True).click()
                expect(shelf.get_by_text("선택한 계획을 삭제했습니다.")).to_be_visible()

                new_creds = {"email": f"workspace-browser-{uuid4().hex}@example.com", "password": token_urlsafe(24)}
                page.get_by_role("button", name="로그아웃").click()
                page.goto(f"{front}/study#study-overview")
                page.get_by_role("button", name="회원가입", exact=True).click()
                page.get_by_label("이메일", exact=True).fill(new_creds["email"])
                page.get_by_label("비밀번호", exact=True).fill(new_creds["password"])
                page.get_by_label("비밀번호 확인", exact=True).fill("different-password")
                page.get_by_role("button", name="계정 만들기", exact=True).click()
                expect(page.get_by_role("alert").get_by_text("비밀번호 확인이 일치하지 않습니다.")).to_be_visible()
                page.get_by_label("비밀번호 확인", exact=True).fill(new_creds["password"])
                with page.expect_response(lambda reply: reply.url.endswith("/api/v1/signup")) as signup:
                    page.get_by_role("button", name="계정 만들기", exact=True).click()
                assert signup.value.status == 201
                setup = page.get_by_role("form", name="신규 학사 프로필")
                setup.get_by_label("입학 학년도").fill("2025")
                setup.get_by_label("입학 학기").select_option("2")
                setup.get_by_label("신청 학년").select_option("2")
                setup.get_by_label("목표 졸업 학기").fill("2028-2")
                setup.get_by_label("희망 학기당 학점").fill("15")
                setup.get_by_role("button", name="프로필 만들기").click()
                expect(page.get_by_role("region", name="학사자료 업로드")).to_be_visible()
                page.locator('input[type="file"]').set_input_files({
                    "name": "synthetic.csv", "mimeType": "text/csv",
                    "buffer": b"term,course_code,course_name,credits,grade,status\n2025-1,ECO1103,Synthetic,3,A0,completed",
                })
                page.get_by_role("button", name="검토본 만들기").click()
                page.get_by_role("button", name="검토 내용 확정").click()
                expect(page.get_by_text("학사 기록을 확정했습니다.")).to_be_visible()
                nav.get_by_role("link", name="학점 계산기").click()
                goal = page.get_by_role("form", name="목표 GPA 계산")
                goal.get_by_label("목표 누적 GPA").fill("4.10")
                goal.get_by_label("추가 평점 산입 학점").fill("3")
                goal.get_by_role("button", name="필요 평균 계산").click()
                expect(goal.get_by_text("필요 평균 4.20", exact=False)).to_be_visible()
                nav.get_by_role("link", name="졸업 로드맵").click()
                roadmap = page.get_by_role("region", name="개인별 수강 로드맵")
                expect(roadmap.get_by_label("목표 졸업 학기")).to_have_value("2028-2")
                nav.get_by_role("link", name="사용자 설정", exact=True).click()
                preferences = page.get_by_role("form", name="영구 수강 선호")
                expect(preferences.get_by_label("입학 학기")).to_have_value("2")
                preferences.get_by_label("목표 졸업 학기").fill("2090-2")
                preferences.get_by_label("기본 희망 캠퍼스").select_option("sinchon")
                preferences.get_by_role("group", name="기본 필수 공강").get_by_label("금", exact=True).check()
                preferences.get_by_role("button", name="기본 설정 저장").click()
                expect(page.get_by_text("기본 설정을 저장했습니다.")).to_be_visible()

                reopened = browser.new_page()
                try:
                    reopened.goto(f"{front}/study#study-settings")
                    reopened.get_by_label("이메일").fill(new_creds["email"])
                    reopened.get_by_label("비밀번호", exact=True).fill(new_creds["password"])
                    reopened.get_by_role("button", name="로그인", exact=True).click()
                    persisted = reopened.get_by_role("form", name="영구 수강 선호")
                    expect(persisted.get_by_label("목표 졸업 학기")).to_have_value("2090-2")
                    expect(persisted.get_by_label("희망 학기당 학점")).to_have_value("15")
                    expect(persisted.get_by_label("기본 희망 캠퍼스")).to_have_value("sinchon")
                    expect(persisted.get_by_role("group", name="기본 필수 공강").get_by_label("금", exact=True)).to_be_checked()
                finally:
                    reopened.close()
                signup_token = api.request("POST", "/auth/v1/token?grant_type=password", (200,),
                                           data=new_creds)["access_token"]
                saved_profiles = api.request("GET", "/rest/v1/student_profiles?select=id", (200,), bearer=signup_token)
                settings_url = f"{back}/v1/student/profiles/{saved_profiles[0]['id']}/planning-preferences"
                auth = {"Authorization": f"Bearer {signup_token}"}
                snapshot = httpx.get(settings_url, headers=auth).json()["data"]
                race_payload = {key: value for key, value in snapshot.items() if key != "admission_year"}
                with ThreadPoolExecutor(max_workers=2) as workers:
                    replies = list(workers.map(lambda credits: httpx.put(
                        settings_url, headers=auth, json=race_payload | {"preferred_credits": credits},
                    ), (12, 18)))
                assert sorted(reply.status_code for reply in replies) == [200, 409]
                accepted = next(reply.json()["data"] for reply in replies if reply.status_code == 200)
                assert httpx.get(settings_url, headers=auth).json()["data"] == accepted
                nav.get_by_role("link", name="대시보드").focus()
                expect(nav.get_by_role("link", name="대시보드")).to_be_focused()
                page.keyboard.press("Enter")
                expect(page.get_by_role("region", name="현재 학사 현황")).to_be_visible()
                sizes = ((1920, 1080), (1440, 900), (1366, 768), (768, 900), (390, 844), (360, 780))
                for width, height in sizes:
                    page.set_viewport_size({"width": width, "height": height})
                    assert page.evaluate("document.documentElement.scrollWidth") == width
                nav.get_by_role("combobox", name="학사관리 메뉴").select_option("timetable")
                expect(page.get_by_role("region", name="개인 시간표")).to_be_visible()
                page.get_by_role("button", name="시간표 조건 상담").click()
                expect(form.get_by_role("textbox", name="질문")).to_have_value("2026-2 시간표에 적용할 조건을 확인하고 싶어")
                page.get_by_role("navigation", name="주 메뉴").get_by_role("link", name="강의 탐색").click()
                search = page.get_by_role("form", name="공식 과목 검색")
                search.get_by_label("과목명 또는 학정번호").fill("ECO1101")
                search.get_by_role("button", name="검색").click()
                result_table = page.get_by_role("region", name="공식 개설 분반 표")
                result_table.get_by_role("checkbox", name="ECO1101-", exact=False).first.check()
                expect(page.get_by_role("region", name="분반 비교")).to_be_visible()
                page.get_by_role("navigation", name="주 메뉴").get_by_role("link", name="내 학사관리").click()
                expect(page.get_by_role("region", name="현재 학사 현황")).to_be_visible()
                if live_openai:
                    owner_headers = {"Authorization": f"Bearer {owner_token}"}
                    owner_sessions = httpx.get(f"{back}/v1/agent/sessions", headers=owner_headers).json()["data"]
                    active_session = owner_sessions[0]["id"]
                    query_url = f"{front}/api/v1/agent/sessions/{active_session}"
                    assert page.request.get(query_url, headers=owner_headers).status == 200
                    assert page.request.get(query_url, headers=auth).status == 404
                    (tmp_path / "verified-counseling-flows.json").write_text(json.dumps({
                        "official_minor_rule": True, "official_tie_rule": True,
                        "unconsented_timetable": True, "luna_same_interpretation": True,
                        "luna_different_tool_adopted": True, "private_graduation_diagnosis": True,
                        "integrated_mileage_plan": True, "selective_mileage_update": True,
                        "failure_recalculation": True, "confirmed_save_and_requery": True,
                        "other_account_session_denied": True,
                    }), encoding="utf-8")
                if os.getenv("REM16_BROWSER_METRICS"):
                    measure_browser(browser, page, nav, front, tmp_path)
            finally:
                try:
                    context.close()
                finally:
                    browser.close()
    finally:
        if new_creds:
            registered = api.request("GET", "/auth/v1/admin/users?per_page=1000", (200,), bearer=admin)["users"]
            new_account = next((user for user in registered if user["email"] == new_creds["email"]), None)
            if new_account:
                api.request("DELETE", f"/auth/v1/admin/users/{new_account['id']}", (200, 204), bearer=admin)
        api.request("DELETE", f"/auth/v1/admin/users/{account['id']}", (200, 204), bearer=admin)


def measure_browser(browser, page, nav, front, tmp_path):
    from playwright.sync_api import expect

    guest = browser.new_page(viewport={"width": 1440, "height": 900})
    samples = {"catalogue_initial_ms": [], "catalogue_search_ms": [], "dashboard_display_ms": []}
    try:
        for code in ("ECO1101", "ECO1103") * 5:
            started = perf_counter()
            guest.goto(f"{front}/catalogue")
            search = guest.get_by_role("form", name="공식 과목 검색")
            expect(search).to_be_visible()
            samples["catalogue_initial_ms"].append(round((perf_counter() - started) * 1000, 2))
            search.get_by_label("과목명 또는 학정번호").fill(code)
            started = perf_counter()
            search.get_by_role("button", name="검색").click()
            expect(guest.get_by_role("region", name="공식 개설 분반 표")
                   .get_by_role("checkbox", name=f"{code}-", exact=False).first).to_be_visible()
            samples["catalogue_search_ms"].append(round((perf_counter() - started) * 1000, 2))
    finally:
        guest.close()

    for _ in range(10):
        menu = nav.get_by_role("combobox", name="학사관리 메뉴")
        menu.select_option("settings")
        expect(page.get_by_role("form", name="영구 수강 선호")).to_be_visible()
        started = perf_counter()
        menu.select_option("overview")
        expect(page.get_by_role("region", name="현재 학사 현황")).to_be_visible()
        samples["dashboard_display_ms"].append(round((perf_counter() - started) * 1000, 2))
    page.screenshot(path=tmp_path / "synthetic-dashboard-360.png")
    (tmp_path / "browser-latencies.json").write_text(json.dumps(samples, indent=2), encoding="utf-8")
