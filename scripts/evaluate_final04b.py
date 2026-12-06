"""Execute synthetic academic contracts and an exhaustive roadmap oracle."""

import json
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from itertools import product
from pathlib import Path
from sys import argv
from time import perf_counter

from apps.api.a13_adopted import adopted_audit
from apps.api.credit_engine import Attempt, calculate_credits
from apps.api.graduation_engine import CourseFact
from apps.api.personal_roadmap import independent_check
from apps.api.roadmap_inputs import PersonalRoadmapRequest, candidate_catalogue
from apps.api.roadmap_solver import Goal, optimize

GRADE_TENTHS = dict(zip(
    ("A+", "A0", "A-", "B+", "B0", "B-", "C+", "C0", "C-", "D+", "D0", "D-", "F"),
    (43, 40, 37, 33, 30, 27, 23, 20, 17, 13, 10, 7, 0), strict=True,
))
CODES = ("SYN1001", "SYN1002", "SYN1003", "SYN2001")
TERMS = ("2026-1", "2026-2", "2027-1")
SCOPES = (
    ("regular_single", "single", 2023, 48, 33), ("regular_single", "single", 2026, 48, 24),
    ("economics_primary_double", "double", 2024, 36, 21),
    ("economics_primary_double", "double", 2025, 36, 12),
    ("minor", "minor", 2023, 21, 9), ("minor", "minor", 2025, 21, 9),
)


def record(key, code, grade, credits, term, **extra):
    state = {"F": "failed", "NP": "not_passed", "U": "not_passed", "W": "withdrawn", "I": "in_progress"}
    return {"id": key, "course_code": code, "grade": grade, "credits": credits, "term": term,
            "status": state.get(grade, "completed"), **extra}


def normalized_gpa(result, expected):
    value = result["gpa"]
    return value is None if expected is None else (
        value is not None and abs(Fraction(value) - expected) < Fraction(1, 10 ** 25)
    )


def credit_result(rows, posted):
    result = calculate_credits([Attempt(**row) for row in rows], 2025)
    weight = sum((Fraction(row["credits"]) for row in posted if row["grade"] in GRADE_TENTHS
                  and row["status"] != "recognized" and not row.get("exclude_gpa")), Fraction())
    sum_points = sum((Fraction(row["credits"]) * GRADE_TENTHS[row["grade"]] / 10 for row in posted
                      if row["grade"] in GRADE_TENTHS and row["status"] != "recognized"
                      and not row.get("exclude_gpa")), Fraction())
    total = sum((Fraction(row["credits"]) for row in posted if row["status"] in ("completed", "recognized")
                 and not row.get("exclude_credit")), Fraction())
    expected = {"earned": str(total), "weight": str(weight), "points": str(sum_points),
                "gpa": str(sum_points / weight) if weight else None}
    actual = {key: result[key] for key in ("earned", "gpa_credits", "gpa_points", "gpa", "warnings")}
    passed = (Fraction(result["earned"]) == total and Fraction(result["gpa_credits"]) == weight
              and Fraction(result["gpa_points"]) == sum_points and normalized_gpa(result, sum_points / weight if weight else None))
    return expected, actual, passed


def school_cases():
    grades = (*GRADE_TENTHS, "P", "S", "NP", "U", "W", "I")
    doses = ("0", "0.5", "1", "1.5", "2", "2.5", "3", "4")
    for grade, credits in product(grades, doses):
        rows = [record("primary", "SYN1001", grade, credits, "2026-1"),
                record("second", "SYN2001", "B+", "1.5", "2026-2")]
        posted = rows if grade not in {"W", "I"} else rows[1:]
        yield "grade_weighting", rows, *credit_result(rows, posted)
    for origin, grade, credits in product(("F", "NP", "A0", "P"), ("F", "B0", "C-", "P"), ("0.5", "2", "3", "4")):
        first = record("first", "SYN1001", origin, "3", "2026-1", attempt_no=1)
        redo = record("repeat", "SYN1001", grade, credits, "2026-2", attempt_no=2,
                      retake="exception" if origin in {"F", "NP"} else "counted")
        yield "retake", [first, redo], *credit_result([first, redo], [first, redo] if origin in {"F", "NP"} else [redo])
    for grade, credits in product(("A0", "B+", "P", None), ("0.5", "1", "2", "3", "6")):
        rows = [record("transfer", "SYN1001", grade, credits, "2026-1", status="recognized"),
                record("grade", "SYN2001", "C0", "3", "2026-2")]
        yield "recognized_credit", rows, *credit_result(rows, rows)
    for grade, credits in product(("A+", "B-", "C0", "D-", "F"), ("1", "3")):
        rows = [record("nongpa", "SYN1001", grade, credits, "2026-1", exclude_gpa=True),
                record("grade", "SYN2001", "B0", "3", "2026-2")]
        yield "exclude_gpa", rows, *credit_result(rows, rows)
    for scope, n in product(SCOPES, range(9)):
        route, major_type, cohort, required, elective = scope
        count = n % 5
        rows = [CourseFact(**record(str(i), f"ECO{3200+i}", "P", "3", "2026-1"), category="전선", level=3)
                for i in range(count)]
        if n >= 5:
            rows.append(CourseFact(**record("outside", "SYN1001", "P", "3", "2026-2"), category="전선", level=1))
        actual = adopted_audit(rows, cohort=cohort, major_type=major_type, route=route)
        nodes = {node["id"]: node for node in actual["assessment"]["children"]}
        expected = [required, elective, 3 * count]
        observed = [int(Decimal(nodes["major"]["target"])), int(Decimal(nodes["major_electives"]["target"])),
                    int(Decimal(nodes["major_electives"]["current"]))]
        yield "official_scope_synthetic_records", {"route": route, "cohort": cohort, "courses": [
            row.model_dump(mode="json") for row in rows
        ]}, expected, observed, expected == observed


def condition(family):
    def completed(code):
        return {"fact": "completed", "has": code}

    a, b, c, _ = CODES
    return (
        completed(a),
        {"all": [completed(a), completed(b)]},
        {"any": [completed(a), completed(b)]},
        {"all": [{"any": [completed(a), completed(b)]}, completed(c)]},
        {"any": [completed(a), {"fact": "in_progress", "has": a}]},
    )[family]


def expected_prerequisites(family, schedule):
    a, b, c, d = (schedule.get(code, 99) for code in CODES)
    expressions = (a < d, a < d and b < d, min(a, b) < d,
                   min(a, b) < d and c < d, a <= d)
    return expressions[family]


def section(code, term, credits, rules):
    return {"id": code + ":" + term, "course_code": code, "name": code, "department": "ECON",
            "term": term, "campus": "sinchon", "credits": credits, "category": "전선",
            "status": "open", "eligible_for_selection": True, "registration_rules": rules}


def evaluate_schedule(family, availability, caps, credits, target, demand):
    choices = [[None, *slots] for slots in availability]
    feasible = []
    for assignments in product(*choices):
        schedule = {code: slot for code, slot in zip(CODES, assignments, strict=True) if slot is not None}
        if CODES[-1] not in schedule or not expected_prerequisites(family, schedule):
            continue
        loads = [sum(credits[i] for i, assigned in enumerate(assignments) if assigned == slot)
                 for slot in range(len(TERMS))]
        if any(load > cap for load, cap in zip(loads, caps, strict=True)) or sum(loads) < target:
            continue
        if demand and not any(code in schedule for code in CODES[:2]):
            continue
        feasible.append((schedule, loads))
    return feasible


def rank_schedule(solution, strategy):
    schedule, loads = solution
    if strategy == "earliest":
        return max(schedule.values()), sum(loads), max(loads)
    if strategy == "balanced":
        return sum(loads), max(loads), max(schedule.values())
    return sum(loads), max(schedule.values()), max(loads)


def roadmap_cases():
    for family, predecessors, caps, goal in product(range(5), range(5), range(4), range(2)):
        caps = ((3, 6, 6), (6, 3, 3), (4, 4, 4), (2, 5, 2))[caps]
        credits = (2, 3, 2, 3)
        slots = ((0,), (1,), (0, 2), (1, 2), (0, 1, 2))
        availability = (slots[predecessors], slots[(predecessors + 2) % 5], (0, 1), (1, 2))
        target = 7 if goal else 0
        expected = evaluate_schedule(family, availability, caps, credits, target, goal)
        settings = PersonalRoadmapRequest(terms=[{"term": term, "cap": cap} for term, cap in zip(TERMS, caps, strict=True)],
                                          target_term=TERMS[-1], required={CODES[-1]}, early_required=False)
        rule = {"dimension": "prerequisites", "key": "synthetic", "state": "verified", "strength": "required",
                "condition": condition(family), "source": {"locator": "synthetic roadmap contract"}}
        sections = [section(code, TERMS[slot], credit, [rule] if code == CODES[-1] else [])
                    for code, periods, credit in zip(CODES, availability, credits, strict=True) for slot in periods]
        catalog = {"sections": sections, "courses": {code: {"department": "ECON", "level": None} for code in CODES},
                   "latest": TERMS[-1]}
        options, _ = candidate_catalogue(catalog, settings, TERMS, set(), set())
        bounds = {term: {"desired": None, "effective": Decimal(cap), "mode": "regular"}
                  for term, cap in zip(TERMS, caps, strict=True)}
        weights = {row.course.id: int(row.course.credits * 100) for row in options}
        requirements = [Goal("total", 100 * target, weights, "credit")]
        if goal:
            requirements.append(Goal("one_elective", 1, {row.course.id: 1 for row in options
                                     if row.course.code in CODES[:2]}, "count"))
        results = {}
        for strategy in ("earliest", "balanced", "reliable"):
            start = perf_counter()
            result = optimize(options, bounds, requirements, settings, (), set(), {}, strategy, full=True)
            elapsed = round((perf_counter() - start) * 1000, 3)
            selected = result["selected"]
            chosen = {row.course.code: TERMS.index(row.course.term) for row in options if selected and row.course.id in selected}
            best = min((rank_schedule(solution, strategy) for solution in expected), default=None)
            independent = independent_check(options, selected, bounds, settings, set(), (), {})[0] if selected else None
            match = next((result for result in expected if result[0] == chosen), None)
            correct = bool(match and independent and result["optimal"] and rank_schedule(match, strategy) == best
                           if expected else result["status"] == "INFEASIBLE")
            results[strategy] = {"solver_status": result["status"], "optimal": result["optimal"],
                                 "expected_objective": best, "schedule": chosen, "independent": independent,
                                 "right": correct, "ms": elapsed}
        yield {"condition": condition(family), "caps": caps, "credits": credits, "availability": availability,
               "minimum_total": target, "one_elective_required": bool(goal), "feasible_count": len(expected),
               "strategies": results}


def run(destination):
    destination.mkdir(parents=True, exist_ok=True)
    academic = [
        {"group": group, "input": data, "expected": expected, "actual": observed, "right": right}
        for group, data, expected, observed, right in school_cases()
    ]
    roadmaps = list(roadmap_cases())
    summary = {
        "academic": dict(Counter(row["group"] for row in academic)),
        "academic_total": len(academic), "academic_right": sum(row["right"] for row in academic),
        "roadmaps_total": len(roadmaps), "feasible_problems": sum(row["feasible_count"] > 0 for row in roadmaps),
        "roadmaps_right": sum(all(strategy["right"] for strategy in row["strategies"].values()) for row in roadmaps),
        "strategy": {},
    }
    for strategy in ("earliest", "balanced", "reliable"):
        values = [row["strategies"][strategy] for row in roadmaps]
        latencies = sorted(row["ms"] for row in values)
        summary["strategy"][strategy] = {"right": sum(row["right"] for row in values),
            "solutions": sum(bool(row["schedule"]) for row in values),
            "independent": sum(row["independent"] is True for row in values),
            "p50_ms": latencies[99], "p95_ms": latencies[189], "p99_ms": latencies[197]}
    for name, data in (("academic-cases", academic), ("roadmap-cases", roadmaps)):
        payload = json.dumps(data, ensure_ascii=True, indent=2).encode()
        (destination / f"{name}.json").write_bytes(payload)
        summary[f"{name}_sha256"] = sha256(payload).hexdigest()
    (destination / "synthetic-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    print(json.dumps(run(Path(argv[1])), indent=2))
