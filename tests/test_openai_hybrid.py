from types import SimpleNamespace
from uuid import UUID

import pytest


def test_projection_never_exports_raw_user_or_profile_data():
    from apps.api.openai_hybrid import signals

    payload = signals("김가상 demo@example.invalid 2025123456 ECO1101 금요일 공강 유지하고 15학점으로 변경")
    assert {"day", "free_day", "keep", "credits", "change"} <= set(payload)
    assert not any(word in str(payload) for word in ("김가상", "demo", "2025123456", "ECO1101", "15"))


@pytest.mark.parametrize("failed", [False, True])
def test_paid_attempt_reserves_before_transport_and_settles_usage(failed):
    from apps.api.openai_hybrid import OpenAIProvider

    events = []

    class Ledger:
        def call(self, operation, body):
            events.append((operation, body))
            return {"state": "reserved"} if operation == "reserve" else {"state": "settled", "cost_nanos": 1234}

    def send(**body):
        assert events[0][0] == "reserve"
        assert body["store"] is False and body["service_tier"] == "default"
        assert "tools" not in body
        if failed:
            raise TimeoutError
        return SimpleNamespace(status="completed", output_text='{"decision":"apply"}', model="gpt-6-luna",
                               usage=SimpleNamespace(input_tokens=10, output_tokens=4, input_tokens_details=None,
                                                     output_tokens_details=None))

    result = OpenAIProvider("gpt-6-luna", Ledger(), send).interpret(
        UUID(int=1), UUID(int=2), ("credits", "change"), "timetable", ("replace",),
    )
    assert [row[0] for row in events] == ["reserve", "settle"]
    assert events[-1][1]["input_count"] == (None if failed else 10)
    assert result["decision"] == (None if failed else "apply")


def test_synthetic_openai_scope_cannot_authorize_another_user_or_cloud():
    from apps.api.openai_hybrid import permitted

    account = UUID(int=1)
    local = {"OPENAI_BUDGET_SCOPE": "final01_test", "ENABLE_EXTERNAL_AI_PROCESSING": "true",
             "OPENAI_SYNTHETIC_ACCOUNT": str(account), "STUDENT_SUPABASE_URL": "http://127.0.0.1:54321"}
    assert permitted("HYBRID_OPENAI", True, account, local)
    assert not permitted("HYBRID_OPENAI", False, account, local)
    assert not permitted("HYBRID_OPENAI", True, UUID(int=2), local)
    assert not permitted("HYBRID_OPENAI", True, account, local | {"STUDENT_SUPABASE_URL": "https://example.invalid"})


def test_restore_reuses_scoped_condition_snapshots_without_writing_plans():
    from apps.api.academic_chat import Context
    from apps.api.agent import restore_conditions

    current = Context(action="timetable", target=18, free_days={4})
    session = {"prior_context": {"action": "timetable", "target": 15, "free_days": [4]},
               "baseline_context": {"action": "timetable", "target": 12, "free_days": [3]}}
    reply, before, undo = restore_conditions("직전 변경 취소", session, current)
    assert undo and before.target == 15 and before.free_days == {4} and not reply["saved"]
    _, initial, undo = restore_conditions("처음 조건으로 돌아가 줘", session, current)
    assert not undo and initial.target == 12 and initial.free_days == {3}


def test_clear_free_days_leaves_other_hard_requirements():
    from apps.api.academic_chat import Context
    from apps.api.agent import parse_intent
    from apps.api.agent_intents import analyze_request

    previous = Context(action="timetable", term="2026-2", free_days={4}, required={"ECO1101"}, morning=True)
    msg = "공강 조건 전체 해제"
    _, after = analyze_request(msg, parse_intent(msg), previous)
    assert not after.free_days and after.required == {"ECO1101"} and after.morning
