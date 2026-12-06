"""Freeze synthetic profiles and full official candidate sets for FINAL-03."""

import argparse
import json
from collections import Counter, defaultdict
from contextlib import ExitStack
from dataclasses import replace
from hashlib import sha256
from itertools import product
from pathlib import Path
from time import perf_counter

from apps.api.mileage_allocation import optimize_bids
from apps.api.mileage_joint import JointProblem, fixed_selection_maximum
from apps.api.mileage_robust import ROBUST
from apps.api.mileage_strategy import bid_options, joint_problem, validate_selection
from apps.api.mileage_strategy_routes import MileageRequest, prepare_strategy
from apps.api.personal_timetable import generate_timetable
from apps.api.roadmap_inputs import term_index
from apps.api.student_store import StudentStore
from apps.api.timetable_inputs import term_catalogue
from scripts.audit_final03 import history_audit
from scripts.evaluate_final01_fix import synthetic_student
from scripts.verify_joint_mileage import model_targets, public_rows, usable

TERMS = tuple(f"{year}-{semester}" for year, semester in product(range(2023, 2027), (1, 2)))
MODES = ("standard", "third", "senior", "early", "double", "minor", "retake", "held", "partial", "infeasible")
PROFILES = ((2025, 2, "single"), (2024, 3, "single"), (2023, 4, "single"),
            (2023, 2, "single"), (2024, 3, "double"), (2024, 3, "minor"),
            (2024, 3, "single"), (2025, 2, "single"), (2025, 2, "single"), (2025, 2, "single"))


def write(path, obj):
    with path.open("x", encoding="utf-8") as out:
        json.dump(obj, out, ensure_ascii=False, separators=(",", ":"))


def source(store):
    catalogues = {term: term_catalogue(store, term)[0] for term in TERMS}
    by_id = {row["id"]: row for group in catalogues.values() for row in group}
    from apps.api.mileage_routes import mileage_batch

    codes = sorted({row["course_code"] for row in by_id.values()})
    projection = [row for offset in range(0, len(codes), 80) for row in mileage_batch(store, codes[offset:offset+80])]
    assert set(by_id) == {row["section_id"] for row in projection}
    for row in projection:
        row["instructor_names"] = by_id[row["section_id"]].get("instructor_names") or []
    historic = public_rows()
    missing = set(by_id) - {row["section_id"] for row in historic}
    fields = {"catalogue_count": len(by_id), "status": dict(Counter(row["status"] for row in by_id.values())),
              "by_term": {key: len(rows) for key, rows in catalogues.items()}, "public_projection": len(projection),
              "legacy_scope": len(historic), "observations": sum(bool(row["observation"]) for row in projection),
              "suppressed": sum(bool((row["observation"] or {}).get("aggregate_suppressed")) for row in projection),
              "scope_difference": [{key: by_id[id_][key] for key in ("course_code", "term", "section", "lab")}
                                   for id_ in sorted(missing)]}
    return catalogues, projection, fields


def profile_for(client, mode):
    cohort, year, major = PROFILES[MODES.index(mode)]
    response = client.post("/v1/student/profiles", json={"admission_year": cohort, "admission_semester": 1,
                                                         "progression_year": year, "major_type": major})
    response.raise_for_status()
    profile = response.json()["data"]["id"]
    if mode == "retake":
        review = client.post(f"/v1/imports?profile_id={profile}", headers={"Content-Type": "text/csv"}, content=(
            b"term,course_code,course_name,credits,grade,status\n2024-1,ECO1103,Synthetic,3,F,completed"))
        review.raise_for_status()
        item = review.json()["data"]
        client.post(f"/v1/imports/{item['id']}/confirm",
                    json={"records": item["preview"]["records"]}).raise_for_status()
    return profile


def input_for(term, target, mode, rows):
    courses = ["ECO1101" if term == "2026-2" else "ECO1103"]
    settings = {"term": term, "minimum": target, "target": target, "maximum": target, "required": courses,
                "campus_only": "sinchon"}
    if mode == "standard":
        settings["free_days"] = [4]
    elif mode == "third":
        settings.update(major_target=9, preferred=["ECO2101", "ECO3122"])
    elif mode == "senior":
        settings.update(advanced_target=6, preferred_free_days=[0, 4])
    elif mode == "early":
        settings.update(hours={"start": 720, "end": 1440}, maximum=min(18, target + 3), minimum=target-3)
    elif mode == "double":
        settings.update(route="economics_primary_double", recognition={"other_major": "applied_statistics"},
                        required=courses + ["STA1002"], minimum=6)
    elif mode == "minor":
        settings.update(route="minor", recognition={"other_major": "other"}, preferred=["ECO1104"], minimum=6)
    elif mode == "retake":
        settings.update(retake=["ECO1103"], required=["ECO1103"], minimum=6)
    elif mode == "held":
        eligible = [row for row in rows if row["course_code"] == courses[0]
                    and row["campus"] == "sinchon" and row["status"] == "open"]
        if eligible:
            settings.update(fixed_sections=[eligible[0]["id"]], minimum=6)
    elif mode == "partial":
        settings.update(free_days=[2], excluded=["ECO1104"], minimum=6)
    elif mode == "infeasible":
        settings.update(campus_only="international", required=["ECO4999"])
    return MileageRequest.model_validate({"settings": settings, "progression_year": 2,
        "college": "commerce_economics", "entry": "regular", "available_budget": 36 if mode == "partial" else None})


def fixed_maximum(points, bids, policy, locks):
    allocation = points.copy()
    while sum(allocation.values()) < policy.budget:
        full = sum(p == policy.full_cap for p in allocation.values())
        options = [k for k in sorted(allocation) if k not in locks and allocation[k] < bids[k].choice.cap
                   and (allocation[k]+1 != policy.full_cap or full < policy.maximum_full_cap)]
        if not options:
            break
        allocation[options[0]] += 1
    return allocation


def analyse_case(name, request, profile, bearer, store, peers, prior):
    start = perf_counter()
    base, ctx, states, evidence, held, policy, locks, floors, _ = prepare_strategy(profile, request, bearer, store)
    case = {"id": name, "request": request.model_dump(mode="json"), "stage": base["validation_status"],
            "prepare_ms": round((perf_counter()-start)*1000, 2), "held": sorted(held)}
    if ctx is None:
        return case
    start = perf_counter()
    joint = joint_problem(ctx, states, evidence, held, policy, locks, floors, (), include_risk=True)
    spent_rows = list(joint.bids)
    confirmed = {k for k in spent_rows if (ctx.eligibility.get(k) or {}).get("status") == "ELIGIBLE"}
    bounds = {"hard_conditional": joint.hard_usage(), "hard_confirmed": joint.hard_usage(allowed=confirmed)}
    common = joint.maximize_usage()
    case.update(global_bounds=bounds, full_solver_status=joint.common_status,
                candidates={"total_catalogue": len(ctx.options), "solver": len(joint.options),
                            "conditional": len(spent_rows)-len(confirmed), "confirmed": len(confirmed),
                            "invalid": len(ctx.options)-len(joint.options)},
                conflicts=[sorted(key) for key in joint.conflicts],
                prepare_and_common_ms=round((perf_counter()-start)*1000,2))
    if common is None:
        return case
    cases = {}
    data = {}
    fractions = {}
    target_term = request.settings.term
    for row in joint.options:
        key, code = row.section.id, row.section.course
        section = row.row
        match = next((x for x in peers[code] if x["section_id"] == key), None)
        data[key] = {"course": code, "credits": float(row.section.credits), "academic": row.audit_units,
                     "preferred": code in request.settings.preferred, "required": code in ctx.required,
                     "cap": joint.bids[key].choice.cap if key in joint.bids else None,
                     "eligibility": (ctx.eligibility.get(key) or {}).get("status"),
                     "observation": match["observation"] if match else None}
        if key in joint.bids:
            bid = joint.bids[key]
            fractions[key] = model_targets(
                {"course_code": code, "term": target_term, "campus": section["campus"],
                 "section_key": "-".join(section[k] for k in ("course_code","section","lab")),
                 "observation":{"per_course_cap":bid.choice.cap}}, peers, prior[target_term])
    base_scoped = joint.solve("balanced")
    goal_max = base_scoped["maximum_feasible_usage"]
    case.update(goal_max=goal_max, mileage_budget=policy.budget, rows=data)
    for label in (*[f"M{i}" for i in range(8)], "D0", "balanced", *ROBUST):
        begin = perf_counter()
        if label.startswith("M") and int(label[1:])<8 or label == "D0":
            custom = {}
            for key, bid in joint.bids.items():
                fraction = fractions[key]["without_recency" if label == "D0" else label]
                amount = max(1, min(bid.choice.cap, round(bid.choice.cap*fraction)))
                custom[key] = replace(bid, targets=(amount,)*3)
            result = JointProblem(ctx, custom, policy, locks, floors, ()).solve("balanced")
        else:
            result = base_scoped if label == "balanced" else joint.solve(label)
        assert result
        plan, issues, options = validate_selection(ctx,states,evidence,held,policy,result["allocations"],locks,floors)
        assert not issues and options and set(held) <= set(result["selected_ids"])
        plan_cap = fixed_selection_maximum(options, policy, locks)
        assert result["allocated_mileage"] <= plan_cap <= policy.budget
        assert goal_max is None or result["allocated_mileage"] == goal_max
        assert bounds["hard_conditional"]["upper"] is None or plan_cap <= bounds["hard_conditional"]["upper"]
        cases[label] = {**result, "plan_max": plan_cap, "credits": float(plan["credits"]),
                        "analysis_ms": round((perf_counter()-begin)*1000,2)}
    generated = generate_timetable(ctx)
    for plan in [generated,*generated["alternatives"]]:
        ids = plan["selected_ids"]
        options = bid_options(ctx, ids, states, evidence, held)
        if fixed := optimize_bids(options, policy, "balanced", locks, floors):
            cases["A"] = {**fixed, "selected_ids": ids, "allocated_mileage":sum(fixed["allocations"].values())}
            improved = fixed_maximum(fixed["allocations"], joint.bids, policy, locks)
            cases["B"] = {"selected_ids": ids, "allocations":improved, "allocated_mileage":sum(improved.values())}
            break
    plans = sorted({tuple(sorted(row["selected_ids"])) for row in cases.values()} |
                   {tuple(sorted(row["selected_ids"])) for row in generated["alternatives"]
                    if set(row["selected_ids"]) <= data.keys()})
    case.update(solutions=cases, recovery_pool=plans, targets=fractions,
                monotone_curves=sum(row.risk is not None for row in joint.bids.values()))
    return case


def freeze(directory):
    with ExitStack() as stack:
        _, owner = stack.enter_context(synthetic_student(False))
        from scripts.evaluate_final01_fix import DEV_DIR, DEV_ID, status

        env = status(DEV_DIR, DEV_ID)
        # The TestClient owns the same short-lived synthetic principal used for profile creation.
        assert owner and env["API_URL"].startswith("http://127.0.0.1:")
        store = StudentStore()
        catalogues, rows, coverage = source(store)
        for name, payload in (("data.json", coverage), ("history.json", history_audit(rows))):
            output = directory/name
            if output.exists():
                assert payload == json.loads(output.read_bytes())
            else:
                write(output, payload)
        peers = defaultdict(list)
        for row in rows:
            peers[row["course_code"]].append(row)
        prior = {term: sorted(row["observation"]["applicants"]/row["observation"]["quota"] for row in rows
                             if term_index(row["term"]) < term_index(term) and usable(row))
                 for term in ("2026-1","2026-2")}
        subjects = {}
        for mode in MODES:
            profile_client, _ = stack.enter_context(synthetic_student(False))
            subjects[mode] = profile_for(profile_client, mode), profile_client.headers["authorization"]
        cases = []
        for term, target, mode in product(("2026-1","2026-2"), (12,15,18), MODES):
            request = input_for(term, target, mode, catalogues[term])
            case = analyse_case(f"{term}/{target}/{mode}", request, *subjects[mode], store, peers, prior)
            cases.append(case)
            print(case["id"], case.get("full_solver_status", case["stage"]), case.get("goal_max"), flush=True)
        assert len(cases) == len({case["id"] for case in cases}) == 60
        path = directory/"cases.json"
        write(path, cases)
        print("cases_sha256", sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    freeze(parser.parse_args().directory)
