from decimal import Decimal

import pytest
from pydantic import ValidationError
from test_personal_roadmap import profile, request, term
from test_personal_timetable import scope, section

from apps.api.personal_timetable import build_context, generate_timetable
from apps.api.planning import PlannedCourse
from apps.api.review_catalog import EvidenceIndex, rank_key, syllabus_facts
from apps.api.review_evidence import (
    PRESETS,
    MetricEvidence,
    ReviewWeights,
    academic_ordinal,
    comparison,
    distribution,
    rating_score,
    score_evidence,
    summarize_metric,
)
from apps.api.roadmap_inputs import Candidate
from apps.api.roadmap_solver import Goal, optimize
from apps.api.timetable_inputs import PersonalTimetableRequest


def aggregate(score, *, count="unknown"):
    return MetricEvidence(scale="normalized_0_100", aggregate=score, count=None if count == "unknown" else count)


def permitted(code, *, metric="rating", mean=90, scope="course", teacher=None, key=None, as_of="2025-03-01",
              viewpoint="synthetic", version="fixture"):
    return {"code": code, "metric": metric, "scope": scope, "instructor": teacher, "section_id": key,
            "observed_on": as_of, "review_term": None, "scale": "normalized_0_100", "mean": mean,
            "raw": None, "sample_count": 25, "original_count": None, "origin": viewpoint, "source_revision": version,
            "deduplication": "not_applicable"}


@pytest.mark.parametrize("bad", [0, -1, float("inf"), float("nan"), 1001])
def test_weights_constraints(bad):
    with pytest.raises(ValidationError):
        ReviewWeights(rating=bad, grade=0, teamwork=0, assignment=0)


def test_structured_evidence_and_final_arithmetic():
    rating = MetricEvidence(scale="stars_1_5", raw=[5], count=15, aggregate=rating_score(5))
    distributions = {"grade": [87, 13, 0], "teamwork": [93, 7, 0], "assignment": [20, 53, 27]}
    signals = {"rating": rating, **{name: MetricEvidence(scale="three_percent", raw=raw, aggregate=distribution(raw))
                                    for name, raw in distributions.items()}}
    result = score_evidence(signals, "2026-2")
    assert result["coverage"] == 1
    assert result["score"] == pytest.approx(92)
    assert sum(row["contribution"] for row in result["metrics"].values()) == pytest.approx(result["score"])
    assert result["metrics"]["grade"]["sample_count"] is None
    assert result["metrics"]["grade"]["mean"] == 93.5
    assert not result["metrics"]["rating"]["recency_applied"]
    assert result["confidence"] == "LOW"
    assert distribution([93, 4, 4]) == pytest.approx(9500 / 101)
    assert distribution([96, 3, 0]) == pytest.approx(9750 / 99)
    with pytest.raises(ValueError):
        distribution([96, 3, 6])
    with pytest.raises(ValueError):
        rating_score(5.5)
    assert rating_score(1) == 20


def test_half_life_weighted_mean_bayes_ess_and_future_boundary():
    data = MetricEvidence(scale="archive_rate_20_100", original_count=4, raw=[20, 100],
                          buckets=[{"term": "2024-2", "count": 1, "mean": 100},
                                   {"term": "2026-2", "count": 2, "mean": 20},
                                   {"term": "2027-1", "count": 1, "mean": 100}])
    result = summarize_metric(data, academic_ordinal("2026-2"), prior=75)
    assert result["sample_count"] == 3 and result["original_count"] is None and result["raw"] is None
    assert result["weighted_count"] == 2.5
    assert result["ess"] == pytest.approx(6.25 / 2.25)
    assert result["mean"] == 36 and result["score"] == pytest.approx((90 + 750) / 12.5)
    assert result["first_term"] == "2024-2" and result["latest_term"] == "2026-2"
    assert summarize_metric(data, academic_ordinal("2026-2"))["prior_strength"] == 0
    assert academic_ordinal("2025-1") < academic_ordinal("2025-3") < academic_ordinal("2025-2")
    assert academic_ordinal("2025-2") < academic_ordinal("2025-4") < academic_ordinal("2026-1")


def test_missing_coverage_safe_ranking_and_plan_credit_weight():
    stars = score_evidence({"rating": aggregate(100)}, "2026-2", priors={"grade": 60})
    assert stars["observed_score"] == 100 and stars["score"] is None and stars["coverage"] == 0.4
    assert stars["possible_range"] == [40, 100]
    assert stars["metrics"]["grade"]["state"] == "PRIOR_ONLY" and stars["metrics"]["grade"]["score"] is None
    none = score_evidence({}, "2026-2", availability="restricted")
    assert none["observed_score"] is None and none["possible_range"] == [0, 100]
    assert none["metrics"]["rating"]["state"] == "RESTRICTED"
    weaker = score_evidence(dict.fromkeys(PRESETS["balanced"], aggregate(60)), "2026-2")
    ranked = sorted([{"course_code": "A", "evaluation": {**stars, "instructor_match": "unverified"}},
                     {"course_code": "B", "evaluation": {**weaker, "instructor_match": "unverified"}}],
                    key=rank_key)
    assert ranked[0]["course_code"] == "B"
    compared = comparison([(Decimal(3), stars), (Decimal(1), weaker), (Decimal(3), None)])
    assert compared["observed_credit_weighted_mean"] == 90 and compared["unscored_courses"] == 1
    assert compared["coverage"] == pytest.approx((3 * 0.4 + 1) / 7)


def test_scope_gate_and_no_cross_source_merging():
    older_course = permitted("ECO1101", mean=70, as_of="2024-01-01")
    newer_course = permitted("ECO1101", mean=75)
    teacher = permitted("ECO1101", mean=95, scope="instructor", teacher="Fixture")
    division = section("ECO1101", "월1", instructor="Fixture")
    exact = permitted("ECO1101", mean=96, scope="section", teacher="Fixture", key=division["id"])
    another = permitted("ECO1101", metric="grade", mean=80, viewpoint="reviewed", version="other")
    indexed = EvidenceIndex([older_course, newer_course, teacher, exact, another])
    assert indexed.score("ECO1101", "2026-2", section=division)["scope"] == "section"
    copy = {**division, "id": "not-the-same"}
    assert indexed.score("ECO1101", "2026-2", section=copy)["scope"] == "instructor"
    split = {**copy, "instructors": "Fixture/Other"}
    fallback = indexed.score("ECO1101", "2026-2", section=split)
    assert fallback["scope"] == "course" and fallback["instructor"] is None and fallback["coverage"] < 1
    assert indexed.score("ECO1101", "2024-1")["observed_score"] == 70
    assert indexed.score("ECO1003", "2026-2")["observed_score"] is None


def test_verified_syllabus_teamwork_separate_from_reviews():
    yes = section("ECO3104", "월1", revision=1)
    other = section("ECO3104", "화1", division="02", revision=1)
    assert syllabus_facts(yes)["teamwork"] is True
    assert syllabus_facts(other)["teamwork"] is None
    context = build_context(profile(), [yes, other], scope(),
                            PersonalTimetableRequest(term="2026-2", teamwork_policy="exclude_confirmed"))
    assert "teamwork_required" in context.excluded[yes["id"]] and not context.excluded[other["id"]]
    strict = build_context(profile(), [yes, other], scope(),
                           PersonalTimetableRequest(term="2026-2", teamwork_policy="verified_none"))
    assert "teamwork_unknown" in strict.excluded[other["id"]]


def test_timetable_weights_change_soft_choice_with_hard_eligible_rows():
    wanted = section("ECO1101", "월1", instructor="Rating")
    preferred = section("ECO1101", "월1", division="02", instructor="Grade")
    closed = section("ECO1101", "월1", division="03", instructor="Unreachable", state="cancelled")
    required = section("ECO1103", "목1")
    conflict = section("ECO1104", "월1", instructor="Unreachable")
    scores = EvidenceIndex([permitted(row["course_code"], teacher=row["instructors"], scope="instructor",
                                     metric=metric, mean=(90 if row == wanted else 50) if metric == "rating"
                                     else (90 if row == preferred else 50))
                            for row in (wanted, preferred, closed, conflict) for metric in ("rating", "grade")])
    selected = []
    for preset in ("rating", "grade"):
        settings = PersonalTimetableRequest(term="2026-2", review_priority=True, review_weights=PRESETS[preset],
                                            maximum=6, minimum=6, target=6, required={"ECO1101", "ECO1103"})
        ctx = build_context(profile(), [wanted, preferred, closed, required, conflict], scope(), settings,
                            reviews=scores)
        result = generate_timetable(ctx)
        assert not result["violations"] and required["id"] in result["selected_ids"]
        assert closed["id"] not in result["selected_ids"] and conflict["id"] not in result["selected_ids"]
        assert result["review_summary"]["unscored_courses"] == 1
        selected.append(set(result["selected_ids"]))
    assert wanted["id"] in selected[0] and preferred["id"] in selected[1]


def test_roadmap_score_is_a_late_objective_and_dependency_remains_hard():
    scope_index = EvidenceIndex([permitted("ECO1101", mean=95), permitted("ECO1104", mean=65)])
    weights = {"rating": 100, "grade": 0, "teamwork": 0, "assignment": 0}
    options = [Candidate(PlannedCourse(id=code, code=code, term="2026-2", credits=3, level=1, offered="verified"),
                         code, "CONFIRMED", 1, 1, ("sinchon",), review_score=scope_index.score(code, "2026-2", weights))
               for code in ("ECO1101", "ECO1104")]
    settings = request(term("2026-2", 3), review_priority=True, review_weights=weights)
    terms = {"2026-2": {"effective": Decimal(3), "desired": Decimal(3)}}
    result = optimize(options, terms, [], settings, (), set(), {}, "earliest", full=False)
    # A verified minimum goal controls load before score, even with an available high score.
    assert result["selected"] == frozenset()
    forced = settings.model_copy(update={"required": frozenset({"ECO1104"})})
    assert optimize(options, terms, [], forced, (), set(), {}, "earliest", full=False)["selected"] == {"ECO1104"}
    equivalent = [Goal("equal_credit", 300, {row.course.id: 300 for row in options}, "credits")]
    assert optimize(options, terms, equivalent, settings, (), set(), {}, "earliest", full=True)["selected"] == {"ECO1101"}
