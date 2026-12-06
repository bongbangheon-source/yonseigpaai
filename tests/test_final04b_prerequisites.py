"""Compare planned and independently replayed prerequisite conditions."""

from decimal import Decimal

import pytest

from apps.api.personal_roadmap import independent_check
from apps.api.roadmap_inputs import candidate_catalogue
from apps.api.roadmap_solver import optimize
from tests.test_personal_roadmap import (
    MICRO_PREREQUISITE,
    catalogue,
    observed,
    request,
    term,
)


def completed(code):
    return {"fact": "completed", "has": code}


D, A, B, C = "ECO3101", "ECO2101", "ECO2102", "ECO2103"


@pytest.mark.parametrize(("condition", "first", "same", "feasible", "conditional"), [
    ({"all": [{"any": [completed(A), completed(B)]}, completed(C)]}, (B, C), (), True, True),
    ({"all": [{"any": [completed(A), completed(B)]}, completed(C)]}, (A,), (), False, False),
    (completed(A), (), (A,), False, False),
    ({"any": [completed(A), {"fact": "in_progress", "has": A}]}, (), (A,), True, True),
    ({"fact": f"grade:{A}", "gte": 3.0}, (A,), (), True, True),
    ({"fact": "department_approval", "eq": True}, (), (), True, True),
    ({"not": {"fact": "department_approval", "eq": True}}, (), (), True, True),
    ({"all": [{"fact": "department_approval", "eq": True}, completed(C)]}, (), (), False, False),
    ({"any": [False, True]}, (), (), True, False),
])
def test_solver_and_independent_prerequisite_replay(condition, first, same, feasible, conditional):
    early, late = "2026-1", "2026-2"
    settings = request(term(early), term(late), required={D})
    rule = MICRO_PREREQUISITE | {"condition": condition}
    data = catalogue(observed(D, late, rules=(rule,)), *(observed(code, early) for code in first),
                     *(observed(code, late) for code in same))
    caps = {term_key: {"effective": Decimal(18), "desired": None, "mode": "regular"}
            for term_key in (early, late)}
    options, _ = candidate_catalogue(data, settings, caps, set(), set())
    outcome = optimize(options, caps, (), settings, (), set(), {}, "earliest", full=True)
    assert (outcome["selected"] is not None) is feasible
    proposed = outcome["selected"] or frozenset(option.course.id for option in options)
    valid, verification = independent_check(options, proposed, caps, settings, set(), (), {})
    assert valid is feasible
    assert any(issue["code"] == "conditional_section_prerequisite" for issue in verification["issues"]) is conditional


def test_term_specific_section_rules_keep_distinct_choices():
    settings = request(term("2026-2"))
    simple = MICRO_PREREQUISITE
    grade = simple | {"condition": {"fact": f"grade:{A}", "gte": 3.0}}
    alternative = simple | {"condition": {"any": [completed(A), completed(B)]}}
    source = catalogue(observed(D, "2026-2", rules=(grade,)), observed(D, "2026-2", section="02", rules=(alternative,)))
    choices, _ = candidate_catalogue(source, settings, ["2026-2"], set(), set())
    assert len(choices) == 2
