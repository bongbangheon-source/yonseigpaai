"""Measure the same protected input model repeatedly, returning timing only."""

import json
from statistics import median, quantiles
from unittest.mock import patch

from apps.api.personal_roadmap import personal_roadmap
from apps.api.roadmap_inputs import PersonalRoadmapRequest, catalogue_input
from apps.api.student_store import StudentStore
from scripts.local_supabase import app_environment
from scripts.verify_personal_roadmap import protected_roadmap_profile


def run():
    profile, _, _, pending, _ = protected_roadmap_profile()
    with patch.dict("os.environ", app_environment()):
        catalogue = catalogue_input(StudentStore())
    periods = ("2027-1", "2027-2", "2028-1", "2028-2", "2029-1")
    settings = PersonalRoadmapRequest(target_term=periods[-1],
                                     terms=[{"term": term, "cap": "18", "desired": "15"} for term in periods],
                                     portal_pending_total=pending)
    personal_roadmap(profile, catalogue, settings)
    results = [personal_roadmap(profile, catalogue, settings)["metrics"] for _ in range(20)]
    fields = ("academic_ms", "candidates_and_goals_ms", "model_ms", "solve_ms", "review_ms", "total_ms")
    timings = {}
    for name in fields:
        values = [float(row[name]) for row in results]
        percentiles = quantiles(values, n=100, method="inclusive")
        timings[name] = {"p50": round(median(values), 2), "p95": round(percentiles[94], 2),
                         "p99": round(percentiles[98], 2)}
    return {"samples": len(results), "warmup": 1, "candidates": results[0]["candidates"], "ms": timings}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
