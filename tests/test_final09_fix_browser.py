"""Exercise the actual Webpack build using disposable accounts on the test stack."""

import json
import os
import random
import re
import sys
from contextlib import contextmanager
from pathlib import Path
from secrets import token_urlsafe
from uuid import uuid4

import pymupdf
import pytest
from playwright.sync_api import TimeoutError as BrowserTimeout
from playwright.sync_api import expect, sync_playwright
from test_student_staged_upload import BUCKET, PDF
from test_study_browser import ROOT, server, summary_pdf, unused_port

from scripts.check_phase03_http import PROFILES, LocalApi
from scripts.final065_supabase import environment, settings
from scripts.verify_final07_auth import received_code
from scripts.verify_final07_journeys import synthetic_b02

pytestmark = pytest.mark.skipif(os.getenv("FINAL09_FIX_EDGE") != "1", reason="dedicated synthetic Edge run")


@pytest.fixture
def review_student():
    with environment("test", suffix="f07auth") as (directory, project):
        stack = settings(directory, project)
        api = LocalApi(stack)
        admin = stack["SERVICE_ROLE_KEY"]
        credentials = {"email": f"f09-{uuid4().hex}@example.invalid", "password": token_urlsafe(24)}
        account = api.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin,
                              data={**credentials, "email_confirm": True})
        user = account["id"]
        try:
            university, = api.request("GET", "/rest/v1/universities?code=eq.YONSEI&select=id", (200,), bearer=admin)
            profile, = api.request("POST", PROFILES, (201,), bearer=admin, headers={"Prefer": "return=representation"}, data={
                "user_id": user, "university_id": university["id"], "admission_year": 2025,
                "progression_year": 1, "major_type": "single",
            })
            yield stack, credentials, profile["id"]
        finally:
            objects = api.request("POST", BUCKET.replace("/object/", "/object/list/"), (200,), bearer=admin,
                                  data={"prefix": f"{user}/staging", "limit": 100})
            paths = [f"{user}/staging/{row['name']}" for row in objects if row.get("id")]
            if paths:
                api.request("DELETE", BUCKET, (200,), bearer=admin, data={"prefixes": paths})
            api.request("DELETE", f"/auth/v1/admin/users/{user}", (200, 204), bearer=admin)


def test_review_workspace(review_student):
    stack, credentials, profile = review_student
    out = ROOT / "artifacts/private/final09-fix"
    build = json.loads((out / "build.json").read_text(encoding="utf-8"))
    assert build["returncode"] == 0
    web = Path(build["web"])
    assert web.resolve().parent == (ROOT / ".local/w").resolve()
    backend = f"http://127.0.0.1:{build['api_port']}"
    frontend = f"http://127.0.0.1:{unused_port()}"
    env = {key: value for key, value in os.environ.items() if not key.startswith(("OPENAI_", "STUDENT_SUPABASE_"))}
    env.update({"APP_ENV": "development", "STUDENT_API_ORIGIN": backend,
                        "AUTH_PASSWORD_RECOVERY_ENABLED": "true", "NEXT_TELEMETRY_DISABLED": "1",
                        "LLM_MODE": "BASIC", "ENABLE_EXTERNAL_AI_PROCESSING": "false",
                        "STUDENT_SUPABASE_URL": stack["API_URL"],
                        "STUDENT_SUPABASE_PUBLISHABLE_KEY": stack["PUBLISHABLE_KEY"],
                        "STUDENT_ROADMAP_SERVICE_KEY": stack["SERVICE_ROLE_KEY"]})
    web_env = {key: value for key, value in env.items() if not key.startswith(("STUDENT_SUPABASE_", "OPENAI_"))
               and key not in {"STUDENT_ROADMAP_SERVICE_KEY", "AI_LEDGER_SERVICE_KEY"}}
    node = ["node", "node_modules/next/dist/bin/next"]
    visual = out / "visual"
    visual.mkdir(exist_ok=True)
    results = {}
    only = set(os.getenv("FINAL09_FIX_JOURNEYS", "").split())
    if only and (out / "browser.json").is_file():
        results.update(json.loads((out / "browser.json").read_text(encoding="utf-8")))

    def step(identifier, work):
        if only and identifier not in only and identifier not in {"auth_forms", "J01"}:
            return
        try:
            status = work()
        except (AssertionError, BrowserTimeout) as error:
            # Browser diagnostics may contain synthetic account values. Keep only the failure class and location.
            trace = error.__traceback__
            while trace and trace.tb_next and trace.tb_next.tb_frame.f_code.co_filename == __file__:
                trace = trace.tb_next
            results[identifier] = {"status": "FAIL", "error": type(error).__name__,
                                   "line": trace.tb_lineno if trace else None}
            if str(error).startswith("Expected HTTP "):
                results[identifier]["reason"] = str(error)
        else:
            results[identifier] = {"status": status or "PASS"}
        (out / "browser.json").write_text(json.dumps(results, indent=2), encoding="utf-8")

    with (
        server([sys.executable, "-m", "uvicorn", "apps.api.main:app", "--host", "127.0.0.1", "--port",
                str(build["api_port"]), "--no-access-log"], cwd=ROOT, env=env, url=backend + "/health"),
        server([*node, "start", "--hostname", "127.0.0.1", "--port", frontend.split(":")[-1]],
               cwd=web, env=web_env, url=frontend + "/health"),
        sync_playwright() as playwright,
    ):
        browser = playwright.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(8_000)
        page.set_default_navigation_timeout(25_000)
        bearer = ""
        active_roadmap_id = None
        records_ready = False

        def capture(name):
            page.screenshot(path=visual / f"{name}.png")

        def view(name):
            page.evaluate("(name) => { location.hash = 'study-' + name; }", name)
            expect(page.locator(f"#study-{name}")).to_be_visible()
            page.evaluate("window.scrollTo(0, 0)")

        def request(path, action, *, method="POST", status=200):
            with page.expect_response(lambda row: path in row.url and row.request.method == method,
                                      timeout=25_000) as response:
                action()
            assert response.value.status == status, f"Expected HTTP {status}, got {response.value.status} ({path})"
            return response.value

        @contextmanager
        def accept_confirmation():
            def accept(dialog):
                dialog.accept()

            page.on("dialog", accept)
            try:
                yield
            finally:
                page.remove_listener("dialog", accept)

        def login():
            nonlocal bearer
            page.get_by_label("이메일", exact=True).fill(credentials["email"])
            page.get_by_label("비밀번호", exact=True).fill(credentials["password"])
            response = request("/api/v1/session", page.get_by_role("button", name="로그인", exact=True).click)
            bearer = response.json()["data"]["access_token"]
            expect(page.get_by_role("heading", name="AI 학사 워크스페이스")).to_be_visible()
            expect(page.get_by_role("form", name="학사 도우미")).to_be_visible()

        def ask(text):
            view("assistant")
            page.get_by_label("질문", exact=True).fill(text)
            response = request("/agent/chat", page.get_by_role("button", name="질문하기").click)
            data = response.json()["data"]
            assert not data.get("llm_called")
            expect(page.get_by_text(text, exact=True).last).to_be_visible()
            return data

        def registration_form_screens():
            page.get_by_role("button", name="회원가입", exact=True).click()
            expect(page.get_by_role("heading", name="프로젝트 계정 회원가입")).to_be_visible()
            capture("signup")
            page.get_by_role("button", name="로그인으로 돌아가기").click()
            page.get_by_role("button", name="비밀번호 재설정", exact=True).click()
            expect(page.get_by_role("form", name="비밀번호 재설정")).to_be_visible()
            capture("password-reset")
            page.get_by_role("button", name="로그인으로 돌아가기").click()

        def upload(name, content):
            page.locator('input[type="file"]').set_input_files({"name": name, "mimeType": PDF, "buffer": content})
            with page.expect_response(lambda row: row.url.startswith(stack["API_URL"] + BUCKET)
                                      and row.request.method == "POST") as storage:
                analysis = request("/imports/staged?", page.get_by_role("button", name="검토본 만들기").click)
            assert storage.value.ok and set(json.loads(analysis.request.post_data)) == {"object_id"}
            expect(page.get_by_role("region", name="추출 검토")).to_be_visible()

        def records():
            nonlocal records_ready
            view("records")
            upload("synthetic-b01.pdf", summary_pdf())
            expect(page.get_by_text("포탈 원본의 학점취득현황", exact=True)).to_be_visible()
            summary_only = page.get_by_role("button", name="검토 내용 확정").is_disabled()
            if not summary_only:
                request("/confirm", page.get_by_role("button", name="검토 내용 확정").click)
                expect(page.get_by_text("학사 기록을 확정했습니다.")).to_be_visible()
            with pymupdf.open(stream=synthetic_b02(), filetype="pdf") as pdf:
                pdf.embfile_add("synthetic.bin", random.Random(28).randbytes(5_100_000))
                upload("synthetic-b02.pdf", pdf.tobytes())
            results["J24"] = {"status": "PASS"}
            request("/confirm", page.get_by_role("button", name="검토 내용 확정").click)
            expect(page.get_by_text("학사 기록을 확정했습니다.")).to_be_visible()
            records_ready = True
            capture("academic-records")
            return "BLOCKED" if summary_only else "PASS"

        def registered():
            view("assistant")
            rail = page.get_by_role("region", name="현재 학사 현황")
            expect(rail.get_by_text("취득학점", exact=True)).to_be_visible()
            capture("ai-registered")

        def prepare_records():
            """Use the real legacy API to isolate later journeys after an upload failure."""
            if records_ready:
                return
            headers = {"Authorization": f"Bearer {bearer}"}
            csv = (b"term,course_code,course_name,credits,grade,status\n"
                   b"2026-1,ECO1103,Synthetic course,3,A0,completed")
            staged = page.request.post(backend + f"/v1/imports?profile_id={profile}", data=csv,
                                       headers=headers | {"Content-Type": "text/csv"})
            assert staged.ok
            draft = staged.json()["data"]
            confirmed = page.request.post(backend + f"/v1/imports/{draft['id']}/confirm",
                                          data={"records": draft["preview"]["records"], "certificates": {}},
                                          headers=headers)
            assert confirmed.ok
            page.reload()
            expect(page.get_by_role("navigation", name="학사관리 메뉴")).to_be_visible()

        def unregistered():
            view("assistant")
            expect(page.get_by_text("등록된 학적이 없습니다.", exact=False)).to_be_visible()
            capture("ai-unregistered")

        def gpa():
            view("credits")
            request("/credits/calculate", page.get_by_role("button", name="확정 기록으로 계산").click)
            expect(page.get_by_role("definition").first).to_be_visible()
            page.get_by_label("목표 누적 GPA").fill("3.5")
            page.get_by_label("추가 평점 산입 학점").fill("3")
            request("/credits/goal", page.get_by_role("button", name="필요 평균 계산").click)
            expect(page.get_by_text("필요 평균", exact=False).last).to_be_visible()
            capture("gpa")

        def audit(name):
            view("graduation")
            request("/roadmaps/current?include_in_progress=", page.get_by_role("button", name="확정 기록으로 졸업 진단").click,
                    method="GET")
            expect(page.get_by_role("region", name="졸업 진단", exact=True)).to_be_visible()
            expect(page.get_by_role("link", name="경제학부 공식 졸업요건 게시물")).to_be_visible()
            capture(name)

        def official_sources():
            data = ask("2025학번 경제학부 부전공 공식 이수 기준")
            assert data["citations"]
            expect(page.get_by_role("list", name="응답 근거").last).to_be_visible()

        def ai_roadmap():
            data = ask("2027년 2학기까지 졸업 로드맵을 만들어 줘")
            result = page.locator("#study-plan-result")
            expect(result).to_be_visible()
            payload = data.get("result") or {}
            previews = (payload.get("preview") or payload).get("alternatives", [])
            if previews and previews[0].get("terms"):
                primary = result.get_by_label("학기별 로드맵").first
                expect(primary.locator("details")).to_have_count(len(previews[0]["terms"]))
                for term in previews[0]["terms"]:
                    for course in term["courses"]:
                        expect(primary.get_by_text(course["code"], exact=False).first).to_be_visible()
            else:
                assert data.get("planning_outcome") and not data["planning_outcome"].get("generated")
            capture("ai-roadmap-result")
            return "PASS" if previews and previews[0].get("terms") else "BLOCKED"

        def direct_roadmap(name):
            view("roadmap")
            panel = page.get_by_role("region", name="개인별 수강 로드맵")
            panel.get_by_label("계획 시작 학기").fill("2026-2")
            panel.get_by_label("목표 졸업 학기").fill("2027-2")
            response = request("/roadmaps", panel.get_by_role("button", name="로드맵 생성", exact=True).click)
            assert "status" in response.json()["data"]
            expect(panel.get_by_label("로드맵 결과")).to_be_visible()
            capture(name)

        def activate_roadmap():
            nonlocal active_roadmap_id
            view("roadmap")
            panel = page.get_by_role("region", name="개인별 수강 로드맵")
            save = panel.get_by_role("button", name="이 대안 저장").first
            if not save.count():
                return "BLOCKED"
            with accept_confirmation():
                response = request("/roadmaps", save.click, status=201)
            saved_id = response.json()["data"]["id"]
            expect(panel.get_by_role("region", name="활성 로드맵")).to_have_count(0)
            with accept_confirmation():
                request("/activate", panel.get_by_role("button", name="활성 계획으로 선택").first.click)
            expect(panel.get_by_role("region", name="활성 로드맵")).to_be_visible()
            active_roadmap_id = saved_id
            return "PASS"

        def restore_roadmap():
            if not active_roadmap_id:
                return "BLOCKED"
            view("roadmap")
            page.reload()
            panel = page.get_by_role("region", name="개인별 수강 로드맵")
            saved = request("/roadmaps/workspace", panel.get_by_role("button", name="저장한 로드맵 조회").click, method="GET")
            assert saved.json()["data"]["active_roadmap_id"] == active_roadmap_id
            view("assistant")
            expect(page.get_by_role("link", name="활성 로드맵 열기")).to_be_visible()
            return "PASS"

        def recommendation():
            view("recommendation")
            panel = page.get_by_role("region", name="개인 강의 추천")
            panel.get_by_label("추천 학정번호").fill("ECO4104")
            data = request("/recommendations/rank", panel.get_by_role("button", name="추천 계산").click).json()["data"]
            assert all(row["section"]["status"] == "open" for row in data["items"])
            if not data["evidence_available"]:
                expect(panel.get_by_text("서비스에서 사용 가능한 평가 점수가 아직 없습니다.", exact=False)).to_be_visible()
            capture("recommendation")

        def timetable():
            view("timetable")
            panel = page.get_by_role("region", name="개인 시간표")
            panel.get_by_label("필수 과목", exact=True).fill("ECO1101")
            panel.get_by_label("희망 학점", exact=True).fill("3")
            panel.get_by_label("최대 학점", exact=True).fill("3")
            generate = panel.get_by_role("button", name="시간표 생성", exact=True)
            data = request("/timetables/preview", generate.click).json()["data"]
            assert not data["violations"] and [row["course_code"] for row in data["sections"]] == ["ECO1101"]
            expect(panel.get_by_label("주간 시간표")).to_be_visible()
            capture("timetable")
            request("/timetables/validate", panel.get_by_role("button", name="선택 분반 검증").click)
            with accept_confirmation():
                request("/timetables", panel.get_by_role("button", name="선택 시간표 저장").click, status=201)
            expect(panel.get_by_text("시간표를 저장했습니다.")).to_be_visible()

        def freshman():
            view("registration")
            panel = page.get_by_role("region", name="신입생·1학년 수강신청 전략")
            panel.get_by_text("신청 전략 만들기", exact=True).click()
            panel.get_by_label("전략 대상 학기").fill("2026-2")
            panel.get_by_label("전략 필수 학정번호").fill("ECO1101")
            data = request("/first-year-strategy/preview", panel.get_by_role("button", name="신청 순서 계산").click)
            result = data.json()["data"]
            assert result["target_term"] == "2026-2"
            actions = result["ordered_registration_actions"]
            if actions:
                expect(panel.get_by_role("list", name="권장 신청 순서").get_by_role("listitem")).to_have_count(len(actions))
            else:
                assert not result["primary_timetable"] and result["validation_status"] != "VERIFIED_STRATEGY"
            capture("registration")

        def settings():
            view("settings")
            form = page.get_by_role("form", name="영구 수강 선호")
            credits = form.locator('[name="preferred_credits"]')
            credits.fill("15")
            request("/planning-preferences", form.get_by_role("button", name="기본 설정 저장").click, method="PUT")
            request("/planning-preferences", page.get_by_role("button", name="기본 설정 다시 불러오기").click, method="GET")
            expect(credits).to_have_value("15")
            capture("settings")

        def mileage():
            view("registration")
            panel = page.get_by_role("region", name="재학생 마일리지 배분")
            panel.get_by_text("마일리지 배분 계획 만들기", exact=True).click()
            panel.get_by_label("마일리지 신청 학년").select_option("2")
            panel.get_by_label("마일리지 목표 학점").fill("3")
            panel.get_by_label("마일리지 최대 학점").fill("3")
            panel.get_by_label("배분 필수 학정번호").fill("ECO1101")
            preview = request("/mileage-strategy/preview", panel.get_by_role("button", name="마일리지 전략 비교").click)
            assert "validation_status" in preview.json()["data"]
            expect(panel.get_by_label("마일리지 배분 결과")).to_be_visible()
            validate = panel.get_by_role("button", name="배분 검증")
            if not validate.count() or validate.is_disabled():
                return "BLOCKED"
            request("/mileage-strategy/validate", validate.click)
            save = panel.get_by_role("button", name="검증한 배분 저장")
            if not save.count() or save.is_disabled():
                return "BLOCKED"
            with accept_confirmation():
                request("/mileage-strategy", save.click, status=201)
            expect(panel.get_by_text("마일리지 배분을 저장했습니다.")).to_be_visible()
            return "PASS"

        def saved_plan():
            view("saved")
            panel = page.get_by_role("region", name="저장한 학사계획")
            expect(panel.get_by_label("계획 종류")).to_be_visible()
            panel.get_by_label("계획 종류").select_option("timetables")
            saved = panel.get_by_text("저장 계획 열기", exact=True)
            expect(saved.first).to_be_visible()
            saved.first.click()
            expect(panel.get_by_text("ECO1101", exact=False).first).to_be_visible()
            view("timetable")
            request("/timetables", page.get_by_role("button", name="저장 시간표 조회").click, method="GET")
            page.get_by_role("button", name="저장 분반 불러오기").first.click()
            expect(page.get_by_role("button", name="선택 분반 검증")).to_be_enabled()
            return "PASS"

        def remove_and_sign_out():
            view("records")
            history = page.get_by_role("region", name="학사자료 등록 이력")
            removals = history.get_by_role("button", name="이 기록 삭제")
            expect(removals.first).to_be_visible()
            for _ in range(removals.count()):
                with accept_confirmation():
                    request("/imports/", removals.first.click, method="DELETE")
            expect(removals).to_have_count(0)
            view("assistant")
            expect(page.get_by_text("등록된 학적이 없습니다.", exact=False)).to_be_visible()
            request("/api/v1/session", page.get_by_role("button", name="로그아웃").click, method="DELETE")
            expect(page.get_by_role("heading", name="프로젝트 계정 로그인")).to_be_visible()
            assert not any(cookie["name"] == "planner_refresh" for cookie in page.context.cookies())

        def catalogue():
            page.goto(frontend + "/catalogue")
            form = page.get_by_role("form", name="공식 과목 검색")
            form.get_by_label("학기", exact=True).select_option("2026-2")
            form.get_by_label("과목명 또는 학정번호").fill("ECO1101")
            response = request("q=ECO1101", form.get_by_role("button", name="검색", exact=True).click, method="GET")
            assert response.json()["data"]["items"]
            page.get_by_role("checkbox", name=re.compile(r"^ECO1101-.*비교$")).first.check()
            expect(page.get_by_role("region", name="분반 비교")).to_be_visible()
            capture("public-catalogue")
            page.goto(frontend + "/study", wait_until="domcontentloaded")
            expect(page.get_by_role("form", name="학사 도우미")).to_be_visible()

        def mobile():
            view("assistant")
            for width, height in [(1440, 900), (1366, 768), (768, 1024), (390, 844), (360, 800)]:
                page.set_viewport_size({"width": width, "height": height})
                page.evaluate("window.scrollTo(0, 0)")
                box = page.get_by_role("button", name="질문하기").bounding_box()
                assert box and box["y"] >= 0 and box["y"] + box["height"] <= height
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            capture("mobile-ai")
            ask("내 확정 학점과 GPA 알려줘")

        def mobile_screen(action):
            page.set_viewport_size({"width": 360, "height": 800})
            action()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")

        def keyboard():
            view("assistant")
            question = page.get_by_label("질문", exact=True)
            question.fill("내 확정 학점")
            question.focus()
            page.keyboard.press("Tab")
            send = page.get_by_role("button", name="질문하기")
            expect(send).to_be_focused()
            assert send.evaluate("element => element.matches(':focus-visible')")
            view("credits")
            view("assistant")
            expect(question).to_have_value("내 확정 학점")

        try:
            page.goto(frontend + "/study")
            expect(page.get_by_role("heading", name="프로젝트 계정 로그인")).to_be_visible()
            capture("login")
            step("auth_forms", registration_form_screens)
            step("J01", login)
            step("unregistered", unregistered)
            for identifier, work in (
                ("J03", records), ("prepare_records", prepare_records),
                ("J04", registered), ("J05", gpa), ("J06", lambda: audit("graduation-audit")),
                ("J07", official_sources), ("J08", ai_roadmap), ("J11", lambda: direct_roadmap("roadmap")),
                ("J09", activate_roadmap), ("J10", restore_roadmap),
            ):
                step(identifier, work)
            for surface, name in (("credits", "gpa"), ("graduation", "graduation-audit"), ("roadmap", "roadmap"),
                                  ("records", "academic-records"), ("recommendation", "recommendation"), ("timetable", "timetable"),
                                  ("registration", "registration"), ("saved", "saved-plans"), ("settings", "settings")):
                def screen(surface=surface, name=name):
                    view(surface)
                    if not (visual / f"{name}.png").is_file():
                        capture(name)
                step(f"capture_{name}", screen)
            for identifier, work in (("J12", recommendation), ("J14", timetable), ("J15", freshman), ("J18", settings)):
                step(identifier, work)
            step("J16", mileage)
            step("J17", saved_plan)
            step("J13", catalogue)
            if "/catalogue" in page.url:
                page.goto(frontend + "/study")
            step("J21", mobile)
            step("J22", lambda: mobile_screen(lambda: direct_roadmap("mobile-roadmap")))
            step("J23", lambda: mobile_screen(lambda: audit("mobile-academic")))
            step("keyboard", keyboard)
            step("J25", remove_and_sign_out)
        except BrowserTimeout:
            pytest.fail("Browser did not reach the signed-in review workspace", pytrace=False)
        finally:
            browser.close()
    failures = [identifier for identifier, result in results.items()
                if result["status"] == "FAIL" and (not only or identifier in only)]
    assert not failures, failures


def test_signup_profile_and_mail_recovery():
    out = ROOT / "artifacts/private/final09-fix"
    build = json.loads((out / "build.json").read_text(encoding="utf-8"))
    assert build["returncode"] == 0
    web = Path(build["web"])
    assert web.resolve().parent == (ROOT / ".local/w").resolve()
    email = f"final09-edge-{uuid4().hex}@example.invalid"
    password, replacement = token_urlsafe(24), token_urlsafe(24)
    api_port, web_port = build["api_port"], unused_port()
    backend, frontend = f"http://127.0.0.1:{api_port}", f"http://127.0.0.1:{web_port}"
    results = {}

    def record(identifier, status):
        results[identifier] = {"status": status}
        (out / "browser-auth.json").write_text(json.dumps(results, indent=2), encoding="utf-8")

    with environment("test", suffix="f07auth") as (directory, project):
        config = settings(directory, project)
        local = json.loads((directory / "supabase/config.jsonc").read_bytes())
        env = {key: value for key, value in os.environ.items() if not key.startswith(("OPENAI_", "STUDENT_SUPABASE_"))}
        env.update(APP_ENV="development", STUDENT_API_ORIGIN=backend, LLM_MODE="BASIC",
                   ENABLE_EXTERNAL_AI_PROCESSING="false", AUTH_PASSWORD_RECOVERY_ENABLED="true",
                   STUDENT_SUPABASE_URL=config["API_URL"], STUDENT_SUPABASE_PUBLISHABLE_KEY=config["PUBLISHABLE_KEY"],
                   STUDENT_ROADMAP_SERVICE_KEY=config["SERVICE_ROLE_KEY"],
                   NEXT_TELEMETRY_DISABLED="1")
        web_env = {key: value for key, value in env.items() if not key.startswith("STUDENT_SUPABASE_")
                   and key not in {"STUDENT_ROADMAP_SERVICE_KEY", "AI_LEDGER_SERVICE_KEY"}}
        node = ["node", "node_modules/next/dist/bin/next"]
        api = LocalApi(config)
        admin = config["SERVICE_ROLE_KEY"]
        try:
            with (
                server([sys.executable, "-m", "uvicorn", "apps.api.main:app", "--host", "127.0.0.1", "--port",
                        str(api_port), "--no-access-log"], cwd=ROOT, env=env, url=backend + "/health"),
                server([*node, "start", "--hostname", "127.0.0.1", "--port", str(web_port)],
                       cwd=web, env=web_env, url=frontend + "/health"),
                sync_playwright() as playwright,
            ):
                browser = playwright.chromium.launch(channel="msedge")
                try:
                    page = browser.new_page()
                    page.goto(frontend + "/study")
                    page.get_by_role("button", name="회원가입", exact=True).click()
                    page.get_by_label("이메일", exact=True).fill(email)
                    page.get_by_label("비밀번호", exact=True).fill(password)
                    page.get_by_label("비밀번호 확인", exact=True).fill(password)
                    with page.expect_response(lambda row: row.url.endswith("/api/v1/signup")) as signup:
                        page.get_by_role("button", name="계정 만들기").click()
                    assert signup.value.status == 201
                    record("J19-account", "PASS")
                    setup = page.get_by_role("form", name="신규 학사 프로필")
                    setup.get_by_label("입학 학년도").fill("2025")
                    with page.expect_response(lambda row: row.url.endswith("/student/profiles")
                                              and row.request.method == "POST") as profile:
                        setup.get_by_role("button", name="프로필 만들기").click()
                    assert profile.value.status == 201
                    page.evaluate("location.hash = 'study-assistant'")
                    expect(page.get_by_text("등록된 학적이 없습니다.", exact=False)).to_be_visible()
                    record("J02", "PASS")
                    page.get_by_role("button", name="로그아웃").click()
                    page.get_by_role("button", name="비밀번호 재설정", exact=True).click()
                    recovery = page.get_by_role("form", name="비밀번호 재설정")
                    recovery.get_by_label("이메일", exact=True).fill(email)
                    with page.expect_response(lambda row: row.url.endswith("/api/v1/password/reset")) as issued:
                        recovery.get_by_role("button", name="인증 코드 보내기").click()
                    assert issued.value.status == 202
                    recovery.get_by_label("이메일 인증 코드").fill(received_code(local["local_smtp"]["port"], email))
                    recovery.get_by_label("새 비밀번호", exact=True).fill(replacement)
                    recovery.get_by_label("새 비밀번호 확인", exact=True).fill(replacement)
                    with page.expect_response(lambda row: row.url.endswith("/api/v1/password/reset/confirm")) as confirm:
                        recovery.get_by_role("button", name="비밀번호 변경").click()
                    assert confirm.value.status == 200 and confirm.value.json()["data"]["password_updated"] is True
                    recovery.get_by_role("button", name="로그인으로 돌아가기").click()
                    page.get_by_label("이메일", exact=True).fill(email)
                    page.get_by_label("비밀번호", exact=True).fill(replacement)
                    page.get_by_role("button", name="로그인", exact=True).click()
                    expect(page.get_by_role("button", name="로그아웃")).to_be_visible()
                    record("J20", "PASS")
                finally:
                    browser.close()
        finally:
            for user in api.request("GET", "/auth/v1/admin/users?per_page=1000", (200,), bearer=admin)["users"]:
                if user["email"] == email:
                    api.request("DELETE", f"/auth/v1/admin/users/{user['id']}", (200, 204), bearer=admin)
                    break
