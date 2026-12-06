"""Read approved course evidence and manage owner-scoped recommendation weights."""

from itertools import combinations
from time import perf_counter
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from apps.api.catalogue_routes import CatalogueQuery, read_catalogue
from apps.api.personal_roadmap_routes import encoded, owner_profile
from apps.api.personal_timetable import build_context, pair_violations, section_output
from apps.api.recommendation import normalized_weights
from apps.api.review_catalog import (
    EvidenceIndex,
    load_evidence,
    rank_key,
    stored_weights,
    syllabus_facts,
)
from apps.api.review_evidence import PRESETS, Course, ReviewWeights, Term
from apps.api.student_routes import Bearer, Store, response
from apps.api.student_store import StoreError
from apps.api.timetable_inputs import PersonalTimetableRequest, term_catalogue

router = APIRouter()
OWNER = "/v1/student/profiles/{profile_id}/recommendations"


class RankRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    settings: PersonalTimetableRequest
    weights: ReviewWeights | None = None
    existing_sections: list[UUID] = Field(default_factory=list, max_length=24)
    codes: set[Course] = Field(default_factory=set, max_length=75)


def weight_document(weights):
    values = weights.model_dump()
    return {"weights": values, "applied_weights": normalized_weights(values), "presets": PRESETS}


@router.get(f"{OWNER}/weights")
def weights(profile_id: UUID, bearer: Bearer, store: Store):
    owner_profile(profile_id, bearer, store)
    return response(weight_document(stored_weights(profile_id, bearer, store)))


@router.put(f"{OWNER}/weights")
def save_weights(profile_id: UUID, values: ReviewWeights, bearer: Bearer, store: Store):
    owner_profile(profile_id, bearer, store)
    data = {"target_profile": str(profile_id), **{f"{name}_weight": value for name, value in values.model_dump().items()}}
    result = store.request("POST", "/rest/v1/rpc/save_student_review_weights", bearer=bearer, data=data)
    return response(weight_document(ReviewWeights.model_validate(result)))


@router.get("/v1/catalog/courses/{code}/reviews")
def course_reviews(code: Course, term: Term, store: Store, instructor: str | None = Query(default=None, max_length=100)):
    rows = read_catalogue(store, "courses", CatalogueQuery(q=code, limit=10))["items"]
    if not any(item["course_code"] == code for item in rows):
        raise StoreError(404, "course_not_found")
    sections = read_catalogue(store, "sections", CatalogueQuery(term=term, limit=200, history=True), code=code)["items"]
    evidence = EvidenceIndex(load_evidence(store, term))
    return response(encoded({"course": evidence.score(code, term, instructor=instructor),
                             "sections": [{"section_id": row["id"], "evaluation": evidence.score(code, term, section=row),
                                           "operations": syllabus_facts(row)} for row in sections
                                          if row["eligible_for_selection"]]}))


@router.post(f"{OWNER}/rank")
def rank(profile_id: UUID, payload: RankRequest, bearer: Bearer, store: Store):
    started = perf_counter()
    profile = owner_profile(profile_id, bearer, store)
    options = payload.settings
    if options.roadmap_id or options.draft_roadmap:
        raise StoreError(422, "use_timetable_for_linked_roadmap")
    weights = payload.weights or stored_weights(profile_id, bearer, store)
    rows, scope = term_catalogue(store, options.term)
    evidence = EvidenceIndex(load_evidence(store, options.term))
    context = build_context(profile, rows, scope, options)
    ids = {str(value) for value in payload.existing_sections} | context.required_sections
    if not ids.issubset(context.options):
        raise StoreError(422, "unknown_existing_section")
    existing = [context.options[key] for key in sorted(ids)]
    remaining = context.term_cap["effective"] - sum(item.section.credits for item in existing)
    existing_conflicts = [issue for first, second in combinations(existing, 2)
                          for issue in pair_violations(first, second, options)]
    existing_conflicts.extend({"sections": [key], "code": reason} for key in sorted(ids)
                              for reason in context.excluded[key])
    if remaining < 0:
        existing_conflicts.append({"sections": sorted(ids), "code": "credit_limit"})
    if existing_conflicts:
        return response(encoded({"term": scope, **weight_document(weights), "items": [], "excluded": [],
                                 "evidence_available": False, "existing_conflicts": existing_conflicts}))
    results, exclusions = [], []
    for key, item in context.options.items():
        if payload.codes and item.section.course not in payload.codes:
            continue
        reasons = context.excluded[key].copy()
        if item.section.credits > remaining and key not in ids:
            reasons.append("credit_limit")
        for chosen in existing:
            if chosen.section.id != key:
                reasons.extend(issue["code"] for issue in pair_violations(chosen, item, options))
        if reasons:
            exclusions.append({"section_id": key, "course_code": item.section.course, "reasons": sorted(set(reasons))})
            continue
        results.append({"section_id": key, "course_code": item.section.course, "section": section_output(item),
                        "required": item.section.course in context.required or key in ids,
                        "academic_contribution": {"major_credit_candidate": item.major_units / 100,
                                                  "recognized_requirements": item.audit_units},
                        "operations": syllabus_facts(item.row),
                        "evaluation": evidence.score(item.section.course, options.term, weights.model_dump(),
                                                     section=item.row)})
    results.sort(key=lambda row: (not row["required"], *rank_key(row)))
    return response(encoded({"term": scope, **weight_document(weights), "items": results, "excluded": exclusions,
                             "evidence_available": any(item["evaluation"]["observed_score"] is not None for item in results),
                             "elapsed_ms": round(1000 * (perf_counter() - started), 2)}))
