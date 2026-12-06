"""Benchmark the same protected planning input without retaining personal records."""

import argparse
import io
import json
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile
from collections import Counter
from functools import wraps
from pathlib import Path
from unittest.mock import patch


def timed(function, totals):
    @wraps(function)
    def call(*args, **kwargs):
        start = time.perf_counter()
        try:
            return function(*args, **kwargs)
        finally:
            totals[function.__name__ + "_calls"] += 1
            totals[function.__name__ + "_seconds"] += time.perf_counter() - start

    return call


def run(catalogue_path, iterations, diagnostic_seconds=None):
    from apps.api import personal_roadmap as roadmap
    from apps.api.roadmap_inputs import PersonalRoadmapRequest
    from scripts.verify_personal_roadmap import protected_roadmap_profile

    profile, comparison, _, pending, _ = protected_roadmap_profile()
    catalogue = json.loads(catalogue_path.read_bytes())
    terms = [{"term": key, "cap": "18", "desired": "15"}
             for key in ("2027-1", "2027-2", "2028-1", "2028-2", "2029-1")]
    settings = PersonalRoadmapRequest(terms=terms, target_term=terms[-1]["term"], portal_pending_total=pending,
                                      route="regular_single")
    runs = []
    for index in range(iterations):
        totals = Counter()
        names = ("audit_for", "compile_goals", "candidate_catalogue", "independent_check", "optimize")
        functions = {name: getattr(roadmap, name) for name in names}
        if diagnostic_seconds:
            same_model = functions["optimize"]

            def diagnosis(*args, solver=same_model, **kwargs):
                if kwargs["full"]:
                    kwargs["seconds"] = diagnostic_seconds
                return solver(*args, **kwargs)

            functions["optimize"] = diagnosis
        cpu_start = time.process_time()
        with patch.multiple(roadmap, **{name: timed(function, totals) for name, function in functions.items()}):
            answer = roadmap.personal_roadmap(profile, catalogue, settings)
        totals["process_cpu_seconds"] = time.process_time() - cpu_start
        plans = [{"label": label, "solver": plan["solver_status"], "optimal": plan["optimal"],
                  "status": plan["status"], "planned_credits": plan["credits"],
                  "audit": plan["independent_audit"]["status"],
                  "gaps": {slot["requirement_id"]: slot["gap"] for slot in plan["unassigned"]}}
                 for label, plan in zip("ABC", answer["alternatives"], strict=False)]
        runs.append({"mode": "cold" if index == 0 else "warm", "metrics": answer.get("metrics"),
                     "calls_and_seconds": dict(totals), "status": answer["status"], "plans": plans})
    return {"catalogue_version": catalogue["source_version"], "sections": len(catalogue["sections"]),
            "diagnostic_full_solve_seconds": diagnostic_seconds,
            "courses": len(catalogue["courses"]), "b01": comparison["completion_comparison"],
            "b02": comparison["history_comparison"], "runs": runs, "p50_ms": statistics.median(
                item["metrics"]["total_ms"] for item in runs if item["metrics"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalogue", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--baseline-ref")
    parser.add_argument("--iterations", type=int, choices=(1, 2, 3, 4, 5), default=3)
    parser.add_argument("--diagnostic-seconds", type=int, choices=(4, 6, 8),
                        help="Inspect feasibility with a larger limit. Do not use for release speed metrics.")
    flags = parser.parse_args()
    if flags.baseline_ref:
        folder = flags.output.resolve().parent
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="baseline-", dir=folder) as scratch:
            root = Path(scratch).resolve()
            assert root.parent == folder
            package = subprocess.check_output(
                ["git", "-c", f"safe.directory={Path.cwd().as_posix()}", "archive", "--format=zip", flags.baseline_ref,
                 "apps/api"], timeout=30)
            with zipfile.ZipFile(io.BytesIO(package)) as archive:
                for name in archive.namelist():
                    assert (root / name).resolve().is_relative_to(root)
                archive.extractall(root)
            from types import ModuleType

            modules = ModuleType("apps")
            modules.__path__ = [str(root / "apps")]
            sys.modules["apps"] = modules
            outcome = run(flags.catalogue, flags.iterations, flags.diagnostic_seconds)
    else:
        outcome = run(flags.catalogue, flags.iterations, flags.diagnostic_seconds)
    flags.output.write_text(json.dumps(outcome, default=str, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
