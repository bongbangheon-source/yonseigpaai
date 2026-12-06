"""Parse a canonical academic-history CSV into a local review result."""

import csv
import re
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
from io import StringIO

MAX_BYTES = 10 * 1024 * 1024
MAX_ROWS = 5000
PARSER_VERSION = "student-csv-v1"
COLUMNS = frozenset({"term", "course_code", "course_name", "credits", "grade", "status"})
OPTIONAL_COLUMNS = frozenset({"category", "attempt_no", "retake_mode", "previous_grade_finalized"})
CERTIFICATE_COLUMNS = frozenset({"rc", "english"})
STATUSES = frozenset({
    "registered", "in_progress", "completed", "failed", "not_passed", "withdrawn",
    "recognized", "replaced", "retake_excluded", "unknown",
})


class ImportFileError(ValueError):
    """A fixed error code suitable for review feedback."""


@dataclass(frozen=True)
class ReviewRecord:
    source_row: int
    term: str
    course_code: str
    course_name: str
    credits: Decimal
    grade: str | None
    status: str
    category: str | None = None
    attempt_no: int | None = None
    retake_mode: str | None = None
    previous_grade_finalized: bool | None = None


@dataclass(frozen=True)
class ReviewIssue:
    source_row: int
    code: str


@dataclass(frozen=True)
class ReviewPreview:
    file_hash: str
    records: tuple[ReviewRecord, ...]
    issues: tuple[ReviewIssue, ...]
    parser_version: str = PARSER_VERSION
    certificates: tuple[tuple[str, bool], ...] = ()
    portal_term_totals: tuple[dict, ...] = ()
    portal_audit_rows: tuple[dict, ...] = ()
    portal_cumulative_totals: dict[str, str | None] | None = None


def review_record(source_row: int, values: dict[str, str]) -> ReviewRecord:
    term = values["term"]
    if not re.fullmatch(r"[12][0-9]{3}-[1-4]", term):
        raise ImportFileError("invalid_term")
    course_code = values["course_code"]
    if not re.fullmatch(r"[A-Z]{2,8}[0-9]{3,6}", course_code):
        raise ImportFileError("invalid_course_code")
    course_name = values["course_name"]
    if not course_name or len(course_name) > 200 or not course_name.isprintable():
        raise ImportFileError("invalid_course_name")
    credits = values["credits"]
    if not re.fullmatch(r"[0-9]{1,4}(?:\.[0-9]{1,2})?", credits):
        raise ImportFileError("invalid_credits")
    grade = values["grade"]
    if grade and not re.fullmatch(r"(?:[ABCD][+0-]?|F|P|NP|S|U|W|I)", grade):
        raise ImportFileError("invalid_grade")
    status = values["status"]
    if status not in STATUSES:
        raise ImportFileError("invalid_status")
    category = values.get("category", "")
    if category and (len(category) > 80 or not category.isprintable()):
        raise ImportFileError("invalid_category")
    attempt = values.get("attempt_no", "")
    if attempt and not re.fullmatch(r"[1-9][0-9]?", attempt):
        raise ImportFileError("invalid_attempt")
    retake = values.get("retake_mode", "")
    final = values.get("previous_grade_finalized", "").lower()
    if retake and (retake not in {"counted", "exception"} or not attempt or int(attempt) < 2):
        raise ImportFileError("invalid_retake_mode")
    if final not in {"", "true", "false"} or final and not retake:
        raise ImportFileError("invalid_previous_grade_state")
    return ReviewRecord(source_row, term, course_code, course_name, Decimal(credits), grade or None,
                        status, category or None, int(attempt) if attempt else None, retake or None,
                        final == "true" if final else None)


def parse_student_csv(content: bytes) -> ReviewPreview:
    if not content or len(content) > MAX_BYTES or b"\0" in content or content.startswith(b"%PDF-"):
        raise ImportFileError("invalid_file")
    try:
        reader = csv.reader(StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
        headers = next(reader, [])
        if len(headers) != len(set(headers)) or not COLUMNS.issubset(headers):
            raise ImportFileError("invalid_headers")
        indexes = {name: index for index, name in enumerate(headers)
                   if name in COLUMNS | OPTIONAL_COLUMNS | CERTIFICATE_COLUMNS}
        records = []
        issues = []
        reported = {name: set() for name in CERTIFICATE_COLUMNS}
        next_line = reader.line_num + 1
        for row_count, row in enumerate(reader, start=1):
            if row_count > MAX_ROWS:
                raise ImportFileError("too_many_rows")
            row_number, next_line = next_line, reader.line_num + 1
            if len(row) != len(headers):
                issues.append(ReviewIssue(row_number, "column_count"))
                continue
            values = {name: row[i].strip() for name, i in indexes.items()}
            for name in CERTIFICATE_COLUMNS:
                value = values.get(name, "").lower()
                if value in {"true", "false"}:
                    reported[name].add(value == "true")
                elif value:
                    issues.append(ReviewIssue(row_number, f"invalid_{name}_certificate"))
            try:
                records.append(review_record(row_number, values))
            except ImportFileError as exc:
                issues.append(ReviewIssue(row_number, str(exc)))
    except UnicodeError:
        raise ImportFileError("invalid_file") from None
    except csv.Error:
        raise ImportFileError("invalid_csv") from None
    if not records and not issues:
        raise ImportFileError("empty_file")
    certificates = []
    for name, claims in sorted(reported.items()):
        if len(claims) == 1:
            certificates.append((name, next(iter(claims))))
        elif len(claims) > 1:
            issues.append(ReviewIssue(0, f"conflicting_{name}_certificate"))
    return ReviewPreview(sha256(content).hexdigest(), tuple(records), tuple(issues),
                         certificates=tuple(certificates))
