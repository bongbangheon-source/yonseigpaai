"""Re-run the original counseling contract and preserve synthetic engine evidence."""

import argparse
import json
import os
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from apps.api import integrated_agent
from scripts.evaluate_final01_fix import (
    counsel_check,
    counseling_cases,
    freeze,
    seed_profile,
    synthetic_student,
)

ORIGINAL_HASH = "3d890c786ab54673555366ea910fecc1176bdbacc63c0c3397eb0bc704b397ef"


def encode(data):
    return json.loads(json.dumps(data, default=str, ensure_ascii=False))


@contextmanager
def trace_tools():
    base_registry = integrated_agent.registry
    trace = []

    def record(name, handler):
        def call(turn, inputs, parents):
            context = turn.context.model_dump(mode="json", exclude_defaults=True)
            started = perf_counter()
            output = handler(turn, inputs, parents)
            item = {"tool": name, "input": inputs.model_dump(mode="json"), "context": context,
                    "status": output.status, "elapsed_ms": round((perf_counter() - started) * 1000, 3)}
            if name == "get_student_snapshot":
                profile = output.value
                item["profile"] = {key: profile.get(key) for key in ("cohort", "major_type", "incomplete_records")}
                item["record_count"] = len(profile.get("courses", ()))
            elif output.response:
                item["result"] = output.response.get("result")
            else:
                item["result"] = output.value
            trace.append(encode(item))
            return output
        return call

    def registry():
        return {name: replace(tool, handler=record(name, tool.handler)) for name, tool in base_registry().items()}

    with patch.object(integrated_agent, "registry", registry):
        yield trace


def case_result(client, profile, item, trace, *, external=False):
    group, kind, tool, message, initial, criterion = item
    trace.clear()
    request = {"profile_id": profile, "message": message, "context": initial,
               "external_ai": external, "request_id": str(uuid4())}
    started = perf_counter()
    response = client.post("/v1/agent/chat", json=request)
    elapsed = round((perf_counter() - started) * 1000, 3)
    if response.status_code != 200:
        return {"status": "BLOCKED", "http": response.status_code, "elapsed_ms": elapsed}
    data = response.json()["data"]
    status, flags, quality = counsel_check(group, kind, tool, criterion, initial, data)
    data.pop("session_id", None)
    # Save draft contains an actual profile-scoped payload that is unnecessary for evaluation.
    data.pop("save_draft", None)
    return {"status": status, "flags": flags, "quality": quality, "elapsed_ms": elapsed,
            "response": data, "tools": list(trace)}


def legacy(*, live=False):
    fixtures = counseling_cases()
    definition = freeze(fixtures)
    if definition["hash"] != ORIGINAL_HASH:
        raise ValueError("original_evaluation_contract_changed")
    results = []
    with ExitStack() as resources:
        regular = resources.enter_context(synthetic_student(live))
        entry = resources.enter_context(synthetic_student(live))
        trace = resources.enter_context(trace_tools())
        profiles = {False: (*regular, seed_profile(regular[0], False)), True: (*entry, seed_profile(entry[0], True))}
        for number, fixture in enumerate(fixtures, 1):
            client, owner, profile = profiles[fixture[0] == "first_year"]
            if live:
                os.environ["OPENAI_SYNTHETIC_ACCOUNT"] = str(owner)
            row = {"id": f"LEG-{number:03d}", "fixture": fixture, "basic": case_result(client, profile, fixture, trace)}
            if live:
                row["hybrid"] = case_result(client, profile, fixture, trace, external=True)
            results.append(row)
    return {"contract": definition["hash"], "live": live, "fixture_code_sha256": sha256(
        Path("scripts/evaluate_final01_fix.py").read_bytes()).hexdigest(), "results": results}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", required=True, type=Path)
    cli.add_argument("--live-synthetic", action="store_true")
    args = cli.parse_args()
    results = legacy(live=args.live_synthetic)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(results, file, ensure_ascii=False)
    summary = {mode: sum(row.get(mode, {}).get("status") == "SUCCESS" for row in results["results"])
               for mode in ("basic", "hybrid") if mode == "basic" or args.live_synthetic}
    print(json.dumps({"hash": results["contract"], "cases": len(results["results"]), "complete": summary}))
