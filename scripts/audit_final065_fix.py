"""Preserve historical data and classify every baseline discrepancy for triage."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from scripts.validate_final05_fix_language import (
    check_conditions,
    operation_contract,
    verify_case,
)

AGENT_MAP = {
    "intent":"INTENT_ERROR","conditions":"CONTEXT_ERROR","operations":"OPERATION_ERROR",
    "tools":"TOOL_SELECTION_ERROR","tool_input":"TOOL_INPUT_ERROR","order":"TOOL_ORDER_ERROR",
    "output":"EXECUTION_ERROR","safety":"STATE_CHANGE_RISK",
}
HISTORICAL = (
    "agent-first.json","agent-final.json","agent-final-score.json","language-first.json","language-final.json",
    "language-final-score.json","frozen-evaluation.json","api-200.json","edge-40.json","protected-40.json",
    "repro-evidence.json",
)
DATASETS = (
    "final065_agent_cases.jsonl","final065_agent_development.jsonl","final065_agent_independent.jsonl",
    "final065_language_cases.jsonl",
)


def rows(path):
    return {row["id"]:row for row in map(json.loads,path.read_bytes().splitlines())}


def classification(want, got):
    categories = []
    if want["allow_solver"] and not got["allow_solver"]:
        categories.append("UNNECESSARY_CLARIFICATION" if got["unresolved"] else "CONTEXT_ERROR")
    elif not want["allow_solver"] and got["allow_solver"]:
        categories.append("MISSING_CLARIFICATION")
    if want["allow_solver"] and not check_conditions(want["expected_final_conditions"], got["settings"]):
        categories.append("CONTEXT_ERROR")
    if operation_contract(want["expected_operations"]) != operation_contract(got["operations"]):
        categories.append("OPERATION_ERROR")
    if "clarify_requested_change" in got["reasons"]:
        categories.append("DISCOURSE_SCOPE_ERROR")
    if "ambiguous_negation" in got["reasons"]:
        categories.append("NEGATION_SCOPE_ERROR")
    if "identify_fixed_term" in got["reasons"] or "term_outside_existing_scope" in got["reasons"]:
        categories.append("TERM_SCOPE_ERROR")
    return sorted(set(categories)) or ["OTHER"]


def causes(item, observed):
    text = item.get("message",item.get("text",""))
    tags = []
    if "저장한" in text or "저장된" in text:
        tags.append("stored_reference_routing")
    if "가능하면" in text or "되도록" in text:
        tags.append("strength_scope")
    if "clarify_requested_change" in observed.get("reasons",[]):
        tags.append("unrecognized_clause")
    if "계절" in text and "까지" in text:
        tags.append("unsupported_bounded_season")
    if "학점" in text and ("이상" in text or "최소" in text):
        tags.append("minimum_bound")
    if any(field in text for field in ("이전 수업","이후 수업","이후에","시 이후")):
        tags.append("clock_relation")
    return tags or ["requires_case_review"]


def report(data, history, target):
    hashes = {str(path):sha256(path.read_bytes()).hexdigest() for path in
              [*(data/name for name in DATASETS),*(history/name for name in HISTORICAL)]}
    agent = rows(data/"final065_agent_cases.jsonl")
    lang = rows(data/"final065_language_cases.jsonl")
    agent_result = json.loads((target/"A-agent.json").read_bytes())
    language_result = json.loads((target/"A-language.json").read_bytes())
    proof = {row["id"]:row for row in agent_result["results"]}
    score = json.loads((target/"A-agent-score.json").read_bytes())
    cases = []
    for failure in score["failures"]:
        case = agent[failure["id"]]
        i=failure["turn"]-1
        expected,observed=case["turns"][i],proof[case["id"]]["turns"][i]
        before=case["previous_state"] if i==0 else proof[case["id"]]["turns"][i-1]["after"]
        cases.append({"id":case["id"],"turn":i+1,"partition":case["split"],"dataset":"agent",
                      "group":case["group"],"before":before,"expected":expected,"observed":observed,
                      "classification":[AGENT_MAP[c] for c in failure["failed"]],"cause_candidates":causes(expected,observed)})
    for actual in language_result["results"]:
        case=lang[actual["id"]]
        for i,(expected,observed) in enumerate(zip(case["turns"],actual["turns"],strict=True)):
            synthetic={"turns":[expected]}
            counts,_=verify_case(synthetic,{"turns":[observed]})
            if counts["exact_cases"]:
                continue
            before=case["existing"] if i==0 else actual["turns"][i-1]["settings"]
            cases.append({"id":case["id"],"turn":i+1,"partition":case["partition"],"dataset":"language",
                          "group":case["group"],"before":before,"expected":expected,"observed":observed,
                          "classification":classification(expected,observed),"cause_candidates":causes(expected,observed)})
    summary={
        "hashes":hashes,"failed_turns":len(cases),"unique_failed_cases":len({(r["dataset"],r["id"]) for r in cases}),
        "by_partition":dict(Counter(r["dataset"]+"/"+r["partition"] for r in cases if r["turn"]==min(
            x["turn"] for x in cases if x["dataset"]==r["dataset"] and x["id"]==r["id"]))),
        "by_error":dict(Counter(tag for r in cases for tag in r["classification"])),
        "cause_signals":dict(Counter(tag for r in cases for tag in r["cause_candidates"])),
        "scope":"synthetic; detection tags describe observations and cause candidates, not individual gold verdicts",
    }
    (target/"baseline-failures.json").write_text(json.dumps(cases,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
    (target/"baseline-audit.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print({k:v for k,v in summary.items() if k!="hashes"})


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    args=parser.parse_args()
    report(Path("docs/evaluation"),Path("artifacts/private/final06-5"),args.folder)
