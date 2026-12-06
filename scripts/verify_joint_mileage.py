"""Read public local observations and evaluate retrospective and synthetic bidding policies."""

import json
import os
from bisect import bisect_right
from collections import Counter, defaultdict
from math import exp, sqrt
from random import Random
from statistics import correlation, fmean, quantiles
from urllib.parse import urlsplit

from apps.api.mileage_policy_analysis import (
    ANCHORS,
    BidSummary,
    competition_level,
    continuous_target,
    regular_index,
    weighted_history,
)
from apps.api.mileage_routes import mileage_batch
from apps.api.student_store import StudentStore
from apps.api.timetable_inputs import term_catalogue
from scripts.local_supabase import app_environment

TERMS = ("2024-1", "2024-2", "2025-1", "2025-2", "2026-1", "2026-2")
RECENCY = tuple((str(value) if value else "equal", value, "weighted") for value in (0, 1, 2, 4, 6, 8))
SEEDS = (41033, 71591, 132097)


def public_rows():
    settings = app_environment()
    if urlsplit(settings["STUDENT_SUPABASE_URL"]).hostname not in {"127.0.0.1", "::1", "localhost"}:
        raise RuntimeError("local_mileage_data_required")
    os.environ.update({key: value for key, value in settings.items() if key.startswith("STUDENT_SUPABASE_")})
    store = StudentStore()
    codes = sorted({row["course_code"] for term in TERMS for row in term_catalogue(store, term)[0]})
    return [row for offset in range(0, len(codes), 80) for row in mileage_batch(store, codes[offset:offset + 80])]


def ranks(values):
    ordered = sorted(values)
    centered = {}
    for index, value in enumerate(ordered):
        centered.setdefault(value, (index + bisect_right(ordered, value) - 1) / 2)
    return [centered[value] for value in values]


def errors(pairs):
    x, y = zip(*pairs, strict=True)
    residuals = [a - b for a, b in pairs]
    return {"n": len(x), "mae": round(fmean(map(abs, residuals)), 5),
            "rmse": round(sqrt(fmean(value ** 2 for value in residuals)), 5),
            "spearman": round(correlation(ranks(x), ranks(y)), 5) if len(set(x)) > 1 and len(set(y)) > 1 else None}


def usable(row):
    obs = row["observation"] or {}
    return row["status"] == "open" and obs.get("applicants") is not None and obs.get("quota") and not obs.get(
        "aggregate_suppressed")


def temporal(rows, grouped):
    results = {}
    for name, half_life, scheme in (*RECENCY, ("latest", 0, "latest"), ("latest_two", 0, "latest_two"),
                                     ("same_season", 2, "season")):
        yearly = {}
        for term in TERMS[1:]:
            ratios, means, directional = [], [], []
            actual = [row for row in rows if row["term"] == term and usable(row)]
            for row in actual:
                obs = row["observation"]
                target = {**row, "target_cap": obs["per_course_cap"]}
                candidates = grouped[row["course_code"]]
                past = weighted_history(candidates, target, half_life=half_life, strategy=scheme)
                ratio = past["recent_weighted_competition"]
                if ratio is None:
                    continue
                sample = obs["applicants"] / obs["quota"]
                ratios.append((ratio, sample))
                relative = past["normalized_mean_mileage"]
                if relative is not None and obs["per_course_cap"] and obs["application_mean"] is not None:
                    means.append((relative, obs["application_mean"] / obs["per_course_cap"]))
                previous = next((item for item in reversed(candidates) if usable(item) and item["term"] < term
                                 and item["campus"] == row["campus"] and item["section_key"] == row["section_key"]), None)
                if previous:
                    before = previous["observation"]["applicants"] / previous["observation"]["quota"]
                    directional.append((ratio > before) == (sample > before))
            yearly[term] = {"ratio": errors(ratios), "relative_mean": errors(means), "comparable_total": len(actual),
                            "direction_accuracy": round(fmean(directional), 4) if directional else None}
        results[name] = yearly
    return results


def model_targets(row, grouped, quantile_values):
    obs = row["observation"]
    peers = grouped[row["course_code"]]
    current = {**row, "target_cap": obs["per_course_cap"]}
    recent = weighted_history(peers, current)
    last = weighted_history(peers, current, strategy="latest", half_life=0)
    ratio = last["recent_weighted_competition"]
    rel = last["normalized_mean_mileage"]
    tail = last["possible_upper_tail"]
    weighted = recent["recent_weighted_competition"]
    middle = continuous_target(weighted, recent["normalized_mean_mileage"], recent["possible_upper_tail"])
    volatility = recent["competition_volatility"] or 0
    unweighted = weighted_history(peers, current, half_life=0)
    most_recent = {"increasing": .05, "decreasing": -.035, "recent_spike": .07, "recent_drop": -.05}.get(
        recent["competition_trend"], 0)
    return {"M0": .50 if ratio is None else .25 if ratio <= 1 else .75,
             "M1": .50 if ratio is None else .15 + .09 * sum(ratio >= edge for edge, _ in ANCHORS[1:-1]),
             "M2": continuous_target(ratio),
             "M3": continuous_target(ratio, rel),
             "M4": continuous_target(ratio, rel, tail),
             "M5": middle,
             "M6": min(1, max(.05, middle + most_recent + min(.12, volatility / 4))),
             "M7": min(1, middle + min(.25, .10 + volatility * .15)),
             "logistic": .5 if ratio is None else .1 + .9 / (1 + exp(-2.5 * (ratio - 1))),
             "quantile": .5 if ratio is None else .1 + .9 * bisect_right(quantile_values, ratio) / len(quantile_values),
            "without_recency": continuous_target(unweighted["recent_weighted_competition"],
                                                 unweighted["normalized_mean_mileage"],
                                                 unweighted["possible_upper_tail"])}


def allocate(weights, pool, targets, budget, *, full=True):
    points = [1] * len(pool)
    for _ in range(budget - len(pool)):
        active = [i for i, cap in enumerate(pool) if points[i] < cap and (points[i] < 35 or 36 not in points)]
        if not active:
            break
        idx = max(active, key=lambda i: (weights[i] * (120 // targets[i] if points[i] < targets[i] else 2),
                                         -points[i], -i))
        if not full and points[idx] >= targets[idx] and all(points[i] >= targets[i] for i in active):
            break
        points[idx] += 1
    if sum(points) > budget or points.count(36) > 1 or any(a > b for a, b in zip(points, pool, strict=True)):
        raise RuntimeError("synthetic_policy_violation")
    return points


def simulation(rows, grouped, repetitions, *, synthetic_groups=False):
    eligible = [row for row in rows if row["term"] == "2026-2" and usable(row)
                and BidSummary.from_observation(row["observation"])]
    historical = sorted(row["observation"]["applicants"] / row["observation"]["quota"] for row in rows
                        if usable(row) and row["term"] < "2026-2")
    prepared = [(BidSummary.from_observation(row["observation"]), row["observation"]["quota"],
                 model_targets(row, grouped, historical)) for row in eligible]
    designs = Random(SEEDS[0])
    draws = Random(SEEDS[1] if repetitions < 5000 else SEEDS[2])
    outcomes, spend, required = defaultdict(list), defaultdict(list), defaultdict(list)
    shape_set = ("middle", "high", "mixed", "low") if repetitions < 5000 else ("polar", "mixed", "low", "high")
    for index in range(repetitions):
        chosen = designs.sample(prepared, 4 + index % 3)
        caps, weights = [item[0].cap for item in chosen], [3] + [1] * (len(chosen) - 1)
        budget = min(36, sum(caps))
        scenario = []
        for summary, quota, _ in chosen:
            histogram = summary.sample(draws, shape_set[index % len(shape_set)])
            # Shared synthetic quota shocks and tie ordering across policies.
            seats = max(1, round(quota * (.8, 1, 1.2)[index % 3]))
            if synthetic_groups:
                # Draw one illustrative allocation group. The complementary
                # group retains all remaining observations.
                share, seat_share = ((.35, .25), (.55, .50), (.70, .75))[index % 3]
                histogram = {point: draws.binomialvariate(count, share) for point, count in histogram.items()}
                seats = max(1, round(seats * seat_share))
            tie = (0., 1., draws.random())[index % 3]
            scenario.append((histogram, seats, tie))
        for key in (*chosen[0][2], "legacy_partial"):
            targets = [max(1, min(cap, round(cap * row[2]["M0" if key == "legacy_partial" else key])))
                       for cap, row in zip(caps, chosen, strict=True)]
            points = allocate(weights, caps, targets, budget, full=key != "legacy_partial")
            selected = [sum(n for point, n in hist.items() if point > bid) + tie * hist.get(bid, 0) < quota
                        for bid, (hist, quota, tie) in zip(points, scenario, strict=True)]
            spend[key].append(sum(points))
            required[key].append(selected[0])
            outcomes[key].append(sum(weight for weight, won in zip(weights, selected, strict=True) if won))
    results = {}
    for policy, value in outcomes.items():
        percentiles = quantiles(value, n=100, method="inclusive")
        results[policy] = {"synthetic_mean": round(fmean(value), 4), "worst": min(value),
                           "p05": percentiles[4], "p10": percentiles[9], "points": round(fmean(spend[policy]), 4),
                           "required_share": round(fmean(required[policy]), 4),
                           "worst_regret": max(max(values[i] for values in outcomes.values()) - score
                                               for i, score in enumerate(value))}
    return results


def main():
    rows = public_rows()
    grouped = defaultdict(list)
    for row in sorted(rows, key=lambda entry: entry["term"]):
        grouped[row["course_code"]].append(row)
    ratios = [row["observation"]["applicants"] / row["observation"]["quota"] for row in rows if usable(row)]
    print(json.dumps({"seed": SEEDS, "bins": dict(Counter(competition_level(r) for r in ratios)),
                      "observations": len(ratios), "ratio_min": min(ratios), "ratio_max": max(ratios),
                      "ratio_quartiles": quantiles(ratios), "temporal": temporal(rows, grouped),
                      "synthetic": {n: simulation(rows, grouped, n) for n in (100, 1000, 5000)},
                      "synthetic_group_sensitivity": simulation(rows, grouped, 1000, synthetic_groups=True),
                      "span": [regular_index(TERMS[0]), regular_index(TERMS[-1])]}))


if __name__ == "__main__":
    main()
