"""Evaluate 66 new portable roadmap cases using the real solver in a synthetic catalogue."""

import argparse
import json
from decimal import Decimal
from pathlib import Path

from apps.api.personal_roadmap import personal_roadmap
from apps.api.roadmap_inputs import PersonalRoadmapRequest
from scripts.evaluate_final05_prep_fix import FIELDS, run_synthetic
from scripts.seed_final065_catalogue import CODES, TERMS

REQUIRED_RULE = {
    "key": "synthetic-prerequisite",
    "state": "verified",
    "strength": "required",
    "covers": True,
    "dimension": "prerequisites",
    "condition": {"fact": "completed", "has": "ECO1103"},
    "failure": "prerequisite_missing",
    "source": {"id": "synthetic", "locator": "fixture"},
}


def catalogue():
    rows = []
    for term in TERMS:
        for i, code in enumerate(CODES):
            campus = "international" if i == 4 else "sinchon"
            rows.append(
                {
                    "id": f"synthetic-{term}-{code}",
                    "course_code": code,
                    "name": f"합성 {code}",
                    "term": term,
                    "campus": campus,
                    "department": "ECON",
                    "credits": 3,
                    "category": "전공선택",
                    "status": "open",
                    "eligible_for_selection": True,
                    "section": "01",
                    "lab": "00",
                    "registration_rules": [REQUIRED_RULE] if code == "ECO4104" else [],
                }
            )
    return {
        "sections": rows,
        "latest": "2027-2",
        "terms": list(TERMS),
        "courses": {
            code: {"level": int(code[3]), "department": "ECON"} for code in CODES
        },
        "source_version": "final065-portable-synthetic-v1",
    }


def scenarios():
    for student in range(6):
        completed = (
            [
                {
                    "id": "synthetic-1",
                    "course_code": "ECO1103",
                    "term": "2025-1",
                    "credits": "3",
                    "grade": "A0",
                    "status": "completed",
                }
            ]
            if student % 2
            else []
        )
        if student >= 4:
            completed = completed + [
                {
                    "id": "synthetic-2",
                    "course_code": "YCA1001",
                    "term": "2025-2",
                    "credits": "0",
                    "grade": "P",
                    "status": "completed",
                }
            ]
        cohort = 2024 + student // 2
        for variation in range(11):
            cap = (6, 12, 18, 9, 3, 0, 12, 12, 18, 18, 18)[variation]
            terms = [
                {"term": "2026-2", "cap": cap},
                {"term": "2027-1", "cap": cap},
                {"term": "2027-2", "cap": cap},
            ]
            settings = {
                "terms": terms,
                "target_term": "2027-2",
                "route": "regular_single",
            }
            if variation == 1:
                settings["required"] = ["ECO1101"]
            elif variation == 2:
                settings["preferred"] = ["ECO3104"]
            elif variation == 3:
                settings["excluded"] = ["ECO1101"]
            elif variation == 6:
                settings["campus_only"] = "sinchon"
            elif variation == 7:
                settings["required"] = ["ECO4104"]
                settings["fixed_terms"] = {"ECO4104": "2026-2"}
            elif variation == 8:
                terms[1] = terms[1] | {"mode": "leave"}
            elif variation == 9:
                settings["target_term"] = "2027-1"
                settings["terms"] = terms[:2]
            profile = {
                "cohort": cohort,
                "major_type": "single",
                "courses": completed,
                "certifications": [],
                "incomplete_records": int(variation == 10),
            }
            yield {
                "id": f"F065-ROAD-{student + 1}-{variation + 1:02}",
                "profile": profile,
                "settings": settings,
                "evidence_missing": variation == 4,
                "zero_cap": variation == 5,
                "expected": {
                    "completed_credits": 3 if student % 2 else 0,
                    "cannot_verify_graduation": True,
                    "maximum_plans": 1,
                },
            }


def evaluate(case):
    data = catalogue()
    if case["evidence_missing"]:
        data = data | {"sections": [], "courses": {}}
    settings = PersonalRoadmapRequest.model_validate(case["settings"])
    result = personal_roadmap(case["profile"], data, settings, alternatives=1, seed=0)
    plans = result["alternatives"]
    assert FIELDS <= result.keys() and len(plans) <= case["expected"]["maximum_plans"]
    assert result["plan_status"] != "VERIFIED_PLAN"
    assert not any(
        job["stage"].startswith("alternative")
        for job in result["generation_metrics"].get("search_attempts", [])
    )
    assert (
        Decimal(str(result["totals"]["confirmed"]))
        == case["expected"]["completed_credits"]
    )
    allowed = {row["term"]: row for row in case["settings"]["terms"]}
    if case["evidence_missing"] or case["zero_cap"]:
        assert not plans or all(not t["courses"] for t in plans[0]["terms"])
    for plan in plans:
        seen = set()
        for term in plan["terms"]:
            codes = [row["code"] for row in term["courses"]]
            assert not seen.intersection(codes) and len(set(codes)) == len(codes)
            seen.update(codes)
            assert not set(codes) & settings.excluded
            assert (
                sum(Decimal(str(row["credits"])) for row in term["courses"])
                <= allowed[term["term"]]["cap"]
            )
            if allowed[term["term"]].get("mode") == "leave":
                assert not codes
        assert not (plan["status"] == "CONDITIONAL_PLAN" and plan["unassigned"])
        assert plan["prerequisite_review"]["state"] == "ok"
    return {
        "id": case["id"],
        "state": result["plan_status"],
        "plans": len(plans),
        "validation": result["validation_result"]["status"],
        "passed": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--legacy-catalogue", type=Path)
    parser.add_argument("--legacy-inputs", type=Path)
    args = parser.parse_args()
    rows = []
    for case in scenarios():
        try:
            row = evaluate(case)
        except (AssertionError, KeyError, ValueError) as error:
            row = {"id": case["id"], "passed": False, "reason": type(error).__name__}
        rows.append(row)
        print(row, flush=True)
    result = {"new": rows, "legacy": None}
    if args.legacy_catalogue and args.legacy_inputs:
        result["legacy"] = run_synthetic(
            args.legacy_catalogue,
            args.legacy_inputs,
            args.output.parent / "portable-legacy-66.json",
            alternatives=1,
        )
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
