from scripts import plan_everytime_collection as planning


def row(key, *, term="2025-1", code="ECO1103", title="미시경제원론", names="교수 가", status="open"):
    return {"id": key, "term": term, "campus": "sinchon", "course_code": code, "section": "01", "lab": "00",
            "title": title, "instructor_names": names, "status": status}


def test_plan_deduplicates_searches_and_requires_review_for_code_collision():
    plan = planning.build_plan([
        row("x"), row("y", term="2025-2", title="미시 경제원론"),
        row("z", term="2026-1", code="ECO2102"),
        row("cancelled", status="cancelled"),
        row("joint", names="교수 가,교수 나"),
        row("conflict"), row("conflict", title="다른 제목"),
    ])
    (search,) = plan["review_searches"].values()
    assert search["section_keys"] == ["x", "y", "z"]
    assert search["requires_code_review"]
    assert search["course_codes"] == ["ECO1103", "ECO2102"]
    sections = {item["section_key"]: item for item in plan["sections"]}
    assert {item["collection_status"] for item in sections.values()} == {"not_attempted"}
    assert sections["y"]["timetable_scope"]["term"] == "2025-2"
    assert sections["y"]["timetable_scope"]["section"] == "01"
    assert sections["cancelled"]["eligibility"] == "not_open"
    assert sections["conflict"]["eligibility"] == "yonsei_snapshot_conflict"
    assert sections["joint"]["review_match"] == "needs_review"


def test_initialize_never_overwrites_a_changed_checkpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(planning, "ROOT", tmp_path)
    first = planning.build_plan([row("initial")])
    changed = planning.build_plan([row("changed")])
    assert planning.save_plan(first) == "initialized"
    assert planning.save_plan(first) == "unchanged"
    assert planning.save_plan(changed) == "existing_checkpoint_preserved"
    assert planning.save_plan(first) == "unchanged"
