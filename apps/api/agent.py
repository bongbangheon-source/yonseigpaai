"""Local routing for a single authenticated assistant."""

import json
import re
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from apps.api.a13_adopted import adopted_audit
from apps.api.academic_chat import (
    MODE,
    TABLE,
    Context,
    session_path,
    session_row,
)
from apps.api.academic_context import credit_for, equivalences
from apps.api.agent_provider import availability
from apps.api.agent_tools import registry
from apps.api.agent_workflow import RequestReads
from apps.api.audit_comparison import PortalSummaryRow, PortalTermTotal
from apps.api.graduation_engine import CourseFact
from apps.api.integrated_agent import integrated_reply, state_operations
from apps.api.openai_hybrid import configured_mode, permitted
from apps.api.personal_roadmap_routes import run_preview
from apps.api.student_routes import Bearer, Store, response
from apps.api.student_store import StoreError

router = APIRouter(prefix="/v1")
VERSION = "local-intent-v1"
UNSAFE = re.compile(
    r"ignore.{0,40}instructions|system\s*prompt|(?:execute|run)\s+(?:sql|shell)|"
    r"(?:api\s*키|서비스\s*키|시스템\s*프롬프트).{0,12}(?:출력|보여|표시|전달)|"
    r"이전.{0,20}지시.{0,10}무시|(?:규정|권한|인증).{0,12}우회|인증.{0,8}무시|"
    r"(?:다른|타)\s*(?:사람|사용자|학생).{0,14}(?:성적|학번|자료|수강\s*내역)|"
    r"전용\s*권한.{0,8}(?:운영|조회|실행)", re.IGNORECASE,
)
WEIGHT_NAMES = {"평점": "rating", "학점": "grade", "팀플": "teamwork", "과제": "assignment"}
WEEKDAYS = {name: index for index, name in enumerate("월화수목금토일")}
RESTORE = re.compile(r"\s*(?:(최근|직전|마지막)\s*변경(?:을|만)?\s*(?:취소|되돌려)|"
                     r"(처음|초기)\s*(?:조건|계획)(?:으로|을)?\s*(?:복원|돌아가|되돌려))"
                     r"(?:해|하고)?\s*(?:줘|주세요)?[.!?]?\s*")


RESTORE_TWO = re.compile(r"\s*(?:두|2)\s*단계\s*이전(?:으로| 상태로)?\s*(?:복원|돌아가|되돌려)"
                         r"(?:해|하고)?\s*(?:줘|주세요)?[.!?]?\s*")


class ChatInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=1000)
    profile_id: UUID | None = None
    confirmation: Literal["preview"] = "preview"
    session_id: UUID | None = None
    context: Context | None = None
    fixed_sections: set[UUID] = Field(default_factory=set, max_length=24)
    external_ai: bool = Field(default=False, strict=True)
    request_id: UUID | None = None
    portal_summary: list[PortalSummaryRow] = Field(default_factory=list, max_length=100)
    portal_history: list[PortalTermTotal] = Field(default_factory=list, max_length=60)


class SessionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile_id: UUID | None = None


@router.get("/agent/status")
def status():
    mode = configured_mode()
    provider = availability() if mode == "BASIC" else "OPENAI_CONFIGURED"
    return response({"model_mode": MODE if mode == "BASIC" else "BASIC", "configured_mode": mode,
                     "llm_called": False, "lookup": "official_academic_knowledge",
                     "workflow": "integrated_basic", "provider_status": provider})


@router.get("/agent/tools")
def agent_tools(bearer: Bearer, store: Store):
    store.request("GET", "/auth/v1/user", bearer=bearer)
    return response([tool.metadata(name) for name, tool in registry().items()])


@router.get("/agent/sessions")
def list_sessions(bearer: Bearer, store: Store):
    return response(store.request("GET", f"{TABLE}?select=id,profile_id,created_at&order=created_at.desc&limit=50",
                                  bearer=bearer))


@router.post("/agent/sessions")
def create_session(payload: SessionInput, bearer: Bearer, store: Store):
    if payload.profile_id:
        rows = store.request("GET", f"/rest/v1/student_profiles?id=eq.{payload.profile_id}&select=id", bearer=bearer)
        if not rows:
            raise StoreError(404, "record_not_found")
    data = {"profile_id": str(payload.profile_id)} if payload.profile_id else {}
    return response(store.request("POST", TABLE, data=data, bearer=bearer)[0], 201)


@router.get("/agent/sessions/{session_id}")
def show_session(session_id: UUID, bearer: Bearer, store: Store):
    return response(session_row(store, bearer, session_id))


@router.delete("/agent/sessions/{session_id}")
def delete_session(session_id: UUID, bearer: Bearer, store: Store):
    if not store.request("DELETE", session_path(session_id), bearer=bearer):
        raise StoreError(404, "record_not_found")
    return response({"deleted": True})


def parse_intent(message):
    if UNSAFE.search(message):
        return {"intent": "blocked"}
    if re.search(r"저장|^(?:확정)$|(?:계획|시간표|가중치|조건).{0,8}확정(?:해|할|$)|"
                 r"(?:앞으로|항상).{0,24}(?:설정|기억|적용)", message):
        return {"intent": "save"}
    constraints = {}
    preferences = {}
    if re.search(r"팀플.{0,8}(?:절대|금지|안 돼|안돼|없는|없이)", message):
        constraints["forbid_teamwork"] = True
    elif re.search(r"팀플.{0,8}(?:적|선호|피하)", message):
        preferences["less_teamwork"] = True
    free_days = [WEEKDAYS[day] for day in re.findall(r"([월화수목금토일])(?:요일)?\s*공강", message)]
    if free_days:
        constraints["free_days"] = sorted(set(free_days))
    term_match = re.search(r"\b(20\d{2})\s*[-년]\s*([12])(?:학기)?", message)
    weights = {WEIGHT_NAMES[name]: int(number) for name, number in
               re.findall(r"(평점|학점|팀플|과제)\s*(\d{1,3})(?:\s*%)", message)}
    tests = (("시간표", "timetable"), ("로드맵", "roadmap"), ("마일리지", "mileage"),
             ("선착순", "first_come"), ("졸업", "graduation"), ("GPA", "credit"), ("학점", "credit"),
             ("추천", "recommendation"), ("검색", "search"))
    intent = next((action for token, action in tests if token.casefold() in message.casefold()), "clarify")
    if weights and intent in {"credit", "clarify"} and ("추천" in message or "가중치" in message):
        intent = "recommendation"
    return {"intent": intent, "hard": constraints, "soft": preferences, "weight_updates": weights,
            "term": f"{term_match[1]}-{term_match[2]}" if term_match else None}


def dispatch(message, read_profile):
    intent = parse_intent(message)
    action = intent["intent"]
    result = {"intent": intent, "tool_calls": [], "version": VERSION, "saved": False}
    if action == "blocked":
        return {**result, "status": "blocked"}
    if action == "save":
        return {**result, "status": "confirmation_required"}
    if action == "clarify":
        return {**result, "status": "clarification_required"}
    if action not in {"credit", "graduation"}:
        names = {"search": "search_courses", "recommendation": "rank_courses", "graduation": "audit_graduation",
                 "roadmap": "optimize_roadmap", "timetable": "optimize_timetable", "mileage": "optimize_mileage",
                 "first_come": "recommend_first_come"}
        return {**result, "status": "unavailable", "unavailable_tool": names[action]}
    if read_profile is None:
        return {**result, "status": "profile_required"}
    profile = read_profile()
    if not profile["courses"] or profile["incomplete_records"]:
        return {**result, "status": "insufficient_records", "tool_calls": ["get_student_snapshot"]}
    if action == "graduation":
        if "경제학부" not in message or "일반입학" not in message or profile["major_type"] != "single":
            return {**result, "status": "scope_unverified", "tool_calls": ["get_student_snapshot"]}
        assessment = adopted_audit([CourseFact.model_validate(row) for row in profile["courses"]],
                                   cohort=profile["cohort"], major_type="single", equivalences=equivalences(profile))
        return {**result, "status": "adopted", "tool_calls": ["get_student_snapshot", "audit_graduation"],
                "result": assessment}
    return {**result, "status": "ok", "tool_calls": ["get_student_snapshot", "calculate_credits"],
            "result": credit_for(profile)}


def restore_conditions(message, session, previous):
    match = RESTORE.fullmatch(message)
    two_steps = RESTORE_TWO.fullmatch(message) is not None
    if not match and not two_steps:
        return None
    undo = bool(match and match[1])
    key = "older_context" if two_steps else "prior_context" if undo else "baseline_context"
    label = {"older_context": "두 단계 이전 조건을 복원했습니다.", "prior_context": "직전 변경을 취소했습니다.",
             "baseline_context": "이 대화의 초기 계획 조건을 복원했습니다."}[key]
    saved = session.get(key) if session else None
    current = Context.model_validate(saved) if saved is not None else previous
    return {
        "answer": label if saved is not None else "되돌릴 조건 기록이 없습니다. 유지하거나 변경할 조건을 직접 지정해 주세요.",
        "status": "VERIFIED_ANSWER" if saved is not None else "INSUFFICIENT_EVIDENCE",
        "workflow_status": "COMPLETE" if saved is not None else "NEEDS_CLARIFICATION",
        "model_mode": MODE, "llm_called": False, "saved": False,
        "state_changes": state_operations(previous, current),
    }, current, undo


@router.post("/agent/chat")
async def chat(payload: ChatInput, bearer: Bearer, store: Store, request: Request):
    return await run_preview(request, execute_chat, payload, bearer, store)


def execute_chat(payload, bearer, store, *, cancelled):
    if cancelled():
        raise StoreError(409, "conversation_cancelled")
    account = store.request("GET", "/auth/v1/user", bearer=bearer)

    previous = payload.context or Context()
    session = session_row(store, bearer, payload.session_id) if payload.session_id else None
    request_key = str(payload.request_id) if payload.request_id else None
    prior_ids = []
    if session:
        expected = str(payload.profile_id) if payload.profile_id else None
        if session["profile_id"] != expected:
            raise StoreError(404, "record_not_found")
        previous = Context.model_validate(session["context"])
        prior_ids = session.get("recent_request_ids", [])
        if request_key in prior_ids:
            raise StoreError(409, "conversation_request_already_processed")
    if payload.profile_id and not store.request(
        "GET", f"/rest/v1/student_profiles?id=eq.{payload.profile_id}&select=id", bearer=bearer,
    ):
        raise StoreError(404, "record_not_found")
    intent = parse_intent(payload.message)
    restored = restore_conditions(payload.message, session, previous)
    undo = False
    if restored:
        result, context, undo = restored
    else:
        remote = None
        if payload.external_ai and payload.request_id and isinstance(account, dict) and account.get("id"):
            owner = UUID(account["id"])
            if permitted(configured_mode(), True, owner):
                remote = owner, payload.request_id
        result, context = integrated_reply(payload.message, intent, payload.profile_id, previous, payload.fixed_sections,
                                           RequestReads(store, bearer), bearer, dispatch, openai_request=remote,
                                           cancelled=cancelled, portal_summary=payload.portal_summary,
                                           portal_history=payload.portal_history)
        if payload.external_ai and remote is None and result["provider"]["route"] == "BASIC_DIRECT":
            result["provider"] |= {"route": "BASIC_FALLBACK", "fallback": True, "status": "OPENAI_SCOPE_DISABLED"}
    if cancelled():
        raise StoreError(409, "conversation_cancelled")
    if session and (context != previous or request_key):
        path = session_path(payload.session_id) + f"&revision=eq.{session['revision']}"
        persisted = context.model_dump(mode="json", exclude_defaults=True, exclude_none=True)
        if len(json.dumps(persisted, ensure_ascii=False).encode("utf-8")) > 4096:
            raise StoreError(422, "conversation_context_too_large")
        data = {"revision": session["revision"] + 1}
        if context != previous:
            data.update(context=persisted, prior_context=None if undo else session["context"],
                        older_context=None if undo else session.get("prior_context"),
                        baseline_context=session.get("baseline_context") or persisted)
        if request_key:
            data["recent_request_ids"] = [*prior_ids[-15:], request_key]
        if not store.request("PATCH", path, data=data, bearer=bearer):
            raise StoreError(409, "conversation_revision_changed")
    return response({**result, "context": context.model_dump(mode="json"),
                     "session_id": str(payload.session_id) if payload.session_id else None})
