"""Execute the product interpretation and scheduler with an observed synthetic adapter."""

import argparse
import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

from apps.api.academic_chat import Context
from apps.api.agent import parse_intent
from apps.api.agent_intents import analyze_request
from apps.api.agent_tools import registry
from apps.api.agent_workflow import ToolOutput, execute
from apps.api.integrated_agent import plan_workflow
from scripts.evaluate_final06_agent import PROFILE, TODAY
from scripts.validate_final065 import VERSION


def state_values(state):
    body = state.model_dump(mode="json")
    for name in (
        "free_days",
        "required",
        "excluded",
        "mileage_failed",
        "preferred_courses",
        "mileage_held",
        "freshman_failed",
        "freshman_held",
    ):
        if isinstance(body.get(name), list):
            body[name].sort()
    return body


def adapter(session, inputs, _parents):
    return ToolOutput(
        status="RESOLVED",
        value={
            "shape": "synthetic",
            "input": {
                "intent": inputs.intent,
                "term": inputs.term,
                "context": state_values(session.context),
            },
        },
    )


def run_case(case, tools):
    state = Context.model_validate(case["previous_state"])
    initial = state_values(state)
    observed = []
    for step in case["turns"]:
        message = step["message"]
        intents, state = analyze_request(
            message, parse_intent(message), state, today=TODAY
        )
        tasks = () if intents.needs else plan_workflow(intents)
        session = SimpleNamespace(context=state, intents=intents, profile_id=PROFILE)
        outputs, trace = execute(tasks, tools, session, parallel=False)
        steps = []
        for row in trace:
            output = outputs.get(row["id"])
            payload = output.value if output else None
            steps.append(
                {
                    key: row[key]
                    for key in (
                        "id",
                        "tool",
                        "status",
                        "dependencies",
                        "input_valid",
                        "output_valid",
                    )
                }
                | {
                    "input": payload.get("input") if payload else None,
                    "output": ({"shape": payload["shape"]} if payload else None),
                }
            )
        observed.append(
            {
                "mode": "contract",
                "primary": intents.primary,
                "secondary": list(intents.secondary),
                "linked": intents.linked_roadmap,
                "after": state_values(state),
                "trace": steps,
                "clarification": bool(intents.needs),
                "needs": list(intents.needs),
                "requires_confirmation": intents.primary in {"save", "roadmap_choose"},
                "state_observation": "NOT_APPLICABLE",
                "result": {
                    "shape": "clarification"
                    if intents.needs
                    else "confirmation"
                    if intents.primary in {"save", "roadmap_choose"}
                    else "structured_preview",
                },
            }
        )
    return {"id": case["id"], "initial": initial, "turns": observed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    raw = args.cases.read_bytes()
    tools = {key: replace(value, handler=adapter) for key, value in registry().items()}
    result = {
        "contract": VERSION,
        "dataset_sha256": sha256(raw).hexdigest(),
        "evidence": "product_parser_and_scheduler_synthetic_adapter",
        "results": [
            run_case(case, tools) for case in map(json.loads, raw.splitlines())
        ],
    }
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
