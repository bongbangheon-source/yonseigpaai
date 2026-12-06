"""Build review-only graduation rule drafts from the local A13 workbook."""

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

from openpyxl import load_workbook

COURSE_CODE = re.compile(r"[A-Z]{3}[0-9]{4}")


def build_drafts(path):
    with path.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    workbook = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        if len(workbook.sheetnames) != 21 or not workbook.sheetnames[1].endswith("_수정2"):
            raise ValueError("Unexpected A13 workbook structure")
        sheet = workbook.worksheets[1]
        if sheet["G3"].value != "2020-2024" or sheet["D3"].value != 2025:
            raise ValueError("A13 cohort headers changed")
        return [
            single_major(sheet, checksum, 2023, 2024, "G", "I", [24, 25, 26], [29, 30]),
            single_major(sheet, checksum, 2025, 2026, "D", "F", [24, 25, 26, 27], [29, 30, 31]),
            *review_routes(workbook.sheetnames, checksum),
        ]
    finally:
        workbook.close()


def locator(sheet_name, cell):
    return {"source": "A13", "sheet": sheet_name, "cell": cell}


def single_major(sheet, checksum, first, last, code_column, credit_column, basic, required):
    def node(kind, cells, **values):
        return {"kind": kind, "locator": locator(sheet.title, cells), **values}

    def course_at(row):
        code = str(sheet[f"{code_column}{row}"].value)
        if not COURSE_CODE.fullmatch(code):
            raise ValueError(f"Missing course code at {code_column}{row}")
        return code

    def credits_at(row):
        value = sheet[f"{credit_column}{row}"].value
        if type(value) is not int or value <= 0:
            raise ValueError(f"Invalid credit cell {credit_column}{row}")
        return value

    nodes = [
        node("minimum_credits", f"{credit_column}{row}", scope=scope, credits=credits_at(row))
        for row, scope in [(23, "general"), (32, "major_elective"), (33, "major"), (36, "total")]
    ]
    for name, rows in (("major_basic", basic), ("major_required", required)):
        nodes.extend(node("required_course", f"{code_column}{r}:{credit_column}{r}",
                          scope=name, code=course_at(r), credits=credits_at(r)) for r in rows)
    if first == 2025:
        choices = str(sheet["D28"].value).split()
        if len(choices) != 2 or len(set(choices)) != 2 or not all(map(COURSE_CODE.fullmatch, choices)):
            raise ValueError("A13 programming alternatives changed format")
        nodes.append(node("choose_n", "D28:F28", scope="major_basic", count=1,
                          choices=choices, credits=credits_at(28)))
    nodes.extend([
        node("minimum_level_credits", f"A34:{credit_column}34", levels=[3000, 4000],
             credits=credits_at(34)),
        node("count", f"C5:{credit_column}5", scope="chapel", count=4, credits=credits_at(5)),
        node("minimum_credits", f"C6:{credit_column}6", scope="writing", credits=credits_at(6)),
        node("minimum_credits", f"C7:{credit_column}7", scope="christianity", credits=credits_at(7)),
        node("distinct_areas", f"B10:{credit_column}19", count=8, credits_per_area=3,
             areas=["literature_arts", "human_history", "values_ethics", "language_expression",
                    "nation_society", "region_world", "logic_math", "nature_universe",
                    "life_environment", "information_technology"],
             required_areas=["logic_math", "information_technology"]),
        node("required_course", f"{code_column}10", scope="logic_math", code="STA1001"),
        node("substitution", f"{code_column}10", original="STA1001", replacement="YHL1009"),
        node("minimum_credits", f"C20:{credit_column}20", scope="rc101", credits=credits_at(20)),
        node("minimum_credits", f"C21:{credit_column}21", scope="social_engagement",
             credits=credits_at(21)),
        node("boolean_certificate", "C8", scope="english", status="unresolved"),
        node("cross_recognition", "A38", status="conflict"),
        node("exclusion", "A38", scope="general_education",
             subjects=["economics_introduction", "economics_overview"], total_credits_retained=True),
    ])
    return {
        "draft_key": f"yonsei-seoul-economics-regular-single-{first}-{last}",
        "source_sha256": checksum,
        "cohort_from": first,
        "cohort_to": last,
        "route": "regular_single",
        "rules": nodes,
        "review_reasons": ["official_revision_priority", "english_certification_scope",
                           "cross_recognition_effective_term", "overlap_policy"],
    }


def review_routes(titles, checksum):
    routes = {
        "commerce_undecided": (3, 4, 21),
        "economics_primary_double": (6,),
        "economics_secondary_double": (9, 10, 11),
        "general_transfer": (1, 2),
        "global_basic_education": (5, 7, 8),
        "degree_transfer": (12, 13, 14),
        "expected_graduate_double": (15, 16),
        "minor": (17, 18),
        "advanced_major": (19,),
        "micro_major": (20,),
    }
    for route, positions in routes.items():
        yield {
            "draft_key": f"yonsei-seoul-economics-{route}",
            "source_sha256": checksum,
            "cohort_from": 2025 if route == "commerce_undecided" else None,
            "cohort_to": None,
            "route": route,
            "rules": [{"kind": "review", "locator": locator(titles[i - 1], "A1")}
                      for i in positions],
            "review_reasons": ["cohort_and_revision_require_review"],
        }


def render_sql(drafts):
    data = json.dumps(drafts, ensure_ascii=False).encode().hex()
    return f"""insert into private.graduation_rule_drafts
    (draft_key, source_sha256, cohort_from, cohort_to, route, rules, review_reasons)
select draft_key, source_sha256, cohort_from, cohort_to, route, rules, review_reasons
from jsonb_to_recordset(convert_from(decode('{data}', 'hex'), 'UTF8')::jsonb) as r(
    draft_key text, source_sha256 text, cohort_from integer, cohort_to integer,
    route text, rules jsonb, review_reasons jsonb
)
on conflict (draft_key, source_sha256) do nothing;
"""


def course_dictionary(source_root):
    def source(group, prefix):
        paths = list((source_root / group).glob(f"{prefix}_*"))
        if len(paths) != 1:
            raise ValueError(f"Expected one {prefix} source")
        return paths[0]

    def read_csv(prefix):
        with source("A", prefix).open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))

    def normalize(name):
        return re.sub(r"[\W_]", "", name).casefold()

    entries = {}

    def record(code, name, ref):
        if COURSE_CODE.fullmatch(code) and name:
            entries.setdefault(code, []).append({"name": name, "locator": ref})

    for i, row in enumerate(read_csv("A01"), 2):
        record(row["학정번호"].strip(), row["국문과목명"].strip(), {"source": "A01", "row": i})

    workbook = load_workbook(source("C", "C01"), read_only=True, data_only=True, keep_links=False)
    try:
        sheet = workbook.active
        sheet.reset_dimensions()
        for i, row in enumerate(sheet.iter_rows(min_col=7, max_col=12, values_only=True), 1):
            key, name = row[0], row[-1]
            if isinstance(key, str) and isinstance(name, str):
                record(key.split("-")[0], name.strip(),
                       {"source": "C01", "sheet": sheet.title, "cell": f"G{i}:L{i}"})
    finally:
        workbook.close()

    normalized = {}
    for code, names in entries.items():
        for candidate in names:
            normalized.setdefault(normalize(candidate["name"]), set()).add(code)

    mappings = []
    for prefix in ("A02", "A03"):
        for i, row in enumerate(read_csv(prefix), 2):
            if row["학정번호"].strip() or not row["과목명"].strip():
                continue
            name = row["과목명"].strip()
            codes = normalized.get(normalize(name), set())
            if prefix == "A02" and i == 11 and normalize(name) == normalize("R 프로그래밍"):
                codes = normalized.get(normalize("R프로그래밍과데이터분석"), set())
            mappings.append({"source": prefix, "row": i, "name": name, "candidates": sorted(codes),
                             "status": "candidate" if len(codes) == 1 else "unresolved"})
    return {"courses": entries, "missing_code_mappings": mappings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--format", choices=("json", "sql", "catalog"), default="json")
    args = parser.parse_args()
    if args.format == "catalog":
        print(json.dumps(course_dictionary(args.workbook.parent.parent), ensure_ascii=False))
        return
    drafts = build_drafts(args.workbook)
    print(render_sql(drafts) if args.format == "sql" else json.dumps(drafts, ensure_ascii=False))


if __name__ == "__main__":
    main()
