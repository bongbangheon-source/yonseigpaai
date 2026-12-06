"""Verify the workspace and direct attachment upload against dedicated local services."""

import json
import os
import re
import sys
from pathlib import Path

import pymupdf
import pytest
from playwright.sync_api import expect, sync_playwright
from test_final09_fix_browser import review_student  # noqa: F401
from test_student_staged_upload import pdf_bytes
from test_study_browser import ROOT, server, summary_pdf, unused_port

pytestmark = pytest.mark.skipif(os.getenv("FINAL09_FIX03_EDGE") != "1", reason="dedicated local Edge run")


def test_workspace_attachment(review_student):  # noqa: F811
    stack, credentials, _ = review_student
    out = ROOT / "artifacts/private/final09-fix-03"
    build = json.loads((out / "build.json").read_text(encoding="utf-8"))
    web = Path(build["web"]).resolve()
    assert build["returncode"] == 0 and web.parent == (ROOT / ".local/w").resolve()
    out = out / "final"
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
    checked = []

    def mark(check):
        checked.append(check)
        (out / "edge-evidence.json").write_text(json.dumps(checked, indent=2), encoding="utf-8")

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
            page.set_default_timeout(15_000)
            page.goto(origin + "/study", wait_until="domcontentloaded")
            page.get_by_label("이메일", exact=True).fill(credentials["email"])
            page.get_by_label("비밀번호", exact=True).fill(credentials["password"])
            page.get_by_role("button", name="로그인", exact=True).click()
            assistant = page.get_by_role("form", name="학사 도우미")
            expect(assistant).to_be_visible()
            expect(page.get_by_role("navigation", name="학사관리 메뉴")).to_have_count(0)
            expect(page.get_by_role("region", name="졸업 요건 요약")).to_be_visible()
            expect(page.get_by_text("등록된 학적이 없습니다.", exact=False)).to_be_visible()
            plans_only = os.getenv("FINAL09_FIX03_PLANS_ONLY") == "1"
            prompt = assistant.get_by_label("질문", exact=True)
            if not plans_only:
                page.screenshot(path=out / "desktop.png")
                mark("single_workspace_and_real_empty_dashboard")


                picker = assistant.get_by_label("학사자료 첨부")
                prompt = assistant.get_by_label("질문", exact=True)
                with pymupdf.open(stream=pdf_bytes(), filetype="pdf") as document:
                    capture = document[0].get_pixmap(matrix=pymupdf.Matrix(2, 2)).tobytes("png")
                picker.set_input_files({"name": "transcript.png", "mimeType": "image/png", "buffer": capture})
                with page.expect_response(lambda row: "/imports/staged?" in row.url and row.request.method == "POST") as image:
                    assistant.get_by_role("button", name="첨부 분석", exact=True).click()
                assert image.value.ok
                image_preview = image.value.json()["data"]["preview"]
                assert not image_preview["records"]
                assert any(issue["code"] == "image_manual_review" for issue in image_preview["issues"])
                expect(picker).to_be_enabled()
                mark("populated_image_stays_manual_review")
                picker.set_input_files({"name": "transcript.pdf", "mimeType": "application/pdf", "buffer": pdf_bytes()})
                prompt.fill("첨부한 수강내역으로 GPA 계산해 줘")
                with page.expect_response(lambda row: row.url.endswith("/credits/calculate")
                                          and row.request.method == "POST") as gpa:
                    assistant.get_by_role("button", name="첨부 분석", exact=True).click()
                assert gpa.value.ok
                expect(prompt).to_have_value("")
                evidence = assistant.get_by_role("region", name="첨부 기반 상담")
                expect(evidence.get_by_text(re.compile(r"잠정 GPA 4\b"))).to_be_visible()
                expect(page.get_by_text("등록된 학적이 없습니다.", exact=False)).to_be_visible()
                mark("attached_question_executes_and_remains_unconfirmed")
                picker.set_input_files({"name": "summary.pdf", "mimeType": "application/pdf", "buffer": summary_pdf()})
                with page.expect_response(lambda row: "/imports/staged?" in row.url and row.request.method == "POST") as staged:
                    assistant.get_by_role("button", name="첨부 분석", exact=True).click()
                assert staged.value.ok and staged.value.json()["data"]["preview"]["portal_audit_rows"]
                assistant.get_by_label("첨부 졸업 진단 유형").select_option("regular_single")
                prompt.fill("방금 첨부한 두 자료를 대조해 줘")
                with page.expect_response(lambda row: row.url.endswith("/graduation/audit")
                                          and row.request.method == "POST") as audit:
                    assistant.get_by_role("button", name="질문하기", exact=True).click()
                assert audit.value.ok and audit.value.json()["data"]["printout_comparison"]["rows"]
                expect(evidence.get_by_text("학점취득현황 대조", exact=True)).to_be_visible()
                mark("two_attachment_followup_audit_and_comparison")
                page.screenshot(path=out / "attachment.png")
                page.set_viewport_size({"width": 360, "height": 800})
                assistant.get_by_role("button", name="질문하기", exact=True).scroll_into_view_if_needed()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                page.screenshot(path=out / "mobile.png")
                mark("mobile_composer_without_horizontal_overflow")
                page.set_viewport_size({"width": 1440, "height": 900})
                assistant.get_by_role("button", name="첨부 상담 지우기").click()
            outcomes: dict[str, object] = {}
            if plans_only and (out / "agent-outcomes.json").is_file():
                outcomes.update(json.loads((out / "agent-outcomes.json").read_bytes()))
            for name, message in (
                ("roadmap", "2026-2 15학점 로드맵 2027-2 졸업 목표"),
                ("timetable", "2026-2 신촌 경제학부 12학점 시간표 만들어 줘. ECO1101 필수."),
                ("mileage", "2026-2 신촌 경제학부 일반 재학생 2학년 마일리지 배분, ECO1101 필수"),
            ):
                if plans_only and name == "roadmap":
                    continue
                reset = assistant.get_by_role("button", name="새 대화", exact=True)
                if reset.count():
                    reset.click()
                    expect(reset).to_have_count(0)
                prompt.fill(message)
                with page.expect_response(lambda row: row.url.endswith("/agent/chat")
                                          and row.request.method == "POST", timeout=40_000) as response:
                    assistant.get_by_role("button", name="질문하기", exact=True).click()
                assert response.value.ok
                reply = response.value.json()["data"]
                assert not reply.get("llm_called")
                expect(assistant.get_by_text(message, exact=True)).to_be_visible()
                result = reply.get("result") or {}
                if name == "roadmap":
                    generated = bool(result.get("terms") or result.get("alternatives") or
                                     (result.get("preview") or {}).get("alternatives"))
                elif name == "timetable":
                    generated = bool(result.get("sections"))
                else:
                    generated = bool(result.get("allocation_details"))
                outcomes[name] = {"structured_result": generated, "workflow_status": reply.get("workflow_status"),
                                  "planning_outcome": reply.get("planning_outcome")}
                (out / "agent-outcomes.json").write_text(json.dumps(outcomes, indent=2), encoding="utf-8")
                if generated:
                    page.screenshot(path=out / f"{name}.png")
        finally:
            browser.close()
