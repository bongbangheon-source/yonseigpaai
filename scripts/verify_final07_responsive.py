"""Measure product layout and keyboard navigation in 24 fixed Edge scenarios."""

from urllib.parse import urlsplit

from playwright.sync_api import expect

VIEWPORTS = ((360, 800), (390, 844), (768, 1024), (1440, 900))
STUDY_JOURNEYS = (
    ("login_and_records", (("records", "학사자료 업로드"),)),
    ("dashboard_and_gpa", (("overview", "현재 학사 현황"), ("credits", "학점 계산"))),
    ("graduation", (("graduation", "졸업 진단 준비"),)),
    ("roadmap", (("roadmap", "개인별 수강 로드맵"),)),
    ("assistant_and_conditions", (("assistant", "학사 도우미"), ("settings", "사용자 설정"))),
    ("timetable_and_saved", (("timetable", "개인 시간표"), ("saved", "저장한 학사계획"))),
)


def layout(page):
    return page.evaluate("""() => {
        const root = document.documentElement;
        return { viewport: root.clientWidth, content: root.scrollWidth };
    }""")


def keyboard_activation(page, control, key):
    control.focus()
    page.keyboard.press(key)
    return page.evaluate("""() => {
        const active = document.activeElement;
        return active instanceof HTMLElement && active !== document.body && active.getBoundingClientRect().width > 0;
    }""")


def select_view(page, viewport, key):
    navigation = page.get_by_role("navigation", name="학사관리 메뉴")
    if viewport[0] < 941:
        control = navigation.get_by_role("combobox", name="학사관리 메뉴")
        expect(control).to_be_visible()
        assert control.bounding_box()["height"] >= 44
        control.select_option(key)
    else:
        control = navigation.locator(f'a[href="#study-{key}"]')
        expect(control).to_be_visible()
        control.press("Enter")
        expect(page.locator(f"#study-{key}")).to_be_focused()
    assert urlsplit(page.url).fragment == f"study-{key}"


def check_login(browser, origin, viewport, screenshots, credentials):
    width, height = viewport
    guest = browser.new_context(viewport={"width": width, "height": height})
    try:
        page = guest.new_page()
        page.goto(f"{origin}/study")
        email = page.get_by_label("이메일", exact=True)
        password = page.get_by_label("비밀번호", exact=True)
        expect(email).to_be_visible()
        assert keyboard_activation(page, email, "Tab")
        expect(password).to_be_focused()
        sizes = layout(page)
        assert sizes["content"] <= sizes["viewport"] + 1, (viewport, sizes)
        page.screenshot(path=screenshots / f"{width}-login.png")
        email.fill(credentials[0])
        password.fill(credentials[1])
        with page.expect_response(lambda row: row.url.endswith("/v1/session") and row.request.method == "POST") as login:
            page.get_by_role("button", name="로그인", exact=True).click()
        assert login.value.status == 200
        expect(page.get_by_role("navigation", name="학사관리 메뉴")).to_be_visible()
        return {"view": "login", **sizes}
    finally:
        guest.close()


def check_responsive(page, browser, screenshots, credentials):
    initial = urlsplit(page.url)
    origin = f"{initial.scheme}://{initial.netloc}"
    evidence = []
    screenshots.mkdir(parents=True, exist_ok=True)
    for width, height in VIEWPORTS:
        viewport = [width, height]
        page.set_viewport_size({"width": width, "height": height})
        for journey, steps in STUDY_JOURNEYS:
            measured = [check_login(browser, origin, viewport, screenshots, credentials)] if journey == "login_and_records" else []
            for key, name in steps:
                select_view(page, viewport, key)
                role = "form" if key == "assistant" else "region"
                panel = page.get_by_role(role, name=name, exact=True)
                expect(panel).to_be_visible()
                sizes = layout(page)
                assert sizes["content"] <= sizes["viewport"] + 1, (journey, key, viewport, sizes)
                measured.append({"view": key, **sizes})
            page.screenshot(path=screenshots / f"{width}-{journey}.png")
            evidence.append({"id": f"{width}-{journey}", "viewport": viewport, "screens": measured, "passed": True})

        catalogue = page.context.new_page()
        try:
            catalogue.set_viewport_size({"width": width, "height": height})
            catalogue.goto(f"{origin}/catalogue")
            search = catalogue.get_by_role("form", name="공식 과목 검색")
            query = search.get_by_label("과목명 또는 학정번호")
            expect(query).to_be_visible()
            assert keyboard_activation(catalogue, query, "Tab")
            focus = catalogue.evaluate("""() => {
                const style = getComputedStyle(document.activeElement);
                return { name: document.activeElement.name, outline: parseFloat(style.outlineWidth) };
            }""")
            assert focus["name"] == "professor" and focus["outline"] >= 2, focus
            sizes = layout(catalogue)
            assert sizes["content"] <= sizes["viewport"] + 1, (viewport, sizes)
            catalogue.screenshot(path=screenshots / f"{width}-catalogue.png")
        finally:
            catalogue.close()
    return evidence
