"""Opt-in checks against the dedicated FINAL 08 synthetic Supabase."""

import json
import os
import random
import subprocess
import sys
import zlib
from contextlib import ExitStack
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from secrets import token_urlsafe
from urllib.parse import urlsplit
from uuid import uuid4

import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from playwright.sync_api import expect, sync_playwright
from test_study_browser import isolated_web, server, unused_port

from apps.api.main import app
from apps.api.student_import_csv import MAX_BYTES
from scripts.check_phase03_http import PROFILES, UNIVERSITY, LocalApi
from scripts.final065_supabase import environment, settings

pytestmark = pytest.mark.skipif(os.getenv("FINAL08_UPLOAD_TEST") != "1", reason="dedicated synthetic stack")
BUCKET = "/storage/v1/object/student-imports"
PDF = "application/pdf"
PNG = "image/png"


@pytest.fixture
def stack(monkeypatch):
    with environment("test", suffix="f08upload") as (directory, project):
        config = settings(directory, project)
        monkeypatch.setenv("STUDENT_SUPABASE_URL", config["API_URL"])
        monkeypatch.setenv("STUDENT_SUPABASE_PUBLISHABLE_KEY", config["PUBLISHABLE_KEY"])
        monkeypatch.setenv("LLM_MODE", "BASIC")
        monkeypatch.setenv("ENABLE_EXTERNAL_AI_PROCESSING", "false")
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        yield config


@pytest.fixture
def students(stack):
    api = LocalApi(stack)
    admin = stack["SERVICE_ROLE_KEY"]
    with ExitStack() as cleanup, TestClient(app) as client:
        accounts = []
        for _ in range(2):
            credentials = {"email": f"f08-{uuid4().hex}@example.invalid", "password": token_urlsafe(24)}
            user = api.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin,
                               data={**credentials, "email_confirm": True})
            user_id = user["id"]

            def delete_account(owner=user_id):
                rows = api.request("POST", "/storage/v1/object/list/student-imports", (200,),
                                   bearer=admin, data={"prefix": f"{owner}/staging", "limit": 100})
                paths = [f"{owner}/staging/{row['name']}" for row in rows if row.get("id")]
                if paths:
                    api.request("DELETE", BUCKET, (200,), bearer=admin, data={"prefixes": paths})
                api.request("DELETE", f"/auth/v1/admin/users/{owner}", (200, 204), bearer=admin)

            cleanup.callback(delete_account)
            signed_in = client.post("/v1/session", json=credentials)
            assert signed_in.status_code == 200
            token = signed_in.json()["data"]["access_token"]
            (profile,) = api.request("POST", PROFILES, (201,), bearer=token, data={
                "user_id": user_id, "university_id": UNIVERSITY, "admission_year": 2026,
            }, headers={"Prefer": "return=representation"})
            accounts.append((credentials, profile["id"], token))
        yield client, api, accounts


def pdf_bytes(*, large=False):
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((30, 50), "term|course_code|course_name|credits|grade|status")
        page.insert_text((30, 75), "2026-2|SYN1001|Synthetic|3|A0|completed")
        if large:
            document.embfile_add("synthetic.bin", random.Random(28).randbytes(5_100_000))
        return document.tobytes()


def png_bytes(size):
    with BytesIO() as stream:
        Image.new("RGB", (2, 2)).save(stream, format="PNG")
        small = stream.getvalue()
    data = b"npAD" + bytes(size - len(small) - 12)
    chunk = (len(data) - 4).to_bytes(4, "big") + data + zlib.crc32(data).to_bytes(4, "big")
    return small[:-12] + chunk + small[-12:]


def test_actual_storage_transport_size_ownership_cleanup_and_legacy_parity(students, monkeypatch):
    client, api, ((_, profile, token), (_, peer_profile, peer_token)) = students
    owner = {"Authorization": f"Bearer {token}"}
    peer = {"Authorization": f"Bearer {peer_token}"}
    target_route = f"/v1/imports/upload-target?profile_id={profile}"
    staged = f"/v1/imports/staged?profile_id={profile}"
    legacy = f"/v1/imports?profile_id={profile}"

    def target():
        result = client.get(target_route, headers=owner)
        assert result.status_code == 200
        return result.json()["data"]

    def put(upload, content, media, statuses=(200, 201), *, bearer=token, upsert="false"):
        return api.request("POST", f"{BUCKET}/{upload['path']}", statuses, bearer=bearer,
                           data=content, headers={"Content-Type": media, "x-upsert": upsert})

    def process(upload, expected=200):
        result = client.post(staged, headers=owner, json={"object_id": upload["object_id"]})
        assert result.status_code == expected, result.json().get("code")
        api.request("GET", f"/storage/v1/object/authenticated/student-imports/{upload['path']}",
                    (400, 404), bearer=token)
        return result.json().get("data")

    assert client.get(target_route).status_code == 401
    assert client.get(target_route, headers=peer).status_code == 404
    upload = target()
    content = pdf_bytes()
    put(upload, content, PDF, (400, 401, 403), bearer=None)
    put(upload, content, PDF, (400, 401, 403), bearer=peer_token)
    put(upload, content, PDF)
    put(upload, b"invalid PDF", PDF, (400, 403, 409), upsert="true")
    api.request("GET", f"/storage/v1/object/authenticated/student-imports/{upload['path']}",
                (400, 403, 404), bearer=peer_token)
    payload = {"object_id": upload["object_id"]}
    assert client.post(staged, json=payload).status_code == 401
    assert client.post(staged, headers=peer, json=payload).status_code == 404
    assert client.post(f"/v1/imports/staged?profile_id={peer_profile}", headers=peer, json=payload).status_code == 404
    assert client.post(staged, headers=owner, json={**payload, "url": "https://example.invalid"}).status_code == 422
    small = process(upload)
    assert small["preview"]["records"][0]["course_code"] == "SYN1001"
    baseline = client.post(legacy, content=content, headers={**owner, "Content-Type": PDF})
    assert baseline.status_code == 200 and baseline.json()["data"] == small

    big_pdf = pdf_bytes(large=True)
    assert 5_000_000 < len(big_pdf) < MAX_BYTES
    upload = target()
    put(upload, big_pdf, PDF)
    large = process(upload)
    assert large["preview"]["records"] == small["preview"]["records"]
    upload = target()
    put(upload, big_pdf, PDF)
    assert process(upload)["id"] == large["id"]
    assert client.delete(f"/v1/imports/{large['id']}", headers=owner).status_code == 200

    upload = target()
    put(upload, png_bytes(MAX_BYTES), PNG)
    image = process(upload)
    assert image["preview"]["issues"][0]["code"] == "image_manual_review"
    put(target(), png_bytes(MAX_BYTES + 1), PNG, (400, 413))
    put(target(), b"invalid type", "application/octet-stream", (400, 415))
    upload = target()
    put(upload, b"invalid PDF", PDF)
    process(upload, 422)
    cancelled = target()
    put(cancelled, content, PDF)
    api.request("DELETE", BUCKET, (200,), bearer=token, data={"prefixes": [cancelled["path"]]})
    process(cancelled, 404)

    orphan = target()
    put(orphan, content, PDF)

    class AfterRetention(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(hours=25)

    with monkeypatch.context() as clock:
        clock.setattr("apps.api.student_routes.datetime", AfterRetention)
        target()
    process(orphan, 404)


@pytest.mark.skipif(os.getenv("FINAL08_UPLOAD_EDGE") != "1", reason="Edge browser opt-in")
def test_browser_sends_large_file_to_storage_and_only_id_to_fastapi(stack, students, monkeypatch):
    _, _, ((credentials, _, _), _) = students
    root = Path(__file__).resolve().parents[1]
    api_port, web_port = unused_port(), unused_port()
    assert api_port != web_port
    backend, frontend = f"http://127.0.0.1:{api_port}", f"http://127.0.0.1:{web_port}"
    monkeypatch.setenv("APP_ENV", "development")
    env = {**os.environ, "STUDENT_API_ORIGIN": backend, "NEXT_PUBLIC_STUDENT_STORAGE_UPLOAD": "1",
           "NEXT_TELEMETRY_DISABLED": "1"}
    web = isolated_web()
    node = ["node", "node_modules/next/dist/bin/next"]
    subprocess.run([*node, "build", "--webpack"], cwd=web, env=env, check=True, timeout=300)
    with (
        server([sys.executable, "-m", "uvicorn", "apps.api.main:app", "--host", "127.0.0.1", "--port",
                str(api_port), "--no-access-log"], cwd=root, env=env, url=backend + "/health"),
        server([*node, "start", "--hostname", "127.0.0.1", "--port", str(web_port)],
               cwd=web, env=env, url=frontend + "/health"),
        sync_playwright() as playwright,
    ):
        browser = playwright.chromium.launch(channel="msedge")
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(frontend + "/study")
            page.get_by_label("이메일", exact=True).fill(credentials["email"])
            page.get_by_label("비밀번호", exact=True).fill(credentials["password"])
            page.get_by_role("button", name="로그인", exact=True).click()
            expect(page.get_by_role("heading", name="AI 학사 워크스페이스")).to_be_visible()
            nav = page.get_by_role("navigation", name="학사관리 메뉴")
            expect(nav.get_by_role("link", name="AI 학사 상담")).to_have_attribute("aria-current", "location")
            question = page.get_by_label("질문", exact=True)
            question.fill("내 확정 학점")
            nav.get_by_role("link", name="학점 계산기").click()
            assert urlsplit(page.url).fragment == "study-credits"
            nav.get_by_role("link", name="AI 학사 상담").click()
            expect(question).to_have_value("내 확정 학점")
            screenshots = root / "artifacts/private/final09"
            screenshots.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=screenshots / "ai-desktop.png")
            for width, height in [(1366, 768), (768, 1024), (390, 844), (360, 800)]:
                page.set_viewport_size({"width": width, "height": height})
                expect(question).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            page.screenshot(path=screenshots / "ai-mobile.png")
            nav.get_by_role("combobox").select_option("records")
            page.locator('input[type="file"]').set_input_files(
                {"name": "synthetic.pdf", "mimeType": PDF, "buffer": pdf_bytes(large=True)}
            )
            with (
                page.expect_response(lambda r: r.request.method == "POST" and r.url.startswith(stack["API_URL"] + BUCKET)) as upload,
                page.expect_response(lambda r: r.request.method == "POST" and "/imports/staged?" in r.url) as analysis,
            ):
                page.get_by_role("button", name="검토본 만들기").click()
            assert upload.value.ok and analysis.value.ok
            assert set(json.loads(analysis.value.request.post_data)) == {"object_id"}
            expect(page.get_by_role("region", name="추출 검토")).to_be_visible()
        finally:
            browser.close()
