"""Compare local official inputs with independent aggregate arithmetic."""

import csv
import hashlib
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from apps.api.student_import_files import parse_upload
from scripts.adopt_a13 import run as inspect_a13
from scripts.phase00_inventory import source_root
from scripts.verify_official_inputs import unique_source

POINTS = {
    "A+": 43, "A0": 40, "A-": 37, "B+": 33, "B0": 30, "B-": 27,
    "C+": 23, "C0": 20, "C-": 17, "D+": 13, "D0": 10, "D-": 7, "F": 0,
}
A13_OFFICIAL_SHA256 = "3fcc7bdad5d10326376de8a880cddc68ad531224ecddc6a263d3475d5cae4ec3"


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def calculate_posted(history):
    terms = defaultdict(Counter)
    observed = Counter()
    for row in history.records:
        grade = row.grade
        if grade in {"A", "B", "C", "D"}:
            grade += "0"
        observed[row.status] += 1
        totals = terms[row.term]
        if row.status not in {"completed", "failed", "not_passed", "recognized"}:
            continue
        if grade not in POINTS and grade not in {"P", "NP", "S", "U"} and row.status != "recognized":
            raise ValueError("unexpected_posted_grade")
        totals["attempted"] += row.credits
        if row.status in {"completed", "recognized"} and grade not in {"F", "NP", "U"}:
            totals["earned"] += row.credits
        if grade in POINTS and row.status != "recognized":
            totals["weight"] += row.credits
            totals["points_tenths"] += POINTS[grade] * row.credits
    return terms, observed


def compare(reported, computed):
    average = computed["points_tenths"] / (10 * computed["weight"]) if computed["weight"] else None
    reference = Decimal(reported["gpa"]) if reported["gpa"] is not None else None
    checks = {metric: computed[metric] == Decimal(reported[metric]) for metric in ("attempted", "earned")}
    checks["gpa"] = average == reference if average is None or reference is None else (
        abs(average - reference) <= Decimal("0.5").scaleb(reference.as_tuple().exponent)
    )
    return checks


def run():
    root = source_root(None, Path(".env"))
    paths = {code: unique_source(root, code) for code in ("A13", "B01", "B02")}
    with Path("artifacts/private/phase00_inventory.csv").open(encoding="utf-8-sig", newline="") as handle:
        inventory = {row["source_id"]: row["sha256"] for row in csv.DictReader(handle)}
    hashes = {code: digest(path) for code, path in paths.items()}
    official_a13 = Path("artifacts/private/a13-university-20260710.xlsx")
    history = parse_upload(paths["B02"].read_bytes(), "application/pdf")
    if history.issues or not history.portal_cumulative_totals:
        raise ValueError("incomplete_printed_history")
    terms, observed = calculate_posted(history)
    cumulative = Counter()
    for totals in terms.values():
        cumulative.update(totals)
    term_checks = Counter(metric for reported in history.portal_term_totals
                          for metric, matches in compare(reported, terms[reported["term"]]).items() if matches)
    revisions = inspect_a13(paths["A13"])
    return {
        "inventory_hash_matches": {code: value == inventory.get(code) for code, value in hashes.items()},
        "a13_official_hash_match": hashes["A13"] == digest(official_a13) == A13_OFFICIAL_SHA256,
        "a13_structure_counts": {key: len(value) for key, value in revisions.items() if isinstance(value, list)},
        "b02_posted_terms": len(history.portal_term_totals),
        "b02_independent_matches": dict(term_checks),
        "b02_independent_cumulative": compare(history.portal_cumulative_totals, cumulative),
        "b02_parsed_status_counts": dict(observed),
        "independent_gpa_credits": str(cumulative["weight"]),
        "independent_earned_credits": str(cumulative["earned"]),
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
