"""Exercise recommendation UI on real sections and labelled synthetic evaluation evidence."""

import os
import sys
from secrets import token_urlsafe
from time import perf_counter
from uuid import uuid4

import pytest
from test_study_browser import (
    build_browser_web,
    isolated_page,
    isolated_web,
    server,
    unused_port,
)

from scripts.check_phase03_http import PROFILES, LocalApi
from scripts.local_supabase import DEV_DIR, DEV_ID, ROOT, app_environment, status
from scripts.verify_review_recommendations import sql


def seed_evaluations(source_id, permission_id):
    data = sql(f"""
with approved as (
 insert into private.collection_permissions (id,provider,status,allowed_scopes,approved_at,evidence_ref)
 values ('{permission_id}','synthetic','approved','{{"recommendation_service":true}}','2024-01-01','fixture-only')
 returning id
), evidence as (
 insert into private.data_sources (id,source_type,title,uri_or_local_ref,evidence_status,permission_scope)
 values ('{source_id}','synthetic','Synthetic recommendation E2E','fixture-private-location',
   'verified','{{"recommendation_service":true}}') returning id
), observed as (
 insert into private.review_score_observations (source_id,permission_id,origin,source_revision,observation_key,
    course_id,scope,verified,observed_on,metric,scale,mean,sample_count,deduplication)
 select evidence.id,approved.id,'synthetic','rem07-e2e',repeat(v.key,64),c.id,'course',true,'2025-03-01',
  v.metric,'normalized_0_100',v.score,30,'not_applicable'
 from (values ('ECO1101','rating',98,'a'),('ECO1101','grade',45,'b'),('ECO1101','teamwork',80,'c'),
  ('ECO1101','assignment',80,'d'),('ECO1103','rating',60,'e'),('ECO1103','grade',98,'f'),
  ('ECO1103','teamwork',80,'1'),('ECO1103','assignment',80,'2')) v(code,metric,score,key)
 join public.courses c on c.course_code=v.code and c.catalog_namespace='YONSEI'
 cross join evidence cross join approved returning id
) select count(*) as inserted from observed
""", write=True)
    assert data == [{"inserted": 8}]


def clear_evaluations(source_id, permission_id):
    sql(f"""
with removed as (delete from private.review_score_observations where source_id='{source_id}' returning id),
 source as (delete from private.data_sources where id='{source_id}' and (select count(*) from removed)>=0 returning id),
 approval as (delete from private.collection_permissions where id='{permission_id}'
   and (select count(*) from source)>=0 returning id)
select count(*) from approval
""", write=True)


@pytest.mark.skipif(not os.getenv("RECOMMENDATION_BROWSER"), reason="requires populated loopback development catalogue")
def test_review_weights_change_rank_on_actual_sections():
    from playwright.sync_api import expect, sync_playwright

    env = app_environment()
    db = status(DEV_DIR, DEV_ID)
    assert env["STUDENT_SUPABASE_URL"] == db["API_URL"]
    assert env["STUDENT_SUPABASE_PUBLISHABLE_KEY"] == db["PUBLISHABLE_KEY"]
    local, admin = LocalApi(db), db["SERVICE_ROLE_KEY"]
    (school,) = local.request("GET", "/rest/v1/universities?code=eq.YONSEI&select=id", (200,))
    accounts, source, approval = [], uuid4(), uuid4()
    try:
        seed_evaluations(source, approval)
        profiles = []
        for _ in range(2):
            login = {"email": f"recommendation-{uuid4().hex}@example.invalid", "password": token_urlsafe(24)}
            user = local.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin,
                                 data={**login, "email_confirm": True})
            accounts.append(user["id"])
            token = local.request("POST", "/auth/v1/token?grant_type=password", (200,), data=login)["access_token"]
            local.request("POST", PROFILES, (201,), bearer=token, data={
                "user_id": user["id"], "university_id": school["id"], "admission_year": 2025, "major_type": "single"})
            (student,) = local.request("GET", f"{PROFILES}?select=id", (200,), bearer=token)
            profiles.append((student["id"], token, login))
        owner, bearer, credentials = profiles[0]
        _, peer, _ = profiles[1]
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
            server([*next_app, "start", "--hostname", "127.0.0.1", "--port", str(web)], cwd=web_root,
                   url=f"{origin}/health", env=web_env),
            sync_playwright() as playwright,
        ):
            browser = playwright.chromium.launch(channel=os.environ["RECOMMENDATION_BROWSER"], headless=True)
            try:
                with isolated_page(browser) as page:
                    assert_catalogue_filters(page, expect, origin)
                    assert_ranked_sections(page, expect, origin, api_origin, credentials, local, owner, bearer, peer)
            finally:
                browser.close()
    finally:
        for user in accounts:
            local.request("DELETE", f"/auth/v1/admin/users/{user}", (200, 204), bearer=admin)
        clear_evaluations(source, approval)


def assert_catalogue_filters(page, expect, origin):
    page.goto(f"{origin}/catalogue")
    form = page.get_by_role("form", name="공식 과목 검색")
    form.get_by_label("학기", exact=True).select_option("2026-2")
    form.get_by_label("과목명 또는 학정번호", exact=True).fill("ECO1101")
    form.get_by_label("학과 코드", exact=True).fill("econ")
    form.get_by_label("학점", exact=True).fill("3")
    form.get_by_label("캠퍼스", exact=True).select_option("sinchon")
    with page.expect_response(lambda result: "/catalog/sections?" in result.url and "department=ECON" in result.url) as selected:
        form.get_by_role("button", name="검색", exact=True).click()
    assert selected.value.status == 200
    records = selected.value.json()["data"]["items"]
    assert records and all(row["status"] == "open" and row["course_code"] == "ECO1101" and row["credits"] == 3
                           and row["campus"] == "sinchon" for row in records)
    category = records[0]["category"] or "이수구분 미확인"
    offered = page.get_by_role("region", name="공식 개설 분반 표")
    expect(offered.get_by_text(category, exact=True).first).to_be_visible()


def assert_ranked_sections(page, expect, origin, api_origin, credentials, local, owner, bearer, peer):
    page.goto(f"{origin}/study")
    page.get_by_label("이메일").fill(credentials["email"])
    page.get_by_label("비밀번호").fill(credentials["password"])
    page.get_by_role("button", name="로그인", exact=True).click()
    panel = page.get_by_role("region", name="개인 강의 추천")
    panel.get_by_label("추천 학정번호").fill("ECO1101 ECO1103")
    times = []
    for preset, first in (("rating", "ECO1101"), ("grade", "ECO1103")):
        panel.get_by_label("선호 프리셋").select_option(preset)
        with page.expect_response(lambda result: result.url.endswith("recommendations/rank")) as call:
            panel.get_by_role("button", name="추천 계산").click()
        render = perf_counter()
        result = call.value.json()["data"]
        assert call.value.status == 200 and result["evidence_available"]
        assert result["items"][0]["course_code"] == first
        assert all(item["section"]["status"] == "open" for item in result["items"])
        entry = panel.get_by_role("list", name="추천 분반").get_by_role("listitem").first
        expect(entry.get_by_role("link", name=first, exact=False)).to_be_visible()
        assert result["items"][0]["evaluation"]["source"] == "synthetic"
        times.append((result["elapsed_ms"], round((perf_counter() - render) * 1000, 2)))
    panel.get_by_role("button", name="가중치 저장").click()
    expect(panel.get_by_text("추천 가중치를 저장했습니다.")).to_be_visible()
    weights_path = f"{api_origin}/v1/student/profiles/{owner}/recommendations/weights"
    assert page.request.get(weights_path).status == 401
    assert page.request.get(weights_path, headers={"Authorization": f"Bearer {peer}"}).status == 404
    assert page.request.get(weights_path, headers={"Authorization": f"Bearer {bearer}"}).json()[
        "data"]["weights"]["grade"] == 60
    assert local.request("GET", "/rest/v1/student_review_preferences?select=rating", (200,), bearer=peer) == []
    page.goto(f"{origin}/catalogue/ECO1101")
    expect(page.get_by_text("합성 평가", exact=False).first).to_have_count(1)
    print(f"recommendation_http_and_render_ms={times}")
