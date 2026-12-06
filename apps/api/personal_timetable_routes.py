"""Student-owned official timetable preview, revisions and saved selections."""

from time import perf_counter
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from apps.api.personal_roadmap_routes import (
    SAVED as ROADMAPS,
)
from apps.api.personal_roadmap_routes import (
    encoded,
    owner_profile,
    resolve_roadmap_choice,
)
from apps.api.personal_timetable import (
    build_context,
    generate_timetable,
    section_output,
    validate_timetable,
)
from apps.api.review_catalog import EvidenceIndex, load_evidence, stored_weights
from apps.api.roadmap_inputs import catalogue_input, digest, request_document
from apps.api.student_routes import Bearer, Store, response
from apps.api.student_store import StoreError
from apps.api.timetable_inputs import (
    PersonalTimetableRequest,
    TimetableTerm,
    option_from_section,
    term_catalogue,
)

router = APIRouter(prefix="/v1/student/profiles/{profile_id}/timetables")
SAVED = "/rest/v1/student_timetables"
RETURNABLE = {"VERIFIED_TIMETABLE", "CONDITIONAL_TIMETABLE"}
VERSION_REASONS = {"profile_version": "academic_records_changed", "catalogue_version": "official_offerings_changed",
                   "rules_version": "academic_rules_changed", "roadmap_version": "roadmap_changed"}


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    settings: PersonalTimetableRequest
    section_ids: list[UUID] = Field(max_length=24)


class SaveTimetable(Selection):
    confirmation: Literal[True]
    input_version: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    supersedes_id: UUID | None = None


def load_roadmap(profile_id, profile, settings, bearer, store):
    if settings.roadmap_id:
        url = f"{ROADMAPS}?id=eq.{settings.roadmap_id}&profile_id=eq.{profile_id}"
        saved = store.request("GET", url, bearer=bearer)
        if not saved:
            raise StoreError(404, "linked_roadmap_not_found")
        choice = saved[0]
        return {key: choice[key] for key in ("id", "settings", "plan", "rules_version", "catalogue_version")}
    if settings.draft_roadmap:
        draft = settings.draft_roadmap
        # Preview, save, and linked plans sign the same owned term facts.
        verified = resolve_roadmap_choice(profile, catalogue_input(store), draft, store=store, profile_id=profile_id,
                                          bearer=bearer)
        plan = verified["plan"]
        return encoded({"id": plan["id"], "settings": verified["settings"],
                        "plan": {"terms": plan["terms"]}, "rules_version": verified["rules_version"]})
    return None


def roadmap_timing_settings(settings, roadmap):
    if not roadmap:
        return settings
    requirements = roadmap["settings"]
    free_days = settings.free_days | frozenset(requirements.get("excluded_weekdays", ()))
    earliest, latest = requirements.get("earliest_start"), requirements.get("latest_end")
    hours = settings.hours
    if earliest is not None or latest is not None:
        start = max(hours.start if hours else 0, earliest if earliest is not None else 0)
        end = min(hours.end if hours else 1440, latest if latest is not None else 1440)
        if start >= end:
            raise StoreError(422, "linked_roadmap_hours_conflict")
        from apps.api.timetable_inputs import Window

        hours = Window(start=start, end=end)
    campus = requirements.get("campus_only")
    if campus and settings.campus_only and settings.campus_only != campus:
        raise StoreError(422, "linked_roadmap_campus_conflict")
    return settings.model_copy(update={"free_days": free_days, "hours": hours, "campus_only": campus or settings.campus_only})


def sources(profile_id, profile, settings, bearer, store):
    try:
        rows, scope = term_catalogue(store, settings.term)
    except ValueError as exc:
        if str(exc) == "timetable_term_too_large":
            raise StoreError(422, str(exc)) from exc
        raise
    roadmap = load_roadmap(profile_id, profile, settings, bearer, store)
    settings = roadmap_timing_settings(settings, roadmap)
    reviews = None
    if settings.review_priority and rows:
        if settings.review_weights is None:
            settings = settings.model_copy(update={"review_weights": stored_weights(profile_id, bearer, store)})
        reviews = EvidenceIndex(load_evidence(store, settings.term))
    return build_context(profile, rows, scope, settings, roadmap, reviews=reviews)


def signature(profile_id, ctx, settings):
    data = settings.model_dump(mode="json")
    for field, info in PersonalTimetableRequest.model_fields.items():
        if getattr(info.annotation, "__origin__", None) is frozenset:
            data[field].sort()
    if settings.recognition and data["recognition"]["designated_business_cross"] is not None:
        data["recognition"]["designated_business_cross"].sort()
    if settings.draft_roadmap:
        data["draft_roadmap"]["settings"] = request_document(settings.draft_roadmap.settings)
    review_state = {key: row.review_score for key, row in ctx.options.items()} if settings.review_priority else None
    return digest({"profile_id": str(profile_id), **ctx.signature, "settings": data, "review_state": review_state})


def with_version(result, profile_id, ctx, settings, started):
    return {**result, "profile_id": str(profile_id), "input_version": signature(profile_id, ctx, settings),
            "roadmap_id": str(settings.roadmap_id) if settings.roadmap_id else None,
            "draft_roadmap_id": settings.draft_roadmap.plan_id if settings.draft_roadmap else None,
            "request_processing_ms": round((perf_counter() - started) * 1000, 2)}


def check_optimization(ctx):
    try:
        return generate_timetable(ctx)
    except ModuleNotFoundError as exc:
        if exc.name == "ortools":
            raise StoreError(503, "planning_dependency_unavailable") from exc
        raise


def saved_filter(profile_id, saved_id):
    return f"{SAVED}?profile_id=eq.{profile_id}&id=eq.{saved_id}"


def get_saved(profile_id, saved_id, bearer, store):
    data = store.request("GET", saved_filter(profile_id, saved_id), bearer=bearer)
    if not data:
        raise StoreError(404, "record_not_found")
    return data[0]


def mark_stale(saved, ctx):
    reasons = [reason for key, reason in VERSION_REASONS.items() if saved[key] != ctx.signature[key]]
    return {**saved, "needs_revalidation": bool(reasons), "revalidation_reasons": reasons}


@router.get("/candidates")
def candidates(profile_id: UUID, term: TimetableTerm, bearer: Bearer, store: Store):
    owner_profile(profile_id, bearer, store)
    rows, scope = term_catalogue(store, term)
    return response(encoded({"term": scope, "sections": [section_output(option_from_section(row)) for row in rows]}))


@router.post("/preview")
def preview(profile_id: UUID, settings: PersonalTimetableRequest, bearer: Bearer, store: Store):
    started = perf_counter()
    profile = owner_profile(profile_id, bearer, store, registration=True)
    ctx = sources(profile_id, profile, settings, bearer, store)
    return response(encoded(with_version(check_optimization(ctx), profile_id, ctx, settings, started)))


@router.post("/validate")
def validate(profile_id: UUID, payload: Selection, bearer: Bearer, store: Store):
    started = perf_counter()
    profile = owner_profile(profile_id, bearer, store, registration=True)
    ctx = sources(profile_id, profile, payload.settings, bearer, store)
    checked = validate_timetable(ctx, list(map(str, payload.section_ids)))
    return response(encoded(with_version(checked, profile_id, ctx, payload.settings, started)))


@router.post("")
def save(profile_id: UUID, payload: SaveTimetable, bearer: Bearer, store: Store):
    profile = owner_profile(profile_id, bearer, store, registration=True)
    ctx = sources(profile_id, profile, payload.settings, bearer, store)
    if payload.input_version != signature(profile_id, ctx, payload.settings):
        raise StoreError(409, "timetable_inputs_changed")
    ids = list(map(str, payload.section_ids))
    plan = validate_timetable(ctx, ids)
    if not ids or plan["status"] not in RETURNABLE:
        raise StoreError(422, "timetable_not_saveable")
    if payload.supersedes_id:
        get_saved(profile_id, payload.supersedes_id, bearer, store)
    plan.pop("review_summary", None)
    for section in plan["sections"]:
        section.pop("review_score", None)
    stored_settings = payload.settings.model_copy(update={"review_weights": ctx.settings.review_weights})
    row = {"profile_id": str(profile_id), "term": payload.settings.term, **ctx.signature,
           "rule_version": plan["rule_version"], "settings": stored_settings.model_dump(mode="json"), "plan": plan,
           "source_roadmap_id": str(payload.settings.roadmap_id) if payload.settings.roadmap_id else None,
           "supersedes_id": str(payload.supersedes_id) if payload.supersedes_id else None}
    saved = store.request("POST", SAVED, bearer=bearer, data=encoded(row))[0]
    return response(mark_stale(saved, ctx), status=201)


def current_saved(profile_id, profile, row, bearer, store):
    settings = PersonalTimetableRequest.model_validate(row["settings"])
    try:
        return settings, sources(profile_id, profile, settings, bearer, store), None
    except StoreError as exc:
        if exc.code not in {"linked_roadmap_not_found", "roadmap_preview_changed"}:
            raise
        return settings, None, exc.code


@router.get("")
def list_saved(profile_id: UUID, bearer: Bearer, store: Store):
    profile = owner_profile(profile_id, bearer, store, registration=True)
    rows = store.request("GET", f"{SAVED}?profile_id=eq.{profile_id}&order=created_at.desc,id&limit=30", bearer=bearer)
    results = []
    contexts = {}
    for row in rows:
        key = digest(row["settings"])
        if key not in contexts:
            contexts[key] = current_saved(profile_id, profile, row, bearer, store)
        _, ctx, missing = contexts[key]
        results.append(mark_stale(row, ctx) if not missing else
                       {**row, "needs_revalidation": True, "revalidation_reasons": [missing]})
    return response(encoded(results))


@router.post("/{saved_id}/revalidate")
def revalidate(profile_id: UUID, saved_id: UUID, bearer: Bearer, store: Store):
    started = perf_counter()
    row = get_saved(profile_id, saved_id, bearer, store)
    profile = owner_profile(profile_id, bearer, store, registration=True)
    settings, ctx, missing = current_saved(profile_id, profile, row, bearer, store)
    if missing:
        return response({"status": "INDETERMINATE", "needs_revalidation": True, "revalidation_reasons": [missing]})
    checked = validate_timetable(ctx, row["plan"]["selected_ids"])
    staleness = mark_stale(row, ctx)
    checked.update({key: staleness[key] for key in ("needs_revalidation", "revalidation_reasons")})
    if checked["status"] == "INFEASIBLE":
        checked["replacement_search"] = with_version(check_optimization(ctx), profile_id, ctx, settings, started)
    return response(encoded(with_version(checked, profile_id, ctx, settings, started)))


@router.delete("/{saved_id}")
def delete(profile_id: UUID, saved_id: UUID, bearer: Bearer, store: Store):
    rows = store.request("DELETE", saved_filter(profile_id, saved_id) + "&select=id", bearer=bearer)
    if not rows:
        raise StoreError(404, "record_not_found")
    return response({"deleted": True})
