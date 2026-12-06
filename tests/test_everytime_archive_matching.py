from scripts.audit_everytime_matching import audit_matches


def test_archive_review_remains_pending_across_repeated_teaching_terms():
    def section(term, professor, code="ECO2102", title="미시경제학"):
        return {"id": f"{term}|sinchon|{code}-01-00", "term": term, "campus": "sinchon",
                "course_code": code, "section": "01", "lab": "00", "title": title,
                "instructor_names": professor, "status": "open"}

    rows = [section("2025-1", "교수 가"), section("2025-2", "교수 가"),
            section("2026-1", "교수 나"), section("2026-2", "교수 가", "ECO1103", "미시경제원론")]
    report = audit_matches(rows, [{"archive_ref": "D06", "kind": "review", "title": "미시 경제학",
                                  "instructor_name": "교수 가"}])
    match = report["observations"][0]
    assert match["status"] == "needs_review"
    assert match["candidate_course_codes"] == ["ECO2102"]
    assert match["candidate_terms"] == ["2025-1", "2025-2"]
    assert match["candidate_sections"] == 2


def test_archive_section_with_missing_or_conflicting_evidence_stays_unconfirmed():
    row = {"id": "2026-2|sinchon|ECO1003-01-00", "term": "2026-2", "campus": "sinchon",
           "course_code": "ECO1003", "section": "01", "lab": "00",
           "title": "합성 과목", "instructor_names": "교수 가", "status": "open"}
    observation = {"archive_ref": "E03", "kind": "section", "title": row["title"],
                   "term": row["term"], "course_code": row["course_code"], "section": "01", "lab": "00"}
    result = audit_matches([row], [observation, {**observation, "campus": "sinchon"},
                                   {**observation, "campus": "sinchon", "instructor_name": "교수 나"}])
    assert all(item["status"] == "needs_review" for item in result["observations"])
    assert [item["exact_section_key"] for item in result["observations"]] == [False, True, False]
