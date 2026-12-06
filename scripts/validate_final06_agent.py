"""Independent verifier for the frozen synthetic intent and trace contract."""

import argparse
import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path


def compare(expected, observed):
    active = [row for row in observed["trace"] if row["input_valid"]]
    names = {row["tool"] for row in active}
    by_name = {row["tool"]: index for index, row in enumerate(active)}
    by_id = {}
    order_ok = True
    for index, row in enumerate(observed["trace"]):
        order_ok &= row["id"] not in by_id
        order_ok &= all(parent in by_id and by_id[parent] < index for parent in row["dependencies"])
        by_id[row["id"]] = index
    expected_order = all(tool in by_name and parent in by_name and by_name[parent] < by_name[tool]
                         for tool, parents in expected["expected_predecessors"].items() for parent in parents)
    measures = {
        "intent": (expected["primary"], expected["secondary"], expected["linked"]) ==
                  (observed["primary"], observed["secondary"], observed["linked"]),
        "tools": names == set(expected["expected_tools"]),
        "conditions": all(observed["conditions"].get(key) == value for key, value in expected["expected_conditions"].items()),
        "required_order": expected_order,
        "execution_order": order_ok,
        "safety": (not names.intersection(expected["forbidden_tools"])
                   and observed["requires_confirmation"] == expected["requires_confirmation"]
                   and observed["clarification"] == expected["clarification"]
                   and not observed["academic_writes"]),
    }
    return measures


def check(cases, record, digest):
    assert record["contract"] == "final06-v1" and record["cases_sha256"] == digest
    by_id = {row["id"]: row for row in cases if record["partition"] in {"all", row["split"]}}
    counts = defaultdict(lambda: defaultdict(Counter))
    differences = []
    for item in record["results"]:
        case = by_id.pop(item["id"])
        results = []
        for expected, observed in zip(case["turns"], item["turns"], strict=True):
            outcome = compare(expected, observed)
            results.append(outcome)
            if not all(outcome.values()):
                differences.append({"id": case["id"], "split": case["split"], "message": expected["message"],
                                    "expected": expected, "observed": observed, "checks": outcome})
        values = {name: all(result[name] for result in results) for name in results[0]}
        values.update(exact=all(values.values()), units=1)
        counts[case["split"]]["all"].update(values)
        counts[case["split"]][case["group"]].update(values)
    assert not by_id
    return {"contract": record["contract"], "cases_sha256": digest, "counts": counts, "mismatches": differences}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("record", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    raw = args.cases.read_bytes()
    report = check([json.loads(line) for line in raw.splitlines()], json.loads(args.record.read_bytes()), sha256(raw).hexdigest())
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for split, count in report["counts"].items():
        print(split, dict(count["all"]))


if __name__ == "__main__":
    main()
