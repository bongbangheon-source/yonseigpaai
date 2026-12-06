"""Use authenticated synthetic students and official local RAG evidence."""

import json
from collections import Counter
from decimal import ROUND_CEILING, Decimal
from itertools import product
from pathlib import Path
from sys import argv
from time import perf_counter
from unittest.mock import patch

from apps.api.student_store import StudentStore
from scripts.evaluate_final01_fix import synthetic_student
from scripts.evaluate_official_knowledge import SYLLABI, evaluate
from scripts.local_supabase import DEV_DIR, DEV_ID, status


def knowledge_cases():
    routes = (
        ("regular_single", "경제학 일반입학 주전공", 2024, 2023),
        ("regular_single", "경제학 일반입학 주전공", 2026, 2025),
        ("general_transfer", "경제학 일반편입", 2023, 2023),
        ("general_transfer", "경제학 일반편입", 2025, 2025),
        ("degree_transfer", "경제학 학사편입", 2024, 2023),
        ("degree_transfer", "경제학 학사편입", 2026, 2025),
        ("economics_primary_double", "경제학 제1전공 이중전공", 2024, 2023),
        ("economics_primary_double", "경제학 제1전공 이중전공", 2025, 2025),
        ("commerce_undecided", "상경계열 경제·응용통계", 2026, 2025),
        ("global_basic_education", "글로벌기초교육학부 경제학", 2025, 2025),
    )
    rules = (("total", "학위 요건의 전체 졸업학점 하한"), ("major", "전공 합계 최소 이수"),
             ("major_electives", "전공선택 최소 학점"), ("advanced", "고학년 3000·4000 단위"),
             ("liberal", "교양 소계 학점 기준"))
    for route_entry, rule in product(routes, rules):
        route, label, cohort, first = route_entry
        key, wording = rule
        yield "frozen", f"{cohort}학번 {label}의 {wording} 근거", {
            "requested_kind": "rules", "cohort": cohort, "route": route,
        }, f"rule:{route}:{first}:{key}"
    for code, scope in product(SYLLABI, ("평가 항목의 원래 계획서", "선수학습의 원래 강의계획서",
                                        "이수 전 강의 목표의 출처")):
        yield "frozen", f"2026-2 {code} {scope} 자료를 찾아 주세요", {
            "requested_kind": "syllabus", "course": code, "academic_term": "2026-2",
        }, f"source={SYLLABI[code]}"
    for code, term in product(SYLLABI, ("2027-1", "2028-2")):
        yield "frozen", f"{term} {code}의 해당 학기 공지 강의계획서 원문", {
            "requested_kind": "syllabus", "course": code, "academic_term": term,
        }, None


def counseling_cases():
    for current, credits in product(("2.70", "3.00", "3.25", "3.60", "4.10", "4.30"), (3, 6, 9, 12, 15, 18)):
        avg = max(Decimal(0), (Decimal(current) * (3 + credits) - 12) / credits)
        yield ("credit_goal", f"목표 평점 {current}을 위해 앞으로 {credits}학점을 이수하면 필요한 평균이 얼마야?",
               {"gpa_status": "UNREACHABLE" if avg > Decimal("4.3") else "CONDITIONAL",
                "average": str(avg.quantize(Decimal("0.01"), rounding=ROUND_CEILING))})
    for cohort, wording in product((2023, 2024, 2025), ("최소 이수 기준", "졸업 부전공 학점 하한",
                                                      "전공 기초와 별개인 합계", "전체 학점 근거")):
        yield "rules", f"{cohort}학번 경제학 부전공 {wording} 알려 주세요", {"text": "21학점"}
    for year, wording in product((2027, 2028, 2029, 2030), ("수강편람 ECO1103 개설", "ECO2102 강의계획서",
                                                         "ECO3106 분반 개설", "STA1002 강의계획서")):
        yield "unavailable", f"{year}-1 {wording} 공식 자료", {"no_past": True}
    for cohort, wording in product((2025, 2026), ("내 확정 졸업까지 남은 학점", "내 졸업 진단을 개인 기록으로",
                                                 "내 전공 졸업의 부족한 요건을 진단", "내 이수 기록으로 졸업 진단")):
        yield "graduation", f"{cohort}학번 {wording}", {"earned": "3.0", "required": "126"}
    for code, wording in product(("ECO1103", "ECO1104", "ECO2101", "ECO2102", "ECO3104", "STA1002"),
                                 ("공식 교과목 이름", "2026-2 과목 개설과 명칭")):
        yield "course", f"{code} {wording} 알려 주세요", {"code": code}
    for cohort, wording in product((2023, 2024, 2025, 2026), ("전체 취득 학점", "누적 GPA",
                                                           "지금까지 이수한 총 학점", "현재 평점")):
        yield "credit", f"{cohort} 입학자인 내 {wording}을 확인해 줘", {"earned": "3.0", "gpa": "4.0"}


def setup_student(client):
    profile = client.post("/v1/student/profiles", json={
        "admission_year": 2025, "admission_semester": 1, "major_type": "single", "progression_year": 2,
    })
    profile.raise_for_status()
    profile_id = profile.json()["data"]["id"]
    result = client.post(f"/v1/imports?profile_id={profile_id}", headers={"Content-Type": "text/csv"}, content=(
        b"term,course_code,course_name,credits,grade,status\n2025-1,ECO1103,Synthetic,3,A0,completed\n"
    ))
    result.raise_for_status()
    draft = result.json()["data"]
    client.post(f"/v1/imports/{draft['id']}/confirm", json={"records": draft["preview"]["records"]}).raise_for_status()
    return profile_id


def check(data, group, expected):
    result = data.get("result") or {}
    route = data.get("primary_intent")
    citations = data.get("citations") or []
    if group == "credit_goal":
        return route == group and [result.get("status"), result.get("required_average")] == [
            expected["gpa_status"], expected["average"]]
    if group == "rules":
        return route == "rules" and any(expected["text"] in (row.get("fact") or "") for row in citations)
    if group == "unavailable":
        return not citations and data.get("answer_status") in {"AWAITING_OFFICIAL_CATALOGUE", "INSUFFICIENT_EVIDENCE"}
    if group == "graduation":
        audit = result.get("audit") or {}
        rules = (audit.get("assessment") or {}).get("children", [])
        totals = [(Decimal(row["current"]), Decimal(row["target"])) for row in rules if row["id"] == "total"]
        return route == group and totals == [(Decimal(expected["earned"]), Decimal(expected["required"]))]
    if group == "credit":
        exact = result.get("gpa") is not None and result.get("earned") is not None
        return route == group and exact and (Decimal(result["earned"]), Decimal(result["gpa"])) == (
            Decimal(expected["earned"]), Decimal(expected["gpa"]))
    return route == "course" and expected["code"] in json.dumps(result)


def run(folder):
    inputs = list(knowledge_cases())
    assert len(inputs) == len({row[1] for row in inputs}) == 100
    rows = []
    cases = list(counseling_cases())
    assert len(cases) == len({row[1] for row in cases}) == 100
    with (patch.dict("os.environ", {"LLM_MODE": "BASIC", "ENABLE_EXTERNAL_AI_PROCESSING": "false",
                                  "ACADEMIC_EMBEDDING_DIR": "missing-for-basic-lexical-evaluation"}),
          synthetic_student(False) as (client, _)):
        profile = setup_student(client)
        for group, message, expected in cases:
            start = perf_counter()
            response = client.post("/v1/agent/chat", json={"message": message, "profile_id": profile})
            elapsed = round((perf_counter() - start) * 1000, 2)
            data = response.json().get("data") or {}
            provider = data.get("provider") or {}
            rows.append({"group": group, "input": message, "expected": expected, "http": response.status_code,
                         "intent": data.get("primary_intent"), "status": data.get("answer_status"),
                         "tools": data.get("tool_calls"), "citation_sources": [
                             {key: value for key, value in row.items() if key in {"source_code", "evidence_key", "locator"}}
                             for row in data.get("citations", ())
                         ], "right": response.is_success and check(data, group, expected),
                         "external_calls": provider.get("external_calls", 0), "ms": elapsed})
        assert all(row["external_calls"] == 0 for row in rows)
        settings = status(DEV_DIR, DEV_ID)
        with patch.dict("os.environ", {"STUDENT_SUPABASE_URL": settings["API_URL"],
                                      "STUDENT_SUPABASE_PUBLISHABLE_KEY": settings["PUBLISHABLE_KEY"]}):
            rag_report = evaluate(StudentStore(), client.headers["authorization"], verbose=True, cases=inputs)
    summary = {"right": dict(Counter(row["group"] for row in rows if row["right"])),
               "total": dict(Counter(row["group"] for row in rows))}
    for name, data in (("counseling-cases", rows), ("rag-cases", inputs), ("rag-summary", rag_report),
                       ("counseling-summary", summary)):
        (folder / f"{name}.json").write_text(json.dumps(data, ensure_ascii=True, indent=2), encoding="utf-8")
    return summary, rag_report


if __name__ == "__main__":
    print(json.dumps(run(Path(argv[1])), ensure_ascii=True, indent=2))
