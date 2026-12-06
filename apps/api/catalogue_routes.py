"""Read the adopted public catalogue through an explicit database projection."""

import re
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query
from pydantic import BaseModel, ConfigDict, Field

from apps.api.a13_adopted import ROUTE_TYPES, Route, adopted_audit
from apps.api.graduation_engine import CourseFact
from apps.api.student_routes import Store, response
from apps.api.student_store import StoreError
from apps.api.yonsei_timing import (
    EVENING_REFERENCE,
    PERIOD_REFERENCE,
    delivery_kind,
    normalize_meetings,
    period_blocks,
)

router = APIRouter(prefix="/v1/catalog")
TERM = r"^20[0-9]{2}-[12]$"
CODE = r"^[A-Z]{3}[0-9]{4}$"
UNASSIGNED = {"미정", "담당교수미정", "담당교수 미정", "-"}


class CatalogueQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    q: str = Field(default="", max_length=80)
    term: str | None = Field(default=None, pattern=TERM)
    campus: Literal["sinchon", "international"] | None = None
    department: str | None = Field(default=None, pattern=r"^[A-Z0-9_-]{1,32}$")
    professor: str | None = Field(default=None, min_length=1, max_length=80)
    credits: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    level: int | None = Field(default=None, ge=0, le=9)
    history: bool = False
    limit: int = Field(default=100, ge=1, le=200)
    offset: int = Field(default=0, ge=0, le=10000)


def read_catalogue(store, mode, filters, *, code=None):
    return store.request("POST", "/rest/v1/rpc/query_yonsei_catalogue", data={
        "view_name": mode, "search_text": filters.q, "exact_code": code,
        "academic_term": filters.term, "campus_code": filters.campus, "department_code": filters.department,
        "instructor": filters.professor, "requested_credits": filters.credits, "requested_level": filters.level,
        "include_history": filters.history, "page_size": filters.limit, "page_offset": filters.offset,
    })


def section_details(section):
    raw_teachers = section["instructors"] or ""
    teachers = tuple(dict.fromkeys(part.strip() for part in re.split(r"[,/·\n]", raw_teachers)
                                  if part.strip() and part.strip() not in UNASSIGNED))
    delivery = delivery_kind(section["delivery"])
    asynchronous = delivery == "video_free"
    meetings = normalize_meetings(section["meetings"])
    evening = tuple(section.get(field) for field in ("term", "campus", "course_code", "section", "lab")) == (
        "2024-1", "sinchon", "ECO3200", "01", "00")
    blocks = period_blocks(meetings, asynchronous=asynchronous, evening=evening)
    section_state = ("online_video" if asynchronous else "partially_unparsed" if
                     any(item.get("status") == "unresolved" for item in meetings)
                     or any(block["starts_at"] is None for block in blocks)
                     else "observed" if blocks else "unknown")
    instructor_state = ("multiple_listed" if len(teachers) > 1 else "listed" if teachers else
                        "not_assigned" if raw_teachers.strip() in UNASSIGNED else "unknown")
    return {**section, "meetings": meetings, "delivery_state": delivery,
            "instructor_names": teachers, "instructor_state": instructor_state,
            "meeting_blocks": blocks, "schedule_state": section_state,
            "time_zone": "Asia/Seoul", "period_source": PERIOD_REFERENCE if blocks and not asynchronous else None,
            "evening_period_source": EVENING_REFERENCE if evening else None}


def requirement_preview(course, sections, cohort, route):
    basis = next((row for row in sections if row["status"] == "open" and row["evidence"] == "verified"), None)
    if basis is None:
        return {"state": "unknown", "source": "A13", "cohort": cohort, "route": route, "rules": []}
    attempt = CourseFact(id="catalogue-preview", course_code=course["course_code"], term=basis["term"],
                         credits=basis["credits"], grade="P", status="completed",
                         category=basis["category"], level=course["level"])
    report = adopted_audit([attempt], cohort=cohort, major_type=ROUTE_TYPES[route], route=route, include_trace=True)
    trace = next(iter(report.get("credit_trace", [])), {})
    code = course["course_code"]
    limits = [row for row in report.get("recognition_limits", [])
              if any(code in row.get(field, ()) for field in ("codes", "inbound_codes", "outbound_codes"))]
    return {"state": "conditional_preview" if trace else "unknown", "source": "A13", "cohort": cohort,
            "route": route, "rule_version": report.get("rule_version"), "section_id": basis["id"],
            "term": basis["term"], "normalized_category": trace.get("normalized_category"),
            "rules": trace.get("rules", []), "recognitions": trace.get("recognitions", []), "limits": limits}


@router.get("/courses")
def courses(filters: Annotated[CatalogueQuery, Query()], store: Store):
    return response(read_catalogue(store, "courses", filters))


@router.get("/sections")
def sections(filters: Annotated[CatalogueQuery, Query()], store: Store):
    catalogue = read_catalogue(store, "sections", filters)
    return response({**catalogue, "items": [section_details(item) for item in catalogue["items"]]})


@router.get("/courses/{code}")
def course_detail(code: Annotated[str, Path(pattern=CODE)], store: Store,
                  cohort: Annotated[int | None, Query(ge=1900, le=2100)] = None,
                  route: Route = "regular_single", term: Annotated[str | None, Query(pattern=TERM)] = None,
                  limit: Annotated[int, Query(ge=1, le=200)] = 100,
                  offset: Annotated[int, Query(ge=0, le=10000)] = 0):
    result = read_catalogue(store, "courses", CatalogueQuery(limit=1), code=code)
    if not result["items"]:
        raise StoreError(404, "course_not_found")
    course = result["items"][0]
    history = read_catalogue(store, "sections", CatalogueQuery(history=True, term=term, limit=limit, offset=offset),
                             code=code)
    offerings = [section_details(item) for item in history["items"]]
    review = requirement_preview(course, offerings, cohort, route) if cohort is not None else None
    return response({**history, "course": course, "items": offerings, "requirement_preview": review,
                     "prerequisites": {"state": "unknown"}, "course_equivalences": {"state": "unknown"},
                     "reviews": {"state": "not_available", "score": None}})
