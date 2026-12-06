import pytest

from apps.api.roadmap_personalization import RoadmapChanges, personalize
from tests.test_personal_roadmap import request, term


def base(**options):
    return request(term("2027-1"), term("2027-2"), **options)


@pytest.mark.parametrize(("message", "expected"), [
    ("계절학기 안듣고 싶다", {"seasonal_policy": "exclude"}),
    ("계절학기 듣지 않고 졸업하고 싶어", {"seasonal_policy": "exclude"}),
    ("ECO2101은 반드시 듣고 ECO2103은 제외", {"required": {"ECO2101"}, "excluded": {"ECO2103"}}),
    ("ECO2101은 빼고 ECO2103은 꼭 넣어줘", {"required": {"ECO2103"}, "excluded": {"ECO2101"}}),
    ("화요일과 목요일은 공강", {"excluded_weekdays": {1, 3}}),
    ("목공강", {"excluded_weekdays": {3}}),
])
def test_compound_targets_and_negative_season_policy(message, expected):
    plan, detail = personalize(base(), RoadmapChanges(), message)
    assert plan is not None, detail
    assert all(getattr(plan, key) == value for key, value in expected.items())


def test_releasing_conditions_preserves_unrelated_requirements():
    previous = base(excluded_weekdays={4}, required={"ECO2101"}, interests={"finance"}, seasonal_policy="exclude")
    now, detail = personalize(previous, RoadmapChanges(), "금요일 공강은 해제하고 화요일을 공강으로 바꾸고, 학점 상한은 18학점으로 올려줘")
    assert now is not None, detail
    assert now.excluded_weekdays == {1} and now.required == {"ECO2101"} and now.interests == {"finance"}
    now, detail = personalize(now, RoadmapChanges(), "계절학기 제외 조건을 풀어줘")
    assert now is not None, detail
    assert now.seasonal_policy is None
    now, detail = personalize(now, RoadmapChanges(), "금융 과목은 더 이상 선호하지 않아")
    assert now is not None, detail
    assert now.interests == set()


@pytest.mark.parametrize("message", ["금융 과목은 제외하고 싶어", "금융 과목을 안 듣는 것은 아니야",
                                      "금요일 공강으로 하고 평가를 임의로 높여줘"])
def test_unconfirmed_scope_does_not_apply_known_or_opposite_conditions(message):
    previous = base(required={"ECO2101"})
    result, scope = personalize(previous, RoadmapChanges(), message)
    assert result is None and scope["unresolved"]
    assert previous.required == {"ECO2101"}


@pytest.mark.parametrize(("operation", "expected"), [
    ({"action": "CLEAR", "target": "excluded_weekdays"}, {"excluded_weekdays": frozenset()}),
    ({"action": "REPLACE", "target": "excluded_weekdays", "value": [1]}, {"excluded_weekdays": frozenset({1})}),
    ({"action": "RESET", "target": "preferences"}, {"interests": frozenset(), "excluded_weekdays": frozenset({4})}),
    ({"action": "RESET", "target": "restrictions"}, {"interests": frozenset({"finance"}), "excluded_weekdays": frozenset()}),
])
def test_explicit_collection_updates_and_resets_are_independent(operation, expected):
    current = base(excluded_weekdays={4}, interests={"finance"})
    result, scope = personalize(current, RoadmapChanges(operations=[operation]))
    assert result is not None, scope
    assert result.target_term == current.target_term
    assert all(getattr(result, key) == value for key, value in expected.items())


def test_moving_and_preserving_courses_use_their_own_reference_placements():
    reference = {"terms": [{"term": "2027-1", "courses": [{"code": "ECO2101"}, {"code": "ECO2103"}]}]}
    result, scope = personalize(base(), RoadmapChanges(), "ECO2101은 다음 학기로 옮기고 ECO2103은 그대로 유지해 줘",
                                reference=reference)
    assert result is not None, scope
    assert result.fixed_terms == {"ECO2101": "2027-2", "ECO2103": "2027-1"}


def test_named_preserved_credit_must_match_existing_credit():
    established, _ = personalize(base(), RoadmapChanges(), "매 학기 15학점 정도")
    updated, scope = personalize(established, RoadmapChanges(), "기존 15학점 선호는 유지하되 최대 18학점")
    assert updated is not None and not scope["conflicts"]
    rejected, scope = personalize(established, RoadmapChanges(), "기존 16학점 선호는 유지해 줘")
    assert rejected is None and scope["conflicts"] == ["requested_preserved_value_mismatch"]
