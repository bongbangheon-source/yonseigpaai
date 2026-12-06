from dataclasses import replace
from datetime import date
from decimal import Decimal
from time import perf_counter
from uuid import UUID, uuid4

import pytest
from ortools.sat.python import cp_model
from pydantic import ValidationError
from test_personal_roadmap import MICRO_PREREQUISITE, profile

from apps.api.personal_timetable import (
    build_context,
    generate_timetable,
    unmet_required,
    validate_timetable,
)
from apps.api.personal_timetable_routes import mark_stale, signature
from apps.api.planning import Meeting, meeting_conflict_reason
from apps.api.timetable_inputs import (
    PersonalTimetableRequest,
    option_from_section,
    term_scope,
)
from apps.api.timetable_optimizer import bounded_lex
from scripts.import_catalog import meetings


def section(code, text, *, division="01", lab="00", campus="sinchon", delivery="대면", state="open",
            term="2026-2", credits="3", revision=None, instructor="Test Instructor"):
    return {"id": str(uuid4()), "term": term, "course_code": code, "section": division, "lab": lab,
            "campus": campus, "delivery": delivery, "name": code, "status": state, "credits": credits,
            "category": "전선", "meetings": meetings(text), "rooms": ["fixture"], "instructors": instructor,
            "eligible_for_selection": state == "open", "observed_at": "2026-08-01T00:00:00+00:00",
            "source": "fixture", "official_quota": None, "official_quota_status": "unknown",
            "syllabus": {"revision": revision} if revision else None}


def scope(term="2026-2"):
    return term_scope({"latest_observed_term": "2026-2", "terms": ["2026-2", "2025-2"]}, term,
                      today=date(2026, 12, 1))


def context(*rows, student=None, roadmap=None, term="2026-2", **settings):
    return build_context(student or profile(), list(rows), scope(term), PersonalTimetableRequest(term=term, **settings),
                         roadmap)


@pytest.mark.parametrize(("start", "end", "other"), [(540, 590, 540), (540, 590, 570), (540, 590, 590)])
def test_overlap_respects_half_open_intervals(start, end, other):
    first = Meeting(day=0, start=start, end=end, mode="campus", campus="sinchon")
    second = Meeting(day=0, start=other, end=650, mode="live")
    assert meeting_conflict_reason(first, second, None) == ("class_overlap" if other < end else None)
    assert meeting_conflict_reason(first, second.model_copy(update={"day": 1}), None) is None


def test_negative_period_and_partial_historical_fragment():
    raw = section("ECO3200", "화4", term="2025-2")
    raw["meetings"].append({"raw": "목-1,0", "status": "unresolved"})
    fixed = option_from_section(raw)
    assert {(row.day, row.start, row.end) for row in fixed.section.meetings} == {(1, 720, 770), (3, 420, 530)}
    assert fixed.row["meetings"][-1]["raw"] == "목-1,0"
    assert fixed.section.timing_known
    partial = option_from_section(section("ECO3200", "화4/별도 공지"))
    assert not partial.section.timing_known and "partial_class_time" in partial.warnings


def test_evening_evidence_and_substitutions_stay_scoped():
    row = section("ECO3200", "목10,11", term="2024-1")
    known = option_from_section(row)
    assert [(item.start, item.end) for item in known.section.meetings] == [(1080, 1190)]
    assert "evening_slot_applied_from_shared_class_grid" in known.warnings
    unrelated = option_from_section({**row, "section": "02"})
    assert [(item.start, item.end) for item in unrelated.section.meetings] == [(1080, 1130)]
    assert not unrelated.section.timing_known
    aliases = {"ECO1101": {"ECO1003"}, "ECO1103": {"ECO1003"}}
    assert len(unmet_required(aliases.keys(), aliases, {"ECO1003"})) == 1
    assert not unmet_required(aliases.keys(), aliases, {"ECO1003", "ECO1101"})


def test_combination_has_one_credit_and_all_weekly_blocks():
    first = section("ECO1101", "월1/목3", lab="01", credits="0.5")
    second = section("ECO1101", "월1/금3", lab="02", credits="0.5")
    sibling = section("ECO1103", "목3/수7", credits="3")
    invalid = section("ECO1104", "수1,2/수2,3", lab="01")
    ctx = context(first, second, sibling, invalid, required={"ECO1101", "ECO1103"},
                  fixed_sections={second["id"]}, target="3.5", minimum="3.5", maximum="3.5")
    assert ctx.excluded[invalid["id"]] == ["bundle_internal_overlap"]
    chosen = generate_timetable(ctx)
    assert set(chosen["selected_ids"]) == {second["id"], sibling["id"]}
    assert chosen["credits"] == Decimal("3.5")
    duplicates = validate_timetable(ctx, [first["id"], second["id"]])
    assert "duplicate_course" in {reason["code"] for reason in duplicates["violations"]}
    overlaps = validate_timetable(ctx, [first["id"], sibling["id"]])
    assert "class_overlap" in {reason["code"] for reason in overlaps["violations"]}
    assert "fixed_sections_missing" in {reason["code"] for reason in overlaps["violations"]}


def test_cross_campus_and_dated_exam_are_separate():
    early = Meeting(day=0, start=540, end=590, mode="campus", campus="sinchon")
    late = Meeting(day=0, start=600, end=650, mode="campus", campus="international")
    assert meeting_conflict_reason(early, late, None) == "campus_transfer_unverified"
    assert meeting_conflict_reason(early, late, 90) == "campus_transfer"
    assert meeting_conflict_reason(early, late.model_copy(update={"campus": "sinchon"}), 90,
                                   same_campus=15) == "building_transfer"
    course = Meeting(day=0, start=660, end=710, mode="live", starts_on=date(2026, 9, 1),
                     ends_on=date(2026, 12, 21))
    exam = Meeting(day=0, start=660, end=770, mode="exam", date="2026-12-21")
    assert meeting_conflict_reason(course, exam, None) == "exam_overlap"
    assert meeting_conflict_reason(course, exam.model_copy(update={"date": "2026-12-28"}), None) is None


def test_exam_coverage_is_exact_and_async_does_not_reserve_time():
    actual = section("STA1002", "월3", campus="international", division="04", revision=1)
    assert len(option_from_section(actual).exams) == 2
    assert not option_from_section({**actual, "campus": "sinchon"}).exams
    partial = option_from_section(section("ECO3101", "월2", division="03", revision=1))
    assert all(exam["end"] is None for exam in partial.exams)
    assert "exam_time_unverified" in partial.warnings
    async_row = section("ECO1101", "월3", delivery="동영상")
    live_row = section("ECO1103", "월3", delivery="실시간")
    assert option_from_section(async_row).section.meetings == ()
    assert context(async_row, live_row, allow_live=False).excluded[live_row["id"]] == ["live_excluded"]
    assert context(actual, async_row, allow_unknown_exams=False).excluded[async_row["id"]] == ["exam_time_unverified"]


def test_hard_academic_limits_and_scoped_prerequisite():
    older = {"id": "older", "term": "2025-2", "course_code": "ECO1103", "status": "completed",
             "grade": "P", "credits": "3"}
    late = {**older, "term": "2026-2"}
    with_prereq = section("ECO2102", "월3", division="03", revision=1) | {"registration_rules": [MICRO_PREREQUISITE]}
    plain = section("ECO2102", "월3", division="02")
    duplicate = section("ECO1103", "화3")
    ctx = context(with_prereq, plain, duplicate, student=profile(late), maximum="30")
    assert ctx.term_cap["maximum"] == Decimal(18)
    assert "prerequisite_missing" in ctx.excluded[with_prereq["id"]]
    assert not ctx.excluded[plain["id"]]
    ctx = context(with_prereq, duplicate, student=profile(older), retake={"ECO1103"}, maximum="9")
    assert not ctx.excluded[with_prereq["id"]]
    assert ctx.excluded[duplicate["id"]] == ["retake_unverified"]
    eligible_grade = {**older, "grade": "F", "status": "failed", "attempt_no": 1}
    test = context(duplicate, student=profile(eligible_grade), retake={"ECO1103"})
    assert not test.excluded[duplicate["id"]]
    earned = validate_timetable(test, [duplicate["id"]])
    assert earned["expected_earned_if_passed"] == Decimal(3)


def test_conditions_preferences_revision_and_independent_explanations():
    first = section("ECO1101", "월1/월4")
    better = section("ECO1101", "화1/화2", division="02", instructor="Preferred")
    excluded = section("ECO1101", "수1", division="03", instructor="Excluded")
    cancelled = section("ECO2102", "화7", state="cancelled")
    valid = section("ECO1103", "목2")
    ctx = context(first, better, excluded, cancelled, valid, required={"ECO1101"},
                  free_days={3}, excluded_instructors={"Excluded"}, preferred_instructors={"Preferred"},
                  preferred_free_days={0}, unavailable=[{"day": 0, "start": 720, "end": 770}],
                  target=6, maximum=6, previous_sections={first["id"]})
    result = generate_timetable(ctx)
    assert result["selected_ids"] == [better["id"]]
    assert result["preferences"]["target_delta"] == -3 and result["preferences"]["preferred_free_days_met"] == [0]
    assert result["revision"] == {"added": [better["id"]], "removed": [first["id"]]}
    assert "unavailable_time" in ctx.excluded[first["id"]]
    assert "cancelled" in ctx.excluded[cancelled["id"]]
    assert "blocked_day" in ctx.excluded[valid["id"]]
    assert "instructor_excluded" in ctx.excluded[excluded["id"]]
    assert result["sections"][0]["review_score"] is None
    assert result["registration_success"] is None
    assert result["academic_contributions"][0]["course"] == "ECO1101"


def test_distinct_modes_and_fixed_section_reoptimization():
    first = section("ECO1101", "월1")
    second = section("ECO1103", "월2")
    third = section("ECO1103", "화3", division="02")
    fourth = section("ECO1103", "월7", division="03")
    ctx = context(first, second, third, fourth, fixed_sections={first["id"]},
                  required={"ECO1101", "ECO1103"}, target=6, maximum=6)
    result = generate_timetable(ctx)
    alternatives = result["alternatives"]
    assert len({frozenset(row["selected_ids"]) for row in alternatives}) == 3
    assert all(first["id"] in row["selected_ids"] and not row["violations"] for row in alternatives)
    assert alternatives[1]["metrics"]["attendance_days"] == 1
    assert validate_timetable(ctx, [first["id"], second["id"]])["metrics"]["idle_minutes"] == 10


def test_roadmap_and_future_catalogue_missing_without_fake_sections():
    first = section("ECO1101", "월1")
    sibling = section("ECO1101", "화1", division="02")
    road = {"id": "fixture", "settings": {"route": "regular_single"},
            "plan": {"unassigned": [{"requirement_id": "liberal"}], "terms": [
                {"term": "2026-2", "maximum": "6", "desired": "3",
                 "courses": [{"code": "ECO1101", "section_ids": [first["id"]]}]},
                {"term": "2027-1", "maximum": "15", "desired": "15", "courses": [{"code": "ECO1101", "section_ids": []}]},
            ]}}
    now = context(first, sibling, roadmap=road)
    result = generate_timetable(now)
    assert result["selected_ids"] == [first["id"]] and now.excluded[sibling["id"]] == ["roadmap_section_scope"]
    assert now.required == {"ECO1101"}
    future = generate_timetable(context(roadmap=road, term="2027-1"))
    assert future["status"] == "AWAITING_OFFICIAL_CATALOGUE" and future["solver_status"] == "NOT_RUN"
    missing = generate_timetable(context(required={"LIB2999"}))
    assert missing["status"] == "PARTIAL_TIMETABLE" and missing["missing_required"][0]["code"] == "LIB2999"


def test_limits_and_signature_staleness():
    with pytest.raises(ValidationError):
        PersonalTimetableRequest(term="2026-2", required={f"ECO{row:04}" for row in range(25)})
    with pytest.raises(ValidationError):
        PersonalTimetableRequest(term="2026-2", lunch_required=True)
    first = section("ECO1101", "월1")
    ctx = context(first)
    same = context({**first, "instructors": "Changed"})
    assert mark_stale(ctx.signature, same)["revalidation_reasons"] == ["official_offerings_changed"]
    changed = replace(same, signature={**same.signature, "roadmap_version": "different"})
    assert len(mark_stale(ctx.signature, changed)["revalidation_reasons"]) == 2
    key = UUID(first["id"])
    assert signature(key, ctx, ctx.settings) == signature(key, ctx, PersonalTimetableRequest(term="2026-2"))


def test_solver_status_is_bounded_and_infeasible_hard_options_are_explained(monkeypatch):
    model = cp_model.CpModel()
    var = model.new_bool_var("choice")
    assert bounded_lex(cp_model, model, {"choice": var}, [var], perf_counter() - 1) == (None, ["UNKNOWN"])
    first, second = section("ECO1101", "월1"), section("ECO1103", "월1")
    ctx = context(first, second, fixed_sections={first["id"], second["id"]})
    result = generate_timetable(ctx)
    assert result["status"] == "INFEASIBLE" and result["solver_status"] == "INFEASIBLE"
    assert result["blocking_pairs"][0]["code"] == "class_overlap"

    class Incumbent:
        def status_name(self, _): return "FEASIBLE"
        def boolean_value(self, _): return True

    monkeypatch.setattr("apps.api.timetable_optimizer.solver_options", lambda *_, **__: (Incumbent(), cp_model.FEASIBLE))
    assert bounded_lex(cp_model, model, {"choice": var}, [var], perf_counter() + 1) == (["choice"], ["FEASIBLE"])
