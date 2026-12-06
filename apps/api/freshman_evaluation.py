"""First-year order comparisons and clearly synthetic deadline experiments."""

from collections import defaultdict
from random import Random
from statistics import fmean

STRATEGIES = {
    "balanced": ("required", "academic", "scarcity", "history", "preference"),
    "required": ("required", "academic", "preference", "scarcity", "history"),
    "timetable": ("required", "preserved", "scarcity", "preference", "academic", "history"),
    "competition": ("history", "required", "academic", "scarcity", "preference"),
    "scarcity": ("scarcity", "required", "academic", "history", "preference"),
    "preference": ("preference", "required", "academic", "scarcity", "history"),
}


def order_actions(actions, strategy, *, omit=()):
    fields = [field for field in STRATEGIES[strategy] if field not in omit]

    def criteria(action):
        values = action["priority_components"]
        return tuple((values[field] is None, -values[field] if values[field] is not None else 0) for field in fields)

    ordered = sorted(actions, key=lambda action: (criteria(action), action["section"]["course_code"],
                                                   action["section"]["id"]))
    ranks = {criteria(action): index for index, action in reversed(list(enumerate(ordered, 1)))}
    return [{**action, "order": index, "priority_group": ranks[criteria(action)]}
            for index, action in enumerate(ordered, 1)]


def compare_orders(actions):
    strategies = ("balanced", "required", "competition", "scarcity", "timetable", "preference")
    orders = {f"F{index}": [row["section"]["id"] for row in order_actions(actions, name)]
              for index, name in enumerate(strategies)}

    def priority(action, *, robust):
        values = action["priority_components"]
        # One validated replacement caps the loss from missing the exact section.
        loss = (1 + values["academic"]) / (1 - values["scarcity"])
        ratio = values["history"]
        risk = (ratio / (1 + ratio)) if ratio is not None else None
        exposure = max(.5, risk) if risk is not None else .75
        return (-values["required"], -loss * (exposure if robust else 1), -values["preference"],
                action["section"]["course_code"], action["section"]["id"])

    for key, robust in (("F6", False), ("F7", True)):
        orders[key] = [row["section"]["id"] for row in sorted(actions, key=lambda row: priority(row, robust=robust))]
    return orders


def simulate_orders(actions, orders, *, held_credits, target, repetitions, seed):
    """Evaluate permutations of one validated timetable under shared synthetic deadlines."""
    rows = {row["section"]["id"]: row for row in actions}
    if len(rows) != len(actions) or repetitions < 1 or any(
        len(order) != len(rows) or set(order) != rows.keys() for order in orders.values()
    ):
        raise ValueError("same_distinct_actions_required")
    rng = Random(seed)
    utilities, credits_samples, misses = defaultdict(list), defaultdict(list), defaultdict(list)
    for index in range(repetitions):
        demand = (.75, 1, 1.35)[index % 3]
        closes = {}
        for key, row in sorted(rows.items()):
            ratio = row["priority_components"]["history"]
            pressure = ratio / (1 + ratio) if ratio is not None else rng.uniform(.25, .75)
            closes[key] = len(rows) * max(.0, rng.uniform(.4, 1.6) - pressure * demand / 2)
        for key, order in orders.items():
            won = [rows[section] for position, section in enumerate(order) if position < closes[section]]
            credits = float(held_credits) + sum(float(row["section"]["credits"]) for row in won)
            missed = sum(row["priority_components"]["required"] for row in actions) - sum(
                row["priority_components"]["required"] for row in won)
            academic = sum(row["priority_components"]["academic"] for row in won)
            utilities[key].append(min(credits, float(target)) + academic - 3 * missed)
            credits_samples[key].append(credits)
            misses[key].append(missed)
    best = [max(values) for values in zip(*utilities.values(), strict=True)] if utilities else []
    return {"basis": "synthetic", "repetitions": repetitions, "seed": seed, "policies": {
        key: {"mean_utility": round(fmean(values), 4), "min_utility": min(values),
              "p10_utility": sorted(values)[(repetitions - 1) // 10],
              "worst_regret": max(top - value for top, value in zip(best, values, strict=True)),
              "mean_credits": round(fmean(credits_samples[key]), 4),
              "mean_missed_required": round(fmean(misses[key]), 4)}
        for key, values in utilities.items()
    }}
