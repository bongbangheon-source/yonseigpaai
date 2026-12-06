"""Compare M0–M7 on one official candidate universe per academic case."""

import json
import os
from collections import defaultdict
from dataclasses import replace
from random import Random
from secrets import token_urlsafe
from statistics import fmean
from time import perf_counter
from uuid import uuid4

from apps.api.mileage_joint import JointProblem
from apps.api.mileage_policy_analysis import BidSummary
from apps.api.mileage_strategy import joint_problem, validate_selection
from apps.api.mileage_strategy_routes import MileageRequest, prepare_strategy
from apps.api.student_store import StudentStore
from scripts.check_phase03_http import LocalApi
from scripts.local_supabase import DEV_DIR, DEV_ID, status
from scripts.verify_joint_mileage import (
    SEEDS,
    model_targets,
    public_rows,
    temporal,
    usable,
)


def conservative_threshold(histogram, seats):
    for bid, count in sorted(histogram.items(), reverse=True):
        seats -= count
        if seats <= 0:
            return bid + 1
    return 1


def shared_scores(solutions, evaluation, credits, repetitions):
    """Only public, internally consistent aggregate histograms enter scoring."""
    rng = Random(SEEDS[1])
    shapes = ("low", "middle", "high", "polar")
    population = {key: ([summary.sample(rng, shapes[i % len(shapes)]) for i in range(24)], quota)
                  for key, (summary, quota, _) in evaluation.items()}
    utilities = defaultdict(list)
    for i in range(repetitions):
        thresholds = {key: conservative_threshold(rng.choice(samples), max(1, round(quota * (.8, 1, 1.2)[i % 3])))
                      for key, (samples, quota) in population.items()}
        for name, points in solutions.items():
            won = [key for key, bid in points.items() if key in thresholds and bid >= thresholds[key]]
            units = sum(evaluation[key][2] for key in won)
            achieved = sum(credits[key] for key in won)
            utilities[name].append(achieved + units)
    best = tuple(map(max, zip(*utilities.values(), strict=True)))
    return {key: {"mean": round(fmean(scores), 4), "worst": min(scores),
                  "p10": sorted(scores)[(repetitions - 1) // 10],
                  "max_regret": max(a - b for a, b in zip(best, scores, strict=True))}
            for key, scores in utilities.items()}


def verify(store, profile, bearer, rows):
    peers = defaultdict(list)
    for row in rows:
        peers[row["course_code"]].append(row)
    target_term = "2026-2"
    historical = sorted(row["observation"]["applicants"] / row["observation"]["quota"] for row in rows
                        if row["term"] < target_term and usable(row))
    results = {}
    for credit_load in (12, 15, 18):
        request = MileageRequest.model_validate({"settings": {"term": target_term, "campus_only": "sinchon",
            "minimum": credit_load, "maximum": credit_load, "target": credit_load,
            "free_days": [4], "required": ["ECO1101"]},
            "progression_year": 2, "college": "commerce_economics", "entry": "regular"})
        _, ctx, states, evidence, held, policy, locks, floors, _ = prepare_strategy(profile, request, bearer, store)
        baseline = joint_problem(ctx, states, evidence, held, policy, locks, floors, ())
        assert baseline.maximize_usage()
        fractions, evaluation, credits = {}, {}, {}
        for key, bid in sorted(baseline.bids.items()):
            row = ctx.options[key].row
            code = row["course_code"]
            section_key = "-".join(row[field] for field in ("course_code", "section", "lab"))
            match = next((item for item in peers[code] if item["term"] == target_term
                          and item["campus"] == row["campus"] and item["section_key"] == section_key), None)
            target = {"course_code": code, "term": target_term, "campus": row["campus"],
                      "section_key": section_key, "observation": {"per_course_cap": bid.choice.cap}}
            fractions[key] = model_targets(target, peers, historical)
            credits[key] = float(ctx.options[key].section.credits)
            if match and usable(match) and (summary := BidSummary.from_observation(match["observation"])):
                evaluation[key] = (summary, match["observation"]["quota"], bid.choice.priority)
        proofs, solutions = {}, {}
        for name in (f"M{i}" for i in range(8)):
            bids = {}
            for key, row in baseline.bids.items():
                points = max(1, min(row.choice.cap, round(row.choice.cap * fractions[key][name])))
                bids[key] = replace(row, targets=(points,) * 3)
            started = perf_counter()
            result = JointProblem(ctx, bids, policy, locks, floors, ()).solve("balanced")
            _, issues, selected = validate_selection(ctx, states, evidence, held, policy, result["allocations"],
                                                    locks, floors)
            assert not issues and sum(row.choice.credits for row in selected) == 100 * credit_load
            assert sum(result["allocations"].values()) == sum(baseline.common_result["allocations"].values())
            solutions[name] = result["allocations"]
            proofs[name] = {"points": result["allocated_mileage"], "solver": result["solver_status"],
                            "validation_issues": len(issues), "observed": len(result["allocations"].keys() &
                                                                             evaluation.keys()),
                            "ms": round((perf_counter() - started) * 1000, 2)}
        results[credit_load] = {"candidates": len(baseline.bids), "observed_candidates": len(evaluation),
                                "results": proofs, "scores": {n: shared_scores(solutions, evaluation, credits, n)
                                                              for n in (100, 1000, 5000)}}
    return {"seed": SEEDS[1], "public_projection": len(rows), "temporal": temporal(rows, peers), "cases": results}


def run():
    settings = status(DEV_DIR, DEV_ID)
    os.environ.update(STUDENT_SUPABASE_URL=settings["API_URL"],
                      STUDENT_SUPABASE_PUBLISHABLE_KEY=settings["PUBLISHABLE_KEY"])
    api, store = LocalApi(settings), StudentStore()
    admin = settings["SERVICE_ROLE_KEY"]
    auth = {"email": f"mileage-{uuid4().hex}@example.invalid", "password": token_urlsafe(24)}
    account = api.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin,
                          data=auth | {"email_confirm": True})
    try:
        bearer = api.request("POST", "/auth/v1/token?grant_type=password", (200,), data=auth)["access_token"]
        (school,) = api.request("GET", "/rest/v1/universities?code=eq.YONSEI&select=id", (200,))
        api.request("POST", "/rest/v1/student_profiles", (201,), bearer=bearer,
                    data={"user_id": account["id"], "university_id": school["id"],
                          "admission_year": 2025, "major_type": "single", "progression_year": 2})
        (profile,) = api.request("GET", "/rest/v1/student_profiles?select=id", (200,), bearer=bearer)
        return verify(store, profile["id"], f"Bearer {bearer}", public_rows())
    finally:
        api.request("DELETE", f"/auth/v1/admin/users/{account['id']}", (200, 204), bearer=admin)


if __name__ == "__main__":
    print(json.dumps(run()))
