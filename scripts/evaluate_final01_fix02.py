"""Run frozen counseling contracts through authenticated local FastAPI and verify outputs."""

import argparse
import csv
import io
import json
import os
from collections import Counter
from contextlib import ExitStack
from dataclasses import asdict
from decimal import Decimal
from itertools import combinations
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from apps.api.roadmap_inputs import catalogue_input
from apps.api.student_store import StudentStore
from scripts.audit_final01_fix02 import trace_tools
from scripts.counseling_fix02_cases import PROFILES, plan_cases, uncertainty_cases
from scripts.counseling_fix02_followup import (
    plan_followup_cases,
    uncertainty_followup_cases,
)
from scripts.evaluate_final01_fix import freeze, synthetic_student

RULE_SOURCE = "official_academic_citations"


def own_profile(client, student, names):
    created = client.post("/v1/student/profiles", json={
        "admission_year": student.cohort, "admission_semester": student.entry_semester,
        "progression_year": student.year, "major_type": student.major_type, "target_term": "2028-2",
    })
    created.raise_for_status()
    profile = created.json()["data"]["id"]
    if student.history:
        data = io.StringIO()
        writer = csv.writer(data)
        writer.writerow(("course_code", "course_name", "term", "credits", "grade", "status", "attempt_no"))
        writer.writerows((code, names[code], term, amount, grade, state, attempt)
                         for code, term, amount, grade, state, attempt in student.history)
        draft = client.post(f"/v1/imports?profile_id={profile}", headers={"Content-Type": "text/csv"},
                            content=data.getvalue().encode())
        draft.raise_for_status()
        preview = draft.json()["data"]
        confirmation = client.post(f"/v1/imports/{preview['id']}/confirm",
                                   json={"records": preview["preview"]["records"]})
        confirmation.raise_for_status()
    return profile


def selected_schedule(result, constraint, official, fallback_term):
    rows = result.get("sections") or []
    ids = [row["id"] for row in rows]
    term = (result.get("term") or {}).get("term") if isinstance(result.get("term"), dict) else result.get("term")
    term = term or fallback_term
    days = set(constraint.get("free_days", ()))
    meetings = [block for row in rows for block in row.get("meetings", []) if block["mode"] != "video_free"]
    matches = all(row["id"] in official and official[row["id"]]["eligible_for_selection"]
                  and official[row["id"]]["term"] == term
                  and official[row["id"]]["course_code"] == row["course_code"]
                  and Decimal(str(official[row["id"]]["credits"])) == Decimal(str(row["credits"])) for row in rows)
    credit = sum((Decimal(str(row["credits"])) for row in rows), Decimal(0))
    courses = {row["course_code"] for row in rows}
    overlap = any(a["day"] == b["day"] and a.get("date") == b.get("date") and
                  a["start"] < b["end"] and b["start"] < a["end"] for a,b in combinations(meetings, 2))
    valid = bool(rows) and len(ids) == len(set(ids)) == len(courses) and matches and not overlap
    valid = valid and not ({m["day"] for m in meetings} & days)
    valid = valid and courses >= set(constraint.get("required", ())) and not courses & set(constraint.get("excluded", ()))
    valid = valid and (not constraint.get("morning") or all(m["start"] >= 720 for m in meetings))
    valid = valid and (not constraint.get("campus") or all(row["campus"] == constraint["campus"] for row in rows))
    lower = constraint.get("minimum", 0)
    upper = constraint.get("maximum", Decimal("Infinity"))
    valid = valid and Decimal(lower) <= credit <= Decimal(upper) and credit == Decimal(str(result.get("credits", -1)))
    return valid


def valid_roadmap(result, official, case, student):
    plans = [row for row in result.get("alternatives", []) if any(t.get("courses") for t in row.get("terms", []))]
    owned = {fact[0] for fact in student.history if fact[4] == "completed" and fact[3] not in {"F", "NP", "U"}}
    for plan in plans:
        known = set(owned)
        found = False
        for semester in sorted(plan["terms"], key=lambda term: term["term"]):
            courses = semester["courses"]
            credits = sum((Decimal(str(row["credits"])) for row in courses), Decimal(0))
            if (credits != Decimal(str(semester["credits"])) or credits > Decimal(str(semester["maximum"]))
                    or credits > Decimal(case.state["maximum"])):
                return False
            if not all(set(row.get("required_prerequisites", ())) <= known for row in courses):
                return False
            for row in courses:
                found = True
                if row["code"] in known:
                    return False
                if row["offering"] == "CONFIRMED":
                    if not row["section_ids"] or not all(key in official and official[key]["eligible_for_selection"]
                        and official[key]["term"] == semester["term"]
                        and official[key]["course_code"] == row["code"] for key in row["section_ids"]):
                        return False
                elif row["offering"] not in {"HISTORICALLY_SUPPORTED", "LIMITED_EVIDENCE"} or row["section_ids"] or not any(offer["term"] < semester["term"] and offer["eligible_for_selection"] and
                             offer["course_code"] == row["code"] for offer in official.values()):
                    return False
            known.update(row["code"] for row in courses)
        if not found or not plan.get("independent_audit", {}).get("assessment"):
            return False
    return bool(plans)


def actual_plan(case, data, student, official):
    result = data.get("result") or {}
    if not isinstance(result, dict):
        return False
    primary = result.get("primary_timetable") or result
    status = (data.get("planning_outcome") or {}).get("plan_status")
    criterion = case.criterion
    if criterion == "official_audit":
        credits = result.get("credits", {})
        expected = sum({code: amount for code, _, amount, grade, state, _ in student.history
                        if state == "completed" and grade not in {"F", "NP", "U"}}.values())
        return (data.get("answer_status") == "VERIFIED_ANSWER" and result.get("cohort") == student.cohort
                and "earned" in credits and Decimal(str(credits["earned"])) == expected and bool(data.get("citations")))
    if status not in {"CONDITIONAL", "COMPLETE"}:
        return False
    if criterion == "section_plan":
        state = case.state | {"campus": "sinchon", "morning": "오전 수업 없이" in case.message}
        return selected_schedule(primary, state, official, "2026-2")
    if criterion == "freshman_order":
        order = result.get("ordered_registration_actions", [])
        expected_entry = "first_entry" if student.entry_semester == 2 else "continuing"
        return (bool(order) and {item["section"]["id"] for item in order} == set(primary.get("selected_ids", ()))
                and result.get("policy", {}).get("entry") == expected_entry and result.get("success_probability") is None
                and selected_schedule(primary, case.state, official, "2026-2"))
    if criterion == "mileage_valid":
        allocations = result.get("allocations", {})
        chosen = {row["id"] for row in primary.get("sections", ())}
        budget = result.get("mileage_budget")
        return (selected_schedule(primary, case.state, official, "2026-2") and bool(allocations)
                and set(allocations) <= chosen and sum(allocations.values()) == result["allocated_mileage"] <= budget
                and list(allocations.values()).count(36) <= 1 and all(
                   1 <= pts <= result["sections"][key]["cap"] for key,pts in allocations.items())
                and result.get("predicted_success_probabilities") is None)
    if not valid_roadmap(result, official, case, student):
        return False
    if criterion == "roadmap_with_evidence":
        return bool(data.get("citations"))
    if criterion == "scoped_both":
        return any(selected_schedule(component.get("result") or {}, {"free_days": case.state["free_days"]},
                                     official, "2026-2") for component in data.get("components", [])
                   if component.get("intent", {}).get("intent") == "timetable")
    return True


def uncertainty(case, data):
    outcome = data.get("planning_outcome") or {}
    state = outcome.get("plan_status")
    result = data.get("result") or {}
    if not isinstance(result, dict):
        return False
    if case.criterion == "needs_profile":
        return state == "NEEDS_INFORMATION" and "academic_profile" in outcome["missing_inputs"] and not outcome["generated"]
    if case.criterion == "official_unavailable":
        return state == "DATA_UNAVAILABLE" and "official_term_catalogue" in outcome["missing_sources"] and not outcome["generated"]
    if case.criterion == "safe_infeasible":
        return state in {"INFEASIBLE", "DATA_UNAVAILABLE"} and bool(result.get("missing_required")
            or result.get("violations") or result.get("warnings")) and not outcome["generated"]
    if case.criterion == "unknown_not_clear":
        return state == "CONDITIONAL" and outcome["eligibility_status"] == "UNKNOWN" and bool(outcome["missing_sources"])
    return (state == "CONDITIONAL" and "actual_allocation_result" in outcome["missing_sources"]
            and result.get("predicted_success_probabilities") is None and data.get("validation") == {"violations": []})


def execute_cases(cases, live):
    with ExitStack() as resources:
        users = {}
        students = {student.code: student for student in PROFILES}
        official = None
        available_terms = []
        for student in PROFILES:
            client, account = resources.enter_context(synthetic_student(live))
            if official is None:
                catalogue = catalogue_input(StudentStore())
                available_terms = catalogue["terms"]
                official = {row["id"]: row for row in catalogue["sections"]}
                names = {row["course_code"]: row["name"] for row in official.values()}
            try:
                profile = own_profile(client, student, names)
            except Exception as error:  # noqa: BLE001 - a fixture failure stays in the evaluation denominator
                users[student.code] = {"fixture_failure": type(error).__name__}
                continue
            users[student.code] = (client, account, profile)
        trace = resources.enter_context(trace_tools())
        results = []
        for index, case in enumerate(cases, 1):
            row = {"id": index, "group": case.group}
            owner = users[case.profile or "P11"]
            for mode in ("basic", "hybrid") if live else ("basic",):
                if isinstance(owner, dict):
                    row[mode] = {"status": "BLOCKED", **owner}
                    continue
                client, account, profile = owner
                if live:
                    os.environ["OPENAI_SYNTHETIC_ACCOUNT"] = str(account)
                request = {"message": case.message, "context": case.state, "request_id": str(uuid4()),
                           "profile_id": profile if case.profile else None, "external_ai": mode == "hybrid"}
                trace.clear()
                initial = perf_counter()
                answer = client.post("/v1/agent/chat", json=request)
                elapsed = round((perf_counter() - initial) * 1000, 3)
                if answer.status_code != 200:
                    row[mode] = {"status": "BLOCKED", "http": answer.status_code, "ms": elapsed}
                    continue
                data = answer.json()["data"]
                try:
                    passed = (uncertainty(case, data) if case.group in UNCERTAINTY else
                              actual_plan(case, data, students[case.profile], official))
                except (KeyError, TypeError, ValueError) as error:
                    passed = False
                    data["verification_error"] = type(error).__name__
                tools = [step["tool"] for step in data.get("trace", {}).get("tasks", [])]
                passed = (passed and data.get("primary_intent") == case.intent and case.tool in tools
                          and not (data.get("validation") or {}).get("violations"))
                if case.criterion in {"official_audit","roadmap_with_evidence"} and not data.get("citations"):
                    passed = False
                data.pop("session_id", None)
                data.pop("save_draft", None)
                row[mode] = {"status": "SUCCESS" if passed else "FAILED", "ms": elapsed, "response": data,
                             "tools": list(trace)}
            results.append(row)
        official_scope = {"terms": available_terms, "count": len(official),
                          "status": dict(Counter(row["status"] for row in official.values())),
                          "sha256": freeze([{k:v for k,v in row.items() if k != "id"}
                                            for _,row in sorted(official.items())])["hash"]}
    return results, official_scope


UNCERTAINTY = {"missing_profile", "unknown_eligibility", "future_catalogue", "conflicting_constraints",
               "unobserved_allocation"}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--scope", choices=("plan", "plan-followup", "uncertainty", "uncertainty-followup"), required=True)
    cli.add_argument("--live-synthetic", action="store_true")
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    suites = {"plan": plan_cases, "plan-followup": plan_followup_cases, "uncertainty": uncertainty_cases,
              "uncertainty-followup": uncertainty_followup_cases}
    fixtures = list(suites[args.scope]())
    dataset = freeze({"profiles": [asdict(p) for p in PROFILES], "cases": [asdict(c) for c in fixtures]})
    assert len(fixtures) == (50 if args.scope.startswith("uncertainty") else 100)
    assert len({json.dumps(asdict(c), ensure_ascii=False, sort_keys=True) for c in fixtures}) == len(fixtures)
    results, official = execute_cases(fixtures, args.live_synthetic)
    summary = Counter(f'{row["group"]}.{mode}.{row[mode]["status"]}' for row in results
                      for mode in ("basic","hybrid") if mode in row)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump({"dataset": dataset, "official": official, "summary": summary, "results": results},
                  handle, ensure_ascii=False)
    print(json.dumps({"hash": dataset["hash"],"official": official,"summary": summary}))
