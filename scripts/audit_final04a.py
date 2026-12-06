"""Audit the local Yonsei projection and evaluate rules against independent expectations."""

import argparse
import json
import os
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
from time import perf_counter

from apps.api.catalogue_routes import CatalogueQuery, read_catalogue
from apps.api.section_eligibility import section_eligibility
from apps.api.student_store import StudentStore
from scripts.local_supabase import app_environment
from scripts.verify_joint_mileage import public_rows

KEY_FIELDS = ("term", "campus", "course_code", "section", "lab")
COURSES = {"ECO2102-03": "ECO1103", "ECO3106-02": "ECO2102", "ECO4126-01": "ECO3119"}


def sections(store):
    for offset in range(0, 2000, 200):
        items = read_catalogue(store, "sections", CatalogueQuery(history=True, limit=200, offset=offset))["items"]
        yield from items
        if len(items) < 200:
            return
    raise ValueError("catalogue audit exceeded its expected scope")


def key(row):
    return tuple(row[field] for field in KEY_FIELDS)


def contract(rows):
    for row in rows:
        if row["term"] != "2026-2" or row["campus"] != "sinchon" or row["lab"] != "00":
            continue
        code = f"{row['course_code']}-{row['section']}"
        prerequisite = COURSES.get(code)
        if prerequisite is None or row["status"] != "open":
            continue
        for year, major, mode, completion, retake in product(
            (1, 2, 3, 4, None), ("ECON", "OTHER", None), ("general_mileage", "econ_priority"),
            ("completed", "in_progress", "missing"), (False, True, None)
        ):
            facts = {"primary_major": major, "over_term": False, "is_retake": retake}
            denied = completion != "completed"
            if mode == "general_mileage" and year == 1:
                denied = True
            if mode == "econ_priority" and (
                major == "OTHER" or year in {1, 2} or retake is True
                or int(row["course_code"][-4]) not in {3, 4} or "UIC First" in (row["eligibility"].get("uic") or ())
            ):
                denied = True
            yield {"section": key(row), "year": year, "phase": mode, "facts": facts,
                   "completion": completion, "prerequisite": prerequisite,
                   "expected": "INELIGIBLE" if denied else "UNKNOWN"}


def summary(cases):
    expected = Counter(case["expected"] for case in cases)
    actual = Counter(case["actual"] for case in cases)
    correct = Counter(case["actual"] for case in cases if case["actual"] == case["expected"])
    return {"count": len(cases), "exact": sum(correct.values()), "expected": dict(expected), "actual": dict(actual),
            "precision": {status: correct[status] / count for status, count in actual.items()},
            "recall": {status: correct[status] / count for status, count in expected.items()},
            "wrong_eligible": actual["ELIGIBLE"] - correct["ELIGIBLE"],
            "wrong_ineligible": actual["INELIGIBLE"] - correct["INELIGIBLE"],
            "evidence_on_denials": sum(case["actual"] == "INELIGIBLE" and bool(case["evidence"]) for case in cases)}


def write(directory, name, value):
    path = directory / name
    data = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True).encode()
    path.write_bytes(data)
    return sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    os.environ.update(app_environment())
    store = StudentStore()
    if store.url.hostname not in {"127.0.0.1", "::1", "localhost"}:
        raise ValueError("audit requires the local development catalogue")
    started = perf_counter()
    rows = list(sections(store))
    catalogue_ms = round((perf_counter() - started) * 1000, 2)
    by_key = {key(row): row for row in rows}
    assert len(by_key) == len(rows)
    frozen = list(contract(rows))
    contract_hash = write(args.output, "eligibility-contract.json", frozen)
    started = perf_counter()
    results = []
    for case in frozen:
        row = by_key[case["section"]]
        facts = {**case["facts"], "in_progress": [case["prerequisite"]] if case["completion"] == "in_progress" else []}
        result = section_eligibility(row, completed={case["prerequisite"]} if case["completion"] == "completed" else set(),
                                     year=case["year"], facts=facts, phase=case["phase"])
        results.append({**case, "actual": result["status"], "reasons": result["reasons"],
                        "rules": result["applicable_rule_ids"],
                        "evidence": [source["id"] for source in result["official_evidence"]]})
    eval_ms = round((perf_counter() - started) * 1000, 2)
    coverage = {item: sum(bool(row.get(item)) for row in rows)
                for item in ("instructors", "meetings", "rooms", "grading", "target_years",
                             "syllabus_available")}
    coverage["delivery"] = sum(bool(row.get("delivery")) for row in rows)
    mileage = public_rows()
    coverage.update(sections=len(rows), open=sum(row["status"] == "open" for row in rows),
                    cancelled=sum(row["status"] == "cancelled" for row in rows),
                    mileage_rows=sum(row.get("observation") is not None for row in mileage),
                    quota_present=sum(row["official_quota"] is not None for row in rows))
    for phase in ("general_mileage", "econ_priority", None):
        scope = Counter()
        for row in rows:
            for rule in row["registration_rules"]:
                if rule["phase"] == phase and rule["state"] == "verified" and rule["strength"] == "required":
                    scope[(rule["dimension"], key(row))] += 1
        coverage[str(phase)] = dict(Counter(dimension for dimension, _ in scope))
    write(args.output, "eligibility-results.json", results)
    write(args.output, "coverage.json", coverage)
    review = {**summary(results), "contract_version": "final04a-1", "contract_sha256": contract_hash,
              "catalogue_ms": catalogue_ms, "evaluation_ms": eval_ms}
    write(args.output, "eligibility-summary.json", review)
    print(json.dumps({"coverage": coverage, "evaluation": review}, ensure_ascii=False))


if __name__ == "__main__":
    main()
