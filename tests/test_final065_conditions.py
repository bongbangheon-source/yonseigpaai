import pytest

from apps.api.academic_chat import Context
from apps.api.agent import parse_intent
from apps.api.agent_intents import analyze_request
from apps.api.roadmap_inputs import PersonalRoadmapRequest
from apps.api.roadmap_personalization import RoadmapChanges, personalize


def base():
    return PersonalRoadmapRequest(
        terms=[{"term": "2027-1", "cap": 18}, {"term": "2027-2", "cap": 18}],
        target_term="2027-2",
        required={"ECO1101"},
        excluded_weekdays={4},
    )


@pytest.mark.parametrize(
    "intro",
    (
        "다른 조건은 그대로.",
        "나머지 조건은 그대로 유지해 주세요.",
        "일단 기존 조건은 그대로.",
    ),
)
def test_preservation_clause_does_not_block_explicit_edit(intro):
    settings, info = personalize(
        base(), RoadmapChanges(), f"{intro} 금요일 공강은 해제해 줘."
    )
    assert not info["unresolved"]
    assert settings.excluded_weekdays == set() and settings.required == {"ECO1101"}


def test_unnecessary_free_day_releases_preexisting_condition():
    settings, info = personalize(
        base(), RoadmapChanges(), "금요일 공강은 아예 필요 없어."
    )
    assert settings is not None and settings.excluded_weekdays == set()
    assert info["operations"][0]["action"] == "REMOVE"
    previous = Context(action="timetable", term="2026-2", free_days={4})
    prompt = "금요일 공강은 아예 필요 없어. 시간표 다시."
    intents, after = analyze_request(prompt, parse_intent(prompt), previous)
    assert not intents.needs and after.free_days == set()


@pytest.mark.parametrize(
    "message", ("금요일 공강을 원하지 않아.", "금요일 공강을 원하지 않는 건 아니야.")
)
def test_unspecified_opposition_does_not_create_hard_day_condition(message):
    after, info = personalize(base(), RoadmapChanges(), message)
    assert after is None and info["unresolved"]

def test_explicit_active_plan_refinement_does_not_hide_following_constraint():
    adjusted, evidence = personalize(base(), RoadmapChanges(), "활성 로드맵 수정. 화요일 공강 추가.")
    assert adjusted is not None and adjusted.excluded_weekdays == {1, 4}
    assert not evidence["unresolved"]

def test_choosing_previous_roadmap_uses_confirmation_workflow():
    intent, after = analyze_request(
        "이전 로드맵을 선택하고 싶어.", parse_intent("이전 로드맵을 선택하고 싶어."), Context()
    )
    assert intent.primary == "roadmap_choose"
    assert after == Context()

def test_explicit_timetable_for_another_term_does_not_inherit_mileage_intent():
    previous = Context(action="mileage_strategy", term="2026-2")
    message = "2027-2 9학점 시간표. ECO2101을 꼭 포함."
    intent, state = analyze_request(message, parse_intent(message), previous)
    assert intent.primary == "timetable"
    assert state.term == "2027-2"
