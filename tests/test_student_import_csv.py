from decimal import Decimal

import pytest

from apps.api.student_import_csv import ImportFileError, parse_student_csv

HEADERS = "term,course_code,course_name,credits,grade,status,student_name,student_number"


def test_parse_student_csv_returns_only_review_fields_and_exact_credits():
    content = (
        HEADERS + "\n2026-1,ECO9999,합성 경제학,1.25,A+,completed,합성 학생,9999999999\n"
        "2026-2,ECO9998,합성 세미나,2,,in_progress,합성 학생,9999999999"
    ).encode("utf-8-sig")
    preview = parse_student_csv(content)
    assert preview.records[0].credits == Decimal("1.25")
    assert preview.records[0].source_row == 2
    assert preview.records[1].grade is None
    assert preview.records[1].status == "in_progress"
    assert not preview.issues
    assert "9999999999" not in repr(preview)
    assert "합성 학생" not in repr(preview)
    assert preview.file_hash == parse_student_csv(content).file_hash


def test_invalid_rows_require_review_and_do_not_echo_source_values():
    content = (
        HEADERS + "\n2026-1,ECO9999,합성 경제학,NaN,secret,completed,student,999"
        "\n2026-1,ECO9999,합성 경제학,2,B,unmapped,student,999"
    ).encode()
    preview = parse_student_csv(content)
    assert not preview.records
    assert [(issue.source_row, issue.code) for issue in preview.issues] == [
        (2, "invalid_credits"), (3, "invalid_status")
    ]
    assert "secret" not in repr(preview)


def test_source_row_reports_physical_line_after_a_multiline_field():
    content = (
        HEADERS + '\n2026-1,ECO9999,합성 과목,1,A,completed,"two\nlines",000'
        '\n2026-1,ECO9998,합성 과목,2,B,completed,,'
    ).encode()
    assert [record.source_row for record in parse_student_csv(content).records] == [2, 4]


@pytest.mark.parametrize(("content", "code"), [
    (b"", "invalid_file"),
    (b"\x00\x80", "invalid_file"),
    (b"%PDF-1.7", "invalid_file"),
    (b"term,term,course_code,course_name,credits,grade,status", "invalid_headers"),
    (b"term,course_code", "invalid_headers"),
    (HEADERS.encode(), "empty_file"),
    ((HEADERS + '\n"unterminated').encode(), "invalid_csv"),
])
def test_invalid_input_is_rejected_with_fixed_error_codes(content, code):
    with pytest.raises(ImportFileError, match=f"^{code}$"):
        parse_student_csv(content)
