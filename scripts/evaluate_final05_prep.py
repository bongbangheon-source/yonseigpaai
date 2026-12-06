"""Re-evaluate the frozen synthetic profiles against a selected official catalogue."""

import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import median
from time import perf_counter

from apps.api.personal_roadmap import personal_roadmap
from apps.api.roadmap_inputs import PersonalRoadmapRequest
from scripts.evaluate_final04b_fix import check_response


def credit_variants(inputs):
    source = next(row for row in inputs if row["id"] == "2025-2-liberal")
    pending = {"id": "prep-pending-1", "course_code": "YCB1101", "term": "2027-1", "credits": "3",
               "grade": None, "predicted_grade": "P", "status": "in_progress", "category": "글쓰기"}
    for load in ("12", "15", "18"):
        for include in (True, False):
            fresh = source["profile"] | {"courses": [
                row for row in source["profile"]["courses"] if row["course_code"] != "YCB1101"
            ] + [pending]}
            settings = source["settings"] | {"terms": [row | {"cap": load} for row in source["settings"]["terms"]],
                                             "include_in_progress": include}
            yield {"id": f"2025-2-pending-cap-{load}-{str(include).lower()}", "profile": fresh, "settings": settings}


def run(inputs, catalogue, destination, cohort):
    durations = []
    alternatives = Counter()
    statuses = Counter()
    optimal = 0
    with destination.open("w", encoding="utf-8") as handle:
        for record in inputs:
            if cohort and not record["id"].startswith(cohort):
                continue
            profile = record["profile"]
            settings = PersonalRoadmapRequest.model_validate(record["settings"])
            began = perf_counter()
            response = personal_roadmap(profile, catalogue, settings)
            elapsed = perf_counter() - began
            family = record["id"].split("-", 2)[2]
            before = check_response(family, profile, catalogue, response)
            if "before" in record:
                assert before == record["before"], (record["id"], before, record["before"])
            else:
                expected = 3 if settings.include_in_progress else 0
                assert response["totals"]["identified_assumed_earned"] == expected
            statuses[response["status"]] += 1
            plans = response["alternatives"]
            optimal += sum(plan["optimal"] for plan in plans)
            alternatives.update(plan["status"] for plan in plans)
            durations.append(elapsed)
            handle.write(json.dumps({"id": record["id"], "before": before, "status": response["status"],
                                     "target": response["target_feasibility"]["status"], "seconds": elapsed,
                                     "metrics": response.get("metrics"), "alternatives": plans}, default=str) + "\n")
            handle.flush()
            print(record["id"], response["status"], len(plans), round(elapsed, 2), flush=True)
    return {"status": statuses, "plans": alternatives, "optimal": optimal, "cases": len(durations),
            "median_seconds": median(durations), "max_seconds": max(durations), "version": catalogue["source_version"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalogue", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--inputs", type=Path,
                        default=Path("artifacts/private/final04b-fix/full-roadmap-cases.jsonl"))
    parser.add_argument("--cohort", choices=("2024", "2025"))
    parser.add_argument("--credit-variants", action="store_true")
    args = parser.parse_args()
    with args.inputs.open(encoding="utf-8") as handle:
        inputs = [json.loads(line) for line in handle if line.strip()]
    assert len(inputs) == len({item["id"] for item in inputs}) == 60
    selected = list(credit_variants(inputs)) if args.credit_variants else inputs
    result = run(selected, json.loads(args.catalogue.read_bytes()), args.output, args.cohort)
    args.output.with_suffix(".json").write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
