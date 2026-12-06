"""Run a fresh search at each seed for the authorized local protected evaluation."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from apps.api.roadmap_inputs import PersonalRoadmapRequest
from scripts.evaluate_final05_prep_fix import measure, rollup
from scripts.verify_personal_roadmap import protected_roadmap_profile


def protected(catalogues):
    profile, official, _, pending, _ = protected_roadmap_profile()
    terms = [
        {"term": term, "cap": "18", "desired": "15"}
        for term in ("2027-1", "2027-2", "2028-1", "2028-2", "2029-1")
    ]
    settings = PersonalRoadmapRequest(
        terms=terms,
        target_term=terms[-1]["term"],
        portal_pending_total=pending,
        route="regular_single",
    )
    result = {
        "students": 1,
        "b01": official["completion_comparison"],
        "b02": official["history_comparison"],
    }
    for label, path in catalogues:
        raw = path.read_bytes()
        catalogue = json.loads(raw)
        runs = []
        for seed in range(20):
            _, row = measure(profile, catalogue, settings, seed, alternatives=1)
            runs.append(row)
            print(label, seed + 1, row["state"], row["total_ms"], flush=True)
        result[label] = {
            "sha256": sha256(raw).hexdigest(),
            "sections": len(catalogue["sections"]),
            "source_version": catalogue["source_version"],
            **rollup(runs),
            "max_ms": max(run["total_ms"] for run in runs),
            "each_complete": [run["complete"] == 1 for run in runs],
            "unsolicited_alternative_searches": sum(
                job["stage"].startswith("alternative")
                for run in runs
                for job in run["solver_attempts"]
            ),
            "selected_plan_valid": [not run["remaining_requirements"] for run in runs],
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("legacy", type=Path)
    parser.add_argument("current", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    evidence = protected((("legacy", args.legacy), ("current", args.current)))
    args.output.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
