from types import SimpleNamespace

import pytest

from apps.api.academic_chat import Context
from apps.api.agent import parse_intent
from apps.api.agent_intents import analyze_request
from apps.api.agent_provider import select_plan
from apps.api.agent_tools import registry
from apps.api.agent_workflow import (
    Task,
    Tool,
    ToolOutput,
    execute,
    ordered_layers,
    validate_combined_result,
)


def test_joint_intents_and_user_conditions_are_kept():
    text = ("2026-2 졸업요건에 맞춰 18학점 시간표랑 마일리지 배분해 줘. "
            "미시경제학은 꼭 넣고 금요일은 무조건 공강, 오전은 가능하면 피해 줘.")
    request, state = analyze_request(text, {"intent": "timetable"}, Context())
    assert request.primary == "mileage_strategy"
    assert request.secondary == ("graduation",)
    assert state.term == "2026-2" and state.target == 18
    assert state.free_days == {4} and state.mileage_soft_morning and not state.morning
    assert state.required == {"ECO2101"}
    _, after = analyze_request("금요일 공강은 유지하고 오전 조건만 없애 줘.", {"intent": "clarify"}, state)
    assert after.term == state.term and after.required == state.required
    assert after.free_days == {4} and not after.mileage_soft_morning


def test_registered_work_obeys_dependencies():
    graph = (Task(id="plan", tool="generate_timetable", dependencies=("scope",)),
             Task(id="scope", tool="get_catalogue_availability"),
             Task(id="rules", tool="search_academic_knowledge"))
    assert [[step.id for step in layer] for layer in ordered_layers(graph)] == [["scope", "rules"], ["plan"]]


def test_combined_validation_blocks_out_of_timetable_allocations():
    state = Context(term="2026-2", free_days={4}, target=3)
    result = {"target_term": "2026-2", "mileage_budget": 72, "allocations": {"other": 13},
              "primary_timetable": {"credits": "3", "sections": [{"id": "planned", "course_code": "ECO1101",
                                      "credits": "3", "status": "open",
                                      "meetings": [{"day": 4, "mode": "campus"}]}]}}
    assert {"allocation_without_section", "hard_free_day_violated"} <= set(
        validate_combined_result(result, state))


def test_provider_output_is_limited_to_validated_read_graph():
    tasks = (Task(id="main", tool="search_courses"),)
    tools = registry()

    def compatible(contract):
        assert contract.keys() == {"intent", "term", "tools", "required_tasks"}
        return {"tasks": contract["required_tasks"]}

    approved, metadata = select_plan(tasks, tools, provider=compatible, intent="course", term="2026-2")
    assert approved == tasks and metadata["status"] == "MOCK_PLAN_VALIDATED"
    assert metadata["external_calls"] == 0 and metadata["cost"] is None

    def timeout(_):
        raise TimeoutError

    for adapter, expected in [
        (lambda _: {"tasks": [{"id": "main", "tool": "delete_records"}]}, "BASIC_AFTER_INVALID_PROPOSAL"),
        (lambda _: {"tasks": "invalid"}, "BASIC_AFTER_INVALID_PROPOSAL"),
        (lambda _: {"tasks": [{"id": "main", "tool": "search_courses", "dependencies": ["main"]}]},
         "BASIC_AFTER_INVALID_PROPOSAL"),
        (timeout, "BASIC_AFTER_PROVIDER_TIMEOUT"),
    ]:
        output, metadata = select_plan(tasks, tools, provider=adapter, intent="course", term="2026-2")
        assert output == tasks and metadata["status"] == expected


def test_independent_work_survives_failed_tool_and_unregistered_tool_is_never_run():
    def failed(*_):
        raise ValueError("data unavailable")

    tools = {
        "missing": Tool(failed, "missing", "public", parallel=True),
        "success": Tool(lambda *_: ToolOutput(status="RESOLVED"), "success", "public", parallel=True),
    }
    session = SimpleNamespace(context=Context(), intents=SimpleNamespace(primary="course"), profile_id=None)
    tasks = (Task(id="failed", tool="missing"), Task(id="other", tool="success"),
             Task(id="skipped", tool="success", dependencies=("failed",)))
    results, trace = execute(tasks, tools, session)
    assert results["other"].status == "RESOLVED"
    assert {step["id"]: step["status"] for step in trace} == {
        "failed": "TOOL_ERROR", "other": "RESOLVED", "skipped": "DEPENDENCY_FAILED",
    }
    with pytest.raises(ValueError, match="unregistered_tool"):
        execute((Task(id="write", tool="delete_records"),), tools, session)
def test_followup_replaces_only_named_day_and_releases_campus():
    previous = Context(action="mileage_strategy", term="2026-2", target=12, required={"ECO1101"},
                       campus="sinchon", free_days={4}, morning=True)
    message = "금공 말고 수공으로 바꿔. 신촌 제한만 해제."
    intents, state = analyze_request(message, parse_intent(message), previous)
    assert intents.primary == "mileage_strategy"
    assert (state.free_days, state.campus, state.morning, state.required) == ({2}, None, True, {"ECO1101"})


@pytest.mark.parametrize("message", [
    "그것만 빼 줘", "나머지는 유지. 그 과목 말고 다른 분반.", "처음 조건으로 돌아가 줘.",
])
def test_ambiguous_followup_cannot_change_academic_state(message):
    previous = Context(action="mileage_strategy", term="2026-2", target=12, free_days={4})
    intents, state = analyze_request(message, parse_intent(message), previous)
    assert intents.needs and state == previous


def test_registration_reset_query_uses_only_waitlist_evidence(monkeypatch):
    from apps.api import academic_chat

    records = [{"metadata": {"topic": "mileage_limit"}}, {"metadata": {"topic": "waitlist"}}]
    monkeypatch.setattr(academic_chat, "add_evidence", lambda *_args, **_kwargs: (records, "lexical"))
    result = academic_chat.registration("2026-2 수강 변경 때 배정 순번 초기화", None, None)
    assert result["citations"] == [records[1]]
