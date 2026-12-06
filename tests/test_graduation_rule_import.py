import pytest
from openpyxl import Workbook

from scripts.import_graduation_rules import build_drafts, render_sql


@pytest.fixture
def academic_workbook(tmp_path):
    book = Workbook()
    sheet = book.create_sheet("synthetic_수정2")
    for i in range(3, 22):
        book.create_sheet(f"Synthetic {i}")
    sheet["D3"] = 2025
    sheet["G3"] = "2020-2024"
    for column, elective in (("I", 33), ("F", 24)):
        for row, value in {5: 2, 6: 3, 7: 3, 20: 1, 21: 1, 23: 34, 32: elective,
                           33: 48, 34: 45, 36: 126}.items():
            sheet[f"{column}{row}"] = value
    for column, credits, courses in (
        ("D", "F", {24: "SYN1001", 25: "SYN1002", 26: "SYN1003", 27: "SYN1004",
                    28: "SYN1005 SYN1006", 29: "SYN2001", 30: "SYN2002", 31: "SYN2003"}),
        ("G", "I", {24: "SYN1001", 25: "SYN1002", 26: "SYN2003", 29: "SYN2001", 30: "SYN2002"}),
    ):
        for row, code in courses.items():
            sheet[f"{column}{row}"] = code
            sheet[f"{credits}{row}"] = 3
    path = tmp_path / "synthetic.xlsx"
    book.save(path)
    book.close()
    return path


def test_cohorts_and_locators_are_distinct(academic_workbook):
    earlier, later, *routes = build_drafts(academic_workbook)
    assert (earlier["cohort_from"], earlier["cohort_to"]) == (2023, 2024)
    assert (later["cohort_from"], later["cohort_to"]) == (2025, 2026)
    assert not any(rule["kind"] == "choose_n" for rule in earlier["rules"])
    choice, = [rule for rule in later["rules"] if rule["kind"] == "choose_n"]
    assert choice["choices"] == ["SYN1005", "SYN1006"]
    assert choice["locator"]["cell"] == "D28:F28"
    for draft, elective in ((earlier, 33), (later, 24)):
        assert next(rule for rule in draft["rules"] if rule.get("scope") == "major_elective")[
            "credits"
        ] == elective
        assert all(rule["locator"]["cell"] for rule in draft["rules"])
    assert {route["route"] for route in routes} >= {
        "commerce_undecided", "economics_primary_double", "economics_secondary_double",
    }


def test_render_only_writes_review_queue(academic_workbook):
    sql = render_sql(build_drafts(academic_workbook))
    assert "insert into private.graduation_rule_drafts" in sql
    assert "on conflict (draft_key, source_sha256) do nothing" in sql
    assert "public.graduation_rules" not in sql
