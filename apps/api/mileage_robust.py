"""Explicitly synthetic mileage competition and portfolio objectives."""

from dataclasses import dataclass
from math import exp
from random import Random

from apps.api.mileage_policy_analysis import BidSummary

ROBUST = ("M8", "M9", "M10", "M11", "M12")
RISK_VERSION = "synthetic-mileage-families-v1"
FAMILIES = ("mixed", "middle", "high", "polar")
ALPHA_PERCENT = 10


def threshold(histogram, seats):
    """Last offered score and tied availability. These are hypothetical bids."""
    if seats >= sum(histogram.values()) + 1:
        return 0, 1, 1
    for points in sorted(histogram, reverse=True):
        tied = histogram[points]
        if seats <= tied:
            return points, seats, tied + 1
        seats -= tied
    return 0, 1, 1


def sample_thresholds(observation, quota, *, seed, per_family):
    summary = BidSummary.from_observation(observation)
    if summary is None or not quota or quota < 1:
        return None
    rng = Random(seed)
    return tuple(tuple(threshold(summary.sample(rng, shape), quota) for _ in range(per_family))
                 for shape in FAMILIES)


def reaches(bid, cutoff, favorable):
    point, seats, tied = cutoff
    return bid > point or bid == point and (favorable > 0 and seats > 0 or favorable == 0 and seats * 2 >= tied)


@dataclass(frozen=True)
class RiskCurve:
    thresholds: tuple[int, ...]
    verified_summary: bool


def risk_curve(evidence, targets, cap):
    section = evidence.get("section") or {}
    observation = section.get("observation") or {}
    samples = sample_thresholds(observation, observation.get("quota"), seed=88037, per_family=3)
    lower, reference, higher = targets
    if samples is None:
        points = tuple(max(1, min(cap, point + shift)) for shift in (0, 1, 2)
                       for point in (lower, reference, higher, reference))
    else:
        # Common shock ranks across all courses. Rescale only relative historic bids.
        cap_before = observation["per_course_cap"]
        points = tuple(max(0, min(cap, round(entry[0] * cap / cap_before) + shift))
                       for family in samples for entry, shift in zip(sorted(family), (-1, 0, 1), strict=True))
    return RiskCurve(points, samples is not None)


def coverage(bid, cutoff):
    """Monotone smooth surrogate of relative coverage, scaled to integer points."""
    return 0 if not bid else round(100 / (1 + exp(-(bid - cutoff) / 1.8)))


def tail_mean(values, alpha):
    mass = len(values) * alpha
    if not 0 < mass <= len(values):
        raise ValueError("invalid_tail_mass")
    ordered = sorted(values)
    whole = int(mass)
    tail = sum(ordered[:whole])
    if whole < len(ordered):
        tail += ordered[whole] * (mass - whole)
    return tail / mass


def curve_values(row, cutoff, strategy):
    cap = row.choice.cap
    if strategy == "M9":
        # Diminishing incremental gain across the full legal integer bid range.
        scale = max(1., cutoff / 2)
        return [0, *(round(100 * (1 - exp(-bid / scale))) for bid in range(1, cap + 1))]
    return [coverage(bid, cutoff) for bid in range(cap + 1)]


def robust_objective(model, bids, points, strategy, common, weight):
    """An exact objective on a bounded, precomputed synthetic scenario grid."""
    scenario_count = 12
    by_scenario = [[] for _ in range(scenario_count)]
    upper = 0
    for key, row in bids.items():
        curve = row.risk or risk_curve({}, row.targets, row.choice.cap)
        scarcity = row.factors[2]
        importance = weight(row, "balanced") + (2 * scarcity if strategy == "M12" else 0)
        upper += 100 * importance
        variables = {}
        for index, cutoff in enumerate(curve.thresholds):
            if cutoff not in variables:
                values = curve_values(row, cutoff, strategy)
                value = model.new_int_var(0, 100, f"risk_{key}_{cutoff}")
                model.add_element(points[key], values, value)
                model.add_hint(value, values[common["allocations"].get(key, 0)])
                variables[cutoff] = value
            by_scenario[index].append(importance * variables[cutoff])
    totals = [sum(terms) for terms in by_scenario]
    aggregate = sum(totals)
    if strategy == "M10":
        worst = model.new_int_var(0, 3 * upper, "minimum_family_utility")
        for index in range(0, scenario_count, 3):
            model.add(worst <= sum(totals[index:index + 3]))
        return aggregate + 4 * worst, "mean_and_worst_family"
    if strategy == "M11":
        eta = model.new_int_var(0, upper, "lower_tail_anchor")
        deficits = []
        for index, total in enumerate(totals):
            gap = model.new_int_var(0, upper, f"tail_deficit_{index}")
            model.add(gap >= eta - total)
            deficits.append(gap)
        mass = scenario_count * ALPHA_PERCENT
        return mass * aggregate + scenario_count * (mass * eta - 100 * sum(deficits)), "mean_and_lcvar10"
    return aggregate, {"M8": "mean_utility", "M9": "diminishing_marginal_utility", "M12": "unrecoverable_loss_proxy"}[strategy]
