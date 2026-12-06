import pytest

from apps.api.roadmap_search import search_roadmaps
from tests.test_final05_prep_fix import stub_job, stub_plan


def test_initial_search_returns_the_first_checked_complete_plan():
    calls = []

    def solve(strategy, seconds, **options):
        calls.append(options)
        return stub_job("first")

    plans, attempts, _, _, _ = search_roadmaps(
        solve, stub_plan, can_complete=True, warm_choices=(), deadline=9, clock=lambda: 0, alternatives=1,
    )
    assert len(plans) == len(calls) == 1
    assert attempts[0]["stage"] == "feasibility" and plans[0]["status"] == "CONDITIONAL_PLAN"


def test_initial_search_returns_a_checked_warm_plan_without_searching():
    def unexpected(*args, **kwargs):
        raise AssertionError("initial request must return the checked saved plan")

    plans, attempts, _, _, _ = search_roadmaps(
        unexpected, stub_plan, can_complete=True, warm_choices=((frozenset({"saved"}), "balanced"),),
        deadline=9, clock=lambda: 0, alternatives=1,
    )
    assert not attempts and plans[0]["search_stage"] == "revalidated"



def test_korean_credit_preference_exact_and_cap_remain_distinct():
    from apps.api.roadmap_personalization import RoadmapChanges, personalize
    from tests.test_personal_roadmap import request, term

    base = request(term("2027-1"), term("2027-2"), required={"ECO2101"})
    soft, scope = personalize(base, RoadmapChanges(), "매 학기 15학점 정도 듣고 싶다")
    assert [(row.desired, row.cap, row.minimum) for row in soft.terms] == [(15, 18, None)] * 2
    exact, _ = personalize(soft, RoadmapChanges(), "2027-2에는 반드시 12학점만 듣겠다")
    assert (exact.terms[1].minimum, exact.terms[1].cap) == (12, 12)
    ceiling, _ = personalize(soft, RoadmapChanges(), "최대 17학점까지만 듣겠다")
    assert [(row.desired, row.cap, row.minimum) for row in ceiling.terms] == [(15, 17, None)] * 2
    assert ceiling.required == {"ECO2101"} and "credit_preference" in scope["soft"]


def test_fixed_courses_and_conflicts_are_explicit_across_turns():
    from apps.api.roadmap_personalization import RoadmapChanges, personalize
    from tests.test_personal_roadmap import request, term

    base = request(term("2027-1"), term("2027-2"), required={"ECO2101"})
    fixed, _ = personalize(base, RoadmapChanges(), "ECO2103을 2027-2에 고정")
    assert fixed.fixed_terms == {"ECO2103": "2027-2"} and fixed.required == {"ECO2101", "ECO2103"}
    conflict, scope = personalize(fixed, RoadmapChanges(), "ECO2101 제외")
    assert conflict is None and scope["conflicts"] == ["required_excluded:ECO2101"]
    ambiguous, pending = personalize(fixed, RoadmapChanges(), "부담 좀 바꾸고 싶어요")
    assert ambiguous is None and pending["unresolved"]



@pytest.mark.parametrize(("message", "field", "expected"), (
    ("금요일은 공강", "excluded_weekdays", {4}),
    ("오전 수업은 피하고 싶다", "earliest_start", 720),
    ("신촌캠퍼스만 듣기", "campus_only", "sinchon"),
    ("한 학기 일찍 졸업", "target_term", "2027-1"),
    ("마지막 학기 부담 줄이기", "light_final_term", True),
    ("계절학기 제외", "seasonal_policy", "exclude"),
    ("금융 분야 과목 선호", "interests", {"finance"}),
    ("팀플이 적은 과목", "workload", {"less_teamwork"}),
))
def test_distinct_interpretations_use_the_same_typed_settings(message, field, expected):
    from apps.api.roadmap_personalization import RoadmapChanges, personalize
    from tests.test_personal_roadmap import request, term

    settings, scope = personalize(request(term("2027-1"), term("2027-2")), RoadmapChanges(), message)
    assert settings is not None and getattr(settings, field) == expected
    assert not scope["unresolved"]
    if field == "workload":
        assert scope["limitations"] == ["workload_requires_authorized_review_evidence"]


def test_confirmed_friday_is_excluded_but_future_data_stays_conditional():
    from apps.api.roadmap_inputs import candidate_catalogue
    from tests.test_personal_roadmap import catalogue, observed, request, term

    source = catalogue(
        observed("ECO2101", "2026-2") | {"class_schedule": (((4, 600, 700),), True)},
        observed("ECO2102", "2026-2") | {"class_schedule": (((0, 600, 700),), True)},
    )
    options, evidence = candidate_catalogue(source, request(term("2026-2"), term("2027-2"), excluded_weekdays={4}),
                                          ["2026-2", "2027-2"], set(), set())
    assert not any(row.course.id == "ECO2101/2026-2" for row in options)
    assert next(row for row in options if row.course.id == "ECO2101/2027-2").course.offered == "projected"
    assert evidence["ECO2101"]["offers"]["2026-2"]["timing_excluded_sections"] == 1


def test_plan_diff_distinguishes_a_move_from_a_removal():
    from apps.api.roadmap_personalization import compare_plans

    before = {"terms": [{"term": "2027-1", "credits": "3", "courses": [{"code": "ECO2103"}]}]}
    after = {"terms": [{"term": "2027-2", "credits": "3", "courses": [{"code": "ECO2103"}]}]}
    detail = compare_plans(before, after)
    assert not detail["added"] and not detail["removed"]
    assert detail["moved"] == [{"course": "ECO2103", "from": "2027-1", "to": "2027-2"}]
