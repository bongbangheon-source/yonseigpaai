"""Paired synthetic batch-allocation and later seat-change evaluation."""

import argparse
import json
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from random import Random
from statistics import fmean
from time import perf_counter

from apps.api.mileage_robust import FAMILIES, sample_thresholds, tail_mean

SEEDS = {100: 1427, 1000: 79531, 5000: 826179}
WEIGHTS = ((4, 2, 1, 3, .6), (4, 2, 1, 4, .6), (5, 2, 1, 3, .6),
           (4, 3, 1, 3, .6), (4, 2, 2, 3, .6), (4, 2, 1, 3, 1.2))
ARTIFICIAL = "neutral_synthetic_stress_not_an_observation"


def compare(case, *, repetitions, seed):
    if not case.get("solutions"):
        return None
    rows = case["rows"]
    keys = sorted(rows)
    indices = {key: index for index, key in enumerate(keys)}
    official = {}
    for key in keys:
        row = rows[key]
        obs = row["observation"] or {}
        if row["cap"] is not None:
            official[key] = sample_thresholds(obs, obs.get("quota"), seed=seed+indices[key], per_family=6)
    held = frozenset(case["held"])
    target = float(case["request"]["settings"]["target"])
    required = frozenset(case["request"]["settings"]["required"])
    pool = [frozenset(ids) for ids in case["recovery_pool"]]
    distinct = defaultdict(list)
    for name, entry in case["solutions"].items():
        distinct[tuple(sorted(entry["allocations"].items()))].append(name)
    scale = max(1, *(sum(rows[k]["academic"] for k in plan if rows[k]["course"] not in required) for plan in pool))
    group_scale = max(1, len(required))

    @lru_cache(maxsize=8192)
    def measure(result):
        entries = [rows[k] for k in sorted(result)]
        credits = sum(row["credits"] for row in entries)
        want = {row["course"] for row in entries}
        req = len(required & want)
        academic = sum(row["academic"] for row in entries if row["course"] not in required)
        preference = sum(row["preferred"] for row in entries)
        return credits, req, academic, preference

    @lru_cache(maxsize=4096)
    def recover(won, unavailable):
        span = [plan - unavailable for plan in pool if won.issubset(plan)]
        return max(span, key=lambda ids: (measure(ids)[1], min(target,measure(ids)[0]), measure(ids)[2], tuple(sorted(ids))),
                   default=won)

    scores, first = {}, {}
    rng = Random(seed)
    for policy in distinct:
        scores[policy] = []
    for i in range(repetitions):
        family = i % len(FAMILIES)
        shift = (-1, 0, 1, 2, 0)[i % 5]
        tie = (-1, 0, 1)[(i//len(FAMILIES)) % 3]
        draws, late = {}, set()
        for key, options in official.items():
            row = rows[key]
            if options:
                cutoff, seats, tied = options[family][rng.randrange(6)]
            else:
                # An independent stress draw, including for unavailable/suppressed evidence.
                cutoff, seats, tied = rng.randrange(1,row["cap"]+1), 1, 2
            cutoff = max(0, min(row["cap"], cutoff + shift))
            t = rng.random()
            wins_tie = tie > 0 or tie == 0 and t < seats / tied
            draws[key] = cutoff, wins_tie
            if rng.random() < .28 - .04*max(0,shift):
                late.add(key)
        blocked = frozenset(official.keys() - late)
        for bids in distinct:
            won = held | {key for key, amount in bids if (
                amount > draws[key][0] or amount == draws[key][0] and draws[key][1])}
            failed = frozenset(key for key, _ in bids if key not in won)
            after = recover(won, blocked - won | failed)
            assert held <= won <= after and any(after <= ref for ref in pool)
            credits, req, _, _ = measure(won)
            final_credits, final_required, academic, pref = measure(after)
            additions = len(after-won)
            values = (min(1, final_credits / target), min(academic/scale, 1),
                      min(pref / 6, 1), -(len(required) - final_required)/group_scale, -additions/6)
            scores[bids].append((credits, req, final_credits, final_required, academic, pref, additions, values,
                                 sum(a*b for a,b in zip(values, WEIGHTS[0], strict=True)), family, tie))
            if i == 0:
                first[bids] = {"initial": sorted(won), "after": sorted(after), "added": sorted(after-won)}
    best = [max(values[i][8] for values in scores.values()) for i in range(repetitions)]
    summaries = {}
    for bids, names in distinct.items():
        observations = scores[bids]
        values = [row[8] for row in observations]
        means = [fmean(row[7][i] for row in observations) for i in range(len(WEIGHTS[0]))]
        deficit = [peak-value for peak,value in zip(best,values,strict=True)]
        summary = {"mean_credits": fmean(row[0] for row in observations),
                   "required_initial": fmean(row[1] / group_scale for row in observations),
                   "target_rate": fmean(row[0] >= target for row in observations),
                   "mean_credit_deficit": fmean(max(0,target-row[0]) for row in observations),
                   "recovered_credits": fmean(row[2]-row[0] for row in observations),
                   "recovered_target_rate": fmean(row[2] >= target for row in observations),
                   "required_after": fmean(row[3] / group_scale for row in observations),
                   "academic": fmean(row[4] for row in observations), "preference": fmean(row[5] for row in observations),
                   "recovery_actions": fmean(row[6] for row in observations), "held_retention": 1.0,
                   "mean_utility": fmean(values), "lcvar05": tail_mean(values,.05),
                   "lcvar10": tail_mean(values,.10), "lcvar20": tail_mean(values,.20), "worst": min(values),
                   "mean_regret": fmean(deficit), "maximum_regret": max(deficit),
                   "family_mean": {name:fmean(row[8] for row in observations if row[9] == i)
                                   for i,name in enumerate(FAMILIES)},
                   "tie_means": {str(tie):fmean(row[8] for row in observations if row[10]==tie) for tie in (-1,0,1)},
                   "sensitivity": [sum(a*b for a,b in zip(weights,means,strict=True)) for weights in WEIGHTS],
                   "first_outcome": first[bids], "identical_allocations": names}
        for name in names:
            summaries[name] = summary
    delta = fmean(a[8]-b[8] for a,b in zip(scores[tuple(sorted(case["solutions"]["M11"]["allocations"].items()))],
                       scores[tuple(sorted(case["solutions"]["balanced"]["allocations"].items()))],strict=True))
    return {"id":case["id"], "unique_allocations":len(distinct), "strategies":summaries,
            "sampled_histograms":sum(item is not None for item in official.values())*24,
            "unobserved_treatment":ARTIFICIAL, "missing_summary":sum(item is None for item in official.values()),
            "common_seed":seed, "paired_delta_M11_balanced":delta, "recovery_preservation_violations":0}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("cases", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--repetitions", type=int, choices=SEEDS, default=5000)
    cli.add_argument("--seed", type=int)
    args = cli.parse_args()
    raw = args.cases.read_bytes()
    start = perf_counter()
    seed = args.seed if args.seed is not None else SEEDS[args.repetitions]
    summaries = []
    for index,case in enumerate(json.loads(raw)):
        row = compare(case,repetitions=args.repetitions,seed=seed+index)
        if row:
            summaries.append(row)
        print(case["id"], row is not None, flush=True)
    with args.output.open("x",encoding="utf-8") as out:
        json.dump({"case_hash":sha256(raw).hexdigest(), "base_seed":seed, "weights":WEIGHTS,
                   "repetitions":args.repetitions, "summaries":summaries, "seconds":round(perf_counter()-start,2)},out)
    print("complete",len(summaries))


if __name__ == "__main__":
    main()
