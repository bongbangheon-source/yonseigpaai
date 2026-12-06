"""Authenticated mileage preview, independent validation, recovery and saved plans."""

from collections import Counter
from decimal import Decimal
from time import perf_counter
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from apps.api.freshman_routes import reconcile_held_load
from apps.api.mileage_joint import (
    USAGE_POLICY,
    VERSION,
    fixed_selection_maximum,
    selection_usage_bounds,
    usage_fields,
)
from apps.api.mileage_policy_analysis import COMPETITION_VERSION, RECENCY_VERSION
from apps.api.mileage_robust import RISK_VERSION, ROBUST
from apps.api.mileage_routes import mileage_batch
from apps.api.mileage_strategy import (
    eligibility_policy,
    joint_problem,
    legacy_preview,
    preview,
    section_rules,
    validate_selection,
)
from apps.api.personal_roadmap_routes import encoded, owner_profile
from apps.api.personal_timetable import build_context, generate_timetable
from apps.api.personal_timetable_routes import load_roadmap, signature
from apps.api.registration_policy import priority_plan
from apps.api.review_catalog import EvidenceIndex, load_evidence, stored_weights
from apps.api.roadmap_inputs import digest
from apps.api.student_routes import Bearer, Store, response
from apps.api.student_store import StoreError
from apps.api.timetable_inputs import PersonalTimetableRequest, term_catalogue

router = APIRouter(prefix="/v1/student/profiles/{profile_id}/mileage-strategy")
SAVED = "/rest/v1/student_mileage_strategies"
Bid = Annotated[int, Field(strict=True, ge=1, le=36)]
Bids = Annotated[dict[UUID, Bid], Field(max_length=24)]
InputVersion = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Strategy = Literal["balanced", "required", "competition", "credits", "preference", "robust", "M8", "M9", "M10", "M11", "M12"]
Priority = Literal["free_days", "hours", "attendance", "instructors", "courses", "gaps"]


class MileageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    settings: PersonalTimetableRequest
    progression_year: int = Field(default=0, ge=0, le=6)
    college: Literal["commerce_economics"] | None = None
    entry: Literal["regular", "returning", "transfer", "priority", "unknown"] = "unknown"
    stage: Literal["regular", "adjustment", "other"] = "regular"
    strategy: Strategy = "balanced"
    available_budget: int | None = Field(default=None, ge=0, le=72, strict=True)
    locks: Bids = Field(default_factory=dict)
    floors: Bids = Field(default_factory=dict)
    pinned_sections: frozenset[UUID] = Field(default_factory=frozenset, max_length=24)
    constraint_priorities: tuple[Priority, ...] = Field(default=(), max_length=6)
    compare_legacy: bool = False
    compare_relaxed_friday: bool = False

    @model_validator(mode="after")
    def fixed_limits(self):
        bids = self.locks.keys() | self.floors.keys()
        if (len(bids | self.settings.fixed_sections | self.pinned_sections) > 24
                or bids & self.settings.fixed_sections
                or (bids | self.pinned_sections) & self.settings.excluded_sections):
            raise ValueError("conflicting_fixed_sections")
        if len(self.constraint_priorities) != len(set(self.constraint_priorities)):
            raise ValueError("duplicate_constraint_priority")
        return self


class PrioritySelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    settings: PersonalTimetableRequest
    requested_sections: Annotated[list[UUID], Field(max_length=5)]
    awarded_sections: Annotated[frozenset[UUID], Field(max_length=5)] = frozenset()
    available_budget: Annotated[int, Field(ge=0, le=72, strict=True)]


@router.post("/priority-summary")
def priority_summary(profile_id: UUID, payload: PrioritySelection, bearer: Bearer, store: Store):
    profile = owner_profile(profile_id, bearer, store, registration=True)
    if payload.settings.term != "2026-2":
        return response({"status": "POLICY_UNVERIFIED"})
    rows, scope = term_catalogue(store, payload.settings.term)
    ctx = build_context(profile, rows, scope, payload.settings, phase="econ_priority")
    requested = list(map(str, payload.requested_sections))
    awarded = set(map(str, payload.awarded_sections))
    if awarded - set(requested) or any(key not in ctx.options for key in requested):
        raise StoreError(422, "invalid_priority_sections")
    for key in awarded:
        if ctx.options[key].row["status"] != "open":
            raise StoreError(422, "invalid_priority_award")
    try:
        result = priority_plan([ctx.options[key].section.course for key in requested],
                               {ctx.options[key].section.course: int(ctx.options[key].section.credits)
                                for key in awarded}, payload.available_budget)
    except ValueError as error:
        raise StoreError(422, str(error)) from error
    return response(encoded({**result, "candidate_eligibility": {key: ctx.eligibility[key] for key in requested},
                             "held_sections": sorted(awarded), "allocation_basis": "owner_confirmed_awards"}))


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request: MileageRequest
    allocations: Bids


class SaveSelection(Selection):
    confirmation: Literal[True]
    input_version: InputVersion


class Recovery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request: MileageRequest
    successful_sections: frozenset[UUID] = Field(default_factory=frozenset, max_length=24)
    failed_sections: frozenset[UUID] = Field(default_factory=frozenset, max_length=50)
    closed_sections: frozenset[UUID] = Field(default_factory=frozenset, max_length=50)

    @model_validator(mode="after")
    def has_result(self):
        if not (self.failed_sections or self.closed_sections) or self.failed_sections & self.closed_sections:
            raise ValueError("registration_actions_conflict")
        return self


def prepare_strategy(profile_id, request, bearer, store, *, recovery=False):
    started = perf_counter()
    profile = owner_profile(profile_id, bearer, store, registration=True)
    policy, eligibility = eligibility_policy(profile, request)
    settings = request.settings
    held = set(map(str, settings.fixed_sections))
    locks = {str(key): value for key, value in request.locks.items()}
    floors = {str(key): value for key, value in request.floors.items()}
    if max(settings.minimum, settings.target or 0, settings.maximum or 0) > 18:
        raise StoreError(422, "official_regular_credit_limit")
    settings = settings.model_copy(update={"maximum": settings.maximum if settings.maximum is not None else Decimal(18)})
    rows, scope = term_catalogue(store, settings.term)
    history, states, evidence, ctx = [], {}, {}, None
    if policy and scope["state"] == "observed_partial":
        roadmap = load_roadmap(profile_id, profile, settings, bearer, store)
        profile = reconcile_held_load(profile, rows, settings)
        if not recovery:
            bids = frozenset(request.locks) | frozenset(request.floors) | request.pinned_sections
            settings = settings.model_copy(update={"fixed_sections": settings.fixed_sections | bids})
        reviews = None
        if settings.review_priority:
            if settings.review_weights is None:
                settings = settings.model_copy(update={"review_weights": stored_weights(profile_id, bearer, store)})
            reviews = EvidenceIndex(load_evidence(store, settings.term))
        ctx = build_context(profile, rows, scope, settings, roadmap, reviews=reviews,
                            phase="registration_change" if recovery else "general_mileage")
        if not recovery:
            codes = sorted({row["course_code"] for row in rows if row["status"] == "open"})
            for offset in range(0, len(codes), 80):
                history.extend(mileage_batch(store, codes[offset:offset + 80]))
        ctx, states, evidence = section_rules(ctx, history, eligibility["progression_year"], held, mileage=not recovery)
        policy = policy.model_copy(update={"maximum_credits": int(ctx.term_cap["effective"] * 100)})
    version = digest(encoded({
        "algorithm": VERSION, "inputs": signature(profile_id, ctx, ctx.settings) if ctx else None,
        "eligibility": eligibility, "scope": scope, "budget": policy.budget if policy else None,
        "strategy": request.strategy, "held": sorted(held), "locks": locks, "floors": floors, "history": history,
        "priorities": request.constraint_priorities,
        **({"risk_version": RISK_VERSION} if request.strategy in ROBUST else {}), "competition": COMPETITION_VERSION, "recency": RECENCY_VERSION,
    }))
    base = {"target_term": settings.term, "term": scope, "mode": "BASIC", "algorithm_version": VERSION,
            "registration_type": "adjustment_advisory" if recovery else "regular_mileage",
            "strategy_type": request.strategy, "input_version": version, "eligibility": eligibility,
            "mileage_budget": policy.budget if policy and not recovery else None, "sections": states,
            "data_coverage": dict(Counter(row["status"] for row in states.values())),
            "validation_status": "AWAITING_OFFICIAL_CATALOGUE" if scope["state"] == "awaiting_official"
            else "CATALOGUE_UNVERIFIED" if scope["state"] != "observed_partial"
            else eligibility["status"], "allocations": {}, "alternative_strategies": [],
            "predicted_success_probabilities": None, "expected_credits": None, "joint_success_probability": None,
            "mileage_usage_policy": USAGE_POLICY, "optimization_policy_version": VERSION,
            "competition_policy_version": COMPETITION_VERSION,
            "risk_model_version": RISK_VERSION if request.strategy in ROBUST else None, "recency_weight_version": RECENCY_VERSION,
            "constraint_priorities": request.constraint_priorities,
            "timetable_constraint_mode": "user_conditions" if (
                settings.free_days or settings.preferred_free_days or settings.hours or settings.preferred_hours
                or settings.unavailable or settings.campus_only or settings.max_attendance_days
                or settings.minimize_attendance_days or settings.minimum_break_minutes or settings.minimize_idle
                or settings.consecutive != "neutral" or settings.max_daily_courses or settings.max_daily_minutes
                or settings.lunch) else "no_special_conditions",
            "hard_constraints": {"free_days": sorted(settings.free_days), "hours": settings.hours,
                                 "unavailable": settings.unavailable, "max_daily_minutes": settings.max_daily_minutes,
                                 "max_daily_courses": settings.max_daily_courses,
                                 "campus": settings.campus_only, "max_attendance_days": settings.max_attendance_days,
                                 "travel_minutes": settings.travel_minutes, "building_minutes": settings.building_minutes,
                                 "lunch": settings.lunch if settings.lunch_required else None,
                                 "minimum_break_minutes": settings.minimum_break_minutes, "required": sorted(settings.required),
                                 "fixed_sections": sorted(map(str, settings.fixed_sections))},
            "soft_constraints": {"free_days": sorted(settings.preferred_free_days), "hours": settings.preferred_hours,
                                 "minimize_attendance_days": settings.minimize_attendance_days,
                                 "minimize_idle": settings.minimize_idle, "consecutive": settings.consecutive,
                                 "campus": settings.preferred_campus, "mode": settings.preferred_mode,
                                 "lunch": settings.lunch if not settings.lunch_required else None,
                                 "preferred_instructors": sorted(settings.preferred_instructors)},
            "optimization_order": ["hard_constraints", "academic_and_credit_goals", "explicit_preference_priorities",
                                   "maximum_mileage_usage", "policy_utility"],
            "advanced_availability": {"available": False, "reason": "verified_allocation_missing",
                                      "model_version": None, "training_data_version": None,
                                      "group": None, "sample_count": None, "calibration": None,
                                      "uncertainty": None, "as_of": None, "term": settings.term},
            "assumptions": ["positive_integer_planning_floor_1", "maximize_usage_user_policy",
                            "historical_competition_scenario_targets"],
            "uncertainties": ["official_section_eligibility_unverified", "official_selection_cutoff_unverified",
                              "live_quota_unverified", "approved_review_score_unavailable"],
            "evidence_references": [eligibility["official_rules"]["source_url"]]
            if eligibility["official_rules"]["source_url"] else []}
    return base, ctx, states, evidence, held, policy, locks, floors, started


def mileage_result(profile_id, request, bearer, store, *, allocations=None, availability=False):
    base, ctx, states, evidence, held, policy, locks, floors, started = prepare_strategy(
        profile_id, request, bearer, store)
    result = {}
    if ctx is not None and not availability:
        if allocations is None:
            try:
                result = preview(ctx, states, evidence, held, policy, request.strategy, locks, floors,
                                 priorities=request.constraint_priorities)
                if request.compare_legacy:
                    legacy_mode = "balanced" if request.strategy in ROBUST else request.strategy
                    comparison = legacy_preview(ctx, states, evidence, held, policy, legacy_mode, locks, floors)
                    result["legacy_comparison"] = {key: comparison.get(key) for key in (
                        "validation_status", "mileage_used", "mileage_remaining", "planned_credits",
                        "allocations", "candidate_count", "optimization_scope")}
                if request.compare_relaxed_friday and 4 in request.settings.free_days:
                    relaxed = request.settings.model_copy(update={"free_days": request.settings.free_days - {4}})
                    isolated = request.model_copy(update={"settings": relaxed, "compare_relaxed_friday": False,
                                                          "compare_legacy": False})
                    alternative = mileage_result(profile_id, isolated, bearer, store)
                    result["relaxed_friday_alternative"] = alternative
                    result["constraint_opportunity_cost"] = {
                        "candidate_delta": alternative.get("candidate_count", 0) - result.get("candidate_count", 0),
                        "maximum_usage_delta": alternative["maximum_feasible_usage"] - result["maximum_feasible_usage"]
                        if alternative.get("maximum_feasible_usage") is not None
                        and result.get("maximum_feasible_usage") is not None else None,
                        "utility_delta": None,
                    }
            except ModuleNotFoundError as exc:
                if exc.name == "ortools":
                    raise StoreError(503, "planning_dependency_unavailable") from exc
                raise
        else:
            bids = {str(key): amount for key, amount in allocations.items()}
            timetable, issues, options = validate_selection(ctx, states, evidence, held, policy, bids, locks, floors)
            result = {"validation_status": "CONDITIONAL" if options else "INFEASIBLE",
                      "violations": issues, "primary_timetable": timetable, "allocations": bids,
                      "mileage_used": sum(bids.values()), "mileage_remaining": policy.budget - sum(bids.values())}
            if options:
                spent = sum(bids.values())
                fixed = fixed_selection_maximum(options, policy, locks)
                bounds = (policy.budget, policy.budget)
                model = joint_problem(ctx, states, evidence, held, policy, locks, floors, request.constraint_priorities)
                confirmed = model.confirmed_usage(ctx.eligibility)
                if spent < policy.budget:
                    model.maximize_usage()
                    bounds = selection_usage_bounds(policy.budget, fixed, model.bounds, model.goals_proven)
                result.update(usage_fields(policy.budget, spent, bounds, fixed=fixed, confirmed=confirmed))
                result["fixed_selection_maximum"] = fixed
                if bounds[0] > spent:
                    result["violations"].append({"code": "avoidable_unused_mileage", "allocatable_at_least": bounds[0]})
                    result["validation_status"] = "REBALANCE_REQUIRED"
    return encoded({**base, **result, "request_processing_ms": round((perf_counter() - started) * 1000, 2)})


def recover_result(profile_id, payload, bearer, store):
    request = payload.request
    held = request.settings.fixed_sections | payload.successful_sections
    excluded = request.settings.excluded_sections | payload.failed_sections | payload.closed_sections
    if held & excluded or len(held) > 24 or len(excluded) > 50:
        raise StoreError(422, "registration_actions_conflict")
    settings = request.settings.model_copy(update={"fixed_sections": held, "excluded_sections": excluded})
    request = request.model_copy(update={"settings": settings, "locks": {}, "floors": {}, "stage": "regular"})
    base, ctx, _, _, _, _, _, _, started = prepare_strategy(profile_id, request, bearer, store, recovery=True)
    if ctx is not None:
        unknown = (set(map(str, held | payload.failed_sections | payload.closed_sections)) - ctx.options.keys())
        if unknown:
            raise StoreError(422, "registration_section_not_in_term")
        checked = generate_timetable(ctx)
        credits = checked["credits"]
        target = request.settings.target
        base.update({"validation_status": checked["status"], "fallback_timetables": checked["alternatives"],
                     "credit_shortfall": max(0, target - credits) if target is not None else None,
                     "missing_required": checked["missing_required"],
                     "violations": checked["violations"], "primary_timetable": {
                        key: value for key, value in checked.items() if key != "alternatives"
                     }})
    return encoded({**base, "preserved_sections": sorted(map(str, held)),
                    "failed_sections": sorted(map(str, payload.failed_sections)),
                    "reported_closed_sections": sorted(map(str, payload.closed_sections)),
                    "live_seat_available": None, "carryover_points": None, "recovery_uses_mileage": False,
                    "request_processing_ms": round((perf_counter() - started) * 1000, 2)})


@router.post("/availability")
def availability(profile_id: UUID, request: MileageRequest, bearer: Bearer, store: Store):
    return response(mileage_result(profile_id, request, bearer, store, availability=True))


@router.post("/preview")
def preview_route(profile_id: UUID, request: MileageRequest, bearer: Bearer, store: Store):
    return response(mileage_result(profile_id, request, bearer, store))


@router.post("/validate")
def validate_route(profile_id: UUID, payload: Selection, bearer: Bearer, store: Store):
    return response(mileage_result(profile_id, payload.request, bearer, store, allocations=payload.allocations))


@router.post("/recover")
def recover_route(profile_id: UUID, payload: Recovery, bearer: Bearer, store: Store):
    return response(recover_result(profile_id, payload, bearer, store))


def saved_path(profile_id, saved_id=None):
    path = f"{SAVED}?profile_id=eq.{profile_id}"
    return path + f"&id=eq.{saved_id}" if saved_id else path


@router.post("")
def save(profile_id: UUID, payload: SaveSelection, bearer: Bearer, store: Store):
    result = mileage_result(profile_id, payload.request, bearer, store, allocations=payload.allocations)
    if result["input_version"] != payload.input_version:
        raise StoreError(409, "mileage_inputs_changed")
    if result["validation_status"] != "CONDITIONAL" or not result["allocations"]:
        raise StoreError(422, "mileage_strategy_not_saveable")
    config = payload.request.model_dump(mode="json")
    config["saved_policy"] = {key: result.get(key) for key in (
        "optimization_policy_version", "competition_policy_version", "recency_weight_version", "optimization_order",
        "maximum_feasible_usage", "maximum_usage_bounds", "validation_status", "hard_constraints", "soft_constraints",
        "constraint_priorities")}
    row = store.request("POST", SAVED, bearer=bearer, data={
        "profile_id": str(profile_id), "term": payload.request.settings.term,
        "input_version": payload.input_version, "settings": config,
        "allocations": result["allocations"],
    })[0]
    return response(row, status=201)


@router.get("")
def list_saved(profile_id: UUID, bearer: Bearer, store: Store):
    owner_profile(profile_id, bearer, store, registration=True)
    rows = store.request("GET", saved_path(profile_id) + "&order=created_at.desc,id&limit=30", bearer=bearer)
    return response([{**row, "needs_revalidation": True} for row in rows])


@router.post("/{saved_id}/revalidate")
def revalidate(profile_id: UUID, saved_id: UUID, bearer: Bearer, store: Store):
    rows = store.request("GET", saved_path(profile_id, saved_id), bearer=bearer)
    if not rows:
        raise StoreError(404, "record_not_found")
    row = rows[0]
    try:
        settings = dict(row["settings"])
        metadata = settings.pop("saved_policy", None)
        payload = Selection.model_validate({"request": settings, "allocations": row["allocations"]})
    except ValidationError as exc:
        raise StoreError(422, "invalid_saved_mileage_strategy") from exc
    result = mileage_result(profile_id, payload.request, bearer, store, allocations=payload.allocations)
    return response({**result, "inputs_changed": result["input_version"] != row["input_version"],
                     "saved_policy_version": metadata.get("optimization_policy_version") if metadata else "basic-mileage-1"})


@router.delete("/{saved_id}")
def delete(profile_id: UUID, saved_id: UUID, bearer: Bearer, store: Store):
    rows = store.request("DELETE", saved_path(profile_id, saved_id) + "&select=id", bearer=bearer)
    if not rows:
        raise StoreError(404, "record_not_found")
    return response({"deleted": True})
