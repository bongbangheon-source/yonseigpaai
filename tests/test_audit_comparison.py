import pytest

from apps.api.a13_adopted import adopted_audit
from apps.api.audit_comparison import (
    PortalReference,
    PortalSummaryRow,
    compare_portal,
    compare_printout,
)
from apps.api.graduation_engine import CourseFact, audit
from apps.api.graduation_rules import candidate


def audit_fixture():
    values = {"course_code": "SYN1001", "term": "2026-2", "credits": "0.50", "grade": "P",
              "category": "전공선택", "id": "certified-synthetic", "status": "completed"}
    confirmed = CourseFact(**values)
    projected = CourseFact(**{**values, "id": "active-synthetic", "course_code": "SYN1002",
                              "status": "in_progress", "grade": None, "credits": "2.5"})
    return audit(candidate(2026), [confirmed, projected], cohort=2026)


def test_printout_uses_independent_values_and_marks_snapshot_and_scope_gaps():
    report = adopted_audit([], cohort=2025, major_type="single")
    reference = [
        PortalSummaryRow(area="total", source_row=18, required="126", confirmed="1", in_progress="3"),
        PortalSummaryRow(area="english_certificate", source_row=11, required_condition=False),
        PortalSummaryRow(area="writing", source_row=3, confirmed="0"),
    ]
    rows = {row["area"]: row["fields"] for row in compare_printout(report, reference, has_pending=False)["rows"]}
    assert rows["total"]["required"]["state"] == "MATCH"
    assert rows["total"]["confirmed"]["state"] == "MISMATCH"
    assert rows["total"]["confirmed"]["engine"] == "0"
    assert rows["total"]["in_progress"]["reason"] == "missing_pending_history"
    assert rows["english_certificate"]["confirmed_condition"]["state"] == "NOT_APPLICABLE"
    assert rows["writing"]["confirmed"]["state"] == "UNVERIFIED"
    different_days = compare_printout(report, reference, has_pending=True,
                                      generation_relation="different_print_days")["rows"][0]["fields"]
    assert different_days["required"]["state"] == "MATCH"
    assert different_days["confirmed"]["cause_group"] == "F"


def test_distinguishes_forecast_delta_shortage_and_confirmed_values():
    reference = PortalReference(kind="synthetic", rows=[
        {"requirement_id": "total", "metric": "confirmed", "value": "0.5"},
        {"requirement_id": "total", "metric": "projected_increment", "value": "2.50"},
        {"requirement_id": "total", "metric": "shortage", "value": "126", "reviewed_cause": "parser"},
        {"requirement_id": "english", "metric": "confirmed", "value": "0"},
        {"requirement_id": "not-in-pack", "metric": "confirmed", "value": None},
    ])
    result = compare_portal(audit_fixture(), reference)
    assert [row["status"] for row in result["rows"]] == ["match", "match", "difference", "unresolved", "unresolved"]
    assert result["rows"][2]["delta"] == "-0.50"
    assert result["rows"][2]["cause"] == "parser"
    assert result["rows"][2]["source_locator"] is not None
    assert result["unresolved"] == 2
    assert result["officially_verified"] is False


def test_missing_rule_or_portal_value_and_duplicate_reference_remain_explicit():
    item = {"requirement_id": "total", "metric": "confirmed", "value": None}
    reference = PortalReference(kind="portal_transcribed", rows=[item])
    empty = {"assessment": None, "rule_version": None}
    assert compare_portal(empty, reference)["rows"][0]["status"] == "unresolved"
    with pytest.raises(ValueError, match="duplicate_portal_reference"):
        compare_portal(empty, PortalReference(kind="synthetic", rows=[item, item]))


def test_portal_comparison_reports_the_adopted_minor_threshold():
    report = adopted_audit([], cohort=2025, major_type="minor")
    reference = PortalReference(kind="synthetic", rows=[
        {"requirement_id": "major", "metric": "shortage", "value": "21"},
    ])
    result = compare_portal(report, reference)
    assert result["officially_verified"] is False
    assert [(row["status"], row["evidence_status"], row["rule_review_required"]) for row in result["rows"]] == [
        ("match", "ADOPTED", False),
    ]


def test_portal_comparison_preserves_provisional_and_conflicting_evidence():
    report = audit_fixture()
    total = {**next(row for row in report["assessment"]["children"] if row["id"] == "total"),
             "evidence_status": "PROVISIONAL"}
    conflict = {**total, "id": "conflict", "status": "unknown", "evidence_status": "CONFLICT"}
    report["assessment"]["children"] = [total, conflict]
    reference = PortalReference(kind="synthetic", rows=[
        {"requirement_id": "total", "metric": "confirmed", "value": "0.5"},
        {"requirement_id": "conflict", "metric": "confirmed", "value": "0.5"},
    ])
    result = compare_portal(report, reference)
    assert [(row["status"], row["evidence_status"], row["rule_review_required"]) for row in result["rows"]] == [
        ("match", "PROVISIONAL", True), ("unresolved", "CONFLICT", True),
    ]
