"""Opt-in end-to-end browser check with a disposable local account."""

import os
import shutil
import socket
import subprocess
import sys
from contextlib import contextmanager
from decimal import Decimal
from http.client import BadStatusLine
from pathlib import Path
from secrets import token_urlsafe
from tempfile import mkdtemp
from time import monotonic, sleep
from urllib.error import URLError
from urllib.request import urlopen
from uuid import uuid4

import pytest

from scripts.check_phase03_http import (
    PROFILES,
    UNIVERSITY,
    LocalApi,
    local_status,
    verify_permissions,
)
from scripts.local_supabase import DEV_DIR, DEV_ID, app_environment, status

ROOT = Path(__file__).resolve().parents[1]
CLI_PATH = ".venv/supabase-cli/node_modules/@supabase/cli-windows-x64/bin/supabase.exe"
ACADEMIC_CSV = (b"term,course_code,course_name,credits,grade,status\n"
                b"2026-2,ECO1003,Programming,0.5,P,completed\n"
                b"2026-2,SYN2001,Pending,3,,in_progress")


def summary_pdf():
    import pymupdf

    headers = ["이수구분", "", "", "이수기준학점(A)", "학생이수학점(B)", "수강학점(C)",
               "인정", "대체과목", "대체학점", "교차", "부족", "총잔여학점"]
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=1250, height=180)
        for col in range(13):
            x = 20 + 100 * col
            page.draw_line((x, 20), (x, 100))
        for y in (20, 60, 100):
            page.draw_line((20, y), (1220, y))
        values = ["합계", "", "합계", "126", "0.5", "3", "", "", "", "", "", "122.5"]
        for row, cells in enumerate((headers, values)):
            for col, cell in enumerate(cells):
                if cell:
                    page.insert_text((24 + col * 100, 46 + row * 40), cell, fontsize=9, fontname="korea")
        return pdf.tobytes()


def unused_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def isolated_web():
    source = ROOT / "apps/web"
    workspace = ROOT / ".local" / "w"
    workspace.mkdir(parents=True, exist_ok=True)
    # Some Next.js dependency paths exceed Windows' path limit under nested pytest temp names.
    target = Path(mkdtemp(dir=workspace))
    for name in ("app", "public"):
        if (source / name).is_dir():
            shutil.copytree(source / name, target / name)
    for name in ("next.config.ts", "package.json", "package-lock.json", "postcss.config.mjs", "tsconfig.json"):
        shutil.copy2(source / name, target / name)
    # Turbopack resolves packages inside the build root. Files stay read-only in this copy.
    shutil.copytree(source / "node_modules", target / "node_modules", copy_function=link_or_copy,
                    ignore=shutil.ignore_patterns(".cache"))
    return target


def link_or_copy(source, target):
    try:
        os.link(source, target)
    except OSError:
        shutil.copy2(source, target)
    return target


def build_browser_web(command, *, directory, environment):
    started = monotonic()
    try:
        subprocess.run([*command, "build"], cwd=directory, env=environment, check=True, timeout=300)
    finally:
        print(f"Production build elapsed: {monotonic() - started:.1f}s", flush=True)


@contextmanager
def isolated_page(browser):
    context = browser.new_context()
    context.set_default_timeout(15_000)
    context.set_default_navigation_timeout(20_000)
    try:
        yield context.new_page()
    finally:
        context.close()


@contextmanager
def server(args, *, cwd, url, env):
    with subprocess.Popen(args, cwd=cwd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
        try:
            deadline = monotonic() + 45
            while monotonic() < deadline and process.poll() is None:
                try:
                    with urlopen(url, timeout=1) as result:
                        if result.status == 200:
                            break
                except (URLError, TimeoutError, ConnectionResetError, BadStatusLine):
                    sleep(0.3)
            else:
                pytest.fail(f"Local server readiness failed for {url}")
            yield process
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def test_server_readiness_waits_for_valid_http_after_a_malformed_status(monkeypatch):
    from unittest.mock import MagicMock

    process = MagicMock()
    process.__enter__.return_value = process
    process.poll.return_value = None
    healthy = MagicMock()
    healthy.__enter__.return_value.status = 200
    probe = MagicMock(side_effect=[BadStatusLine("GET /health HTTP/1.1"), healthy])
    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: process)
    monkeypatch.setitem(server.__wrapped__.__globals__, "urlopen", probe)
    monkeypatch.setitem(server.__wrapped__.__globals__, "sleep", lambda _delay: None)
    with server(["local-server"], cwd=None, url="http://127.0.0.1/health", env={}):
        assert probe.call_count == 2


@pytest.mark.skipif(
    os.getenv("STUDENT_TEST_STACK") != "1" or not os.getenv("STUDENT_TEST_BROWSER"),
    reason="isolated local stack and browser only",
)
def test_study_dashboard_upload_review_credit_and_audit():
    settings = local_status(ROOT / CLI_PATH, ROOT / ".venv/phase03-stack")
    api_env = {**os.environ, "STUDENT_SUPABASE_URL": settings["API_URL"],
               "STUDENT_SUPABASE_PUBLISHABLE_KEY": settings["PUBLISHABLE_KEY"]}
    exercise_study(settings, UNIVERSITY, f"http://127.0.0.1:{unused_port()}", api_env,
                   os.environ["STUDENT_TEST_BROWSER"])


@pytest.mark.skipif(not os.getenv("STUDENT_DEV_BROWSER"), reason="explicit development E2E only")
def test_study_development_connection_and_browser():
    settings = status(DEV_DIR, DEV_ID)
    api_env = app_environment()
    if (api_env.get("STUDENT_SUPABASE_URL") != settings["API_URL"]
            or api_env.get("STUDENT_SUPABASE_PUBLISHABLE_KEY") != settings["PUBLISHABLE_KEY"]):
        pytest.fail(".env does not match the verified local development stack")
    api = LocalApi(settings)
    (university,) = api.request("GET", "/rest/v1/universities?code=eq.YONSEI&select=id", (200,))
    verify_permissions(api, settings["SERVICE_ROLE_KEY"], university=university["id"], verify_catalog_fixture=False)
    # Test the current checkout against development data without touching an existing API server.
    exercise_study(settings, university["id"], f"http://127.0.0.1:{unused_port()}", api_env,
                   os.environ["STUDENT_DEV_BROWSER"], graded=True)


def exercise_study(settings, university, backend_url, api_env, browser_channel, *, graded=False):
    from urllib.parse import urlsplit

    from playwright.sync_api import expect, sync_playwright

    backend = urlsplit(backend_url).port
    api = LocalApi(settings)
    admin = settings["SERVICE_ROLE_KEY"]
    credentials = {"email": f"browser-{uuid4().hex}@example.com", "password": token_urlsafe(24)}
    account = api.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin,
                          data={**credentials, "email_confirm": True})
    try:
        token = api.request("POST", "/auth/v1/token?grant_type=password", (200,),
                            data=credentials)["access_token"]
        api.request("POST", PROFILES, (201,), bearer=token, data={
            "user_id": account["id"], "university_id": university, "admission_year": 2025, "major_type": "single",
        })
        frontend = unused_port()
        if backend == frontend:
            frontend = unused_port()
        frontend_url = f"http://127.0.0.1:{frontend}"
        web_env = {**os.environ, "STUDENT_API_ORIGIN": backend_url, "NEXT_TELEMETRY_DISABLED": "1"}
        web_root = isolated_web()
        node = ["node", "node_modules/next/dist/bin/next"]
        build_browser_web(node, directory=web_root, environment=web_env)
        with (
            server([sys.executable, "-m", "uvicorn", "apps.api.main:app", "--port", str(backend)],
                   cwd=ROOT, url=f"{backend_url}/health", env=api_env),
            server([*node, "start", "--hostname", "127.0.0.1",
                    "--port", str(frontend)], cwd=web_root, url=f"{frontend_url}/health", env=web_env),
            sync_playwright() as playwright,
        ):
            browser = playwright.chromium.launch(channel=browser_channel)
            try:
                page = browser.new_page()
                assert page.goto(f"{frontend_url}/study").status == 200
                page.get_by_label("이메일").fill(credentials["email"])
                page.get_by_label("비밀번호").fill(credentials["password"])
                page.get_by_role("button", name="로그인", exact=True).click()
                csv_upload = {
                    "name": "synthetic.csv", "mimeType": "text/csv",
                    "buffer": ACADEMIC_CSV.replace(b",P,completed", b",A0,completed") if graded else ACADEMIC_CSV,
                }
                page.get_by_label("파일", exact=True).set_input_files(csv_upload)
                page.get_by_role("button", name="검토본 만들기").click()
                expect(page.get_by_label("과목명", exact=True).first).to_have_value("Programming")
                page.get_by_label("과목명", exact=True).first.fill("Reviewed synthetic")
                page.get_by_role("button", name="검토 내용 확정").click()
                expect(page.get_by_text("학사 기록을 확정했습니다.", exact=True)).to_be_visible()
                page.get_by_label("서울 경제학부 졸업 유형").select_option("regular_single")
                page.get_by_role("button", name="확정 기록으로 계산").click()
                expect(page.get_by_text("취득 0.5", exact=False).first).to_be_visible()
                expect(page.get_by_text("부족 · a13-regular_single-2025-2026-adopted")).to_be_visible()
                if graded:
                    credits = page.get_by_role("region", name="학점 계산", exact=True)
                    term_gpa = credits.get_by_label("2026-2 GPA", exact=True)
                    expect(term_gpa).to_be_visible()
                    assert Decimal(term_gpa.get_attribute("value")) == 4
                    assert Decimal(credits.get_by_label("2026-2 누적 취득학점", exact=True).get_attribute("value")) == Decimal("0.5")
                page.get_by_role("button", name="비교 행 추가").click()
                page.get_by_label("요건").select_option("total")
                page.get_by_label("포탈 값").fill("0.5")
                page.get_by_role("button", name="포탈 수치와 비교").click()
                expect(page.get_by_text("total · 일치", exact=False)).to_be_visible()
                page.get_by_label("서울 경제학부 졸업 유형").select_option("minor")
                page.get_by_role("button", name="확정 기록으로 계산").click()
                expect(page.get_by_text("부족 · a13-minor-2023-2025-adopted-v2")).to_be_visible()
                page.get_by_role("button", name="비교 행 추가").click()
                page.get_by_label("요건").select_option("major")
                page.get_by_label("포탈 값").fill("0")
                page.get_by_role("button", name="포탈 수치와 비교").click()
                expect(page.get_by_text("major · 일치", exact=False)).not_to_contain_text("확인 필요")
                page.get_by_label("질문", exact=True).fill("내 확정 학점과 GPA 알려줘")
                page.get_by_role("button", name="질문하기").click()
                gpa = "4.0" if graded else "산입 없음"
                expect(page.get_by_text(f"취득 0.5학점 · GPA {gpa}")).to_be_visible()

                page.get_by_label("파일", exact=True).set_input_files({
                    "name": "synthetic-summary.pdf", "mimeType": "application/pdf", "buffer": summary_pdf(),
                })
                with page.expect_response(
                    lambda result: "/v1/imports?" in result.url and result.request.method == "POST", timeout=20000
                ) as summary_upload:
                    page.get_by_role("button", name="검토본 만들기").click()
                assert summary_upload.value.status in {200, 201}
                expect(page.get_by_text("포탈 원본의 학점취득현황")).to_be_visible()
                page.get_by_label("서울 경제학부 졸업 유형").select_option("regular_single")
                page.get_by_role("button", name="확정 기록으로 계산").click()
                comparison = page.get_by_role("region", name="업로드한 포탈 자료 대조")
                expect(comparison.get_by_text("수강중 · 일치", exact=False)).to_be_visible()
                cumulative = page.get_by_label("2026-2 누적 취득학점", exact=True)
                expect(cumulative).to_be_visible()
                assert Decimal(cumulative.get_attribute("value")) == Decimal("0.5")
                page.get_by_label("과목별 학점 산입 근거 보기").check()
                page.get_by_role("button", name="확정 기록으로 계산").click()
                page.get_by_text("과목별 학점 산입 근거", exact=True).click()
                expect(page.get_by_text("ECO1003 Reviewed synthetic", exact=False)).to_be_visible()
                page.get_by_label("수강중 과목을 졸업 예상에 포함").uncheck()
                page.get_by_role("button", name="확정 기록으로 계산").click()
                expect(comparison.get_by_text("수강중 · 확인 필요", exact=False)).to_be_visible()
                page.get_by_label("파일", exact=True).set_input_files(csv_upload)
                page.get_by_role("button", name="검토본 만들기").click()
                expect(page.get_by_text("이미 확정한 파일입니다.", exact=True)).to_be_visible()
                page.once("dialog", lambda dialog: dialog.accept())
                page.get_by_role("button", name="업로드 기록 삭제").click()
                expect(page.get_by_text("삭제했습니다.", exact=True)).to_be_visible()
                page.get_by_label("파일", exact=True).set_input_files(csv_upload)
                page.get_by_role("button", name="검토본 만들기").click()
                expect(page.get_by_label("과목명", exact=True).first).to_have_value("Programming")
            finally:
                browser.close()
    finally:
        api.request("DELETE", f"/auth/v1/admin/users/{account['id']}", (200,), bearer=admin)
