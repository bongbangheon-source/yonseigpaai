"""Repeat cold roadmap searches and export only aggregate protected evidence."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter

from apps.api.personal_roadmap import personal_roadmap
from apps.api.roadmap_inputs import PersonalRoadmapRequest
from scripts.evaluate_final04b_fix import check_response
from scripts.evaluate_final05_prep import credit_variants
from scripts.verify_personal_roadmap import protected_roadmap_profile

FIELDS = frozenset(("execution_status", "plan_status", "evidence_status", "eligibility_status",
                    "solver_status", "current_graduation_audit", "alternatives", "best_available_plan",
                    "remaining_requirements", "missing_sources", "conflicting_constraints", "reason_codes",
                    "recovery_options", "generation_metrics", "validation_result"))


def measure(profile, catalogue, settings, seed, *, alternatives=3):
    start = perf_counter()
    answer = personal_roadmap(profile, catalogue, settings, seed=seed, alternatives=alternatives)
    wall_ms = round((perf_counter() - start) * 1000, 1)
    assert FIELDS <= answer.keys()
    plans = answer["alternatives"]
    assert all(plan["status"] != "CONDITIONAL_PLAN" or
               (plan["independent_audit"]["status"] == "met" and not plan["unassigned"]) for plan in plans)
    assert all(plan["prerequisite_review"]["state"] == "ok" and
               plan["prerequisite_review"]["schedule"]["status"] in {"VERIFIED", "CONDITIONAL"} for plan in plans)
    assert not plans or answer["best_available_plan"] == plans[0]
    check_response("", profile, catalogue, answer)
    metrics = answer["generation_metrics"]
    if alternatives == 1:
        assert len(plans) <= 1
        assert all(not job["stage"].startswith("alternative") for job in metrics.get("search_attempts", []))
    return answer, {"state": answer["plan_status"], "strategies": dict(Counter(plan["strategy"] for plan in plans)),
                    "complete": sum(plan["status"] in {"VERIFIED_PLAN", "CONDITIONAL_PLAN"} for plan in plans),
                    "partial": sum(plan["status"] == "PARTIAL_PLAN" for plan in plans),
                    "remaining_requirements": [row["requirement_id"] for row in answer["remaining_requirements"]],
                    "modelled_exceptions": answer.get("unrepresented_requirements", []),
                    "optimal": sum(plan["optimal"] for plan in plans),
                    "total_ms": wall_ms, "first_valid_ms": metrics.get("first_valid_plan_ms"),
                    "first_complete_ms": metrics.get("first_complete_plan_ms"),
                    "solver_attempts": metrics.get("search_attempts", []),
                    "variables": metrics.get("solver_max_variables"), "constraints": metrics.get("solver_max_constraints"),
                    "rejected": metrics.get("rejected_candidates", 0), "secondary_seed": seed}


def distribution(runs, key):
    values = sorted(row[key] for row in runs if row[key] is not None)
    return {"samples": len(values), "p50": median(values), "p95": values[ceil(0.95 * len(values)) - 1]} if values else {}


def rollup(runs):
    return {"requests": len(runs), "structured": len(runs),
            "with_plan": sum(row["complete"] + row["partial"] > 0 for row in runs),
            "with_complete": sum(row["complete"] > 0 for row in runs),
            "with_partial": sum(row["partial"] > 0 for row in runs),
            "all_three_complete": sum(row["complete"] == 3 for row in runs),
            "complete_alternatives": sum(row["complete"] for row in runs),
            "partial_alternatives": sum(row["partial"] for row in runs),
            "objective_optimal_alternatives": sum(row["optimal"] for row in runs),
            "states": dict(Counter(row["state"] for row in runs)),
            "first_valid_ms": distribution(runs, "first_valid_ms"), "total_ms": distribution(runs, "total_ms"),
            "first_complete_ms": distribution(runs, "first_complete_ms"),
            "rejected_before_return": sum(row["rejected"] for row in runs),
            "recovered_complete_after_initial_failure": sum(
                row["complete"] > 0 and bool(row["solver_attempts"])
                and row["solver_attempts"][0]["status"] in {"UNKNOWN", "INFEASIBLE"} for row in runs),
            "preserved_complete_after_optional_timeout": sum(
                row["complete"] > 0 and any(job["status"] == "UNKNOWN" and job["stage"] == "alternative"
                                           for job in row["solver_attempts"]) for row in runs)}


def run_protected(catalogues, *, alternatives=3):
    profile, official, _, pending, _ = protected_roadmap_profile()
    terms = [{"term": term, "cap": "18", "desired": "15"}
             for term in ("2027-1", "2027-2", "2028-1", "2028-2", "2029-1")]
    settings = PersonalRoadmapRequest(terms=terms, target_term=terms[-1]["term"],
                                      portal_pending_total=pending, route="regular_single")
    result = {"students": 1, "b01": official["completion_comparison"], "b02": official["history_comparison"],
              "b02_cumulative": official["history_cumulative_comparison"],
              "b01_unverified_by_cause": official["unverified_cause_groups"]}
    for label, path in catalogues:
        data = path.read_bytes()
        catalogue = json.loads(data)
        runs = []
        for index in range(10):
            _, row = measure(profile, catalogue, settings, (0, 17, 31)[index % 3], alternatives=alternatives)
            runs.append(row)
            print(label, index + 1, row["complete"], row["total_ms"], flush=True)
        result[label] = {"snapshot_sha256": sha256(data).hexdigest(), "sections": len(catalogue["sections"]),
                         "catalogue_version": catalogue["source_version"], **rollup(runs), "runs": runs}
    return result


def run_synthetic(path, source, portable=None, *, alternatives=3):
    raw = source.read_bytes()
    inputs = [json.loads(line) for line in raw.splitlines() if line.strip()]
    assert len({row["id"] for row in inputs}) == len(inputs) == 60
    data = path.read_bytes()
    catalogue = json.loads(data)
    result = {"fixture_sha256": sha256(raw).hexdigest(), "snapshot_sha256": sha256(data).hexdigest(),
              "catalogue_version": catalogue["source_version"]}
    evidence = []
    for label, cases in (("frozen", inputs), ("pending_variants", list(credit_variants(inputs)))):
        runs = []
        for record in cases:
            settings = PersonalRoadmapRequest.model_validate(record["settings"])
            answer, row = measure(record["profile"], catalogue, settings, 0, alternatives=alternatives)
            before = check_response(record["id"].split("-", 2)[2], record["profile"], catalogue, answer)
            if "before" in record:
                assert before == record["before"]
            else:
                assert answer["totals"]["identified_assumed_earned"] == (3 if settings.include_in_progress else 0)
            runs.append(row | {"case": record["id"]})
            if portable is not None:
                evidence.append({
                    "case": record["id"], "plan_status": answer["plan_status"], "contract": sorted(FIELDS),
                    "completed": sorted(answer["totals"].get("confirmed_codes", ())),
                    "required": sorted(settings.required), "excluded": sorted(settings.excluded),
                    "alternatives": [{
                        "status": plan["status"], "audit": plan["independent_audit"]["status"],
                        "remaining": [row["requirement_id"] for row in plan["unassigned"]],
                        "terms": [{
                            "term": term["term"], "cap": str(term["effective"]), "mode": term["mode"],
                            "minimum": str(term.get("minimum", 0)), "credits": str(term["credits"]),
                            "courses": [{"code": course["code"], "credits": str(course["credits"]),
                                         "category": course["category"],
                                         "eligibility": course["registration_eligibility"]["status"]}
                                        for course in term["courses"]],
                        } for term in plan["terms"]],
                    } for plan in answer["alternatives"]],
                })
            print(record["id"], row["state"], row["complete"], row["partial"], flush=True)
        result[label] = {**rollup(runs), "runs": runs}
    if portable is not None:
        portable.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("protected", "synthetic"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--prep", type=Path, default=Path("artifacts/private/final05-prep"))
    parser.add_argument("--inputs", type=Path, default=Path("artifacts/private/final04b-fix/full-roadmap-cases.jsonl"))
    parser.add_argument("--portable", type=Path)
    parser.add_argument("--initial-plan", action="store_true")
    args = parser.parse_args()
    current = args.prep / "catalogue-release.json"
    alternatives = 1 if args.initial_plan else 3
    result = (run_protected((("legacy", args.prep / "baseline-catalogue.json"), ("current", current)), alternatives=alternatives)
              if args.mode == "protected" else run_synthetic(current, args.inputs, args.portable, alternatives=alternatives))
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
