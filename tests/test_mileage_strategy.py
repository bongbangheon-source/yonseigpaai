from itertools import product

import pytest

from apps.api.academic_chat import Context, classify_request, updated_context
from apps.api.enrollment import MileageChoice, MileagePolicy
from apps.api.mileage_allocation import (
    BidOption,
    allocation_scores,
    check_bids,
    optimize_bids,
)
from apps.api.mileage_policy_analysis import STRATEGIES, possible_bid_tail


def test_mileage_chat_preserves_financial_and_academic_preferences():
    previous = Context.model_validate({
        "action": "mileage_strategy", "term": "2026-2", "target": 18,
        "mileage_sections": {"ECO1101": "10000000-0000-4000-8000-000000000001"},
    })
    message = "경제수학은 12점으로 고정하고 미시경제학과 거시경제학은 반드시 듣고 싶어. 금요일 공강"
    action = classify_request(message, "search", previous)
    have = updated_context(message, action, previous, {})
    assert action == "mileage_strategy"
    assert have.term == "2026-2" and have.target == 18 and have.free_days == {4}
    assert have.required == {"ECO2101", "ECO2102"}
    assert have.mileage_locks == {"ECO1101": 12}
    assert classify_request("2026-2 총 마일리지가 몇 점이야?", "search", Context()) == "registration"


def test_observed_integer_bounds_are_not_selection_cutoffs():
    assert possible_bid_tail(116, 1, 12, 11.81, 12) == (104, 114)
    assert possible_bid_tail(116, 1, 12, 11.81, 1) == (116, 116)
    assert possible_bid_tail(2, 1, 12, 1, 12) is None
    assert possible_bid_tail(2, 12, 12, 12, 13) == (0, 0)


def option(key, cap, targets, factors):
    return BidOption(MileageChoice(section=key, course=key, cap=cap, minimum=1, credits=300, priority=1),
                     targets, factors)


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_cp_sat_matches_exhaustive_small_allocation(strategy):
    options = [option("ECO1101", 6, (2, 4, 6), (4, 1, 1, 0, 3)),
               option("ECO1103", 6, (3, 5, 6), (1, 3, 0, 1, 3)),
               option("ECO1104", 4, (1, 2, 4), (1, 1, 0, 3, 3))]
    policy = MileagePolicy(budget=9, maximum_credits=900, maximum_courses=20, maximum_full_cap=1, full_cap=36)
    locks, floors = {"ECO1103": 3}, {"ECO1104": 2}
    actual = optimize_bids(options, policy, strategy, locks, floors)
    assert actual["solver_status"] == "OPTIMAL"
    objectives = []
    for values in product(*(range(1, row.choice.cap + 1) for row in options)):
        bids = dict(zip((row.choice.section for row in options), values, strict=True))
        if check_bids(options, bids, policy, locks, floors):
            scores = allocation_scores(options, bids, strategy)
            objectives.append((min(scores.values()) if strategy == "robust" else scores["reference"]) * 10
                              - sum(values))
    assert actual["objective"] == max(objectives) == actual["objective_bound"]


def test_full_cap_limit_and_fixed_total_are_both_hard():
    options = [option("ECO1101", 36, (12, 24, 36), (4, 1, 1, 0, 3)),
               option("ECO1103", 36, (12, 24, 36), (1, 3, 0, 1, 3))]
    policy = MileagePolicy(budget=72, maximum_credits=600, maximum_courses=20, maximum_full_cap=1, full_cap=36)
    assert optimize_bids(options, policy, "robust", {"ECO1101": 36, "ECO1103": 36}, {}) is None
    low = policy.model_copy(update={"budget": 40})
    assert optimize_bids(options, low, "balanced", {"ECO1101": 36}, {"ECO1103": 5}) is None
    valid = optimize_bids(options, policy, "robust", {"ECO1101": 36}, {})
    assert valid["allocations"]["ECO1101"] == 36 and valid["allocations"]["ECO1103"] == 35
