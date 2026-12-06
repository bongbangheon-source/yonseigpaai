from io import BytesIO

from openpyxl import Workbook

from apps.api.credit_engine import Attempt, calculate_credits
from apps.api.yonsei_transcript import (
    parse_history_rows,
    parse_summary_rows,
    source_cell_state,
)
from collectors.yonsei.room_capacity import read_room_workbook


def history_row(term, grade, code="SYN1001", note=""):
    return [term, "3", "3", "4.0", None, None, "합성", code, "01", "합성 과목", "synthetic teacher",
            "3", grade, None, note, None, None]


def test_history_recognizes_local_semesters_and_preserves_unknown():
    rows = [history_row("2026학년도여\n름학기", "A0"),
            history_row("", "", "SYN1002", "수강중"),
            history_row("유효하지않은학기", "P", "SYN1003"),
            history_row("", "A0", "SYN1004")]
    records, issues, terms, cumulative = parse_history_rows(rows)
    assert [record.term for record in records] == ["2026-3", "2026-3"]
    assert records[1].status == "in_progress"
    assert [issue.code for issue in issues] == ["unrecognized_history_term", "unrecognized_history_term"]
    assert terms == ({"term": "2026-3", "attempted": "3", "earned": "3", "gpa": "4.0"},)
    assert cumulative is None
    assert "teacher" not in repr(records)


def test_history_extracts_cumulative_footer_without_creating_a_course_or_a_term():
    footer = ["계", "6", "3", "3.7", None, None, "환산점수", *([None] * 10)]
    records, issues, terms, cumulative = parse_history_rows([
        history_row("2025학년도2학기", "A0"), footer,
    ])
    assert len(records) == len(terms) == 1 and not issues
    assert cumulative == {"attempted": "6", "earned": "3", "gpa": "3.7"}


def test_degree_totals_never_copy_course_substitution_text():
    rows = [["교양", "일반선택", None, "3", "2", "0", "0", "private sample", "0", "0", "-1", "1"]]
    output = parse_summary_rows(rows)
    assert output[0]["area"] == "general_elective"
    assert output[0]["portal_shortage"] == "-1"
    assert output[0]["remaining"] == "1"
    assert "private sample" not in repr(output)


def test_b01_recognizes_nested_rows_and_keeps_blank_conditions_visible():
    rows = [
        ["전공", "단일전공", "단일전공(전기)", "15", "12", "3", "", "sensitive prose", "", "", "", ""],
        ["", "", "단일전공(전필)", "9", "6", "", "", "", "", "", "-3", "3"],
        ["", "RC필수과목", "RC필수과목이수여부", "Y", "N", "", "", "", "", "", "", ""],
        ["기타", "인증", "영어인증이수여부", "N", "", "", "", "", "", "", "", ""],
        ["", "", "1전공 교양필수 이수지정과목", "", "", "", "", "", "", "", "", ""],
        ["합계", "", "합계", "126", "30", "", "", "", "", "", "", ""],
    ]
    parsed = parse_summary_rows(rows, page=1, table=2)
    assert [row["area"] for row in parsed] == [
        "major_foundation", "major_required", "rc_certificate", "english_certificate", "major_liberal_designated", "total",
    ]
    assert parsed[0]["page"] == 1 and parsed[0]["table"] == 2
    assert parsed[2]["required_condition"] is True and parsed[2]["confirmed_condition"] is False
    assert parsed[3]["required_condition"] is False and parsed[3]["confirmed_condition"] is None
    assert parsed[4]["parse_status"] == "review_required"
    assert "sensitive prose" not in repr(parsed)


def test_summary_distinguishes_zero_blank_omitted_and_unconfirmed():
    values = ("0", "", None, "-", "해당 없음", "미확정")
    assert [source_cell_state(value) for value in values] == [
        "value", "blank", "not_displayed", "not_displayed", "not_applicable", "unconfirmed",
    ]


def test_history_distinguishes_retake_remarks_and_credit_buckets():
    synthetic_rows = [
        history_row("2025학년도2학기", "F", note="R"),
        history_row("", "S", "SYN1002"),
        history_row("", "NP", "SYN1003"),
        history_row("", "", "SYN1004", "W"),
        history_row("", "P", "SYN1005"),
        history_row("2025학년도1학기", "A0", note="S"),
    ]
    synthetic_rows[4][11] = "0"
    records, issues, _, _ = parse_history_rows(synthetic_rows)
    assert not issues
    assert [row.status for row in records] == ["failed", "completed", "not_passed", "withdrawn", "completed", "replaced"]
    attempts = [Attempt(id=str(i), term=row.term, course_code=row.course_code, credits=row.credits,
                        grade=row.grade, status=row.status) for i, row in enumerate(records)]
    result = calculate_credits(attempts, 2025)
    assert result["by_term"]["2025-1"]["portal_accounted"] == "0"
    assert result["by_term"]["2025-2"]["listed"] == "12"
    assert result["by_term"]["2025-2"]["portal_accounted"] == "9"
    assert result["by_term"]["2025-2"]["earned"] == result["earned"] == "3"
    assert result["by_term"]["2025-2"]["cumulative_earned"] == "3"
    assert result["by_term"]["2025-2"]["gpa_credits"] == "3"


def test_room_book_reads_explicit_capacity_columns_and_keeps_unknown_date():
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.cell(2, 33, "강의실 수용인원")
    worksheet.cell(5, 33, "I자 A201(104)")
    worksheet.cell(5, 14, "I자 A201")
    worksheet.cell(5, 11, "40~59")
    worksheet.cell(5, 21, 110)
    data = BytesIO()
    workbook.save(data)
    rows = read_room_workbook(data, "H02")
    assert [(row.kind, row.value, row.lower, row.upper, row.as_of) for row in rows] == [
        ("physical_seats", 104, None, None, None), ("range", None, 40, 59, None),
    ]
