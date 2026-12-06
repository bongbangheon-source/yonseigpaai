"""Test changes to routing without the network or a real student profile."""

import pytest

from apps.api.academic_chat import Context
from apps.api.agent import parse_intent
from apps.api.agent_intents import analyze_request
from apps.api.integrated_agent import integrated_reply
from apps.api.openai_hybrid import configured_mode


@pytest.mark.parametrize(("message", "intent"), (
    ("누계 성적의 평량평균을 확인", "credit"),
    ("지난 학기 ECO1101 신청 경쟁은 어땠어", "mileage_history"),
    ("2026-2 신입생 선착순 대기순번 공식 안내 먼저 알려줘", "registration"),
))
def test_basic_recognizes_evidence_and_credit_questions(message, intent):
    actual, state = analyze_request(message, parse_intent(message), Context())
    assert actual.primary == intent and state.action is None


def test_campus_release_preserves_previous_plan():
    prev = Context(action="mileage_strategy", term="2026-2", campus="sinchon", free_days={4})
    message = "신촌 제한만 풀어 줘"
    intent, after = analyze_request(message, parse_intent(message), prev)
    assert intent.primary == "mileage_strategy"
    assert after == prev.model_copy(update={"campus": None})


def test_legacy_model_configuration_fails_closed(monkeypatch):
    for key, value in {
        "LLM_MODE": "HYBRID_OPENAI", "ENABLE_EXTERNAL_AI_PROCESSING": "true",
        "OPENAI_BUDGET_SCOPE": "final01_test", "OPENAI_MODEL": "gpt-5.4-mini-2026-03-17",
        "OPENAI_API_KEY": "synthetic", "AI_LEDGER_SERVICE_KEY": "synthetic",
    }.items():
        monkeypatch.setenv(key, value)
    assert configured_mode() == "BASIC"


@pytest.mark.parametrize(("decision", "route", "tool"), (
    ("alternative", "HYBRID_ACCEPTED", "generate_roadmap"),
    ("basic", "HYBRID_CONFIRMED", "generate_timetable"),
    ("drop_hard_constraints", "HYBRID_REJECTED", "generate_timetable"),
    (None, "BASIC_FALLBACK", "generate_timetable"),
))
def test_verified_selection_controls_actual_workflow(monkeypatch, decision, route, tool):
    from apps.api import integrated_agent

    message = "졸업까지 이수할 과목을 여러 학기에 나눠 담고 공강 시간표도 볼 수 있을까?"
    prev = Context(action="timetable", term="2026-2", target=12, free_days={4}, required={"ECO1101"})
    monkeypatch.setattr(integrated_agent.OpenAIProvider, "run", lambda *args, **kwargs: {
        "status": "OPENAI_TRANSPORT_UNAVAILABLE" if decision is None else "OPENAI_VALIDATED",
        "decision": decision, "external_calls": 1, "ledger": "settled",
    })

    def record(tasks, tools, turn, **kwargs):
        assert tool in {task.tool for task in tasks}
        assert turn.context.free_days == {4} and turn.context.required == {"ECO1101"}
        return {}, []

    monkeypatch.setattr(integrated_agent, "execute", record)
    reply, context = integrated_reply(message, parse_intent(message), None, prev, set(), None, None,
                                      lambda *_: {}, openai_request=(None, None))
    assert reply["provider"]["route"] == route
    assert context == prev  # mocked engine failure must not change confirmed state


def test_two_step_restore_and_nonexistent_snapshot():
    from apps.api.agent import restore_conditions

    current = Context(action="timetable", term="2026-2", target=18, free_days={4})
    session = {"older_context": {"action": "timetable", "term": "2026-2", "target": 12, "free_days": [3]}}
    reply, restored, undo = restore_conditions("두 단계 이전으로 복원해 줘", session, current)
    assert reply["status"] == "VERIFIED_ANSWER" and restored.target == 12 and restored.free_days == {3}
    assert not undo
    reply, restored, _ = restore_conditions("두 단계 이전으로 복원해 줘", {}, current)
    assert reply["workflow_status"] == "NEEDS_CLARIFICATION" and restored == current


def test_luna_cannot_override_exclusive_timetable_scope():
    from apps.api.agent_intents import RequestIntents
    from apps.api.integrated_agent import apply_model_selection

    message = "여러 학기에 졸업 과목을 나누지 말고 이번 학기만 시간표를 보자"
    prior = Context(action="timetable", term="2026-2", free_days={4})
    data = {"decision": "alternative", "status": "OPENAI_VALIDATED", "ledger": "settled"}
    intents, after, route = apply_model_selection(data, message, RequestIntents("timetable"), prior)
    assert route == "HYBRID_REJECTED" and intents.primary == "timetable" and after == prior


def test_keep_a_free_day_does_not_lock_all_sections():
    current = Context(action="timetable", term="2026-2", free_days={4})
    message = "기존 금요일 공강 유지하고 시간표 계산해 줘"
    _, after = analyze_request(message, parse_intent(message), current)
    assert after.free_days == {4} and not after.preserve_sections


def test_first_year_uses_verified_entry_semester_before_registration_strategy():
    from types import SimpleNamespace

    from apps.api.agent_tools import registration_type

    turn = SimpleNamespace(context=Context(registration_entry="first_entry", freshman_year=1))
    profile = SimpleNamespace(value={"cohort": 2026, "academic_profile": {
        "progression_year": 1, "admission_semester": 1}})
    result = registration_type(turn, SimpleNamespace(term="2026-2"), {"profile": profile})
    assert result.value["type"] == "first_year" and result.value["entry"] == "continuing"
