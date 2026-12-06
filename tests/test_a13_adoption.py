from decimal import Decimal

from apps.api import a13_adopted
from apps.api.a13_adopted import (
    ROUTE_TYPES,
    RecognitionScope,
    adopted_audit,
    bundle,
    liberal_catalog,
)
from apps.api.credit_engine import calculate_credits
from apps.api.graduation_engine import CourseFact
from scripts.adopt_a13 import select_revision
from scripts.build_liberal_catalog import link_titles


def fact(code, **overrides):
    fields = {"id": code, "course_code": code, "term": "2025-2", "status": "completed",
              "credits": 3, "grade": "A0", "institution": "yonsei", "category": "전공선택"}
    return CourseFact.model_validate({**fields, **overrides})


def nodes(report):
    def walk(node):
        yield node
        for child in node["children"]:
            yield from walk(child)
    return {node["id"]: node for node in walk(report["assessment"])}


def test_revision_precedence_and_equal_date_conflict():
    def version(sheet, revision, date=None, fingerprint=None):
        return {"sheet": sheet, "revision": revision, "date": date, "fingerprint": fingerprint or str(sheet)}
    assert select_revision([version(1, 0), version(2, 2), version(3, 3)])["sheet"] == 3
    assert select_revision([version(1, 2, "2026-01-01"), version(2, 1, "2026-06-01")])["sheet"] == 2
    assert select_revision([version(1, 2, "2026-01-01"), version(2, 2, "2026-06-01")])["sheet"] == 2
    assert select_revision([version(1, 2, "2026-06-01"), version(2, 2, "2026-06-01")]) is None
    assert len(bundle()["versions"]) == 21
    assert bundle()["families"]["economics_secondary_double"]["selected"] == 11


def test_all_adopted_packs_expose_reusable_rule_conditions():
    packs = bundle()["packs"]
    assert len(packs) == 19
    assert {item["route"] for item in packs} == ROUTE_TYPES.keys()
    for item in packs:
        route = item["route"]
        for cohort in {item["first"], item["last"]}:
            report = adopted_audit([], cohort=cohort, major_type=ROUTE_TYPES[route], route=route)
            assert report["academic_route"] == route
            assert report["cohort_range"] == [item["first"], item["last"]]
            assert all("conditions" in node and "source_locator" in node for node in nodes(report).values())
            assert report["confirmed_status"] != "met"


def test_transcript_liberal_abbreviations_do_not_imply_area_or_specific_course():
    report = adopted_audit([fact("SYN1001", category="공기"), fact("SYN1002", category="필교")],
                           cohort=2025, major_type="single")
    requirements = nodes(report)
    assert requirements["liberal"]["current"] == "6"
    assert requirements["areas"]["current"] == requirements["writing"]["current"] == "0"


def test_credit_trace_follows_actual_assessment_and_keeps_original_category():
    courses = [
        fact("SYN1001", category="대교", area="정보와기술"),
        fact("ECO1103", category="전선"),
        fact("SYN1002", category="교양", status="replaced"),
        fact("ECO1003", category="전기"),
        fact("ECO1105", category="전기"),
    ]
    report = adopted_audit(courses, cohort=2025, major_type="single", include_trace=True)
    traces = {row["course_code"]: row for row in report["credit_trace"]}
    assert traces["ECO1103"]["original_category"] == "전선"
    assert traces["ECO1103"]["normalized_category"] == "전공기초"
    assert traces["SYN1002"]["decision"] == "replaced"
    assert traces["SYN1002"]["rules"] == []
    assert "areas" in {rule["id"] for rule in traces["SYN1001"]["rules"]}
    assert sum(Decimal(rule["confirmed"]) for row in traces.values() for rule in row["rules"]
               if rule["id"] == "major") == Decimal(nodes(report)["major"]["current"])
    assert "credit_trace" not in adopted_audit(courses, cohort=2025, major_type="single")


def test_economics_major_uses_own_courses_and_approved_outside_credit():
    courses = [
        fact("ECO3001", category="전선"),
        fact("SYN3001", category="전선"),
        fact("SYN3002", category="전필", grade="S"),
        fact("SYN3003", category="전기", grade="U", status="not_passed"),
        fact("SYN3004", category="대교", area="인간과역사"),
        fact("SYN3005", category="전선", grade=None, status="in_progress"),
        fact("BIZ1101", category="전선"),
        fact("STA1002", category="전선"),
        fact("STA3001", category="전선"),
    ]
    report = adopted_audit(courses, cohort=2025, major_type="single", include_trace=True)
    requirements = nodes(report)
    assert requirements["major"]["current"] == requirements["major"]["projected"] == "9"
    assert requirements["major_electives"]["current"] == "6"
    assert requirements["liberal"]["current"] == "3"
    assert requirements["total"]["current"] == "21"
    traces = {row["course_code"]: row for row in report["credit_trace"]}
    for code in ("SYN3001", "SYN3002", "SYN3003", "SYN3005", "STA3001"):
        trace = traces[code]
        assert trace["original_category"].startswith("전")
        assert trace["normalized_category"] == "일반선택"
        assert all(rule["id"] not in {"major", "major_electives", "liberal"} for rule in trace["rules"])
    assert traces["SYN3002"]["earned"] == "3"
    assert traces["SYN3003"]["earned"] == "0"
    assert traces["BIZ1101"]["normalized_category"] == "전공선택"
    assert traces["STA1002"]["normalized_category"] == "전공기초"


def test_official_rc101_identity_counts_without_qualifying_as_a_liberal_area():
    courses = [fact("UCR1007", category="RC", credits=1, area="정보와기술"),
               fact("UCR9999", category="RC", credits=3, area="정보와기술"),
               fact("SYN1001", category="공기", credits=3, area="정보와기술")]
    requirements = nodes(adopted_audit(courses, cohort=2025, major_type="single"))
    assert requirements["liberal"]["current"] == "4"
    assert requirements["rc"]["current"] == "1"
    assert requirements["areas"]["current"] == "0"


def test_official_catalogue_resolves_ambiguous_categories_only_for_matching_enrollment_year():
    code = next(code for code, entry in liberal_catalog()["courses"].items()
                if entry["category"] == "자율선택")
    appropriate = fact(code, category="학선", term="2025-2", area="정보와기술")
    report = adopted_audit([appropriate], cohort=2025, major_type="single", include_trace=True)
    assert nodes(report)["liberal"]["current"] == "3"
    assert nodes(report)["areas"]["current"] == "0"
    assert report["credit_trace"][0]["category_source"].startswith("A06")
    later = appropriate.model_copy(update={"term": "2026-1"})
    assert nodes(adopted_audit([later], cohort=2025, major_type="single"))["liberal"]["current"] == "0"


def test_following_year_catalogue_requires_matching_code_and_title_and_only_sets_category(monkeypatch):
    monkeypatch.setattr(a13_adopted, "liberal_catalog_2026", lambda: {
        "source": "A07", "year": 2026, "sha256": "b" * 64,
        "identity_source": {"source": "A06", "year": 2025, "sha256": "a" * 64},
        "courses": {"SYN1001": {"title": "합성과목", "identity_page": 414, "page": 196, "category": "대학교양"}},
    }, raising=False)
    course = fact("SYN1001", course_name="합성 과목", category="학필", term="2026-1")
    report = adopted_audit([course], cohort=2025, major_type="single", include_trace=True)
    assert nodes(report)["liberal"]["current"] == "3"
    assert nodes(report)["areas"]["current"] == "0"
    assert report["credit_trace"][0]["category_source"] == "A07 2026 대학요람 PDF 196쪽 · A06 PDF 414쪽 학정번호"
    for update in ({"course_name": None}, {"course_name": "다른 제목"}, {"category": "전필"}, {"term": "2027-1"},
                   {"course_code": "SYN1002"}, {"institution": "prior_university"}):
        adjusted = course.model_copy(update=update)
        report = adopted_audit([adjusted], cohort=2025, major_type="single")
        assert nodes(report)["liberal"]["current"] == "0"


def test_linked_catalogue_rejects_ambiguous_titles_and_conflicting_categories():
    identity = {
        "SYN1001": {"title": "duplicate", "category": "대학교양", "page": 414},
        "SYN1002": {"title": "duplicate", "category": "대학교양", "page": 415},
        "SYN1003": {"title": "conflict", "category": "대학교양", "page": 416},
        "SYN1004": {"title": "unique", "category": "대학교양", "page": 417},
    }
    publication = {
        "duplicate": {("대학교양", 196)},
        "conflict": {("대학교양", 196), ("자율선택", 197)},
        "unique": {("대학교양", 197)},
    }
    assert link_titles(identity, publication) == {
        "SYN1004": {"title": "unique", "category": "대학교양", "identity_page": 417, "page": 197}
    }


def test_scope_cohort_and_adopted_minor_threshold():
    courses = [fact("ECO1003"), fact("ECO1001", category="대학교양", area="지역과세계")]
    earlier = nodes(adopted_audit(courses, cohort=2024, major_type="single"))
    later = nodes(adopted_audit(courses, cohort=2025, major_type="single"))
    assert "programming" not in earlier and later["programming"]["status"] == "met"
    assert earlier["major"]["current"] == "0"
    assert "english" not in earlier and "english" not in later
    assert later["liberal"]["current"] == "0"
    assert later["total"]["current"] == "6"
    assert adopted_audit([], cohort=2026, major_type="double")["status"] == "unsupported"
    assert adopted_audit([], cohort=2026, major_type="single", route="global_basic_education")["status"] == "unsupported"
    primary = adopted_audit([], cohort=2025, major_type="double", route="economics_primary_double")
    secondary = adopted_audit([], cohort=2025, major_type="double", route="economics_secondary_double")
    assert primary["rule_status"] == "ADOPTED" and not primary["rule_verified"]
    assert nodes(primary)["major"]["source_locator"].startswith("A13 시트 6 ")
    assert nodes(secondary)["major"]["source_locator"].startswith("A13 시트 11 ")
    minor = nodes(adopted_audit([], cohort=2025, major_type="minor"))
    assert "minor_total_conflict" not in minor
    assert minor["major"]["target"] == "21"
    assert minor["major"]["evidence_status"] == "ADOPTED"


def test_minor_requires_at_least_21_credits_and_checks_major_overlap():
    courses = [fact(code, major_overlap=False) for code in
               ("ECO1103", "ECO1104", "ECO2102", "ECO2101", "ECO3001", "ECO3002", "ECO3003")]
    courses.append(fact("ECO1001", major_overlap=True))
    courses.append(fact("STA3001", major_overlap=True))
    report = adopted_audit(courses, cohort=2025, major_type="minor")
    requirements = nodes(report)
    assert report["status"] == "met"
    assert requirements["major"]["current"] == requirements["major"]["target"] == "21"
    assert requirements["major"]["status"] == "met"
    assert requirements["major_electives"]["target"] == "9"
    assert "minor_overlap" not in requirements
    assert adopted_audit(courses[:6], cohort=2025, major_type="minor")["status"] == "unmet"
    above = courses + [fact("ECO3004", major_overlap=False)]
    assert adopted_audit(above, cohort=2025, major_type="minor")["status"] == "met"
    overlap_pending = [courses[0].model_copy(update={"major_overlap": None}), *courses[1:]]
    assert adopted_audit(overlap_pending, cohort=2025, major_type="minor")["status"] == "unknown"
    regular = adopted_audit(courses, cohort=2025, major_type="single")
    assert regular["status"] == "unmet"
    assert "minor_total_conflict" not in nodes(regular)


def test_degree_transfer_review_is_scoped_to_statistics_cross_recognition():
    scope = RecognitionScope(other_major="applied_statistics")
    eligible = [fact("ECO1003")]
    affected = adopted_audit(eligible, cohort=2025, major_type="transfer",
                             route="degree_transfer", recognition=scope)
    assert nodes(affected)["degree_transfer_cross_additional"]["evidence_status"] == "CONFLICT"
    for courses, cohort, recognition in (([], 2025, scope), (eligible, 2024, scope),
                                         ([fact("ECO1003", term="2021-1")], 2025, scope),
                                         (eligible, 2025, RecognitionScope(other_major="other"))):
        unaffected = adopted_audit(courses, cohort=cohort, major_type="transfer",
                                   route="degree_transfer", recognition=recognition)
        assert unaffected["status"] == "unmet"
        assert "degree_transfer_cross_additional" not in nodes(unaffected)


def test_cross_recognition_cap_and_institution_condition():
    courses = [fact("BIZ1101"), fact("BIZ3108"), fact("BIZ2119", institution="prior_university"), fact("ECO1103")]
    scope = RecognitionScope(other_major="business", designated_business_cross={row.course_code for row in courses})
    report = adopted_audit(courses, cohort=2025, major_type="double", route="economics_primary_double",
                           recognition=scope)
    applied = [row for row in report["recognitions"] if row["applied"]]
    assert len(applied) == 2 and sum(int(row["credits"]) for row in applied) == 6
    assert all(row["code"] != "BIZ2119" for row in report["recognitions"])
    assert nodes(report)["total"]["current"] == "12"
    old = adopted_audit([fact("BIZ1101", term="2021-1")], cohort=2024, major_type="single")
    assert nodes(old)["recognition_conflict"]["evidence_status"] == "CONFLICT"
    assert sum(row["applied"] for row in adopted_audit(courses, cohort=2025, major_type="single")["recognitions"]) == 2


def test_statistics_course_only_and_cap_keep_distinct_credit_totals():
    courses = [fact(code) for code in ("STA1002", "STA2105", "ECO1003", "STA3126")]
    scope = RecognitionScope(other_major="applied_statistics")
    report = adopted_audit(courses, cohort=2025, major_type="double", route="commerce_undecided",
                           recognition=scope)
    programming = next(row for row in report["recognitions"] if row["kind"] == "course_recognition")
    assert programming["credits"] == "0" and report["additional_statistics_elective_credits"] == 3
    assert report["recognized_statistics_credits"] == "6"
    assert nodes(report)["statistics_major"]["current"] == "9"
    assert nodes(report)["major"]["current"] == "9"
    assert nodes(report)["total"]["current"] == "12"
    assert nodes(report)["statistics_elective_credits"]["target"] == "21"
    single = adopted_audit([fact("STA3126")], cohort=2025, major_type="single")
    assert single["recognitions"][0]["kind"] == "credit_recognition"


def test_approved_calculus_waiver_and_statistics_substitution():
    courses = [fact("MAT1001"), fact("MAT2999"), fact("MAT2103")]
    pending = adopted_audit(courses, cohort=2025, major_type="single")
    assert nodes(pending)["calculus_approval"]["status"] == "unknown"
    scope = RecognitionScope(approved_calculus="MAT1001", approved_math_waiver="MAT2999")
    report = adopted_audit(courses, cohort=2025, major_type="double", route="economics_secondary_double",
                           recognition=scope)
    assert {"course_recognition", "waiver", "substitution"} == {row["kind"] for row in report["recognitions"]}
    assert report["additional_economics_elective_credits"] == "9"
    assert nodes(report)["statistics"]["status"] == "met"
    assert {row["needed_courses"][0] for row in nodes(report).values() if row["needed_courses"]}.isdisjoint(
        {"STA1002", "ECO1101"})
    assert calculate_credits(courses, 2025)["earned"] == "9"


def test_economics_math_two_replaces_economics_math_one_only_through_2024():
    reports = [adopted_audit([fact("ECO1102")], cohort=year, major_type="double",
                             route="economics_secondary_double") for year in (2024, 2025)]
    assert any(row.get("code") == "ECO1102" and row["status"] == "VERIFIED" for row in reports[0]["recognitions"])
    assert not reports[1]["recognitions"]
    requirements = nodes(reports[1]).values()
    assert any(row["label"] == "ECO1101" and row["needed_courses"] == ["ECO1101"] for row in requirements)
