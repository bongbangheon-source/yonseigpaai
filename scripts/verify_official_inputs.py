"""Read protected inputs in place and emit comparison counts only."""

import argparse
import json
import os
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import pymupdf

from apps.api.a13_adopted import adopted_audit
from apps.api.audit_comparison import PortalSummaryRow, compare_printout
from apps.api.credit_engine import Attempt, calculate_credits
from apps.api.graduation_engine import CourseFact
from apps.api.student_import_files import parse_upload
from collectors.yonsei.room_capacity import read_room_workbook, review_room_capacity


def unique_source(root, code):
    candidates = [path for path in root.rglob(f"{code}_*") if path.is_file() and path.resolve().is_relative_to(root)]
    if len(candidates) != 1:
        raise ValueError("missing_or_ambiguous_source")
    return candidates[0]


def history_metric_states(reported, observed):
    states = {}
    for key in ("attempted", "earned", "gpa"):
        if reported[key] is None or observed[key] is None:
            states[key] = "unresolved"
            continue
        reference = Decimal(reported[key])
        tolerance = Decimal("0.5").scaleb(reference.as_tuple().exponent) if key == "gpa" else Decimal(0)
        states[key] = "match" if abs(Decimal(observed[key]) - reference) <= tolerance else "difference"
    return states


def history_comparison(preview, cohort):
    entries = [Attempt(id=f"row-{index}", course_code=row.course_code, term=row.term, credits=row.credits,
                       grade=row.grade, status=row.status, repeatable=row.category == "채플")
               for index, row in enumerate(preview.records)]
    calculated = calculate_credits(entries, cohort)
    unresolved = {item["term"] for item in calculated["entries"]
                  if item["decision"] in {"unknown", "grade_status_conflict"} or item["decision"].endswith("unverified")}
    result = Counter()
    for reported in preview.portal_term_totals:
        totals = calculated["by_term"].get(reported["term"])
        if totals is None or reported["term"] in unresolved:
            result["unresolved_term"] += 1
            continue
        observed = {"attempted": totals["portal_accounted"], "earned": totals["earned"], "gpa": totals["gpa"]}
        result.update(f"{key}_{state}" for key, state in history_metric_states(reported, observed).items())
    cumulative = None
    if preview.portal_cumulative_totals is not None:
        observed = {"attempted": sum(Decimal(term["portal_accounted"]) for term in calculated["by_term"].values()),
                    "earned": calculated["earned"], "gpa": calculated["gpa"]}
        cumulative = ({key: "unresolved" for key in observed} if unresolved or preview.issues
                      else history_metric_states(preview.portal_cumulative_totals, observed))
    return dict(result), cumulative


def identity(raw):
    with pymupdf.open(stream=raw, filetype="pdf") as document:
        tables = document[0].find_tables().tables
        if not tables or tables[0].col_count not in {2, 6}:
            return None
        metadata = tables[0].extract()
        numbers = set(re.findall(r"(?<!\d)20\d{8}(?!\d)", str(metadata)))
        return next(iter(numbers)) if len(numbers) == 1 else None


def printed_generation_day(raw):
    """Accept the PDF creation day only when it is also printed on page one."""
    with pymupdf.open(stream=raw, filetype="pdf") as document:
        creation = re.match(r"D:(20\d{6})", document.metadata.get("creationDate", ""))
        days = {re.sub(r"\D", "", day) for day in re.findall(r"(?<!\d)20\d{2}[./-]\d{2}[./-]\d{2}(?!\d)",
                                                            document[0].get_text())}
        return creation[1] if creation and creation[1] in days else None


def generation_relation(first, second):
    if not first or not second:
        return "unverified"
    return "same_print_day" if first == second else "different_print_days"


def verify_academics(root, fallback_cohort):
    completion_bytes = unique_source(root, "B01").read_bytes()
    history_bytes = unique_source(root, "B02").read_bytes()
    completion = parse_upload(completion_bytes, "application/pdf")
    history = parse_upload(history_bytes, "application/pdf")
    completion_identity = identity(completion_bytes)
    history_identity = identity(history_bytes)
    paired = completion_identity is not None and completion_identity == history_identity
    print_days = generation_relation(printed_generation_day(completion_bytes), printed_generation_day(history_bytes))
    history_cohort = int(history_identity[:4]) if history_identity else fallback_cohort
    comparison = Counter()
    unverified = Counter()
    trace_totals = defaultdict(lambda: Counter())
    summaries = []
    if paired:
        facts = [
            CourseFact(id=f"row-{index}", course_code=row.course_code, term=row.term, credits=row.credits,
                       grade=row.grade, status=row.status, category=row.category, course_name=row.course_name,
                       level=int(re.search(r"\d", row.course_code)[0]), repeatable=row.category == "채플")
            for index, row in enumerate(history.records)
        ]
        report = adopted_audit(facts, cohort=history_cohort, major_type="single", include_trace=True)
        reference = [PortalSummaryRow.model_validate(row) for row in completion.portal_audit_rows]
        result = compare_printout(report, reference, generation_relation=print_days,
                                  has_pending=any(row.status in {"registered", "in_progress"} for row in facts))
        for row in result["rows"]:
            comparison.update(field["state"] for field in row["fields"].values())
            unverified.update(field["cause_group"] for field in row["fields"].values() if "cause_group" in field)
            summaries.append({"area": row["area"], "row": row["source_row"],
                              "fields": {key: [item["state"], item["reason"], item.get("cause_group")]
                                         for key, item in row["fields"].items()}})
        for course in report.get("credit_trace", ()):
            bucket = trace_totals[course["original_category"] or "unclassified"]
            bucket["earned"] += Decimal(course["earned"])
            for rule in course["rules"]:
                if rule["id"] in {"total", "major", "liberal", "major_electives", "rc"}:
                    bucket[rule["id"]] += Decimal(rule["confirmed"])
            if course["normalized_category"] == "일반선택":
                bucket["general_elective"] += Decimal(course["earned"])
    history_by_term, history_cumulative = history_comparison(history, history_cohort)
    return {"reference": "official_local", "completion_rows": len(completion.portal_audit_rows),
            "completion_parse_states": dict(Counter(row["parse_status"] for row in completion.portal_audit_rows)),
            "paired": paired, "completion_comparison": dict(comparison), "completion_areas": summaries,
            "unverified_cause_groups": dict(unverified),
            "generation_relation": print_days,
            "independent_cutoff_verified": False,
            "trace_totals": {key: {metric: str(value) for metric, value in subtotal.items()}
                             for key, subtotal in trace_totals.items()},
            "history_rows": len(history.records), "history_review_issues": len(history.issues),
            "reported_terms": len(history.portal_term_totals), "history_comparison": history_by_term,
            "history_cumulative_comparison": history_cumulative}


def verify(root, cohort, academic_only=False):
    academics = verify_academics(root, cohort)
    if academic_only:
        return academics
    facilities = []
    sources = {}
    for code in ("H01", "H02", "H03"):
        entries = read_room_workbook(unique_source(root, code), code)
        sources[code] = dict(Counter(entry.kind for entry in entries))
        facilities.extend(entries)
    rooms = review_room_capacity(facilities)
    return {**academics,
            "room_source_observations": sources,
            "room_conflicts_by_kind": dict(Counter(row["kind"] for row in rooms if row["state"] == "conflict"))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--cohort", type=int, choices=range(2023, 2027), default=2026)
    parser.add_argument("--academic-only", action="store_true")
    args = parser.parse_args()
    try:
        root = args.source or Path(os.environ["SOURCE_DATA_DIR"])
        print(json.dumps(verify(root.resolve(strict=True), args.cohort, args.academic_only)))
    except (OSError, KeyError, ValueError):
        parser.exit(2, "Official local verification requires supported readable sources.\n")


if __name__ == "__main__":
    main()
