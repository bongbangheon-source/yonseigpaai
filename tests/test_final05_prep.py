"""Check bounded candidate equivalence and exact A13 contribution reuse."""

from decimal import Decimal

from apps.api.personal_roadmap import contributions, profile_state
from apps.api.roadmap_inputs import candidate_catalogue
from apps.api.roadmap_solver import Goal, bound_interchangeable, optimize
from tests.test_personal_roadmap import catalogue, observed, profile, request, term


def test_projection_matches_full_a13_audit_with_scope_and_retake_evidence():
    owner = profile()
    owner["curriculum_evidence"] = [{
        "code": "YCA3002", "year": 2026, "title": "sample", "category": "대학교양", "area": "정보와기술",
    }]
    options = catalogue(
        observed("ECO2102", "2026-2"),
        observed("ECO3106", "2026-2"),
        observed("YCA3002", "2026-2") | {"name": "Sample", "category": "학선"},
        observed("YCB1101", "2026-2") | {"name": "Sample", "category": "글쓰기"},
    )
    settings = request(term("2026-2"))
    _, basis, _, audit, _, completed, blocked, retakable = profile_state(owner, settings)
    rows, _ = candidate_catalogue(options, settings, {"2026-2"}, completed, blocked)
    prior = [item for _, item in contributions(rows, basis, owner, settings, retakable)]
    independent = set()
    current = [item for _, item in contributions(rows, basis, owner, settings, retakable, audit,
                                                   interchangeable=independent)]
    assert prior == current
    assert "ECO2102/2026-2" not in independent
    assert "ECO3106/2026-2" in independent


def test_bound_keeps_capacity_and_preserves_previous_choices():
    codes = [f"ECO{3200 + index}" for index in range(24)]
    semesters = ("2027-1", "2027-2")
    rows = catalogue(*(observed(code, "2026-1") for code in codes),
                     *(observed(code, "2026-2") for code in codes))
    settings = request(*(term(key) for key in semesters))
    options, _ = candidate_catalogue(rows, settings, semesters, set(), set())
    inputs = {row.course.id for row in options}
    constraints = {key: {"effective": Decimal(6), "desired": None} for key in semesters}
    previous = (frozenset({f"{codes[-1]}/2027-1"}),)
    goal = Goal("total", 1200, dict.fromkeys(inputs, 300), "credit")
    output = bound_interchangeable(options, constraints, [goal], settings, inputs, previous, (), ())
    reduced = {row.course.code for row in output}
    assert reduced == set(codes[:4]) | {codes[-1]}
    assert all(sum(row.course.term == key for row in output) == 5 for key in semesters)
    result = optimize(options, constraints, [goal], settings, (), set(), {}, "earliest", full=True,
                      interchangeable=inputs, previous=previous)
    assert result["selected"] is not None and len(result["selected"]) == 4



def test_scoped_curriculum_only_changes_the_verified_semester():
    from apps.api.academic_context import apply_curriculum
    from apps.api.graduation_engine import CourseFact

    def course(term):
        return CourseFact(id=term, course_code="UCR1015", course_name="사회참여(SE)", term=term,
                          category="학필", credits=1, grade="P", status="completed")

    evidence = [{"code": "UCR1015", "title": "사회참여(se)", "year": 2025, "terms": ["2025-2"],
                 "category": "사회참여", "area": None}]
    rows = apply_curriculum([course("2025-1"), course("2025-2"), course("2026-2")], evidence)
    assert [row.category for row in rows] == ["학필", "사회참여", "학필"]



def test_roadmap_choice_replays_without_solver_and_rejects_changed_scope(monkeypatch):
    from apps.api import personal_roadmap as module
    from apps.api.roadmap_inputs import RoadmapSelection

    owner = profile()
    choices = catalogue(observed("ECO1103", "2026-2"), observed("ECO2101", "2026-2"))
    settings = request(term("2026-2", "3"), required={"ECO1103"})
    generated = module.personal_roadmap(owner, choices, settings)["alternatives"][0]
    selection = RoadmapSelection.model_validate(generated["selection"])

    def never_solve(*args, **kwargs):
        raise AssertionError("existing plans must be validated without another optimization")

    monkeypatch.setattr(module, "optimize", never_solve)
    same = module.replay_choice(owner, choices, settings, selection, generated["id"])
    assert same["plan"]["id"] == generated["id"]
    assert same["plan"]["terms"] == generated["terms"]
    changed = owner | {"incomplete_records": 1}
    assert module.replay_choice(changed, choices, settings, selection, generated["id"]) is None
