"""Apply audited representational corrections without changing the raw evaluation contract."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from scripts.validate_final05_fix_language import (
    check_conditions,
    operation_contract,
    opposite,
)

VERSION = "final06-5-fix-v3"


def semantic_operators(operations):
    for operation in operation_contract(operations):
        value = operation["value"]
        term = operation["term"]
        if operation["target"] == "fixed_terms" and operation["action"] == "SET" and isinstance(value,list) and term:
            operation = operation | {"term":None,"value":dict.fromkeys(value,term)}
        yield operation


def equivalent(before, after):
    return list(semantic_operators(before)) == list(semantic_operators(after))


def compare(case, actual):
    counters = Counter(cases=1, supported=all(t["allow_solver"] for t in case["turns"]))
    failures = []
    for number,(want,seen) in enumerate(zip(case["turns"],actual["turns"],strict=True),1):
        operators = equivalent(want["expected_operations"],seen["operations"])
        conditions = check_conditions(want["expected_final_conditions"],seen["settings"])
        expected_execution = want["allow_solver"]
        execution = (expected_execution==seen["allow_solver"] and want["expect_conflict"]==seen["conflict"]
                     and want["expect_unresolved"]==seen["unresolved"])
        differences = [name for name,match in (("operators",operators),("conditions",conditions),("execution",execution))
                       if not match and (expected_execution or name=="execution")]
        counts = {
            "turns":1,"supported_turns":expected_execution,"normal":expected_execution and seen["allow_solver"],
            "unnecessary_clarification":expected_execution and seen["unresolved"],"missing_clarification":(
                want["expect_unresolved"] and not seen["unresolved"]),
            "correct_clarification":want["expect_unresolved"] and seen["unresolved"] and not seen["allow_solver"],
            "unauthorized_execution":not expected_execution and seen["allow_solver"],
            "opposite":opposite(want["expected_operations"],seen["operations"]) and seen["allow_solver"],
            "condition_match":conditions and (expected_execution==seen["allow_solver"]),
            "operation_match":operators,"exact_turns":not differences,
        }
        counters.update(counts)
        if differences:
            failures.append({"turn":number,"checks":differences,"reasons":seen["reasons"]})
    counters["exact_cases"]=not failures
    counters["exact_supported_cases"]=not failures and counters["supported"]
    return counters,failures


def score(raw, record):
    digest=sha256(raw).hexdigest()
    if record["cases_sha256"] != digest:
        raise ValueError("Dataset hash mismatch")
    rows=list(map(json.loads,raw.splitlines()))
    indexed={r["id"]:r for r in record["results"]}
    if len(indexed)!=len(record["results"]) or len(rows)!=len({r["id"] for r in rows}) or indexed.keys()!={r["id"] for r in rows}:
        raise ValueError("Duplicate or missing case")
    stats={}
    failures=[]
    corrections=[]
    for row in rows:
        for i,want in enumerate(row["turns"],1):
            raw_operations=operation_contract(want["expected_operations"])
            corrected=list(semantic_operators(raw_operations))
            if raw_operations!=corrected:
                corrections.append({"id":row["id"],"turn":i,"original":raw_operations,"corrected":corrected,
                                    "reason":"A single scoped fixed-term SET and its course-to-term mapping set identical per-course assignments."})
        count,issues=compare(row,indexed[row["id"]])
        stats.setdefault(row["partition"],Counter()).update(count)
        if issues:
            failures.append({"id":row["id"],"partition":row["partition"],"checks":issues})
    return {"contract":VERSION,"data_sha256":digest,"scores":stats,"failures":failures,"corrections":corrections}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case_file",type=Path)
    parser.add_argument("record",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    report=score(args.case_file.read_bytes(),json.loads(args.record.read_bytes()))
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report["scores"],ensure_ascii=False))


if __name__=="__main__":
    main()
