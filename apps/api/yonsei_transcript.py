"""Layout adapter for the local B01/B02 Yonsei printouts."""

import re
from dataclasses import replace
from decimal import Decimal
from hashlib import sha256

from apps.api.student_import_csv import (
    ImportFileError,
    ReviewIssue,
    ReviewPreview,
    review_record,
)

COURSE = re.compile(r"[A-Z]{3}[0-9]{4}")
SEMESTER = re.compile(r"((?:19|20)[0-9]{2})학년도([12]|여름|겨울)학기")
SEMESTER_CODES = {"여름": "3", "겨울": "4"}
AMOUNT = re.compile(r"[+-]?[0-9]{1,4}(?:\.[0-9]{1,3})?")
AREAS = {
    "교양": "liberal", "교양기초": "liberal_foundation", "대학교양": "liberal_areas",
    "일반선택": "general_elective", "채플": "chapel", "전공기초": "major_foundation",
    "전공필수": "major_required", "전공선택": "major_electives", "합계": "total",
    "교양(채플)": "chapel", "공통기초(글쓰기)": "writing",
    "공통기초(기독교의이해)": "christianity", "필수교양(학점수)": "liberal_area_credits",
    "필수교양(이수영역수)": "liberal_areas", "선택교양": "liberal_electives",
    "1전공교양필수이수지정과목": "major_liberal_designated", "RC필수과목이수여부": "rc_certificate",
    "교양(소계)": "liberal", "영어인증이수여부": "english_certificate",
    "단일전공(전기)": "major_foundation", "단일전공(전필)": "major_required",
    "단일전공(전선)": "major_electives", "단일전공(소계)": "major",
    "3~4000단위이수학점(타전공)": "advanced",
}
CONDITIONS = {"Y": True, "N": False}


def source_cell_state(value):
    text = compact(value)
    if value is None or text in {"-", "—", "미표시"}:
        return "not_displayed"
    if not text:
        return "blank"
    if text in {"해당없음", "N/A"}:
        return "not_applicable"
    if text in {"미확정", "미확인", "미정"}:
        return "unconfirmed"
    if amount(value) is not None or text in CONDITIONS:
        return "value"
    return "unrecognized"
SUMMARY_COLUMNS = {
    "required": 3, "confirmed": 4, "in_progress": 5, "recognized": 6,
    "substitution_credit": 8, "cross_recognition": 9, "portal_shortage": 10, "remaining": 11,
}


def compact(value):
    return "".join((value or "").split())


def amount(value):
    text = compact(value)
    return str(Decimal(text)) if AMOUNT.fullmatch(text) else None


def matches_header(row, columns):
    return all(compact(row[index]) == title for index, title in columns.items())


def parse_history_rows(rows):
    records, issues, totals = [], [], []
    active_term = None
    cumulative = None
    for source_row, row in enumerate(rows, start=2):
        if len(row) != 17:
            continue
        term = compact(row[0])
        code = compact(row[7])
        if term == "계" and not code:
            cumulative = {"attempted": amount(row[1]), "earned": amount(row[2]), "gpa": amount(row[3])}
            active_term = None
            continue
        if term:
            found = SEMESTER.fullmatch(term)
            active_term = f"{found[1]}-{SEMESTER_CODES.get(found[2], found[2])}" if found else None
            if active_term is not None:
                totals.append({"term": active_term, "attempted": amount(row[1]), "earned": amount(row[2]),
                               "gpa": amount(row[3])})
        if not COURSE.fullmatch(code):
            continue
        if active_term is None:
            issues.append(ReviewIssue(source_row, "unrecognized_history_term"))
            continue
        grade = compact(row[12])
        notes = compact(row[14])
        if "재수강" in notes:
            issues.append(ReviewIssue(source_row, "retake_requires_review"))
        status = {"F": "failed", "NP": "not_passed", "U": "not_passed", "W": "withdrawn", "I": "unknown"}.get(grade)
        status = status or ("completed" if grade else "in_progress" if notes == "수강중" else "unknown")
        # Remarks S marks a superseded attempt. Grade S remains a pass.
        if notes == "S":
            status = "replaced"
        elif notes in {"W", "철회", "수강철회"}:
            status = "withdrawn"
        values = {"term": active_term, "course_code": code, "course_name": (row[9] or "").strip(),
                  "category": (row[6] or "").strip(), "credits": compact(row[11]), "grade": grade, "status": status}
        try:
            records.append(review_record(source_row, values))
        except ImportFileError as exc:
            issues.append(ReviewIssue(source_row, str(exc)))
    return tuple(records), tuple(issues), tuple(totals), cumulative


def parse_summary_rows(rows, *, page=1, table=1):
    output = []
    for source_row, row in enumerate(rows, start=2):
        if len(row) != 12:
            continue
        label_cells = [compact(value) for value in row[:3]]
        last_label = next((value for value in reversed(label_cells) if value), None)
        label = AREAS.get(last_label, "unmapped")
        numbers = {key: amount(row[index]) for key, index in SUMMARY_COLUMNS.items()}
        source_states = {key: source_cell_state(row[index]) for key, index in SUMMARY_COLUMNS.items()}
        required_condition = confirmed_condition = None
        if label in {"rc_certificate", "english_certificate", "major_liberal_designated"}:
            required_condition, confirmed_condition = (CONDITIONS.get(compact(row[index])) for index in (3, 4))
            source_states["required_condition"] = source_states["required"]
            source_states["confirmed_condition"] = source_states["confirmed"]
        has_value = any(value is not None for value in (*numbers.values(), required_condition, confirmed_condition))
        if last_label or has_value:
            output.append({"area": label, "source_row": source_row, "page": page, "table": table, **numbers,
                           "required_condition": required_condition, "confirmed_condition": confirmed_condition,
                           "source_states": source_states,
                           "parse_status": "parsed" if has_value and label != "unmapped" else "review_required"})
    return tuple(output)


def parse_printout(document, raw):
    fingerprint = sha256(raw).hexdigest()
    history_rows, issues, term_totals, audit_rows = [], [], [], []
    cumulative_totals = None
    for page_no, page in enumerate(document, 1):
        finder = page.find_tables()
        for table_no, table in enumerate(finder.tables, 1):
            if table.col_count not in {12, 17}:
                continue
            data = table.extract()
            if not data:
                continue
            header, *rows = data
            if table.col_count == 17 and matches_header(header, {
                0: "학기", 2: "취득", 3: "평균", 6: "과목종별", 7: "학정번호", 9: "교과목명", 11: "학점", 12: "평가",
                14: "비고",
            }):
                data, warnings, totals, cumulative = parse_history_rows(rows)
                history_rows.extend(data)
                issues.extend(warnings)
                term_totals.extend(totals)
                if cumulative is not None:
                    cumulative_totals = cumulative
            elif table.col_count == 12 and matches_header(header, {
                0: "이수구분", 3: "이수기준학점(A)", 4: "학생이수학점(B)", 5: "수강학점(C)", 11: "총잔여학점",
            }):
                audit_rows.extend(parse_summary_rows(rows, page=page_no, table=table_no))
                if len(audit_rows) > 100:
                    raise ImportFileError("too_many_summary_rows")
    if not (history_rows or issues or audit_rows):
        return None
    version = "student-yonsei-pdf-v2" if history_rows or issues else "student-yonsei-summary-v2"
    return replace(ReviewPreview(fingerprint, tuple(history_rows), tuple(issues), version),
                   portal_term_totals=tuple(term_totals), portal_audit_rows=tuple(audit_rows),
                   portal_cumulative_totals=cumulative_totals)
