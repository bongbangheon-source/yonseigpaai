"""Adapters for the existing academic, registration and evidence engines."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from apps.api import academic_chat as academic
from apps.api.academic_context import major_gpa
from apps.api.academic_routes import goal_for_snapshot
from apps.api.agent_intents import RequestIntents
from apps.api.agent_workflow import Tool, ToolOutput, validate_combined_result
from apps.api.audit_comparison import (
    PortalSummaryRow,
    PortalTermTotal,
    compare_history,
    compare_printout,
)
from apps.api.credit_engine import FINAL, PENDING
from apps.api.mileage_history import PORTAL
from apps.api.mileage_policy_analysis import joint_competition
from apps.api.mileage_routes import mileage_records
from apps.api.mileage_strategy import eligibility_policy
from apps.api.mileage_strategy_routes import MileageRequest
from apps.api.personal_roadmap import plan_signature
from apps.api.personal_roadmap_routes import (
    audit_snapshot,
    mark_stale,
    stored_by_id,
    workspace_state,
)
from apps.api.roadmap_inputs import catalogue_input
from apps.api.roadmap_personalization import INTEREST_WORDS, title_matches
from apps.api.student_routes import preference_row, snapshot_data
from apps.api.timetable_inputs import PersonalTimetableRequest, term_catalogue


@dataclass
class Turn:
    message: str
    intents: RequestIntents
    context: academic.Context
    profile_id: UUID | None
    fixed_sections: set[UUID]
    store: object
    bearer: str
    legacy_dispatch: object
    cancelled: Callable[[], bool] | None = None
    portal_summary: tuple[PortalSummaryRow, ...] = ()
    portal_history: tuple[PortalTermTotal, ...] = ()


def replied(payload, context=None):
    return ToolOutput(status=payload["status"], response=payload, context=context)


def profile(turn, _inputs, _parents):
    # An onboarding declaration carries no private material.
    data = snapshot_data(turn.profile_id, turn.bearer, turn.store, include_course_names=True,
                         roadmap=True, registration=True) if turn.profile_id else {}
    return ToolOutput(status="RESOLVED" if data else "DECLARATION_ONLY", value=data)


def credits(turn, _inputs, parents):
    out = turn.legacy_dispatch("GPA", lambda: parents["profile"].value)
    status = "VERIFIED_ANSWER" if out["status"] == "ok" else "INSUFFICIENT_EVIDENCE"
    return replied(out | {"answer_status": status, "model_mode": academic.MODE, "llm_called": False, "citations": []})


def credit_details(turn, _inputs, parents):
    snapshot = parents["profile"].value
    action = turn.intents.primary
    if action == "student_records":
        requested = turn.intents.enrollment
        if not snapshot or requested is None:
            return replied(academic.answer(action, "먼저 확인된 학사 기록을 등록해 주세요.", "INSUFFICIENT_EVIDENCE"))
        title, statuses = {
            "current": ("수강 중인 과목", PENDING),
            "requested_term": ("신청한 과목", PENDING | (FINAL - {"recognized"})),
            "completed": ("이수한 과목", {"completed", "recognized"}),
        }[requested.scope]
        items = [
            {"course_code": row["course_code"], "title": row.get("course_name"), "credits": row["credits"],
             "term": row["term"], "status": row["status"]}
            for row in snapshot["courses"]
            if (requested.term is None or row["term"] == requested.term) and row["status"] in statuses
        ]
        return replied(academic.answer(action, f"학적에 기록된 {title}입니다.", "PARTIAL_ANSWER",
                                       result={"items": items, "term": requested.term, "scope": requested.scope,
                                               "incomplete_records": snapshot["incomplete_records"]}))
    result = credits(turn, None, parents).response
    values = result.get("result")
    if not values:
        return replied(academic.answer(action, "먼저 확인된 학사 기록을 등록해 주세요.", "INSUFFICIENT_EVIDENCE"))
    if action == "credit_comparison":
        observed = bool(turn.portal_summary or turn.portal_history)
        comparison = {"status": "SCOPE_REVIEW_REQUIRED" if observed else "UNVERIFIED",
                      "portal_report_available": observed,
                      "computed": {key: values[key] for key in ("earned", "in_progress", "projected_earned", "gpa", "by_term")}}
        if turn.portal_history:
            comparison["history_comparison"] = compare_history(values, turn.portal_history)
        if turn.portal_summary:
            audit = parents["graduation"].response["result"]["audit"]
            comparison["summary_comparison"] = compare_printout(
                audit, turn.portal_summary,
                has_pending=any(row["status"] in PENDING for row in snapshot["courses"]),
            )
        note = ("제공한 포탈 관측값과 독립 계산을 대조했습니다. 자료의 동일 시점 여부는 확인이 필요합니다."
                if observed else "독립 계산 결과입니다. 동일 시점의 포탈 표시값을 확인해야 대조할 수 있습니다.")
        return replied(academic.answer(action, note, "PARTIAL_ANSWER", result=comparison,
                                       uncertainties=["portal_snapshot_alignment_unverified" if observed
                                                      else "portal_report_for_profile_unavailable"]))
    if action == "major_credit":
        trace = parents["graduation"].response["result"]["audit"].get("credit_trace") or []
        major = major_gpa(snapshot["courses"], values["entries"], trace)
        return replied(academic.answer(action, "채택 규칙에서 전공으로 분류한 과목의 독립 평점입니다.",
                                       "PARTIAL_ANSWER" if major["gpa"] is not None else "INSUFFICIENT_EVIDENCE",
                                       result=major,
                                       uncertainties=["portal_major_gpa_unverified"]))
    return replied(academic.answer(action, "확정 학적을 바탕으로 계산한 학기별 취득학점과 GPA입니다.",
                                   "VERIFIED_ANSWER", result={"by_term": values["by_term"],
                                                              "policy_version": values["policy_version"]}))


def credit_goal(turn, _inputs, parents):
    target = re.search(r"목표\s*(?:누적\s*)?(?:GPA|평점)\s*(\d(?:\.\d{1,3})?)(?![\d.])",
                       turn.message, re.IGNORECASE)
    additional = re.search(r"(?:앞으로\s*(?:추가\s*)?|추가\s*)(?:평점\s*산입\s*)?(\d{1,2}(?:\.\d{1,2})?)\s*학점",
                           turn.message)
    if not target or not additional or not (Decimal(0) <= Decimal(target[1]) <= Decimal("4.3")
                                            and Decimal(0) < Decimal(additional[1]) <= Decimal(40)):
        return replied(academic.answer("credit_goal", "목표 평점과 추가 평점 산입 학점을 알려 주세요.",
                                       "INSUFFICIENT_EVIDENCE"))
    data = goal_for_snapshot(parents["profile"].value, Decimal(target[1]), Decimal(additional[1]))
    required = data["required_average"]
    if required is None:
        note, status = "확정 학적을 확인한 뒤 계산할 수 있습니다.", "INSUFFICIENT_EVIDENCE"
    elif data["status"] == "UNREACHABLE":
        note, status = f"필요 평균은 {required}입니다. 4.3 만점에서 해당 목표에 도달할 수 없습니다.", "VERIFIED_ANSWER"
    else:
        note = f"추가 {data['additional_credits']}학점이 모두 평점에 산입되면 필요한 평균은 {required}입니다."
        status = "PARTIAL_ANSWER"
    return replied(academic.answer("credit_goal", note, status, result=data, tools=["calculate_credit_goal"]))


def graduation(turn, _inputs, parents):
    data = audit_snapshot(turn.profile_id, parents["profile"].value, academic.route_from_text(turn.message) or
                          turn.context.route)
    status = ("PARTIAL_ANSWER" if data["incomplete_student_records"] or data["audit"]["status"] in
              {"unverified", "unknown"} else "VERIFIED_ANSWER")
    return replied(academic.answer("graduation", "확정 학적과 채택된 규칙으로 계산한 졸업 진단입니다.", status,
                                   result=data, tools=["get_student_snapshot", "audit_graduation"]))


def graduation_evidence(turn, _inputs, parents):
    snapshot = parents["profile"].value
    audit = parents["graduation"].response["result"]["audit"]
    route = audit.get("route") or turn.context.route or academic.route_from_text(turn.message)
    if not route:
        route = {"single": "regular_single", "minor": "minor"}.get(snapshot["major_type"])
    if not route:
        return ToolOutput(status="SCOPE_UNVERIFIED")
    rows, mode = academic.add_evidence(turn.store, turn.bearer, "경제학부 졸업요건 전체 학점 전공",
                                       kind="rules", cohort=snapshot["cohort"], route=route, limit=5)
    return replied(academic.answer("rules", "", "VERIFIED_ANSWER" if rows else "INSUFFICIENT_EVIDENCE",
                                   citations=rows, search_mode=mode))


def catalogue(turn, inputs, _parents):
    rows, scope = term_catalogue(turn.store, inputs.term)
    status = {"observed_partial": "AVAILABLE", "awaiting_official": "AWAITING_OFFICIAL_CATALOGUE",
              "unverified": "CATALOGUE_UNVERIFIED"}[scope["state"]]
    return ToolOutput(status=status,
                      value={**scope, "sections": len(rows), "open_sections": sum(row["status"] == "open" for row in rows)})


def direct(action):
    def call(turn, _inputs, _parents):
        message, store, bearer = turn.message, turn.store, turn.bearer
        if action == "rules":
            payload = academic.public_rules(message, turn.profile_id, store, bearer)
        elif action == "capacity":
            codes = academic.course_codes(message) or academic.mileage_codes(message)
            payload = academic.capacity_advice(message if not codes or academic.course_codes(message) else
                                               f"{message} {codes[0]}", store)
        elif action == "mileage_history":
            payload = academic.mileage_advice(message, store)
        elif action == "registration":
            payload = academic.registration(message, store, bearer)
        elif action == "freshman_quota":
            match = academic.TERM.search(message)
            term = f"{match[1]}-{match[2]}" if match else academic.current_term()
            payload = academic.answer(action, "신입생 신청 단계에 적용되는 공식 분반별 정원은 미확인입니다.",
                                      "INSUFFICIENT_EVIDENCE", result={
                                          "quota": None, "policy": academic.registration_policy(term, 1, "unverified")},
                                      tools=["get_registration_policy"])
        else:
            payload = academic.course_advice(message, store, bearer, action)
        return replied(payload)
    return call


def competition(turn, inputs, _parents):
    codes = academic.mileage_codes(turn.message)
    if len(codes) != 1:
        return replied(academic.answer("competition_compare", "비교할 공식 학정번호 하나를 알려주세요.",
                                      "INSUFFICIENT_EVIDENCE"))
    rows = mileage_records(turn.store, code=codes[0])
    catalogue_rows, scope = term_catalogue(turn.store, inputs.term)
    if scope["state"] == "awaiting_official":
        return missing_catalogue("competition_compare", inputs.term)
    eligible = {row["id"] for row in catalogue_rows if row["course_code"] == codes[0] and row["status"] == "open"}
    items = []
    for row in rows:
        if row["term"] != inputs.term or row["section_id"] not in eligible or row["status"] != "open":
            continue
        if turn.context.campus and row["campus"] != turn.context.campus:
            continue
        observed = row["observation"] or {}
        cap = observed.get("per_course_cap")
        if type(cap) is int and cap > 0:
            reference = joint_competition(rows, row, cap)
            items.append({"section_id": row["section_id"], "section_key": row["section_key"], "term": row["term"],
                          "campus": row["campus"], "official_cap": cap, "reference": reference,
                          "source_url": PORTAL})
    items.sort(key=lambda item: (item["reference"]["competition_ratio"] is None,
                                 item["reference"]["competition_ratio"] or 0, item["section_key"]))
    known = any(item["reference"]["competition_ratio"] is not None for item in items)
    top = [item for item in items if item["reference"]["competition_ratio"] is not None][:5]
    digest = " · ".join(f"{item['section_key']} 과거 가중 {item['reference']['competition_ratio']:.2f}배, "
                        f"공식 상한 {item['official_cap']}점" for item in top)
    return replied(academic.answer("competition_compare", digest or "비교 가능한 공개 집계가 없습니다.",
                                  "PARTIAL_ANSWER" if known else "INSUFFICIENT_EVIDENCE",
                                  result={"items": items, "target_term": inputs.term},
                                  citations=[{"source_url": top[0]["source_url"], "source_code": "YONSEI",
                                              "title": "연세포탈 과거 마일리지 공개 집계"}] if top else [],
                                  uncertainties=["분반별 수강 자격과 실제 선발 하한은 미확인입니다."],
                                  tools=["compare_course_competition"]))


def registration_type(turn, inputs, parents):
    raw = parents["profile"].value.get("academic_profile") or {}
    state = turn.context
    year = raw.get("progression_year") or state.mileage_year or state.freshman_year
    if "transfer" in (raw.get("admission_type") or "") or state.registration_entry == "transfer":
        result = {"type": "transfer", "status": "SEPARATE_WINDOW_UNVERIFIED"}
    elif state.registration_entry == "priority":
        result = {"type": "priority", "status": "SEPARATE_WINDOW_UNVERIFIED"}
    elif state.registration_entry == "returning" and year != 1:
        result = {"type": "returning", "status": "SEPARATE_WINDOW_UNVERIFIED"}
    elif year == 1:
        entry = "returning" if state.registration_entry == "returning" else "first_entry" if (
            state.registration_entry == "first_entry") else "continuing"
        cohort = parents["profile"].value.get("cohort")
        admission_semester = raw.get("admission_semester")
        if entry == "first_entry" and cohort and admission_semester:
            admission_term = (cohort, admission_semester)
            target_term = tuple(map(int, inputs.term.split("-")))
            if target_term < admission_term:
                return ToolOutput(status="REGISTRATION_TYPE_UNVERIFIED", value={
                    "term": inputs.term, "progression_year": year, "type": "unverified",
                    "status": "REGISTRATION_TYPE_UNVERIFIED",
                })
            if target_term > admission_term:
                entry = "continuing"
        official = academic.registration_policy(inputs.term, year, entry)
        result = {"type": "first_year", "status": official["status"], "policy": official, "entry": entry}
    elif year in {2, 3, 4} and turn.profile_id:
        request = MileageRequest(settings=PersonalTimetableRequest(term=inputs.term, campus_only=state.campus),
                                 progression_year=year, entry="regular", available_budget=state.mileage_budget,
                                 college="commerce_economics" if state.mileage_commerce else None)
        mileage, official = eligibility_policy(parents["profile"].value, request)
        result = {"type": "regular_mileage" if mileage else "unverified", "status": official["status"],
                  "policy": official, "available_budget": mileage.budget if mileage else None}
    else:
        result = {"type": "unverified", "status": "REGISTRATION_TYPE_UNVERIFIED"}
    return ToolOutput(status=result["status"], value={"term": inputs.term, "progression_year": year, **result})


def linked_roadmap(turn, inputs, parents):
    if parents["catalogue"].status != "AVAILABLE":
        return ToolOutput(status="LINKED_CATALOGUE_UNAVAILABLE")
    active = workspace_state(turn.profile_id, turn.bearer, turn.store)["active_roadmap_id"]
    if active:
        saved = stored_by_id(turn.profile_id, active, turn.bearer, turn.store)
        signature = plan_signature(parents["profile"].value, catalogue_input(turn.store))
        current = mark_stale(saved, signature)
        row = next((term for term in current["plan"].get("terms", ()) if term["term"] == inputs.term), None)
        if not current["needs_revalidation"] and row and row["courses"]:
            return ToolOutput(status="AVAILABLE", value={"id": active, "term": inputs.term})
    return ToolOutput(status="LINKED_ROADMAP_UNAVAILABLE")


def planning(action):
    def call(turn, _inputs, parents):
        scope = parents.get("catalogue")
        if scope and scope.status == "AWAITING_OFFICIAL_CATALOGUE":
            return missing_catalogue(action, turn.context.term)
        link = parents.get("linked_roadmap")
        if link and not link.value:
            return replied(academic.answer(action, "현재 검증된 활성 로드맵에서 해당 학기 과목을 확인해 주세요.",
                                           "INSUFFICIENT_EVIDENCE", uncertainties=[link.status]))
        context = turn.context
        scoped_timetable = (action == "roadmap" and "timetable" in turn.intents.secondary and
                            not re.search(r"모든\s*학기|매\s*학기|전\s*학기|학기마다", turn.message))
        if scoped_timetable:
            context = context.model_copy(update={ "free_days": set(), "morning": False, "evening": False, "earliest_start": None, "latest_end": None,
                                                 "preserve_sections": False, "minimum": None,
                                                 "exclude_afternoon": False, "minimum_break": 0,
                                                 "travel_minutes": None, "mileage_attendance_limit": None})
        if action == "roadmap" and context.target_term is None and turn.profile_id:
            saved = preference_row(turn.store, turn.bearer, turn.profile_id).get("target_term")
            if saved and context.term and saved >= context.term:
                context = context.model_copy(update={"target_term": saved})
        snapshot = {"snapshot": parents["profile"].value} if action == "roadmap" and "profile" in parents else {}
        topics = {key for key in INTEREST_WORDS if title_matches(turn.message, {key})} if re.search(
            r"분야|위주|관심|관련|진로", turn.message
        ) and not re.search(r"관심.{0,8}없|선호.{0,8}(?:취소|제외|해제)|추천하지", turn.message) else set()
        response = academic.planning(action, context, turn.profile_id, turn.fixed_sections, turn.store, turn.bearer,
                                     roadmap_id=UUID(link.value["id"]) if link else None,
                                     interests=topics, cancelled=turn.cancelled, **snapshot)
        if scoped_timetable:
            response["condition_scope"] = {"timetable_term": context.term, "roadmap_has_annual_schedule_guarantee": False}
        return replied(response)
    return call


def roadmap_conversation(action):
    def call(turn, _inputs, _parents):
        response, context = academic.roadmap_conversation(
            action, turn.message, turn.profile_id, turn.context, turn.store, turn.bearer, cancelled=turn.cancelled,
            hypothetical=turn.intents.hypothetical)
        return replied(response, context)
    return call


def missing_catalogue(action, term):
    return replied(academic.answer(action, f"{term} 공식 개설 자료를 기다리고 있습니다.",
                                  "AWAITING_OFFICIAL_CATALOGUE", result={"target_term": term},
                                  uncertainties=["과거 개설 자료는 이 학기의 확정 분반으로 사용할 수 없습니다."]))


def strategy(turn, inputs, parents):
    scope, enrollment = parents["catalogue"], parents["registration"].value
    if scope.status == "AWAITING_OFFICIAL_CATALOGUE":
        return missing_catalogue(turn.intents.primary, inputs.term)
    ctx = turn.context
    scoped = {}
    if timetable := parents.get("timetable"):
        result = timetable.response.get("result") or {}
        check = validate_combined_result(result, ctx, profile_id=turn.profile_id)
        if check or not result.get("selected_ids") or result.get("status") not in {
            "VERIFIED_TIMETABLE", "CONDITIONAL_TIMETABLE"
        }:
            return replied(academic.answer(turn.intents.primary, "공식 분반의 검산된 시간표가 필요합니다.",
                                           "INSUFFICIENT_EVIDENCE",
                                           uncertainties=["verified_timetable_required"]))
        credits = float(result["credits"])
        ctx = ctx.model_copy(update={"maximum": credits, "target": credits})
        scoped = {"pins": frozenset(UUID(item) for item in result["selected_ids"]),
                  "roadmap_id": UUID(result["roadmap_id"])}
    if enrollment["type"] == "first_year":
        if not turn.profile_id and ctx.declared_cohort is None:
            return replied(academic.answer("freshman", "입학 학번 또는 본인 학사 프로필을 알려주세요.",
                                           "INSUFFICIENT_EVIDENCE"))
        entry = "regular" if enrollment.get("entry") == "continuing" else ctx.registration_entry
        state = ctx.model_copy(update={"action": "freshman", "freshman_year": 1, "registration_entry": entry})
        output, state = academic.freshman_chat(turn.message, state, turn.profile_id, turn.fixed_sections,
                                              turn.store, turn.bearer, **scoped)
        return replied(output, state)
    if enrollment["type"] == "regular_mileage":
        output, state = academic.mileage_chat(turn.message, ctx.model_copy(update={"action": "mileage_strategy",
                                                                                  "mileage_year": enrollment["progression_year"]}),
                                              turn.profile_id, turn.fixed_sections, turn.store, turn.bearer, **scoped)
        return replied(output, state)
    prompt = ("편입·복학·우선 신청의 적용 단계는 공식 확인이 필요합니다."
              if enrollment["status"] == "SEPARATE_WINDOW_UNVERIFIED" else
              "적용할 신청 유형을 확인할 수 없습니다. 본인 학사 프로필, 신청 학년과 소속을 확인해 주세요.")
    return replied(academic.answer(turn.intents.primary, prompt, "INSUFFICIENT_EVIDENCE",
                                   uncertainties=[enrollment["status"]]))


def verify(turn, _inputs, parents):
    out = parents["main"].response
    enrollment = parents.get("registration")
    violations = validate_combined_result(out.get("result"), parents["main"].context or turn.context,
                                          profile_id=turn.profile_id, registration_type=enrollment.value["type"]
                                          if enrollment else None)
    if timetable := parents.get("timetable"):
        secondary = validate_combined_result(timetable.response.get("result"), turn.context, profile_id=turn.profile_id)
        violations = sorted(set(violations) | set(secondary))
        if turn.intents.linked_roadmap and out.get("result") and enrollment:
            strategy_plan = out["result"].get("primary_timetable") or {}
            timetable_plan = timetable.response.get("result") or {}
            actual = set(strategy_plan.get("selected_ids", ())) or {row["id"] for row in strategy_plan.get("sections", ())}
            if actual and actual != set(timetable_plan.get("selected_ids", ())):
                violations.append("registration_timetable_mismatch")
    return ToolOutput(status="INCONSISTENT_RESULT" if violations else "CHECKED", value={"violations": violations})


def registry():
    return {
        "get_student_snapshot": Tool(profile, "본인 학사 자료 및 신청 유형 입력", "declared_or_profile", parallel=True),
        "read_student_enrollment": Tool(credit_details, "본인의 수강 중 과목 조회", "profile"),
        "calculate_term_credits": Tool(credit_details, "학기별 신청·취득학점과 GPA", "profile", "preview"),
        "calculate_major_gpa": Tool(credit_details, "채택 규칙에 따른 전공 분류의 독립 GPA", "profile", "preview"),
        "compare_portal_credits": Tool(credit_details, "포탈 대조 가능 여부 및 계산값", "profile"),
        "calculate_credits": Tool(credits, "취득학점 및 GPA", "profile", "preview"),
        "calculate_credit_goal": Tool(credit_goal, "목표 누적 GPA에 필요한 평균", "profile", "preview"),
        "audit_graduation": Tool(graduation, "A13 졸업 진단", "profile", "preview"),
        "get_graduation_evidence": Tool(graduation_evidence, "학적과 일치하는 공식 졸업 근거", "profile", parallel=True),
        "get_catalogue_availability": Tool(catalogue, "대상 학기 공식 개설 확인", "public", parallel=True, requires_term=True),
        "determine_registration_type": Tool(registration_type, "학사 범위와 공식 신청 방식 확인", "declared_or_profile",
                                            requires_term=True),
        "registration_strategy": Tool(strategy, "신입생 BASIC 또는 재학생 공동 최적화와 실패 복구", "declared_or_profile",
                                      "preview", version="13-fix", requires_term=True),
        "search_academic_knowledge": Tool(direct("rules"), "공식 학사 규칙 및 적용 범위", "public", parallel=True),
        "get_registration_policy": Tool(direct("registration"), "공식 신청 규정·동점 순서", "public", parallel=True),
        "get_freshman_quota": Tool(direct("freshman_quota"), "신입생 신청 집단의 정원 범위", "public", parallel=True),
        "get_section_capacity": Tool(direct("capacity"), "공식 정원 관측과 증원 근거", "public", parallel=True),
        "get_mileage_history": Tool(direct("mileage_history"), "공개 마일리지 신청 집계", "public", parallel=True),
        "compare_course_competition": Tool(competition, "목표 학기 분반과 최근성 적용 과거 경쟁", "public",
                                           parallel=True, requires_term=True),
        "search_courses": Tool(direct("course"), "과목·분반·공식 계획서", "public", parallel=True),
        "get_course_review_evidence": Tool(direct("review"), "공식 평가와 승인 후기 근거", "public", parallel=True),
        "rank_courses": Tool(planning("recommendation"), "공식 학사 및 강의 선호 추천", "profile", "preview"),
        "generate_timetable": Tool(planning("timetable"), "공식 분반 시간표 및 독립 제약 검사", "profile", "preview"),
        "generate_roadmap": Tool(planning("roadmap"), "부족 학사요건을 반영한 학기별 로드맵", "profile", "preview"),
        "read_linked_roadmap": Tool(linked_roadmap, "검산된 활성 계획에서 대상 학기 조회", "profile", requires_term=True),
        "get_active_roadmap": Tool(roadmap_conversation("roadmap_current"), "본인의 활성 졸업 계획", "profile"),
        "get_roadmap_conditions": Tool(roadmap_conversation("roadmap_conditions"), "활성 계획의 저장 조건", "profile"),
        "refine_roadmap": Tool(roadmap_conversation("roadmap_refine"), "활성 계획 기반 개인화 및 독립 검산", "profile", "preview"),
        "compare_roadmaps": Tool(roadmap_conversation("roadmap_compare"), "본인이 저장한 두 계획 비교", "profile"),
        "request_roadmap_selection": Tool(roadmap_conversation("roadmap_choose"), "계획 선택 확인 화면 안내", "profile"),
        "validate_combined_result": Tool(verify, "학사·시간표·마일리지 통합 일관성 검증", "session", "validate"),
    }
