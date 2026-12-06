"""Read official mileage observations and applicable public registration rules."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Path, Query

from apps.api.catalogue_routes import CODE, TERM
from apps.api.mileage_history import aggregate_terms, analyze_section
from apps.api.student_routes import Store, response
from apps.api.student_store import StoreError
from apps.api.yonsei_enrollment_policy import public_mileage_rules

router = APIRouter(prefix="/v1/catalog")
Campus = Literal["sinchon", "international"]


def mileage_records(store, *, code=None, section_id=None, term=None, campus=None):
    return store.request("POST", "/rest/v1/rpc/query_yonsei_mileage", data={
        "requested_course": code, "requested_section": str(section_id) if section_id else None,
        "requested_term": term, "requested_campus": campus,
    })


def mileage_batch(store, codes):
    return store.request("POST", "/rest/v1/rpc/query_yonsei_mileage_batch", data={"requested_courses": sorted(set(codes))})


def course_mileage(store, code, term=None, campus=None):
    items = [analyze_section(row) for row in mileage_records(store, code=code, term=term, campus=campus)]
    return {"course_code": code, "term": term, "items": items, "trends": aggregate_terms(items),
            "recency_weight": None, "professor_identity_status": "unverified"}


@router.get("/courses/{code}/mileage")
def mileage_course_route(code: Annotated[str, Path(pattern=CODE)], store: Store,
                         term: Annotated[str | None, Query(pattern=TERM)] = None, campus: Campus | None = None):
    return response(course_mileage(store, code, term, campus))


@router.get("/sections/{section_id}/mileage")
def mileage_section_route(section_id: UUID, store: Store):
    rows = mileage_records(store, section_id=section_id)
    if not rows:
        raise StoreError(404, "section_not_found")
    return response(analyze_section(rows[0]))


@router.get("/mileage/rules")
def mileage_rules_route(term: Annotated[str, Query(pattern=TERM)], campus: Campus = "sinchon",
                        college: Literal["commerce_economics"] | None = None,
                        progression_year: Annotated[int | None, Query(ge=1, le=6)] = None):
    return response(public_mileage_rules(term, campus, college, progression_year))
