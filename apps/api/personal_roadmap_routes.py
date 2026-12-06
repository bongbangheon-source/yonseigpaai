"""Owner-scoped preview, saved plans and independent revalidation."""

from asyncio import create_task, to_thread, wait
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal
from threading import BoundedSemaphore, Event
from time import perf_counter
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from apps.api.a13_adopted import ROUTE_FOR_MAJOR, Route
from apps.api.academic_context import credit_for
from apps.api.personal_roadmap import (
    audit_for,
    personal_roadmap,
    plan_signature,
    replay_choice,
    revalidate_plan,
)
from apps.api.review_catalog import EvidenceIndex, load_evidence, stored_weights
from apps.api.roadmap_inputs import (
    PersonalRoadmapRequest,
    RoadmapSelection,
    catalogue_input,
)
from apps.api.roadmap_personalization import (
    RoadmapChanges,
    compare_plans,
    personalize,
    preference_review,
)
from apps.api.student_routes import Bearer, Store, response, snapshot_data
from apps.api.student_store import StoreError

router = APIRouter(prefix="/v1/student/profiles/{profile_id}/roadmaps")
SAVED = "/rest/v1/student_roadmaps"
WORKSPACE = "/rest/v1/student_roadmap_workspaces"
PREVIEW_WORKERS = BoundedSemaphore(2)
PREVIEW_ADMISSIONS = BoundedSemaphore(12)
PREVIEW_QUEUE_SECONDS = 10
PREVIEW_TIMINGS = ContextVar("roadmap_preview_timings", default=None)


class SaveRoadmap(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation: Literal[True]
    plan_id: Annotated[str, Field(pattern="^[0-9a-f]{64}$")]
    settings: PersonalRoadmapRequest
    selection: RoadmapSelection | None = None
    parent_id: UUID | None = None
    request_id: UUID | None = None


class ChooseRoadmap(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation: Literal[True]
    expected_revision: Annotated[int, Field(ge=0)]
    expected_plan: UUID | None = None
    allow_partial: bool = False


UNDO_CONDITION = {"방금 추가한 조건만 취소해 줘", "마지막 변경 취소", "방금 변경 취소"}


class RoadmapTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    changes: RoadmapChanges = Field(default_factory=RoadmapChanges)
    message: Annotated[str, Field(max_length=600)] = ""


class RefineRoadmap(RoadmapTurn):
    prior_turns: list[RoadmapTurn] = Field(default_factory=list, max_length=8)
    alternatives: Annotated[int, Field(ge=1, le=3)] = 1
    request_id: UUID | None = None


def encoded(value):
    return jsonable_encoder(value, custom_encoder={Decimal: str})


def owner_profile(profile_id, bearer, store, *, registration=True):
    profile = snapshot_data(profile_id, bearer, store, include_course_names=True, roadmap=True, registration=registration)
    check_academic_scope(profile)
    return profile


def check_academic_scope(profile):
    scope = profile["academic_profile"]
    if (scope.get("universities") or {}).get("code") != "YONSEI":
        raise StoreError(422, "roadmap_academic_scope_unverified")
    department = (scope.get("departments") or {}).get("code")
    if department not in {None, "ECON"} and profile["major_type"] not in {"double", "minor"}:
        raise StoreError(422, "roadmap_academic_scope_unverified")


def roadmap_sources(profile_id, bearer, store):
    started = perf_counter()
    profile = owner_profile(profile_id, bearer, store)
    loaded_profile = perf_counter()
    catalogue = catalogue_input(store)
    metrics = PREVIEW_TIMINGS.get()
    if metrics is not None:
        metrics.update(profile=round(1000 * (loaded_profile - started), 1),
                       catalogue=round(1000 * (perf_counter() - loaded_profile), 1))
    return profile, catalogue


def review_settings(settings, store, profile_id, bearer):
    if not store or not settings.review_priority:
        return settings, None
    if settings.review_weights is None:
        settings = settings.model_copy(update={"review_weights": stored_weights(profile_id, bearer, store)})
    return settings, EvidenceIndex(load_evidence(store, settings.target_term))


def preview_plan(profile, catalogue, settings, *, store=None, profile_id=None, bearer=None, warm_plans=(), cancelled=None,
                 alternatives=1, reference_plan=None):
    try:
        settings, reviews = review_settings(settings, store, profile_id, bearer)
        return personal_roadmap(profile, catalogue, settings, reviews=reviews, warm_plans=warm_plans,
                                cancelled=cancelled, alternatives=alternatives, reference_plan=reference_plan)
    except ModuleNotFoundError as exc:
        if exc.name == "ortools":
            raise StoreError(503, "planning_dependency_unavailable") from exc
        raise


def resolve_roadmap_choice(profile, catalogue, request, *, store, profile_id, bearer):
    if request.selection is not None:
        settings, reviews = review_settings(request.settings, store, profile_id, bearer)
        verified = replay_choice(profile, catalogue, settings, request.selection, request.plan_id, reviews=reviews)
        if verified is not None:
            return verified
    else:
        preview = preview_plan(profile, catalogue, request.settings, store=store, profile_id=profile_id, bearer=bearer,
                               alternatives=3)
        plan = next((row for row in preview["alternatives"] if row["id"] == request.plan_id), None)
        if plan is not None:
            return {**preview, "plan": plan, "rule_version": preview["current"]["rule_version"]}
    raise StoreError(409, "roadmap_preview_changed")


def validation_context(profile_id, bearer, store):
    context = store.request("POST", "/rest/v1/rpc/roadmap_validation_context",
                            bearer=bearer, data={"target_profile": str(profile_id)})
    if not context:
        raise StoreError(404, "record_not_found")
    return {"target_profile": str(profile_id), "target_owner": context["owner_id"],
            "profile_epoch": context["profile_epoch"], "catalogue_epoch": context["catalogue_epoch"]}


def validation_state(plan, checked):
    if checked["status"] == "conditional_requirements_met" and plan.get("status") == "CONDITIONAL_PLAN":
        return "VALIDATED_CONDITIONAL"
    if checked["status"] in {"requirements_remaining", "conditional_requirements_met"} and plan.get("status") == "PARTIAL_PLAN":
        return "VALIDATED_PARTIAL"
    return "INVALIDATED"


def mark_stale(saved, signature):
    sources = {"profile_version": "academic_records_changed", "catalogue_version": "official_offerings_changed",
               "rules_version": "academic_rules_changed"}
    reasons = [reason for field, reason in sources.items() if saved[field] != signature[field]]
    state = saved.get("validation_state", "DRAFT")
    if state == "DRAFT":
        reasons.append("server_validation_missing")
    elif reasons:
        state = "STALE"
    return {**saved, "validation_state": state, "needs_revalidation": bool(reasons),
            "revalidation_reasons": reasons}


def saved_filter(profile_id, saved_id):
    return f"{SAVED}?id=eq.{saved_id}&profile_id=eq.{profile_id}"


def audit_snapshot(profile_id, profile, route=None, include_in_progress=True):
    from types import SimpleNamespace

    from apps.api.credit_engine import PENDING
    from apps.api.graduation_engine import CourseFact

    check_academic_scope(profile)
    facts = [CourseFact.model_validate(row) for row in profile["courses"]]
    audited = audit_for(profile, SimpleNamespace(route=route, recognition=None),
                        facts if include_in_progress else [row for row in facts if row.status not in PENDING])
    credits = credit_for(profile, facts)
    return {"profile_id": str(profile_id), "cohort": profile["cohort"], "audit": audited,
            "academic_route": route or ROUTE_FOR_MAJOR.get(profile["major_type"]),
            "record_count": len(facts),
            "credits": credits, "incomplete_student_records": profile["incomplete_records"],
            "records_updated_at": (profile.get("last_import") or {}).get("updated_at")
            if (profile.get("last_import") or {}).get("status") == "confirmed" else None}


@router.get("/current")
def current_requirements(profile_id: UUID, bearer: Bearer, store: Store, route: Route | None = None,
                         include_in_progress: bool = True, dashboard: bool = False):
    profile = snapshot_data(profile_id, bearer, store, include_course_names=True, roadmap=True)
    result = audit_snapshot(profile_id, profile, route, include_in_progress)
    if dashboard:
        from apps.api.academic_context import major_gpa

        result["major_gpa"] = major_gpa(profile["courses"], result["credits"]["entries"],
                                        result["audit"].get("credit_trace") or [])
        result["plan_workspace"] = workspace_state(profile_id, bearer, store)
    return response(result)


@contextmanager
def preview_slot(cancelled):
    if not PREVIEW_ADMISSIONS.acquire(blocking=False):
        raise StoreError(503, "roadmap_search_busy")
    queued = perf_counter()
    try:
        while True:
            if cancelled is not None and cancelled():
                raise StoreError(409, "roadmap_search_cancelled")
            remaining = PREVIEW_QUEUE_SECONDS - (perf_counter() - queued)
            if remaining <= 0:
                raise StoreError(503, "roadmap_search_busy")
            if PREVIEW_WORKERS.acquire(timeout=min(0.1, remaining)):
                break
        try:
            if cancelled is not None and cancelled():
                raise StoreError(409, "roadmap_search_cancelled")
            yield round(1000 * (perf_counter() - queued), 1)
        finally:
            PREVIEW_WORKERS.release()
    finally:
        PREVIEW_ADMISSIONS.release()


def preview_for_owner(profile_id, settings, bearer, store, cancelled, alternatives=1, *, snapshot=None):
    if snapshot is None:
        profile, catalogue = roadmap_sources(profile_id, bearer, store)
    else:
        check_academic_scope(snapshot)
        profile, catalogue = snapshot, catalogue_input(store)
    start = perf_counter()
    try:
        saved = store.request("GET", f"{SAVED}?profile_id=eq.{profile_id}&select=plan&order=created_at.desc,id&limit=3",
                              bearer=bearer)
    except StoreError:
        saved = []
    loaded_prior = perf_counter()
    with preview_slot(cancelled) as queue_ms:
        begin_engine = perf_counter()
        result = preview_plan(profile, catalogue, settings, store=store, profile_id=profile_id, bearer=bearer,
                              warm_plans=tuple(row["plan"] for row in saved), cancelled=cancelled,
                              alternatives=alternatives)
        metrics = PREVIEW_TIMINGS.get()
        if metrics is not None:
            metrics.update(prior_plans=round(1000 * (loaded_prior - start), 1), solver_wait=queue_ms,
                           engine=round(1000 * (perf_counter() - begin_engine), 1))
        return result


def initial_preview(profile_id, settings, bearer, store, alternatives, *, cancelled):
    metrics = {}
    token = PREVIEW_TIMINGS.set(metrics)
    try:
        result = preview_for_owner(profile_id, settings, bearer, store, cancelled, alternatives)
        return {**result, "request_metrics_ms": metrics}
    finally:
        PREVIEW_TIMINGS.reset(token)


async def run_preview(request, action, *args):
    cancelled = Event()
    job = create_task(to_thread(action, *args, cancelled=cancelled.is_set))
    try:
        while not job.done():
            await wait((job,), timeout=0.2)
            if not job.done() and await request.is_disconnected():
                cancelled.set()
                break
        result = await job
    finally:
        cancelled.set()
    return result


@router.post("/preview")
async def generate_roadmap(profile_id: UUID, settings: PersonalRoadmapRequest, bearer: Bearer, store: Store, request: Request,
                           alternatives: Annotated[int, Query(ge=1, le=3)] = 1):
    result = await run_preview(request, initial_preview, profile_id, settings, bearer, store, alternatives)
    return response(encoded({**result, "profile_id": str(profile_id)}))


@router.get("")
def saved_roadmaps(profile_id: UUID, bearer: Bearer, store: Store):
    profile, catalogue = roadmap_sources(profile_id, bearer, store)
    rows = store.request("GET", f"{SAVED}?profile_id=eq.{profile_id}&order=created_at.desc,id&limit=30", bearer=bearer)
    signature = plan_signature(profile, catalogue)
    return response([mark_stale(row, signature) for row in rows])


@router.post("")
def save_roadmap(profile_id: UUID, payload: SaveRoadmap, bearer: Bearer, store: Store):
    context = validation_context(profile_id, bearer, store)
    profile, catalogue = roadmap_sources(profile_id, bearer, store)
    signature = plan_signature(profile, catalogue)
    if payload.parent_id:
        stored_by_id(profile_id, payload.parent_id, bearer, store)
    existing = saved_request(profile_id, payload, bearer, store)
    if existing:
        return response(mark_stale(existing, signature), status=201)
    preview = resolve_roadmap_choice(profile, catalogue, payload, store=store, profile_id=profile_id, bearer=bearer)
    choice = preview["plan"]
    settings = PersonalRoadmapRequest.model_validate(preview["settings"])
    checked = revalidate_plan(profile, catalogue, settings, choice)
    if validation_state(choice, checked) == "INVALIDATED":
        raise StoreError(409, "roadmap_save_requires_validation")
    # Evaluation rights can change independently of a saved academic choice.
    choice = {key: value for key, value in choice.items() if key != "review_summary"}
    choice["terms"] = [{**term, "courses": [
        {key: value for key, value in course.items() if key != "review_score"} for course in term["courses"]
    ]} for term in choice["terms"]]
    lineage = {key: str(value) for key in ("parent_id", "request_id") if (value := getattr(payload, key))}
    try:
        stored = store.roadmap_write("save", encoded({
            **context, "audit_status": checked["status"], "checked_plan": {
                **signature, **lineage, "rule_version": preview["rule_version"], "settings": preview["settings"],
                "plan": {**choice, "assumptions": preview["assumptions"], "reference_term": preview["reference_term"]},
            },
        }))
    except StoreError as exc:
        if exc.status not in {409, 502} or not (stored := saved_request(profile_id, payload, bearer, store)):
            raise
    return response(mark_stale(stored, signature), status=201)


@router.post("/{saved_id}/revalidate")
def validate_saved(profile_id: UUID, saved_id: UUID, bearer: Bearer, store: Store):
    rows = store.request("GET", saved_filter(profile_id, saved_id), bearer=bearer)
    if not rows:
        raise StoreError(404, "record_not_found")
    saved = rows[0]
    profile, catalogue = roadmap_sources(profile_id, bearer, store)
    try:
        settings = PersonalRoadmapRequest.model_validate(saved["settings"])
        checked = revalidate_plan(profile, catalogue, settings, saved["plan"])
    except ValidationError:
        checked = {"status": "requires_replanning", "reasons": ["saved_plan_structure_invalid"]}
    status = mark_stale(saved, plan_signature(profile, catalogue))
    return response(encoded({**checked, "needs_revalidation": status["needs_revalidation"],
                             "validation_state": validation_state(saved["plan"], checked),
                             "revalidation_reasons": status["revalidation_reasons"]}))


@router.delete("/{saved_id}")
def delete_saved(profile_id: UUID, saved_id: UUID, bearer: Bearer, store: Store):
    rows = store.request("DELETE", saved_filter(profile_id, saved_id) + "&select=id", bearer=bearer)
    if not rows:
        raise StoreError(404, "record_not_found")
    return response({"deleted": True})



def saved_request(profile_id, payload, bearer, store):
    if payload.request_id is None:
        return None
    rows = store.request("GET", f"{SAVED}?profile_id=eq.{profile_id}&request_id=eq.{payload.request_id}", bearer=bearer)
    if not rows:
        return None
    saved = rows[0]
    parent = str(payload.parent_id) if payload.parent_id else None
    if saved["plan"].get("id") != payload.plan_id or saved.get("parent_id") != parent:
        raise StoreError(409, "roadmap_request_id_reused")
    return saved


def stored_by_id(profile_id, saved_id, bearer, store):
    rows = store.request("GET", saved_filter(profile_id, saved_id), bearer=bearer)
    if not rows:
        raise StoreError(404, "record_not_found")
    return rows[0]


def workspace_state(profile_id, bearer, store):
    rows = store.request("GET", f"{WORKSPACE}?profile_id=eq.{profile_id}&select=active_roadmap_id,revision", bearer=bearer)
    return rows[0] if rows else {"active_roadmap_id": None, "revision": 0}


@router.get("/workspace")
def roadmap_workspace(profile_id: UUID, bearer: Bearer, store: Store):
    profile, catalogue = roadmap_sources(profile_id, bearer, store)
    signature = plan_signature(profile, catalogue)
    state = workspace_state(profile_id, bearer, store)
    rows = store.request("GET", f"{SAVED}?profile_id=eq.{profile_id}&order=version_number.desc&limit=30", bearer=bearer)
    active = next((row for row in rows if row["id"] == state["active_roadmap_id"]), None)
    if state["active_roadmap_id"] and active is None:
        try:
            active = stored_by_id(profile_id, state["active_roadmap_id"], bearer, store)
        except StoreError as exc:
            if exc.status != 404:
                raise
    return response(encoded({**state, "versions": [mark_stale(row, signature) for row in rows],
                             "active": mark_stale(active, signature) if active else None}))


def compare_saved(profile_id, saved_id, other_id, bearer, store):
    base = stored_by_id(profile_id, saved_id, bearer, store)
    candidate = stored_by_id(profile_id, other_id, bearer, store)
    return compare_plans(base["plan"], candidate["plan"])


@router.get("/{saved_id}/compare/{other_id}")
def compare_roadmaps(profile_id: UUID, saved_id: UUID, other_id: UUID, bearer: Bearer, store: Store):
    return response(encoded(compare_saved(profile_id, saved_id, other_id, bearer, store)))


@router.post("/{saved_id}/activate")
def activate_roadmap(profile_id: UUID, saved_id: UUID, body: ChooseRoadmap, bearer: Bearer, store: Store):
    saved = stored_by_id(profile_id, saved_id, bearer, store)
    state = workspace_state(profile_id, bearer, store)
    if state["revision"] != body.expected_revision or state["active_roadmap_id"] != (
            str(body.expected_plan) if body.expected_plan else None):
        raise StoreError(409, "roadmap_selection_changed")
    context = validation_context(profile_id, bearer, store)
    profile, catalogue = roadmap_sources(profile_id, bearer, store)
    if mark_stale(saved, plan_signature(profile, catalogue))["needs_revalidation"]:
        raise StoreError(409, "roadmap_refresh_before_activation")
    settings = PersonalRoadmapRequest.model_validate(saved["settings"])
    checked = revalidate_plan(profile, catalogue, settings, saved["plan"])
    trust = validation_state(saved["plan"], checked)
    if trust == "INVALIDATED" or trust == "VALIDATED_PARTIAL" and not body.allow_partial:
        raise StoreError(409, "roadmap_activation_requires_validation")
    result = store.roadmap_write("activate", encoded({
        **context, "target_plan": saved_id, "allow_partial": body.allow_partial,
        "expected_revision": body.expected_revision, "expected_plan": body.expected_plan,
    }))
    if not result["applied"]:
        raise StoreError(409, "roadmap_selection_changed")
    return response(encoded(result | {"validation": checked}))


def initial_roadmap_settings(profile_id, base, bearer, store):
    seen = {base["id"]}
    while parent := base.get("parent_id"):
        if parent in seen or len(seen) >= 30:
            raise StoreError(409, "roadmap_initial_settings_unavailable")
        seen.add(parent)
        base = stored_by_id(profile_id, parent, bearer, store)
    return PersonalRoadmapRequest.model_validate(base["settings"])


def refine_for_owner(profile_id, saved_id, payload, bearer, store, *, cancelled=None, snapshot=None,
                     applied_settings=None, preceding_settings=None):
    base = stored_by_id(profile_id, saved_id, bearer, store)
    profile, catalogue = roadmap_sources(profile_id, bearer, store) if snapshot is None else (snapshot, catalogue_input(store))
    state = workspace_state(profile_id, bearer, store)
    initial = PersonalRoadmapRequest.model_validate(base["settings"])
    settings = applied_settings or initial
    previous = preceding_settings
    for turn in [*payload.prior_turns, payload]:
        if turn.message.strip(" .!?") in UNDO_CONDITION and not turn.changes.model_fields_set and previous:
            settings, previous = previous, None
            requirements = {"hard": [], "soft": [], "conflicts": [], "unresolved": [],
                            "limitations": [], "operations": [{"text": turn.message, "action": "UNDO",
                                                               "status": "INTERPRETED"}]}
        else:
            before = settings
            settings, requirements = personalize(settings, turn.changes, turn.message, reference=base["plan"],
                                                  initial=initial)
            if settings is not None and base.get("parent_id") and any(
                    edit.get("action") == "RESET" and edit.get("target") == "initial_settings"
                    for edit in requirements["operations"]):
                original = initial_roadmap_settings(profile_id, base, bearer, store)
                settings, requirements = personalize(before, turn.changes, turn.message, reference=base["plan"],
                                                      initial=original)
            previous = before
        if settings is None:
            break
    result = {"execution_mode": "REFINE_PLAN", "base": mark_stale(base, plan_signature(profile, catalogue)),
              "active_roadmap_id": state["active_roadmap_id"], "revision": state["revision"],
              "conditions": requirements, "request_id": str(payload.request_id) if payload.request_id else None,
              "comparison": None, "preview": None}
    if settings is None:
        return result | {"status": "INPUT_CONFLICT" if requirements["conflicts"] else "CLARIFICATION_REQUIRED"}
    with preview_slot(cancelled) as queue_ms:
        preview = preview_plan(profile, catalogue, settings, store=store, profile_id=profile_id, bearer=bearer,
                               warm_plans=(base["plan"],), cancelled=cancelled, alternatives=payload.alternatives,
                               reference_plan=base["plan"])
    best = preview["best_available_plan"]
    return result | {"status": preview["plan_status"], "preview": preview, "request_metrics_ms": {"solver_wait": queue_ms},
                     "comparison": compare_plans(base["plan"], best) if best else None,
                     "preferences": preference_review(best, settings) if best else None,
                     "preceding_settings": previous}


@router.post("/{saved_id}/refine")
async def refine_roadmap(profile_id: UUID, saved_id: UUID, body: RefineRoadmap, bearer: Bearer, store: Store,
                         request: Request):
    result = await run_preview(request, refine_for_owner, profile_id, saved_id, body, bearer, store)
    return response(encoded(result))
