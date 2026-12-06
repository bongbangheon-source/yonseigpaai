"""Parse the local course catalog into a review-only snapshot."""

import argparse
import hashlib
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from openpyxl import load_workbook

FIELDS = {
    "학기": "term", "캠퍼스": "campus", "개설전공": "department", "학년": "year",
    "과목종별": "category", "수업세션": "session", "학정번호-분반-실습": "section_key",
    "학점": "credits", "교과목명": "name", "폐강여부": "cancellation", "과목군": "course_group",
    "분야": "area", "특성화": "specialization", "담당교수": "instructors",
    "강의시간": "schedule", "강의실": "room", "언어": "language", "원격강의여부": "delivery",
    "평가방식": "grading", "국외교환학생수강가능": "exchange", "기타유의사항": "notes",
}
REQUIRED = {"term", "campus", "section_key", "credits", "name", "cancellation"}
SECTION = re.compile(r"([A-Z]{3}\d{4})-(\d+)-(\d+)")
TERM = re.compile(r"(\d{4})-([12])학기")
CAMPUSES = {"신촌": "sinchon", "국제": "international"}


def text(value):
    return "" if value is None else str(value)


def header(values, previous):
    if not previous:
        previous = ("",) * len(values)
    result = {}
    for index in range(max(len(values), len(previous))):
        lower = re.sub(r"\s+", "", values[index] if index < len(values) else "")
        upper = re.sub(r"\s+", "", previous[index] if index < len(previous) else "")
        field = FIELDS.get(lower) or FIELDS.get(upper + lower) or FIELDS.get(upper)
        if field:
            if field in result:
                return {}
            result[field] = index
    return result


def meetings(value):
    parsed = []
    period = r"(?:-1|\d+)"
    for part in re.split(r"/|,(?=\s*[월화수목금토일]\s*-?\d)", value):
        match = re.fullmatch(rf"\s*([월화수목금토일])\s*({period}(?:\s*,\s*{period})*)\s*", part)
        if match:
            parsed.append({"day": match[1], "periods": [int(n) for n in match[2].split(",")]})
        elif part.strip():
            parsed.append({"raw": part.strip(), "status": "unresolved"})
    return parsed


def section(raw):
    key = SECTION.fullmatch(raw["section_key"].strip())
    term = TERM.fullmatch(raw["term"].strip())
    campus = CAMPUSES.get(raw["campus"].strip())
    if not key or not term or not campus or not raw["name"].strip():
        raise ValueError("invalid_section_identity")
    try:
        credits = Decimal(raw["credits"].strip())
    except InvalidOperation as error:
        raise ValueError("invalid_credits") from error
    if not credits.is_finite() or credits < 0:
        raise ValueError("invalid_credits")
    cancellation = raw["cancellation"].strip()
    status = "cancelled" if cancellation in {"폐강", "Y"} else "open" if cancellation in {"", "N"} else "unresolved"
    schedule = meetings(raw.get("schedule", ""))
    notes = raw.get("notes", "")
    return {
        "term": f"{term[1]}-{term[2]}", "campus": campus, "course_code": key[1],
        "section_code": key[2], "lab_code": key[3], "name": raw["name"].strip(),
        "credits": str(credits), "status": status, "official_quota": None,
        "target_years": [int(n) for n in re.findall(r"\d+", raw.get("year", ""))],
        "year_policy": "unresolved" if raw.get("year", "").strip() else None,
        "meetings": schedule, "rooms": [x.strip() for x in raw.get("room", "").split("/") if x.strip()],
        "instructors": raw.get("instructors", "").strip(), "language": raw.get("language", "").strip(),
        "delivery": raw.get("delivery", "").strip(), "grading": raw.get("grading", "").strip(),
        "category": raw.get("category", "").strip(), "department": raw.get("department", "").strip(),
        "uic": [flag for flag in ("UIC First", "UIC Open") if flag.casefold() in notes.casefold()],
    }


def read_catalog(path, dictionary=None):
    with path.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    rows, issues, seen = [], [], set()
    known = (dictionary or {}).get("courses", {})
    try:
        sheet = book.active
        sheet.reset_dimensions()
        columns, previous = {}, ()
        for index, row in enumerate(sheet.values, 1):
            values = tuple(map(text, row))
            if not columns:
                mapping = header(values, previous)
                if REQUIRED <= mapping.keys():
                    columns = mapping
                previous = values
                continue
            raw = {key: values[i] if i < len(values) else "" for key, i in columns.items()}
            if not raw["section_key"].strip():
                continue
            try:
                normalized = section(raw)
            except ValueError as error:
                issues.append({"row": index, "issue": str(error)})
                continue
            key = "|".join((normalized["term"], normalized["campus"], raw["section_key"].strip()))
            if key in seen:
                issues.append({"row": index, "issue": "duplicate_section"})
                continue
            seen.add(key)
            aliases = known.get(normalized["course_code"], [])
            catalog_names = {a["name"] for a in aliases if a["locator"]["source"] == "A01"}
            if catalog_names and normalized["name"] not in catalog_names:
                issues.append({"row": index, "issue": "catalog_name_mismatch"})
            if normalized["status"] == "unresolved":
                issues.append({"row": index, "issue": "unknown_cancellation"})
            if any(m.get("status") == "unresolved" for m in normalized["meetings"]):
                issues.append({"row": index, "issue": "unparsed_meeting"})
            rows.append({"source_sha256": checksum, "section_key": key,
                         "locator": {"source": "C01", "sheet": sheet.title, "row": index},
                         "raw": raw, "normalized": normalized})
        if not columns:
            raise ValueError("Catalog header not found")
    finally:
        book.close()
    return {"sections": rows, "issues": issues}


def render_statements(result):
    batches = [(table, json.dumps(result[key], ensure_ascii=False).encode().hex())
               for key, table in (("sections", "catalog_observations"), ("issues", "catalog_parse_issues"))]
    checksum = result["sections"][0]["source_sha256"] if result["sections"] else None
    if not checksum or not re.fullmatch(r"[a-f0-9]{64}", checksum):
        raise ValueError("No valid sections to import")
    return f"""insert into private.{batches[0][0]} (source_sha256, section_key, locator, raw, normalized)
select source_sha256, section_key, locator, raw, normalized
from jsonb_to_recordset(convert_from(decode('{batches[0][1]}', 'hex'), 'UTF8')::jsonb)
as s(source_sha256 text, section_key text, locator jsonb, raw jsonb, normalized jsonb)
on conflict (source_sha256, section_key) do nothing;
insert into private.{batches[1][0]} (source_sha256, source_row, issue_code)
select '{checksum}', "row", issue
from jsonb_to_recordset(convert_from(decode('{batches[1][1]}', 'hex'), 'UTF8')::jsonb)
as i("row" integer, issue text)
on conflict (source_sha256, source_row, issue_code) do nothing;
"""


def render_sql(result):
    return f"begin;\n{render_statements(result)}commit;\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--dictionary", type=Path)
    parser.add_argument("--format", choices=("json", "sql"), default="json")
    args = parser.parse_args()
    dictionary = json.loads(args.dictionary.read_text(encoding="utf-8")) if args.dictionary else None
    result = read_catalog(args.workbook, dictionary)
    print(render_sql(result) if args.format == "sql" else json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
