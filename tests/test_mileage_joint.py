from decimal import Decimal
from itertools import combinations, product
from types import SimpleNamespace

import pytest

from apps.api.academic_chat import Context, classify_request, updated_context
from apps.api.enrollment import MileageChoice, MileagePolicy
from apps.api.mileage_allocation import BidOption
from apps.api.mileage_joint import (
    JointProblem,
    bid_utility,
    competition_cost,
    utility_weight,
)
from apps.api.mileage_policy_analysis import (
    BidSummary,
    continuous_target,
    weighted_history,
)
from apps.api.planning import Meeting, TimetableSection
from apps.api.timetable_inputs import PersonalTimetableRequest


def problem(caps, *, days=None, target=None, **settings):
    rows, bids = {}, {}
    for index, cap in enumerate(caps):
        code = f"ECO{1100 + index}"
        day = days[index] if days else index % 5
        section = TimetableSection(id=code, course=code, credits=3, meetings=[
            Meeting(day=day, start=780 + 60 * index, end=830 + 60 * index, campus="sinchon", mode="campus")])
        rows[code] = SimpleNamespace(section=section, row={"campus": "sinchon", "instructor_names": []},
                                     major_units=0, audit_units=0, review_score=None)
        bids[code] = BidOption(MileageChoice(section=code, course=code, cap=cap, minimum=1,
                                             credits=300, priority=1), (2, 4, 6), (1, 0, 0, 0, 3))
    target = target or len(caps) * 3
    request = PersonalTimetableRequest(term="2026-2", minimum=target, target=target, maximum=target, **settings)
    ctx = SimpleNamespace(options=rows, excluded={key: [] for key in rows}, settings=request, required=frozenset(),
                          required_sections=frozenset(), substitutes={}, term_cap={"effective": Decimal(target)})
    policy = MileagePolicy(budget=72, maximum_credits=target * 100,
                           maximum_courses=20, maximum_full_cap=1, full_cap=36)
    return ctx, bids, policy


@pytest.mark.parametrize(("caps", "locks", "used"), [
    ([12] * 6, {}, 72),
    ([12] * 5, {}, 60),
    ([12] * 4, {}, 48),
    ([36, 36], {}, 71),
    ([12, 18, 24], {"ECO1101": 3}, 39),
])
def test_uses_maximum_possible_mileage(caps, locks, used):
    ctx, bids, policy = problem(caps)
    model = JointProblem(ctx, bids, policy, locks, {}, ())
    result = model.solve("balanced")
    assert sum(result["allocations"].values()) == result["maximum_feasible_usage"] == used
    assert result["avoidable_remaining_mileage"] == 0
    assert result["unavoidable_remaining_mileage"] == 72 - used


def test_hard_attendance_and_priority_soft_day_win_before_spending():
    ctx, bids, policy = problem([12, 36, 12], days=[0, 4, 0], target=6, preferred_free_days={4},
                               max_attendance_days=1)
    result = JointProblem(ctx, bids, policy, {}, {}, ("free_days",)).solve("balanced")
    assert set(result["allocations"]) == {"ECO1100", "ECO1102"}
    assert result["maximum_feasible_usage"] == 24


def test_continuity_mean_and_verified_bid_distributions():
    assert continuous_target(1.01) - continuous_target(0.99) < 0.06
    assert continuous_target(5) > continuous_target(1.01)
    assert continuous_target(1.2, 11.8 / 12) > continuous_target(1.2, 5 / 12)
    sample = BidSummary.from_observation({"applicants": 116, "application_min": 1, "application_max": 12,
                                          "application_mean": 11.81, "per_course_cap": 12})
    assert sample.total_bounds == (1370, 1370)
    for histogram in ({1: 2, 12: 114}, {1: 1, 11: 11, 12: 104}):
        assert sample.valid(histogram)
    assert sample.count_bounds(12, 12) == (104, 114)
    assert BidSummary.from_observation({"aggregate_suppressed": True}) is None


def test_joint_sections_and_scores_match_small_exhaustive_search():
    ctx, bids, policy = problem([3, 4, 3], days=[0, 0, 1], target=6, minimum_break_minutes=15)
    policy = policy.model_copy(update={"budget": 5})
    result = JointProblem(ctx, bids, policy, {}, {}, ()).solve("balanced")
    assert result["maximum_feasible_usage"] == 5
    pool = []
    for keys in combinations(bids, 2):
        if set(keys) == {"ECO1100", "ECO1101"}:
            continue
        for amounts in product(*(range(1, bids[k].choice.cap + 1) for k in keys)):
            if sum(amounts) == 5:
                pool.append(sum(utility_weight(bids[key], "balanced") * bid_utility(bids[key], value, 1)
                                - 4 * competition_cost(bids[key]) for key, value in zip(keys, amounts, strict=True)))
    assert result["objective"] == max(pool)
    assert result["optimality_scope"] == "all_eligible_catalogue_candidates"


def test_joint_beats_ranked_candidates_without_adding_unwanted_credits():
    ctx, bids, policy = problem([12, 12, 12, 12, 36], target=6)
    ctx.required = frozenset({"ECO1100"})
    joint = JointProblem(ctx, bids, policy, {}, {}, ()).solve("balanced")
    assert set(joint["allocations"]) == {"ECO1100", "ECO1104"}
    assert joint["maximum_feasible_usage"] == 48
    assert joint["unavoidable_remaining_mileage"] == 24


def test_existing_soft_campus_preference_remains_effective():
    ctx, bids, policy = problem([12, 12], target=3, preferred_campus="international")
    ctx.options["ECO1101"].row["campus"] = "international"
    result = JointProblem(ctx, bids, policy, {}, {}, ()).solve("balanced")
    assert result["allocations"] == {"ECO1101": 12}


def test_recent_observations_and_holdout_exclusion():
    rows = [{"term": term, "status": "open", "campus": "sinchon", "section_key": "ECO1101-01-00",
             "observation": {"applicants": count, "quota": 100, "per_course_cap": 12, "application_mean": 9}}
            for term, count in (("2024-1", 280), ("2025-1", 130), ("2026-1", 60), ("2026-2", 999))]
    target = {**rows[-1], "target_cap": 12}
    result = weighted_history(rows, target)
    assert result["historical_observation_count"] == 3
    assert result["latest_observation_term"] == "2026-1"
    assert result["competition_trend"] == "decreasing"
    assert result["recent_weighted_competition"] < weighted_history(rows, target, half_life=0)[
        "recent_weighted_competition"]
    assert result == weighted_history(rows[:-1], target)


def test_chat_preserves_hard_and_soft_schedule_separately():
    initial = Context()
    message = "18학점으로 시간표 짜고 마일리지 72점을 전부 사용해 줘"
    action = classify_request(message, "search", initial)
    assert action == "mileage_strategy"
    first = updated_context(message, action, initial, {})
    hard = updated_context("금요일은 무조건 공강이야", action, first, {})
    soft = updated_context("되도록 오전 수업을 빼 줘", action, hard, {})
    assert soft.free_days == {4} and soft.mileage_soft_morning and not soft.morning
    assert soft.target == 18
    plain = updated_context("시간표 조건 없이 다시 계산해 줘", action, soft, {})
    assert not plain.free_days and not plain.mileage_soft_morning and plain.target == 18


def test_global_certificate_separates_hard_capacity_and_goal_conditioned_capacity():
    ctx, bids, policy = problem([12, 12, 36], target=6)
    ctx.settings = ctx.settings.model_copy(update={"minimum": 3, "maximum": 9, "target": 3})
    ctx.term_cap["effective"] = Decimal(9)
    model = JointProblem(ctx, bids, policy, {}, {}, ())
    assert model.hard_usage()["maximum"] == 60
    assert model.hard_usage(allowed={"ECO1100", "ECO1101"})["maximum"] == 24
    assert model.hard_usage(allowed=set())["status"] == "INFEASIBLE"
    answer = model.solve("balanced")
    assert answer["maximum_feasible_usage"] == 36
    assert answer["usage_status"] == "MAX_FEASIBLE_USED"


def test_unproven_academic_goal_cannot_produce_exact_manual_global_certificate():
    from apps.api.mileage_joint import selection_usage_bounds

    assert selection_usage_bounds(72, 48, (48, 48), False) == (48, 72)
    assert selection_usage_bounds(72, 60, (48, 48), True) == (60, 72)
    assert selection_usage_bounds(72, 72, (48, 48), False) == (72, 72)
    assert selection_usage_bounds(72, 42, (48, 48), True) == (48, 48)
