"""Authenticated scenario endpoints for local deterministic tools."""

from decimal import Decimal
from itertools import count
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from apps.api.a13_adopted import ROUTE_TYPES, RecognitionScope, Route, adopted_audit
from apps.api.credit_engine import calculate_credits
from apps.api.enrollment import (
    FirstComeChoice,
    MileageChoice,
    MileagePolicy,
    optimize_mileage,
    recommend_first_come,
)
from apps.api.graduation_engine import CourseFact
from apps.api.planning import RoadmapRequest, TimetableRequest, roadmap, timetable
from apps.api.recommendation import CourseSignals, rank_courses
from apps.api.student_routes import Bearer, Store, response
from apps.api.student_store import StoreError
from apps.api.yonsei_enrollment_policy import freshman_workflow

router = APIRouter(prefix="/v1")


class RecommendationScenario(BaseModel):
    courses: list[CourseSignals] = Field(max_length=30)
    reference_term: str = Field(max_length=7)
    weights: dict[str, float] | None = None
    forbid_teamwork: bool = False


class MileageScenario(BaseModel):
    choices: list[MileageChoice] = Field(max_length=100)
    policy: MileagePolicy
    scenario: Literal["safe", "balanced", "challenge"] = "balanced"


class FirstComeScenario(BaseModel):
    choices: list[FirstComeChoice] = Field(max_length=100)
    year: int = Field(ge=1, le=6)
    term: str = Field(max_length=7)
    stage: str = Field(max_length=40)


class RoadmapAcademicAudit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cohort: int = Field(ge=1900, le=2100)
    academic_route: Route
    courses: list[CourseFact] = Field(max_length=2000)
    recognition: RecognitionScope | None = None


class AuditedRoadmapRequest(RoadmapRequest):
    academic_audit: RoadmapAcademicAudit | None = None


def roadmap_with_academic_review(request):
    scope = request.academic_audit
    if scope is None:
        return roadmap(request)
    history = [course for course in scope.courses if course.status not in {"registered", "in_progress"}]
    credit_report = calculate_credits(history, scope.cohort)
    earned = {item["course_code"] for item in credit_report["entries"] if Decimal(item["earned"]) > 0}
    result = roadmap(request.model_copy(update={"completed": request.completed | earned}))
    if "selections" not in result:
        return result

    selected = set(result["selections"])
    used_ids = {row.id for row in history}
    available_ids = (f"roadmap.{index}" for index in count())
    assumed_passes = [
        CourseFact(id=next(candidate for candidate in available_ids if candidate not in used_ids),
                   course_code=course.code, term=course.term, credits=course.credits,
                   grade="P", status="completed", category=course.category, area=course.area, level=course.level)
        for course in request.courses if course.id in selected
    ]
    audit = adopted_audit(history + assumed_passes, cohort=scope.cohort, major_type=ROUTE_TYPES[scope.academic_route],
                          route=scope.academic_route, recognition=scope.recognition)
    requirements = []
    pending = [audit["assessment"]] if audit["assessment"] else []
    while pending:
        node = pending.pop()
        if node["status"] == "met":
            continue
        if node["kind"] == "all":
            pending.extend(node["children"])
        else:
            requirements.append(node)
    status = {"met": "meets_if_passed", "unmet": "requirements_remaining", "unknown": "review_required",
              "unsupported": "unsupported"}[audit["status"]]
    return {**result, "academic_review": {
        "status": status, "academic_route": scope.academic_route, "rule_version": audit["rule_version"],
        "review_requirements": sorted(node["id"] for node in requirements if node["status"] == "unknown"),
        "remaining_requirements": sorted(node["id"] for node in requirements if node["status"] == "unmet"),
        "warnings": audit.get("warnings", []),
    }}


def scenario_result(store, bearer, calculate):
    store.request("GET", "/auth/v1/user", bearer=bearer)
    try:
        return response({"source_mode": "user_scenario", "result": calculate()})
    except ModuleNotFoundError as exc:
        if exc.name == "ortools":
            raise StoreError(503, "planning_dependency_unavailable") from exc
        raise
    except ValueError as exc:
        raise StoreError(422, "invalid_scenario") from exc


@router.post("/recommendations/scenario")
def recommendations(payload: RecommendationScenario, bearer: Bearer, store: Store):
    return scenario_result(store, bearer, lambda: rank_courses(payload.courses, payload.reference_term,
                           weights=payload.weights, forbid_teamwork=payload.forbid_teamwork))


@router.post("/roadmaps/optimize")
def optimize_roadmap(payload: AuditedRoadmapRequest, bearer: Bearer, store: Store):
    return scenario_result(store, bearer, lambda: roadmap_with_academic_review(payload))


@router.post("/timetables/optimize")
def optimize_timetable(payload: TimetableRequest, bearer: Bearer, store: Store):
    return scenario_result(store, bearer, lambda: timetable(payload))


@router.post("/enrollment/mileage")
def mileage(payload: MileageScenario, bearer: Bearer, store: Store):
    return scenario_result(store, bearer, lambda: optimize_mileage(payload.choices, payload.policy,
                                                                    scenario=payload.scenario))


@router.post("/enrollment/first-come")
def first_come(payload: FirstComeScenario, bearer: Bearer, store: Store):
    return scenario_result(store, bearer, lambda: recommend_first_come(
        payload.choices, year=payload.year, term=payload.term, stage=payload.stage,
        workflow=freshman_workflow(payload.term, payload.year),
    ))
