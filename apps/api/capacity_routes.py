"""Public projections of official capacity and physical room evidence."""

from collections import defaultdict
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Path, Query

from apps.api.capacity import room_capacity, section_capacity
from apps.api.catalogue_routes import CODE, TERM
from apps.api.student_routes import Store, response
from apps.api.student_store import StoreError

router = APIRouter(prefix="/v1/catalog")


def capacity_records(store, *, code=None, section=None, room=None, campus=None, term=None):
    return store.request("POST", "/rest/v1/rpc/query_yonsei_capacity", data={
        "requested_course": code, "requested_section": str(section) if section else None,
        "requested_room": room, "requested_campus": campus, "requested_term": term,
    })


def course_capacity(store, code, term=None):
    records = capacity_records(store, code=code, term=term)
    return {"items": [section_capacity(row) for row in records["items"]],
            "notices": records.get("notices", []), "term": term}


@router.get("/courses/{code}/capacity")
def course_capacity_route(code: Annotated[str, Path(pattern=CODE)], store: Store,
                          term: Annotated[str | None, Query(pattern=TERM)] = None):
    return response(course_capacity(store, code, term))


@router.get("/sections/{section_id}/capacity")
def section_capacity_route(section_id: UUID, store: Store):
    rows = capacity_records(store, section=section_id)["items"]
    if not rows:
        raise StoreError(404, "section_not_found")
    return response(section_capacity(rows[0]))


@router.get("/rooms")
def rooms(store: Store, q: Annotated[str, Query(min_length=1, max_length=60)],
          campus: Literal["sinchon", "international"] | None = None):
    if not q.strip():
        raise StoreError(422, "room_query_required")
    grouped = defaultdict(list)
    for row in capacity_records(store, room=q.strip(), campus=campus)["rooms"]:
        grouped[row["campus"], row["room"]].append(row)
    return response([{"campus": region, "room": room, **room_capacity(rows)}
                     for (region, room), rows in sorted(grouped.items())])
