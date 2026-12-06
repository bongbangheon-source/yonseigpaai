"""Credit calculations and conservative graduation requirement previews."""

from decimal import ROUND_CEILING, Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from apps.api.a13_adopted import ALIASES, RecognitionScope, Route, adopted_audit
from apps.api.academic_context import (
    apply_curriculum,
    credit_for,
    equivalences,
    load_curriculum,
    load_equivalences,
)
from apps.api.audit_comparison import (
    PortalReference,
    PortalSummaryRow,
    compare_portal,
    compare_printout,
)
from apps.api.credit_engine import POINTS, Attempt, calculate_credits
from apps.api.graduation_engine import CourseFact, audit
from apps.api.student_routes import Bearer, Store, response, snapshot_data
from apps.api.student_store import StoreError

router = APIRouter(prefix="/v1")


class CreditInput(BaseModel):
    cohort: int = Field(ge=1900, le=2100)
    attempts: list[Attempt] = Field(max_length=2000)


class CreditGoal(BaseModel):
    profile_id: UUID
    target_gpa: Decimal = Field(ge=0, le=max(POINTS.values()))
    additional_credits: Decimal = Field(gt=0, le=40)


class AuditInput(BaseModel):
    cohort: int = Field(ge=1900, le=2100)
    major_type: Literal["single", "double", "transfer", "minor", "other"]
    scope: Literal["yonsei_seoul_economics_general"] | None = None
    academic_route: Route | None = None
    recognition: RecognitionScope | None = None
    courses: list[CourseFact] = Field(max_length=2000)
    certificates: dict[Literal["english", "rc"], bool | None] = Field(default_factory=dict)
    portal_reference: PortalReference | None = None
    portal_summary: list[PortalSummaryRow] | None = Field(default=None, min_length=1, max_length=100)
    include_in_progress: bool = True
    include_trace: bool = False


@router.post("/credits/calculate")
def credit(payload: CreditInput, _bearer: Bearer, store: Store):
    store.request("GET", "/auth/v1/user", bearer=_bearer)
    try:
        relations = load_equivalences(store, _bearer, (row.course_code for row in payload.attempts))
        return response(calculate_credits(payload.attempts, payload.cohort,
                                          equivalences=equivalences({"equivalences": relations})))
    except ValueError as exc:
        raise StoreError(422, "duplicate_attempt_id") from exc


@router.post("/credits/goal")
def credit_goal(payload: CreditGoal, bearer: Bearer, store: Store):
    snapshot = snapshot_data(payload.profile_id, bearer, store)
    return response(goal_for_snapshot(snapshot, payload.target_gpa, payload.additional_credits))


def goal_for_snapshot(snapshot, target, additional):
    if snapshot["incomplete_records"]:
        return {"status": "UNVERIFIED_RECORDS", "required_average": None}
    credits = credit_for(snapshot)
    if set(credits["warnings"]) - {"unknown_predicted_grade", "retake_projection_unverified"}:
        return {"status": "UNVERIFIED_RECORDS", "required_average": None}
    weight, points = Decimal(credits["gpa_credits"]), Decimal(credits["gpa_points"])
    total_weight = weight + additional
    required = max(Decimal(0), (target * total_weight - points) / additional)
    return {"status": "UNREACHABLE" if required > max(POINTS.values()) else "CONDITIONAL",
            "required_average": str(required.quantize(Decimal("0.01"), rounding=ROUND_CEILING)),
            "current_gpa": credits["gpa"], "additional_credits": str(additional), "target_gpa": str(target)}


@router.post("/graduation/audit")
def graduation(payload: AuditInput, _bearer: Bearer, store: Store):
    store.request("GET", "/auth/v1/user", bearer=_bearer)
    courses = payload.courses if payload.include_in_progress else [
        row for row in payload.courses if row.status not in {"registered", "in_progress"}
    ]
    try:
        if payload.scope == "yonsei_seoul_economics_general":
            courses = apply_curriculum(courses, load_curriculum(store, _bearer, (row.course_code for row in courses)))
        fields = {"cohort": payload.cohort, "major_type": payload.major_type,
                  "certificates": payload.certificates, "include_trace": payload.include_trace}
        relations = load_equivalences(store, _bearer, (row.course_code for row in courses))
        result = (adopted_audit(courses, route=payload.academic_route, recognition=payload.recognition,
                                equivalences=equivalences({"equivalences": relations}), **fields)
                  if payload.scope == "yonsei_seoul_economics_general" else audit(None, courses, **fields))
    except ValueError as exc:
        raise StoreError(422, "duplicate_attempt_id") from exc
    if payload.portal_reference:
        try:
            result["comparison"] = compare_portal(result, payload.portal_reference)
        except ValueError as exc:
            raise StoreError(422, "duplicate_portal_reference") from exc
    if payload.portal_summary:
        area_courses = [row for row in courses
                        if ALIASES.get(row.category, row.category) in {"교양", "대학교양", "필수교양", "학필", "학선"}]
        result["printout_comparison"] = compare_printout(
            result, payload.portal_summary,
            has_pending=any(row.status in {"registered", "in_progress"} for row in courses),
            has_area_data=bool(area_courses) and all(row.area for row in area_courses),
            has_common_labels={row.category for row in courses} >= {"글쓰기", "기독교의이해"},
        )
    return response(result)
