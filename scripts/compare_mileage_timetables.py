"""Compare four search structures on official local offerings with a synthetic profile."""

import argparse
import json
from dataclasses import replace
from hashlib import sha256
from random import Random
from statistics import fmean
from time import perf_counter

from apps.api.enrollment import MileagePolicy
from apps.api.freshman_strategy import replacement_options
from apps.api.mileage_joint import (
    JointProblem,
    bid_utility,
    competition_cost,
    utility_weight,
)
from apps.api.mileage_policy_analysis import BidSummary
from apps.api.mileage_strategy import (
    bid_options,
    legacy_preview,
    section_rules,
    validate_selection,
)
from apps.api.personal_roadmap_routes import encoded
from apps.api.personal_timetable import build_context
from apps.api.planning import solver_options
from apps.api.student_store import StudentStore
from apps.api.timetable_inputs import PersonalTimetableRequest, term_catalogue
from scripts.verify_joint_mileage import public_rows

TERM = "2026-2"
PROFILE = {"cohort": 2025, "major_type": "single", "certifications": [], "courses": [], "incomplete_records": False,
           "academic_profile": {"departments": {"code": "ECON"}}, "last_import": None}
CASES = {
    "no_special": {},
    "friday_required": {"free_days": [4]},
    "friday_preferred": {"preferred_free_days": [4]},
    "no_mornings": {"hours": {"start": 720, "end": 1440}},
    "attendance": {"max_attendance_days": 3},
    "campus": {"campus_only": "sinchon"},
    "combined": {"free_days": [4], "hours": {"start": 720, "end": 1440}, "max_attendance_days": 3},
    "restrictive": {"free_days": [0, 1, 2, 3, 4]},
    "locked": {},
    "required_course": {"required": ["ECO1101", "ECO2102"]},
}


def evaluate(case, points, states, evidence, ctx, policy, locks, current):
    if not points:
        return {"status": "no_candidate"}
    plan, issues, bids = validate_selection(ctx, states, evidence, set(), policy, points, locks, {})
    if issues or not bids:
        raise RuntimeError(f"invalid_comparison_plan:{case}")
    policy_value = sum(utility_weight(row, "balanced") * bid_utility(row, points[row.choice.section], 1)
                       - 4 * competition_cost(row) for row in bids)
    matched = [(key, BidSummary.from_observation(current.get(key)), (current.get(key) or {}).get("quota"))
               for key in points]
    matched = [(key, summary, quota) for key, summary, quota in matched if summary and quota]
    trials = []
    for sequence in range(100):
        won = 0
        for key, summary, quota in matched:
            seed = int.from_bytes(sha256(f"joint-eval-27705:{key}:{sequence}".encode()).digest()[:8])
            rng = Random(seed)
            sample = summary.sample(rng, ("polar", "middle", "mixed")[sequence % 3])
            n = sum(count for bid, count in sample.items() if bid > points[key])
            won += n + rng.random() * sample.get(points[key], 0) < quota
        trials.append(won)
    return {"status": plan["status"], "mileage": sum(points.values()), "credits": plan["credits"],
            "attendance": plan["metrics"]["attendance_days"], "friday_free": 4 in plan["metrics"]["free_days"],
            "academic_major_credits": plan["major_credits"], "policy_value": policy_value, "hard_violations": 0,
            "synthetic_wins": round(fmean(trials), 3) if matched else None, "simulation_covered": len(matched),
            "choices": [{"course": states[key]["course"], "section": states[key]["section"],
                         "cap": states[key]["cap"], "mileage": points[key],
                         "competition": evidence[key]["recent_weighted_competition"],
                         "academic": next(row.factors[0] for row in bids if row.choice.section == key),
                         "meetings": [[block.day, block.start, block.end] for block in ctx.options[key].section.meetings
                                      if block.mode not in {"exam", "video_free"}],
                         "alternatives": [f"{item['section']['course_code']}-{item['section']['section']}"
                                          for item in replacement_options(ctx, plan, ctx.options[key], limit=2)]}
                        for key in sorted(points)]}


def compare(rows, scope, history, case, constraints, credits=12):
    inputs = {"term": TERM, "minimum": credits, "target": credits, "maximum": credits,
              "required": ["ECO1101"], **constraints}
    settings = PersonalTimetableRequest.model_validate(inputs)
    ctx = build_context(PROFILE, rows, scope, settings)
    ctx, states, evidence = section_rules(ctx, history, 2, set())
    bids = {row.choice.section: row for row in bid_options(ctx, [key for key in ctx.options if not ctx.excluded[key]],
                                                          states, evidence, set(), joint=True)}
    locks = {}
    if case == "locked":
        key = next(key for key, value in states.items() if value["course"] == "ECO1101" and value["section"] == "01"
                   and key in bids)
        locks[key] = 7
        ctx = replace(ctx, required_sections=frozenset(locks))
    current = {row["section_id"]: row["observation"] for row in history if row["term"] == TERM}
    policy = MileagePolicy(budget=72, maximum_credits=credits * 100, maximum_courses=20, maximum_full_cap=1, full_cap=36)

    def result(points):
        return evaluate(case, points, states, evidence, ctx, policy, locks, current)

    start = perf_counter()
    previous = legacy_preview(ctx, states, evidence, set(), policy, "balanced", locks, {})
    baseline = {**result(previous.get("allocations")), "scope": previous.get("optimization_scope"),
                "ms": round((perf_counter() - start) * 1000, 2),
                "strategies": {name: row["mileage_used"] for name, row in previous.get("strategy_comparison", {}).items()}}

    start = perf_counter()
    structure = JointProblem(ctx, bids, policy, locks, {}, ())
    model = structure.model
    risk = sum(competition_cost(row) * structure.selected[key] for key, row in bids.items())
    competition = feedback = {}
    best = None
    for index in range(4):
        model.minimize(risk)
        solver, status = solver_options(structure.cp_model, model, seconds=.7)
        if status not in {structure.cp_model.OPTIMAL, structure.cp_model.FEASIBLE}:
            break
        ids = {key for key, variable in structure.selected.items() if solver.boolean_value(variable)}
        instance = JointProblem(ctx, bids, policy, locks, {}, ())
        for key, variable in instance.selected.items():
            instance.model.add(variable == int(key in ids))
        plan = instance.solve("balanced")
        if plan:
            summary = result(plan["allocations"])
            if index == 0:
                competition = {**summary, "scope": "fixed_competition_first_timetable", "ms": round(
                    (perf_counter() - start) * 1000, 2)}
            rank = (plan["allocated_mileage"], summary["policy_value"])
            if best is None or rank > best:
                best, feedback = rank, summary
        model.add(sum(1 - var if key in ids else var for key, var in structure.selected.items()) >= 1)
        # Give a previously selected high-burden set less priority on the next iteration.
        risk += sum(structure.selected[key] for key in ids) * 3
    feedback = {**feedback, "scope": "searched_feedback_timetables", "ms": round((perf_counter() - start) * 1000, 2)}

    start = perf_counter()
    joint = JointProblem(ctx, bids, policy, locks, {}, ()).solve("balanced")
    duration = round((perf_counter() - start) * 1000, 2)
    combined = {**result(joint["allocations"] if joint else None), "ms": duration,
                "scope": joint["optimality_scope"] if joint else None,
                "maximum_usage": joint["maximum_feasible_usage"] if joint else None}
    robust = JointProblem(ctx, bids, policy, locks, {}, ()).solve("robust") if joint else None
    return {"candidates": len(bids), "legacy": baseline, "competition": competition, "feedback": feedback,
            "joint": combined, "robust_state": robust["solver_status"] if robust else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=(*CASES, "credits_15", "credits_18"))
    args = parser.parse_args()
    history = public_rows()
    rows, scope = term_catalogue(StudentStore(), TERM)
    cases = {key: compare(rows, scope, history, key, settings) for key, settings in CASES.items()
             if not args.case or args.case == key}
    cases.update({f"credits_{credits}": compare(rows, scope, history, "no_special", {}, credits)
                  for credits in (15, 18) if not args.case or args.case == f"credits_{credits}"})
    print(json.dumps(encoded(cases)))


if __name__ == "__main__":
    main()
