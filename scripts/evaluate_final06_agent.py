"""Run product routing and the scheduler with explicit synthetic engine adapters."""

import argparse
import json
from dataclasses import replace
from datetime import date
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

from apps.api.academic_chat import Context
from apps.api.agent import parse_intent
from apps.api.agent_intents import analyze_request
from apps.api.agent_tools import registry
from apps.api.agent_workflow import ToolOutput, execute
from apps.api.integrated_agent import plan_workflow

TODAY = date(2026, 12, 5)
PROFILE = UUID("00000000-0000-4000-8000-000000000006")


def fixture(_session, _inputs, _previous):
    return ToolOutput(status="RESOLVED", value={"synthetic_adapter": True})


def run_case(case, tools):
    state = Context.model_validate(case["previous_state"])
    observed = []
    for step in case["turns"]:
        message = step["message"]
        intents, state = analyze_request(message, parse_intent(message), state, today=TODAY)
        tasks = () if intents.needs else plan_workflow(intents)
        session = SimpleNamespace(context=state, intents=intents, profile_id=PROFILE)
        _, trace = execute(tasks, tools, session, parallel=False)
        observed.append({
            "primary": intents.primary, "secondary": list(intents.secondary), "linked": intents.linked_roadmap,
            "conditions": {"free_days": sorted(state.free_days), "required": sorted(state.required),
                           "excluded": sorted(state.excluded), "term": state.term},
            "clarification": bool(intents.needs), "needs": list(intents.needs),
            "requires_confirmation": intents.primary in {"save", "roadmap_choose"},
            "trace": [{key: row[key] for key in ("id", "tool", "status", "dependencies", "input_valid", "output_valid")}
                      for row in trace],
            "adapter": "SYNTHETIC_FIXTURE", "academic_writes": 0,
        })
    return {"id": case["id"], "turns": observed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--partition", choices=("development", "independent", "all"), default="all")
    args = parser.parse_args()
    raw = args.cases.read_bytes()
    cases = map(json.loads, raw.splitlines())
    tools = {key: replace(value, handler=fixture) for key, value in registry().items()}
    results = [run_case(case, tools) for case in cases if args.partition in {"all", case["split"]}]
    output = {"evidence": "actual_intents_and_dag_with_synthetic_tool_adapters", "contract": "final06-v1",
              "partition": args.partition, "cases_sha256": sha256(raw).hexdigest(), "results": results}
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
