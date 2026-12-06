"""Authenticated academic-history upload and explicit confirmation."""

import logging
import re
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from urllib.parse import urlencode
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)
from starlette.concurrency import run_in_threadpool

from apps.api.student_import_csv import (
    COLUMNS,
    MAX_BYTES,
    MAX_ROWS,
    OPTIONAL_COLUMNS,
    ImportFileError,
    review_record,
)
from apps.api.student_import_files import MIME_TYPES, parse_upload
from apps.api.student_store import StoreError, StudentStore

router = APIRouter(prefix="/v1")


PlanningDay = Annotated[int, Field(ge=0, le=6)]
PREFERENCE_COLUMNS = ("admission_year,admission_semester,target_term,preferred_credits,preferred_campus,"
                      "default_free_days,default_preferred_free_days,default_avoid_morning,updated_at")


class PlanningPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    admission_semester: Literal[1, 2] | None = None
    target_term: str | None = Field(default=None, pattern=r"^20\d{2}-[12]$")
    preferred_credits: Decimal | None = Field(default=None, ge=0, le=30, decimal_places=2)
    preferred_campus: Literal["sinchon", "international"] | None = None
    default_free_days: frozenset[PlanningDay] = Field(default_factory=frozenset, max_length=7)
    default_preferred_free_days: frozenset[PlanningDay] = Field(default_factory=frozenset, max_length=7)
    default_avoid_morning: bool = False

    @model_validator(mode="after")
    def consistent_days(self):
        if self.default_free_days & self.default_preferred_free_days:
            raise ValueError("planning_days_overlap")
        return self


class UpdatePlanningPreferences(PlanningPreferences):
    revision: AwareDatetime


class ProfileSetup(PlanningPreferences):
    admission_year: int = Field(ge=2023, le=2100)
    progression_year: int = Field(ge=1, le=6)
    major_type: Literal["single", "double", "minor", "transfer"]


class EditedRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_row: int = Field(ge=0, le=100_000)
    term: str
    course_code: str
    course_name: str
    credits: str
    grade: str | None = None
    status: str
    category: str | None = None
    attempt_no: int | None = None
    retake_mode: Literal["counted", "exception"] | None = None
    previous_grade_finalized: bool | None = None


class Confirmation(BaseModel):
    records: list[EditedRecord] = Field(min_length=1, max_length=MAX_ROWS)
    certificates: dict[Literal["rc", "english"], bool] = Field(default_factory=dict)


def response(data, status=200):
    return JSONResponse({"data": data, "request_id": str(uuid4())}, status_code=status,
                        headers={"Cache-Control": "no-store"})


def error(status, code):
    return JSONResponse({"code": code, "message": code, "field": None, "request_id": str(uuid4())},
                        status_code=status, headers={"Cache-Control": "no-store"})


def bearer_token(authorization: Annotated[str | None, Header()] = None):
    if not authorization or not re.fullmatch(r"Bearer [A-Za-z0-9_.-]{20,4096}", authorization):
        raise StoreError(401, "authentication_required")
    return authorization


Bearer = Annotated[str, Depends(bearer_token)]
Store = Annotated[StudentStore, Depends(StudentStore)]


def serialize(record):
    values = asdict(record)
    for name in ("retake_mode", "previous_grade_finalized"):
        if values[name] is None:
            values.pop(name)
    return jsonable_encoder(values, custom_encoder={type(record.credits): str})


@router.get("/student/profiles")
def profiles(bearer: Bearer, store: Store):
    return response(store.request("GET", "/rest/v1/student_profiles"
                                  "?select=id,admission_year,progression_year,major_type,updated_at", bearer=bearer))


def check_preference_term(values, admission_year):
    if values.target_term and values.target_term < f"{admission_year}-{values.admission_semester or 1}":
        raise StoreError(422, "profile_target_before_admission")


def preferences_result(row):
    return {"revision": row["updated_at"], **{key: row[key] for key in PlanningPreferences.model_fields}}


def preference_path(profile_id):
    return f"/rest/v1/student_profiles?id=eq.{profile_id}&select={PREFERENCE_COLUMNS}"


def preference_row(store, bearer, profile_id):
    rows = store.request("GET", preference_path(profile_id), bearer=bearer)
    if not rows:
        raise StoreError(404, "record_not_found")
    return rows[0]


@router.get("/student/profiles/{profile_id}/planning-preferences")
def planning_preferences(profile_id: UUID, bearer: Bearer, store: Store):
    return response(preferences_result(preference_row(store, bearer, profile_id)))


@router.put("/student/profiles/{profile_id}/planning-preferences")
def save_planning_preferences(profile_id: UUID, payload: UpdatePlanningPreferences, bearer: Bearer, store: Store):
    current = preference_row(store, bearer, profile_id)
    check_preference_term(payload, current["admission_year"])
    data = payload.model_dump(mode="json", exclude={"revision"})
    query = urlencode({"updated_at": f"eq.{payload.revision.isoformat()}"})
    rows = store.request("PATCH", f"{preference_path(profile_id)}&{query}", bearer=bearer, data=data)
    if not rows:
        raise StoreError(409, "preferences_changed")
    return response(preferences_result(rows[0]))


@router.post("/student/profiles")
def create_profile(payload: ProfileSetup, bearer: Bearer, store: Store):
    check_preference_term(payload, payload.admission_year)
    user = store.request("GET", "/auth/v1/user", bearer=bearer)
    existing = store.request("GET", "/rest/v1/student_profiles?select=id", bearer=bearer)
    if existing:
        raise StoreError(409, "profile_already_exists")
    university = store.request("GET", "/rest/v1/universities?code=eq.YONSEI&select=id", bearer=bearer)
    if not university:
        raise StoreError(503, "profile_scope_unavailable")
    institution = university[0]["id"]
    department = store.request("GET", f"/rest/v1/departments?university_id=eq.{institution}&code=eq.ECON&select=id",
                               bearer=bearer)
    term = []
    if payload.target_term:
        year, semester = payload.target_term.split("-")
        term = store.request("GET", f"/rest/v1/terms?university_id=eq.{institution}&year=eq.{year}"
                             f"&semester_code=eq.{semester}&select=id", bearer=bearer)
    rows = store.request("POST", "/rest/v1/student_profiles", bearer=bearer, data={
        "user_id": user["id"], "university_id": institution, "admission_year": payload.admission_year,
        "progression_year": payload.progression_year, "major_type": payload.major_type,
        "primary_department_id": department[0]["id"] if department else None,
        "target_graduation_term_id": term[0]["id"] if term else None,
        **payload.model_dump(mode="json", include=set(PlanningPreferences.model_fields)),
    })
    row = rows[0]
    return response({key: row[key] for key in ("id", "admission_year", "progression_year", "major_type", "updated_at")}
                    | {"target_term_saved": payload.target_term is not None}, 201)


@router.get("/student/snapshot")
def snapshot(profile_id: UUID, bearer: Bearer, store: Store, include_course_names: bool = False):
    return response(snapshot_data(profile_id, bearer, store, include_course_names=include_course_names))


def snapshot_data(profile_id, bearer, store, *, include_course_names=False, roadmap=False, registration=False):
    scope = (",universities(code),departments(code),admission_type,updated_at,"
             "student_majors(major_role,status,departments(code))") if roadmap else ""
    if registration:
        scope += ",progression_year,admission_semester,registration_facts"
    owned = store.request("GET", f"/rest/v1/student_profiles?id=eq.{profile_id}&select=admission_year,major_type{scope}",
                          bearer=bearer)
    if not owned:
        raise StoreError(404, "record_not_found")
    name_column = "course_name_snapshot," if include_course_names else ""
    query = (f"/rest/v1/student_records?profile_id=eq.{profile_id}"
        "&select=id,source_course_code,credits,grade_raw,status,category_raw,attempt_no,retake_group_id,"
        f"excluded_from_credit,excluded_from_gpa,retake_mode,previous_grade_finalized,{name_column}"
        "terms(year,semester_code)&order=id&limit=500")
    rows = []
    for offset in range(0, 2001, 500):
        batch = store.request("GET", f"{query}&offset={offset}", bearer=bearer)
        rows.extend(batch)
        if len(batch) < 500:
            break
    if len(rows) > 2000:
        raise StoreError(422, "too_many_records")
    attempts = []
    incomplete = 0
    for row in rows:
        code, term = row["source_course_code"], row["terms"]
        if (not code or not re.fullmatch(r"[A-Z]{2,8}[0-9]{3,6}", code)
                or not term or term["semester_code"] not in {"1", "2", "3", "4"} or row["credits"] is None):
            incomplete += 1
            continue
        level = re.search(r"[0-9]", code)
        attempts.append({
            "id": row["id"], "course_code": code, "term": f'{term["year"]}-{term["semester_code"]}',
            "credits": str(row["credits"]), "grade": row["grade_raw"], "status": row["status"],
            "category": row["category_raw"], "level": int(level[0]) if level else None,
            "repeatable": row["category_raw"] == "채플",
            "attempt_no": row["attempt_no"], "retake_group": row["retake_group_id"],
            "exclude_credit": row["excluded_from_credit"], "exclude_gpa": row["excluded_from_gpa"],
        })
        if row.get("retake_mode"):
            attempts[-1]["retake"] = row["retake_mode"]
        if row.get("previous_grade_finalized") is not None:
            attempts[-1]["previous_grade_finalized"] = row["previous_grade_finalized"]
        if include_course_names:
            attempts[-1]["course_name"] = row["course_name_snapshot"]
    certificates = store.request(
        "GET", f"/rest/v1/student_certifications?profile_id=eq.{profile_id}&select=certificate_type,value,state",
        bearer=bearer,
    )
    result = {"cohort": owned[0]["admission_year"], "major_type": owned[0]["major_type"],
              "courses": attempts, "incomplete_records": incomplete, "certifications": certificates}
    from apps.api.academic_context import load_curriculum, load_equivalences

    relations = load_equivalences(store, bearer, (row["course_code"] for row in attempts))
    if relations:
        result["equivalences"] = relations
    if roadmap:
        curriculum = load_curriculum(store, bearer, (row["course_code"] for row in attempts))
        if curriculum:
            result["curriculum_evidence"] = curriculum
        revisions = store.request("GET", f"/rest/v1/student_imports?profile_id=eq.{profile_id}"
                                  "&select=id,status,updated_at&order=updated_at.desc,id&limit=1", bearer=bearer)
        result["academic_profile"] = owned[0]
        result["last_import"] = revisions[0] if revisions else None
    return result


class RegistrationFacts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    term: Annotated[str, Field(pattern=r"^20[0-9]{2}-[12]$")]
    academic_status: Literal["enrolled", "leave", "returning", "graduated"] | None = None
    enrolled_terms: Annotated[int, Field(ge=1, le=30)] | None = None
    over_term: bool | None = None
    return_status: Literal["continuing", "returning"] | None = None
    return_approved: bool | None = None
    return_requested: bool | None = None
    return_approved_on: date | None = None
    transcript_complete: bool | None = None


@router.put("/student/profiles/{profile_id}/registration-facts")
def save_registration_facts(profile_id: UUID, payload: RegistrationFacts, bearer: Bearer, store: Store):
    facts = payload.model_dump(mode="json", exclude_none=True)
    updated = store.request("PATCH", f"/rest/v1/student_profiles?id=eq.{profile_id}&select=registration_facts",
                            bearer=bearer, data={"registration_facts": facts})
    if not updated:
        raise StoreError(404, "record_not_found")
    return response(updated[0]["registration_facts"])


MANAGED_IMPORTS = ("storage_object_key=is.null&or=(parser_version.like.student-*-v1,"
                   "parser_version.eq.student-yonsei-pdf-v2,parser_version.eq.student-yonsei-summary-v2)")
IMPORT_PAGE_SIZE = 20
STORAGE_IMPORTS = "/storage/v1/object"
IMPORT_BUCKET = "student-imports"
STAGED_NAME = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
logger = logging.getLogger(__name__)


def owned_import_user(profile_id, bearer, store):
    owned = store.request("GET", f"/rest/v1/student_profiles?id=eq.{profile_id}&select=user_id", bearer=bearer)
    if not owned:
        raise StoreError(404, "record_not_found")
    return UUID(owned[0]["user_id"])


def discard_staged_imports(store, bearer, paths):
    try:
        store.request("DELETE", f"{STORAGE_IMPORTS}/{IMPORT_BUCKET}", bearer=bearer, data={"prefixes": paths})
    except StoreError:
        logger.warning("staged_import_cleanup_pending")


@router.get("/imports/upload-target")
def upload_target(profile_id: UUID, bearer: Bearer, store: Store):
    owner = owned_import_user(profile_id, bearer, store)
    prefix = f"{owner}/staging"
    cutoff = datetime.now(UTC) - timedelta(hours=24)
    try:
        rows = store.request("POST", f"{STORAGE_IMPORTS}/list/{IMPORT_BUCKET}", bearer=bearer, data={
            "prefix": prefix, "limit": 20, "sortBy": {"column": "created_at", "order": "asc"},
        })
        expired = [
            f"{prefix}/{row['name']}" for row in rows
            if STAGED_NAME.fullmatch(row.get("name", "")) and row.get("created_at")
            and datetime.fromisoformat(row["created_at"]) <= cutoff
        ]
        if expired:
            discard_staged_imports(store, bearer, expired)
    except (StoreError, TypeError, ValueError):
        logger.warning("staged_import_cleanup_pending")
    object_id = uuid4()
    return response({
        "origin": store.url.geturl().rstrip("/"), "publishable_key": store.key,
        "bucket": IMPORT_BUCKET, "path": f"{prefix}/{object_id}", "object_id": str(object_id),
    })


class StagedImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    object_id: UUID


@router.post("/imports/staged")
async def analyze_staged_import(profile_id: UUID, payload: StagedImport, request: Request, bearer: Bearer, store: Store):
    owner = await run_in_threadpool(owned_import_user, profile_id, bearer, store)
    path = f"{owner}/staging/{payload.object_id}"
    try:
        content, media = await run_in_threadpool(store.read_staged_import, path, bearer, MAX_BYTES)
        preview = await run_in_threadpool(parse_import, content, media)
        if await request.is_disconnected():
            return error(499, "import_cancelled")
        return response(await run_in_threadpool(save_import_preview, profile_id, bearer, store, media, preview))
    finally:
        await run_in_threadpool(discard_staged_imports, store, bearer, [path])


@router.get("/imports")
def import_history(profile_id: UUID, bearer: Bearer, store: Store, offset: Annotated[int, Query(ge=0)] = 0):
    owned = store.request("GET", f"/rest/v1/student_profiles?id=eq.{profile_id}&select=id", bearer=bearer)
    if not owned:
        raise StoreError(404, "record_not_found")
    rows = store.request(
        "GET", f"/rest/v1/student_imports?profile_id=eq.{profile_id}&{MANAGED_IMPORTS}"
        f"&select=id,file_type,status,created_at,confirmed_at&order=created_at.desc,id.desc"
        f"&offset={offset}&limit={IMPORT_PAGE_SIZE + 1}", bearer=bearer,
    )
    return response({"items": rows[:IMPORT_PAGE_SIZE], "has_more": len(rows) > IMPORT_PAGE_SIZE,
                     "page_size": IMPORT_PAGE_SIZE})


@router.post("/imports")
async def upload(profile_id: UUID, request: Request, bearer: Bearer, store: Store):
    media = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if media not in MIME_TYPES:
        raise StoreError(415, "invalid_content_type")
    owned = await run_in_threadpool(store.request, "GET",
                                   f"/rest/v1/student_profiles?id=eq.{profile_id}&select=id", bearer=bearer)
    if not owned:
        raise StoreError(404, "record_not_found")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BYTES:
            raise StoreError(413, "file_too_large")
        body.extend(chunk)
    return response(await run_in_threadpool(create_import, profile_id, bearer, store, bytes(body), media))


def create_import(profile_id, bearer, store, content, media):
    return save_import_preview(profile_id, bearer, store, media, parse_import(content, media))


def parse_import(content, media):
    if media not in MIME_TYPES:
        raise StoreError(415, "invalid_content_type")
    return parse_upload(content, media)


def save_import_preview(profile_id, bearer, store, media, preview):
    return store.request(
        "POST", "/rest/v1/rpc/create_student_import", bearer=bearer,
        data={"target_profile": str(profile_id), "digest": preview.file_hash, "format": MIME_TYPES[media],
              "version": preview.parser_version, "preview": {
                  "records": [serialize(record) for record in preview.records],
                  "issues": [asdict(issue) for issue in preview.issues],
                  "confidence": "review_required" if preview.issues else "structured",
                  "certificates": dict(preview.certificates),
                  "portal_term_totals": preview.portal_term_totals,
                  "portal_cumulative_totals": preview.portal_cumulative_totals,
                  "portal_audit_rows": preview.portal_audit_rows,
              }},
    )


@router.post("/imports/{import_id}/confirm")
def confirm(import_id: UUID, confirmation: Confirmation, bearer: Bearer, store: Store):
    records = []
    identities = set()
    for row in confirmation.records:
        data = row.model_dump()
        values = {key: str(data[key]) if data[key] is not None else ""
                  for key in COLUMNS | OPTIONAL_COLUMNS}
        record = review_record(row.source_row, values)
        identity = (record.term, record.course_code, record.attempt_no or 1)
        if identity in identities:
            raise ImportFileError("duplicate_review_record")
        identities.add(identity)
        records.append(serialize(record))
    return response(store.request("POST", "/rest/v1/rpc/confirm_student_import", bearer=bearer,
                                  data={"target_import": str(import_id), "reviewed_records": {
                                      "records": records, "certificates": confirmation.certificates,
                                  }}))


@router.delete("/imports/{import_id}")
def delete_import(import_id: UUID, bearer: Bearer, store: Store):
    rows = store.request("DELETE", f"/rest/v1/student_imports?id=eq.{import_id}&{MANAGED_IMPORTS}&select=id",
                         bearer=bearer)
    if not rows:
        raise StoreError(404, "record_not_found")
    return response({"deleted": True})
