"""Collect independently asserted user-journey evidence from the actual local web app."""

from collections import Counter
from decimal import Decimal

from playwright.sync_api import expect

from scripts.benchmark_final07_http import write_result

EXPECTED = {"auth": 6, "import": 8, "gpa": 6, "audit": 6, "roadmap": 8, "assistant": 10,
            "registration": 6, "plans": 6, "recovery": 4}
ACADEMIC_CSV = (b"term,course_code,course_name,credits,grade,status\n"
                b"2026-1,ECO1103,Synthetic course,3,A0,completed")


class JourneyEvidence:
    def __init__(self, path):
        self.path = path
        self.cases = []
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.save(False)

    def mark(self, group, name):
        assert name not in {case["id"] for case in self.cases}
        self.cases.append({"group": group, "id": name, "passed": True})
        self.save(False)

    def save(self, completed):
        groups = Counter(row["group"] for row in self.cases)
        write_result(self.path, {"synthetic": True, "browser_and_api": True, "complete": completed, "targets": EXPECTED,
                                 "counts": dict(groups), "total": 60, "passed": len(self.cases), "cases": self.cases})

    def finish(self):
        assert Counter(row["group"] for row in self.cases) == EXPECTED
        self.save(True)


def area(page, name):
    page.evaluate("section => location.hash = 'study-' + section", name)


def request(page, path, action, *, status=200, method=None):
    with page.expect_response(lambda response: path in response.url and (method is None or response.request.method == method)) as sent:
        action()
    response = sent.value
    assert response.status == status, (path, response.status, response.json().get("code"))
    return response.json().get("data")


def section(page, label):
    return page.get_by_role("region", name=label, exact=True)


def upload(page, content, name, mimetype, *, status=200):
    area(page, "records")
    panel = section(page, "학사자료 업로드")
    panel.get_by_label("파일", exact=True).set_input_files({"name": name, "mimeType": mimetype, "buffer": content})
    return request(page, "/imports?", panel.get_by_role("button", name="검토본 만들기").click, status=status, method="POST")


def show_overview(page):
    return request(page, "/roadmaps/current?dashboard=true", lambda: area(page, "overview"))


def empty_dashboard(page, evidence):
    current = show_overview(page)
    assert current["record_count"] == 0
    expect(section(page, "현재 학사 현황").get_by_text("등록된 학적이 없습니다.", exact=False)).to_be_visible()
    evidence.mark("gpa", "dashboard_without_registered_records")


def synthetic_b02():
    import pymupdf

    headings = ["학기", "신청", "취득", "평균", "학기 구분", "성적 구분", "과목종별", "학정번호", "분반",
                "교과목명", "언어", "학점", "평가", "유형", "비고", "연계", "인정"]
    values = ["2026학년도1학기", "3", "3", "4.00", "", "", "전공필수", "ECO1103", "", "합성 과목", "", "3", "A0", "", "", "", ""]
    cumulative = ["계", "3", "3", "4.00", *[""] * 13]
    boundaries = (20, 160, *(160 + col * 90 for col in range(1, 17)))
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=1650, height=185)
        for x in boundaries:
            page.draw_line((x, 20), (x, 140))
        for y in (20, 60, 100, 140):
            page.draw_line((boundaries[0], y), (boundaries[-1], y))
        for row, cells in enumerate((headings, values, cumulative)):
            for col, text in enumerate(cells):
                if text:
                    page.insert_text((boundaries[col] + 4, 46 + row * 40), text, fontname="korea", fontsize=9)
        return pdf.tobytes()


def more_import_journeys(page, evidence):
    from test_study_browser import summary_pdf

    duplicate = upload(page, ACADEMIC_CSV, "duplicate.csv", "text/csv")
    assert duplicate["status"] == "confirmed"
    expect(page.get_by_text("이미 확정한 파일입니다.", exact=True)).to_be_visible()
    evidence.mark("import", "duplicate_upload_retains_same_confirmed_record")

    document = upload(page, summary_pdf(), "synthetic-b01.pdf", "application/pdf")
    assert document["preview"]["portal_audit_rows"]
    expect(section(page, "추출 검토").get_by_text("포탈 원본의 학점취득현황", exact=True)).to_be_visible()
    evidence.mark("import", "b01_pdf_extracts_structured_totals")

    area(page, "credits")
    credits = section(page, "학점 계산")
    credits.get_by_label("서울 경제학부 졸업 유형").select_option("regular_single")
    compared = request(page, "/graduation/audit", credits.get_by_role("button", name="확정 기록으로 계산").click)
    observation = compared["printout_comparison"]["rows"][0]
    assert observation["fields"]["confirmed"]["state"] == "MISMATCH"
    area(page, "graduation")
    expect(section(page, "업로드한 포탈 자료 대조").get_by_text("이수 · 불일치", exact=False).first).to_be_visible()
    evidence.mark("import", "b01_difference_matches_independent_calculation")

    transcript = upload(page, synthetic_b02(), "synthetic-b02.pdf", "application/pdf")
    total, = transcript["preview"]["portal_term_totals"]
    assert total["term"] == "2026-1" and Decimal(total["gpa"]) == 4
    expect(section(page, "추출 검토").get_by_text("포탈 원본의 학기별 집계", exact=True)).to_be_visible()
    evidence.mark("import", "b02_pdf_exposes_original_term_gpa_separately")

    area(page, "records")
    with page.expect_response(lambda response: "/imports?" in response.url and response.request.method == "GET") as history:
        page.reload()
    assert history.value.status == 200
    history_rows = history.value.json()["data"]["items"]
    assert any(row["file_type"] == "csv" and row["status"] == "confirmed" for row in history_rows)
    expect(section(page, "학사자료 등록 이력").get_by_text("CSV · 확정", exact=False)).to_be_visible()
    evidence.mark("import", "history_after_reload_recovers_confirmed_import")


def extra_gpa(page, evidence):
    area(page, "credits")
    goal = page.get_by_role("form", name="목표 GPA 계산")
    for target, required, expected in (("4.00", "4.00", "CONDITIONAL"), ("4.20", "4.40", "UNREACHABLE")):
        goal.get_by_label("목표 누적 GPA").fill(target)
        goal.get_by_label("추가 평점 산입 학점").fill("3")
        model = request(page, "/credits/goal", goal.get_by_role("button", name="필요 평균 계산").click)
        assert model["status"] == expected and Decimal(model["required_average"]) == Decimal(required)
        expect(goal.get_by_role("status")).to_contain_text(f"필요 평균 {required}")
        evidence.mark("gpa", f"goal_{expected.lower()}")


def rule_by_id(node, key):
    if node["id"] == key:
        return node
    for child in node["children"]:
        match = rule_by_id(child, key)
        if match:
            return match
    return None


def audit_journeys(page, evidence):
    area(page, "graduation")
    preparation = section(page, "졸업 진단 준비")
    action = preparation.get_by_role("button", name="확정 기록으로 졸업 진단")
    direct = request(page, "/roadmaps/current?include_in_progress=true", action.click)
    assert direct["cohort"] == 2025 and direct["academic_route"] == "regular_single" and direct["records_updated_at"]
    visible = section(page, "졸업 진단")
    expect(visible.get_by_text("적용 2025학번 · 일반입학 단일전공", exact=False)).to_be_visible()
    evidence.mark("audit", "a13_cohort_and_degree_route_come_from_profile")

    rule = direct["audit"]
    assert rule["status"] != "met" and Decimal(rule_by_id(rule["assessment"], "total")["target"]) > 3
    expect(visible.get_by_role("status").first).to_be_visible()
    evidence.mark("audit", "incomplete_degree_record_retains_remaining_requirements")

    assert rule["rule_version"].startswith("a13-")
    expect(visible.get_by_role("link", name="경제학부 공식 졸업요건 게시물")).to_have_attribute(
        "href", "https://bce.yonsei.ac.kr/economics/community/under_notice.do?articleNo=444578&mode=view")
    evidence.mark("audit", "official_reference_is_linked_from_applied_rule")

    preparation.get_by_label("수강 중 과목을 예상에 포함").uncheck()
    without_pending = request(page, "/roadmaps/current?include_in_progress=false", action.click)
    assert without_pending["cohort"] == 2025 and without_pending["audit"]["confirmed_status"] == rule["confirmed_status"]
    evidence.mark("audit", "exclude_pending_keeps_confirmed_audit_status")

    area(page, "credits")
    section(page, "학점 계산").get_by_label("서울 경제학부 졸업 유형").select_option("minor")
    area(page, "graduation")
    alternate = request(page, "&route=minor", action.click)
    assert alternate["academic_route"] == "minor" and Decimal(rule_by_id(alternate["audit"]["assessment"], "major")["target"]) == 21
    expect(visible.get_by_text("적용 2025학번 · 부전공", exact=False)).to_be_visible()
    evidence.mark("audit", "minor_route_uses_official_21_credit_rule")

    area(page, "credits")
    section(page, "학점 계산").get_by_label("서울 경제학부 졸업 유형").select_option("regular_single")
    area(page, "graduation")
    preparation.get_by_label("수강 중 과목을 예상에 포함").check()


def roadmap_journeys(page, evidence):
    area(page, "roadmap")
    panel = section(page, "개인별 수강 로드맵")
    panel.get_by_label("계획 시작 학기").fill("2026-2")
    end = panel.get_by_label("목표 졸업 학기")
    cap = panel.get_by_label("최대 수강학점")
    minimum = panel.get_by_label("최소 수강학점")
    required = panel.get_by_label("반드시 수강할 과목")
    preferred = panel.get_by_label("가급적 수강할 과목")
    excluded = panel.get_by_label("제외할 과목")
    query = panel.get_by_role("button", name="로드맵 생성", exact=True)

    def preview():
        return request(page, "/roadmaps/preview", query.click, method="POST")

    end.fill("2027-1")
    required.fill("ECO1003")
    for bound in cap.all():
        bound.fill("18")
    original = preview()
    assert original["execution_mode"] == "INITIAL_PLAN" and original["validation_result"]["status"] == "PASSED"
    assert original["plan_status"] == "INFEASIBLE" and Decimal(original["totals"]["confirmed"]) == 3
    first, = original["alternatives"]
    assert sum(Decimal(row["credits"]) for row in first["terms"]) == Decimal(first["credits"])
    expect(panel.get_by_role("heading", name="지정한 조건에서 목표 충족 불가")).to_be_visible()
    expect(panel.get_by_role("heading", name="최단 졸업형 · 부분 계획")).to_be_visible()
    evidence.mark("roadmap", "first_roadmap_runs_single_independently_checked_plan")

    end.fill("2027-2")
    horizon = preview()
    assert horizon["settings"]["target_term"] == "2027-2" and len(horizon["settings"]["terms"]) == 3
    evidence.mark("roadmap", "later_graduation_term_increases_planning_window")

    cap.first.fill("9")
    limited = preview()
    assert Decimal(limited["settings"]["terms"][0]["cap"]) == 9
    assert all(Decimal(row["terms"][0]["credits"]) <= 9 for row in limited["alternatives"])
    evidence.mark("roadmap", "direct_credit_cap_is_authoritative")

    minimum.first.fill("3")
    floor = preview()
    assert Decimal(floor["settings"]["terms"][0]["minimum"]) == 3
    assert Decimal(floor["settings"]["terms"][0]["cap"]) == 9
    evidence.mark("roadmap", "term_specific_minimum_preserves_cap")

    preferred.fill("ECO2101")
    option = preview()
    assert option["settings"]["preferred"] == ["ECO2101"] and option["settings"]["required"] == ["ECO1003"]
    evidence.mark("roadmap", "soft_course_does_not_become_mandatory")

    excluded.fill("ECO2103")
    restricted = preview()
    assert restricted["settings"]["excluded"] == ["ECO2103"]
    assert all(item["code"] != "ECO2103" for plan in restricted["alternatives"] for row in plan["terms"] for item in row["courses"])
    evidence.mark("roadmap", "excluded_course_is_never_placed")

    seasonal = panel.get_by_label("계절학기 검토")
    seasonal.check()
    summer = preview()
    assert any(row["term"].endswith(("-3", "-4")) for row in summer["settings"]["terms"])
    expect(panel.get_by_text("계절학기 · 개설 근거 확인 필요", exact=True).first).to_be_visible()
    evidence.mark("roadmap", "seasonal_terms_require_their_own_evidence")
    seasonal.uncheck()

    excluded.fill("ECO1003")
    unavailable = preview()
    assert not unavailable["alternatives"] and unavailable["plan_status"] == "INVALID_INPUT"
    expect(panel.get_by_text("서로 충돌하는 입력 조건", exact=True)).to_be_visible()
    evidence.mark("roadmap", "conflicting_mandatory_and_excluded_courses_return_no_plan")

    excluded.fill("")
    preferred.fill("")
    cap.first.fill("18")
    minimum.first.fill("")
    end.fill("2027-1")
    offer = preview()
    assert offer["alternatives"] and offer["validation_result"]["status"] == "PASSED"
    return panel


def persistence_journeys(page, evidence, panel):
    page.once("dialog", lambda dialog: dialog.accept())
    save = request(page, "/roadmaps", panel.get_by_role("button", name="이 대안 저장", exact=True).first.click, status=201, method="POST")
    start_id = save["id"]
    assert save["version_number"] == 1
    expect(panel.get_by_text("로드맵을 저장했습니다.", exact=True)).to_be_visible()
    evidence.mark("plans", "independently_verified_preview_is_stored_as_version_one")

    page.once("dialog", lambda dialog: dialog.accept())
    activated = request(page, "/activate", panel.get_by_role("button", name="활성 계획으로 선택", exact=True).click, method="POST")
    assert activated["revision"] == 1
    expect(panel.get_by_role("heading", name="활성 로드맵 V1")).to_be_visible()
    evidence.mark("plans", "explicit_choice_activates_verified_first_version")

    panel.get_by_role("button", name="활성 계획 수정", exact=True).click()
    composer = section(page, "로드맵 개인화")
    composer.get_by_label("원하는 변경").fill("매 학기 15학점 정도")
    revised = request(page, "/refine", composer.get_by_role("button", name="조건 반영 대안 생성").click, method="POST")
    assert revised["active_roadmap_id"] == start_id and revised["comparison"]
    assert all(Decimal(row["desired"]) == 15 for row in revised["preview"]["settings"]["terms"])
    expect(composer.get_by_label("계획 비교")).to_be_visible()
    evidence.mark("plans", "alternative_comparison_preserves_activated_version")

    page.once("dialog", lambda dialog: dialog.accept())
    newer = request(page, "/roadmaps", composer.get_by_role("button", name="개인화 대안 저장").first.click, status=201, method="POST")
    assert newer["parent_id"] == start_id and newer["version_number"] == 2
    evidence.mark("plans", "refinement_is_saved_with_parent_version")

    page.once("dialog", lambda dialog: dialog.accept())
    switched = request(page, "/activate", panel.get_by_role("button", name="이 버전 채택 또는 복원", exact=True).click, method="POST")
    assert switched["revision"] == 2
    expect(panel.get_by_role("heading", name="활성 로드맵 V2")).to_be_visible()
    page.reload()
    restored = request(page, "/roadmaps/workspace", panel.get_by_role("button", name="저장한 로드맵 조회").click)
    assert restored["active_roadmap_id"] == newer["id"] and restored["revision"] == 2
    evidence.mark("plans", "active_version_survives_tab_reload")

    page.once("dialog", lambda dialog: dialog.accept())
    reverted = request(page, "/activate", panel.get_by_role("button", name="이 버전 채택 또는 복원", exact=True).click, method="POST")
    assert reverted["revision"] == 3
    check = request(page, "/roadmaps/workspace", panel.get_by_role("button", name="저장한 로드맵 조회").click)
    assert check["active_roadmap_id"] == start_id and check["revision"] == 3
    evidence.mark("plans", "restoring_previous_version_preserves_version_history")
    return start_id


def assistant_journeys(page, evidence, active):
    area(page, "assistant")
    form = page.get_by_role("form", name="학사 도우미", exact=True)
    ask = form.get_by_role("button", name="질문하기")
    cases = (
        ("confirmed_credits", "내 확정 학점과 GPA 알려줘", "credit", lambda answer: Decimal(answer["result"]["earned"]) == 3),
        ("term_gpa", "내 학기별 GPA만 표로 보고 싶어", "term_credit", lambda answer: Decimal(answer["result"]["by_term"]["2026-1"]["gpa"]) == 4),
        ("degree_audit", "내 졸업까지 남은 학점을 진단해 줘", "graduation", lambda answer: answer["result"]["audit"]["status"] != "met"),
        ("official_rules", "2025학번 경제학부 부전공 공식 이수 기준", "rules", lambda answer: any("21" in row["fact"] for row in answer["citations"])),
        ("public_course", "ECO1101 과목 검색해 줘", "course", lambda answer: any(row["course"]["course_code"] == "ECO1101" for row in answer["result"])),
        ("saved_plan", "저장된 내 로드맵을 조회해 줘. 재계산은 다음에 할게.", "roadmap_current", lambda answer: answer["result"]["id"] == active),
        ("saved_conditions", "활성 로드맵 조건을 보여 줘", "roadmap_conditions", lambda answer: answer["result"]["active_roadmap_id"] == active),
        ("applications", "2026학년도 1학기에 내가 신청한 과목을 조회해 줘.", "student_records", lambda answer: len(answer["result"]["items"]) == 1),
        ("empty_term", "2025학년도 2학기에 내가 신청한 과목을 조회해 줘.", "student_records", lambda answer: not answer["result"]["items"]),
        ("unknown", "학사 계획을 어떻게 해야 할지 아직 주제를 정하지 못했어.", "unknown", lambda answer: not answer["executed_tools"]),
    )
    for name, message, intent, check in cases:
        form.get_by_label("질문", exact=True).fill(message)
        data = request(page, "/agent/chat", ask.click, method="POST")
        assert data["primary_intent"] == intent, (name, data["primary_intent"])
        route = "CLARIFICATION_REQUIRED" if intent == "unknown" else "BASIC_DIRECT"
        assert data["provider"]["route"] == route and not data["llm_called"] and not data.get("saved"), (
            name, data["provider"]["route"], data["status"], data["llm_called"], bool(data.get("saved"))
        )
        assert check(data), name
        expect(form.get_by_role("article").last.get_by_text(message, exact=True)).to_be_visible()
        evidence.mark("assistant", f"tool_{name}")


def registration_journeys(page, evidence):
    origin = page.url.split("/study", 1)[0]
    page.goto(origin + "/catalogue")
    search = page.get_by_role("form", name="공식 과목 검색", exact=True)
    search.get_by_label("학기", exact=True).select_option("2026-2")
    search.get_by_label("과목명 또는 학정번호", exact=True).fill("ECO1101")
    search.get_by_label("학과 코드", exact=True).fill("ECON")
    found = request(page, "q=ECO1101", search.get_by_role("button", name="검색", exact=True).click)
    assert found["items"] and all(row["course_code"] == "ECO1101" and row["term"] == "2026-2" for row in found["items"])
    expect(section(page, "공식 개설 분반 표").get_by_text("ECO1101", exact=False).first).to_be_visible()
    evidence.mark("registration", "public_catalogue_filters_across_department_term_and_course")

    search.get_by_label("과목명 또는 학정번호", exact=True).fill("ECO4104")
    search.get_by_label("폐강 이력 포함", exact=True).check()
    history = request(page, "q=ECO4104", search.get_by_role("button", name="검색", exact=True).click)
    assert {row["status"] for row in history["items"]} == {"open", "cancelled"}
    expect(section(page, "공식 개설 분반 표").get_by_text("폐강", exact=True)).to_be_visible()
    evidence.mark("registration", "cancelled_section_visible_only_as_official_history")

    page.goto(origin + "/study#study-recommendation")
    recommender = section(page, "개인 강의 추천")
    recommender.get_by_label("추천 학정번호").fill("ECO4104")
    ranked = request(page, "/recommendations/rank", recommender.get_by_role("button", name="추천 계산").click, method="POST")
    assert all(row["section"]["status"] == "open" for row in ranked["items"])
    if not ranked["evidence_available"]:
        expect(recommender.get_by_text("서비스에서 사용 가능한 평가 점수가 아직 없습니다.", exact=False)).to_be_visible()
    evidence.mark("registration", "recommendation_does_not_include_cancelled_or_fabricate_ratings")

    area(page, "timetable")
    timetable = section(page, "개인 시간표")
    selected = request(page, "/timetables/candidates?term=2026-2", timetable.get_by_role("button", name="공식 분반 조회").click)
    assert any(row["course_code"] == "ECO1101" and row["status"] == "open" for row in selected["sections"])
    timetable.get_by_label("필수 과목", exact=True).fill("ECO1101")
    timetable.get_by_label("희망 학점", exact=True).fill("3")
    timetable.get_by_label("최대 학점", exact=True).fill("3")
    plan = request(page, "/timetables/preview", timetable.get_by_role("button", name="시간표 생성", exact=True).click, method="POST")
    assert not plan["violations"] and [row["course_code"] for row in plan["sections"]] == ["ECO1101"]
    expect(timetable.get_by_label("주간 시간표")).to_be_visible()
    evidence.mark("registration", "timetable_displays_actual_conflict_free_required_section")

    area(page, "registration")
    freshman = section(page, "신입생·1학년 수강신청 전략")
    freshman.get_by_text("신청 전략 만들기", exact=True).click()
    freshman.get_by_label("전략 대상 학기").fill("2026-2")
    freshman.get_by_label("전략 필수 학정번호").fill("ECO1101")
    freshman_result = request(page, "/first-year-strategy/preview",
                              freshman.get_by_role("button", name="신청 순서 계산").click, method="POST")
    assert freshman_result["target_term"] == "2026-2"
    actions = freshman_result["ordered_registration_actions"]
    if actions:
        assert [action["order"] for action in actions] == list(range(1, len(actions) + 1))
        expect(freshman.get_by_role("list", name="권장 신청 순서").get_by_role("listitem")).to_have_count(len(actions))
    else:
        assert not freshman_result["primary_timetable"] and freshman_result["validation_status"] != "VERIFIED_STRATEGY"
    evidence.mark("registration", "freshman_strategy_returns_ordered_actions_or_scoped_empty_result")

    mileage = section(page, "재학생 마일리지 배분")
    mileage.get_by_text("마일리지 배분 계획 만들기", exact=True).click()
    mileage.get_by_label("마일리지 학기").fill("2026-2")
    mileage.get_by_label("배분 필수 학정번호").fill("ECO1101")
    mileage.get_by_label("마일리지 목표 학점").fill("3")
    mileage.get_by_label("마일리지 최대 학점").fill("3")
    points = request(page, "/mileage-strategy/availability",
                     mileage.get_by_role("button", name="배분 가능 여부 및 총량 확인").click, method="POST")
    assert points["target_term"] == "2026-2" and points["allocations"] == {}
    budget = points["mileage_budget"]
    assert budget is None or type(budget) is int and budget >= 0
    expect(mileage.get_by_label("마일리지 배분 결과")).to_contain_text(f"가용 {budget if budget is not None else '미확인'}점")
    evidence.mark("registration", "mileage_preview_respects_available_points_and_does_not_register")
