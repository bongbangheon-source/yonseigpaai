"""Check actual official sections and protected student inputs on the loopback database."""

import json
from collections import Counter
from itertools import combinations
from time import perf_counter
from unittest.mock import patch
from uuid import UUID

from apps.api.personal_roadmap import personal_roadmap
from apps.api.personal_timetable import (
    build_context,
    generate_timetable,
    pair_violations,
    validate_timetable,
)
from apps.api.roadmap_inputs import (
    PersonalRoadmapRequest,
    catalogue_input,
    request_document,
)
from apps.api.student_store import StudentStore
from apps.api.timetable_inputs import (
    PersonalTimetableRequest,
    option_from_section,
    term_catalogue,
)
from scripts.local_supabase import DEV_DIR, DEV_ID, app_environment, status
from scripts.verify_personal_roadmap import protected_roadmap_profile

FOCUS = {"ECO1003", "ECO1101", "ECO1103", "ECO1104", "ECO2101", "ECO2102"}


def measure(operation, *args):
    start = perf_counter()
    result = operation(*args)
    return result, round((perf_counter() - start) * 1000, 2)


def key(section):
    return "/".join(section[field] for field in ("term", "campus", "course_code", "section", "lab"))


def choice_result(plan):
    return {"strategy": plan["strategy"], "status": plan["status"], "solver": plan["solver_status"],
            "credits": plan["credits"], "major": plan["major_credits"], "days": plan["metrics"]["attendance_days"],
            "idle": plan["metrics"]["idle_minutes"], "sections": [
                f"{row['course_code']}-{row['section']}-{row['lab']}" for row in plan["sections"]]}


def stable_choices(value):
    return [tuple(item["selected_ids"]) for item in value["alternatives"]]


def verify():
    env = app_environment()
    local = status(DEV_DIR, DEV_ID)
    assert env["STUDENT_SUPABASE_URL"] == local["API_URL"]
    assert env["STUDENT_SUPABASE_PUBLISHABLE_KEY"] == local["PUBLISHABLE_KEY"]
    protected, _, earned, pending, required = protected_roadmap_profile()
    with patch.dict("os.environ", env):
        return verify_catalogue(StudentStore(), protected, earned, pending, required)


def verify_catalogue(store, protected, earned, pending, required):
    catalogue = catalogue_input(store)
    (current, scope), lookup_ms = measure(term_catalogue, store, "2026-2")
    archives = {term: term_catalogue(store, term)[0] for term in scope["observed_terms"] if term != "2026-2"}
    archives["2026-2"] = current
    rows = [row for collection in archives.values() for row in collection]
    (options, options_ms) = measure(lambda: [option_from_section(row) for row in rows])
    closed = [row for row in rows if row["status"] == "cancelled"]
    assert len(catalogue["courses"]) == 75 and len(rows) == 590 and len(closed) == 15
    assert Counter(row["campus"] for row in rows) == {"sinchon": 527, "international": 63}
    assert sum(bool(row["syllabus"]) for row in rows) == 10
    assert all(not row["eligible_for_selection"] for row in closed)
    for code in ("ECO2102", "ECO3131"):
        assert any(row["course_code"] == code and row["eligible_for_selection"] for row in rows)
        assert any(row["course_code"] == code for row in closed)
    restored = [key(option.row) for option in options if any(
        row.get("source") == "reparsed_portal_fragment" for row in option.row["meetings"])]
    assert sorted(restored) == ["2025-1/sinchon/ECO3200/01/00", "2025-1/sinchon/ECO4125/01/00"]
    assert sum(row.section.timing_known for row in options) == 590
    exams = [option for option in options if option.exams]
    assert {key(row.row) for row in exams} == {
        "2026-2/sinchon/ECO3101/03/00", "2026-2/international/STA1002/04/00"}
    assert sum(exam["end"] is not None for row in exams for exam in row.exams) == 2
    insist = PersonalTimetableRequest(term="2026-2", maximum=6, minimum=6, target=6, required={"ECO1101"})
    synthetic = {"cohort": 2025, "major_type": "single", "courses": [], "certifications": [], "incomplete_records": 0}
    ctx, candidate_ms = measure(build_context, synthetic, current, scope, insist)
    actual = [row for row in ctx.options.values() if row.section.course in FOCUS and not ctx.excluded[row.section.id]]
    pairs = [(a, b) for a, b in combinations(actual, 2) if a.section.course != b.section.course]
    conflicting = next((a, b, detail) for a, b in pairs for detail in pair_violations(a, b, insist)
                       if detail["code"] == "class_overlap")
    disjoint = next((a, b) for a, b in pairs if not pair_violations(a, b, insist))
    plan, optimize_ms = measure(generate_timetable, ctx)
    assert plan["alternatives"] and stable_choices(plan) == stable_choices(generate_timetable(ctx))
    first_id = next(item["id"] for item in plan["sections"] if item["course_code"] == "ECO1101")
    replacement = next(row.section.id for row in actual if row.section.course == "ECO1101" and row.section.id != first_id)
    pinned = insist.model_copy(update={"fixed_sections": frozenset({UUID(replacement)}),
                                       "previous_sections": frozenset(map(UUID, plan["selected_ids"]))})
    fixed, rebuild_ms = measure(build_context, synthetic, current, scope, pinned)
    revised, reoptimize_ms = measure(generate_timetable, fixed)
    assert replacement in revised["selected_ids"] and first_id not in revised["selected_ids"]
    independent, validating_ms = measure(validate_timetable, fixed, revised["selected_ids"])
    assert not independent["violations"]
    assert independent["academic_contributions"]
    future = verify_protected_future(store, catalogue, protected, earned, pending, required)
    return {"terms": {term: len(group) for term, group in archives.items()}, "rows": len(rows), "cancelled": len(closed),
            "delivery": dict(Counter(row.row["delivery_state"] for row in options)),
            "lab": dict(Counter(row["lab"] for row in rows)), "restored": restored,
            "focus": {code: sum(row["course_code"] == code for row in rows) for code in sorted(FOCUS)},
            "exam_sections": [key(option.row) for option in exams], "conflict": [key(item.row) for item in conflicting[:2]],
            "conflict_evidence": conflicting[2]["intervals"], "nonconflict": [key(item.row) for item in disjoint],
            "alternatives": [choice_result(item) for item in plan["alternatives"]],
            "revision": [key(ctx.options[first_id].row), key(ctx.options[replacement].row)],
            "protected_future": future, "performance": {
                "term_query_ms": lookup_ms, "all_sections_normalize_ms": options_ms, "build_candidates_ms": candidate_ms,
                "optimize_ms": optimize_ms, "rebuild_candidates_ms": rebuild_ms, "reoptimize_ms": reoptimize_ms,
                "independent_ms": validating_ms, **plan["performance"]}}


def verify_protected_future(store, catalogue, profile, earned, pending, required):
    terms = ("2027-1", "2027-2", "2028-1", "2028-2", "2029-1")
    settings = PersonalRoadmapRequest(target_term=terms[-1], route="regular_single", portal_pending_total=pending,
                                      terms=[{"term": term, "cap": 18, "desired": 15} for term in terms])
    roadmap = personal_roadmap(profile, catalogue, settings)
    assert roadmap["totals"]["confirmed"] == earned and roadmap["totals"]["identified_pending_credits"] == 0
    plan = next(item for item in roadmap["alternatives"] if item["status"] == "PARTIAL_PLAN")
    source = json.loads(json.dumps({"id": plan["id"], "plan": {"terms": plan["terms"]},
                                   "settings": request_document(settings)}, default=str))
    for term in terms:
        rows, scope = term_catalogue(store, term)
        request = PersonalTimetableRequest(term=term, unidentified_pending_credits=pending)
        result = generate_timetable(build_context(profile, rows, scope, request, source))
        assert result["status"] == "AWAITING_OFFICIAL_CATALOGUE"
        assert not result["selected_ids"] and not result["alternatives"] and result["solver_status"] == "NOT_RUN"
    return {"academic_rows": len(profile["courses"]), "completed": earned, "reported_pending": pending,
            "identified_pending": 0, "graduation_total": required, "awaiting_terms": len(terms)}


if __name__ == "__main__":
    try:
        print(json.dumps(verify(), default=str, ensure_ascii=True))
    except (AssertionError, KeyError, OSError, RuntimeError, ValueError) as error:
        raise SystemExit(f"Protected timetable verification failed ({type(error).__name__}).") from None
