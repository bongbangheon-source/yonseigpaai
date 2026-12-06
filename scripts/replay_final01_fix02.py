"""Replay previously verified Luna decisions through the unchanged contract fixture."""

import argparse
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from scripts.evaluate_final01_fix import contract_run, freeze, summarize
from scripts.final01_fix_holdout import second_holdout


def run(old):
    cases = list(second_holdout())
    assert freeze([asdict(case) for case in cases])["hash"] == old["definition"]["hash"]
    responses = iter(turn["provider"] for row in old["rows"] for turn in row["hybrid"]["turns"])

    def replay(request, *_args):
        if request is None:
            return None
        remote = next(responses)
        return (remote | {"historical_external_calls": remote["external_calls"], "external_calls": 0}) if remote else None

    with patch("scripts.evaluate_final01_fix.hybrid_interpret", replay):
        observed = contract_run(cases, UUID(int=1))
    assert next(responses, "end") == "end"
    results = summarize(observed)
    return {"contract": old["definition"]["hash"], "new_external_calls": 0,
            "results": results, "historical_responses": Counter(
                turn["route"] for row in observed for turn in row["hybrid"]["turns"]),
            "rows": observed}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    evidence = run(json.loads(args.source.read_text(encoding="utf-8")))
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(evidence, stream, ensure_ascii=False)
    print(json.dumps({key: evidence[key] for key in ("contract", "new_external_calls", "results")}))
