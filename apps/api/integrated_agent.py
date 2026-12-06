"""Compose scoped academic evidence and planning results for one conversational turn."""

import re
from time import perf_counter
from urllib.parse import parse_qsl, urlsplit

from pydantic import ValidationError

from apps.api import academic_chat as academic
from apps.api.agent_intents import RequestIntents, analyze_request
from apps.api.agent_provider import select_plan
from apps.api.agent_tools import Turn, registry
from apps.api.agent_workflow import WORKFLOW_SECONDS, Task, ToolOutput, execute
from apps.api.local_llm import (
    ambiguity,
    canonical_message,
    private_projection,
    proposed_context,
)
from apps.api.openai_hybrid import INTENTS, OpenAIProvider, signals
from apps.api.planning_outcome import planning_outcome
from apps.api.semantic_request import interpret
from apps.api.student_store import StudentStore

DIRECT = {
    "rules": "search_academic_knowledge", "registration": "get_registration_policy",
    "capacity": "get_section_capacity", "mileage_history": "get_mileage_history",
    "freshman_quota": "get_freshman_quota", "course": "search_courses", "review": "get_course_review_evidence",
    "competition_compare": "compare_course_competition",
    "roadmap_current": "get_active_roadmap", "roadmap_conditions": "get_roadmap_conditions", "roadmap_refine": "refine_roadmap",
    "roadmap_compare": "compare_roadmaps", "roadmap_choose": "request_roadmap_selection",
}
PLANNING = {"roadmap": "generate_roadmap", "timetable": "generate_timetable", "recommendation": "rank_courses"}
STRATEGY = {"mileage_strategy", "freshman", "first_year"}
CREDIT_DETAILS = {"term_credit": "calculate_term_credits", "major_credit": "calculate_major_gpa",
                  "credit_comparison": "compare_portal_credits", "student_records": "read_student_enrollment"}
CONFLICTS = {
    "enrollment_term_conflict": "조회할 수강 범위와 학기를 하나만 지정해 주세요. 저장한 계획은 유지했습니다.",
    "hypothetical_scope": "비교할 과목과 기준 계획을 알려 주세요. 현재 조건은 유지했습니다.",
    "unsupported_soft_clock": "희망 시간과 필수 시간 제한 중 어느 쪽인지 확인해 주세요. 현재 조건은 유지했습니다.",

    "credit_bounds_conflict": "최소 학점이 최대 학점보다 높습니다.",
    "target_credit_conflict": "목표 학점이 최소·최대 학점 범위를 벗어납니다.",
    "hours_conflict": "오전과 오후를 모두 제외하는 조건을 확인해 주세요.",
    "course_constraints_conflict": "같은 과목이 필수와 제외 조건에 있습니다.",
    "invalid_conditions": "학기, 학점 또는 시간표 조건을 확인해 주세요.",
    "ambiguous_course": "미시·거시 과목은 원론과 전공 과목이 있습니다. 과목명 또는 학정번호를 확인해 주세요.",
    "ambiguous_edit": "변경하거나 되돌릴 조건을 지정해 주세요. 기존 계획 조건을 유지했습니다.",
    "missing_credit_base": "기존에 정한 목표 학점이 없습니다. 새 목표 학점을 알려 주세요.",
    "quoted_condition": "인용한 문장은 계획 변경으로 처리하지 않았습니다. 확인하거나 변경할 조건을 지정해 주세요.",
    "ambiguous_weekday_preference": "공강 조건을 해제할지, 해당 요일의 수업을 선호하는지 확인해 주세요.",
}
LOCAL_SCOPE = {"credit", "credit_goal", "graduation", "roadmap", "timetable", "course", "capacity", "mileage_history",
               "registration", "rules", "first_year", "freshman", "freshman_quota", "mileage_strategy"}
PROMPT_FIELDS = ("term", "target_term", "target", "minimum", "maximum", "free_days", "mileage_soft_days",
                 "morning", "mileage_soft_morning", "evening", "mileage_soft_evening", "campus",
                 "required", "excluded", "preferred_courses", "mileage_locks", "mileage_floors")


def state_operations(before, after):
    changes = []
    for field in PROMPT_FIELDS:
        old, new = getattr(before, field), getattr(after, field)
        if old == new:
            continue
        operation = "remove" if not new else "add" if not old or isinstance(old, set) and old < new else "replace"
        changes.append({"field": field, "operation": operation})
    return changes


def workflow_alternative(intents, features, message):
    scoped_to_timetable = re.search(r"이번\s*학기만|시간표만|로드맵.{0,12}(?:빼|말고|하지 마)|"
                                  r"(?:나누지|분산하지|졸업 계획은).{0,9}(?:말|빼|않)", message)
    if (not scoped_to_timetable and not intents.needs and intents.primary == "timetable"
            and {"degree", "distribute_terms"} <= set(features)):
        return "roadmap"
    return None


def hybrid_interpret(request, message, intents, before, after):
    features = signals(message)
    changes = state_operations(before, after)
    complex_edit = (len(changes) > 1 or {"reference", "change"} <= set(features)
                    or bool({"keep", "remove"} & set(features)) and bool(changes))
    comparison = bool({"preference", "degree"} & set(features)) and intents.primary == "roadmap"
    alternative = workflow_alternative(intents, features, message)
    if (not request or intents.needs or intents.linked_roadmap or intents.primary not in INTENTS
            or not (alternative or complex_edit or comparison or intents.secondary or
                    intents.primary == "unknown" and len(set(features)) >= 4)):
        return None
    return OpenAIProvider.run(*request, features, intents.primary,
                              tuple(change["operation"] for change in changes) or ("keep",),
                              alternative=alternative)


def apply_model_selection(remote, message, intents, context):
    if not remote:
        route = "CLARIFICATION_REQUIRED" if intents.needs or intents.primary == "unknown" else "BASIC_DIRECT"
        return intents, context, route
    if remote.get("status") == "OPENAI_SCHEMA_REJECTED":
        return intents, context, "HYBRID_REJECTED"
    if remote.get("status") != "OPENAI_VALIDATED" or remote.get("ledger") != "settled":
        return intents, context, "BASIC_FALLBACK"
    decision = remote.get("decision")
    alternative = workflow_alternative(intents, signals(message), message)
    if decision == "alternative" and alternative:
        secondary = tuple(item for item in intents.secondary if item != alternative)
        if "시간표도" in message and "timetable" not in secondary:
            secondary = (*secondary, "timetable")
        return RequestIntents(alternative, secondary), context.model_copy(update={"action": alternative}), "HYBRID_ACCEPTED"
    if decision == "clarify" and intents.primary == "unknown":
        return intents, context, "CLARIFICATION_REQUIRED"
    if decision in ({"basic"} if alternative else {"apply", "compare"}):
        return intents, context, "HYBRID_CONFIRMED"
    return intents, context, "HYBRID_REJECTED"


def projected_changes(before, after):
    return {field: getattr(after, field) if not isinstance(getattr(after, field), set)
            else sorted(getattr(after, field)) for field in PROMPT_FIELDS if getattr(before, field) != getattr(after, field)}


def interpret_with_local(local, message, legacy, previous, intents, context):
    projection = private_projection(message)
    if not projection or intents.needs or intents.primary not in LOCAL_SCOPE | {"unknown"}:
        local.status = "BASIC_FAST_PATH"
        return message, intents, context, False
    alternate, expanded = proposed_context(message, legacy, previous, intents, context)
    changed = (alternate, expanded) != (intents, context)
    if not changed and (local.config.mode == "HYBRID" or intents.primary == "unknown"):
        local.status = "BASIC_FAST_PATH"
        return message, intents, context, False
    protects_explicit = expanded.required != context.required or expanded.free_days != context.free_days
    options = {} if protects_explicit else {"basic": {
        "primary": intents.primary, "secondary": intents.secondary, "changes": projected_changes(previous, context),
    }}
    if changed:
        options["explicit"] = {"primary": alternate.primary, "secondary": alternate.secondary,
                               "changes": projected_changes(previous, expanded)}
    selected = local.choose("interpret", {"academic_terms": projection, "changes_only": True}, options)
    if selected == "explicit" or protects_explicit:
        return canonical_message(message), alternate, expanded, selected == "explicit"
    return message, intents, context, selected == "basic"


def plan_workflow(intents):
    action = intents.primary
    selected = {action, *intents.secondary}
    if action in {"roadmap", "major_credit", "credit_comparison"}:
        selected.add("graduation")
    if intents.linked_roadmap:
        selected.add("timetable")
    tasks = []
    if selected & {"credit", "credit_goal", "graduation", "roadmap", *STRATEGY, *CREDIT_DETAILS} or intents.linked_roadmap:
        tasks.append(Task(id="profile", tool="get_student_snapshot"))
    if selected & {"timetable", "recommendation", *STRATEGY}:
        tasks.append(Task(id="catalogue", tool="get_catalogue_availability"))
    if intents.linked_roadmap:
        tasks.append(Task(id="linked_roadmap", tool="read_linked_roadmap", dependencies=("profile", "catalogue")))
    if action in STRATEGY:
        tasks.append(Task(id="registration", tool="determine_registration_type", dependencies=("profile",)))
        dependencies = ("catalogue", "registration", "timetable") if intents.linked_roadmap else ("catalogue", "registration")
        tasks.append(Task(id="main", tool="registration_strategy", dependencies=dependencies))
    elif action in PLANNING:
        deps = ("graduation", "profile") if action == "roadmap" else ("catalogue",)
        if action == "timetable" and intents.linked_roadmap:
            deps = (*deps, "linked_roadmap")
        if action == "roadmap" and "recommendation" in selected:
            deps = (*deps, "recommendation")
        tasks.append(Task(id="main", tool=PLANNING[action], dependencies=deps))
    elif action in DIRECT:
        tasks.append(Task(id="main", tool=DIRECT[action]))
    elif action == "credit_goal":
        tasks.append(Task(id="main", tool="calculate_credit_goal", dependencies=("profile",)))
    elif action in CREDIT_DETAILS:
        depends = ("profile", "graduation") if action in {"major_credit", "credit_comparison"} else ("profile",)
        tasks.append(Task(id="main", tool=CREDIT_DETAILS[action], dependencies=depends))
    if "graduation" in selected:
        tasks.append(Task(id="graduation", tool="audit_graduation", dependencies=("profile",)))
        tasks.append(Task(id="evidence", tool="get_graduation_evidence", dependencies=("profile", "graduation")))
    if "credit" in selected:
        tasks.append(Task(id="credit", tool="calculate_credits", dependencies=("profile",)))
    if "timetable" in selected and (action == "roadmap" or action in STRATEGY and intents.linked_roadmap):
        dependencies = ("catalogue", "linked_roadmap") if intents.linked_roadmap else ("catalogue",)
        tasks.append(Task(id="timetable", tool="generate_timetable", dependencies=dependencies))
    if "recommendation" in selected and action != "recommendation":
        dependencies = ("catalogue", "graduation") if "graduation" in selected else ("catalogue",)
        tasks.append(Task(id="recommendation", tool="rank_courses", dependencies=dependencies))
    if action in STRATEGY | PLANNING.keys():
        deps = ("main", "registration") if action in STRATEGY else ("main",)
        if "timetable" in selected and (action == "roadmap" or action in STRATEGY and intents.linked_roadmap):
            deps = (*deps, "timetable")
        tasks.append(Task(id="validate", tool="validate_combined_result", dependencies=deps))
    return tuple(tasks)


def citation_url(raw):
    if not isinstance(raw, str):
        return None
    try:
        url = urlsplit(raw)
        host = url.hostname or ""
        query = dict(parse_qsl(url.query, keep_blank_values=True, max_num_fields=4))
    except ValueError:
        return None
    if (url.scheme == "https" and (host == "yonsei.ac.kr" or host.endswith(".yonsei.ac.kr"))
            and not url.username and not url.password and not url.fragment
            and query.keys() <= {"articleNo", "mode", "boardNo"}
            and all(value in {"", "view", "list"} if key == "mode" else value.isdecimal()
                    for key, value in query.items())):
        return raw
    return None


def citations_from(results):
    citations = {}
    for out in results:
        for source in out.get("citations", []):
            metadata = source.get("metadata") or {}
            title = source.get("title") or source.get("source_code") or source.get("source") or "공식 학사 근거"
            identifier = str(source.get("id") or source.get("source_code") or title)
            citation = {"id": identifier, "title": title, "locator": source.get("locator") or "",
                        "fact": source.get("fact") or "", "status": source.get("status") or "UNVERIFIED",
                        "source_code": source.get("source_code"), "source_kind": source.get("source_kind"),
                        "metadata": {key: metadata[key] for key in (
                            "term", "cohort", "first", "last", "route", "major", "campus", "publication_year", "observed_at",
                        ) if key in metadata},
                        "source_url": citation_url(source.get("source_url") or source.get("url"))}
            citations.setdefault((identifier, citation["locator"], citation["fact"]), citation)
    return list(citations.values())[:18]


def workflow_status(reply, components, records):
    status = reply.get("answer_status")
    if status == "TOOL_ERROR":
        return "PARTIAL" if any(row.get("result") is not None for row in components) else "ERROR"
    if reply.get("status") == "blocked" or status == "DATA_RESTRICTED":
        return "BLOCKED"
    if status == "AWAITING_OFFICIAL_CATALOGUE":
        return "AWAITING_OFFICIAL_CATALOGUE"
    if status in {"AUTH_REQUIRED", "INSUFFICIENT_EVIDENCE"}:
        return "PARTIAL" if components else "NEEDS_CLARIFICATION"
    result = reply.get("result")
    if isinstance(result, dict) and str(result.get("status", "")).startswith(("INFEASIBLE", "NO_FEASIBLE")):
        return "INFEASIBLE"
    if (status in {"PARTIAL_ANSWER", "CONFLICTING_EVIDENCE"}
            or any(row["answer_status"] != "VERIFIED_ANSWER" for row in components)
            or any(step["status"] in {"TOOL_ERROR", "TOOL_UNAVAILABLE", "DEADLINE_REACHED", "DEPENDENCY_FAILED",
                                      "INPUT_INVALID", "OUTPUT_INVALID"} for step in records)):
        return "PARTIAL"
    return "COMPLETE"


def retain_roadmap_draft(action, reply, validation):
    return (action == "roadmap" and reply.get("answer_status") == "INSUFFICIENT_EVIDENCE"
            and reply.get("missing_inputs") == ["target_graduation_term"]
            and validation is not None and not validation["violations"])


def integrated_reply(message, legacy, profile_id, previous, fixed_sections, store, bearer, legacy_dispatch,
                     *, provider=None, parallel=True, openai_request=None, cancelled=None,
                     portal_summary=(), portal_history=()):
    started = perf_counter()
    tools = registry()
    analysis_started = perf_counter()
    meaning = interpret(message)
    try:
        intents, context = analyze_request(message, legacy, previous, meaning=meaning)
    except ValidationError:
        intents, context = RequestIntents("unknown", needs=("invalid_conditions",)), previous
    if ambiguity(message) and intents.primary in (STRATEGY | PLANNING.keys()):
        intents, context = RequestIntents(intents.primary, needs=("ambiguous_course",)), previous
    enriched, expanded = proposed_context(message, legacy, previous, intents, context)
    if not intents.linked_roadmap and not intents.hypothetical and not (intents.needs or re.search(
        r"제외하지|필수로 하지|공강.{0,12}(?:하지|아니어도|싫)", message
    )) and (expanded.required != context.required or expanded.free_days != context.free_days):
        message, intents, context = canonical_message(message), enriched, expanded
    remote = hybrid_interpret(None if intents.hypothetical else openai_request, message, intents, previous, context)
    intents, context, route = apply_model_selection(remote, message, intents, context)
    action = intents.primary
    analysis_ms = round((perf_counter() - analysis_started) * 1000, 2)
    planning_started = perf_counter()
    tasks = plan_workflow(intents) if not intents.needs else ()
    tasks, provider_info = select_plan(tasks, tools, provider=provider if tasks else None,
                                       intent=action, term=context.term)
    planning_ms = round((perf_counter() - planning_started) * 1000, 2)
    turn = Turn(message, intents, context, profile_id, fixed_sections, store, bearer, legacy_dispatch,
                cancelled=cancelled, portal_summary=tuple(portal_summary) if action == "credit_comparison" else (),
                portal_history=tuple(portal_history) if action == "credit_comparison" else ())
    track_version = profile_id and action in STRATEGY | PLANNING.keys() and tasks and isinstance(
        getattr(store, "store", store), StudentStore
    )
    version = academic.roadmap_evidence_version(profile_id, bearer, store) if track_version else None
    results, records = execute(tasks, tools, turn, parallel=parallel, deadline=started + WORKFLOW_SECONDS,
                               cancelled=cancelled)
    compose_started = perf_counter()
    key = action if action in {"credit", "graduation"} else "main"
    primary = results.get(key)
    validation = results.get("validate")
    if version and primary and primary.response and primary.response.get("result") and (
            academic.roadmap_evidence_version(profile_id, bearer, store) != version):
        validation = ToolOutput(status="INCONSISTENT_RESULT", value={"violations": ["academic_evidence_changed"]})
    grades = {step["id"]: step["status"] for step in records}
    if action in {"blocked", "save"}:
        reply = legacy_dispatch(message, None) | {"answer_status": "INSUFFICIENT_EVIDENCE", "model_mode": academic.MODE,
                                                  "llm_called": False, "citations": []}
    elif intents.needs:
        reply = academic.answer(action, " ".join(CONFLICTS[item] for item in intents.needs), "INSUFFICIENT_EVIDENCE")
    elif not tasks:
        reply = academic.answer(action, "공식 학사규정, 학점·졸업 진단, 과목 또는 수강계획을 질문해 주세요.",
                                "INSUFFICIENT_EVIDENCE")
    elif validation and validation.value["violations"]:
        reply = academic.answer(action, "계산 결과가 요청 조건과 일치하는지 확인하지 못했습니다.", "TOOL_ERROR",
                                uncertainties=validation.value["violations"])
        turn.context = context
    elif primary and primary.response:
        reply = primary.response
        if "validate" in grades and not validation:
            reply = reply | {"save_draft": None, "status": "PARTIAL_ANSWER", "answer_status": "PARTIAL_ANSWER",
                             "uncertainties": [*reply.get("uncertainties", []), "통합 결과 검증을 완료하지 못했습니다."]}
    elif grades.get(key) == "PROFILE_REQUIRED" or action == "roadmap" and not profile_id:
        reply = academic.answer(action, "학사 프로필을 선택해 주세요.", "AUTH_REQUIRED")
    else:
        reply = academic.answer(action, "도구 결과를 확인하지 못했습니다.", "TOOL_ERROR",
                                uncertainties=[grades.get(key, "WORKFLOW_ERROR")])
    components = []
    forbid_save = intents.hypothetical or meaning.forbid_save
    for name in intents.secondary:
        step = results.get(name)
        if step and step.response and not (name == "timetable" and validation and validation.value["violations"]):
            detail = planning_outcome(name, step.response, validation.value if validation else None)
            component = step.response | ({"planning_outcome": detail} if detail else {})
            if forbid_save or (name == "timetable" and "validate" in grades and not validation):
                component["save_draft"] = None
            components.append(component)
    proof = results.get("evidence")
    citations = citations_from([reply, *components, *([proof.response] if proof and proof.response else [])])
    if forbid_save:
        reply = reply | {"save_draft": None}
    provider_info = provider_info | {"route": route}
    if remote:
        used = route in {"HYBRID_ACCEPTED", "HYBRID_CONFIRMED"}
        decision = remote.get("decision")
        provider_info = {key: value for key, value in remote.items() if key != "decision"} | {
            "mode": "HYBRID_OPENAI" if used else "BASIC", "route": route,
            "fallback": route in {"HYBRID_REJECTED", "BASIC_FALLBACK"},
        }
        reply = reply | {"model_mode": provider_info["mode"], "llm_called": bool(remote["external_calls"])}
        if route == "CLARIFICATION_REQUIRED" and decision == "clarify":
            reply["answer"] = "어떤 학기·과목 또는 조건을 계획에 반영할지 알려 주세요."
    enrollment = results.get("registration")
    source = results.get("catalogue")
    validated_plan = (validation is not None and not validation.value["violations"] and primary and primary.response
                      and primary.status in {"VERIFIED_ANSWER", "PARTIAL_ANSWER"} and bool(primary.response.get("result")))
    committed = action not in STRATEGY | PLANNING.keys() or validated_plan
    next_context = turn.context if committed and action != "competition_compare" and not intents.needs else previous
    if not committed and retain_roadmap_draft(action, reply, validation.value if validation else None):
        next_context = context
    if not committed and not previous.action and not profile_id and route == "BASIC_DIRECT" and not intents.hypothetical:
        # A first turn without a profile stores its explicit draft constraints for the next turn.
        next_context = context
    if intents.hypothetical:
        next_context = previous
    return reply | {
        "request_mode": "read" if intents.enrollment else meaning.mode.value,
        "primary_intent": action, "secondary_intents": list(intents.secondary), "components": components,
        "executed_tools": [step["tool"] for step in records if step["input_valid"]],
        "workflow_dependencies": {task.id: list(task.dependencies) for task in tasks},
        "citations": citations, "workflow_status": workflow_status(reply, components, records),
        "registration_scope": enrollment.value if enrollment else None, "catalogue_scope": source.value if source else None,
        "validation": validation.value if validation else None,
        "planning_outcome": planning_outcome(action, reply, validation.value if validation else None),
        "state_changes": state_operations(previous, next_context),
        "trace": {"tasks": records, "total_ms": round((perf_counter() - started) * 1000, 2),
                  "analysis_ms": analysis_ms, "planning_ms": planning_ms,
                  "composition_ms": round((perf_counter() - compose_started) * 1000, 2),
                  "unique_reads": getattr(store, "requests", 0), "read_cache_hits": getattr(store, "hits", 0)},
        "provider": provider_info,
    }, next_context
