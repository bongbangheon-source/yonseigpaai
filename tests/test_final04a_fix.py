"""Verify FIX behavior separately from the frozen official 810-case contract."""

from datetime import UTC, datetime
from itertools import product

import pytest

from apps.api.registration_policy import priority_plan, registration_window
from apps.api.section_eligibility import (
    retake_status,
    section_eligibility,
    student_registration_facts,
)

EVIDENCE = {"id": "synthetic", "locator": "independent synthetic rules"}
DIMENSIONS = ("year", "major", "other", "prerequisites")


def requirement(key, condition, phase=None, strength="required"):
    return {"key": key, "dimension": key, "state": "verified", "strength": strength, "covers": True,
            "condition": condition, "phase": phase, "source": EVIDENCE}


CASES = [
    (phase, year, major, completed, retake)
    for phase, year, major, completed, retake in product(
        (None, "general_mileage", "econ_priority"), (1, 3, 4, None),
        ("ECON", "OTHER", None), ("original", "equivalent", "pending", "missing"),
        (True, False, None)
    )
]


@pytest.mark.parametrize("phase,year,major,completion,retake", CASES)
def test_registration_decisions_against_independent_truth_table(phase, year, major, completion, retake):
    limits = [
        requirement("year", True),
        requirement("major", True),
        requirement("other", True),
        requirement("prerequisites", {"any": [
            {"fact": "completed", "has": "ECO1103"}, {"fact": "completed", "has": "ECO1105"}]}),
    ]
    limits += [requirement(key, value, "general_mileage") | {"key": f"general-{key}"}
               for key, value in (("year", {"fact": "year", "gte": 2}), ("major", True), ("other", True),
                                  ("prerequisites", True))]
    limits += [requirement(key, value, "econ_priority") | {"key": f"priority-{key}"}
               for key, value in (("year", {"fact": "year", "in": [3,4]}),
                                  ("major", {"fact": "primary_major", "eq": "ECON"}),
                                  ("other", {"fact": "is_retake", "eq": False}), ("prerequisites", True))]
    completed = {"ECO1103"} if completion == "original" else {"ECO1105"} if completion == "equivalent" else set()
    expected = "ELIGIBLE"
    if not completed or phase == "general_mileage" and year == 1 or phase == "econ_priority" and (
        year == 1 or major == "OTHER" or retake is True
    ):
        expected = "INELIGIBLE"
    elif phase is None or year is None or phase == "econ_priority" and (major is None or retake is None):
        expected = "UNKNOWN"
    row = {"term": "2026-2", "campus": "sinchon", "department": "ECON", "course_code": "ECO3106",
           "status": "open", "eligible_for_selection": True, "registration_rules": limits}
    outcome = section_eligibility(row, completed=completed, year=year, phase=phase,
                                  registration_required=True,
                                  facts={"primary_major": major, "is_retake": retake, "in_progress": {"ECO1103"}})
    assert outcome["status"] == expected
    if expected == "ELIGIBLE":
        assert outcome["phase_eligibility"] == "ELIGIBLE"


def test_retake_requires_a_course_match_or_complete_verified_history():
    row = {"course_code": "ECO1103", "name": "미시경제원론", "credits": "3"}
    attempt = {"course_code": "ECO1103", "course_name": "미시경제원론", "credits": 3, "status": "failed"}
    assert retake_status(row, [attempt]) is True
    assert retake_status(row, [attempt | {"course_name": None}], complete=True) is None
    assert retake_status(row, [attempt | {"status": "withdrawn"}], complete=True) is False
    assert retake_status(row, []) is None
    assert retake_status(row, [], complete=True) is False


def test_student_status_is_never_carried_into_another_term():
    profile = {"cohort": 2022, "academic_profile": {"registration_facts": {
        "term": "2026-2", "over_term": True, "return_approved": True, "return_status": "returning"}}}
    assert student_registration_facts(profile, "2026-2")["over_term"] is True
    assert student_registration_facts(profile, "2027-1")["over_term"] is None


def test_priority_window_and_credit_charge_are_separate():
    row = {"term": "2026-2", "campus": "sinchon", "department": "ECON"}
    at = datetime(2026, 7, 30, 1, tzinfo=UTC)
    assert registration_window(row, "econ_priority", at, 4, {}) == "OPEN"
    assert registration_window(row, "econ_priority", at, 3, {}) == "BEFORE"
    assert registration_window(row, "econ_priority", at.replace(hour=6), 4, {}) == "CLOSED"
    assert priority_plan(["ECO3110"], {}, 72)["remaining_budget"] == 72
    assert priority_plan(["ECO3110"], {"ECO3110": 3}, 72)["remaining_budget"] == 60
    with pytest.raises(ValueError, match="invalid_priority_plan"):
        priority_plan([f"ECO310{i}" for i in range(6)], {}, 72)
