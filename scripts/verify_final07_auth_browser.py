"""Verify signup, session restoration, logout and recovery through the real app."""

import argparse
import json
import os
import socket
import sys
from decimal import Decimal
from filecmp import cmp
from pathlib import Path
from secrets import token_urlsafe
from urllib.parse import urlsplit
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from scripts.check_phase03_http import LocalApi, verify_client_bundle
from scripts.final065_supabase import environment, settings
from scripts.local_supabase import ROOT
from scripts.verify_final07_auth import received_code


def existing_web_build(path):
    web = path.resolve(strict=True)
    if web.parent != (ROOT / ".local" / "w").resolve() or not (web / ".next" / "BUILD_ID").is_file():
        raise ValueError("Only a completed isolated web build can be reused")
    source = ROOT / "apps" / "web"
    for name in ("app", "public"):
        expected = {file.relative_to(source) for file in (source / name).rglob("*") if file.is_file()}
        actual = {file.relative_to(web) for file in (web / name).rglob("*") if file.is_file()}
        if expected != actual or any(not cmp(source / file, web / file, shallow=False) for file in expected):
            raise ValueError("The isolated web build differs from the current frontend source")
    for name in ("next.config.ts", "package.json", "package-lock.json", "postcss.config.mjs", "tsconfig.json"):
        if not cmp(source / name, web / name, shallow=False):
            raise ValueError("The isolated web build uses different frontend configuration")
    rewrite = json.loads((web / ".next" / "routes-manifest.json").read_bytes())["rewrites"]
    groups = [rewrite] if isinstance(rewrite, list) else rewrite.values()
    origins = {urlsplit(row["destination"]) for group in groups for row in group
               if row["source"].startswith("/api/")}
    ports = {origin.port for origin in origins if origin.scheme == "http" and origin.hostname == "127.0.0.1"}
    if len(ports) != 1 or not origins or any(origin.port not in ports or origin.hostname != "127.0.0.1"
                                             or origin.scheme != "http" for origin in origins):
        raise ValueError("The isolated web build must target a single loopback API port")
    backend, = ports
    if backend is None or backend < 1024:
        raise ValueError("The isolated web build has no eligible API port")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", backend))
    return web, backend


def verify(config, inbox_port, *, records=False, dashboard=False, graduation=False, assistant=False, screenshots=None,
           recovery=False, journeys=None, built_web=None):
    sys.path.insert(0, str(ROOT / "tests"))
    from test_study_browser import build_browser_web, isolated_web, server, unused_port

    api = LocalApi(config)
    if records:
        admin = config["SERVICE_ROLE_KEY"]
        university, = api.request("GET", "/rest/v1/universities?code=eq.YONSEI&select=id", (200,), bearer=admin)
        term_path = f"/rest/v1/terms?university_id=eq.{university['id']}&year=eq.2026&semester_code=eq.1&select=id"
        if not api.request("GET", term_path, (200,), bearer=admin):
            api.request("POST", "/rest/v1/terms", (201,), bearer=admin,
                        data={"university_id": university["id"], "year": 2026, "semester_code": "1", "status": "planned"})
    email = f"final07-edge-{uuid4().hex}@example.invalid"
    password = token_urlsafe(24)
    replacement = token_urlsafe(24)
    web, backend = existing_web_build(built_web) if built_web else (isolated_web(), unused_port())
    frontend = unused_port()
    while backend == frontend:
        frontend = unused_port()
    origin = f"http://127.0.0.1:{frontend}"
    api_origin = f"http://127.0.0.1:{backend}"
    web_env = {
        key: value for key, value in os.environ.items()
        if not key.startswith(("OPENAI_", "STUDENT_SUPABASE_"))
        and key not in {"AI_LEDGER_SERVICE_KEY", "STUDENT_ROADMAP_SERVICE_KEY", "APP_ENV"}
    }
    web_env.update(STUDENT_API_ORIGIN=api_origin, NEXT_TELEMETRY_DISABLED="1")
    api_env = web_env | {
        "STUDENT_SUPABASE_URL": config["API_URL"],
        "STUDENT_SUPABASE_PUBLISHABLE_KEY": config["PUBLISHABLE_KEY"],
        "LLM_MODE": "BASIC",
        "ENABLE_EXTERNAL_AI_PROCESSING": "false",
        "AUTH_PASSWORD_RECOVERY_ENABLED": "true",
    }
    if journeys:
        api_env["STUDENT_ROADMAP_SERVICE_KEY"] = config["SERVICE_ROLE_KEY"]
    node = ["node", "node_modules/next/dist/bin/next"]
    if built_web is None:
        build_browser_web(node, directory=web, environment=web_env)
    verify_client_bundle(config, web=web)
    checks = []
    responsive = []
    recovered = []
    try:
        with (
            server([sys.executable, "-m", "uvicorn", "apps.api.main:app", "--host", "127.0.0.1",
                    "--port", str(backend)], cwd=ROOT, url=api_origin + "/health", env=api_env),
            server([*node, "start", "--hostname", "127.0.0.1", "--port", str(frontend)],
                   cwd=web, url=origin + "/health", env=web_env),
            sync_playwright() as engine,
        ):
            browser = engine.chromium.launch(channel="msedge")
            context = browser.new_context(viewport={"width": 390, "height": 844})
            try:
                page = context.new_page()
                page.goto(origin + "/study")
                if journeys:
                    page.get_by_label("이메일", exact=True).fill(email)
                    page.get_by_label("비밀번호", exact=True).fill(password)
                    with page.expect_response(lambda row: row.url.endswith("/api/v1/session") and row.request.method == "POST") as invalid:
                        page.get_by_role("button", name="로그인", exact=True).click()
                    assert invalid.value.status == 400 and invalid.value.json().get("code") == "invalid_credentials"
                    expect(page.get_by_role("alert").filter(has_text="로그인할 수 없습니다.")).to_be_visible()
                    journeys.mark("auth", "incorrect_password_does_not_start_session")
                page.get_by_role("button", name="회원가입", exact=True).click()
                page.get_by_label("이메일", exact=True).fill(email)
                page.get_by_label("비밀번호", exact=True).fill(password)
                page.get_by_label("비밀번호 확인", exact=True).fill(password)
                with page.expect_response(lambda row: row.url.endswith("/api/v1/signup")) as signup:
                    page.get_by_role("button", name="계정 만들기").click()
                assert signup.value.status == 201
                cookies = [cookie for cookie in context.cookies() if cookie["name"] == "planner_refresh"]
                assert len(cookies) == 1 and cookies[0]["httpOnly"] and cookies[0]["sameSite"] == "Strict"
                assert document_is_clean(page)
                if journeys:
                    journeys.mark("auth", "new_account_signup_creates_scoped_session")
                setup = page.get_by_role("form", name="신규 학사 프로필")
                setup.get_by_label("입학 학년도").fill("2025")
                with page.expect_response(lambda row: row.url.endswith("/student/profiles") and row.request.method == "POST") as onboarded:
                    setup.get_by_role("button", name="프로필 만들기").click()
                assert onboarded.value.status == 201
                expect(page.get_by_role("region", name="학사자료 업로드")).to_be_visible()
                checks.append("signup_and_onboarding")
                if journeys:
                    journeys.mark("auth", "onboarding_creates_the_selected_2025_profile")

                with page.expect_response(lambda row: row.url.endswith("/api/v1/session/refresh")) as refresh:
                    page.reload()
                assert refresh.value.status == 200
                expect(page.get_by_role("region", name="학사자료 업로드")).to_be_visible()
                checks.append("session_restored_on_reload")
                if journeys:
                    journeys.mark("auth", "reloading_restores_owned_session_with_cookie")

                with page.expect_response(lambda row: row.url.endswith("/api/v1/session")
                                          and row.request.method == "DELETE") as signout:
                    page.get_by_role("button", name="로그아웃").click()
                assert signout.value.status == 200
                assert not any(cookie["name"] == "planner_refresh" for cookie in context.cookies())
                checks.append("logout_clears_refresh")
                if journeys:
                    journeys.mark("auth", "logout_removes_browser_refresh_cookie")

                page.get_by_role("button", name="비밀번호 재설정", exact=True).click()
                recovery = page.get_by_role("form", name="비밀번호 재설정")
                recovery.get_by_label("이메일", exact=True).fill(email)
                with page.expect_response(
                    lambda response: response.url.endswith("/api/v1/password/reset") and response.request.method == "POST"
                ) as issued:
                    recovery.get_by_role("button", name="인증 코드 보내기").click()
                assert issued.value.status == 202, issued.value.status
                recovery.get_by_label("이메일 인증 코드").wait_for(state="visible")
                recovery.get_by_label("이메일 인증 코드").fill(received_code(inbox_port, email))
                recovery.get_by_label("새 비밀번호", exact=True).fill(replacement)
                recovery.get_by_label("새 비밀번호 확인", exact=True).fill(replacement)
                with page.expect_response(
                    lambda response: response.url.endswith("/api/v1/password/reset/confirm") and response.request.method == "POST"
                ) as changed:
                    recovery.get_by_role("button", name="비밀번호 변경").click()
                assert changed.value.status == 200, changed.value.status
                assert changed.value.json()["data"]["password_updated"] is True
                page.wait_for_function(
                    "() => document.getElementById('password-recovery-message')?.textContent.includes('비밀번호를 바꿨습니다.')"
                )
                recovery.get_by_role("button", name="로그인으로 돌아가기").click()
                page.get_by_label("이메일", exact=True).fill(email)
                page.get_by_label("비밀번호", exact=True).fill(replacement)
                page.get_by_role("button", name="로그인", exact=True).click()
                expect(page.get_by_role("button", name="로그아웃")).to_be_visible()
                checks.append("mail_code_and_relogin")
                if journeys:
                    from scripts.verify_final07_journeys import empty_dashboard

                    journeys.mark("auth", "local_recovery_code_allows_new_password_sign_in")
                    empty_dashboard(page, journeys)
                if records:
                    recovered = check_record_history(page, dashboard=dashboard, graduation=graduation, assistant=assistant,
                                                     recovery=recovery, journeys=journeys)
                    checks.append("record_history_and_deletion_after_reload")
                if dashboard:
                    checks.extend(["dashboard_matches_engine", "gpa_history_matches_engine"])
                if graduation:
                    checks.extend(["graduation_matches_a13_audit", "graduation_reports_missing_records"])
                if assistant:
                    checks.extend(["assistant_reads_owned_enrollment", "assistant_reports_empty_term"])
                if screenshots:
                    from scripts.verify_final07_responsive import check_responsive

                    responsive = check_responsive(page, browser, screenshots, (email, replacement))
            finally:
                context.close()
                browser.close()
    finally:
        administrator = config["SERVICE_ROLE_KEY"]
        rows = api.request("GET", "/auth/v1/admin/users?per_page=1000", (200,), bearer=administrator)["users"]
        for row in rows:
            if row["email"] == email:
                api.request("DELETE", f"/auth/v1/admin/users/{row['id']}", (200, 204), bearer=administrator)
    return {"synthetic": True, "channel": "msedge", "viewport": [390, 844], "passed": len(checks), "checks": checks,
            "responsive": responsive, "recovery": recovered}


def document_is_clean(page):
    return not page.evaluate("document.cookie.includes('planner_refresh=')") and "access_token" not in page.url


def check_record_history(page, *, dashboard=False, graduation=False, assistant=False, recovery=False, journeys=None):
    page.evaluate("location.hash='study-records'")
    upload = page.get_by_role("region", name="학사자료 업로드")
    upload.get_by_label("파일").set_input_files({
        "name": "synthetic.csv", "mimeType": "text/csv",
        "buffer": (b"term,course_code,course_name,credits,grade,status\n"
                   b"2026-1,ECO1103,Synthetic course,3,A0,completed"),
    })
    with page.expect_response(lambda row: "/api/v1/imports?" in row.url and row.request.method == "POST") as reviewed:
        upload.get_by_role("button", name="검토본 만들기").click()
    assert reviewed.value.status == 200
    if journeys:
        course, = reviewed.value.json()["data"]["preview"]["records"]
        assert course["course_code"] == "ECO1103" and course["grade"] == "A0"
        journeys.mark("import", "csv_preview_matches_input_academic_fields")
    with page.expect_response(lambda row: row.url.endswith("/confirm")) as confirmation:
        page.get_by_role("button", name="검토 내용 확정").click()
    assert confirmation.value.status == 200, (confirmation.value.status, confirmation.value.json().get("code"))
    expect(page.get_by_text("학사 기록을 확정했습니다.")).to_be_visible()
    if journeys:
        journeys.mark("import", "reviewed_csv_is_explicitly_confirmed")
    page.reload()
    history = page.get_by_role("region", name="학사자료 등록 이력")
    expect(history.get_by_text("CSV · 확정", exact=False)).to_be_visible()
    if dashboard or journeys:
        check_dashboard(page, journeys=journeys)
    if graduation:
        check_graduation(page)
    recovered = []
    if recovery or journeys:
        from scripts.verify_final07_browser_recovery import check_browser_recovery

        recovered = check_browser_recovery(page)
    if assistant:
        check_assistant(page)
    if journeys:
        from scripts.verify_final07_journeys import (
            assistant_journeys,
            audit_journeys,
            extra_gpa,
            more_import_journeys,
            persistence_journeys,
            registration_journeys,
            roadmap_journeys,
        )

        for name in recovered:
            journeys.mark("recovery", name)
        extra_gpa(page, journeys)
        audit_journeys(page, journeys)
        more_import_journeys(page, journeys)
        active = persistence_journeys(page, journeys, roadmap_journeys(page, journeys))
        assistant_journeys(page, journeys, active)
        registration_journeys(page, journeys)
    if dashboard or graduation or assistant or recovery or journeys:
        page.evaluate("location.hash='study-records'")
    page.once("dialog", lambda dialog: dialog.accept())
    with page.expect_response(lambda row: "/api/v1/imports/" in row.url and row.request.method == "DELETE") as removed:
        row = history.get_by_role("listitem").filter(has_text="CSV · 확정") if journeys else history
        row.get_by_role("button", name="이 기록 삭제").click()
    assert removed.value.status == 200
    if journeys:
        expect(history.get_by_text("CSV · 확정", exact=False)).to_have_count(0)
        journeys.mark("import", "confirmed_import_deletion_removes_owned_record")
    else:
        expect(history.get_by_text("이 페이지에 등록 이력이 없습니다.")).to_be_visible()
    if graduation or journeys:
        check_graduation(page, empty=True)
    if journeys:
        journeys.mark("audit", "degree_summary_requires_records_after_confirmed_deletion")
    return recovered


def check_dashboard(page, *, journeys=None):
    with page.expect_response(lambda row: row.url.endswith("/roadmaps/current?dashboard=true")) as overview:
        page.evaluate("location.hash='study-overview'")
    assert overview.value.status == 200, overview.value.json().get("code")
    data = overview.value.json()["data"]
    assert data["record_count"] == 1, data["record_count"]
    assert Decimal(data["credits"]["earned"]) == 3, data["credits"]["earned"]
    panel = page.get_by_role("region", name="현재 학사 현황")
    earned = panel.locator("dl > div").filter(has=page.get_by_text("취득학점", exact=True)).locator("dd")
    expect(earned).to_have_text(data["credits"]["earned"])
    if journeys:
        journeys.mark("gpa", "dashboard_displays_confirmed_earned_credits")
    cumulative = panel.locator("dl > div").filter(has=page.get_by_text("누적 GPA", exact=True)).locator("dd")
    expect(cumulative).to_have_text(data["credits"]["gpa"])
    assert float(data["credits"]["gpa"]) == 4.0
    if journeys:
        journeys.mark("gpa", "dashboard_displays_engine_cumulative_gpa")

    page.evaluate("location.hash='study-credits'")
    calculator = page.get_by_role("region", name="학점 계산")
    with page.expect_response(lambda row: row.url.endswith("/credits/calculate")) as calculated:
        calculator.get_by_role("button", name="확정 기록으로 계산").click()
    assert calculated.value.status == 200
    values = calculated.value.json()["data"]["by_term"]["2026-1"]
    meter = calculator.get_by_label("2026-1 GPA")
    expect(meter).to_be_visible()
    assert Decimal(meter.get_attribute("value")) == Decimal(values["gpa"]) == 4
    calculator.get_by_text("2026-1 · 산입 신청", exact=False).click()
    expect(calculator.get_by_text("ECO1103 · A0", exact=False)).to_be_visible()
    if journeys:
        journeys.mark("gpa", "semester_gpa_and_grade_match_confirmed_record")


def check_graduation(page, *, empty=False):
    page.evaluate("location.hash='study-graduation'")
    with page.expect_response(lambda row: "/roadmaps/current?include_in_progress=" in row.url) as audited:
        page.get_by_role("button", name="확정 기록으로 졸업 진단").click()
    assert audited.value.status == 200, audited.value.json().get("code")
    data = audited.value.json()["data"]
    panel = page.get_by_role("region", name="졸업 진단", exact=True)
    if empty:
        assert data["record_count"] == 0
        expect(panel.get_by_text("진단에 사용할 확정 기록이 없습니다.", exact=False)).to_be_visible()
        return
    assert data["record_count"] == 1 and data["academic_route"] == "regular_single"
    assert data["records_updated_at"] and data["audit"]["rule_version"].startswith("a13-")
    expect(panel.get_by_text("적용 2025학번 · 일반입학 단일전공", exact=False)).to_be_visible()
    expect(panel.get_by_role("link", name="경제학부 공식 졸업요건 게시물")).to_have_attribute(
        "href", "https://bce.yonsei.ac.kr/economics/community/under_notice.do?articleNo=444578&mode=view")
    expect(panel.get_by_text(data["audit"]["assessment"]["label"], exact=True)).to_be_visible()


def check_assistant(page):
    page.evaluate("location.hash='study-assistant'")
    form = page.get_by_role("form", name="학사 도우미")
    expect(form.get_by_text("BASIC · 공식 학사 도구", exact=True)).to_be_visible()
    for term, count in (("2026-1", 1), ("2025-1", 0)):
        year, semester = term.split("-")
        form.get_by_label("질문").fill(f"{year}학년도 {semester}학기에 내가 신청한 과목을 조회해 줘.")
        with page.expect_response(lambda row: row.url.endswith("/agent/chat")) as queried:
            form.get_by_role("button", name="질문하기").click()
        assert queried.value.status == 200
        data = queried.value.json()["data"]
        assert data["primary_intent"] == "student_records", data["primary_intent"]
        assert data["provider"]["route"] == "BASIC_DIRECT" and data["llm_called"] is False
        assert data["provider"].get("external_calls", 0) == 0
        assert data["result"]["term"] == term and len(data["result"]["items"]) == count
        result = form.get_by_role("region", name="학적 조회 결과").last
        expect(result.get_by_role("heading")).to_have_text(f"신청한 과목 · {term} · {count}과목")
        if count:
            expect(result.get_by_text("ECO1103", exact=False)).to_contain_text("· 이수")
        else:
            expect(result.get_by_text("등록한 학적에서 이 범위에 해당하는 과목을 찾지 못했습니다.")).to_be_visible()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--records", action="store_true")
    parser.add_argument("--dashboard", action="store_true")
    parser.add_argument("--graduation", action="store_true")
    parser.add_argument("--assistant", action="store_true")
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--recovery", action="store_true")
    parser.add_argument("--journeys", type=Path)
    parser.add_argument("--stack-suffix", default="f07auth")
    parser.add_argument("--built-web", type=Path)
    args = parser.parse_args()
    journeys = None
    if args.journeys:
        from scripts.verify_final07_journeys import JourneyEvidence

        journeys = JourneyEvidence(args.journeys)
    with environment("test", suffix=args.stack_suffix) as (directory, project):
        config = settings(directory, project)
        local = json.loads((directory / "supabase/config.jsonc").read_bytes())
        evidence = verify(config, local["local_smtp"]["port"],
                          records=args.records or args.dashboard or args.graduation or args.assistant or args.recovery or bool(journeys),
                          dashboard=args.dashboard, graduation=args.graduation, assistant=args.assistant,
                          screenshots=args.screenshots, recovery=args.recovery, journeys=journeys, built_web=args.built_web)
    if journeys:
        journeys.finish()
    args.output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(f"{evidence['passed']} live auth browser journeys passed")
    if args.screenshots:
        print(f"{len(evidence['responsive'])} responsive scenarios passed")
    if args.recovery:
        print(f"{len(evidence['recovery'])} browser recovery scenarios passed")


if __name__ == "__main__":
    main()
