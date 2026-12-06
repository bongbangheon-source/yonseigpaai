from apps.api.academic_context import major_gpa


def test_major_gpa_uses_only_the_classified_gpa_attempts():
    rows = [
        ("major_passed", "전공필수", "A0", "completed", False, "3"),
        ("major_failed", "전공필수", "F", "failed", False, "2"),
        ("major_elective", "전공선택", "B0", "completed", False, "1"),
        ("excluded", "전공기초", "A+", "completed", True, "3"),
        ("liberal", "교양", "A+", "completed", False, "3"),
        ("recognition", "전공선택", "A+", "recognized", False, "3"),
        ("pending", "전공선택", "A+", "in_progress", False, "3"),
    ]
    courses = [{"id": key, "exclude_gpa": excluded, "credits": points}
               for key, _, _, _, excluded, points in rows]
    entries = [{"id": key, "raw_grade": grade, "decision": decision} for key, _, grade, decision, _, _ in rows]
    trace = [{"id": key, "normalized_category": category} for key, category, *_ in rows]
    assert major_gpa(courses, entries, trace) == {
        "gpa": "2.5", "gpa_credits": "6", "scope": "a13_independent_major_classification",
    }
    assert major_gpa(courses, entries, [])["gpa"] is None
