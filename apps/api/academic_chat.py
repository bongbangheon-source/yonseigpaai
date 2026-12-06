"""Authenticated single-agent tools for evidence, deterministic answers and previews."""

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from apps.api.a13_adopted import Route
from apps.api.academic_knowledge import CODE as KNOWLEDGE_CODE
from apps.api.academic_knowledge import lookup
from apps.api.capacity_routes import course_capacity
from apps.api.catalogue_routes import (
    CatalogueQuery,
    read_catalogue,
    requirement_preview,
    section_details,
)
from apps.api.freshman_policy import registration_policy
from apps.api.freshman_routes import FreshmanRequest, preview_strategy
from apps.api.mileage_routes import course_mileage
from apps.api.mileage_strategy_routes import (
    MileageRequest,
    Priority,
    Recovery,
    mileage_result,
    recover_result,
)
from apps.api.personal_roadmap_routes import (
    RefineRoadmap,
    compare_saved,
    current_requirements,
    encoded,
    owner_profile,
    preview_for_owner,
    refine_for_owner,
    roadmap_workspace,
    stored_by_id,
    workspace_state,
)
from apps.api.personal_timetable_routes import preview
from apps.api.review_catalog import stored_weights, syllabus_facts
from apps.api.review_evidence import ReviewWeights
from apps.api.review_routes import RankRequest, course_reviews, rank
from apps.api.roadmap_inputs import Code, PersonalRoadmapRequest
from apps.api.student_store import StoreError
from apps.api.timetable_inputs import PersonalTimetableRequest
from apps.api.yonsei_enrollment_policy import public_mileage_rules
from apps.api.yonsei_timing import exam_observations

MODE = "LLM_DISABLED"
DAYS = "월화수목금토일"
COHORT = re.compile(r"(?<!\d)(20\d{2}|\d{2})\s*학번")
TERM = re.compile(r"(?<!\d)(20\d{2})\s*(?:학년도\s*|년\s*|-)\s*([12])(?:학기)?")
ROADMAP_TARGET = re.compile(
    r"(?:졸업\s*목표(?:\s*학기)?|목표\s*(?:졸업\s*)?학기)(?:를|을|는|은|이|가)?\s*[:=]?\s*" + TERM.pattern
)
ROADMAP_START = re.compile(TERM.pattern + r"\s*(?:부터|에\s*시작)")
RULES = re.compile(r"졸업\s*(?:요건|조건|규정)|교양\s*요건|부전공|전공기초|전공필수|전공선택|교차인정|대체과목|[34]000\s*단위")
REVIEW = re.compile(r"강의평|학점(?:을)?\s*잘\s*주|과제.{0,8}적|시험.{0,8}어려|강의\s*스타일|평점")
PLAN = re.compile(r"로드맵|수강계획|\d{1,2}(?:\.\d)?\s*학점.{0,8}(?:들|듣)")
SCHEDULE = re.compile(r"시간표|공강|(?:오전|야간).{0,6}(?:제외|없이)")
ROADMAP_CHANGE = re.compile(r"바꿔|변경|수정|개인화|대안|최대|정확히|\d+\s*학점|부담|제외|고정|공강|조기|먼저|선호|미뤄|추가|유지|해제|취소|초기화|계절\s*학기")
PLAN_ACTIONS = {"roadmap", "timetable", "recommendation", "freshman", "mileage_strategy"}
TABLE = "/rest/v1/agent_sessions"
MILEAGE_NAMES = {
    "경제수학": "ECO1101", "미시경제원론": "ECO1103", "거시경제원론": "ECO1104",
    "미시경제학": "ECO2101", "거시경제학": "ECO2102", "통계학입문": "STA1002",
}
MILEAGE_FOLLOW_UP = re.compile(
    r"배분|필수|반드시|고정|공강|\d+\s*학점|선호|학점\s*잘|실패|대체|합격|더 넣|왜|비교|제외|"
    r"시간표 조건|오전|야간|경쟁|등교|다시 계산|성공")


class Context(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["roadmap", "timetable", "recommendation", "freshman", "mileage_strategy"] | None = None
    term: str | None = Field(None, pattern=r"^20\d{2}-[12]$")
    target_term: str | None = Field(None, pattern=r"^20\d{2}-[12]$")
    roadmap_base_id: UUID | None = None
    roadmap_settings: PersonalRoadmapRequest | None = None
    roadmap_preceding_settings: PersonalRoadmapRequest | None = None
    roadmap_evidence_version: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    roadmap_comparison: dict[Literal["added", "removed", "moved", "before_status", "after_status"], int | str] | None = None
    leave_terms: set[str] = Field(default_factory=set, max_length=12)
    target: float | None = Field(None, ge=0, le=30, allow_inf_nan=False)
    minimum: float | None = Field(None, ge=0, le=30, allow_inf_nan=False)
    maximum: float | None = Field(None, ge=0, le=30, allow_inf_nan=False)
    free_days: set[int] = Field(default_factory=set, max_length=7)
    campus: Literal["sinchon", "international"] | None = None
    route: Route | None = None
    required: set[str] = Field(default_factory=set, max_length=24)
    excluded: set[str] = Field(default_factory=set, max_length=24)
    teamwork: Literal["any", "verified_none", "prefer_less"] = "any"
    morning: bool = False
    earliest_start: int | None = Field(None, ge=0, le=1439)
    latest_end: int | None = Field(None, ge=1, le=1440)
    evening: bool = False
    preserve_sections: bool = False
    weight_updates: dict[Literal["rating", "grade", "teamwork", "assignment"], float] = Field(default_factory=dict)
    freshman_year: Literal[0, 1] = 0
    freshman_failed: set[UUID] = Field(default_factory=set, max_length=24)
    freshman_held: set[UUID] = Field(default_factory=set, max_length=24)
    freshman_order: list[UUID] = Field(default_factory=list, max_length=24)
    freshman_sections: dict[Code, UUID] = Field(default_factory=dict, max_length=24)
    mileage_year: int = Field(default=0, ge=0, le=6)
    mileage_commerce: bool = False
    mileage_strategy: Literal["balanced", "required", "competition", "credits", "preference", "robust",
                              "M8", "M9", "M10", "M11", "M12"] = "balanced"
    mileage_locks: dict[Code, int] = Field(default_factory=dict, max_length=12)
    mileage_sections: dict[Code, UUID] = Field(default_factory=dict, max_length=24)
    mileage_review: bool = False
    mileage_soft_days: set[int] = Field(default_factory=set, max_length=7)
    mileage_soft_morning: bool = False
    mileage_attendance_limit: int | None = Field(default=None, ge=1, le=7)
    mileage_minimize_attendance: bool = False
    mileage_held: set[UUID] = Field(default_factory=set, max_length=24)
    preferred_courses: set[Code] = Field(default_factory=set, max_length=24)
    preferred_instructors: set[str] = Field(default_factory=set, max_length=16)
    excluded_instructors: set[str] = Field(default_factory=set, max_length=16)
    registration_entry: Literal["regular", "first_entry", "returning", "transfer", "priority", "unknown"] = "unknown"
    declared_cohort: int | None = Field(default=None, ge=2023, le=2099)
    mileage_budget: int | None = Field(default=None, ge=0, le=72)
    mileage_floors: dict[Code, int] = Field(default_factory=dict, max_length=12)
    priorities: tuple[Priority, ...] = Field(default=(), max_length=6)
    minimum_break: int = Field(default=0, ge=0, le=180)
    travel_minutes: int | None = Field(default=None, ge=1, le=240)
    allow_substitutions: bool = False
    mileage_soft_evening: bool = False
    exclude_afternoon: bool = False


def timetable_conditions(ctx):
    hard_start = max(720 if ctx.morning else 0, ctx.earliest_start or 0)
    hard_end = min(720 if ctx.exclude_afternoon else 1080 if ctx.evening else 1440, ctx.latest_end or 1440)
    return {
        "free_days": ctx.free_days, "preferred_free_days": ctx.mileage_soft_days, "campus_only": ctx.campus,
        "hours": {"start": hard_start, "end": hard_end} if hard_start or hard_end < 1440 else None,
        "preferred_hours": {"start": 720 if ctx.mileage_soft_morning else 0,
                            "end": 1080 if ctx.mileage_soft_evening else 1440}
        if ctx.mileage_soft_morning or ctx.mileage_soft_evening else None,
        "max_attendance_days": ctx.mileage_attendance_limit, "minimize_attendance_days": ctx.mileage_minimize_attendance,
        "minimum_break_minutes": ctx.minimum_break, "travel_minutes": ctx.travel_minutes,
        "preferred_instructors": ctx.preferred_instructors, "excluded_instructors": ctx.excluded_instructors,
        "allow_substitutions": ctx.allow_substitutions,
        "teamwork_policy": "verified_none" if ctx.teamwork == "verified_none" else "any",
    }


def current_term(today=None):
    today = today or datetime.now(timezone(timedelta(hours=9))).date()
    return f"{today.year}-{1 if today.month < 9 else 2}"


def next_term(term):
    year, half = map(int, term.split("-"))
    return f"{year + (half == 2)}-{3 - half}"


def route_from_text(message):
    patterns = (("부전공", "minor"), ("학사편입", "degree_transfer"), ("일반편입", "general_transfer"),
                ("제1전공", "economics_primary_double"), ("제2전공", "economics_secondary_double"),
                ("졸업예정자", "expected_graduate_double"), ("응용통계", "commerce_undecided"),
                ("글로벌기초", "global_basic_education"), ("단일전공", "regular_single"))
    return next((route for token, route in patterns if token in message), None)


def course_codes(message):
    return sorted({match.upper() for match in re.findall(KNOWLEDGE_CODE.pattern, message, re.IGNORECASE | re.ASCII)})


def classify_request(message, legacy, previous):
    code = bool(course_codes(message))
    personal = bool(re.search(r"내\s|나의|제\s|남았|남은|충족했|수강\s*중|이수했", message))
    cohorts = [int(value) + (2000 if len(value) == 2 else 0) for value in COHORT.findall(message)]
    detail = re.search(r"개설|담당|교수|분반|선수과목|강의계획서|시험|몇 학점", message)
    if legacy in {"blocked", "save"}:
        return legacy
    first_year = bool(re.search(r"신입생|1\s*학년|선착순", message))
    if first_year and "정원" in message:
        return "freshman_quota"
    if (first_year or previous.action == "freshman") and re.search(r"순서|먼저|실패|대체|전략|공강|시간표|학점", message):
        return "freshman"
    explicit_timetable = "시간표" in message and TERM.search(message) and "마일리지" not in message
    if (re.search(r"마일리지.{0,18}(?:배분|분배|전략|고정|사용|전부)|배분.{0,12}마일리지", message)
            or previous.action == "mileage_strategy" and not explicit_timetable and (MILEAGE_FOLLOW_UP.search(message)
                or re.search(r"(?<![A-Z0-9])M(?:8|9|1[012])(?![0-9])", message.upper()))):
        return "mileage_strategy"
    if re.search(r"경쟁(?:률|\s*(?:정도|정보))|신청\s*정원비|커트라인|합격선|평균\s*(?:신청\s*)?마일리지|"
                 r"신청\s*평균.{0,10}마일리지|"
                 r"\d+\s*마일리지.{0,12}성공", message):
        return "mileage_history"
    if re.search(r"수강\s*변경.{0,15}(?:공식\s*)?절차|(?:증원|정원\s*변경).{0,12}대기\s*순번", message):
        return "registration"
    if re.search(r"정원|증원|물리 좌석", message):
        return "capacity"
    if re.search(r"마일리지|수강신청|동점자|대기순번|선착순", message):
        return "registration"
    if ("로드맵" in message or previous.roadmap_base_id) and re.search(r"조건.{0,9}(?:뭐|조회|보여|알려|확인)", message):
        return "roadmap_conditions"
    if "로드맵" in message and "비교" in message:
        return "roadmap_compare"
    if ("로드맵" in message and re.search(r"채택|활성화|복원|되돌|선택(?:해\s*(?:줘|주세요)|하(?:고\s*싶|겠습니다))", message)
            and not re.search(r"조건|설정", message)):
        return "roadmap_choose"
    if "로드맵" in message and re.search(r"활성|현재.*계획|기본 계획 조회", message) and not re.search(
            r"바꿔|변경|수정|개인화|해제|취소|초기화", message):
        return "roadmap_current"
    if ("로드맵" in message and re.search(r"바꿔|변경|수정|개인화|대안|해제|취소|초기화", message)
            or (previous.roadmap_base_id or previous.action == "roadmap") and ROADMAP_CHANGE.search(message)):
        return "roadmap_refine"
    if SCHEDULE.search(message):
        return "timetable"
    if PLAN.search(message):
        return "roadmap"
    if "추천" in message or legacy == "recommendation":
        return "recommendation" if not REVIEW.search(message) or re.search(r"랭킹|가중치|과목 추천", message) else "review"
    if REVIEW.search(message):
        return "review"
    if personal and (RULES.search(message) or legacy == "graduation" or "졸업" in message):
        return "graduation"
    if (RULES.search(message) or cohorts and ("학점" in message or "이수" in message)) and not personal:
        return "rules"
    if previous.action and re.search(r"빼|제외|유지|팀플|학점|캠퍼스|바꿔|추가", message):
        return "timetable" if "요일" in message else previous.action
    if code or detail and not personal or legacy == "search":
        return "course"
    if legacy in {"credit", "graduation"}:
        return legacy
    if re.search(r"팀플|팀 프로젝트", message):
        return "course"
    return "unknown"


def mileage_codes(message):
    compact = re.sub(r"\s+", "", message)
    return sorted(set(course_codes(message)) | {code for name, code in MILEAGE_NAMES.items() if name in compact})


def update_mileage_context(values, previous, message):
    year = re.search(r"(?<!\d)([1-6])\s*학년", message)
    if year:
        values["mileage_year"] = int(year[1])
    if "경제학부" in message or "상경대" in message:
        values["mileage_commerce"] = True
    if values["term"] != previous.term:
        values["mileage_sections"] = {}
        values["mileage_locks"] = {}
        values["mileage_held"] = set()
    compare_friday = bool(re.search(r"금요일.{0,8}공강.{0,8}(?:포기|완화).*?(?:대안|비교|어떤)", message))
    if re.search(r"시간표\s*조건(?:은)?\s*(?:없이|해제)", message):
        values.update(free_days=set(), mileage_soft_days=set(), morning=False, evening=False, campus=None,
                      mileage_soft_morning=False, mileage_attendance_limit=None, mileage_minimize_attendance=False)
    elif not compare_friday:
        day_pattern = r"([월화수목금토일])요일(?:은|는|을|를)?[^,.!?]{0,16}?(?:공강|비워|제외)"
        for found in re.finditer(day_pattern, message):
            day = DAYS.index(found[1])
            chunk = message[max(0, found.start() - 9):found.end()]
            if re.search(r"가급적|되도록|가능하면", chunk):
                values["mileage_soft_days"].add(day)
                values["free_days"].discard(day)
            else:
                values["free_days"].add(day)
                values["mileage_soft_days"].discard(day)
    else:
        values["free_days"] = previous.free_days.copy()
    if re.search(r"(?:가급적|되도록|가능하면).{0,10}오전.{0,15}(?:제외|빼|없이)", message):
        values["mileage_soft_morning"], values["morning"] = True, False
    elif re.search(r"오전.{0,12}(?:제외|빼|없이)", message):
        values["mileage_soft_morning"] = False
    days_limit = re.search(r"(?:주|최대)\s*([1-7])\s*일\s*(?:이하|까지|만)", message)
    if days_limit:
        values["mileage_attendance_limit"] = int(days_limit[1])
    if re.search(r"등교.{0,8}(?:최소|줄여)", message):
        values["mileage_minimize_attendance"] = True
    locked = re.search(r"(?<!\d)(\d{1,2})\s*(?:마일리지|점)\s*(?:으로\s*)?고정", message)
    if locked and 1 <= int(locked[1]) <= 36:
        courses = mileage_codes(message[:locked.start()])
        if len(courses) == 1:
            values["mileage_locks"][courses[0]] = int(locked[1])
    requirement_text = message[locked.end():] if locked else message
    for clause in re.split(r"[,.;!?]|(?<=하고)\s+|(?<=넣고)\s+", requirement_text):
        if re.search(r"반드시|필수|포함", clause) and not re.search(r"전략|우선형", clause):
            required = mileage_codes(clause)
            values["required"].update(required)
            values["excluded"].difference_update(required)
    if "학점 잘" in message:
        values["mileage_review"] = True
    explicit = re.findall(r"(?<![A-Z0-9])M(?:8|9|1[012])(?![0-9])", message.upper())
    if "비교" not in message and len(set(explicit)) == 1:
        values["mileage_strategy"] = explicit[0]
    elif "비교" not in message:
        for label, name in (("필수과목 위주", "required"), ("균형형", "balanced"), ("강건형", "robust"),
                            ("고경쟁", "competition"), ("학점 확보", "credits"), ("선호 우선", "preference")):
            if label in message:
                values["mileage_strategy"] = name
                break


def updated_context(message, action, previous, intent, *, carry_forward=False):
    if action not in PLAN_ACTIONS:
        return previous
    follow_up = previous.action and (
        not re.search(r"새로|초기화|새 계획", message)
        and (action == previous.action == "mileage_strategy" or not TERM.search(message)
             or re.search(r"유지|추가|변경", message)))
    values = previous.model_dump() if follow_up or carry_forward else Context().model_dump()
    values["action"] = action
    leave = re.search(r"(20\d{2})\s*(?:학년도\s*|년\s*|-)\s*([12])(?:학기)?(?:에|는|은)?\s*휴학(?:할|예정|하는|으로|하고| 반영)", message)
    if action == "roadmap" and leave and previous.term and previous.target_term:
        preserved = previous.model_dump()
        preserved["leave_terms"].add(f"{leave[1]}-{leave[2]}")
        return Context.model_validate(preserved)
    terms = [f"{match[0]}-{match[1]}" for match in TERM.findall(message)]
    if terms:
        values["term"] = terms[0]
    closing = TERM.search(message)
    labelled = ROADMAP_TARGET.search(message) if action == "roadmap" else None
    if labelled:
        goal = f"{labelled[1]}-{labelled[2]}"
        incoming = message[:labelled.start()] + " " + message[labelled.end():]
        start = ROADMAP_START.search(incoming) or TERM.search(incoming)
        values["target_term"] = goal
        values["term"] = f"{start[1]}-{start[2]}" if start else previous.term
    elif len(terms) > 1 and ("졸업" in message or action == "roadmap" and "까지" in message):
        values["target_term"] = terms[-1]
    elif closing and len(terms) == 1 and (
        re.search(r"(?:졸업\s*목표|목표\s*졸업(?:\s*학기)?|졸업까지)\s*$", message[:closing.start()])
        or ("졸업" in message or "로드맵" in message) and message[closing.end():].lstrip().startswith("까지")
    ):
        values["term"], values["target_term"] = previous.term, terms[0]
    elif "다음 학기" in message:
        values["term"] = next_term(current_term())
    elif "이번 학기" in message and not terms:
        values["term"] = current_term()
    if action == "freshman":
        if re.search(r"신입생|1\s*학년", message):
            values["freshman_year"] = 1
        for day in re.findall(r"([월화수목금토일])요일\s*공강", message):
            values["free_days"].add(DAYS.index(day))
        target = re.search(r"첫\s*번째|(?<!\d)(\d{1,2})\s*번(?:째)?", message)
        if target:
            index = int(target[1]) - 1 if target[1] else 0
            if 0 <= index < len(values["freshman_order"]):
                key = values["freshman_order"][index]
                if "실패" in message and key not in values["freshman_held"]:
                    values["freshman_failed"].add(key)
                elif "성공" in message and key not in values["freshman_failed"]:
                    values["freshman_held"].add(key)
    for field, word in (("minimum", "최소"), ("maximum", "최대")):
        match = re.search(word + r"\s*(\d{1,2}(?:\.\d)?)\s*학점", message)
        if match:
            values[field] = float(match[1])
    match = re.search(r"(?<!\d)(\d{1,2}(?:\.\d)?)\s*학점", message)
    if match and not re.search(r"(?:최소|최대)\s*$", message[:match.start()]):
        values["target"] = float(match[1])
    for day in intent.get("hard", {}).get("free_days", []):
        values["free_days"].add(day)
    for day in re.findall(r"([월화수목금토일])요일(?:은|는|을|를)?\s*(?:빼|제외|비워)", message):
        values["free_days"].add(DAYS.index(day))
    if "신촌" in message:
        values["campus"] = "sinchon"
    if re.search(r"국제캠|송도", message):
        values["campus"] = "international"
    values["route"] = route_from_text(message) or values["route"]
    if re.search(r"오전.{0,8}(?:없이|제외|빼)", message):
        values["morning"] = True
    if re.search(r"야간.{0,8}(?:없이|제외|빼)", message):
        values["evening"] = True
    if re.search(r"(?:기존|선택한|확정한)\s*(?:분반|시간표|수강 일정).{0,8}(?:유지|그대로)", message):
        values["preserve_sections"] = True
    if intent.get("hard", {}).get("forbid_teamwork") or re.search(r"팀플.{0,10}(?:없|제외)", message):
        values["teamwork"] = "verified_none"
    elif values["teamwork"] != "verified_none" and re.search(r"팀플.{0,16}(?:적|줄|피하)", message):
        values["teamwork"] = "prefer_less"
    for code in course_codes(message):
        if re.search(code + r".{0,8}(?:제외|빼)", message, re.IGNORECASE):
            values["required"].discard(code)
            values["excluded"].add(code)
        elif re.search(code + r".{0,8}(?:포함|필수|넣|유지)", message, re.IGNORECASE):
            values["excluded"].discard(code)
            values["required"].add(code)
    values["weight_updates"].update(intent.get("weight_updates", {}))
    if action == "mileage_strategy":
        update_mileage_context(values, previous, message)
    return Context.model_validate(values)


def decode(result):
    return json.loads(result.body)["data"]


def evidence_projection(row):
    return {key: row[key] for key in ("id", "source_code", "source_kind", "source_url", "title", "locator", "fact",
                                      "metadata", "status")}


def add_evidence(store, bearer, message, **scope):
    try:
        rows, method = lookup(store, bearer, message, **scope)
    except StoreError as exc:
        if exc.status == 404:
            return [], "index_unavailable"
        raise
    return [evidence_projection(row) for row in rows], method


def answer(action, message, status, *, result=None, tools=(), citations=(), uncertainties=(), **details):
    return {"intent": {"intent": action}, "status": status, "answer_status": status,
            "answer": message, "result": result, "tool_calls": list(tools), "citations": list(citations),
            "uncertainties": list(uncertainties), "model_mode": MODE, "llm_called": False, "saved": False, **details}


def public_rules(message, profile_id, store, bearer):
    cohorts = sorted({int(year) + (2000 if len(year) == 2 else 0) for year in COHORT.findall(message)})
    route = route_from_text(message)
    if "이중전공" in message and not route:
        return answer("rules", "경제학부가 제1전공인지 제2전공인지 알려주세요.", "INSUFFICIENT_EVIDENCE")
    if not cohorts and profile_id:
        student = owner_profile(profile_id, bearer, store)
        cohorts = [student["cohort"]]
        if not route:
            route = {"single": "regular_single", "transfer": None, "minor": "minor"}.get(student["major_type"])
            if route is None:
                return answer("rules", "졸업 유형의 세부 적용 범위를 확인해 주세요.", "INSUFFICIENT_EVIDENCE")
    if not cohorts or len(cohorts) > 4:
        return answer("rules", "확인할 입학 학번을 알려주세요.", "INSUFFICIENT_EVIDENCE")
    route = route or "regular_single"
    cites, groups = [], []
    method = "index_unavailable"
    for cohort in cohorts:
        terms = message
        if route == "minor" and "학점" in message:
            terms += " 부전공 전공 학점 이상 소계 21"
        rows, method = add_evidence(store, bearer, terms, kind="rules", cohort=cohort, route=route, limit=20)
        if route == "minor" and "학점" in message:
            rows = [row for row in rows if row["metadata"].get("rule_id") == "major"]
        if "R프로그래밍" in message or "ECO1105" in message.upper():
            rows = [row for row in rows if row["metadata"].get("rule_id") == "programming" or
                    row["metadata"].get("course") in {"ECO1003", "ECO1105"}]
        if "차이" in message and len(cohorts) > 1:
            primary = {"major", "major_electives", "programming", "advanced"}
            rows = [row for row in rows if row["metadata"].get("rule_id") in primary]
        if rows:
            rows = rows[:6]
            cites.extend(rows)
            groups.append({"cohort": cohort, "route": route, "evidence_ids": [row["id"] for row in rows],
                           "verified": any(row["status"] in {"VERIFIED", "ADOPTED"} for row in rows)})
    verified = len(groups) == len(cohorts) and all(row["verified"] for row in groups)
    status = ("CONFLICTING_EVIDENCE" if any(row["status"] == "CONFLICT" for row in cites) else
              "VERIFIED_ANSWER" if verified else "PARTIAL_ANSWER" if cites else "INSUFFICIENT_EVIDENCE")
    return answer("rules", "요청한 학번의 적용 근거입니다." if cites else "해당 적용 범위에서 확인된 근거가 없습니다.",
                  status,
                  result=groups, citations=cites, tools=["search_academic_knowledge"], search_mode=method)


def registration(message, store, bearer):
    match = TERM.search(message)
    term = f"{match[1]}-{match[2]}" if match else current_term()
    rows, method = add_evidence(store, bearer, message, kind="registration", term=term)
    topic = ("mileage_tiebreak" if re.search(r"동점|우선순위", message) else "waitlist" if re.search(
        r"대기|선착순|신입생|순번.{0,10}초기화", message) else "mileage_limit" if "마일리지" in message else None)
    if topic:
        rows = [row for row in rows if row["metadata"].get("topic") == topic]
    limited = bool(re.search(r"신입생|확률|성공률|커트라인", message))
    if "마일리지" in message and re.search(r"경제학부|상경대학", message) and re.search(r"총|한도|몇\s*점", message):
        rules = public_mileage_rules(term, "sinchon", "commerce_economics", 2)
        if rules["budget"] is not None:
            return answer("registration", f"{term} 상경대학 2~4학년 기준은 총 {rules['budget']}점입니다.",
                          "VERIFIED_ANSWER", result=rules, citations=rows, tools=["get_mileage_rules"])
    return answer("registration", f"{term} 수강편람의 확인된 안내입니다." if rows else "해당 학기의 공식 근거를 확인하지 못했습니다.",
                  "PARTIAL_ANSWER" if rows and limited else "VERIFIED_ANSWER" if rows else "INSUFFICIENT_EVIDENCE",
                  citations=rows, tools=["search_academic_knowledge"], search_mode=method,
                  uncertainties=["개인별 배정 확률과 일정·대상의 전체 적용 범위는 별도 확인이 필요합니다."] if limited else [])


def mileage_advice(message, store):
    codes = course_codes(message)
    match = TERM.search(message)
    term = f"{match[1]}-{match[2]}" if match else None
    campus = "sinchon" if "신촌" in message else "international" if "국제캠퍼스" in message else None
    if not codes:
        title = re.sub(r"[\W_]", "", message.casefold())
        courses = read_catalogue(store, "courses", CatalogueQuery(limit=200))["items"]
        labels = [(re.sub(r"[\W_]", "", row["name_ko"].casefold()), row["course_code"]) for row in courses]
        matches = [(name, code) for name, code in labels if len(name) >= 3 and name in title]
        longest = max((len(name) for name, _ in matches), default=0)
        codes = sorted({code for name, code in matches if len(name) == longest})
    if len(codes) != 1:
        return answer("mileage_history", "과목명 또는 학정번호를 확인할 수 없습니다. 12마일리지도 배정을 보장할 수 없습니다."
                      if re.search(r"무조건|성공", message) else "비교할 과목의 학정번호를 알려주세요.",
                      "INSUFFICIENT_EVIDENCE")
    result = course_mileage(store, codes[0], term, campus)
    key = re.search(r"[A-Z]{3}[0-9]{4}-[0-9]{2}-[0-9]{2}", message, re.IGNORECASE)
    named_instructor = re.search(r"(?<![가-힣])([가-힣]{2,5})\s+교수(?:님)?", message)
    items = [row for row in result["items"] if (not key or row["section_key"] == key[0].upper())
             and (term or "작년" not in message or int(row["term"][:4]) == int(current_term()[:4]) - 1)]
    if named_instructor:
        items = [row for row in items if named_instructor[1] in re.split(r"[,/·\s]+", row.get("instructors") or "")]
    observed = [row for row in items if row["level"] == 1][:5]
    summaries = []
    for row in observed:
        evidence = row["observation"]
        mean = f" · 평균 신청 {evidence['application_mean']}점" if evidence["application_mean"] is not None else ""
        summaries.append(f"{row['term']} {row['section_key']} 정원 {evidence['quota']}명 · 신청 {evidence['applicants']}명"
                         f" · 신청 정원비 {row['metrics']['application_ratio']:.2f}배{mean}")
    sentence = "\n".join(summaries) if summaries else "해당 과목·학기에서 비교 가능한 공식 신청 집계를 확인하지 못했습니다."
    return answer("mileage_history", sentence, "PARTIAL_ANSWER" if summaries else "INSUFFICIENT_EVIDENCE",
                  result={"items": items}, tools=["get_mileage_history", "get_competition_metrics"],
                  citations=[{"source_url": observed[0]["source_url"], "source_code": "YONSEI",
                              "title": "연세포탈 과거 마일리지 공개 집계"}] if observed else [],
                  uncertainties=["실제 선발 하한 및 개인별 성공 확률은 확인되지 않았습니다."])


def course_advice(message, store, bearer, action):
    exact = course_codes(message)
    match = TERM.search(message)
    term = f"{match[1]}-{match[2]}" if match else current_term() if "이번 학기" in message else None
    catalogue = read_catalogue(store, "courses", CatalogueQuery(limit=200, term=term if action == "course" and not exact else None))
    compact = re.sub(r"[^\w]", "", message.casefold())
    if not exact:
        exact = [row["course_code"] for row in catalogue["items"] if any(
            len(name) >= 3 and name in compact for name in [re.sub(r"[^\w]", "", row["name_ko"].casefold())])]
    codes = exact[:4]
    if action == "review":
        if codes and term and len(codes) == 1:
            approved = decode(course_reviews(codes[0], term, store, instructor=None))
            if approved["course"]["observed_score"] is not None:
                return answer(action, "해당 과목의 승인된 평가 지표입니다.", "VERIFIED_ANSWER", result=approved,
                              tools=["get_review_evidence"])
        return answer(action, "현재 질문에 적용할 검증된 교수·분반 강의평을 확인하지 못했습니다.",
                      "DATA_RESTRICTED", uncertainties=["공식 강의계획서의 운영 근거는 해당 분반에서 확인할 수 있습니다."])
    items, cites = [], []
    want_syllabus = bool(re.search(r"선수과목|강의계획서|시험|팀플|팀 프로젝트|과제|평가", message))
    if not codes and not term and not want_syllabus:
        return answer(action, "학정번호, 공식 과목명 또는 조회 학기를 알려주세요.", "INSUFFICIENT_EVIDENCE")
    for code in codes:
        course = next((row for row in catalogue["items"] if row["course_code"] == code), None)
        if not course:
            continue
        observed = read_catalogue(store, "sections", CatalogueQuery(term=term, limit=200), code=code)["items"]
        active = [section_details(row) for row in observed if row["eligible_for_selection"]]
        for row in active:
            row["operations"] = syllabus_facts(row)
            row["exams"] = exam_observations(row)
        rows, _ = add_evidence(store, bearer, message, kind="syllabus" if want_syllabus else "offering", course=code, term=term)
        cites.extend(rows)
        cohort = COHORT.search(message)
        recognition = None
        if cohort:
            year = int(cohort[1]) + (2000 if len(cohort[1]) == 2 else 0)
            recognition = requirement_preview(course, active, year, route_from_text(message) or "regular_single")
        items.append({"course": course, "sections": active, "requirement_preview": recognition})
    if not codes and want_syllabus:
        rows, _ = add_evidence(store, bearer, message, kind="syllabus", term=term)
        if re.search(r"팀플|팀 프로젝트", message):
            rows = [row for row in rows if "팀 프로젝트가 명시" in row["fact"]]
        cites.extend(rows)
    if not codes and term and not want_syllabus:
        items = [{"course": row, "sections": []} for row in catalogue["items"][:20]]
    status = ("CONFLICTING_EVIDENCE" if want_syllabus and any(row["status"] == "CONFLICT" for row in cites) else
              "PARTIAL_ANSWER" if items and want_syllabus and not cites else
              "VERIFIED_ANSWER" if items or cites else "INSUFFICIENT_EVIDENCE")
    if term and term not in catalogue["terms"] and not cites and not any(item["sections"] for item in items):
        status = "AWAITING_OFFICIAL_CATALOGUE"
    return answer(action, "공식 카탈로그와 확인된 계획서의 조회 결과입니다." if items or cites else "공식 근거를 확인하지 못했습니다.",
                  status, result=items, citations=cites, tools=["search_courses", "search_academic_knowledge"],
                  uncertainties=["계획서에 근거가 없는 운영 내용과 향후 개설은 미확인입니다."])


def freshman_chat(message, ctx, profile_id, fixed_sections, store, bearer, *, pins=(), roadmap_id=None):
    if not ctx.term or not profile_id and ctx.declared_cohort is None:
        return answer("freshman", "학사 프로필과 대상 학기를 선택해 주세요.", "INSUFFICIENT_EVIDENCE"), ctx
    if "실패" in message and ctx.freshman_sections:
        held, failed = registration_outcomes(message, ctx.freshman_sections)
        ctx = ctx.model_copy(update={"freshman_held": ctx.freshman_held | held,
                                    "freshman_failed": ctx.freshman_failed | failed})
    if "실패" in message and not ctx.freshman_failed:
        return answer("freshman", "직전에 표시된 순번이나 전략 화면에서 실패한 분반을 지정해 주세요.",
                      "INSUFFICIENT_EVIDENCE"), ctx
    preferred = set(course_codes(message))
    for name, code in (("미시경제원론", "ECO1103"), ("거시경제원론", "ECO1104"), ("경제수학", "ECO1101")):
        if name in re.sub(r"\s+", "", message):
            preferred.add(code)
    settings = PersonalTimetableRequest(term=ctx.term, route=ctx.route, minimum=ctx.minimum or 0, target=ctx.target,
                                       maximum=ctx.maximum, required=ctx.required, excluded=ctx.excluded,
                                       preferred=preferred | ctx.preferred_courses, fixed_sections=pins,
                                       roadmap_id=roadmap_id, **timetable_conditions(ctx))
    entry = {"first_entry": "first_entry", "returning": "returning", "transfer": "transfer",
             "regular": "continuing"}.get(ctx.registration_entry, "unverified")
    request = FreshmanRequest(settings=settings, progression_year=ctx.freshman_year,
                              admission_year=ctx.declared_cohort, entry=entry,
                              stage="adjustment" if ctx.freshman_failed else "freshman_window",
                              successful_sections=ctx.freshman_held | fixed_sections, failed_sections=ctx.freshman_failed)
    result = preview_strategy(request, profile_id, bearer, store)
    ordered = result["ordered_registration_actions"]
    ctx = ctx.model_copy(update={"freshman_held": set(request.successful_sections),
                                "freshman_order": [UUID(item["section"]["id"]) for item in ordered],
                                "freshman_sections": {
                                    item["section"]["course_code"]: UUID(item["section"]["id"]) for item in ordered}})
    message = " · ".join(f"{row['order']}번 {row['section']['name']}({row['section']['section']})" for row in ordered)
    return answer("freshman", message or "이 조건으로 확인된 신청 순서가 없습니다.", "PARTIAL_ANSWER",
                  result=result, tools=["generate_freshman_strategy"], uncertainties=[result["validation_status"]]), ctx


def registration_outcomes(message, known):
    clauses = re.split(r"[,.;!?]|(?<=했는데)\s*|(?<=했고)\s*|(?:하고|이고|이며)\s*", message)
    successful = {known[code] for clause in clauses if "성공" in clause
                  for code in mileage_codes(clause) if code in known}
    failed = {known[code] for clause in clauses if "실패" in clause
              for code in mileage_codes(clause) if code in known} - successful
    return successful, failed


def mileage_chat(message, ctx, profile_id, fixed_sections, store, bearer, *, pins=(), roadmap_id=None):
    action = "mileage_strategy"
    if not profile_id:
        return answer(action, "학사 프로필을 선택해 주세요.", "AUTH_REQUIRED"), ctx
    term = ctx.term or current_term()
    ctx = ctx.model_copy(update={"term": term})
    known = ctx.mileage_sections
    if "고정" in message and not ctx.mileage_locks and not re.search(r"취소|해제|없애", message):
        return answer(action, "고정할 학정번호 하나와 1~36점을 지정해 주세요.", "INSUFFICIENT_EVIDENCE"), ctx
    required = ctx.required | ctx.mileage_locks.keys() | ctx.mileage_floors.keys()
    weights = stored_weights(profile_id, bearer, store) if ctx.mileage_review else None
    settings = PersonalTimetableRequest(
        term=term, route=ctx.route, minimum=ctx.minimum or 0, target=ctx.target, maximum=ctx.maximum,
        fixed_sections=fixed_sections | ctx.mileage_held, preferred=ctx.preferred_courses, roadmap_id=roadmap_id,
        required=required, excluded=ctx.excluded, review_priority=weights is not None, review_weights=weights,
        **timetable_conditions(ctx),
    )
    bids = {known[code]: value for code, value in ctx.mileage_locks.items()
            if code in known and known[code] not in settings.fixed_sections}
    floors = {known[code]: value for code, value in ctx.mileage_floors.items()
              if code in known and known[code] not in settings.fixed_sections}
    request = MileageRequest(settings=settings, progression_year=ctx.mileage_year, entry="regular",
                             college="commerce_economics" if ctx.mileage_commerce else None,
                             strategy=ctx.mileage_strategy, locks=bids, floors=floors, pinned_sections=pins,
                             available_budget=ctx.mileage_budget, constraint_priorities=ctx.priorities,
                             compare_relaxed_friday=bool(re.search(r"금요일.{0,8}공강.{0,8}(?:포기|완화)", message)))
    if "실패" in message:
        successful, failed = registration_outcomes(message, known)
        if not failed:
            return answer(action, "직전 계획에서 신청에 실패한 과목의 학정번호를 지정해 주세요.",
                          "INSUFFICIENT_EVIDENCE"), ctx
        result = recover_result(profile_id, Recovery(request=request, failed_sections=failed,
                                                     successful_sections=successful), bearer, store)
        ctx = ctx.model_copy(update={"mileage_held": ctx.mileage_held | successful})
        return answer(action, "수강변경용 대체 시간표입니다. 실제 잔여석은 확인이 필요합니다.", "PARTIAL_ANSWER",
                      result=result, tools=["replan_after_mileage_result"],
                      uncertainties=[result["validation_status"]]), ctx
    result = mileage_result(profile_id, request, bearer, store)
    details = result.get("allocation_details", [])
    if details and (ctx.mileage_locks.keys() | ctx.mileage_floors.keys()) - known.keys():
        fresh = known | {row["course"]: UUID(row["id"]) for row in details}
        if (ctx.mileage_locks.keys() | ctx.mileage_floors.keys()) - fresh.keys():
            return answer(action, "고정할 과목의 분반을 결정할 수 없습니다.", "INSUFFICIENT_EVIDENCE"), ctx
        bids = {fresh[code]: value for code, value in ctx.mileage_locks.items() if fresh[code] not in settings.fixed_sections}
        floors = {fresh[code]: value for code, value in ctx.mileage_floors.items() if fresh[code] not in settings.fixed_sections}
        request = MileageRequest.model_validate({**request.model_dump(), "locks": bids, "floors": floors})
        result = mileage_result(profile_id, request, bearer, store)
        details = result.get("allocation_details", [])
    if details:
        ctx = ctx.model_copy(update={"mileage_sections": {row["course"]: UUID(row["id"]) for row in details}})
    summary = " · ".join(f"{row['course']}-{row['section']} {row['points']}점 (공식 상한 {row['cap']}점)"
                         for row in details)
    if details:
        used = result["allocated_mileage"]
        ceiling = result["maximum_feasible_usage"]
        summary += (f" · {result['mileage_budget']}점 중 {used}점 배분, 제약으로 남는 점수 "
                    f"{result['unavoidable_remaining_mileage']}점" if ceiling is not None else
                    f" · {used}점 배분. 제한시간 내 최대 사용량은 미확인입니다.")
    if result.get("relaxed_friday_alternative"):
        alternative = result["relaxed_friday_alternative"]
        summary += f" · 금요일 공강 완화 비교의 배분은 {alternative.get('allocated_mileage', '미확인')}점입니다."
    if "최근" in message:
        trends = [row for row in details if row["competition"]["competition_trend"] == "increasing"]
        summary += " · 최근 경쟁 증가 " + (", ".join(row["course"] for row in trends) or "확인된 추천 분반 없음")
    if "왜" in message:
        scoped = [row for row in details if row["course"] in mileage_codes(message)] or details[:4]
        summary += "".join(f" · {row['course']} 기준 목표 {row['targets']['reference']}점, 학사 중요도 "
                           f"{row['academic_importance']}, 경쟁 수준 {row['competition']['competition_level']}"
                           for row in scoped)
    if "비교" in message and result.get("strategy_comparison"):
        names = {"balanced": "균형형", "required": "필수 우선형", "robust": "강건형"}
        summary += "".join(f" · {names[name]} {value['mileage_used']}점 사용" for name, value in
                           result["strategy_comparison"].items() if name in names)
    uncertainties = ["실제 배정 성공 확률은 미확인입니다.", result["validation_status"]]
    if ctx.mileage_review:
        uncertainties.append("적용 가능한 승인 강의평 점수가 없습니다.")
    if "합격" in message or "더 넣" in message:
        summary += " · 실제 선발 하한과 점수 추가에 따른 성공률은 확인할 수 없습니다."
    draft = ({"kind": "mileage", "request": request.model_dump(mode="json"), "allocations": result["allocations"],
              "input_version": result["input_version"]} if details and result.get("allocations") else None)
    return answer(action, summary or "학기·학년·소속과 분반별 조건을 확인해 주세요.", "PARTIAL_ANSWER",
                  result=result, tools=["generate_mileage_strategy"], uncertainties=uncertainties, save_draft=draft), ctx


def roadmap_save_draft(preview, *, parent_id=None):
    plan = preview.get("best_available_plan")
    if not plan or not plan.get("selection") or (preview.get("validation_result") or {}).get("status") != "PASSED":
        return None
    return encoded({"kind": "roadmap", "plan_id": plan["id"], "selection": plan["selection"],
                    "settings": preview["settings"], "parent_id": parent_id})


def planning(action, ctx, profile_id, fixed_sections, store, bearer, *, snapshot=None, roadmap_id=None,
             interests=(), cancelled=None):
    if not profile_id:
        return answer(action, "학사 프로필을 선택해 주세요.", "AUTH_REQUIRED")
    if not ctx.term:
        return answer(action, "계획을 시작할 학기를 알려주세요.", "INSUFFICIENT_EVIDENCE")
    weights = None
    if ctx.weight_updates or ctx.teamwork == "prefer_less":
        values = stored_weights(profile_id, bearer, store).model_dump()
        if ctx.teamwork == "prefer_less" and "teamwork" not in ctx.weight_updates:
            values["teamwork"] = max(values["teamwork"], 40)
        weights = ReviewWeights.model_validate(values | ctx.weight_updates)
    common = {"route": ctx.route, "campus_only": ctx.campus, "required": ctx.required, "excluded": ctx.excluded}
    if action == "roadmap":
        if (ctx.minimum_break or ctx.travel_minutes is not None or ctx.mileage_attendance_limit is not None
                or ctx.preserve_sections or ctx.teamwork == "verified_none" or ctx.free_days - set(range(6))):
            return answer(action, "이 조건은 분반 시간표에서 검증합니다. 대상 학기의 시간표를 요청해 주세요.",
                          "PARTIAL_ANSWER")
        if not ctx.target_term:
            return answer(action, "목표 졸업 학기를 알려주세요. 희망 수강 조건은 이번 대화에 유지됩니다.",
                          "INSUFFICIENT_EVIDENCE") | {"missing_inputs": ["target_graduation_term"]}
        term, terms = ctx.term, []
        while term <= ctx.target_term and len(terms) < 12:
            attended = term not in ctx.leave_terms
            terms.append({"term": term, "cap": ctx.maximum if attended else None,
                          "mode": "regular" if attended else "leave",
                          "minimum": ctx.minimum if attended and term == ctx.term else None,
                          "desired": ctx.target if attended and term == ctx.term else None})
            term = next_term(term)
        if not terms or terms[-1]["term"] != ctx.target_term:
            return answer(action, "계획 범위 안의 목표 졸업 학기를 지정해 주세요.", "INSUFFICIENT_EVIDENCE")
        hours = timetable_conditions(ctx)["hours"] or {}
        settings = PersonalRoadmapRequest(
            terms=terms, target_term=ctx.target_term, **common, preferred=ctx.preferred_courses, interests=interests,
            excluded_weekdays=ctx.free_days, earliest_start=hours.get("start"), latest_end=hours.get("end"),
            review_priority=weights is not None, review_weights=weights,
        )
        plan = preview_for_owner(profile_id, settings, bearer, store, cancelled, snapshot=snapshot)
        plan = encoded({**plan, "profile_id": str(profile_id)})
        tool = "generate_roadmap"
    else:
        if ctx.preserve_sections and not fixed_sections:
            return answer(action, "유지할 분반을 시간표 화면에서 선택해 주세요.", "INSUFFICIENT_EVIDENCE")
        settings = PersonalTimetableRequest(
            term=ctx.term, route=ctx.route, required=ctx.required, excluded=ctx.excluded, roadmap_id=roadmap_id,
            minimum=ctx.minimum or 0, target=ctx.target, maximum=ctx.maximum,
            preferred=ctx.preferred_courses, fixed_sections=fixed_sections, **timetable_conditions(ctx),
            review_priority=weights is not None, review_weights=weights)
        if action == "recommendation":
            from apps.api.roadmap_personalization import interest_sources

            plan = decode(rank(profile_id, RankRequest(settings=settings, weights=weights), bearer, store))
            course_topics = interest_sources()["courses"]
            if interests:
                for item in plan["items"]:
                    matched = sorted(set(course_topics.get(item["course_code"], ())) & set(interests))
                    item["interest_evidence"] = {"topics": matched, "source": "official_course_description"} if matched else None
                plan["items"].sort(key=lambda item: (
                    not item["required"], not bool(item["academic_contribution"]["recognized_requirements"]),
                    not bool(item["interest_evidence"]),
                ))
                plan["interest_scope"] = {"requested": sorted(interests), "complete_coverage": False}
            plan["items"] = plan["items"][:12]
            return answer(action, "공식 개설 분반의 조건 적합 후보입니다.", "PARTIAL_ANSWER", result=plan, tools=["rank_courses"],
                          uncertainties=[] if plan["evidence_available"] else ["적용 가능한 승인 강의평 점수가 없습니다."])
        plan = decode(preview(profile_id, settings, bearer, store))
        tool = "generate_timetable"
    state = plan.get("status", "unknown")
    status = ("AWAITING_OFFICIAL_CATALOGUE" if state == "AWAITING_OFFICIAL_CATALOGUE" else
              "VERIFIED_ANSWER" if state in {"VERIFIED_TIMETABLE", "VERIFIED_PLAN"} else "PARTIAL_ANSWER")
    draft = ({"kind": "timetable", "settings": settings.model_dump(mode="json"),
              "section_ids": plan["selected_ids"], "input_version": plan["input_version"]}
             if action == "timetable" and state in {"VERIFIED_TIMETABLE", "CONDITIONAL_TIMETABLE"}
             and plan["selected_ids"] else None)
    if action == "roadmap":
        draft = roadmap_save_draft(plan)
    summary = {
        "VERIFIED_TIMETABLE": "공식 분반에서 필수 조건을 검증한 시간표입니다.",
        "CONDITIONAL_TIMETABLE": "공식 분반으로 시간표를 계산했습니다. 분반별 자격과 일정의 미확인 항목을 확인해 주세요.",
        "PARTIAL_PLAN": "가능한 과목을 학기별로 배치했습니다. 목표 학기까지 남은 졸업요건을 확인해 주세요.",
        "CONDITIONAL_PLAN": "졸업요건을 검산한 조건부 로드맵입니다. 미래 개설과 수강 자격은 확인이 필요합니다.",
        "AWAITING_OFFICIAL_CATALOGUE": "대상 학기의 공식 개설분반이 아직 확인되지 않았습니다.",
        "INFEASIBLE": "확인한 자료에서 지정한 필수 조건을 모두 만족하는 계획을 찾지 못했습니다.",
    }.get(state, "기존 학사 도구가 계산한 미리보기입니다.")
    return answer(action, summary, status, result=plan, tools=[tool], uncertainties=[state], save_draft=draft)


def capacity_advice(message, store):
    codes = course_codes(message)
    if len(codes) != 1:
        return answer("capacity", "정원과 증원 근거를 확인할 학정번호를 알려주세요.", "INSUFFICIENT_EVIDENCE")
    match = TERM.search(message)
    term = f"{match[1]}-{match[2]}" if match else None
    result = course_capacity(store, codes[0], term)
    section = re.search(r"[A-Z]{3}\d{4}-(\d{1,4})-(\d{1,4})", message, re.IGNORECASE)
    if section:
        result["items"] = [row for row in result["items"] if (row["section"], row["lab"]) == section.groups()]
        result["notices"] = []
    if "신촌" in message or "국제" in message:
        campus = "sinchon" if "신촌" in message else "international"
        result["items"] = [row for row in result["items"] if row["campus"] == campus]
    useful = [row for row in result["items"] if row["official_quota"]]
    summary = [f"{row['term']} {row['campus']} {row['section']}-{row['lab']} 공식 정원 관측 "
               f"{row['official_quota']['total']}명" for row in useful[:5]]
    for row in useful[:5]:
        if row["official_demand"]["applicants"] is not None:
            summary.append(f"{row['section']}-{row['lab']} 공식 신청 참여 {row['official_demand']['applicants']}명")
        for observation in row["quota_history"]["observations"]:
            if observation["stage"] == "after_uic_first" and observation.get("registered") is not None:
                summary.append(f"{row['section']}-{row['lab']} UIC First 종료 후 현인원 {observation['registered']}명")
    if result["notices"]:
        summary.extend(f"{notice['term']} 군강좌 공지 · 정원 {notice['quota']}명 · 증원 {notice['delta']}명"
                       for notice in result["notices"])
    return answer("capacity", " · ".join(summary) if summary else "이 요청 범위의 공식 수강정원 관측이 없습니다.",
                  "PARTIAL_ANSWER" if summary else "INSUFFICIENT_EVIDENCE", result=result,
                  tools=["get_section_capacity"], uncertainties=["물리 수용 후보와 공식 정원은 별도 근거입니다.",
                                                                "현재 증원 가능성 확률은 확인할 수 없습니다."])


def assist(message, legacy, profile_id, previous, fixed_sections, store, bearer, old_dispatch, read_profile):
    action = classify_request(message, legacy["intent"], previous)
    ctx = previous
    try:
        ctx = updated_context(message, action, previous, legacy)
        if action in {"blocked", "save", "credit"}:
            out = old_dispatch(message, read_profile)
            status = "VERIFIED_ANSWER" if out["status"] == "ok" else (
                "AUTH_REQUIRED" if out["status"] == "profile_required" else "INSUFFICIENT_EVIDENCE")
            return out | {"answer_status": status, "model_mode": MODE, "llm_called": False, "citations": []}, ctx
        if action == "graduation":
            if not profile_id:
                return answer(action, "학사 프로필을 선택해 주세요.", "AUTH_REQUIRED"), ctx
            audit = decode(current_requirements(profile_id, bearer, store, route=route_from_text(message)))
            return answer(action, "확정 학적과 채택된 규칙으로 계산한 졸업 진단입니다.", "PARTIAL_ANSWER" if
                          audit["incomplete_student_records"] or audit["audit"]["status"] in {"unverified", "unknown"}
                          else "VERIFIED_ANSWER", result=audit, tools=["get_student_snapshot", "audit_graduation"]), ctx
        if action == "rules":
            return public_rules(message, profile_id, store, bearer), ctx
        if action == "capacity":
            return capacity_advice(message, store), ctx
        if action == "freshman_quota":
            match = TERM.search(message)
            term = f"{match[1]}-{match[2]}" if match else current_term()
            return answer(action, "신입생 신청 단계에 적용되는 공식 분반별 정원은 미확인입니다.",
                          "INSUFFICIENT_EVIDENCE", result={"quota": None, "policy": registration_policy(term, 1, "unverified")},
                          tools=["get_registration_policy"]), ctx
        if action == "freshman":
            return freshman_chat(message, ctx, profile_id, fixed_sections, store, bearer)
        if action == "mileage_strategy":
            return mileage_chat(message, ctx, profile_id, fixed_sections, store, bearer)
        if action == "registration":
            return registration(message, store, bearer), ctx
        if action == "mileage_history":
            return mileage_advice(message, store), ctx
        if action in {"course", "review"}:
            return course_advice(message, store, bearer, action), ctx
        if action in {"roadmap_current", "roadmap_conditions", "roadmap_refine", "roadmap_compare", "roadmap_choose"}:
            return roadmap_conversation(action, message, profile_id, ctx, store, bearer)
        if action in PLAN_ACTIONS:
            return planning(action, ctx, profile_id, fixed_sections, store, bearer), ctx
        return answer(action, "공식 학사규정, 학점·졸업 진단, 과목 또는 수강계획을 질문해 주세요.", "INSUFFICIENT_EVIDENCE"), ctx
    except ValidationError:
        return answer(action, "학기와 학점 범위 등 계획 조건을 확인해 주세요.", "INSUFFICIENT_EVIDENCE"), previous
    except StoreError as exc:
        if exc.status in {401, 404}:
            raise
        return answer(action, "도구 결과를 확인하지 못했습니다.", "TOOL_ERROR", uncertainties=[exc.code]), ctx


def roadmap_evidence_version(profile_id, bearer, store):
    from apps.api.personal_roadmap_routes import validation_context
    from apps.api.roadmap_inputs import digest

    # Read the live revision after the solver as well as before it. Per-turn reads omit this RPC from their cache.
    return digest(validation_context(profile_id, bearer, store))


def roadmap_conversation(action, message, profile_id, ctx, store, bearer, *, cancelled=None, hypothetical=False):
    if not profile_id:
        return answer(action, "학사 프로필을 선택해 주세요.", "AUTH_REQUIRED"), ctx
    if action == "roadmap_choose":
        return answer(action, "로드맵 화면에서 대안을 비교하고 채택 또는 복원을 확인해 주세요.",
                      "INSUFFICIENT_EVIDENCE"), ctx
    if action == "roadmap_compare":
        versions = set(map(int, re.findall(r"V\s*(\d+)", message, re.IGNORECASE)))
        if not versions and ctx.roadmap_base_id and ctx.roadmap_comparison:
            current = workspace_state(profile_id, bearer, store)
            if (str(ctx.roadmap_base_id) == current["active_roadmap_id"]
                    and ctx.roadmap_evidence_version == roadmap_evidence_version(profile_id, bearer, store)):
                return answer(action, "활성 계획과 미채택 대안의 변경 건수입니다.", "PARTIAL_ANSWER",
                              result={"comparison_summary": ctx.roadmap_comparison},
                              tools=["compare_roadmaps"]), ctx
        owned = decode(roadmap_workspace(profile_id, bearer, store))
        chosen = [row for row in owned["versions"] if row["version_number"] in versions]
        if len(chosen) == len(versions) == 2:
            older, newer = sorted(chosen, key=lambda row: row["version_number"])
            comparison = compare_saved(profile_id, older["id"], newer["id"], bearer, store)
            return answer(action, "저장된 두 버전의 변경 사항입니다. 현재 학적과 맞는지는 재검증할 수 있습니다.",
                          "PARTIAL_ANSWER", result=encoded(comparison), tools=["compare_roadmaps"]), ctx
        return answer(action, "비교할 로드맵 버전 두 개를 알려 주세요.", "INSUFFICIENT_EVIDENCE"), ctx
    state = workspace_state(profile_id, bearer, store)
    active = state["active_roadmap_id"]
    if not active:
        return answer(action, "로드맵을 저장한 뒤 기본 계획으로 선택해 주세요.", "INSUFFICIENT_EVIDENCE",
                      tools=["get_active_roadmap"]), ctx
    if action in {"roadmap_current", "roadmap_conditions"}:
        saved = stored_by_id(profile_id, active, bearer, store)
        if action == "roadmap_conditions":
            return answer(action, "활성 계획에 저장된 조건입니다.", "PARTIAL_ANSWER",
                          result=encoded({"active_roadmap_id": active, "conditions": saved["settings"]}),
                          tools=["get_roadmap_conditions"]), ctx
        selected = decode(roadmap_workspace(profile_id, bearer, store))["active"]
        return answer(action, "현재 선택한 로드맵입니다. 자료 버전과 검산 상태를 확인해 주세요.",
                      "PARTIAL_ANSWER", result=encoded(selected), tools=["get_active_roadmap"]), ctx
    version = roadmap_evidence_version(profile_id, bearer, store)
    in_same_thread = (str(ctx.roadmap_base_id) == active and ctx.roadmap_evidence_version == version
                      and not re.search(r"활성\s*계획\s*(?:기준|부터)", message))
    prior = ctx.roadmap_settings if in_same_thread else None
    preceding = ctx.roadmap_preceding_settings if in_same_thread else None
    if hypothetical:
        term_codes = course_codes(message)
        if len(term_codes) != 1:
            return answer(action, "가정에 사용할 학정번호 하나를 확인해 주세요.", "INSUFFICIENT_EVIDENCE"), ctx
        preview = refine_for_owner(
            profile_id, active, RefineRoadmap(changes={"excluded": term_codes}), bearer, store,
            applied_settings=prior, preceding_settings=preceding, cancelled=cancelled,
        )
        preview.pop("preceding_settings", None)
        return answer(action, "가정 조건으로만 비교했습니다. 활성 계획과 대화 조건은 유지됩니다.",
                      "PARTIAL_ANSWER" if preview.get("preview") else "INSUFFICIENT_EVIDENCE",
                      result=encoded(preview), tools=["refine_roadmap"], save_draft=None), ctx
    clean_message = re.sub(r"^(?:(?:활성\s*계획|미채택\s*대안|그\s*대안)\s*(?:기준(?:으로)?|부터)(?:는|로)?\s*)",
                           "", message)
    if re.search(r"미채택\s*대안|그\s*대안", message) and prior is None:
        return answer(action, "수정할 대안을 먼저 만들어 주세요.", "INSUFFICIENT_EVIDENCE"), ctx
    result = refine_for_owner(profile_id, active, RefineRoadmap(message=clean_message), bearer, store,
                              applied_settings=prior, preceding_settings=preceding, cancelled=cancelled)
    previous = result.pop("preceding_settings", None)
    if result["preview"] and result["preview"]["best_available_plan"]:
        if version != roadmap_evidence_version(profile_id, bearer, store):
            return answer(action, "계산 중 학적 또는 공식 자료가 갱신됐습니다. 현재 자료로 다시 계산해 주세요.",
                          "INSUFFICIENT_EVIDENCE", uncertainties=["academic_evidence_changed"]), ctx
        difference = result["comparison"]
        ctx = ctx.model_copy(update={
            "roadmap_base_id": UUID(active), "roadmap_preceding_settings": previous,
            "roadmap_evidence_version": version,
            "roadmap_settings": PersonalRoadmapRequest.model_validate(result["preview"]["settings"]),
            "roadmap_comparison": {field: len(difference[field]) if field in {"added", "removed", "moved"}
                                   else difference[field] for field in ("added", "removed", "moved",
                                                                         "before_status", "after_status")},
        })
        return answer(action, "기존 활성 계획을 유지했습니다. 독립 검산한 대안과 변경 사항을 확인해 주세요.",
                      "PARTIAL_ANSWER", result=encoded(result), tools=["get_active_roadmap", "refine_roadmap", "compare_roadmaps"],
                      save_draft=roadmap_save_draft(result["preview"], parent_id=active)), ctx
    return answer(action, "계획 변경 조건을 확인해 주세요. 기존 활성 계획은 유지됩니다.",
                  "INSUFFICIENT_EVIDENCE", result=encoded(result), tools=["get_active_roadmap", "refine_roadmap"]), ctx


def session_path(session_id):
    return f"{TABLE}?id=eq.{session_id}"


def session_row(store, bearer, session_id):
    rows = store.request("GET", session_path(session_id), bearer=bearer)
    if not rows:
        raise StoreError(404, "record_not_found")
    return rows[0]
