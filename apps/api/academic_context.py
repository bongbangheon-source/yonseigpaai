"""Shared official inputs used by owned academic calculations."""

from decimal import Decimal

from apps.api.a13_adopted import MAJOR_CATEGORIES
from apps.api.credit_engine import (
    FINAL,
    POINTS,
    Attempt,
    CourseEquivalence,
    calculate_credits,
    grade_key,
    period,
)


def load_equivalences(store, bearer, codes):
    codes = sorted(set(codes))
    if not codes:
        return []
    rows = store.request("POST", "/rest/v1/rpc/yonsei_course_equivalences", bearer=bearer, data={"course_codes": codes})
    return [CourseEquivalence.model_validate(row).model_dump(mode="json") for row in rows]


def equivalences(profile):
    return tuple(CourseEquivalence.model_validate(row) for row in profile.get("equivalences", ()))


def credit_for(profile, attempts=None):
    if attempts is None:
        attempts = [Attempt.model_validate({key: value for key, value in row.items() if key in Attempt.model_fields})
                    for row in profile["courses"]]
    return calculate_credits(attempts, profile["cohort"], equivalences=equivalences(profile))


def major_gpa(courses, credit_entries, credit_trace):
    entries = {row["id"]: row for row in credit_entries}
    major_ids = {row["id"] for row in credit_trace if row.get("normalized_category") in MAJOR_CATEGORIES}
    weight, points = Decimal(0), Decimal(0)
    for course in courses:
        entry = entries.get(course["id"])
        if course["id"] not in major_ids or course.get("exclude_gpa") or not entry:
            continue
        grade = grade_key(entry["raw_grade"])
        if entry["decision"] in FINAL - {"recognized"} and grade in POINTS:
            credits = Decimal(course["credits"])
            weight += credits
            points += credits * POINTS[grade]
    return {"gpa": str(points / weight) if weight else None, "gpa_credits": str(weight),
            "scope": "a13_independent_major_classification"}


def official_predecessors(code, term, relations):
    return {row.original for row in relations if row.replacement == code and row.status == "VERIFIED" and row.retake
            and period(row.from_term) <= period(term)
            and (row.through_term is None or period(term) <= period(row.through_term))}



def progression_for(profile, term, latest):
    academic = profile.get("academic_profile") or {}
    scope = (academic.get("registration_facts") or {}).get("term")
    if scope == term or scope is None and term == latest:
        return academic.get("progression_year")
    return None



def load_curriculum(store, bearer, codes):
    codes = sorted(set(codes))
    if not codes:
        return []
    # Small independent code batches avoid a hosted REST row limit silently truncating evidence.
    rows = []
    for start in range(0, len(codes), 200):
        rows.extend(store.request("POST", "/rest/v1/rpc/yonsei_curriculum_for_codes", bearer=bearer,
                                 data={"course_codes": codes[start:start + 200]}))
    return rows


def curriculum_matches(official, term, course_name):
    title = "".join((course_name or "").casefold().split())
    if official.get("titles_by_term"):
        return title in official["titles_by_term"].get(term, ())
    return title == official["title"] and (not official.get("terms") or term in official["terms"])


def apply_curriculum(attempts, curriculum):
    by_key = {(row["code"], str(row["year"])): row for row in curriculum}
    result = []
    for attempt in attempts:
        official = by_key.get((attempt.course_code, attempt.term[:4]))
        if (official and curriculum_matches(official, attempt.term, attempt.course_name)
                and attempt.institution != "prior_university"
                and attempt.category in {"학필", "학선", "대교", "교양", "대학교양", "필교", "필수교양"}):
            attempt = attempt.model_copy(update={"category": official["category"], "area": official["area"]})
        result.append(attempt)
    return result
