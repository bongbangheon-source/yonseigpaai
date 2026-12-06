"""Opposite instructions must not become hard restrictions."""

import pytest

from apps.api.roadmap_personalization import RoadmapChanges, personalize
from tests.test_final05_fix import base


@pytest.mark.parametrize(("message", "previous", "expected"), [
    ("금요일은 공강으로 하지 말아줘", {"excluded_weekdays": {4}}, {"excluded_weekdays": set()}),
    ("계절학기를 허용하지 말아줘", {"seasonal_policy": "allow"}, {"seasonal_policy": "exclude"}),
    ("금요일은 공강이 아니어도 돼", {"excluded_weekdays": {4}}, {"excluded_weekdays": set()}),
    ("금요일 공강은 싫어", {}, None),
    ("ECO2101은 제외하지 말아줘", {"excluded": {"ECO2101"}}, {"excluded": set(), "required": set()}),
    ("계절학기 듣지 않아도 돼", {"seasonal_policy": "exclude"}, {"seasonal_policy": "exclude"}),
])
def test_reported_opposite_requests(message, previous, expected):
    settings = base(**previous)
    adjusted, scope = personalize(settings, RoadmapChanges(), message)
    if expected is None:
        assert adjusted is None and scope["unresolved"]
    else:
        assert adjusted is not None, scope
        assert all(getattr(adjusted, field) == value for field, value in expected.items()), scope
    assert all(getattr(settings, field) == value for field, value in previous.items())


@pytest.mark.parametrize(("message", "previous", "field", "expected"), [
    ("월요일은 수업 들어도 되고 금요일은 공강으로 해줘", {"excluded_weekdays": {0, 2}}, "excluded_weekdays", {2, 4}),
    ("금요일 공강으로 하지 말고 화요일 공강으로 해줘", {"excluded_weekdays": {4}}, "excluded_weekdays", {1}),
    ("ECO2101은 제외하지 말고 ECO2103은 제외해", {"excluded": {"ECO2101"}}, "excluded", {"ECO2103"}),
    ("ECO2101을 필수로 하지 마", {"required": {"ECO2101", "ECO2103"}}, "required", {"ECO2103"}),
    ("계절학기 제외하지 말아줘", {"seasonal_policy": "exclude"}, "seasonal_policy", None),
    ("계절학기 안 들어도 괜찮아", {"seasonal_policy": "allow"}, "seasonal_policy", "allow"),
    ("목공강으로 변경", {"excluded_weekdays": {4}}, "excluded_weekdays", {3}),
])
def test_existing_conditions_and_negation_scope(message, previous, field, expected):
    plan, scope = personalize(base(**previous), RoadmapChanges(), message)
    assert plan is not None, scope
    assert getattr(plan, field) == expected


@pytest.mark.parametrize("message", [
    "'금요일 공강으로 해 줘'라는 예시의 뜻을 설명해 줘.",
    "계절학기 허용은 필수인가?",
    "ECO2101을 안 듣는 건 아니야",
])
def test_uncertain_mention_does_not_start_a_plan(message):
    current = base(excluded_weekdays={2}, required={"ECO2103"})
    plan, scope = personalize(current, RoadmapChanges(), message)
    assert plan is None and scope["unresolved"] and not scope["conflicts"]
