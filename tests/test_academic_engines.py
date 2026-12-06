from decimal import Decimal

from apps.api.credit_engine import Attempt, calculate_credits
from apps.api.graduation_engine import CourseFact, Rule, RulePack, audit
from apps.api.graduation_rules import candidate


def attempt(key, code, grade, *, status="completed", term="2026-2", credits="3", **fields):
    return Attempt(id=key, course_code=code, term=term, credits=credits, grade=grade, status=status, **fields)


def test_gpa_uses_official_weights_and_keeps_projected_and_nongraded_separate():
    rows = [
        attempt("a", "SYN1001", "B+"),
        attempt("b", "SYN1002", "A+"),
        attempt("c", "SYN1003", "P", credits="0.5"),
        attempt("d", "SYN1004", "S"),
        attempt("e", "SYN1005", "W", status="withdrawn"),
        attempt("f", "SYN1006", "NP", status="not_passed"),
        attempt("g", "SYN1007", "U", status="not_passed"),
        attempt("h", "SYN1008", "A0", exclude_gpa=True),
        attempt("i", "SYN1009", None, status="in_progress", predicted_grade="A0"),
    ]
    result = calculate_credits(rows, 2026)
    assert Decimal(result["earned"]) == Decimal("12.5")
    assert Decimal(result["gpa"]) == Decimal("3.8")
    assert result["in_progress"] == "3"
    assert Decimal(result["projected_earned"]) == Decimal("15.5")
    assert Decimal(result["projected_gpa"]) == Decimal("34.8") / 9
    assert result == calculate_credits(list(reversed(rows)), 2026)
    assert calculate_credits(rows[2:3], 2026)["gpa"] is None


def test_retake_to_f_keeps_original_grade_and_recomputes_confirmed_result():
    previous = attempt("a", "SYN1001", "A0", term="2025-2", attempt_no=1)
    latest = attempt("b", "SYN1001", "F", status="failed", attempt_no=2, retake="counted")
    result = calculate_credits([previous, latest], 2026)
    assert Decimal(result["earned"]) == 0
    assert Decimal(result["gpa"]) == 0
    assert result["entries"][0]["raw_grade"] == "A0"
    assert result["entries"][0]["decision"] == "retake_excluded"
    assert "retake_unverified" in calculate_credits([previous, latest.model_copy(update={"retake": None})],
                                                    2026)["warnings"]
    seasonal = latest.model_copy(update={"term": "2026-3"})
    assert "retake_unverified" in calculate_credits([previous, seasonal], 2026)["warnings"]
    eligible = seasonal.model_copy(update={"previous_grade_finalized": True})
    assert not calculate_credits([previous, eligible], 2026)["warnings"]


def test_beyond_quota_f_grade_stays_in_average():
    original = attempt("a", "SYN1001", "F", status="failed", attempt_no=1, term="2025-2")
    repeated = attempt("b", "SYN1001", "A0", retake="exception", attempt_no=2)
    result = calculate_credits([original, repeated], 2026)
    assert result["gpa"] == "2.0"
    assert result["earned"] == "3"


def rule(key, kind, **values):
    return Rule(id=key, label=key, kind=kind, source=f"synthetic:{key}", **values)


def course(key, code, **fields):
    base = attempt(key, code, fields.pop("grade", "A0"), status=fields.pop("status", "completed"),
                   credits=fields.pop("credits", "3"))
    return CourseFact(**base.model_dump(), **fields)


def test_graduation_allocates_exclusive_credit_and_handles_recognition_waiver_and_certificates():
    root = rule("degree", "all", children=(
        rule("major", "category", category="major", target=3, exclusive_group="credit"),
        rule("advanced", "level", levels=(3, 4), target=3, exclusive_group="credit"),
        rule("required", "required", code="SYN4000"),
        rule("choice", "choose_n", children=(rule("choice1", "required", code="SYN3001"),
                                             rule("choice2", "required", code="SYN4001"))),
        rule("chapel", "count", category="chapel", target=1),
        rule("rc", "cert", code="rc"),
        rule("english", "cert", code="english"),
    ))
    pack = RulePack("synthetic-v1", 2023, 2026, root, True, {"SYN4000": frozenset({"SYN4001"})})
    rows = [course("a", "SYN3001", category="major", level=3),
            course("b", "SYN4001", level=4, status="in_progress", grade=None),
            course("c", "CHP1001", grade="P", credits="0.5", category="chapel")]
    status = audit(pack, rows, cohort=2025, certificates={"rc": True}, verified_waivers=("english",))
    results = {item["id"]: item for item in status["assessment"]["children"]}
    assert status["status"] == "projected"
    assert sum(results[item]["status"] == "met" for item in ("major", "advanced")) == 1
    assert results["required"]["needed_courses"] == ["SYN4000"]
    assert results["choice"]["status"] == "met"
    assert status == audit(pack, list(reversed(rows)), cohort=2025, certificates={"rc": True},
                           verified_waivers=("english",))


def test_candidate_cohorts_stay_separate_and_never_confirm_unverified_rules():
    older, later = candidate(2024), candidate(2025)
    assert "programming" not in {node.id for node in older.root.children}
    assert "programming" in {node.id for node in later.root.children}
    facts = [course("a", "ECO1003"), course("b", "ECO1105")]
    result = audit(later, facts, cohort=2026)
    choice = next(row for row in result["assessment"]["children"] if row["id"] == "programming")
    assert choice["status"] == "met"
    assert result["status"] == "unknown"
    assert audit(older, [], cohort=2024, major_type="double")["status"] == "unsupported"


def test_distinct_area_threshold_and_repeatable_chapel_counts():
    root = rule("degree", "all", children=(
        rule("areas", "area", target=2, category="liberal", minimum_area_credits=Decimal(3)),
        rule("chapel", "count", target=2, category="chapel"),
    ))
    facts = [course("a", "SYN1001", category="liberal", area="A"),
             course("b", "SYN1002", category="liberal", area="B", credits="1"),
             course("c", "SYN1003", category="liberal", area="B", credits="2"),
             course("d", "CHP1001", grade="P", credits="0.5", category="chapel")
             .model_copy(update={"repeatable": True, "term": "2026-1"}),
             course("e", "CHP1001", grade="P", credits="0.5", category="chapel")
             .model_copy(update={"repeatable": True})]
    pack = RulePack("synthetic-v2", 2023, 2026, root, True)
    assert audit(pack, facts, cohort=2025)["status"] == "met"
