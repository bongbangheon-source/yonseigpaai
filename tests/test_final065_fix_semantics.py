from datetime import date
from decimal import Decimal

import pytest

from apps.api.academic_chat import Context
from apps.api.agent import parse_intent
from apps.api.agent_intents import analyze_request
from apps.api.personal_roadmap import term_limits
from apps.api.roadmap_inputs import PersonalRoadmapRequest, request_document
from apps.api.roadmap_personalization import RoadmapChanges, personalize


def plan(**kwargs):
    return PersonalRoadmapRequest(
        target_term="2027-2", terms=[{"term": "2027-1", "cap": 18}, {"term": "2027-2", "cap": 18}], **kwargs
    )


def agent(text, state=None):
    return analyze_request(text, parse_intent(text), state or Context(), today=date(2026, 12, 5))


def test_revision_after_background_keeps_other_constraints():
    base = plan(required={"ECO1101"}, excluded_weekdays={0, 4})
    text = "지금 진로 계획이 좀 바뀌었는데요. 다른 조건은 그대로 두세요. 금요일 공강을 목요일 공강으로 바꿔줘."
    result, proof = personalize(base, RoadmapChanges(), text)
    assert result.excluded_weekdays == {0, 3}
    assert result.required == {"ECO1101"}
    span = next(operation["span"] for operation in proof["operations"] if operation["status"] == "INTERPRETED")
    assert text[slice(*span)] == "금요일 공강을 목요일 공강으로 바꿔줘"


def test_thought_about_a_course_does_not_delete_it():
    text = "ECO2101을 빼면 졸업이 밀리는지만 확인해 줘. 확정은 다음에 할게."
    original = plan(required={"ECO2101"})
    result, proof = personalize(original, RoadmapChanges(), text)
    assert result is None and proof["request_mode"] == "hypothetical"
    assert not proof["operations"]
    state = Context(action="roadmap", required={"ECO2101"}, term="2027-1")
    intent, after = agent(text, state)
    assert after == state
    assert intent.primary == "roadmap_refine" and intent.hypothetical


def test_individual_negation_does_not_cross_course_boundary():
    base = plan(required={"ECO2101"}, excluded={"ECO2103"})
    result, _ = personalize(base, RoadmapChanges(), "ECO2101은 꼭 넣지 않아도 돼. ECO2103은 제외하지 말아줘.")
    assert result.required == set()
    assert result.excluded == set()


def test_tentative_word_cannot_become_a_hard_schedule_rule():
    base = plan(excluded_weekdays={4})
    result, details = personalize(base, RoadmapChanges(), "꼭 부탁인데 월욜 공강 가능하면 해 줘.")
    assert result is None and details["unresolved"] == ["unsupported_soft_weekday"]
    intent, state = agent("2027-1 시간표에서 가능하면 월욜 공강 부탁해.")
    assert not intent.needs and state.free_days == set() and state.mileage_soft_days == {0}


def test_credits_timings_and_scopes_survive_clause_separation():
    base = plan()
    result, _ = personalize(
        base, RoadmapChanges(), "매 학기 12.5학점 정도 선호합니다. 마지막 학기 최소 9.5학점. 오전 11시 이전 수업은 잡지 마."
    )
    assert result.terms[0].desired == Decimal("12.5") and result.terms[0].minimum is None
    assert result.terms[1].minimum == Decimal("9.5") and result.earliest_start == 660


def test_season_exclusion_with_explicit_interval_is_not_global():
    result, outcome = personalize(plan(seasonal_policy="allow"), RoadmapChanges(), "2027-2 전까지만 계절학기는 빼줘.")
    assert result is not None and not outcome["unresolved"]
    assert result.seasonal_policy == "allow"
    assert result.seasonal_overrides == {"2027-3": "exclude"}


@pytest.mark.parametrize("phrase", ("저장한 로드맵으로 2027-1 시간표 만들어 줘.", "저장된 계획의 분반으로 2027-1 시간표 만들어 줘."))
def test_saved_plan_reference_does_not_request_writes(phrase):
    intent, _ = agent(phrase)
    assert intent.primary == "timetable" and intent.linked_roadmap


def test_mixed_known_and_unknown_material_constraint_does_not_partly_apply():
    original = plan()
    result, proof = personalize(original, RoadmapChanges(), "금요일 공강. 이론 과목 11학점 이하로만 들을래.")
    assert result is None and proof["unresolved"]


def test_weekday_change_from_named_free_day_preserves_other_days():
    request = "수강 조건 중 월요일 공강에서 수요일 공강으로 변경해 줘."
    base = plan(excluded_weekdays={0, 1})
    adjusted, _ = personalize(base, RoadmapChanges(), request)
    assert adjusted is not None and adjusted.excluded_weekdays == {1, 2}

    state = Context(action="timetable", term="2027-1", free_days={0, 1}, required={"ECO1101"}, target=12)
    intent, changed = agent("정정할게. 시간표를 월요일 공강에서 수요일 공강으로 바꿔 줘.", state)
    assert intent.primary == "timetable" and not intent.needs
    assert changed.free_days == {1, 2}
    assert changed.required == {"ECO1101"} and changed.target == 12


def test_explicit_weekday_substitution_can_share_the_destination_free_day_noun():
    request = "시간표에서는 화요일 대신 금요일을 공강으로 바꿔 주세요."
    base = plan(excluded_weekdays={1, 2})
    adjusted, proof = personalize(base, RoadmapChanges(), request)
    assert adjusted.excluded_weekdays == {2, 4} and not proof["unresolved"]
    intent, current = agent(request, Context(action="timetable", term="2027-1", free_days={1, 2}, target=15))
    assert intent.primary == "timetable" and not intent.needs
    assert current.free_days == {2, 4} and current.target == 15


def test_personal_saved_plan_read_with_deferred_recalculation_is_read_only():
    before = Context(action="timetable", term="2027-1", free_days={2}, required={"ECO2101"})
    intent, after = agent("저장해 둔 내 졸업 로드맵을 열어 줘. 새 계산은 다음에 요청할게.", before)
    assert intent.primary == "roadmap_current" and not intent.needs and after == before


def test_term_specific_change_does_not_ask_about_preserved_terms():
    base = plan(required={"ECO2101"})
    result, proof = personalize(base, RoadmapChanges(), "학기별로 따로 설정할게. 2027-2 최대 14학점. 다른 학기는 그대로 둬.")
    assert not proof["unresolved"]
    assert [term.cap for term in result.terms] == [18, 14]
    assert result.required == base.required


def test_roadmap_goal_before_start_keeps_term_roles():
    text = "목표 졸업 학기를 2030-2로 하고 2027-1부터 계획할 졸업 로드맵을 만들어 줘. ECO2103 필수 포함."
    intent, result = agent(text)
    assert intent.primary == "roadmap" and not intent.needs
    assert result.term == "2027-1" and result.target_term == "2030-2"
    assert result.required == {"ECO2103"}


def test_keep_course_and_set_campus_in_same_sentence():
    base = plan(required={"ECO2103"})
    result, proof = personalize(base, RoadmapChanges(), "ECO2103는 필수로 유지해 주고 신촌캠퍼스만 허용해 줘.")
    assert not proof["unresolved"]
    assert result.required == {"ECO2103"} and result.campus_only == "sinchon"


@pytest.mark.parametrize(
    ("field", "label"),
    (("excluded", "제외에서 해제"), ("required", "필수 조건 해제"), ("preferred", "선호 목록에서 제거")),
)
def test_condition_release_targets_the_named_course_relation(field, label):
    base = plan(**{field: {"ECO1101", "ECO2101"}})
    changed, _ = personalize(base, RoadmapChanges(), f"ECO1101은 {label}해 줘.")
    assert changed is not None and getattr(changed, field) == {"ECO2101"}

    context_field = "preferred_courses" if field == "preferred" else field
    state = Context(action="timetable", term="2027-1", **{context_field: {"ECO1101", "ECO2101"}})
    intent, actual = agent(f"시간표에서 ECO1101은 {label}해 줘.", state)
    assert not intent.needs and getattr(actual, context_field) == {"ECO2101"}
    assert "ECO1101" not in actual.excluded


def test_course_restriction_history_does_not_become_a_new_edit():
    text = "지난번엔 ECO1101은 제외했었어요. ECO2101을 반드시 포함해 줘."
    base = plan(required={"ECO1101"})
    changed, _ = personalize(base, RoadmapChanges(), text)
    assert changed is not None and changed.required == {"ECO1101", "ECO2101"}
    assert not changed.excluded
    _, actual = agent("시간표 다시 만들어 줘. " + text, Context(action="timetable", term="2027-1", required={"ECO1101"}))
    assert actual.required == {"ECO1101", "ECO2101"} and not actual.excluded


def test_permission_removes_only_the_named_weekday_and_until_limits_end():
    text = "월요일에는 수업이 들어와도 돼요. 수업은 늦어도 오후 4시까지만."
    base = plan(excluded_weekdays={0, 3}, earliest_start=600)
    result, _ = personalize(base, RoadmapChanges(), text)
    assert result is not None and result.excluded_weekdays == {3}
    assert (result.earliest_start, result.latest_end) == (600, 960)

    original = Context(action="timetable", term="2027-1", free_days={0, 3}, earliest_start=600)
    intent, actual = agent("시간표 수정해 줘. " + text, original)
    assert not intent.needs and actual.free_days == {3}
    assert (actual.earliest_start, actual.latest_end) == (600, 960)


def test_unscoped_free_day_change_cannot_erase_multiple_existing_days():
    adjusted, info = personalize(plan(), RoadmapChanges(), "토공강으로 변경!")
    assert adjusted is not None and adjusted.excluded_weekdays == {5}
    assert [op["action"] for op in info["operations"]] == ["ADD"]

    original = plan(excluded_weekdays={0, 2})
    adjusted, info = personalize(original, RoadmapChanges(), "토요일 공강으로 변경!")
    assert adjusted is None and info["unresolved"] == ["identify_weekday_replacement_source"]


def test_explicit_separate_day_removal_leaves_other_free_days():
    base = plan(excluded_weekdays={0, 3})
    result, _ = personalize(base, RoadmapChanges(), "월요일 공강을 풀고 수요일 공강으로 바꿔 줘.")
    assert result is not None and result.excluded_weekdays == {2, 3}


def test_explicit_minimum_establishes_an_unset_bound_only_in_the_named_term():
    adjusted, _ = personalize(plan(), RoadmapChanges(), "2027-1 최소 10학점 유지해 줘.")
    assert adjusted is not None
    assert [term.minimum for term in adjusted.terms] == [Decimal(10), None]

    conflicting, info = personalize(adjusted, RoadmapChanges(), "2027-1 최소 11학점 유지해 줘.")
    assert conflicting is None
    assert "requested_preserved_value_mismatch" in info["conflicts"]


def test_permission_to_skip_seasonal_study_keeps_current_policy():
    original = plan(seasonal_policy="allow")
    adjusted, info = personalize(original, RoadmapChanges(), "2027-1 계획은 계절학기 안 들어도 돼.")
    assert adjusted == original
    assert not any(op["status"] == "INTERPRETED" for op in info["operations"])
    assert not info["unresolved"]


def test_bounded_seasonal_policy_reaches_only_eligible_terms_in_its_scope():
    base = PersonalRoadmapRequest(
        target_term="2028-1",
        terms=[
            {"term": "2027-1"},
            {"term": "2027-3", "mode": "summer"},
            {"term": "2027-2"},
            {"term": "2027-4", "mode": "winter"},
            {"term": "2028-1"},
        ],
        seasonal_policy="allow",
    )
    result, _ = personalize(base, RoadmapChanges(), "2027-2까지 계절학기를 제외해 주세요.")
    assert result is not None
    assert result.seasonal_policy == "allow"
    assert result.seasonal_overrides == {"2027-3": "exclude"}
    assert result.season_enrollment_allowed("2027-4")
    assert not result.season_enrollment_allowed("2027-3")
    observed = term_limits(result, {"cohort": 2025}, [], {"assessment": None})
    assert "2027-3" not in observed
    assert observed["2027-4"]["capacity_status"] == "DATA_UNAVAILABLE"
    assert "seasonal_overrides" not in request_document(base)
    assert request_document(result)["seasonal_overrides"] == {"2027-3": "exclude"}


def test_both_edges_of_class_time_window_reach_timetable_and_roadmap():
    text = "오전 10시 이후 오후 4시까지만 수업을 들을게."
    result, _ = personalize(plan(), RoadmapChanges(), text)
    assert result is not None
    assert (result.earliest_start, result.latest_end) == (600, 960)
    intent, actual = agent("시간표 부탁해. " + text, Context(action="timetable", term="2027-1"))
    assert intent.primary == "timetable" and not intent.needs
    assert (actual.earliest_start, actual.latest_end) == (600, 960)


@pytest.mark.parametrize(
    ("text", "primary"),
    (
        ("학기별 평량평균을 비교해 줘.", "term_credit"),
        ("지금 수강 중인 목록만 보여 줘. 참고 과목은 ECO1101.", "student_records"),
    ),
)
def test_read_request_routes_by_record_scope(text, primary):
    intent, context = agent(text)
    assert intent.primary == primary and not intent.needs
    assert context == Context()


def test_negated_removal_preserves_required_course_in_active_schedule():
    original = Context(action="timetable", term="2027-1", required={"ECO1101"}, free_days={0})
    intent, actual = agent("월요일 공강을 없애도 돼. ECO1101은 빼지 말고 시간표 다시 부탁.", original)
    assert not intent.needs and actual.required == {"ECO1101"}
    assert not actual.free_days and not actual.excluded


def test_follow_up_to_a_reported_past_preference_resolves_the_unique_course():
    original = plan(preferred={"ECO1101"}, required={"STA2105"})
    text = "ECO1101은 선호 목록에 넣어 뒀었어요. 이제는 필수 과목에 포함해 줘."
    result, details = personalize(original, RoadmapChanges(), text)
    assert not details["unresolved"] and result is not None
    assert result.required == {"ECO1101", "STA2105"}
    assert result.preferred == {"ECO1101"}


def test_course_release_with_preamble_and_unqualified_24_hour_end():
    original = plan(excluded={"ECO1101","STA2105"})
    text = "선택지를 다시 열게. ECO1101만 제외에서 해제해 줘. 수업은 16시까지만."
    result, details = personalize(original, RoadmapChanges(), text)
    assert not details["unresolved"] and result is not None
    assert result.excluded == {"STA2105"} and result.latest_end == 960


def test_relative_regular_semester_end_does_not_extend_to_graduation():
    base = PersonalRoadmapRequest(
        target_term="2028-2",
        terms=[
            {"term": "2027-1"},
            {"term": "2027-2"},
            {"term": "2028-1"},
            {"term": "2028-2"},
        ],
        seasonal_policy="allow",
    )
    message = "2027-1부터 다음 정규 학기까지만 계절학기를 제외해 줘."
    result, details = personalize(base, RoadmapChanges(), message)
    assert result is not None and not details["unresolved"]
    assert result.seasonal_overrides == {"2027-3": "exclude"}
    assert result.seasonal_policy == "allow"


def test_relative_regular_semester_end_outside_the_plan_needs_scope_confirmation():
    message = "2027-2부터 다음 정규 학기까지는 계절학기를 제외해 줘."
    result, details = personalize(plan(), RoadmapChanges(), message)
    assert result is None
    assert details["unresolved"] == ["seasonal_term_outside_scope"]


def test_reading_saved_plan_never_routes_to_generation():
    intent, actual = agent("저장된 로드맵을 읽어서 보여 줘. 저장하지 말아 줘. 참고 학기는 2027-2.")
    assert intent.primary == "roadmap_current" and not intent.needs
    assert actual == Context()


def test_optional_free_day_condition_can_be_released_without_removing_course():
    original = Context(action="timetable", term="2027-1", free_days={1, 3}, required={"ECO1101"})
    intent, actual = agent("시간표 다시. 화요일 공강은 이제 없어도 되고 ECO1101은 빼지 말아 줘.",original)
    assert not intent.needs and actual.free_days == {3} and actual.required == {"ECO1101"}


def test_preserving_an_existing_exclusion_is_not_an_addition():
    original = plan(excluded={"ECO1101","STA2105"})
    text = "ECO1101은 제외를 해제해 줘. STA2105는 기존 제외를 그대로 유지해."
    result, evidence = personalize(original, RoadmapChanges(), text)
    assert result is not None and result.excluded == {"STA2105"}
    assert [edit["action"] for edit in evidence["operations"]] == ["REMOVE", "KEEP"]


def test_preserve_remaining_conditions_and_start_bound_after_end_change():
    original = plan(preferred={"ECO1101"}, earliest_start=540)
    text = "ECO1101 선호 조건을 해제해 줘. 나머지는 그대로 두세요. 오후 5시까지 수업을 끝내고 오전 시작 제한은 유지해 줘."
    result, evidence = personalize(original, RoadmapChanges(), text)
    assert not evidence["unresolved"] and result is not None
    assert result.preferred == set() and (result.earliest_start,result.latest_end)==(540,1020)
    assert any(op["target"]=="earliest_start" and op["action"]=="KEEP" for op in evidence["operations"])


def test_explicit_weekday_move_is_a_relative_edit():
    original = plan(excluded_weekdays={0, 4})
    result, _ = personalize(original, RoadmapChanges(), "월요일 공강에서 수요일 공강으로 옮기고 싶어.")
    assert result is not None and result.excluded_weekdays == {2, 4}


@pytest.mark.parametrize("action", ("변경은", "등록 분반 수정은", "새로 만들기는", "재계산은"))
def test_a_deferred_action_does_not_override_vetted_plan_lookup(action):
    intent, actual = agent(f"활성 졸업 로드맵을 불러서 보여 주세요. {action} 다음에 할래요.")
    assert intent.primary == "roadmap_current" and not intent.needs
    assert actual == Context()


def test_standalone_deferred_change_preserves_the_previous_context():
    previous = Context(action="roadmap", term="2027-1", required={"ECO1101"})
    intent, after = agent("로드맵 수정은 이따가 할게요.", previous)
    assert intent.primary == "unknown" and intent.needs == ("deferred_action",)
    assert after == previous


def test_saved_plan_read_accepts_a_plan_descriptor():
    intent, _ = agent("저장한 학기별 로드맵을 조회해 주세요. 계획 재계산은 다음에 할게요.")
    assert intent.primary == "roadmap_current"
