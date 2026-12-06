from types import SimpleNamespace
from uuid import UUID

from apps.api.academic_chat import Context
from apps.api.agent_intents import RequestIntents
from apps.api.agent_tools import planning
from apps.api.agent_workflow import validate_combined_result


def test_compound_adapts_only_current_timetable_constraints(monkeypatch):
    from apps.api import academic_chat

    seen = []

    def handler(action, context, *_, **_options):
        seen.append(context)
        return {"status": "PARTIAL_ANSWER", "result": {"status": "PARTIAL_PLAN"}}

    monkeypatch.setattr(academic_chat, "planning", handler)
    context = Context(term="2026-2", target_term="2028-2", free_days={4}, morning=True, required={"ECO1101"})
    turn = SimpleNamespace(context=context, intents=RequestIntents("roadmap", ("timetable",)),
                           message="2028-2까지 로드맵과 이번 학기 금요일 공강 시간표",
                           profile_id=UUID(int=1), fixed_sections=set(), store=None, bearer=None, cancelled=None)
    planning("roadmap")(turn, None, {})
    assert seen[0].free_days == set() and not seen[0].morning
    assert seen[0].required == {"ECO1101"} and turn.context == context
    turn.message = "모든 학기에 금요일 공강으로 로드맵과 시간표"
    planning("roadmap")(turn, None, {})
    assert seen[1].free_days == {4}


def test_invalid_alternative_is_not_presented_as_safe():
    state = Context(action="timetable", term="2026-2", campus="sinchon", free_days={4})
    result = {"term": "2026-2", "status": "VERIFIED_TIMETABLE", "credits": 3, "sections": [
        {"id": "sample-1", "course_code": "ECO1101", "campus": "sinchon", "credits": 3},
    ], "alternatives": [
        {"status": "VERIFIED_TIMETABLE", "credits": 3, "sections": [
            {"id": "sample-2", "course_code": "ECO1003", "campus": "international", "status": "cancelled", "credits": 3},
        ]},
    ]}
    result = validate_combined_result(result, state)
    assert {"cancelled_section", "hard_campus_violated"} <= set(result)


def test_outcome_keeps_successful_allocation_separate_from_registration_evidence():
    from apps.api.planning_outcome import planning_outcome

    reply = {"answer_status": "PARTIAL_ANSWER", "result": {"validation_status": "CONDITIONAL",
            "primary_timetable": {"selected_ids": ["local"]}, "allocations": {"local": 12}}}
    outcome = planning_outcome("mileage_strategy", reply, {"violations": []})
    assert outcome["execution_status"] == "SUCCEEDED"
    assert outcome["plan_status"] == "CONDITIONAL" and outcome["generated"] is True
    assert "actual_allocation_result" in outcome["missing_sources"]


def test_unknown_eligibility_keeps_candidate_and_explicit_year_limit_blocks():
    from apps.api.section_eligibility import section_eligibility

    row = {"term": "2026-2", "status": "open", "eligible_for_selection": True, "target_years": [2, 3],
           "eligibility": {"year_policy": "restricted"}}
    assert section_eligibility(row, completed=set(), year=None)["status"] == "UNKNOWN"
    assert section_eligibility(row, completed=set(), year=1)["status"] == "INELIGIBLE"
    assert section_eligibility(row, completed=set(), year=3)["status"] == "UNKNOWN"
    result = section_eligibility(row, completed={"ECO1103"}, year=3,
                                 prerequisites=("ECO1103",), prerequisite_source="C04 PDF 3쪽")
    assert result["checks"]["prerequisites"] == "SATISFIED"
    assert result["status"] == "UNKNOWN"  # no authoritative major/special-access clearance


def test_explicit_unrestricted_policies_and_scoped_prerequisite_proof():
    from apps.api.section_eligibility import section_eligibility

    row = {"term": "2026-2", "status": "open", "eligible_for_selection": True,
           "eligibility": {"year_policy": "unrestricted", "major_policy": "unrestricted",
                           "other_policy": "unrestricted"}}
    assert section_eligibility(row, completed=set())["status"] == "UNKNOWN"
    eligible = section_eligibility(row, completed=set(), prerequisite_source="verified synthetic section policy")
    assert eligible["status"] == "ELIGIBLE"


def test_deadline_does_not_change_existing_current_term_or_fixed_plan():
    from apps.api.agent import parse_intent
    from apps.api.agent_intents import analyze_request

    early = Context(action="timetable", term="2026-2", free_days={4}, required={"ECO1101"})
    message = "2028-2까지 졸업할 과목을 여러 학기에 나눠 담고 공강 시간표도 비교해 줘."
    _, analyzed = analyze_request(message, parse_intent(message), early)
    assert analyzed.term == "2026-2" and analyzed.target_term == "2028-2"
    assert analyzed.required == {"ECO1101"} and analyzed.free_days == {4}


def test_roadmap_preserves_independently_checked_partial_alternative():
    from apps.api.planning_outcome import planning_outcome

    result = {"status": "INFEASIBLE", "reasons": ["credit_cap_below_remaining_credits"],
              "alternatives": [{"status": "PARTIAL_PLAN", "terms": [{"courses": [{"code": "ECO1101"}]}]}]}
    outcome = planning_outcome("roadmap", {"answer_status": "PARTIAL_ANSWER", "result": result}, {"violations": []})
    assert outcome["plan_status"] == "INFEASIBLE" and not outcome["generated"]
    assert outcome["partial_alternative_available"]


def test_general_graduation_wording_does_not_change_an_explicit_start_term():
    from apps.api.agent import parse_intent
    from apps.api.agent_intents import analyze_request

    current = Context(action="timetable", term="2026-2")
    request = "2027-1 시간표와 졸업까지 들을 과목을 여러 학기에 나눠 줘."
    _, analyzed = analyze_request(request, parse_intent(request), current)
    assert analyzed.term == "2027-1" and analyzed.target_term is None
