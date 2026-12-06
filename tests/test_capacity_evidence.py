"""Prove signed gaps and exact-scope version comparisons."""

from apps.api.capacity import (
    physical_gap,
    quota_history,
    room_capacity,
    section_capacity,
)


def observed(total, day, **fields):
    return {"total": total, "observed_at": f"2026-09-{day:02}T00:00:00+00:00",
            "definition": "portal", "stage": "registration", **fields}


def test_quota_history_observational_vs_corrected():
    rows = [observed(100, 1, major=30), observed(120, 2, major=35), observed(110, 3),
            observed(130, 4, correction=True), observed(145, 5, stage="adjustment")]
    history = quota_history(rows + [rows[0]])
    assert history["state"] == "OBSERVED_QUOTA_INCREASE"
    assert {event["type"] for event in history["events"]} == {
        "FIRST_OBSERVATION", "QUOTA_INCREASE", "QUOTA_DECREASE", "MAJOR_QUOTA_CHANGE", "CORRECTION"}
    assert [event["expansion_rate"] for event in history["events"] if event["type"] == "QUOTA_INCREASE"] == [0.2]
    assert quota_history([observed(30, 1), observed(40, 1)])["state"] == "CONFLICTING_HISTORY"
    assert quota_history([observed(30, 1)])["state"] == "INSUFFICIENT_HISTORY"


def test_signed_gap_and_conflict_bounds():
    rows = [{"seats": 80, "kind": "physical_seats"}, {"seats": 104, "kind": "physical_seats"}]
    capacity = room_capacity(rows)
    assert capacity["state"] == "CAPACITY_CONFLICT"
    assert physical_gap(capacity, 70)["gap"] == [10, 34]
    assert physical_gap(capacity, 110)["gap"] == [-30, -6]
    assert physical_gap(room_capacity([{"seats": 0, "kind": "physical_seats"}]), 4)["utilization"] == [None, None]


def test_candidate_rooms_and_cancelled_require_no_headroom_recommendation():
    row = {"course_code": "ECO1101", "term": "2025-2", "campus": "sinchon", "section": "01", "lab": "00",
           "section_id": "sample", "availability": "open", "is_current": True, "observed_at": None,
           "rooms": ["ROOM1"], "room_evidence": [{"room": "ROOM1", "kind": "physical_seats", "seats": 120}],
           "quota_evidence": [observed(100, 1, applicants=116)]}
    result = section_capacity(row)
    assert result["room_match"] == "UNIQUE_CANDIDATE"
    assert result["physical_state"] == "ROOM_UNVERIFIED"
    assert result["conditional_physical_gap"]["gap"] == [20, 20]
    assert result["official_demand"]["ratio"] == 1.16
    assert result["expansion_probability"] is None
    assert section_capacity({**row, "availability": "cancelled"})["state"] == "NOT_ELIGIBLE"
    assert section_capacity({**row, "rooms": ["ROOM1", "ROOM2"]})["conditional_physical_gap"] is None
    verified = section_capacity({**row, "verified_room_assignment": "ROOM1"})
    assert verified["state"] == "EXPANSION_REVIEW_CANDIDATE"
    assert verified["expansion_probability"] is None
