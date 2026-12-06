from decimal import Decimal

from apps.api.academic_routes import goal_for_snapshot
from apps.api.credit_engine import Attempt, calculate_credits
from apps.api.personal_roadmap import profile_state
from tests.test_personal_roadmap import profile, request, term


def test_gpa_goal_reports_unresolved_attempts():
    rows = [{"id": str(i), "course_code": "SYN1001", "term": f"202{i}-1", "grade": "B0",
             "credits": 3, "status": "completed"} for i in (5, 6)]
    result = goal_for_snapshot({"cohort": 2025, "incomplete_records": 0, "courses": rows}, Decimal(4), Decimal(12))
    assert result["status"] == "UNVERIFIED_RECORDS"
    assert result["required_average"] is None


def test_retakes_must_have_a_chronological_record():
    original = Attempt(id="a", course_code="SYN1001", term="2026-2", credits=3, grade="B0",
                       status="completed", attempt_no=1)
    apparent = original.model_copy(update={"id": "b", "term": "2026-1", "attempt_no": 2, "retake": "counted"})
    report = calculate_credits([original, apparent], 2025)
    assert report["warnings"] == ["retake_unverified"]


def test_later_enrollment_cannot_reduce_earlier_graduation_gap():
    pending = {"id": "late", "course_code": "ECO1103", "term": "2027-2",
               "credits": "3", "category": "전기", "status": "in_progress"}
    _, _, _, _, totals, completed, *_ = profile_state(profile(pending), request(term("2027-1")))
    assert totals["identified_pending_credits"] == Decimal(3)
    assert totals["identified_assumed_earned"] == Decimal(0)
    assert "ECO1103" not in completed



def test_only_verified_effective_equivalence_replaces_a_different_code():
    from apps.api.credit_engine import CourseEquivalence

    original = Attempt(id="a", course_code="SYN1001", term="2025-2", credits=3, grade="A0",
                       status="completed", attempt_no=1)
    later = Attempt(id="b", course_code="SYN1002", term="2026-2", credits=4, grade="B0",
                    status="completed", attempt_no=2, retake="counted")
    relation = CourseEquivalence(original="SYN1001", replacement="SYN1002", from_term="2026-1",
                                 retake=True, status="VERIFIED", source="synthetic registrar")
    changed = calculate_credits([later, original], 2025, equivalences=[relation])
    assert (Decimal(changed["earned"]), Decimal(changed["gpa"])) == (4, 3)
    assert changed["entries"][0]["decision"] == "retake_excluded"
    assert changed["entries"][1]["equivalence_source"] == "synthetic registrar"
    for other in (relation.model_copy(update={"status": "UNVERIFIED"}),
                  relation.model_copy(update={"from_term": "2027-1"}),
                  relation.model_copy(update={"retake": False})):
        comparison = calculate_credits([original, later], 2025, equivalences=[other])
        assert Decimal(comparison["earned"]) == 7



def test_term_verified_leave_does_not_hide_other_future_terms():
    from apps.api.personal_roadmap import personal_roadmap
    from tests.test_personal_roadmap import catalogue, observed

    initial, future = "2026-2", "2027-1"
    student = profile() | {"academic_profile": {"registration_facts": {"term": initial, "academic_status": "leave"}}}
    source = catalogue(observed("ECO1103", initial), observed("ECO1103", "2026-1"))
    settings = request(term(initial), term(future))
    plan = personal_roadmap(student, source, settings)
    assert plan["term_limits"][initial]["effective"] == 0
    assert "verified_registration_inactive" in plan["term_limits"][initial]["issues"]
    assert plan["term_limits"][future]["effective"] == 18


def test_minimum_load_is_independently_rechecked():
    from apps.api.personal_roadmap import independent_check
    from apps.api.roadmap_inputs import candidate_catalogue
    from tests.test_personal_roadmap import catalogue, observed

    key = "2026-2"
    bounds = {key: {"effective": Decimal(6), "minimum": Decimal(3), "mode": "regular"}}
    settings = request(term(key))
    options, _ = candidate_catalogue(catalogue(observed("ECO1103", key)), settings, bounds, set(), set())
    empty, review = independent_check(options, (), bounds, settings, set(), (), {})
    assert not empty and review["issues"][0]["code"] == "hard_term_minimum_unmet"
    assert independent_check(options, [options[0].course.id], bounds, settings, set(), (), {})[0]
