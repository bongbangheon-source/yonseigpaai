from datetime import date
from types import SimpleNamespace

import pytest

from apps.api.academic_chat import Context
from apps.api.agent import parse_intent
from apps.api.agent_intents import analyze_request
from apps.api.agent_tools import credit_details
from apps.api.integrated_agent import plan_workflow


@pytest.mark.parametrize(("message", "scope", "term"), [
    ("ECO3110 메모가 있어요. 이번 학기 수강 중인 내 과목 목록을 먼저 보고 싶어. 참고 학기: 2026-1.",
     "current", "2026-2"),
    ("내가 요즘 듣는 수업 명단 보여줘. 참고용 학기 2024-2.", "current", "2026-2"),
    ("지금 수강 중 과목 목록 (2026-1 기준) 결과만 간단히.", "current", "2026-1"),
    ("2025학년도 1학기에 내가 신청한 과목을 조회해 줘.", "requested_term", "2025-1"),
    ("작년 1학기에 이수한 내 과목을 보여줘.", "completed", "2025-1"),
])
def test_personal_enrollment_request_uses_the_requested_records(message, scope, term):
    existing = Context(action="roadmap", term="2027-1", required={"ECO2101"})
    intents, context = analyze_request(message, parse_intent(message), existing, today=date(2026, 12, 5))
    assert intents.primary == "student_records" and not intents.needs
    assert (intents.enrollment.scope, intents.enrollment.term) == (scope, term)
    assert [step.tool for step in plan_workflow(intents)] == ["get_student_snapshot", "read_student_enrollment"]
    assert context == existing


@pytest.mark.parametrize(("message", "expected"), [
    ("ECO3110 강의계획서 알려줘.", "course"),
    ("다음 학기 졸업 로드맵의 과목을 보여줘.", "roadmap"),
])
def test_neighboring_course_queries_keep_their_intent(message, expected):
    intents, _ = analyze_request(message, parse_intent(message), Context(), today=date(2026, 12, 5))
    assert intents.primary == expected and intents.enrollment is None


def test_conflicting_current_term_is_clarified_without_changing_the_plan():
    existing = Context(action="roadmap", term="2027-1")
    message = "이번 학기 2025-1에 수강 중인 내 과목을 알려줘."
    intents, context = analyze_request(message, parse_intent(message), existing, today=date(2026, 12, 5))
    assert intents.primary == "student_records" and intents.needs == ("enrollment_term_conflict",)
    assert context == existing


@pytest.mark.parametrize(("message", "expected"), [
    ("이번 학기에 듣고 있는 과목 알려줘.", ["ECO2101"]),
    ("2025-1에 신청한 내 과목 보여줘.", ["ECO1101", "ECO1102"]),
    ("2025-1에 이수한 내 과목 보여줘.", ["ECO1101"]),
])
def test_enrollment_tool_keeps_term_and_status_boundaries(message, expected):
    intents, _ = analyze_request(message, parse_intent(message), Context(), today=date(2026, 12, 5))
    courses = [
        {"course_code": code, "credits": "3", "term": term, "status": status}
        for code, term, status in (
            ("ECO1101", "2025-1", "completed"), ("ECO1102", "2025-1", "failed"),
            ("ECO2101", "2026-2", "in_progress"), ("ECO2102", "2027-1", "registered"),
        )
    ]
    turn = SimpleNamespace(intents=intents)
    snapshot = SimpleNamespace(value={"courses": courses, "incomplete_records": 1})
    result = credit_details(turn, {}, {"profile": snapshot}).response["result"]
    assert result["term"] == intents.enrollment.term
    assert [item["course_code"] for item in result["items"]] == expected
