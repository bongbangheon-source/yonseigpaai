"""Paired simulation of first-year registration advice with synthetic clocks."""

from collections import Counter
from hashlib import sha256
from math import ceil
from random import Random
from statistics import fmean

from apps.api.freshman_dynamic import cached_selector, execute

WEIGHTS = (4, 3, 1, 3, .5)
SENSITIVITY = (WEIGHTS, (5, 3, 1, 3, .5), (4, 4, 1, 3, .5), (4, 3, 1, 4, .5), (4, 3, 1, 3, 1))


def scenario(rows, seed, count, queue_size):
    rng = Random(seed)
    keys = sorted(rows)
    groups = sorted({row.course for row in rows.values()})
    for index in range(count):
        pressure = (.7, 1, 1.4)[index % 3]
        rush = .38 if index % 11 == 0 else 0
        related = {course: rng.uniform(-.22, .22) for course in groups}
        closes = {}
        for key in keys:
            row = rows[key]
            history = row.pressure if row.pressure is not None else .5
            shock = rush if history >= .5 else 0
            closes[key] = queue_size * max(0, rng.uniform(.45, 1.65) + related[row.course]
                                          - history * pressure / 2 - shock)
        yield closes, tuple(rng.uniform(.65, 1.4) for _ in keys), rng.uniform(0, 2) if index % 5 == 0 else 0


def utility(metrics, weights):
    return sum(value * weight for value, weight in zip(metrics, weights, strict=True))


def evaluate(rows, policies, held, target, *, repetitions, seed, blocked=frozenset()):
    required = {row.course for row in rows.values() if row.required}
    academic_scale = max(1, *(sum(rows[key].academic for key in plan) for plan in policies["F11"].candidates))
    measures = {name: [] for name in policies}
    writers = {name: sha256() for name in policies}
    selectors = {name: cached_selector(rows, policy, target) for name, policy in policies.items() if policy.dynamic}
    queue_size = max(1, *(len(policy.initial) for policy in policies.values()))
    plans = [frozenset(plan) for plan in policies["F11"].candidates]
    samples = {}
    equal = 0
    for index, (closes, durations, delay) in enumerate(scenario(rows, seed, repetitions, queue_size)):
        per_trial = {}
        for name, policy in policies.items():
            won, attempts = execute(rows, policy, held, closes, durations, delay,
                                    blocked=blocked, selector=selectors.get(name))
            if not held.issubset(won) or not any(won.issubset(plan) for plan in plans):
                raise AssertionError("plan or fixed section violated")
            acquired = [rows[key] for key in sorted(won)]
            credits = sum(row.credits for row in acquired)
            satisfied = sum(row.course in required for row in acquired)
            academic = sum(row.academic for row in acquired)
            preferred = sum(row.preference for row in acquired)
            missing = len(required) - satisfied
            replacements = sum(key not in policy.initial for key, _ in attempts)
            terms = (min(1, credits / max(1, target)), min(1, academic / academic_scale),
                     min(1, preferred / queue_size), -missing / max(1, len(required)), -replacements / queue_size)
            measures[name].append((credits, satisfied, missing, academic, preferred, len(attempts), replacements,
                                   tuple(utility(terms, w) for w in SENSITIVITY)))
            writers[name].update(repr(attempts).encode())
            per_trial[name] = attempts
        equal += per_trial["F0"] == per_trial["F11"]
        if index == 0:
            samples = per_trial
    best = [max(measures[name][i][7][0] for name in policies) for i in range(repetitions)]
    result = {}
    for name, items in measures.items():
        credits, secured, missing, academic, preferred, attempts, replacements, values = zip(*items, strict=True)
        scores = [row[0] for row in values]
        result[name] = {"credit_target": fmean(credit >= target for credit in credits), "mean_credits": fmean(credits),
                        "mean_required_secured": fmean(secured), "mean_required_missing": fmean(missing),
                        "mean_academic": fmean(academic), "mean_preference": fmean(preferred),
                        "mean_attempts": fmean(attempts), "mean_replacements": fmean(replacements),
                        "held_retention": 1.0, "mean_utility": fmean(scores), "min_utility": min(scores),
                        "lower_decile_mean": fmean(sorted(scores)[:ceil(repetitions / 10)]),
                        "max_regret": max(a - b for a, b in zip(best, scores, strict=True)),
                        "sensitivity": [fmean(row[i] for row in values) for i in range(len(SENSITIVITY))]}
    groups = Counter(writer.hexdigest() for writer in writers.values())
    paired = fmean(x[7][0] - y[7][0] for x, y in zip(measures["F11"], measures["F0"], strict=True))
    return {"seed": seed, "repetitions": repetitions, "policies": result, "unique_behaviours": len(groups),
            "behaviour_hashes": {name: writer.hexdigest() for name, writer in writers.items()},
            "F11_F0_same_trials": equal, "F11_F0_paired_utility": paired,
            "first_trial": samples, "hard_constraint_violations": 0, "weights": SENSITIVITY}
