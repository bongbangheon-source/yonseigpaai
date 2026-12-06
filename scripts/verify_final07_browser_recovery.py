"""Exercise browser retry, cancellation and record restoration against local HTTP."""

from decimal import Decimal

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import expect


def dashboard_response(response):
    return response.url.endswith("/roadmaps/current?dashboard=true")


def assert_academic_state(response):
    assert response.status == 200
    data = response.json()["data"]
    assert data["record_count"] == 1 and Decimal(data["credits"]["earned"]) == 3


def check_browser_recovery(page):
    cases = []
    context = page.context
    context.set_offline(True)
    try:
        page.evaluate("location.hash='study-overview'")
        panel = page.get_by_role("region", name="현재 학사 현황")
        expect(panel.get_by_role("alert")).to_contain_text("학사 현황을 불러오지 못했습니다.")
    finally:
        context.set_offline(False)
    with page.expect_response(dashboard_response) as retry:
        panel.get_by_role("button", name="다시 불러오기").click()
    assert_academic_state(retry.value)
    expect(panel.get_by_role("alert")).to_have_count(0)
    cases.append("edge_offline_retry_restores_academic_summary")

    target = page.url
    probe = context.new_page()
    try:
        with probe.expect_response(dashboard_response) as restarted:
            probe.goto(target)
        assert_academic_state(restarted.value)
    finally:
        probe.close()
    cases.append("edge_new_tab_restores_owned_summary_after_reconnection")

    page.evaluate("location.hash='study-assistant'")
    form = page.get_by_role("form", name="학사 도우미")
    delayed = []
    route_pattern = "**/api/v1/agent/chat"

    def hold(route):
        delayed.append(route)

    page.route(route_pattern, hold)
    try:
        form.get_by_label("질문").fill("내 확정 학점과 GPA 알려줘")
        form.get_by_role("button", name="질문하기").click()
        form.get_by_role("button", name="상담 취소").click()
        expect(page.get_by_text("상담 요청을 취소했습니다.", exact=True)).to_be_visible()
        expect(form.get_by_role("article")).to_have_count(0)
    finally:
        for route in delayed:
            try:
                route.abort("aborted")
            except PlaywrightError:
                pass
        page.unroute(route_pattern)
    with page.expect_response(dashboard_response) as unchanged:
        page.evaluate("location.hash='study-overview'")
    assert_academic_state(unchanged.value)
    cases.append("edge_cancelled_chat_preserves_academic_state")

    page.evaluate("location.hash='study-records'")
    upload = page.get_by_role("region", name="학사자료 업로드")
    upload.get_by_label("파일").set_input_files({"name": "malformed.pdf", "mimeType": "application/pdf",
                                                "buffer": b"invalid synthetic PDF payload"})
    with page.expect_response(lambda row: "/api/v1/imports?" in row.url and row.request.method == "POST") as malformed:
        upload.get_by_role("button", name="검토본 만들기").click()
    assert malformed.value.status == 422
    expect(page.get_by_role("alert").first).to_be_visible()
    with page.expect_response(dashboard_response) as retained:
        page.evaluate("location.hash='study-overview'")
    assert_academic_state(retained.value)
    cases.append("edge_malformed_upload_retains_existing_credits")
    return cases
