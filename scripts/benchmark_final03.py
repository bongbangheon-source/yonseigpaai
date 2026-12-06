"""Authenticated benchmark for identical baseline, CVaR and recovery inputs."""

import argparse
import json
from contextlib import ExitStack
from pathlib import Path
from statistics import quantiles
from time import perf_counter
from unittest.mock import patch

from apps.api import mileage_policy_analysis, mileage_strategy, mileage_strategy_routes
from apps.api.mileage_joint import JointProblem
from scripts.evaluate_final01_fix import seed_profile, synthetic_student

TARGETS = {
    "profile_and_confirmed_records": (mileage_strategy_routes, "owner_profile"),
    "catalogue": (mileage_strategy_routes, "term_catalogue"),
    "eligibility_and_competition": (mileage_strategy_routes, "section_rules"),
    "history_rpc": (mileage_strategy_routes, "mileage_batch"),
    "recency": (mileage_policy_analysis, "weighted_history"),
    "risk_curve": (mileage_strategy, "risk_curve"),
    "cp_sat_model": (JointProblem, "__init__"),
    "maximum_usage": (JointProblem, "maximize_usage"),
    "joint_solve": (JointProblem, "solve"),
    "verify": (mileage_strategy, "validate_selection"),
    "alternatives": (mileage_strategy, "replacement_options"),
}


def run(count):
    with synthetic_student(False) as (client, _), ExitStack() as stack:
        profile = seed_profile(client, False)
        route = f"/v1/student/profiles/{profile}/mileage-strategy"
        elapsed = {}

        def watch(key, function):
            def timed(*args, **kwargs):
                start = perf_counter()
                try:
                    return function(*args, **kwargs)
                finally:
                    elapsed[key] = elapsed.get(key, 0) + 1000*(perf_counter()-start)
            return timed

        for name, (module, member) in TARGETS.items():
            stack.enter_context(patch.object(module, member, watch(name, getattr(module, member))))

        request = {"settings": {"term": "2026-2", "minimum": 6, "target": 12, "maximum": 12,
                                "free_days": [4], "required": ["ECO1101"]},
                   "progression_year": 2, "college": "commerce_economics", "entry": "regular"}

        def query(end, payload):
            elapsed.clear()
            started = perf_counter()
            response = client.post(route+end, json=payload)
            millis = 1000*(perf_counter()-started)
            response.raise_for_status()
            plan = response.json()["data"]
            assert plan["primary_timetable"] and not plan["primary_timetable"]["violations"]
            return plan, {**elapsed, "api": millis}

        initial, _ = query("/preview", request)
        win = next(row["id"] for row in initial["allocation_details"] if row["course"] == "ECO1101")
        fail = next(key for key in initial["allocations"] if key != win)
        recovery = {"request": request, "successful_sections": [win], "failed_sections": [fail]}
        measures = {"balanced": [], "M11": [], "recovery": []}
        for _ in range(count):
            for key, samples in measures.items():
                if key == "recovery":
                    response, times = query("/recover", recovery)
                    assert win in response["primary_timetable"]["selected_ids"]
                    assert fail not in response["primary_timetable"]["selected_ids"]
                else:
                    response, times = query("/preview", {**request, "strategy":key})
                    assert sum(response["allocations"].values()) == response["maximum_feasible_usage"]
                samples.append(times)
    output = {}
    for name, rows in measures.items():
        summary = {}
        for stage in sorted({k for row in rows for k in row}):
            items = [row[stage] for row in rows if stage in row]
            cuts = quantiles(items,n=100,method="inclusive")
            summary[stage] = {"p50":cuts[49], "p95":cuts[94], "p99":cuts[98]}
        output[name] = summary
    return {"count":count, "summary":output, "samples":measures}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--count", type=int, default=10)
    options = parser.parse_args()
    if options.count < 2:
        raise ValueError("count must be at least two")
    result = run(options.count)
    with options.output.open("x",encoding="utf-8") as stream:
        json.dump(result,stream)
    print(json.dumps({k:v["api"] for k,v in result["summary"].items()}))
