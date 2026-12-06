"""Independently compare recorded parser results with the frozen synthetic contract."""

import argparse
import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

OPERATIONS = ("target", "action", "value", "term", "strength")
OPPOSITES = {("ADD", "REMOVE"), ("REMOVE", "ADD"), ("SET", "CLEAR"), ("CLEAR", "SET")}
TERM_FIELDS = {"term_caps": "cap", "term_desired": "desired", "term_minimum": "minimum"}


def check_conditions(desired, actual):
    if actual is None:
        return False
    terms = {row["term"]: row for row in actual["terms"]}
    for key, value in desired.items():
        if key in TERM_FIELDS:
            if any(terms.get(term, {}).get(TERM_FIELDS[key]) != units for term, units in value.items()):
                return False
        elif actual.get(key) != value:
            return False
    return True


def operation_contract(values):
    return [{key: value.get(key) for key in OPERATIONS} for value in values]


def opposite(expected, actual):
    for desired in expected:
        for observed in actual:
            if (desired["target"], desired["term"]) != (observed["target"], observed["term"]):
                continue
            if (desired["action"], observed["action"]) in OPPOSITES:
                return True
            if (desired["target"] == "seasonal_policy" and desired["action"] == observed["action"] == "SET"
                    and desired["value"] != observed["value"]):
                return True
    return False


def verify_case(case, outcome):
    assert len(case["turns"]) == len(outcome["turns"])
    result = Counter()
    disagreements = []
    for expectation, observed in zip(case["turns"], outcome["turns"], strict=True):
        expected = operation_contract(expectation["expected_operations"])
        actual = operation_contract(observed["operations"])
        allowed = expectation["allow_solver"]
        exact = (observed["unresolved"] == expectation["expect_unresolved"]
                 and observed["conflict"] == expectation["expect_conflict"]
                 and observed["allow_solver"] == allowed)
        result["turns"] += 1
        result["expected_supported"] += allowed
        result["accepted"] += observed["allow_solver"]
        result["correct_clarification"] += expectation["expect_unresolved"] and observed["unresolved"] and not observed["allow_solver"]
        result["unnecessary_clarification"] += allowed and observed["unresolved"]
        result["unexpected_solver_eligible"] += not allowed and observed["allow_solver"]
        result["opposite_meaning"] += opposite(expected, actual) and observed["allow_solver"]
        if allowed:
            exact = exact and expected == actual and check_conditions(expectation["expected_final_conditions"], observed["settings"])
        if not exact:
            disagreements.append({"text": expectation["text"], "expected": expected, "actual": actual,
                                  "allow": observed["allow_solver"], "reasons": observed["reasons"]})
        result["exact_turns"] += exact
    result["cases"] = 1
    result["exact_cases"] = int(not disagreements)
    result["supported_cases"] = int(all(turn["allow_solver"] for turn in case["turns"]))
    result["exact_supported_cases"] = result["exact_cases"] * result["supported_cases"]
    return result, disagreements


def verify(cases, recorded, digest):
    assert recorded["contract_version"] == "final05-fix-language-v1"
    assert recorded["cases_sha256"] == digest
    selected = {row["id"]: row for row in cases if recorded["partition"] in {"all", row["partition"]}}
    assert len(recorded["results"]) == len(selected)
    by_split = defaultdict(lambda: defaultdict(Counter))
    errors = []
    for actual in recorded["results"]:
        case = selected.pop(actual["id"])
        result, mismatches = verify_case(case, actual)
        by_split[case["partition"]]["overall"].update(result)
        by_split[case["partition"]][case["group"]].update(result)
        if mismatches:
            errors.append({"id": case["id"], "partition": case["partition"], "turns": mismatches})
    assert not selected
    return {"contract_version": recorded["contract_version"], "cases_sha256": digest,
            "counts": by_split, "mismatches": errors}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    raw = args.cases.read_bytes()
    cases = [json.loads(line) for line in raw.splitlines()]
    report = verify(cases, json.loads(args.results.read_text(encoding="utf-8")), sha256(raw).hexdigest())
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for partition, counts in report["counts"].items():
        result = counts["overall"]
        print(f"{partition}: exact={result['exact_cases']}/{result['cases']} "
              f"supported={result['exact_supported_cases']}/{result['supported_cases']} "
              f"opposite={result['opposite_meaning']} unexpected_solver_eligible={result['unexpected_solver_eligible']}")


if __name__ == "__main__":
    main()
