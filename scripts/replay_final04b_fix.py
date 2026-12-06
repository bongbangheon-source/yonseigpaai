"""Reproduce a shared A13 result without a local database."""

import json
from pathlib import Path
from sys import argv
from unittest.mock import patch

from apps.api.personal_roadmap import personal_roadmap
from apps.api.roadmap_inputs import PersonalRoadmapRequest
from apps.api.roadmap_solver import solver_options
from scripts.evaluate_final04b_fix import check_response


def run(folder, identifier):
    catalogue = json.loads((folder / "public-catalogue-snapshot.json").read_bytes())
    with (folder / "full-roadmap-cases.jsonl").open(encoding="utf-8") as rows:
        case = next(value for line in rows if (value := json.loads(line))["id"] == identifier)
    profile = case["profile"]
    settings = PersonalRoadmapRequest.model_validate(case["settings"])
    stages = []

    def observed_solver(cp_model, model, *, seconds):
        solver, status = solver_options(cp_model, model, seconds=seconds)
        record = {"state": solver.status_name(status), "time_limit_s": seconds, "workers": 1, "seed": 0}
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            best, bound = solver.objective_value, solver.best_objective_bound
            record |= {"objective": best, "best_bound": bound,
                       "relative_gap": abs(best - bound) / max(1, abs(best))}
        stages.append(record)
        return solver, status

    with patch("apps.api.roadmap_solver.solver_options", side_effect=observed_solver):
        result = personal_roadmap(profile, catalogue, settings)
    check_response(identifier.split("-", 2)[2], profile, catalogue, result)
    return {"case": identifier, "recorded_status": case["status"], "replayed_status": result["status"],
            "target": result["target_feasibility"]["status"], "alternatives": len(result["alternatives"]),
            "catalogue_version": catalogue["source_version"], "metrics": result.get("metrics"), "stages": stages}


if __name__ == "__main__":
    print(json.dumps(run(Path(argv[1]), argv[2]), indent=2, default=str))
