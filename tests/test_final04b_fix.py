"""Regressions for the operational graduate planning paths."""

from decimal import Decimal

from apps.api.graduation_engine import CourseFact, Rule, evaluate_rule
from apps.api.personal_roadmap import independent_check, personal_roadmap
from apps.api.roadmap_inputs import candidate_catalogue
from apps.api.roadmap_solver import Goal, optimize
from tests.test_personal_roadmap import catalogue, observed, profile, request, term


def test_other_department_history_can_supply_a_future_candidate():
    row = observed("UCB1107", "2026-2") | {"department": "UC", "category": "대학교양"}
    evidence = catalogue(row)
    evidence["courses"]["UCB1107"]["department"] = "UC"
    options, _ = candidate_catalogue(evidence, request(term("2027-2")), ["2027-2"], set(), set())
    assert len(options) == 1 and options[0].evidence == "LIMITED_EVIDENCE"


def test_area_balances_preserve_partial_credit_before_another_course_is_planned():
    rule = Rule(id="areas", label="영역", kind="area", source="synthetic",
                minimum_area_credits=3, target=2)
    row = CourseFact(id="half", course_code="UCB1107", term="2026-2", status="completed", grade="P",
                     credits=Decimal("1.5"), area="문학과예술")
    report = evaluate_rule(rule, [row], [row], {}, (), {})
    assert report["current"] == "0"
    assert report["area_balances"] == {"문학과예술": "1.5"}


def test_chapel_can_count_again_in_another_term_without_duplicate_same_term():
    terms = ["2026-1", "2026-2"]
    bounds = {key: {"effective": Decimal(18), "desired": None, "mode": "regular"} for key in terms}
    settings = request(*(term(key) for key in terms))
    options, _ = candidate_catalogue(catalogue(
        *(observed("YCA1001", key) | {"category": "채플", "credits": 0} for key in terms),
    ), settings, terms, set(), set())
    goal = Goal("chapel", 2, {row.course.id: 1 for row in options}, "course")
    result = optimize(options, bounds, [goal], settings, (), set(), {}, "earliest", full=True)
    assert len(result["selected"]) == 2
    assert independent_check(options, result["selected"], bounds, settings, set(), (), {})[0]


def test_unobserved_season_is_not_a_proven_hard_zero():
    settings = request(term("2026-3", mode="summer"), term("2026-2", mode="leave"))
    result = personal_roadmap(profile(), catalogue(observed("ECO1103", "2026-2")), settings)
    assert result["target_feasibility"]["status"] == "DATA_UNAVAILABLE"
    assert result["term_limits"]["2026-3"]["capacity_status"] == "DATA_UNAVAILABLE"



def test_mileage_outcome_accepts_section_mapping():
    from apps.api.planning_outcome import planning_outcome

    result = planning_outcome("mileage_strategy", {"result": {
        "status": "CONDITIONAL_STRATEGY",
        "allocations": {"section": 12},
        "sections": {"section": {"registration_eligibility": {
            "status": "UNKNOWN", "missing_sources": ["major_scope"],
        }}},
    }}, {})
    assert result["execution_status"] == "SUCCEEDED"
    assert result["plan_status"] == "CONDITIONAL"
    assert result["missing_sources"] == ["actual_allocation_result", "major_scope"]


def test_missing_official_bid_cap_is_data_unavailable_for_required_course():
    from apps.api.planning_outcome import planning_outcome

    result = {
        "validation_status": "NO_FEASIBLE_BID",
        "missing_required": [{"code": "ECO1101", "reasons": ["no_official_section_bid_cap"]}],
        "violations": [{"code": "required_courses_missing"}],
        "sections": {
            "required": {"course": "ECO1101", "status": "CAP_UNVERIFIED"},
            "other": {"course": "ECO1102", "status": "CONDITIONAL"},
        },
    }
    outcome = planning_outcome("mileage_strategy", {"result": result}, {})
    assert outcome["plan_status"] == "DATA_UNAVAILABLE"
    assert outcome["missing_sources"] == ["official_section_mileage_cap"]
    assert not outcome["generated"]

    result["sections"]["known"] = {"course": "ECO1101", "status": "CONDITIONAL"}
    outcome = planning_outcome("mileage_strategy", {"result": result}, {})
    assert outcome["plan_status"] == "INFEASIBLE"
    assert "official_section_mileage_cap" not in outcome["missing_sources"]
