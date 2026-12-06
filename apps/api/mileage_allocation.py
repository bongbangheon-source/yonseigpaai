"""Integer bid allocation within one timetable already checked for compatibility."""

from dataclasses import dataclass

from apps.api.enrollment import MileageChoice, valid_mileage
from apps.api.mileage_policy_analysis import SCENARIOS
from apps.api.mileage_robust import RiskCurve
from apps.api.planning import solver_options

WEIGHTS = {
    "balanced": (3, 2, 2, 2, 1),
    "required": (8, 1, 2, 1, 0),
    "competition": (1, 8, 2, 1, 0),
    "credits": (1, 1, 1, 0, 6),
    "preference": (1, 1, 1, 8, 0),
    "robust": (3, 2, 2, 2, 1),
}


@dataclass(frozen=True)
class BidOption:
    choice: MileageChoice
    targets: tuple[int, int, int]
    factors: tuple[int, int, int, int, int]
    risk: RiskCurve | None = None

    def weight(self, strategy):
        return 1 + sum(x * y for x, y in zip(self.factors, WEIGHTS[strategy], strict=True))


def allocation_scores(options, allocation, strategy):
    scores = {}
    for index, scenario in enumerate(SCENARIOS):
        scores[scenario] = sum(
            row.weight(strategy) * (100 * min(allocation[row.choice.section], row.targets[index])
                                    // row.targets[index])
            for row in options
        )
    return scores


def check_bids(options, allocation, policy, locks, floors):
    return (allocation.keys() == {row.choice.section for row in options}
            and valid_mileage([row.choice for row in options], allocation, policy)
            and all(allocation.get(key) == amount for key, amount in locks.items())
            and all(allocation.get(key, 0) >= amount for key, amount in floors.items()))


def optimize_bids(options, policy, strategy, locks, floors):
    from ortools.sat.python import cp_model

    if not options or not (locks.keys() | floors.keys()) <= {row.choice.section for row in options}:
        return None
    model = cp_model.CpModel()
    points = {}
    full = []
    for row in options:
        key = row.choice.section
        bid = points[key] = model.new_int_var(max(row.choice.minimum, floors.get(key, 0)), row.choice.cap, key)
        if key in locks:
            model.add(bid == locks[key])
        maxed = model.new_bool_var(f"full_{key}")
        model.add(bid == policy.full_cap).only_enforce_if(maxed)
        model.add(bid != policy.full_cap).only_enforce_if(~maxed)
        full.append(maxed)
    spend = sum(points.values())
    model.add(spend <= policy.budget)
    model.add(sum(full) <= policy.maximum_full_cap)

    indices = range(len(SCENARIOS)) if strategy == "robust" else (1,)
    totals = {}
    score_bound = sum(100 * row.weight(strategy) for row in options)
    for index in indices:
        terms = []
        for row in options:
            target = row.targets[index]
            bid = points[row.choice.section]
            covered = model.new_int_var(0, target, f"covered_{row.choice.section}_{index}")
            model.add_min_equality(covered, [target, bid])
            normalized = model.new_int_var(0, 100, f"normalized_{row.choice.section}_{index}")
            model.add_division_equality(normalized, 100 * covered, target)
            terms.append(row.weight(strategy) * normalized)
        totals[index] = sum(terms)
    score = model.new_int_var(0, score_bound, "policy_score")
    model.add_min_equality(score, list(totals.values()))
    model.maximize(score * (policy.budget + 1) - spend)
    solver, state = solver_options(cp_model, model, seconds=0.35)
    if state not in {cp_model.OPTIMAL, cp_model.FEASIBLE}:
        return None
    allocation = {key: solver.value(bid) for key, bid in points.items()}
    if not check_bids(options, allocation, policy, locks, floors):
        raise RuntimeError("invalid_mileage_solver_result")
    scores = allocation_scores(options, allocation, strategy)
    value = min(scores.values()) if strategy == "robust" else scores["reference"]
    objective = value * (policy.budget + 1) - sum(allocation.values())
    if objective != solver.objective_value:
        raise RuntimeError("invalid_mileage_objective")
    return {"allocations": allocation, "scenario_scores": scores, "policy_score": value,
            "objective": objective, "objective_bound": solver.best_objective_bound,
            "solver_status": solver.status_name(state)}
