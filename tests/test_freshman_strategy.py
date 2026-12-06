from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from apps.api.academic_chat import Context, classify_request, updated_context
from apps.api.freshman_policy import registration_policy
from apps.api.freshman_routes import FreshmanRequest, reconcile_held_load
from apps.api.freshman_strategy import eligibility, historical_reference, order_actions
from apps.api.main import app


def test_dated_policy_scope_and_separate_entry_type():
    with TestClient(app) as client:
        reply = client.get("/v1/catalog/registration/first-year-policy?term=2026-1&progression_year=1&entry=first_entry")
        assert reply.status_code == 200
        result = reply.json()["data"]
    assert result["stages"][0]["starts_at"] == "2026-02-24T09:00:00+09:00"
    assert result["stages"][1]["starts_at"] == "2026-03-05T08:00:00+09:00"
    assert result["stages"][1]["waitlist_reset"] is True
    assert result["designated_and_automatic"][1]["operation"] == "automatic_after_adjustment"
    assert registration_policy("2026-2", 1, "returning")["stages"][0]["starts_at"].startswith("2026-08-25")
    assert registration_policy("2026-2", 2, "returning")["status"] == "SEPARATE_REGISTRATION_REQUIRED"
    assert registration_policy("2026-1", 1, "transfer")["stages"] == []
    assert registration_policy("2027-1", 1, "first_entry")["status"] == "POLICY_UNVERIFIED"


def test_recommended_year_does_not_confirm_eligibility_and_hard_stops_override():
    row = {"status": "open", "target_years": [1], "eligibility": {"year_policy": "unresolved"}}
    assert eligibility(row, []) == "CONDITIONAL"
    assert eligibility({**row, "target_years": [2]}, []) == "UNVERIFIED"
    assert eligibility({**row, "target_years": [2]}, [], advisory=True) == "CONDITIONAL"
    assert eligibility({**row, "target_years": [2], "eligibility": {"year_policy": "restricted"}}, [], held=True) == "INELIGIBLE"
    assert eligibility({**row, "status": "cancelled"}, [], held=True) == "INELIGIBLE"
    assert eligibility(row, ["prerequisite_missing"]) == "INELIGIBLE"
    assert eligibility({**row, "eligibility": {"freshman_window": "verified"}}, []) == "VERIFIED"


def test_mileage_reference_excludes_current_and_protected_counts():
    option = SimpleNamespace(row={"term": "2026-1", "campus": "sinchon", "course_code": "ECO1101",
                                  "section": "01", "lab": "00"})
    row = {"status": "open", "term": "2025-2", "campus": "sinchon", "section_key": "ECO1101-01-00",
           "observation": {"quota": 100, "applicants": 116, "application_mean": 11.81}}
    other = {**row, "section_key": "ECO1101-02-00", "observation": {"quota": 100, "applicants": 54, "application_mean": 10}}
    protected = {**row, "section_key": "ECO1101-03-00", "observation": {"quota": 100, "applicants": None}}
    actual = historical_reference([row, other, protected, {**row, "term": "2026-1"}], option)
    assert actual["ratio"] == 1.16 and actual["course"]["application_ratio"] == .85
    assert actual["course"]["comparable_sections"] == 2 and actual["freshman_demand"] is None
    assert historical_reference([protected], option)["ratio"] is None


def test_strategies_and_missing_history_have_distinct_results():
    rows = [{"section": {"id": key, "course_code": key}, "priority_components": {
        "required": required, "academic": required, "scarcity": scarcity, "history": history,
        "preference": preference, "preserved": 0}}
        for key, required, scarcity, history, preference in [("A", 1, -2, .85, 0), ("B", 0, 0, 1.5, 0),
                                                             ("C", 0, -1, None, 2)]]
    assert order_actions(rows, "required")[0]["section"]["id"] == "A"
    assert order_actions(rows, "competition")[0]["section"]["id"] == "B"
    assert order_actions(rows, "competition", omit=("history",))[0]["section"]["id"] == "A"
    assert order_actions(rows, "preference")[0]["section"]["id"] == "C"


def test_fixed_and_failed_are_disjoint_and_pending_load_is_not_duplicated():
    key = UUID(int=1)
    base = {"settings": {"term": "2026-2"}, "progression_year": 1, "successful_sections": [key]}
    with pytest.raises(ValueError, match="registration_actions_conflict"):
        FreshmanRequest.model_validate({**base, "failed_sections": [key]})
    request = FreshmanRequest.model_validate(base)
    settings = request.settings.model_copy(update={"fixed_sections": request.successful_sections})
    row = {"id": str(key), "course_code": "ECO1101", "credits": 3, "eligible_for_selection": True}
    pending = {"id": "a", "status": "registered", "term": "2026-2", "course_code": "ECO1101", "credits": "3"}
    assert reconcile_held_load({"courses": [pending]}, [row], settings)["courses"] == []
    conflicting = [pending, {**pending, "id": "b"}]
    assert reconcile_held_load({"courses": conflicting}, [row], settings)["courses"] == conflicting


def test_chat_failure_refers_to_previously_shown_section():
    previous = Context(action="freshman", term="2026-2", target=12, free_days={4}, freshman_year=1,
                       freshman_order=[UUID(int=9), UUID(int=10)])
    message = "첫 번째 분반에 실패했어. 남은 시간표를 다시 만들어 줘."
    assert classify_request(message, "timetable", previous) == "freshman"
    updated = updated_context(message, "freshman", previous, {})
    assert updated.freshman_failed == {UUID(int=9)}
    assert (updated.target, updated.free_days) == (12, {4})


def test_final_policies_share_actions_and_count_held_credits_once():
    from apps.api.freshman_evaluation import compare_orders, simulate_orders

    actions = [
        {"section": {"id": key, "course_code": key, "credits": 3},
         "priority_components": {"required": required, "academic": academic, "scarcity": scarcity,
                                 "history": ratio, "preference": preference, "preserved": 0}}
        for key, required, academic, scarcity, ratio, preference in [
            ("A", 1, 3, 0, .95, 0), ("B", 0, 0, -2, 1.01, 0), ("C", 0, 1, -1, None, 1),
        ]
    ]
    orders = compare_orders(actions)
    assert set(orders) == {f"F{i}" for i in range(8)}
    assert all(len(order) == 3 and set(order) == {"A", "B", "C"} for order in orders.values())
    assert orders["F2"][0] == "B"
    assert orders["F6"][0] == orders["F7"][0] == "A"
    first = simulate_orders(actions, orders, held_credits=3, target=12, repetitions=60, seed=512)
    assert first == simulate_orders(actions, orders, held_credits=3, target=12, repetitions=60, seed=512)
    assert first["basis"] == "synthetic"
    assert set(first["policies"]) == set(orders)
    assert all(3 <= row["mean_credits"] <= 12 for row in first["policies"].values())


def test_first_year_advising_uses_declared_entry_and_cohort():
    from apps.api.freshman_strategy import advising_courses

    for entry in ("returning", "transfer", "unverified"):
        assert not advising_courses(2026, registration_policy("2026-2", 1, entry))
    policy = registration_policy("2026-2", 1, "continuing")
    assert "ECO1101" in advising_courses(2026, policy)
    assert not advising_courses(2025, policy)


def test_first_year_history_groups_one_public_request():
    from apps.api.freshman_routes import history_by_course

    calls = []

    def request(method, path, *, data):
        calls.append((method, path, data))
        return [{"course_code": "ECO1101"}, {"course_code": "ECO1103"}, {"course_code": "ECO1101"}]

    result = history_by_course(SimpleNamespace(request=request), ["ECO1101", "ECO1103", "ECO1101"])
    assert set(result) == {"ECO1101", "ECO1103"} and len(result["ECO1101"]) == 2
    assert calls == [("POST", "/rest/v1/rpc/query_yonsei_mileage_batch",
                      {"requested_courses": ["ECO1101", "ECO1103"]})]


def test_reported_closed_section_is_separate_from_failure_and_cannot_be_held():
    one, two = UUID(int=1), UUID(int=2)
    base = {"settings": {"term": "2026-2"}, "progression_year": 1, "closed_sections": [one]}
    request = FreshmanRequest.model_validate({**base, "failed_sections": [two]})
    assert request.closed_sections == {one} and request.failed_sections == {two}
    with pytest.raises(ValueError, match="registration_actions_conflict"):
        FreshmanRequest.model_validate({**base, "successful_sections": [one]})
    with pytest.raises(ValueError, match="registration_actions_conflict"):
        FreshmanRequest.model_validate({**base, "failed_sections": [one]})
