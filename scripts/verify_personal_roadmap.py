"""Read protected B01/B02 locally and emit only aggregate roadmap validation evidence."""

import json
import re
from decimal import Decimal
from unittest.mock import patch

from apps.api.personal_roadmap import personal_roadmap
from apps.api.roadmap_inputs import PersonalRoadmapRequest, catalogue_input
from apps.api.student_store import StudentStore
from scripts.local_supabase import DEV_DIR, DEV_ID, ROOT, app_environment, status
from scripts.phase00_inventory import source_root
from scripts.verify_official_inputs import (
    identity,
    parse_upload,
    unique_source,
    verify_academics,
)


def protected_roadmap_profile():
    root = source_root(None, ROOT / ".env")
    historical = verify_academics(root, 2025)
    completion_bytes = unique_source(root, "B01").read_bytes()
    history_bytes = unique_source(root, "B02").read_bytes()
    assert historical["paired"] and identity(completion_bytes) == identity(history_bytes)
    assert historical["history_comparison"] == {"attempted_match": 5, "earned_match": 5, "gpa_match": 5}
    assert historical["history_cumulative_comparison"] == dict.fromkeys(("attempted", "earned", "gpa"), "match")
    completion = parse_upload(completion_bytes, "application/pdf")
    history = parse_upload(history_bytes, "application/pdf")
    cohort = int(identity(history_bytes)[:4])
    portal = next(row for row in completion.portal_audit_rows if row["area"] == "total")
    confirmed, pending, total = [Decimal(portal[key]) for key in ("confirmed", "in_progress", "required")]
    facts = [{"id": f"local-{index}", "course_code": row.course_code, "course_name": row.course_name,
              "term": row.term, "credits": str(row.credits), "grade": row.grade, "status": row.status,
              "category": row.category, "level": int(re.search(r"\d", row.course_code)[0]),
              "repeatable": row.category == "채플"} for index, row in enumerate(history.records)]
    profile = {"cohort": cohort, "major_type": "single", "courses": facts, "certifications": [],
               "incomplete_records": len(history.issues)}
    return profile, historical, confirmed, pending, total


def verify():
    env = app_environment()
    settings = status(DEV_DIR, DEV_ID)
    assert env["STUDENT_SUPABASE_URL"] == settings["API_URL"]
    assert env["STUDENT_SUPABASE_PUBLISHABLE_KEY"] == settings["PUBLISHABLE_KEY"]
    profile, historical, confirmed, pending, total = protected_roadmap_profile()
    with patch.dict("os.environ", env):
        catalogue = catalogue_input(StudentStore(), include_supplementary=False)
    assert (len(catalogue["courses"]), len(catalogue["sections"])) == (75, 590)
    terms = [{"term": term, "cap": "18", "desired": "15"}
             for term in ("2027-1", "2027-2", "2028-1", "2028-2", "2029-1")]
    base = {"target_term": terms[-1]["term"], "terms": terms, "route": "regular_single",
            "portal_pending_total": str(pending)}
    excluded = personal_roadmap(profile, catalogue, PersonalRoadmapRequest(**base, include_in_progress=False))
    included = personal_roadmap(profile, catalogue, PersonalRoadmapRequest(**base))
    constrained = personal_roadmap(profile, catalogue, PersonalRoadmapRequest(
        **{**base, "target_term": "2027-1", "terms": terms[:1]}, include_in_progress=False
    ))
    assert included["totals"]["confirmed"] == confirmed
    assert included["totals"]["identified_pending_credits"] == 0
    assert included["totals"]["unidentified_pending_credits"] == pending
    assert included["totals"]["expected_if_all_reported_pass"] == confirmed + pending
    assert excluded["totals"]["expected_if_all_reported_pass"] == confirmed
    assert included["alternatives"] and excluded["alternatives"]
    assert constrained["status"] == "INFEASIBLE"
    assert all(item["status"] == "PARTIAL_PLAN" for item in included["alternatives"])
    assert all(not item["estimated_graduation_term"] for item in included["alternatives"])
    current = {node["id"]: node for node in included["current"]["assessment"]["children"]}
    assert Decimal(current["total"]["target"]) == total
    assert all(set(slot).isdisjoint({"course_code", "code"}) for plan in included["alternatives"] for slot in plan["unassigned"])
    working_schedules = []
    alternatives = []
    for plan in included["alternatives"]:
        schedule = {(term["term"], row["code"]) for term in plan["terms"] for row in term["courses"]}
        assert schedule not in working_schedules
        assert all(term["credits"] <= term["effective"] for term in plan["terms"])
        working_schedules.append(schedule)
        remaining = {node["id"]: node["gap"] for node in plan["independent_audit"]["assessment"]["children"]
                     if node["id"] in {"total", "major", "major_electives", "liberal", "advanced"}}
        alternatives.append({"strategy": plan["strategy"], "credits": plan["credits"],
                             "solver": plan["solver_status"], "status": plan["status"],
                             "loads": [term["credits"] for term in plan["terms"]],
                             "audit_status": plan["independent_audit"]["status"], "remaining": remaining,
                             "unassigned": sorted(slot["requirement_id"] for slot in plan["unassigned"]),
                             "different_course_terms_from_first": len(schedule ^ working_schedules[0]),
                             "tradeoffs": plan["tradeoffs"]})
    return {"history_rows": len(profile["courses"]), "terms": included["totals"]["completed_terms"],
            "source_comparison": historical["completion_comparison"],
            "history_comparison": historical["history_comparison"],
            "history_cumulative_comparison": historical["history_cumulative_comparison"],
            "confirmed": confirmed, "pending_reported": pending, "pending_identified": 0,
            "expected_if_all_reported_pass": confirmed + pending, "required": total,
            "gaps": {key: current[key]["gap"] for key in ("total", "major", "major_electives", "liberal", "advanced")},
            "included_status": included["status"], "confirmed_status": excluded["status"],
            "hard_cap_status": constrained["status"], "alternatives": alternatives, "metrics": included["metrics"]}


if __name__ == "__main__":
    try:
        print(json.dumps(verify(), default=str, ensure_ascii=True))
    except (AssertionError, KeyError, OSError, RuntimeError, ValueError) as error:
        raise SystemExit(f"Protected roadmap verification failed ({type(error).__name__}).") from None
