from decimal import Decimal

from apps.api.course_rules import Prerequisite
from apps.api.personal_roadmap import personal_roadmap, profile_state, revalidate_plan
from apps.api.roadmap_inputs import PersonalRoadmapRequest, candidate_catalogue
from apps.api.roadmap_solver import CrossLimit, Goal, optimize

MICRO_PREREQUISITE = {
    "key": "synthetic-micro-prerequisite", "state": "verified", "strength": "required", "covers": True,
    "dimension": "prerequisites", "condition": {"fact": "completed", "has": "ECO1103"},
    "failure": "prerequisite_missing", "source": {"id": "fixture", "locator": "synthetic official rule"},
}


def observed(code, term, *, section="01", state="open", campus="sinchon", rules=()):
    return {"id": f"{code}:{term}:{section}:{campus}", "course_code": code, "name": code,
            "term": term, "campus": campus, "department": "ECON", "credits": 3, "category": "전선",
            "status": state, "eligible_for_selection": state == "open",
            "section": section, "lab": "00", "registration_rules": rules}


def catalogue(*rows):
    return {"sections": list(rows), "latest": "2026-2", "terms": ["2024-2", "2025-2", "2026-2"],
            "courses": {row["course_code"]: {"level": int(row["course_code"][3]), "department": "ECON"}
                        for row in rows}}


def profile(*facts, cohort=2025):
    return {"cohort": cohort, "major_type": "single", "courses": list(facts), "certifications": [],
            "incomplete_records": 0}


def term(term, cap=18, mode="regular"):
    return {"term": term, "cap": cap, "mode": mode}


def request(*terms, **kwargs):
    return PersonalRoadmapRequest(target_term=terms[-1]["term"], terms=list(terms), **kwargs)


def test_observed_closure_and_future_pattern_count_terms_and_split_official_prerequisite():
    source = catalogue(observed("ECO2102", "2024-2"), observed("ECO2102", "2025-2"),
                       observed("ECO2102", "2026-2", state="cancelled"),
                       observed("ECO2102", "2026-2", section="02"),
                       observed("ECO2102", "2026-2", section="03", rules=(MICRO_PREREQUISITE,)))
    settings = request(term("2026-2"), term("2027-2"))
    options, evidence = candidate_catalogue(source, settings, ["2026-2", "2027-2"], set(), set())
    offered = [row for row in options if row.course.term == "2026-2"]
    assert len(offered) == 2
    assert {row.course.prerequisites for row in offered} == {(), ("ECO1103",)}
    assert all(":01:" not in key for row in offered for key in row.section_ids)
    future = next(row for row in options if row.course.term == "2027-2")
    assert future.evidence == "HISTORICALLY_SUPPORTED" and not future.section_ids
    assert future.observed_open_terms == 3 and not future.course.prerequisites
    assert evidence["ECO2102"]["offers"]["2026-2"]["cancelled_sections"] == 1


def test_pending_total_distinct_from_identified_credit_and_completed_credit():
    rows = (
        {"id": "a", "course_code": "ECO1103", "term": "2025-1", "credits": "3", "grade": "F", "status": "failed"},
        {"id": "b", "course_code": "ECO1104", "term": "2025-2", "credits": "0.5", "grade": "P", "status": "completed"},
        {"id": "c", "course_code": "ECO2101", "term": "2026-2", "credits": "3", "status": "in_progress"},
    )
    state = profile_state(profile(*rows), request(term("2027-1"), portal_pending_total="18.5"))
    totals, earned, blocked = state[4:7]
    assert (totals["confirmed"], totals["identified_pending_credits"], totals["unidentified_pending_credits"]) == (
        Decimal("0.5"), Decimal(3), Decimal("15.5")
    )
    assert totals["expected_if_all_reported_pass"] == Decimal(19)
    assert "ECO1103" not in earned and "ECO2101" in blocked


def test_prerequisite_same_term_conflict_and_leave_stays_hard():
    settings = request(term("2026-2"), term("2027-1", mode="leave"), term("2027-2"), required={"ECO2102"},
                       campus_only="sinchon")
    source = catalogue(observed("ECO2102", "2026-2", section="03", rules=(MICRO_PREREQUISITE,)),
                       observed("ECO1103", "2025-2"))
    result = personal_roadmap(profile(), source, settings)
    assert result["alternatives"]
    for plan in result["alternatives"]:
        listing = {row["term"]: {course["code"] for course in row["courses"]} for row in plan["terms"]}
        assert not listing["2027-1"]
        assert "ECO2102" not in listing["2026-2"]
        assert "ECO2102" in listing["2027-2"]
    assert personal_roadmap(profile(), source, settings.model_copy(update={"excluded": frozenset({"ECO2102"})}))[
        "reasons"
    ] == ["required_excluded"]


def test_distinct_plans_stay_partial_and_recheck_refuses_closed_section():
    settings = request(term("2026-2", 18), term("2027-2", 18), term("2028-2", 18),
                       term("2029-2", 18), term("2030-2", 18), term("2031-2", 18), term("2032-2", 18),
                       required={"ECO1003"})
    source = catalogue(observed("ECO1003", "2026-2"), observed("ECO1103", "2026-2"))
    data = personal_roadmap(profile(), source, settings)
    choices = [{(t["term"], row["code"]) for t in plan["terms"] for row in t["courses"]} for plan in data["alternatives"]]
    assert len(choices) == len({frozenset(choice) for choice in choices}) > 1
    assert all(plan["status"] == "PARTIAL_PLAN" and not plan["estimated_graduation_term"] for plan in data["alternatives"])
    first = next(item for item in data["alternatives"] if item["terms"][0]["courses"])
    closed = catalogue(observed("ECO1003", "2026-2", state="cancelled"),
                       observed("ECO1103", "2026-2", state="cancelled"))
    assert revalidate_plan(profile(), closed, settings, first)["status"] == "requires_replanning"
    assert all("code" not in slot for slot in first["unassigned"])


def test_verified_prerequisites_cycles_and_unproven_solver_time_limit():
    settings = request(term("2027-1"), required={"ECO2102"})
    source = catalogue(observed("ECO2102", "2026-2"))
    rules = [Prerequisite(course="ECO2102", predecessor="ECO1103", kind="required", evidence="fixture", verified=True),
             Prerequisite(course="ECO1103", predecessor="ECO2102", kind="required", evidence="fixture", verified=True)]
    assert personal_roadmap(profile(), source, settings, prerequisites=rules)["reasons"] == ["prerequisite_cycle"]
    timed = optimize([], {"2027-1": {"effective": Decimal(18), "desired": None}}, [], settings,
                     (), set(), {}, "earliest", full=False, seconds=0)
    assert timed["status"] == "UNKNOWN" and timed["selected"] is None and not timed["optimal"]


def test_recognition_budget_limits_credits_without_forbidding_taking_the_courses():
    codes = {"BIZ1101", "BIZ3108", "BIZ2119"}
    settings = request(term("2026-2"), required=codes)
    source = catalogue(*(observed(code, "2026-2") for code in sorted(codes)))
    options, _ = candidate_catalogue(source, settings, ["2026-2"], set(), set())
    amounts = {row.course.id: 300 for row in options}
    goal = Goal("major_electives", 900, amounts, "credit")
    ceiling = CrossLimit(600, 2, {key: (300, True) for key in amounts}, frozenset({"major_electives"}))
    terms = {"2026-2": {"effective": Decimal(18), "desired": None}}
    full = optimize(options, terms, [goal], settings, (), set(), {}, "earliest", full=True, ceilings=(ceiling,))
    assert full["status"] == "INFEASIBLE" and full["selected"] is None
    partial = optimize(options, terms, [goal], settings, (), set(), {}, "earliest", full=False, ceilings=(ceiling,))
    assert partial["selected"] == set(amounts)
