from datetime import date

import pytest

from apps.api.academic_chat import Context
from apps.api.agent import parse_intent
from apps.api.agent_intents import analyze_request
from apps.api.integrated_agent import plan_workflow
from apps.api.local_llm import (
    LocalConfig,
    LocalProvider,
    grounded_answer,
    private_projection,
    proposed_context,
)


def test_configuration_accepts_only_numeric_loopback_and_local_model(monkeypatch):
    monkeypatch.setenv("LLM_MODE", "HYBRID")
    for address in ("https://127.0.0.1:11434", "http://localhost:11434", "http://example.org:11434",
                    "http://127.0.0.1:11434/unused"):
        monkeypatch.setenv("LLM_BASE_URL", address)
        with pytest.raises(ValueError):
            LocalConfig.from_environment()
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:11434")
    assert LocalConfig.from_environment().model == "qwen3:4b"
    monkeypatch.setenv("LLM_MODEL", "qwen3:4b-cloud")
    with pytest.raises(ValueError):
        LocalConfig.from_environment()


def test_prompt_projection_keeps_only_academic_features():
    result = private_projection("가상학생 이름 2025123456 demo@example.invalid ECO1101 15학점 금공 무조건")
    assert all(part in result for part in ("ECO1101", "15학점", "금공", "무조건"))
    assert all(part not in result for part in ("가상학생", "2025123456", "example", "이름"))


def test_enriched_choice_only_changes_explicit_conditions():
    message = "금공은 무조건. 오전 조건만 빼 줘"
    previous = Context(action="mileage_strategy", term="2026-2", required={"ECO1101"}, mileage_locks={"ECO1101": 7},
                       target=15, mileage_soft_morning=True)
    intent, current = analyze_request(message, parse_intent(message), previous, today=date(2026, 12, 4))
    _, enriched = proposed_context(message, parse_intent(message), previous, intent, current)
    assert enriched.free_days == {4} and not enriched.mileage_soft_morning
    assert (enriched.required, enriched.mileage_locks, enriched.target) == ({"ECO1101"}, {"ECO1101": 7}, 15)


def test_unverified_facts_do_not_replace_numeric_or_official_output():
    provider = LocalProvider(LocalConfig(mode="LOCAL_LLM"))
    choices = []

    def pick(_purpose, payload, options):
        choices.extend(options)
        assert "3.77" not in str(payload)
        return "evidence:1"

    provider.choose = pick
    reply = {"answer": "취득 15학점 · GPA 3.77", "answer_status": "VERIFIED_ANSWER"}
    citations = [{"fact": "부전공 21학점 이상", "status": "ADOPTED", "source_code": "A13"},
                 {"fact": "장바구니 자동 등록", "status": "UNVERIFIED", "source_code": "G02"}]
    assert grounded_answer(provider, "rules", reply, citations) == reply["answer"]
    assert "evidence:1" not in choices


def test_goal_gpa_routes_only_to_its_deterministic_tool():
    message = "목표 GPA 4.1, 추가 12학점으로 필요한 평균을 계산해 줘"
    intents, _ = analyze_request(message, parse_intent(message), Context())
    assert intents.primary == "credit_goal"
    assert [step.tool for step in plan_workflow(intents)] == ["get_student_snapshot", "calculate_credit_goal"]


def test_invalid_local_choice_does_not_run_unlisted_tool(monkeypatch):
    provider = LocalProvider(LocalConfig(mode="HYBRID"))
    provider.checked = True
    requests = []

    def reply(path, payload, streaming):
        requests.append(path)
        assert streaming and payload["format"]["properties"]["choice"]["enum"] == ["basic"]
        assert "tools" not in payload
        return '{"choice":"unsupported"}', {}, 0.1

    monkeypatch.setattr(provider, "request", reply)
    assert provider.choose("interpret", {}, {"basic": "credit"}) is None
    assert requests == ["/api/chat"] and provider.metadata()["fallback"]


def test_unavailable_model_preserves_explicit_academic_conditions(monkeypatch):
    from apps.api.integrated_agent import interpret_with_local

    provider = LocalProvider(LocalConfig(mode="HYBRID"))
    monkeypatch.setattr(provider, "choose", lambda *args: None)
    message = "금공은 반드시. 경제수학 필수. 2026-2 15학점 시간표"
    legacy = parse_intent(message)
    previous = Context()
    intent, resolved = analyze_request(message, legacy, previous)
    _, linked, state, used = interpret_with_local(provider, message, legacy, previous, intent, resolved)
    assert linked.primary == "timetable" and not used
    assert state.free_days == {4} and state.required == {"ECO1101"} and state.target == 15


def test_unrelated_recommendation_does_not_select_an_academic_tool():
    message = "소파 추천 부탁해"
    intent, _ = analyze_request(message, parse_intent(message), Context())
    assert intent.primary == "unknown" and not plan_workflow(intent)
