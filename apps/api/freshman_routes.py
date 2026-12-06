"""First-year strategy previews and confirmed owner-scoped plans."""

from collections import defaultdict
from decimal import Decimal
from time import perf_counter
from typing import Annotated, Literal
from urllib.parse import urlencode
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from apps.api.capacity import section_capacity
from apps.api.capacity_routes import capacity_records
from apps.api.credit_engine import PENDING
from apps.api.freshman_dynamic import VERSION
from apps.api.freshman_policy import registration_policy
from apps.api.freshman_strategy import build_strategy, strategy_context
from apps.api.mileage_routes import mileage_batch
from apps.api.personal_roadmap_routes import encoded, owner_profile
from apps.api.personal_timetable import build_context
from apps.api.personal_timetable_routes import load_roadmap, signature
from apps.api.roadmap_inputs import digest
from apps.api.student_routes import Bearer, Store, response
from apps.api.student_store import StoreError
from apps.api.timetable_inputs import (
    PersonalTimetableRequest,
    TimetableTerm,
    term_catalogue,
)

router = APIRouter()
Entry = Literal["first_entry", "continuing", "returning", "transfer", "other", "unverified"]
Strategy = Literal["balanced", "required", "timetable", "competition", "scarcity", "preference",
                   "F6", "F7", "F8", "F9", "F10", "F11"]
SAVED = "/rest/v1/student_freshman_strategies"
PlanName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
SAVEABLE = {"VERIFIED_STRATEGY", "CONDITIONAL_STRATEGY"}


class FreshmanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    settings: PersonalTimetableRequest
    progression_year: int = Field(ge=0, le=6)
    entry: Entry = "unverified"
    admission_year: int | None = Field(default=None, ge=2023, le=2099)
    admission_semester: Literal[1, 2] | None = None
    programme: Literal["economics", "commerce"] = "economics"
    stage: Literal["freshman_window", "adjustment"] = "freshman_window"
    strategy: Strategy = "balanced"
    successful_sections: frozenset[UUID] = Field(default_factory=frozenset, max_length=24)
    automatic_sections: frozenset[UUID] = Field(default_factory=frozenset, max_length=24)
    failed_sections: frozenset[UUID] = Field(default_factory=frozenset, max_length=50)

    closed_sections: frozenset[UUID] = Field(default_factory=frozenset, max_length=50)

    @model_validator(mode="after")
    def consistent_actions(self):
        fixed = self.successful_sections | self.automatic_sections | self.settings.fixed_sections
        removed = self.failed_sections | self.closed_sections | self.settings.excluded_sections
        if fixed & removed or self.failed_sections & self.closed_sections or len(fixed) > 24 or len(removed) > 50:
            raise ValueError("registration_actions_conflict")
        return self


class SaveFreshmanPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: PlanName
    confirmation: Literal[True]
    strategy_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    settings: FreshmanRequest


class RenameFreshmanPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: PlanName
    revision: AwareDatetime


def initial_profile(request):
    if request.admission_year is None:
        raise StoreError(422, "admission_year_required")
    return {"cohort": request.admission_year, "major_type": "single", "certifications": [], "courses": [],
            "incomplete_records": 1, "academic_profile": {}, "last_import": None}


def reconcile_held_load(profile, rows, settings):
    held = {row["course_code"]: Decimal(str(row["credits"])) for row in rows
            if UUID(row["id"]) in settings.fixed_sections and row["eligible_for_selection"]}
    pending = [row for row in profile["courses"] if row["term"] == settings.term and row["status"] in PENDING]
    linked = {row["id"] for row in pending if held.get(row["course_code"]) == Decimal(row["credits"])
              and sum(other["course_code"] == row["course_code"] for other in pending) == 1}
    return {**profile, "courses": [row for row in profile["courses"] if row["id"] not in linked]}


def history_by_course(store, codes):
    grouped = defaultdict(list)
    if codes:
        for row in mileage_batch(store, codes):
            grouped[row["course_code"]].append(row)
    return grouped


def preview_strategy(request, profile_id, bearer, store):
    started = perf_counter()
    if profile_id is None:
        store.request("GET", "/auth/v1/user", bearer=bearer)
        profile = initial_profile(request)
        if request.settings.roadmap_id or request.settings.draft_roadmap:
            raise StoreError(422, "roadmap_profile_required")
    else:
        profile = owner_profile(profile_id, bearer, store, registration=True)
    settings = request.settings
    stored = profile["academic_profile"]
    admission_semester = stored.get("admission_semester") or request.admission_semester
    if request.entry == "first_entry" and (
        profile["cohort"] != int(settings.term[:4])
        or admission_semester is not None and admission_semester != int(settings.term[-1])
    ):
        raise StoreError(422, "first_entry_term_mismatch")
    progression = stored.get("progression_year") or request.progression_year
    entry = "transfer" if "transfer" in (stored.get("admission_type") or "") else request.entry
    policy = registration_policy(settings.term, progression, entry)
    maximum = settings.maximum
    if entry == "first_entry" and profile["cohort"] == 2026 and settings.term == "2026-1" and progression == 1:
        policy["first_entry_credit_cap"] = 18
        maximum = min(maximum, Decimal(18)) if maximum is not None else Decimal(18)
        if max(settings.minimum, settings.target or Decimal(0)) > maximum:
            raise StoreError(422, "freshman_credit_limit")
    settings = settings.model_copy(update={
        "maximum": maximum,
        "route": "commerce_undecided" if profile_id is None and request.programme == "commerce" else settings.route,
        "fixed_sections": settings.fixed_sections | request.successful_sections | request.automatic_sections,
        "excluded_sections": settings.excluded_sections | request.failed_sections | request.closed_sections,
    })
    reading_catalogue = perf_counter()
    rows, scope = term_catalogue(store, settings.term)
    catalogue_ms = round((perf_counter() - reading_catalogue) * 1000, 2)
    compiling = perf_counter()
    roadmap = load_roadmap(profile_id, profile, settings, bearer, store) if profile_id else None
    phase = "freshman_entry" if entry == "first_entry" else "freshman_separate"
    ctx = build_context(reconcile_held_load(profile, rows, settings), rows, scope, settings, roadmap, phase=phase)
    ctx, states = strategy_context(ctx, policy)
    context_ms = round((perf_counter() - compiling) * 1000, 2)

    def capacity(key):
        observations = capacity_records(store, section=key)["items"]
        return section_capacity(observations[0]) if observations else None

    result = build_strategy(ctx, states, policy, request, lambda codes: history_by_course(store, codes), capacity)
    version = {"inputs": signature(profile_id, ctx, settings), "entry": entry, "progression_year": progression,
               "stage": request.stage, "strategy": request.strategy, "rules": policy.get("version"),
               "automatic": sorted(map(str, request.automatic_sections)), "failed": sorted(map(str, request.failed_sections)),
               "evidence": [(row["competition"], row["capacity"]) for row in result["ordered_registration_actions"]]}
    if request.closed_sections:
        version["reported_closed"] = sorted(map(str, request.closed_sections))
    if request.strategy.startswith("F"):
        version["algorithm"] = VERSION
        version["selected"] = (result.get("primary_timetable") or {}).get("selected_ids")
    return encoded({**result, "strategy_id": digest(encoded(version)),
            "profile_source": "student_records" if profile_id else "declared_initial_profile",
            "enrollment_stage": request.stage, "strategy_type": request.strategy,
            "performance": {**result.get("performance", {}), "catalogue_ms": catalogue_ms, "context_ms": context_ms},
            "automatic_sections": sorted(map(str, request.automatic_sections)),
            "reported_closed_sections": sorted(map(str, request.closed_sections)),
            "request_processing_ms": round((perf_counter() - started) * 1000, 2)})


@router.get("/v1/catalog/registration/first-year-policy")
def policy_route(term: TimetableTerm, progression_year: Annotated[int, Query(ge=0, le=6)] = 0,
                 entry: Entry = "unverified"):
    return response(registration_policy(term, progression_year, entry))


@router.post("/v1/student/first-year-strategy/preview")
def onboarding_preview(request: FreshmanRequest, bearer: Bearer, store: Store):
    return response(preview_strategy(request, None, bearer, store))


@router.post("/v1/student/profiles/{profile_id}/first-year-strategy/preview")
def profile_preview(profile_id: UUID, request: FreshmanRequest, bearer: Bearer, store: Store):
    return response(preview_strategy(request, profile_id, bearer, store))


def saved_path(profile_id, saved_id=None):
    base = f"{SAVED}?profile_id=eq.{profile_id}"
    return f"{base}&id=eq.{saved_id}" if saved_id else base


def read_saved(profile_id, saved_id, bearer, store):
    rows = store.request("GET", saved_path(profile_id, saved_id), bearer=bearer)
    if not rows:
        raise StoreError(404, "record_not_found")
    return rows[0]


@router.get("/v1/student/profiles/{profile_id}/first-year-strategy")
def list_freshman_plans(profile_id: UUID, bearer: Bearer, store: Store):
    rows = store.request("GET", saved_path(profile_id) + "&order=updated_at.desc,id&limit=30", bearer=bearer)
    return response([{**row, "needs_revalidation": True} for row in rows])


@router.post("/v1/student/profiles/{profile_id}/first-year-strategy")
def save_freshman_plan(profile_id: UUID, payload: SaveFreshmanPlan, bearer: Bearer, store: Store):
    current = preview_strategy(payload.settings, profile_id, bearer, store)
    if current["strategy_id"] != payload.strategy_id:
        raise StoreError(409, "freshman_strategy_changed")
    if current["validation_status"] not in SAVEABLE or not current["primary_timetable"]:
        raise StoreError(422, "freshman_strategy_not_saveable")
    plan = {key: value for key, value in current.items() if key not in {"performance", "request_processing_ms"}}
    stored = store.request("POST", SAVED, bearer=bearer, data={
        "profile_id": str(profile_id), "name": payload.name, "term": payload.settings.settings.term,
        "strategy_id": current["strategy_id"], "settings": payload.settings.model_dump(mode="json"), "plan": plan,
    })
    return response(stored[0], 201)


@router.get("/v1/student/profiles/{profile_id}/first-year-strategy/{saved_id}")
def show_freshman_plan(profile_id: UUID, saved_id: UUID, bearer: Bearer, store: Store):
    return response(read_saved(profile_id, saved_id, bearer, store))


@router.patch("/v1/student/profiles/{profile_id}/first-year-strategy/{saved_id}")
def rename_freshman_plan(profile_id: UUID, saved_id: UUID, payload: RenameFreshmanPlan, bearer: Bearer, store: Store):
    read_saved(profile_id, saved_id, bearer, store)
    query = urlencode({"updated_at": f"eq.{payload.revision.isoformat()}"})
    rows = store.request("PATCH", f"{saved_path(profile_id, saved_id)}&{query}", bearer=bearer,
                         data={"name": payload.name})
    if not rows:
        raise StoreError(409, "freshman_strategy_changed")
    return response(rows[0])


@router.post("/v1/student/profiles/{profile_id}/first-year-strategy/{saved_id}/revalidate")
def revalidate_freshman_plan(profile_id: UUID, saved_id: UUID, bearer: Bearer, store: Store):
    saved = read_saved(profile_id, saved_id, bearer, store)
    current = preview_strategy(FreshmanRequest.model_validate(saved["settings"]), profile_id, bearer, store)
    return response({**current, "needs_revalidation": current["strategy_id"] != saved["strategy_id"]})


@router.delete("/v1/student/profiles/{profile_id}/first-year-strategy/{saved_id}")
def delete_freshman_plan(profile_id: UUID, saved_id: UUID, bearer: Bearer, store: Store):
    if not store.request("DELETE", saved_path(profile_id, saved_id), bearer=bearer):
        raise StoreError(404, "record_not_found")
    return response({"deleted": True})
