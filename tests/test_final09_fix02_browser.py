"""Verify the workspace and direct attachment upload against dedicated local services."""

import json
import os
import re
import sys
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright
from test_final09_fix_browser import review_student  # noqa: F401
from test_student_staged_upload import BUCKET, pdf_bytes, png_bytes
from test_study_browser import ROOT, server, unused_port

pytestmark = pytest.mark.skipif(os.getenv("FINAL09_FIX02_EDGE") != "1", reason="dedicated local Edge run")


def test_workspace_attachment(review_student):  # noqa: F811
    stack, credentials, _ = review_student
    out = ROOT / "artifacts/private/final09-fix-02"
    final = os.getenv("FINAL09_FIX02_BUILD") == "build-final.json"
    build = json.loads((out / ("build-final.json" if final else "build.json")).read_text(encoding="utf-8"))
    web = Path(build["web"]).resolve()
    assert build["returncode"] == 0 and web.parent == (ROOT / ".local/w").resolve()
    if final:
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
            page.screenshot(path=out / "desktop.png")
            mark("single_workspace_and_real_empty_dashboard")

            picker = assistant.get_by_label("학사자료 첨부")
            picker.set_input_files({"name": "capture.png", "mimeType": "image/png", "buffer": png_bytes(512)})
            expect(assistant.locator("canvas")).to_be_visible()
            assistant.get_by_role("button", name="capture.png 첨부 제거").click()
            expect(assistant.locator("canvas")).to_have_count(0)
            mark("image_selection_preview_and_removal")
            if final:
                assistant.evaluate("""(form, bytes) => {
                    const files = new DataTransfer();
                    files.items.add(new File([new Uint8Array(bytes)], 'pasted.png', { type: 'image/png' }));
                    form.dispatchEvent(new ClipboardEvent('paste', { bubbles: true, clipboardData: files }));
                }""", list(png_bytes(512)))
                pasted = assistant.get_by_role("button", name="pasted.png 첨부 제거")
                expect(pasted).to_be_visible()
                expect(assistant.locator("canvas")).to_be_visible()
                mark("pasted_image_preview")
                with page.expect_response(lambda row: "/imports/staged?" in row.url
                                          and row.request.method == "POST") as image_analysis:
                    assistant.get_by_role("button", name="첨부 분석", exact=True).click()
                assert image_analysis.value.ok
                assert not image_analysis.value.json()["data"]["preview"]["records"]
                expect(picker).to_be_enabled()
                mark("pasted_image_uses_staged_analysis")
            picker.set_input_files({"name": "synthetic.pdf", "mimeType": "application/pdf", "buffer": pdf_bytes(large=True)})
            question = "첨부한 수강내역으로 GPA 계산해 줘"
            assistant.get_by_label("질문", exact=True).fill(question)
            with (
                page.expect_response(lambda row: row.url.startswith(stack["API_URL"] + BUCKET)
                                     and row.request.method == "POST") as uploaded,
                page.expect_response(lambda row: "/imports/staged?" in row.url and row.request.method == "POST") as staged,
            ):
                assistant.get_by_role("button", name="첨부 분석", exact=True).click()
            assert uploaded.value.ok and staged.value.ok
            assert set(json.loads(staged.value.request.post_data)) == {"object_id"}
            assert staged.value.json()["data"]["preview"]["records"][0]["course_code"] == "SYN1001"
            expect(assistant.get_by_label("질문", exact=True)).to_have_value(question)
            expect(page.get_by_text("등록된 학적이 없습니다.", exact=False)).to_be_visible()
            expect(assistant.get_by_text("수강 기록 1개", exact=False)).to_be_visible()
            if final:
                expect(assistant.get_by_text(re.compile(r"이 파일만으로 계산한 잠정 GPA 4\b"))).to_be_visible()
                mark("draft_gpa_via_credit_engine")
            page.screenshot(path=out / "attachment.png")
            mark("large_pdf_direct_storage_preview_without_confirmation")
            assistant.get_by_role("link", name="검토 열기").click()
            review = page.get_by_role("region", name="추출 검토")
            expect(review).to_be_visible()
            with page.expect_response(lambda row: row.url.endswith("/confirm") and row.request.method == "POST") as confirmed:
                review.get_by_role("button", name="검토 내용 확정").click()
            assert confirmed.value.ok
            page.get_by_role("link", name="패널 닫기").click()
            expect(page.get_by_role("region", name="현재 학사 현황").get_by_text("취득학점", exact=True)).to_be_visible()
            mark("explicit_confirmation_refreshes_dashboard")
            page.set_viewport_size({"width": 360, "height": 800})
            assistant.get_by_role("button", name="질문하기", exact=True).scroll_into_view_if_needed()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            page.screenshot(path=out / "mobile.png")
            mark("mobile_attachment_and_composer_width")
            if final:
                page.set_viewport_size({"width": 1440, "height": 900})
                outcomes = {}
                for name, message, intent in (
                    ("roadmap", "2027년 2학기까지 졸업 로드맵 만들어 줘", "roadmap"),
                    ("timetable", "2026-2 ECO1101을 포함한 3학점 시간표 만들어 줘", "timetable"),
                    ("mileage", "2026-2 ECO1101에 마일리지 배분해 줘", "mileage_strategy"),
                ):
                    assistant.get_by_label("질문", exact=True).fill(message)
                    with page.expect_response(lambda row: row.url.endswith("/agent/chat")
                                              and row.request.method == "POST", timeout=42_000) as response:
                        assistant.get_by_role("button", name="질문하기", exact=True).click()
                    assert response.value.ok
                    reply = response.value.json()["data"]
                    assert not reply.get("llm_called")
                    expect(assistant.get_by_text(message, exact=True)).to_be_visible()
                    payload = reply.get("result")
                    has_result = reply.get("primary_intent") == intent and isinstance(payload, dict) and any(
                        payload.get(key) for key in ("alternatives", "sections", "allocation_details", "plan", "preview")
                    )
                    outcomes[name] = {"structured_result": has_result, "workflow_status": reply.get("workflow_status"),
                                      "planning_outcome": (reply.get("planning_outcome") or {}).get("plan_status")}
                    (out / "agent-outcomes.json").write_text(json.dumps(outcomes, indent=2), encoding="utf-8")
                    if has_result:
                        page.screenshot(path=out / f"{name}.png")
                        mark(f"{name}_actual_result")
        finally:
            browser.close()
