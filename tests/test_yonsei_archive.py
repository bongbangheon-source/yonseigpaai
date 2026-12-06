import pytest

from scripts.inspect_yonsei_archive import compare, index, scope


def row(**overrides):
    return {"normalized": {"term": "2026-2", "campus": "sinchon", "department": "상경대학 경제학전공",
                           "course_code": "ECO1001", "section_code": "01", "lab_code": "00",
                           "name": "합성 과목", "credits": "3.0", "instructors": "강의자 A, 강의자 B",
                           "meetings": [{"day": "mon"}], "rooms": ["A"], "status": "open",
                           "official_quota": 0, **overrides}}


def test_scope_matches_registered_economics_label_and_zero_section():
    expected = row(section_code="00")
    catalog = {"sections": [expected, row(), row(section_code="00", term="2026-1"),
                            row(section_code="00", department="다른 학과")]}
    assert scope(catalog, term="2026-2", campus="seoul", department="경제학부",
                 course="ECO1001", section=0) == [expected]


def test_compare_distinguishes_field_changes_missing_values_and_unmatched_sections():
    result = compare([row(section_code="1", credits="3", instructors="강의자 B / 강의자 A",
                          meetings=[{"day": "tue"}], rooms=["B"], status="cancelled"), row(section_code="02")],
                     [row(official_quota=None), row(section_code="03")])
    assert result == {"common_sections": 1, "only_input": 1, "only_baseline": 1,
                      "field_differences": {"section_notation": 1, "meetings": 1, "rooms": 1, "status": 1},
                      "not_comparable": {"official_quota": 1}}
    assert compare([row(official_quota=1)], [row()])["field_differences"] == {"official_quota": 1}


def test_duplicate_normalized_section_is_rejected():
    with pytest.raises(ValueError, match="Ambiguous normalized section identity"):
        index([row(), row(section_code="1")])
