"""Replay the frozen official cases and report C01 provenance without exposing its rows."""

import argparse
import json
import os
from collections import Counter
from hashlib import sha256
from pathlib import Path

from apps.api.section_eligibility import section_eligibility
from apps.api.student_store import StudentStore
from scripts.audit_final04a import key, sections, write
from scripts.local_supabase import app_environment


def replay(cases, rows, *, new_sources):
    outcomes = []
    for case in cases:
        row = rows[tuple(case["section"])]
        if not new_sources:
            row = {**row, "registration_archive": None,
                   "registration_rules": [rule for rule in row["registration_rules"]
                                          if rule["key"] != "econ-priority-return"]}
        mode = case["completion"]
        done = {case["prerequisite"]} if mode == "completed" else set()
        facts = {**case["facts"], "in_progress": [case["prerequisite"]] if mode == "in_progress" else []}
        decision = section_eligibility(row, phase=case["phase"], completed=done, year=case["year"], facts=facts,
                                       registration_required=True)
        outcomes.append({"section": case["section"], "expected": case["expected"], "actual": decision["status"],
                         "reasons": decision["reasons"], "rule_ids": decision["applicable_rule_ids"],
                         "sources": [item["id"] for item in decision["official_evidence"]]})
    return outcomes


def counts(outcomes):
    return {"total": len(outcomes), "exact_against_frozen_key": sum(r["expected"] == r["actual"] for r in outcomes),
            "actual": dict(Counter(r["actual"] for r in outcomes)),
            "unexpected_eligible": sum(r["actual"] == "ELIGIBLE" and r["expected"] != "ELIGIBLE" for r in outcomes)}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("frozen", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    frozen = args.frozen.read_bytes()
    cases = json.loads(frozen)
    os.environ.update(app_environment())
    store = StudentStore()
    if store.url.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("dedicated_local_database_required")
    rows = {key(row): row for row in sections(store)}
    archived = [row["registration_archive"] for row in rows.values() if row.get("registration_archive")]
    old = replay(cases, rows, new_sources=False)
    new = replay(cases, rows, new_sources=True)
    output = {"frozen_sha256": sha256(frozen).hexdigest(), "baseline_sources": counts(old), "current_sources": counts(new),
              "coverage": {"sections": len(rows), "archived_matched": len(archived),
                           "archived_notes": sum(row["notes_present"] for row in archived),
                           "archived_uic_first": sum("UIC First" in row["uic"] for row in archived),
                           "archived_delivery": sum(bool(row["delivery"]) for row in archived)},
              "baseline_rows": old, "current_rows": new}
    write(args.output, "official-replay.json", output)
    print(json.dumps({k: v for k, v in output.items() if not k.endswith("_rows")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
