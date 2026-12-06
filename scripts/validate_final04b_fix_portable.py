"""Independently check shared synthetic academic results with the standard library."""

import argparse
import json
from collections import defaultdict
from fractions import Fraction
from itertools import product
from pathlib import Path

GRADE = {"A+": "4.3", "A0": "4.0", "A-": "3.7", "B+": "3.3", "B0": "3.0", "B-": "2.7",
         "C+": "2.3", "C0": "2.0", "C-": "1.7", "D+": "1.3", "D0": "1.0", "D-": "0.7", "F": "0"}
WIDTH = {"1": 0, "3": 1, "2": 2, "4": 3}


def chronological(term):
    year, part = term.split("-")
    return int(year) * 4 + WIDTH[part]


def counts(rows, links):
    chronological_rows = sorted(rows, key=lambda row: (chronological(row["term"]), row["id"]))
    dropped = set()
    for current in chronological_rows:
        if current.get("retake") != "counted" or current.get("attempt_no") is None:
            continue
        before = [row for row in chronological_rows if row.get("attempt_no") == current["attempt_no"] - 1
                  and chronological(row["term"]) < chronological(current["term"])
                  and (row["course_code"] == current["course_code"] or any(
                      link["original"] == row["course_code"] and link["replacement"] == current["course_code"]
                      and link["retake"] and link["status"] == "VERIFIED"
                      and chronological(link["from_term"]) <= chronological(current["term"])
                      and (not link["through_term"] or chronological(current["term"]) <= chronological(link["through_term"]))
                      for link in links))]
        if len(before) == 1 and current["grade"] != "A+" and len(dropped) < 6 and (
                current["term"][-1] in {"1", "2"} or current.get("previous_grade_finalized")):
            dropped.add(before[0]["id"])
    earned = []
    weights, quality = Fraction(0), Fraction(0)
    for row in chronological_rows:
        if row["id"] in dropped or row["status"] not in {"completed", "failed"}:
            continue
        grade = row["grade"]
        credit = Fraction(row["credits"])
        if grade in GRADE:
            weights += credit
            quality += credit * Fraction(GRADE[grade])
        if grade == "P" or grade in GRADE and grade != "F":
            earned.append(row)
    return earned, sum((Fraction(row["credits"]) for row in earned), Fraction(0)), quality / weights if weights else None


def requirement(row, earned, certificates):
    scopes = row["conditions"]
    target = Fraction(row["target"])
    matching = [item for item in earned if (not scopes["category"] or item.get("category") == scopes["category"])
                and (not scopes["categories"] or item.get("category") in scopes["categories"])]
    codes = {item["course_code"] for item in matching}
    kind = row["kind"]
    if kind == "all":
        return all(requirement(child, earned, certificates) for child in row["children"])
    if kind == "choose_n":
        return sum(requirement(child, earned, certificates) for child in row["children"]) >= target
    if kind == "required":
        return scopes["code"] in codes
    if kind == "cert":
        return scopes["code"] in certificates
    if kind == "count":
        return len({(item["course_code"], item["term"]) for item in matching}) >= target
    if kind == "area":
        balances = defaultdict(Fraction)
        for item in matching:
            area = item.get("area")
            if area and (not scopes["areas"] or area in scopes["areas"]):
                balances[area] += Fraction(item["credits"])
        return sum(amount >= Fraction(scopes["minimum_area_credits"]) for amount in balances.values()) >= target
    if kind in {"total", "category", "level"}:
        return sum(Fraction(item["credits"]) for item in matching
                   if kind != "level" or item.get("level") in scopes["levels"]) >= target
    raise ValueError(kind)


def schedule_ok(rows):
    for index, (day, start, end) in enumerate(rows):
        if start >= end or any(day == other and max(start, left) < min(end, right) for other, left, right in rows[:index]):
            return False
    return True


def exhaustive(domains, limits, prerequisites):
    valid = []
    for terms in product(*(domains[code] for code in domains)):
        applied = dict(zip(domains, terms, strict=True))
        if any(term is not None and sum(value == term for value in terms) > limits[term] for term in terms):
            continue
        if any(applied[dependent] is not None and (applied[prior] is None or applied[prior] >= applied[dependent])
               for prior, dependent in prerequisites):
            continue
        valid.append(len([term for term in terms if term is not None]))
    return max(valid) if valid else 0


def check_contract(data):
    prior = data["gpa"]["rows"]
    links = data["gpa"]["links"]
    for key, relation in (("with_official_relation", links), ("without_official_relation", [])):
        _, credits, average = counts(prior, relation)
        assert [str(credits), str(average)] == data["gpa"][key]
    observed = set()
    for plan in data["full_roadmaps"]:
        for option in plan["alternatives"]:
            seen = set()
            for term in option["terms"]:
                load = sum(Fraction(row["credits"]) for row in term["courses"])
                assert load == Fraction(term["credits"]) <= Fraction(term["effective"])
                assert term["mode"] != "leave" or not term["courses"]
                assert sum(row["category"] == "채플" for row in term["courses"]) <= 1
                for planned in term["courses"]:
                    code = planned["code"]
                    assert planned["registration_eligibility"]["status"] != "INELIGIBLE"
                    assert code not in seen
                    if planned["category"] != "채플":
                        seen.add(code)
            if option["estimated_graduation_term"]:
                assert option["status"] in {"CONDITIONAL_PLAN", "VERIFIED_PLAN"}
                assert option["independent_audit"]["status"] == "met" and not option["unassigned"]
            observed.add((plan["id"], option["strategy"]))
    for case in data["degree"]:
        normalized = case["rows"]
        assert requirement(case["rules"], normalized, set(case["certificates"])) == case["met"]
    for exam in data["timetable"]:
        assert schedule_ok(exam["blocks"]) == exam["valid"]
    for case in data["mileage"]:
        allocations = case["allocations"]
        assert (sum(allocations) == case["budget"] and all(
            1 <= value <= maximum for value, maximum in zip(allocations, case["upper"], strict=True)
        )) == case["valid"]
    for case in data["exhaustive"]:
        assert exhaustive(case["domains"], case["caps"], case["prerequisites"]) == case["maximum"]
    return {"roadmaps_checked": len(observed), "gpa_cases": 2, "degree_cases": len(data["degree"]),
            "timetable_cases": len(data["timetable"]), "mileage_cases": len(data["mileage"]),
            "exhaustive_cases": len(data["exhaustive"])}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("contract", type=Path)
    print(json.dumps(check_contract(json.loads(parser.parse_args().contract.read_bytes())), indent=2))
