"""Select scoped A13 revisions and export evaluated requirements with provenance."""

import argparse
import hashlib
import json
import re
from datetime import date
from pathlib import Path

from openpyxl import load_workbook

# Workbook families are identified by their academic scope, not by the numbering in the title.
FAMILIES = {
    "regular_single": (1, 2),
    "commerce_undecided": (3, 4, 21),
    "global_basic_education": (5, 7, 8),
    "economics_primary_double": (6,),
    "economics_secondary_double": (9, 10, 11),
    "degree_transfer": (12, 13, 14),
    "expected_graduate_double": (15, 16),
    "minor": (17, 18),
    "advanced_major": (19,),
    "micro_major": (20,),
}
CODE = re.compile(r"[A-Z]{3}[0-9]{4}")
REVISION = re.compile(r"(?:^|[_\s])수정\s*(\d+)?(?:$|\s)")
DATE = re.compile(r"(?:개정|수정)일\s*[:：]?\s*(20\d{2})[.\-/년]\s*(\d{1,2})[.\-/월]\s*(\d{1,2})")


def select_revision(versions):
    items = list(versions)
    dated = [item for item in items if item["date"]]
    undated = [item for item in items if not item["date"]]
    highest = max(item["revision"] for item in items)
    candidates = [item for item in undated if item["revision"] == highest]
    if dated and max(item["revision"] for item in dated) == highest:
        latest = max(item["date"] for item in dated)
        recent = [item for item in dated if item["date"] == latest]
        revision = max(item["revision"] for item in recent)
        candidates.extend(item for item in recent if item["revision"] == revision)
    if len(candidates) > 1 and len({item["fingerprint"] for item in candidates}) > 1:
        return None
    return min(candidates, key=lambda item: item["sheet"])


def sheet_version(index, sheet):
    suffix = REVISION.search(sheet.title)
    cells = [(i, j, str(value)) for i, row in enumerate(sheet.iter_rows(max_row=130, values_only=True), 1)
             for j, value in enumerate(row, 1) if value is not None]
    texts = [value for _, _, value in cells] + [sheet.title]
    dated = [date(*map(int, m.groups())).isoformat() for text in texts for m in DATE.finditer(text)]
    return {"sheet": index, "title": sheet.title, "revision": int(suffix[1] or 1) if suffix else 0,
            "date": max(dated, default=None), "fingerprint": hashlib.sha256(json.dumps(cells).encode()).hexdigest()}


def build_pack(sheet, index, route, first, last, col, credit, basic, required, totals, *, flags=(), minimum_choices=()):
    rules = []

    def add(key, kind, cell, **fields):
        rules.append({"id": key, "kind": kind, "source": f"A13 시트 {index} {cell}", "status": "ADOPTED", **fields})

    for group, rows in (("major_foundation", basic), ("major_required", required)):
        for row in rows:
            cell = f"{col}{row}"
            codes = CODE.findall(str(sheet[cell].value))
            if not codes:
                raise ValueError(f"A13 missing code at sheet {index} {cell}")
            add(group + "_" + str(row), "required" if len(codes) == 1 else "choose_n", cell,
                codes=codes, group=group, target=1)
    for key, cell in totals.items():
        target = sheet[cell.replace("$", credit)].value
        if type(target) != int or target <= 0:
            raise ValueError(f"A13 invalid threshold at sheet {index} {cell}")
        add(key, "minimum", cell.replace("$", credit), target=target)
    for key, rows, target in minimum_choices:
        codes = [str(sheet[f"{col}{row}"].value) for row in rows]
        if not all(CODE.fullmatch(code) for code in codes):
            raise ValueError(f"A13 invalid alternatives at sheet {index}")
        add(key, "choose_n", f"{col}{rows[0]}:{col}{rows[-1]}", codes=codes, target=target)
    return {"route": route, "sheet": index, "first": first, "last": last, "rules": rules, "flags": list(flags)}


def run(path):
    book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        if len(book.worksheets) != 21:
            raise ValueError("A13 sheet layout changed; review the scope mapping")
        sheets = {i: sheet for i, sheet in enumerate(book.worksheets, 1)}
        by_id = {i: sheet_version(i, sheet) for i, sheet in sheets.items()}
        chosen = {}
        for name, indexes in FAMILIES.items():
            # Sheet 11 explicitly narrows the generic earlier double-major sheets to the secondary route
            # and supplies the previously unspecified programming codes.
            override = 11 if name == "economics_secondary_double" else None
            adopted = by_id[override] if override else select_revision(by_id[i] for i in indexes)
            chosen[name] = {"selected": adopted["sheet"] if adopted else None, "versions": list(indexes),
                            "state": "ADOPTED" if adopted else "CONFLICT"}
        expected = dict(zip(FAMILIES, (2, 4, 5, 6, 11, 14, 15, 18, 19, 20), strict=True))
        if any(chosen[key]["selected"] != value for key, value in expected.items()):
            raise ValueError("A13 selected sheet changed; verify normalized row mapping")
        packs = []

        def add(index, route, years, cols, basic, required, totals, **options):
            packs.append(build_pack(sheets[index], index, route, *years, *cols, basic, required, totals, **options))

        for early, years, cols in ((True, (2023, 2024), ("G", "I")), (False, (2025, 2026), ("D", "F"))):
            for route, index in (("regular_single", 2), ("general_transfer", 2), ("economics_primary_double", 6)):
                add(index, route, years, cols, (24, 25, 26) if early else range(24, 29),
                    (29, 30) if early else (29, 30, 31),
                    {"total": "$36", "liberal": "$23", "advanced": "$34", "major": "$33", "major_electives": "$32"},
                    flags=("standard_general",))
            add(11, "economics_secondary_double", years, cols, (8, 9, 13) if early else range(8, 13),
                (14, 15) if early else (14, 15, 16), {"major": "$18", "major_electives": "$17"},
                flags=("statistics_requirement", "primary_requirements_unverified"))
            add(14, "degree_transfer", years, cols, (9, 10, 11) if early else range(9, 14),
                (14, 15) if early else (14, 15, 16), {"total": "$21", "major": "$18",
                    "major_electives": "$17", "advanced": "$19", "liberal": "$8"},
                flags=("statistics_requirement", "transfer_chapel"))
            add(15, "expected_graduate_double", years, cols, (8, 9, 10) if early else range(8, 13),
                (13, 14) if early else (13, 14, 15), {"major": "$17", "major_electives": "$16", "advanced": "$18"},
                flags=("statistics_requirement", "prior_university_excluded"))
        for years, cols, rows in (((2023, 2023), ("J", "L"), (18, 19, 20)),
                                  ((2024, 2024), ("G", "I"), (18, 19, 20)),
                                  ((2025, 2025), ("D", "F"), (18, 19, 20, 21, 22))):
            add(5, "global_basic_education", years, cols, rows, (23, 24, 25) if years[0] == 2025 else (23, 24),
                {"total": "$30", "major": "$27", "major_electives": "$26", "advanced": "$28", "liberal": "$17"},
                flags=("glc_general_unverified",))
        add(4, "commerce_undecided", (2025, 2026), ("D", "F"), range(24, 29), (29, 30, 31),
            {"major": "$33", "major_electives": "$32", "total": "$46", "advanced": "$44", "liberal": "$23"},
            flags=("standard_general", "commerce_statistics"))
        add(18, "minor", (2023, 2025), ("D", "F"), (9, 10), (11, 12),
            {"major": "$14", "major_electives": "$13"}, flags=("minor_overlap",))
        add(19, "advanced_major", (2023, 2026), ("C", "E"), (15, 16, 17), (18, 19),
            {"major": "$21", "major_electives": "$20"}, flags=("base_degree_unverified",),
            minimum_choices=(("ai_core", range(5, 11), 3), ("ai_application", range(11, 15), 1)))
        add(20, "micro_major", (2023, 2026), ("C", "E"), (), (8,), {},
            minimum_choices=(("economics_options", (9, 10, 11), 1), ("business_options", range(12, 16), 2)))
        with path.open("rb") as stream:
            version = hashlib.file_digest(stream, "sha256").hexdigest()
        return {"version": version, "families": chosen, "versions": list(by_id.values()), "packs": packs}
    finally:
        book.close()


def render_sql(bundle):
    data = json.dumps(bundle, ensure_ascii=False, sort_keys=True).encode().hex()
    return f"""insert into private.academic_rule_bundles (source_sha256, bundle)
select payload->>'version', payload from (select convert_from(decode('{data}', 'hex'), 'UTF8')::jsonb payload) r
on conflict (source_sha256) do nothing;
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--sql", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = run(args.workbook)
    args.output.write_text(render_sql(data) if args.sql else json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
