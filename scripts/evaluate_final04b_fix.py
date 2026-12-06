"""Evaluate full A13 roadmaps against the local, public catalogue snapshot."""

import json
from collections import Counter
from decimal import Decimal
from itertools import product
from pathlib import Path
from sys import argv
from time import perf_counter
from unittest.mock import patch

from apps.api.personal_roadmap import personal_roadmap
from apps.api.roadmap_inputs import PersonalRoadmapRequest, catalogue_input
from apps.api.student_store import StudentStore
from scripts.local_supabase import app_environment
from scripts.verify_personal_roadmap import protected_roadmap_profile

AREAS = ("문학과예술", "인간과역사", "언어와표현", "가치와윤리", "국가와사회", "지역과세계",
         "논리와수리", "정보와기술")
FOUNDATION = {2024: {"ECO1101", "ECO1103", "ECO1104"}, 2025: {"ECO1103", "ECO1104", "STA1002", "STA2105"}}
REQUIRED = {"ECO2101", "ECO2102"}


def history(catalogue, year):
    source = {row["course_code"]: row for row in catalogue["sections"] if row["eligible_for_selection"]
              and row["name"] and Decimal(str(row["credits"])) > 0}
    rows = []

    def add(code, category, area=None):
        row = source[code]
        index = len(rows)
        semester = ("2024-1", "2024-2", "2025-1", "2025-2", "2026-1", "2026-2")[index % 6]
        rows.append({"id": f"fixture-{index}", "course_code": code, "course_name": row["name"],
                     "term": semester, "category": category, "area": area, "credits": str(row["credits"]),
                     "grade": "P", "status": "completed", "level": int(code[3])})

    for index in range(4):
        add(("YCA1005", "YCA1006")[index % 2], "채플")
        rows[-1]["term"] = ("2025-1", "2025-2", "2026-1", "2026-2")[index]
        rows[-1]["repeatable"] = True
    for category in ("글쓰기", "기독교의이해", "RC101", "사회참여"):
        codes = sorted(row["course_code"] for row in source.values() if row["category"] == category)
        add(codes[0], category)
    for area in AREAS:
        code = next(code for code, row in sorted(source.items()) if row.get("area") == area
                    and Decimal(str(row["credits"])) == 3)
        add(code, "대학교양", area)
    for code in sorted(FOUNDATION[year]):
        add(code, "전공기초")
    for code in sorted(REQUIRED | ({"ECO1101"} if year >= 2025 else set())):
        add(code, "전공필수")
    add("STA1001", "교양")
    if year >= 2025:
        add("ECO1003", "전공기초")
    electives = sorted(code for code in source if code.startswith(("ECO3", "ECO4")) and code != "ECO3131")
    for code in electives[:11]:
        add(code, "전공선택")
    for code in sorted(code for code in source if code.startswith(("BIZ3", "BIZ4"))):
        if len([row for row in rows if row["level"] in {3, 4}]) >= 15:
            break
        add(code, "일반선택")
    for code, row in sorted(source.items()):
        if sum(Decimal(item["credits"]) for item in rows) >= 127:
            break
        if code.startswith("YC") and code not in {item["course_code"] for item in rows}:
            add(code, row["category"], row.get("area"))
    for code in sorted(code for code in source if code.startswith("BIZ")):
        if sum(Decimal(item["credits"]) for item in rows) >= 127:
            break
        if code not in {item["course_code"] for item in rows}:
            add(code, "일반선택")
    return rows


def scenarios(catalogue):
    cases = ("completed", "liberal", "chapel", "rc", "advanced", "required", "leave", "unavailable",
             "student_unknown", "double_major", "minor", "short_capacity", "retake", "same_course", "cross")
    for (year, horizon), family in product(product((2024, 2025), (2, 4)), cases):
        rows = history(catalogue, year)
        if family == "liberal":
            rows = [row for row in rows if row["area"] not in {"정보와기술", "가치와윤리", "국가와사회"}]
        if family == "chapel":
            rows = [row for row in rows if row["category"] != "채플" or row["term"] < "2026-1"]
        if family == "rc":
            rows = [row for row in rows if row["category"] != "RC101"]
        if family == "advanced":
            rows = [row for row in rows if row["level"] < 3 or int(row["id"].rsplit("-", 1)[1]) % 2]
        if family in {"required", "leave", "retake"}:
            rows = [row for row in rows if row["course_code"] != "ECO2101"]
        if family == "retake":
            rows.append({"id": "failed-required", "course_code": "ECO2101", "term": "2026-2", "credits": "3",
                         "status": "failed", "grade": "F", "attempt_no": 1, "category": "전공필수"})
        if family == "same_course":
            rows += [{"id": "former", "course_code": "YCD1102", "term": "2026-1", "credits": "3",
                      "status": "completed", "grade": "C0", "attempt_no": 1},
                     {"id": "repeated", "course_code": "YCD1105", "term": "2026-2", "credits": "3",
                      "status": "completed", "grade": "B0", "attempt_no": 2, "retake": "counted"}]
        if family == "cross":
            rows = [row for row in rows if not row["course_code"].startswith("ECO3")]
            rows.append({"id": "business", "course_code": "BIZ1101", "term": "2026-1", "credits": "3",
                         "status": "completed", "grade": "P", "category": "전공선택"})
        terms = [{"term": term, "cap": "18"} for term in ("2027-1", "2027-2", "2028-1", "2028-2")[:horizon]]
        if family == "leave":
            terms[0] = {"term": terms[0]["term"], "mode": "leave"}
        if family == "short_capacity":
            rows = rows[:5]
            terms = [{"term": row["term"], "cap": "3"} for row in terms]
        if family == "unavailable":
            terms = [{"term": "2027-3", "mode": "summer"}, {"term": "2027-2", "mode": "leave"}]
        major = {"double_major": "double", "minor": "minor"}.get(family, "single")
        profile = {"courses": rows, "cohort": year, "major_type": major, "certifications": [],
                   "incomplete_records": int(family == "student_unknown")}
        if family == "same_course":
            profile["equivalences"] = [{"original": "YCD1102", "replacement": "YCD1105", "from_term": "2026-2",
                                       "through_term": "2026-2", "retake": True, "status": "VERIFIED",
                                       "source": "https://creyon.yonsei.ac.kr/uc/notice/student-notice.do?articleNo=15037&mode=view"}]
        route = {"double": "economics_primary_double", "minor": "minor"}.get(major, "regular_single")
        settings = {"terms": terms, "target_term": terms[-1]["term"], "route": route}
        yield f"{year}-{horizon}-{family}", family, profile, settings


def check_response(family, profile, catalogue, response):
    before = response["current"]["assessment"]
    if family == "unavailable":
        assert response["target_feasibility"]["status"] == "DATA_UNAVAILABLE"
    if family == "short_capacity":
        assert response["target_feasibility"]["status"] == "INFEASIBLE"
    evaluated = {(row["course_code"], row["term"], row["campus"]) for row in catalogue["sections"]
                 if row["eligible_for_selection"]}
    valid_codes = {row[0] for row in evaluated}
    for plan in response["alternatives"]:
        assert plan["estimated_graduation_term"] is None or (
            plan["independent_audit"]["status"] == "met" and not plan["unassigned"]
            and not profile["incomplete_records"])
        assert family not in {"student_unknown", "double_major"} or plan["status"] != "VERIFIED_PLAN"
        assert family != "student_unknown" or plan["status"] == "PARTIAL_PLAN"
        used = set()
        for row in plan["terms"]:
            assert sum(Decimal(str(course["credits"])) for course in row["courses"]) == row["credits"]
            assert row["credits"] <= row["effective"]
            if row["mode"] == "leave":
                assert not row["courses"]
            chapel = 0
            for course in row["courses"]:
                assert course["code"] in valid_codes
                assert course["registration_eligibility"]["status"] != "INELIGIBLE"
                if course["category"] == "채플":
                    chapel += 1
                else:
                    assert course["code"] not in used
                    used.add(course["code"])
            assert chapel <= 1
    return before["status"] if before else "unsupported"


def protected(catalogue, legacy, folder):
    profile, history_result, _, pending, _ = protected_roadmap_profile()
    terms = [{"term": term, "cap": "18", "desired": "15"}
             for term in ("2027-1", "2027-2", "2028-1", "2028-2", "2029-1")]
    settings = PersonalRoadmapRequest(terms=terms, target_term=terms[-1]["term"], route="regular_single",
                                      portal_pending_total=pending)
    prior = json.loads((folder.parent / "final04b/protected-roadmap.json").read_bytes())
    result = {"A": [{"status": plan["status"], "audit": plan["audit_status"],
                     "gap_kinds": plan["unassigned"]} for plan in prior["alternatives"]],
              "B01": history_result["completion_comparison"], "B02": history_result["history_comparison"]}
    for group, data in (("B", legacy), ("C", catalogue)):
        generated = personal_roadmap(profile, data, settings)
        result[group] = [{"status": plan["status"], "audit": plan["independent_audit"]["status"],
                          "gap_kinds": [row["requirement_id"] for row in plan["unassigned"]],
                          "conditional_course_count": plan["tradeoffs"]["projected_courses"],
                          "scholastic_actions": [row["kind"] for row in plan["noncredit_actions"]]}
                         for plan in generated["alternatives"]]
    (folder / "protected-comparison.json").write_text(json.dumps(result, ensure_ascii=True, indent=2), encoding="utf-8")


def run(folder):
    with patch.dict("os.environ", app_environment()):
        store = StudentStore()
        catalogue = catalogue_input(store)
        old = catalogue_input(store, include_supplementary=False)
    protected(catalogue, old, folder)
    summaries = []
    times = []
    with (folder / "full-roadmap-cases.jsonl").open("w", encoding="utf-8") as handle:
        for case, family, profile, settings in scenarios(catalogue):
            start = perf_counter()
            response = personal_roadmap(profile, catalogue, PersonalRoadmapRequest.model_validate(settings))
            before = check_response(family, profile, catalogue, response)
            seconds = perf_counter() - start
            times.append(seconds)
            plans = Counter(plan["status"] for plan in response["alternatives"])
            result = {"id": case, "profile": profile, "settings": settings, "before": before,
                      "status": response["status"], "target": response["target_feasibility"]["status"],
                      "alternatives": response["alternatives"], "metrics": response.get("metrics"), "seconds": seconds}
            handle.write(json.dumps(result, default=str, ensure_ascii=True) + "\n")
            handle.flush()
            summaries.append((case, result["status"], result["target"], dict(plans)))
            print(case, response["status"], dict(plans), round(seconds, 2), flush=True)
    summary = {"cases": len(summaries), "catalogue_sections": len(catalogue["sections"]),
               "catalogue_courses": len(catalogue["courses"]), "version": catalogue["source_version"],
               "status": Counter(item[1] for item in summaries), "targets": Counter(item[2] for item in summaries),
               "alternatives": dict(sum((Counter(item[3]) for item in summaries), Counter())),
               "p95_seconds": sorted(times)[int(len(times) * 0.95) - 1], "items": summaries}
    (folder / "full-roadmap-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    run(Path(argv[1]))
