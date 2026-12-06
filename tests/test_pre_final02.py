from scripts.evaluate_pre_final02 import evaluation_state


def test_missing_information_is_not_execution_failure_or_plan_success():
    response = {
        "answer_status": "INSUFFICIENT_EVIDENCE",
        "planning_outcome": {"plan_status": "NEEDS_INFORMATION", "execution_status": "NOT_RUN"},
        "result": None,
        "components": [{"answer_status": "PARTIAL_ANSWER"}],
    }
    assert evaluation_state(response) == "NEEDS_INFORMATION"


def test_failed_tool_takes_precedence_over_missing_input():
    assert evaluation_state({
        "planning_outcome": {"plan_status": "NEEDS_INFORMATION"},
        "trace": {"tasks": [{"status": "TOOL_ERROR"}]},
    }) == "EXECUTION_FAILED"


def test_feasible_partial_plan_is_conditional_and_unsupported_data_is_separate():
    assert evaluation_state({"planning_outcome": {"plan_status": "CONDITIONAL"}}) == "PLAN_CONDITIONAL"
    assert evaluation_state({"planning_outcome": {"plan_status": "DATA_UNAVAILABLE"}}) == "DATA_UNAVAILABLE"


def test_missing_roadmap_target_can_retain_validated_request_draft():
    from apps.api.integrated_agent import retain_roadmap_draft

    reply = {"answer_status": "INSUFFICIENT_EVIDENCE", "missing_inputs": ["target_graduation_term"]}
    assert retain_roadmap_draft("roadmap", reply, {"violations": []})
    assert not retain_roadmap_draft("roadmap", reply, {"violations": ["credit_cap"]})
    assert not retain_roadmap_draft("roadmap", reply, None)
    assert not retain_roadmap_draft("freshman", reply, {"violations": []})
