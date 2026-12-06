import os
import subprocess
import sys

import pytest
from test_study_browser import server, unused_port

from scripts.local_supabase import DEV_DIR, DEV_ID, ROOT, app_environment, status


@pytest.mark.skipif(not os.getenv("CATALOGUE_BROWSER"), reason="requires the populated loopback development catalogue")
def test_actual_catalogue_browser():
    from playwright.sync_api import expect, sync_playwright

    settings = status(DEV_DIR, DEV_ID)
    api_env = app_environment()
    assert api_env["STUDENT_SUPABASE_URL"] == settings["API_URL"]
    assert api_env["STUDENT_SUPABASE_PUBLISHABLE_KEY"] == settings["PUBLISHABLE_KEY"]
    frontend, backend = unused_port(), unused_port()
    while frontend == backend:
        backend = unused_port()
    web_root = ROOT / "apps/web"
    origin = f"http://127.0.0.1:{frontend}"
    api_origin = f"http://127.0.0.1:{backend}"
    web_env = {**os.environ, "STUDENT_API_ORIGIN": api_origin, "NEXT_TELEMETRY_DISABLED": "1"}
    next_app = ["node", "node_modules/next/dist/bin/next"]
    subprocess.run([*next_app, "build"], cwd=web_root, env=web_env, check=True, timeout=300)
    with (
        server([sys.executable, "-m", "uvicorn", "apps.api.main:app", "--host", "127.0.0.1", "--port", str(backend)],
               cwd=ROOT, url=f"{api_origin}/health", env=api_env),
        server([*next_app, "start", "--hostname", "127.0.0.1", "--port", str(frontend)],
               cwd=web_root, url=f"{origin}/health", env=web_env),
        sync_playwright() as playwright,
    ):
        browser = playwright.chromium.launch(channel=os.environ["CATALOGUE_BROWSER"], headless=True)
        try:
            page = browser.new_page()
            page.goto(f"{origin}/catalogue")
            expect(page.get_by_text("최신 확보 학기 2026-2", exact=False)).to_be_visible()
            page.get_by_label("학기").select_option("2026-2")
            page.get_by_label("과목명 또는 학정번호").fill("ECO1003")
            page.get_by_role("button", name="검색").click()
            division = page.get_by_role("row").filter(has_text="ECO1003").first
            expect(division).to_be_visible()
            expect(division).to_contain_text("2026-2")
            cells = division.get_by_role("cell")
            campus = "sinchon" if "신촌" in cells.nth(0).inner_text() else "international"
            instructor = cells.nth(1).inner_text()
            assert instructor != "미확인"

            page.get_by_label("캠퍼스").select_option(campus)
            page.get_by_label("교수명").fill(instructor)
            page.get_by_role("button", name="검색").click()
            expect(division).to_contain_text(instructor)
            expect(cells.nth(2)).not_to_be_empty()
            expect(cells.nth(4)).to_contain_text("보유")
            expect(cells.nth(4)).to_contain_text("과거 공식 정원 108명")

            page.get_by_label("학기").select_option("2024-1")
            page.get_by_label("과목명 또는 학정번호").fill("ECO2102")
            page.get_by_label("캠퍼스").select_option("sinchon")
            page.get_by_label("교수명").fill("")
            page.get_by_role("button", name="검색").click()
            closed = page.get_by_role("row").filter(has_text="ECO2102-01-00")
            expect(closed).to_have_count(0)
            page.get_by_label("폐강 이력 포함").check()
            page.get_by_role("button", name="검색").click()
            expect(closed).to_contain_text("폐강")

            page.goto(f"{origin}/catalogue/ECO1101")
            known = page.get_by_role("listitem").filter(has_text="2025-2 · 신촌 · 01-00")
            known.get_by_role("button", name="정원과 증원 근거").click()
            expect(known.get_by_text("공식 수강정원")).to_be_visible()
            expect(known).to_contain_text("100명")
            expect(known).to_contain_text("116명")
            expect(known).to_contain_text("증원 이력 미확인")

            with page.expect_response(lambda reply: reply.url.endswith("/api/v1/catalog/courses/ECO1101/mileage")) as fetched:
                page.get_by_role("button", name="공식 마일리지 이력 보기").click()
            assert fetched.value.status == 200
            mileage = page.get_by_role("region", name="과거 마일리지 경쟁")
            mileage.get_by_role("combobox", name="학기", exact=True).select_option("2025-2")
            mileage.get_by_role("combobox", name="분반", exact=True).select_option(label="신촌 ECO1101-01-00")
            expect(mileage).to_contain_text("1.16배")
            expect(mileage).to_contain_text("평균 11.81점")
            cutoff = mileage.locator("dt").filter(has_text="실제 선발 하한").locator("xpath=following-sibling::dd[1]")
            expect(cutoff).to_have_text("미확인")
        finally:
            browser.close()
