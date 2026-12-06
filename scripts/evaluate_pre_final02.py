"""Versioned audit of preserved synthetic counseling records."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

CONTRACT = "pre-final-02-v1"
STATES = {"COMPLETE": "PLAN_COMPLETE", "CONDITIONAL": "PLAN_CONDITIONAL",
          "NEEDS_INFORMATION": "NEEDS_INFORMATION", "INFEASIBLE": "INFEASIBLE",
          "DATA_UNAVAILABLE": "DATA_UNAVAILABLE", "FAILED": "EXECUTION_FAILED"}


def evaluation_state(response):
    outcome = response.get("planning_outcome") or {}
    tasks = (response.get("trace") or {}).get("tasks", [])
    if (outcome.get("execution_status") == "FAILED" or response.get("answer_status") == "TOOL_ERROR"
            or any(task.get("status") in {"TOOL_ERROR", "EXECUTION_FAILED"} for task in tasks)):
        return "EXECUTION_FAILED"
    return STATES.get(outcome.get("plan_status"), "EXECUTION_FAILED")


def inspect(before, after):
    previous = {row["id"]: row["basic"]["response"] for row in before["results"]}
    rows = []
    fields = ("term", "free_days", "required", "campus", "morning", "target", "teamwork")
    for row in after["results"]:
        if not 91 <= int(row["id"].split("-")[-1]) <= 100:
            continue
        measured = row["hybrid"]
        response = measured["response"]
        initial = previous[row["id"]]
        current = response["context"]
        controls = row["basic"]["response"]["context"]
        preserved = all(current.get(key) == controls.get(key) for key in fields)
        tasks = response["trace"]["tasks"]
        components = response["components"]
        valid_parts = [item for item in components
                       if not (item.get("planning_outcome") or {}).get("constraint_violations")]
        missing = (response["planning_outcome"]["missing_inputs"] == ["target_graduation_term"]
                   and current.get("target_term") is None)
        state = evaluation_state(response)
        accepted = response["provider"].get("route") == "HYBRID_ACCEPTED"
        diagnosis = next((task.get("status") for task in tasks if task["tool"] == "audit_graduation"), None)
        rows.append({"id": row["id"], "legacy": measured["status"], "legacy_basic_before": initial["status"],
                     "state": state, "server_status": response["status"], "provider_accepted": accepted,
                     "intent": response["primary_intent"], "missing_target": missing, "preserved": preserved,
                     "controls": {key: current.get(key) for key in fields}, "question": response["answer"],
                     "audit": diagnosis,
                     "timetable": [item["status"] for item in valid_parts
                                   if item["intent"]["intent"] == "timetable"],
                     "tools": [{"tool": task["tool"], "status": task["status"]} for task in tasks],
                     "appropriate": state == "NEEDS_INFORMATION" and accepted and missing and preserved
                     and response["primary_intent"] == "roadmap" and "졸업 학기" in response["answer"]})
    return rows


def replay(after):
    from unittest.mock import patch

    from apps.api import integrated_agent
    from scripts.audit_final01_fix02 import case_result, trace_tools
    from scripts.evaluate_final01_fix import seed_profile, synthetic_student

    with synthetic_student(False) as (client, _), trace_tools() as trace:
        profile = seed_profile(client, False)
        results = []
        for row in after["results"][-10:]:
            original = row["hybrid"]["response"]["provider"]
            assert original["route"] == "HYBRID_ACCEPTED" and original["ledger"] == "settled"
            recorded = {**original, "decision": "alternative", "external_calls": 0}
            with patch.object(integrated_agent, "hybrid_interpret", return_value=recorded):
                measured = case_result(client, profile, row["fixture"], trace)
            results.append({**row, "hybrid": measured})
        return {**after, "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--replay-api", action="store_true")
    args = parser.parse_args()
    raw = [path.read_bytes() for path in (args.before, args.after)]
    datasets = [json.loads(data) for data in raw]
    assert datasets[0]["contract"] == datasets[1]["contract"]
    historical = inspect(*datasets)
    rows = inspect(datasets[0], replay(datasets[1])) if args.replay_api else historical
    evidence = {"version": CONTRACT, "legacy_contract": datasets[0]["contract"],
                "source_sha256": [sha256(data).hexdigest() for data in raw], "historical": historical, "results": rows, "actual_new_calls": 0}
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(evidence, output, ensure_ascii=False, indent=2)
    appropriate = sum(row["appropriate"] for row in rows)
    print(f"appropriate={appropriate}/{len(rows)} preserved={sum(row['preserved'] for row in rows)}")
    return int(appropriate != 10)


if __name__ == "__main__":
    raise SystemExit(main())
