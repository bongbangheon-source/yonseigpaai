from apps.api.section_eligibility import section_eligibility

SOURCE = {"id": "test-source", "version": 1, "locator": "synthetic p. 1"}


def check(*rules, phase="general_mileage", facts=None, completed=(), registration_required=False, **fields):
    row = {
        "term": "2026-2", "campus": "sinchon", "department": "ECON",
        "course_code": "ECO2102", "section": "03", "lab": "00", "status": "open",
        "eligible_for_selection": True, "eligibility": {},
        "registration_rules": rules,
    }
    row.update(fields)
    return section_eligibility(row, completed=set(completed), year=2, phase=phase, facts=facts,
                               registration_required=registration_required)


def rule(key, dimension, condition, *, phase=None, status="verified", strength="required", covers=False):
    return {"key": key, "phase": phase, "dimension": dimension, "condition": condition,
            "source": SOURCE, "state": status, "strength": strength, "covers": covers}


def test_phase_scope_and_owned_major_are_independent():
    priority = rule("econ-priority", "major", {"fact": "primary_major", "eq": "ECON"}, phase="econ_priority")
    assert check(priority, facts={"primary_major": "HIST"})["status"] == "UNKNOWN"
    assert check(priority, phase="econ_priority")["missing_inputs"] == ["primary_major"]
    result = check(priority, phase="econ_priority", facts={"primary_major": "HIST", "secondary_majors": ["ECON"]})
    assert result["status"] == "INELIGIBLE"
    assert result["official_evidence"] == [SOURCE]


def test_recommended_and_concurrent_do_not_become_completed():
    recommended = rule("recommend", "prerequisites", {"fact": "completed", "has": "ECO1103"},
                       strength="recommended")
    either = rule("either", "prerequisites", {"any": [
        {"fact": "completed", "has": "ECO1103"}, {"fact": "in_progress", "has": "ECO1001"},
    ]})
    assert check(recommended)["status"] == "UNKNOWN"
    assert check(either, facts={"in_progress": []})["status"] == "INELIGIBLE"
    assert check(either, facts={"in_progress": ["ECO1001"]})["status"] == "UNKNOWN"


def test_conflicts_and_incomplete_coverage_do_not_allow():
    condition = {"fact": "primary_major", "eq": "ECON"}
    hard = rule("major", "major", condition, covers=True)
    conflict = rule("major", "major", {"not": condition}, covers=True)
    assert check(hard, conflict, facts={"primary_major": "ECON"})["status"] == "UNKNOWN"
    assert check(hard, facts={"primary_major": "ECON"})["status"] == "UNKNOWN"
    assert check(hard, facts={"primary_major": "HIST"}, status="cancelled")["status"] == "INELIGIBLE"


def test_full_verified_coverage_is_required_for_eligible():
    dimensions = ["year", "major", "other", "prerequisites"]
    rules = [rule(name, name, {"fact": "year", "gte": 1}, phase="general_mileage", covers=True) for name in dimensions]
    assert check(*rules)["status"] == "ELIGIBLE"
    assert check(*rules[:-1])["status"] == "UNKNOWN"
    assert check(*rules, eligible_for_selection=False)["status"] == "UNKNOWN"

def test_unspecified_registration_does_not_confirm_a_phase():
    rules = [rule(name, name, True, covers=True) for name in ("year", "major", "other", "prerequisites")]
    result = check(*rules, phase=None, registration_required=True)
    assert result["course_eligibility"] == "ELIGIBLE"
    assert result["phase_eligibility"] == "UNKNOWN"
    assert result["status"] == "UNKNOWN"


def test_typed_phase_without_direct_scope_facts_does_not_confirm_registration():
    rules = [rule(name, name, True, covers=True) for name in ("year", "major", "other", "prerequisites")]
    result = check(*rules, phase="econ_priority", registration_required=True)
    assert result["course_eligibility"] == "ELIGIBLE"
    assert result["status"] == "UNKNOWN"
