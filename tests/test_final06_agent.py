"""Verify ordering, scoped conditions, provisional evidence and cancellation."""

from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID

import pytest

from apps.api.academic_chat import Context
from apps.api.agent import parse_intent
from apps.api.agent_intents import RequestIntents, analyze_request
from apps.api.agent_tools import registry
from apps.api.agent_workflow import Task, Tool, ToolOutput, execute, ordered_layers
from apps.api.audit_comparison import PortalTermTotal, compare_history
from apps.api.integrated_agent import integrated_reply, plan_workflow


def test_scoped_strategy_uses_the_checked_timetable_before_registration():
    request = "2026-2 기존 로드맵에서 금요일 공강 시간표와 마일리지 배분해 줘"
    intent, context = analyze_request(request, parse_intent(request), Context())
    assert intent == RequestIntents("mileage_strategy", ("timetable",), linked_roadmap=True)
    assert context.term == "2026-2" and context.free_days == {4}
    tasks = {task.id: task for task in plan_workflow(intent)}
    assert set(tasks["linked_roadmap"].dependencies) == {"profile", "catalogue"}
    assert "linked_roadmap" in tasks["timetable"].dependencies
    assert set(tasks["main"].dependencies) == {"catalogue", "registration", "timetable"}
    assert {"main", "timetable"}.issubset(tasks["validate"].dependencies)
    assert {task.tool for task in tasks.values()} <= registry().keys()


@pytest.mark.parametrize(("suffix", "validated", "save_allowed"), [
    ("", True, True), (" 저장하지 마.", True, False), ("", False, False),
])
def test_compound_timetable_draft_respects_save_permission(monkeypatch, suffix, validated, save_allowed):
    draft = {"kind": "timetable", "section_ids": ["synthetic-section"]}
    main = {"status": "VERIFIED_ANSWER", "answer_status": "VERIFIED_ANSWER", "result": {"items": []}}
    secondary = main | {"result": {"status": "VERIFIED_TIMETABLE", "sections": []}, "save_draft": draft}
    outputs = {"main": ToolOutput(status="VERIFIED_ANSWER", response=main),
               "timetable": ToolOutput(status="VERIFIED_ANSWER", response=secondary)}
    if validated:
        outputs["validate"] = ToolOutput(status="RESOLVED", value={"violations": []})
    trace = [{"id": "validate", "tool": "validate", "status": "RESOLVED" if validated else "TIMEOUT",
              "input_valid": True}]
    monkeypatch.setattr("apps.api.integrated_agent.execute", lambda *args, **kwargs: (outputs, trace))
    message = "2026-2 기존 로드맵에서 금요일 공강 시간표와 마일리지 배분해 줘." + suffix
    reply, _ = integrated_reply(message, parse_intent(message), None, Context(), [], None, None, None)
    component, = reply["components"]
    assert component["save_draft"] == (draft if save_allowed else None)


def test_recommendations_requested_before_a_roadmap_have_an_explicit_edge():
    intent = RequestIntents("roadmap", ("recommendation",))
    tasks = plan_workflow(intent)
    position = {task.id: depth for depth, layer in enumerate(ordered_layers(tasks)) for task in layer}
    assert position["profile"] < position["graduation"] < position["recommendation"] < position["main"] < position["validate"]


def test_reading_current_conditions_and_editing_an_active_plan_select_different_tools():
    for message, action in (
        ("현재 로드맵 조건을 보여 줘", "roadmap_conditions"),
        ("활성 로드맵을 수정해서 ECO2101은 제외하지 말아줘", "roadmap_refine"),
        ("'로드맵 15학점으로 바꿔 줘'라는 문구의 뜻을 알려줘", "unknown"),
    ):
        before = Context(roadmap_base_id=UUID(int=1), excluded={"ECO2101"})
        request, result = analyze_request(message, parse_intent(message), before)
        assert action == request.primary and result == before
    assert request.needs == ("quoted_condition",)


def test_failure_and_cancellation_do_not_dispatch_dependent_work():
    calls = []
    stopped = False

    def read(*_):
        calls.append("read")
        return ToolOutput(status="TOOL_UNAVAILABLE", value={"diagnostic": True})

    def run_other(*_):
        nonlocal stopped
        calls.append("other")
        stopped = True
        return ToolOutput(status="RESOLVED")

    def must_not_run(*_):
        raise AssertionError("A dependent or cancelled preview ran")

    tasks = (Task(id="read", tool="read"), Task(id="preview", tool="preview", dependencies=("read",)),
             Task(id="other", tool="other"))
    tools = {"read": Tool(read, "", "public"), "other": Tool(run_other, "", "public"),
             "preview": Tool(must_not_run, "", "public", "preview")}
    state = SimpleNamespace(intents=RequestIntents("roadmap"), context=Context(), profile_id=None)
    result, trace = execute(tasks, tools, state, cancelled=lambda: stopped)
    assert calls == ["read", "other"] and result["preview"] is None
    assert [row["status"] for row in trace] == ["TOOL_UNAVAILABLE", "CANCELLED", "DEPENDENCY_FAILED"]


def test_b02_display_precision_and_missing_terms_do_not_change_calculated_values():
    calculated = {"entries": [], "by_term": {
        "2025-1": {"portal_accounted": "3", "earned": "3", "gpa": "4.03333"},
    }}
    terms = [PortalTermTotal(term="2025-1", attempted=3, earned=3, gpa=Decimal("4.03")),
             PortalTermTotal(term="2025-2", attempted=3, earned=3, gpa=4)]
    result = compare_history(calculated, terms)
    assert {row["state"] for row in result[0]["fields"].values()} == {"MATCH"}
    assert {row["state"] for row in result[1]["fields"].values()} == {"UNVERIFIED"}
    assert calculated["by_term"]["2025-1"]["gpa"] == "4.03333"


def test_disliked_schedule_and_explicit_permission_have_different_intents():
    previous = Context(term="2026-2", free_days={4}, action="timetable")
    text = "금요일 공강을 원하지 않아. 이번 학기 시간표"
    intent, unchanged = analyze_request(text, parse_intent(text), previous)
    assert intent.needs == ("ambiguous_weekday_preference",) and unchanged == previous
    text = "금요일은 공강이 아니어도 돼. 시간표를 수정해 줘"
    intent, updated = analyze_request(text, parse_intent(text), previous)
    assert not intent.needs and not updated.free_days
