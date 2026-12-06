"""Validate the shared synthetic plans and their counts without the application or database."""

import argparse
import json
from fractions import Fraction
from pathlib import Path

COMPLETE = {"VERIFIED_PLAN", "CONDITIONAL_PLAN"}


def verify(cases):
    assert len(cases) == len({row["case"] for row in cases}) == 66
    total, complete, partial = 0, 0, 0
    for case in cases:
        assert len(case["contract"]) == 15
        assert {"validation_result", "plan_status", "remaining_requirements"} <= set(case["contract"])
        plans = case["alternatives"]
        assert len(plans) <= 3
        schedules = set()
        for plan in plans:
            seen = set()
            placement = set()
            for term in plan["terms"]:
                courses = term["courses"]
                load = sum(Fraction(course["credits"]) for course in courses)
                assert load == Fraction(term["credits"])
                assert Fraction(term["minimum"]) <= load <= Fraction(term["cap"])
                assert term["mode"] == "regular" or not courses
                assert sum(course["category"] == "채플" for course in courses) <= 1
                for course in courses:
                    assert course["eligibility"] != "INELIGIBLE" and course["code"] not in case["excluded"]
                    assert (term["term"], course["code"]) not in placement
                    placement.add((term["term"], course["code"]))
                    if course["category"] != "채플":
                        assert course["code"] not in seen
                        seen.add(course["code"])
            assert placement and frozenset(placement) not in schedules
            schedules.add(frozenset(placement))
            assert set(case["required"]) <= set(case["completed"]) | {code for _, code in placement}
            if plan["status"] in COMPLETE:
                assert plan["audit"] == "met" and not plan["remaining"]
                complete += 1
            else:
                assert plan["status"] == "PARTIAL_PLAN"
                partial += 1
            total += 1
        if case["plan_status"] in COMPLETE:
            assert plans and plans[0]["status"] in COMPLETE
    return {"cases": len(cases), "plans": total, "complete_alternatives": complete, "partial_alternatives": partial}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    print(json.dumps(verify(json.loads(parser.parse_args().evidence.read_bytes())), indent=2))
