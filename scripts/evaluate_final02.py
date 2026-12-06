"""Freeze 36 official-catalogue conditions, then run paired synthetic clocks."""

import argparse
import json
from hashlib import sha256
from itertools import product
from pathlib import Path
from time import perf_counter

from apps.api.freshman_dynamic import Action, candidate_policies
from apps.api.freshman_simulation import evaluate

PATH = "/v1/student/first-year-strategy/preview"
SEEDS = {100: 512, 1000: 94127, 5000: 73198463}
MODES = ("baseline", "campus", "free_day", "afternoon", "preferred", "held_failure")


def preview(client, request):
    response = client.post(PATH, json=request)
    response.raise_for_status()
    return response.json()["data"]


def freeze():
    from scripts.evaluate_final01_fix import synthetic_student

    with synthetic_student(False) as (client, _):
        for term, target, mode in product(("2026-1", "2026-2"), (12, 15, 18), MODES):
            required = ["ECO1103" if term == "2026-1" else "ECO1101"]
            settings = {"term": term, "minimum": 6, "target": target, "maximum": target, "required": required}
            if mode == "campus":
                settings.update(campus_only="sinchon", major_target=9)
            if mode == "free_day":
                settings.update(free_days=[4])
            if mode == "afternoon":
                settings.update(hours={"start": 720, "end": 1440})
            if mode == "preferred":
                settings.update(preferred=["ECO1104", "ECO2101"], preferred_free_days=[0])
            request = {"settings": settings, "progression_year": 1, "admission_year": 2026, "admission_semester": 1,
                       "entry": "first_entry" if term == "2026-1" else "continuing", "strategy": "F8"}
            if mode == "held_failure":
                actions = preview(client, request)["ordered_registration_actions"]
                if len(actions) >= 2:
                    request.update(successful_sections=[actions[0]["section"]["id"]],
                                   failed_sections=[actions[1]["section"]["id"]])
            plan = preview(client, request)
            selected = plan["primary_timetable"]
            exact = "TARGET_FOUND" if selected and float(selected["credits"]) >= target else None
            if not exact:
                strict = preview(client, request | {"settings": {**settings, "minimum": target}})
                exact = strict["validation_status"]
                if strict["primary_timetable"]:
                    plan = strict
                    exact = "TARGET_FOUND_EXACT"
                exact_details = {"solver_status": (strict.get("diagnostics") or {}).get("solver_status"),
                                 "search_issues": (strict.get("diagnostics") or {}).get("search_issues")}
            else:
                exact_details = None
            yield {"id": f"{term}/{target}/{mode}", "request": request, "target_status": exact,
                   "target_proof": exact_details, "validation": plan["validation_status"], "search": plan.get("dynamic_search"),
                   "historical_orders": plan["policy_order_comparison"], "preserved": plan["preserved_sections"],
                   "planned_credits": plan["planned_credits"], "timing": plan.get("performance", {}),
                   "request_ms": plan["request_processing_ms"]}


def compare(case, repetitions, seed):
    search = case["search"]
    if not search:
        return None
    request = case["request"]
    held, failed = frozenset(case["preserved"]), frozenset(request.get("failed_sections", []))
    target = request["settings"]["target"]
    rows = {row["key"]: Action(**row) for row in search["rows"]}
    plans = tuple(map(tuple, search["plans"]))
    for plan in plans:
        assert held.issubset(plan) and not failed.intersection(plan)
        assert len({rows[key].course for key in plan}) == len(plan)
        assert sum(rows[key].credits for key in plan) <= request["settings"]["maximum"]
    policies = candidate_policies(rows, plans, held, target, case["historical_orders"])
    return evaluate(rows, policies, held, target, repetitions=repetitions, seed=seed, blocked=failed)


def write(path, data):
    with path.open("x", encoding="utf-8") as out:
        json.dump(data, out, ensure_ascii=False, separators=(",", ":"))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("fixtures", type=Path)
    cli.add_argument("output", type=Path, nargs="?")
    cli.add_argument("--repetitions", type=int, choices=SEEDS, default=5000)
    cli.add_argument("--seed", type=int)
    args = cli.parse_args()
    if not args.output:
        cases = []
        for case in freeze():
            cases.append(case)
            print(case["id"], case["target_status"], len((case["search"] or {}).get("plans", [])), flush=True)
        assert len(cases) == len({row["id"] for row in cases}) == 36
        write(args.fixtures, cases)
        return
    source = args.fixtures.read_bytes()
    seed = args.seed if args.seed is not None else SEEDS[args.repetitions]
    cases = {}
    started = perf_counter()
    for index, case in enumerate(json.loads(source)):
        summary = compare(case, args.repetitions, seed + index)
        cases[case["id"]] = summary
        print(case["id"], summary is not None, flush=True)
    write(args.output, {"fixture_sha256": sha256(source).hexdigest(), "base_seed": seed, "cases": cases,
                        "seconds": round(perf_counter() - started, 2)})


if __name__ == "__main__":
    main()
