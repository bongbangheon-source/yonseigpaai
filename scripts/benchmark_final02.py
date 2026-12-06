"""Measure the same authenticated synthetic first-year inputs in both strategy paths."""

import argparse
import json
from contextlib import ExitStack
from pathlib import Path
from statistics import quantiles
from time import perf_counter
from unittest.mock import patch

from apps.api import freshman_routes, freshman_strategy
from scripts.evaluate_final01_fix import seed_profile, synthetic_student

TARGETS = {
    "profile": (freshman_routes, "owner_profile"),
    "catalogue": (freshman_routes, "term_catalogue"),
    "eligibility": (freshman_routes, "strategy_context"),
    "initial_strategy": (freshman_routes, "build_strategy"),
    "timetable_candidates": (freshman_strategy, "generate_timetable"),
    "joint_candidates": (freshman_strategy, "joint_candidates"),
    "replacement": (freshman_strategy, "replacement_options"),
}


def measure(count):
    with synthetic_student(False) as (client, _), ExitStack() as stack:
        profile = seed_profile(client, True)
        path = f"/v1/student/profiles/{profile}/first-year-strategy/preview"
        totals = {}

        def measured(name, fn):
            def call(*args, **kwargs):
                start = perf_counter()
                try:
                    return fn(*args, **kwargs)
                finally:
                    totals[name] = totals.get(name, 0) + (perf_counter() - start) * 1000
            return call

        for key, (module, name) in TARGETS.items():
            stack.enter_context(patch.object(module, name, measured(key, getattr(module, name))))

        def query(payload):
            totals.clear()
            started = perf_counter()
            response = client.post(path, json=payload)
            elapsed = (perf_counter() - started) * 1000
            response.raise_for_status()
            plan = response.json()["data"]
            assert plan["primary_timetable"] and not plan["primary_timetable"]["violations"]
            return plan, {**totals, "api": elapsed}

        settings = {"term": "2026-2", "minimum": 6, "maximum": 12, "target": 12,
                    "required": ["ECO1101"], "free_days": [4]}
        request = {"settings": settings, "progression_year": 1, "entry": "continuing"}
        first, _ = query(request)
        held, failed = [row["section"]["id"] for row in first["ordered_registration_actions"][:2]]
        recovery = request | {"successful_sections": [held], "failed_sections": [failed]}
        samples = {"baseline": [], "joint": [], "baseline_recovery": [], "joint_recovery": []}
        for _ in range(count):
            for category, body in (("baseline", request), ("joint", request | {"strategy": "F11"}),
                                   ("baseline_recovery", recovery), ("joint_recovery", recovery | {"strategy": "F11"})):
                plan, timing = query(body)
                if category.endswith("recovery"):
                    ids = plan["primary_timetable"]["selected_ids"]
                    assert held in ids and failed not in ids
                samples[category].append(timing)
        return samples


def summary(samples):
    result = {}
    for category, rows in samples.items():
        measures = {}
        for key in sorted({key for row in rows for key in row}):
            values = [row[key] for row in rows if key in row]
            cuts = quantiles(values, n=100, method="inclusive")
            measures[key] = {"p50": cuts[49], "p95": cuts[94], "p99": cuts[98]}
        result[category] = measures
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--count", type=int, default=10)
    args = cli.parse_args()
    if args.count < 2:
        raise ValueError("At least two samples per condition are required.")
    samples = measure(args.count)
    aggregates = summary(samples)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump({"samples": samples, "summary": aggregates}, out, indent=2)
    print(json.dumps({key: value["api"] for key, value in aggregates.items()}))


if __name__ == "__main__":
    main()
