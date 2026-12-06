"""Inspect and compare archived Yonsei workbooks and PDFs without network or DB writes."""

import argparse
import json
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path
from unicodedata import normalize

from scripts.import_catalog import read_catalog
from scripts.parse_syllabus import parse_pdf

CAMPUSES = {"seoul": {"sinchon", "international"}, "sinchon": {"sinchon"}, "international": {"international"}}
ECONOMICS_LABELS = {"경제학부", "상경대학 경제학전공"}
FIELDS = ("name", "instructors", "credits", "meetings", "rooms", "status", "official_quota")


def label(value):
    return " ".join(normalize("NFC", value).split())


def scope(catalog, *, term, campus, department, course, section):
    department = label(department)
    departments = ECONOMICS_LABELS if department in ECONOMICS_LABELS else {department}
    return [row for row in catalog["sections"] if (
        (item := row["normalized"])["term"] == term and item["campus"] in CAMPUSES[campus]
        and label(item["department"]) in departments
        and (not course or item["course_code"] == course)
        and (section is None or int(item["section_code"]) == section)
    )]


def index(rows):
    keys = {}
    for row in rows:
        item = row["normalized"]
        key = (item["term"], item["campus"], item["course_code"], int(item["section_code"]), int(item["lab_code"]))
        if key in keys:
            raise ValueError("Ambiguous normalized section identity")
        keys[key] = item
    return keys


def comparable(key, value):
    if value is None or value == "" or value == []:
        return None
    if key == "credits":
        return Decimal(value)
    if key == "instructors":
        return sorted(label(name) for name in re.split(r"\s*[,/]\s*", value) if name)
    if key == "rooms":
        return sorted(label(room) for room in value)
    if key == "meetings":
        return sorted(json.dumps(meeting, ensure_ascii=False, sort_keys=True) for meeting in value)
    return label(value) if isinstance(value, str) else value


def compare(rows, baseline):
    observed, previous = index(rows), index(baseline)
    common = observed.keys() & previous.keys()
    changed, missing = Counter(), Counter()
    for key in common:
        new, old = observed[key], previous[key]
        if (new["section_code"], new["lab_code"]) != (old["section_code"], old["lab_code"]):
            changed["section_notation"] += 1
        for field in FIELDS:
            new_value = comparable(field, new.get(field))
            old_value = comparable(field, old.get(field))
            if new_value is None or old_value is None:
                missing[field] += 1
            elif new_value != old_value:
                changed[field] += 1
    return {"common_sections": len(common), "only_input": len(observed.keys() - previous.keys()),
            "only_baseline": len(previous.keys() - observed.keys()), "field_differences": dict(changed),
            "not_comparable": dict(missing)}


def inspect(workbook, pdfs, baseline, filters):
    catalog = read_catalog(workbook)
    rows = scope(catalog, **filters)
    keys = index(rows)
    sections = {row["section_key"] for row in rows}
    documents = [parse_pdf(path, catalog) for path in pdfs]
    linked = [doc for doc in documents if len(doc["section_candidates"]) == 1
              and doc["section_candidates"][0] in sections]
    report = {
        "mode": "archived_files", "network_requests": 0, "database_writes": 0,
        "courses": len({key[2] for key in keys}), "sections": len(keys),
        "status": dict(Counter(row["normalized"]["status"] for row in rows)),
        "workbook_issues": dict(Counter(issue["issue"] for issue in catalog["issues"])),
        "known_quota": sum(row["normalized"]["official_quota"] is not None for row in rows),
        "syllabi": {"inputs": len(documents), "linked_in_scope": len(linked),
                    "unresolved_or_out_of_scope": len(documents) - len(linked),
                    "flags": dict(Counter(flag for doc in linked for flag in doc["flags"])),
                    "teamwork_unknown": sum(doc["teamwork_presence"] is None for doc in linked)},
    }
    if baseline:
        report["comparison"] = compare(rows, scope(read_catalog(baseline), **filters))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--syllabus", nargs="*", type=Path, default=[])
    parser.add_argument("--term", default="2026-2")
    parser.add_argument("--campus", choices=CAMPUSES, default="seoul")
    parser.add_argument("--department", default="경제학부")
    parser.add_argument("--course")
    parser.add_argument("--section", type=int)
    args = parser.parse_args()
    filters = {key: getattr(args, key) for key in ("term", "campus", "department", "course", "section")}
    if (not re.fullmatch(r"\d{4}-[12]", args.term) or args.course and not re.fullmatch(r"[A-Z]{3}\d{4}", args.course)
            or args.section is not None and (not args.course or args.section < 0)):
        parser.error("Invalid archived search scope.")
    try:
        report = inspect(args.workbook, args.syllabus, args.baseline, filters)
    except (OSError, ValueError):
        parser.exit(2, "The archived files could not be inspected with the registered layout.\n")
    print(json.dumps(report, ensure_ascii=False))
    return int(not report["sections"])


if __name__ == "__main__":
    raise SystemExit(main())
