from itertools import pairwise

import pytest
from test_mileage_joint import problem

from apps.api.mileage_joint import JointProblem
from apps.api.mileage_robust import (
    coverage,
    reaches,
    sample_thresholds,
    tail_mean,
    threshold,
)


def test_lower_tail_and_boundaries_use_hypothetical_ties():
    assert tail_mean([1, 2, 4, 9], .375) == pytest.approx(4/3)
    cutoff = threshold({1: 1, 5: 4}, 3)
    assert cutoff == (5, 3, 5)
    assert reaches(5, cutoff, 1) and not reaches(5, cutoff, -1)
    assert all(a <= b for a, b in pairwise([coverage(p, 7) for p in range(13)]))


def test_suppression_and_inconsistent_totals_cannot_generate_samples():
    data = {"applicants": 50, "application_min": 1, "application_max": 12,
            "application_mean": 10, "per_course_cap": 12}
    assert len(sample_thresholds(data, 30, seed=1, per_family=3)) == 4
    assert sample_thresholds({**data, "aggregate_suppressed": True}, 30, seed=1, per_family=3) is None
    assert sample_thresholds({**data, "application_mean": 14}, 30, seed=1, per_family=3) is None


@pytest.mark.parametrize("strategy", ["M8", "M9", "M10", "M11", "M12"])
def test_robust_objectives_preserve_maximum_usage_and_required_sections(strategy):
    ctx, bids, policy = problem([12, 12, 18], target=6)
    ctx.required = frozenset({"ECO1100"})
    answer = JointProblem(ctx, bids, policy, {}, {}, ()).solve(strategy)
    assert answer["allocated_mileage"] == answer["maximum_feasible_usage"] == 30
    assert "ECO1100" in answer["allocations"]
    assert answer["risk_objective"]


def test_explicit_robust_strategy_edit_preserves_existing_hard_conditions():
    from apps.api.academic_chat import Context, updated_context

    original = Context(action="mileage_strategy", term="2026-2", target=15, free_days={4}, required={"ECO1101"})
    changed = updated_context("기존 조건 유지하고 M11로 변경해 줘", "mileage_strategy", original, {})
    assert changed.mileage_strategy == "M11"
    assert (changed.term, changed.target, changed.free_days, changed.required) == (
        original.term, original.target, original.free_days, original.required
    )


def test_portfolio_cvar_matches_exhaustive_fractional_lower_tail():
    from dataclasses import replace

    from apps.api.mileage_robust import RiskCurve

    ctx, bids, policy = problem([4, 4], target=6)
    policy = policy.model_copy(update={"budget": 5})
    thresholds = ((1,)*6 + (4,)*6, (3,)*6 + (2,)*6)
    bids = {k:replace(row, risk=RiskCurve(t, False)) for (k,row),t in zip(bids.items(),thresholds,strict=True)}
    result = JointProblem(ctx, bids, policy, {}, {}, ()).solve("M11")
    assert result["solver_status"] == "OPTIMAL" and result["allocated_mileage"] == 5
    expected = []
    for first in range(1, 5):
        scores = sorted(7 * (coverage(first, a) + coverage(5-first, b))
                        for a,b in zip(*thresholds, strict=True))
        expected.append(120*sum(scores)+12*100*scores[0]+12*20*scores[1])
    assert result["objective"] == max(expected)

@pytest.mark.parametrize(("states", "expected"), [
    (("ELIGIBLE", "ELIGIBLE", "ELIGIBLE"), 30),
    (("ELIGIBLE", "UNKNOWN", "ELIGIBLE"), 30),
    (("UNKNOWN", "UNKNOWN", "UNKNOWN"), None),
    (("ELIGIBLE", "UNKNOWN", "INELIGIBLE"), None),
])
def test_confirmed_usage_is_independent_of_conditional_optimum(states, expected):
    ctx, bids, policy = problem([12, 12, 18], target=6)
    ctx.settings = ctx.settings.model_copy(update={"minimum": 6})
    solver = JointProblem(ctx, bids, policy, {}, {}, ())
    access = {key: {"phase": "general_mileage", "phase_eligibility": state}
              for key, state in zip(bids, states, strict=True)}
    result = solver.confirmed_usage(access)
    assert result["maximum"] == expected
    assert result["status"] == ("OPTIMAL" if expected is not None else "INFEASIBLE")
    assert solver.hard_usage()["maximum"] == 30

def test_held_only_confirmed_schedule_proves_zero_additional_mileage():
    ctx, bids, policy = problem([12, 12], target=6)
    ctx.settings = ctx.settings.model_copy(update={"minimum": 3})
    first = next(iter(bids))
    ctx.required_sections = frozenset({first})
    remaining = {key: bid for key, bid in bids.items() if key != first}
    solver = JointProblem(ctx, remaining, policy, {}, {}, ())
    confirmed = solver.confirmed_usage({})
    assert confirmed["status"] == "OPTIMAL" and confirmed["maximum"] == 0
    assert solver.hard_usage()["maximum"] == 12
