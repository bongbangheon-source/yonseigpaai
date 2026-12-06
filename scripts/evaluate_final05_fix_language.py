"""Record the real Korean interpreter's results against synthetic condition cases."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from apps.api.roadmap_inputs import PersonalRoadmapRequest
from apps.api.roadmap_personalization import RoadmapChanges, personalize


def evaluate_case(case):
    initial = current = PersonalRoadmapRequest.model_validate(case["existing"])
    observed = []
    for turn in case["turns"]:
        adjusted, detail = personalize(current, RoadmapChanges(), turn["text"],
                                       initial=initial, reference=case["reference_plan"])
        if adjusted is not None:
            current = adjusted
        state = current.model_dump(mode="json")
        for key in ("required", "excluded", "preferred", "interests", "workload", "excluded_weekdays"):
            state[key].sort()
        observed.append({
            "operations": [item for item in detail["operations"] if item["status"] == "INTERPRETED"],
            "unresolved": bool(detail["unresolved"]), "conflict": bool(detail["conflicts"]),
            "allow_solver": adjusted is not None, "settings": state,
            "reasons": detail["unresolved"] + detail["conflicts"],
        })
    return {"id": case["id"], "turns": observed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--partition", choices=("all", "development", "independent"), default="all")
    args = parser.parse_args()
    raw = args.cases.read_bytes()
    data = [json.loads(line) for line in raw.splitlines()]
    rows = [evaluate_case(case) for case in data if args.partition in {"all", case["partition"]}]
    args.output.write_text(json.dumps({"contract_version": "final05-fix-language-v1",
                                      "cases_sha256": sha256(raw).hexdigest(), "partition": args.partition,
                                      "results": rows}, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
