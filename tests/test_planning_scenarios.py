import json
from io import BytesIO

import pytest
from openpyxl import Workbook

from apps.api.course_rules import Prerequisite, offering_pattern, prerequisite_report
from apps.api.enrollment import (
    FirstComeChoice,
    Group,
    HistoricalResult,
    MileageChoice,
    MileagePolicy,
    compare_ties,
    normalize_history,
    optimize_mileage,
    recommend_first_come,
    valid_mileage,
)
from apps.api.planning import (
    RoadmapRequest,
    TimetableRequest,
    roadmap,
    timetable,
    valid_roadmap,
    valid_timetable,
)
from apps.api.planning_routes import AuditedRoadmapRequest, optimize_roadmap
from apps.api.recommendation import CourseSignals, rank_courses
from apps.api.yonsei_enrollment_policy import (
    TieApplicant,
    commerce_policy,
    freshman_workflow,
    rank_yonsei_ties,
)
from collectors.yonsei.room_capacity import (
    quota_history,
    read_capacity_fixture,
    review_room_capacity,
)


def test_roadmap_order_caps_future_and_unknown():
    pytest.importorskip("ortools")
    configuration = RoadmapRequest.model_validate({
        "terms": [{"term": "2027-1", "cap": 3}, {"term": "2027-2", "cap": 3}],
        "courses": [
            {"id": "intro", "code": "SYN1001", "term": "2027-1", "offered": "verified", "credits": 3},
            {"id": "early", "code": "SYN2001", "term": "2027-1", "offered": "verified", "credits": 3,
             "prerequisites": ["SYN1001"]},
            {"id": "late", "code": "SYN2001", "term": "2027-2", "offered": "projected", "credits": 3,
             "prerequisites": ["SYN1001"], "category": "major", "level": 2},
        ],
        "required": ["SYN2001"], "minimum_credits": 6,
        "choices": [{"codes": ["SYN1001", "SYN1002"], "minimum": 1}],
        "requirements": [{"category": "major", "levels": [2], "credits": 3}],
    })
    result = roadmap(configuration)
    assert result["status"] == "projected" and result["selections"] == ["intro", "late"]
    assert valid_roadmap(configuration, result["selections"])
    assert not valid_roadmap(configuration, ["intro", "early"])
    assert roadmap(configuration.model_copy(update={"terms": configuration.terms[:1]}))["status"] == "infeasible"
    assert roadmap(configuration.model_copy(update={"unresolved_requirements": True}))["status"] == "requirements_unresolved"


def test_cancelled_sections_are_excluded_from_planning_scenarios():
    closed, opened = "SYN1001-01-00", "SYN1001-02-00"
    course = {"mapping_approved": True, "aggregate": {"rating": 99}}
    assert [row["key"] for row in rank_courses([
        CourseSignals(key=closed, status="cancelled", **course), CourseSignals(key=opened, **course),
    ], "2026-2")] == [opened]

    choices = [
        FirstComeChoice(section=closed, course="SYN1001", capacity=50, eligible=True, priority=100,
                        loss=100, status="cancelled"),
        FirstComeChoice(section=opened, course="SYN1001", capacity=20, eligible=True, priority=10, loss=10),
    ]
    workflow = {"year": 1, "term": "2026-2", "stages": {"registration": False}}
    first_come = recommend_first_come(choices, year=1, term="2026-2", stage="registration", workflow=workflow)
    assert [(row["section"], row["alternatives"]) for row in first_come["sections"]] == [(opened, [])]

    pytest.importorskip("ortools")
    planned = RoadmapRequest.model_validate({
        "terms": [{"term": "2026-2", "cap": 3}, {"term": "2027-1", "cap": 3}],
        "courses": [
            {"id": closed, "code": "SYN1001", "term": "2026-2", "offered": "verified", "credits": 3,
             "status": "cancelled", "preference": 100},
            {"id": "later", "code": "SYN1001", "term": "2027-1", "offered": "projected", "credits": 3},
        ],
        "required": ["SYN1001"],
        "minimum_credits": 3,
    })
    assert roadmap(planned)["selections"] == ["later"]
    assert not valid_roadmap(planned, [closed])

    policy = MileagePolicy(budget=10, maximum_courses=1, maximum_credits=300, full_cap=10, maximum_full_cap=1)
    mileage = [
        MileageChoice(section=closed, course="SYN1001", cap=10, minimum=1, credits=300,
                      priority=100, status="cancelled"),
        MileageChoice(section=opened, course="SYN1001", cap=10, minimum=1, credits=300, priority=10),
    ]
    result = optimize_mileage(mileage, policy)
    assert result["allocation"] == {opened: 1}
    assert result["unknown_cutoff"] == [opened]
    assert not valid_mileage(mileage, {closed: 1}, policy)


def test_roadmap_checks_selected_scenario_against_the_applicable_academic_rules():
    pytest.importorskip("ortools")

    class AuthenticatedStore:
        def request(self, method, path, *, bearer):
            assert (method, path, bearer) == ("GET", "/auth/v1/user", "fixture")

    codes = ("ECO2102", "ECO2101", "BIZ2120", "BIZ2121")
    scenario = {
        "terms": [{"term": "2027-1", "cap": 12}],
        "courses": [{"id": code, "code": code, "term": "2027-1", "offered": "projected", "credits": 3} for code in codes],
        "required": codes, "minimum_credits": 12,
        "academic_audit": {"cohort": 2025, "academic_route": "micro_major", "courses": []},
    }
    request = AuditedRoadmapRequest.model_validate(scenario)
    outcome = json.loads(optimize_roadmap(request, "fixture", AuthenticatedStore()).body)["data"]["result"]
    assert outcome["status"] == "projected"
    check = outcome["academic_review"]
    assert check["status"] == "meets_if_passed" and check["academic_route"] == "micro_major"
    assert check["rule_version"].endswith("-adopted")
    assert check["remaining_requirements"] == []

    scenario["academic_audit"]["academic_route"] = "regular_single"
    request = AuditedRoadmapRequest.model_validate(scenario)
    regular = json.loads(optimize_roadmap(request, "fixture", AuthenticatedStore()).body)["data"]["result"]["academic_review"]
    assert regular["status"] == "requirements_remaining"
    assert "total" in regular["remaining_requirements"]
    assert "minor_total_conflict" not in regular["review_requirements"]

    scenario["academic_audit"]["academic_route"] = "minor"
    request = AuditedRoadmapRequest.model_validate(scenario)
    minor = json.loads(optimize_roadmap(request, "fixture", AuthenticatedStore()).body)["data"]["result"]["academic_review"]
    assert minor["status"] == "review_required"
    assert minor["review_requirements"] == ["minor_overlap"]


def test_timetable_keeps_video_travel_exam_and_lab_constraints():
    pytest.importorskip("ortools")
    classes = [
        {"id": "a", "course": "A", "credits": 3, "meetings": [
            {"day": 0, "start": 500, "end": 550, "mode": "campus", "campus": "sinchon"},
            {"day": 1, "start": 800, "end": 850, "mode": "exam", "date": "2026-12-01"}]},
        {"id": "travel", "course": "B", "credits": 3, "preferred": 99,
         "meetings": [{"day": 0, "start": 560, "end": 605, "mode": "campus", "campus": "international"}]},
        {"id": "exam", "course": "B", "credits": 3, "preferred": 99,
         "meetings": [{"day": 1, "start": 820, "end": 900, "mode": "exam", "date": "2026-12-01"}]},
        {"id": "restricted", "course": "B", "credits": 3, "preferred": 99,
         "meetings": [{"day": 4, "start": 500, "end": 560, "mode": "video_restricted"}]},
        {"id": "cancelled", "course": "B", "credits": 3, "preferred": 99, "status": "cancelled",
         "meetings": [{"day": 0, "start": 500, "end": 560, "mode": "video_free"}]},
        {"id": "incomplete_bundle", "course": "B", "credits": 3, "preferred": 99, "lab_required": True,
         "meetings": [{"day": 0, "start": 500, "end": 560, "mode": "video_free"}]},
        {"id": "free", "course": "B", "credits": 3, "lab_required": True, "lab": "01",
         "meetings": [{"day": 0, "start": 500, "end": 560, "mode": "video_free"}]},
    ]
    request = TimetableRequest(sections=classes, target=6, maximum=6, free_days={4}, required={"A", "B"}, travel_minutes=60)
    result = timetable(request)
    assert result["sections"] == ["a", "free"]
    assert valid_timetable(request, result["sections"])
    assert all(not valid_timetable(request, ["a", row["id"]]) for row in classes[1:-1])


def test_prerequisite_updates_use_verified_substitution_and_detect_cycles():
    row = Prerequisite(course="B", predecessor="A", kind="required", verified=True, evidence="synthetic:01")
    assert prerequisite_report([row], {"B": "2027-1"}, {"EQ"}, substitutions={"A": {"EQ"}})["state"] == "ok"
    assert prerequisite_report([row], {"A": "2027-1", "B": "2027-1"}, set())["state"] == "requires_review"
    reversed_rule = row.model_copy(update={"course": "A", "predecessor": "B"})
    assert prerequisite_report([row, reversed_rule], {}, set())["state"] == "conflict"
    assert offering_pattern(["2026-2"], audited_terms=["2026-2"])["status"] == "unknown"


def test_historical_quota_groups_and_small_cells_are_not_exposed():
    result = HistoricalResult(term="2026-2", section="SYN1001-01-00", stage="registration", cap=12,
                              quota={"kind": "year", "key": "1", "capacity": 10},
                              applicants=12, minimum_bid=1, cutoff=9, tied_success=2, tied_failure=6,
                              observed_at="2026-11-30T11:00:00+09:00")
    normalized = normalize_history([result, result])
    assert len(normalized) == 1
    assert normalized[0]["minimum_bid"] == 1 and normalized[0]["cutoff"] == 9
    assert normalized[0]["tied_success"] is None and normalized[0]["tied_failure"] == 6
    assert normalize_history([result.model_copy(update={"applicants": 3})])[0]["cutoff"] is None
    with pytest.raises(ValueError, match="disabled"):
        normalize_history([result], live=True)


def test_first_come_separates_current_unknown_zero_and_stale_potential_demand():
    base = FirstComeChoice(section="a", course="A", capacity=10, potential_demand=9, demand_term="2026-2",
                           demand_stage="registration", observed_at="2026-11-30T02:00:00Z",
                           eligible=True, priority=10, loss=10)
    choices = [base, base.model_copy(update={"section": "b", "capacity": 0}),
               base.model_copy(update={"section": "c", "capacity": None}),
               base.model_copy(update={"section": "d", "demand_term": "2025-2"}),
               base.model_copy(update={"section": "e", "potential_demand": 11})]
    workflow = {"year": 1, "term": "2026-2", "stages": {"registration": False, "adjustment": True}}
    result = recommend_first_come(choices, year=1, term="2026-2", stage="registration", workflow=workflow)
    assert {row["section"]: row["risk"] for row in result["sections"]} == {
        "a": "potential_under_capacity", "b": "no_seats", "c": "capacity_unknown",
        "d": "demand_unknown", "e": "potential_over_capacity",
    }
    assert recommend_first_come(choices, year=2, term="2026-2", stage="registration",
                                workflow=workflow)["status"] == "unsupported_scope"


def test_rooms_xlsx_reports_same_day_conflict_and_official_group_overlap():
    book = Workbook()
    for values in [
        ("room", "as_of", "kind", "value", "lower", "upper"),
        ("I자 A201", "2026-11-30", "physical_seats", 80, None, None),
        ("I자A201", "2026-11-30", "physical_seats", 90, None, None),
        ("I자A201", "2026-11-29", "room_capacity", 100, None, None),
    ]:
        book.active.append(values)
    file = BytesIO()
    book.save(file)
    observations = read_capacity_fixture(file, "synthetic:H")
    report = review_room_capacity(observations)
    assert [row["state"] for row in report] == ["observed", "conflict"]
    base = ("2026-2", "SYN1001-01-00", "registration", "2026-11-30T02:00:00Z")
    quotas = quota_history([(*base, Group(kind="all", capacity=100)),
                            (*base, Group(kind="year", key="1", capacity=20)),
                            (*base, Group(kind="department", key="ECO", capacity=30))])
    assert [row["official_capacity"] for row in quotas] == [100, 30, 20]


def test_mileage_cap_12_single_full_cap_and_deterministic_ties():
    pytest.importorskip("ortools")
    policy = MileagePolicy(budget=72, maximum_courses=6, maximum_credits=1800, maximum_full_cap=1, full_cap=36)
    offers = [MileageChoice(section="a", course="A", cap=36, minimum=36, credits=300, priority=100, required=True),
              MileageChoice(section="b", course="B", cap=36, minimum=36, credits=300, priority=90),
              MileageChoice(section="c", course="C", cap=12, minimum=12, credits=300, priority=80, required=True)]
    result = optimize_mileage(offers, policy)
    assert result["allocation"] == {"a": 36, "c": 12}
    assert valid_mileage(offers, result["allocation"], policy)
    assert not valid_mileage(offers, {"a": 36, "b": 36, "c": 12}, policy)
    assert not valid_mileage(offers, {"a": 36, "c": 13}, policy)
    assert optimize_mileage(offers, policy.model_copy(update={"budget": 40}))["status"] == "infeasible"
    ties = [{"id": "syn-a", "same": 1, "major": 0}, {"id": "syn-b", "same": 1, "major": 1},
            {"id": "syn-c", "same": 1, "major": 1}]
    assert compare_ties(ties, ["same", "major"], seed=3) == compare_ties(ties[::-1], ["same", "major"], seed=3)
    assert compare_ties(ties, ["same", "major"], seed=3)["order"][-1] == "syn-a"


def test_public_seoul_2026_2_rule_scope_and_ratio_caps():
    assert freshman_workflow("2026-2", 1)["stages"] == {"freshman_window": True}
    assert freshman_workflow("2027-1", 1) is None
    config = {"term": "2026-2", "progression_year": 2, "college_code": "commerce_economics",
              "maximum_credits": 1800, "maximum_courses": 8}
    policy = commerce_policy(**config)
    assert (policy.budget, policy.full_cap, policy.maximum_full_cap, policy.maximum_courses) == (72, 36, 1, 8)
    assert commerce_policy(**{**config, "progression_year": 1}) is None
    base = {"id": "syn-aa", "mileage": 12, "special_education": False, "major_priority": False,
            "courses": 8, "credit_exempt_courses": 2, "graduation_application": False, "first_attempt": True,
            "total_credits": 150, "graduation_credits": 126, "previous_credits": 20, "previous_limit": 18}
    lesser = TieApplicant(**{**base, "id": "syn-bb", "courses": 7, "previous_credits": 18})
    greater = TieApplicant(**{**base, "id": "syn-cc", "major_priority": True, "previous_credits": 10})
    result = rank_yonsei_ties([TieApplicant(**base), lesser, greater], term="2026-2", seed=3)
    assert result["order"] == ["syn-cc", "syn-aa", "syn-bb"]
