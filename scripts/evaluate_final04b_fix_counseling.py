"""Run complex BASIC workflows on authenticated, synthetic local accounts."""

import json
import os
from collections import Counter
from pathlib import Path
from sys import argv
from unittest.mock import patch

from scripts.evaluate_final01_fix import synthetic_student
from scripts.evaluate_final04b_counseling import setup_student


def cases():
    codes = ("ECO1104", "ECO2101", "ECO2102", "ECO1101", "ECO3104", "ECO3106",
             "ECO3110", "ECO1003", "STA1002", "STA2105")
    for code, day in zip(codes, ("월", "화", "수", "목", "금") * 2, strict=True):
        yield "roadmap", f"2026-2부터 목표 졸업 2027-1까지 로드맵을 만들고 {code} 포함해서 채플과 교양 영역도 고려해 줘"
        yield "timetable", f"2026-2 {code} 포함해서 {day}요일 공강, 최대 15학점 시간표 만들어 줘"
        yield "combined", f"2026-2부터 2027-1 졸업 로드맵과 이번 학기 시간표도 생성해 줘. {code} 포함, {day}요일 공강"
        yield "strategy", f"2026-2 재학생 마일리지 수강신청 전략. {code} 필수, {day}요일 공강으로 최대 15학점"
        yield "missing", f"2029-1 이번 시간표에 {code} 포함하고 {day}요일 공강. 공식 분반 확인해서 생성해 줘"


def passed(case, data):
    tools = set(data.get("tool_calls", ()))
    tools.update(name for part in data.get("components", ()) for name in part.get("tool_calls", ()))
    tasks = {row["id"]: row["status"] for row in (data.get("trace") or {}).get("tasks", ())}
    audited = tasks.get("graduation") in {"VERIFIED_ANSWER", "PARTIAL_ANSWER"}
    status = data.get("answer_status")
    result = data.get("result") or {}
    constraints = data.get("conditions") or data.get("context") or {}
    if case == "roadmap":
        return audited and "generate_roadmap" in tools and "target_feasibility" in result
    if case == "timetable":
        return "generate_timetable" in tools and "status" in result and status != "AWAITING_OFFICIAL_CATALOGUE"
    if case == "combined":
        return audited and {"generate_roadmap", "generate_timetable"} <= tools and "condition_scope" in data
    if case == "strategy":
        return "generate_mileage_strategy" in tools and status != "AWAITING_OFFICIAL_CATALOGUE"
    return status == "AWAITING_OFFICIAL_CATALOGUE" and not (result.get("sections") or constraints.get("selected_ids"))


def run(folder):
    rows = []
    with (patch.dict(os.environ, {"LLM_MODE": "BASIC", "ENABLE_EXTERNAL_AI_PROCESSING": "false",
                                 "ACADEMIC_EMBEDDING_DIR": "missing-for-basic-lexical-evaluation"}),
          synthetic_student(False) as (client, _)):
        profile = setup_student(client)
        registration = client.put(f"/v1/student/profiles/{profile}/registration-facts",
                                  json={"term": "2026-2", "academic_status": "enrolled"})
        registration.raise_for_status()
        for kind, message in cases():
            answer = client.post("/v1/agent/chat", json={"profile_id": profile, "message": message})
            data = answer.json().get("data") or {}
            provider = data.get("provider") or {}
            calls = provider.get("external_calls", 0)
            assert calls == 0
            row = {"kind": kind, "message": message, "http": answer.status_code, "intent": data.get("primary_intent"),
                   "answer_status": data.get("answer_status"), "tools": data.get("tool_calls", []),
                   "result_status": (data.get("result") or {}).get("status"),
                   "tasks": [{"id": task["id"], "status": task["status"]}
                             for task in (data.get("trace") or {}).get("tasks", ())],
                   "components": [part.get("tool_calls", []) for part in data.get("components", ())],
                   "external_calls": calls, "passed": answer.is_success and passed(kind, data)}
            rows.append(row)
            print(kind, row["intent"], row["passed"], flush=True)
    summary = {"count": len(rows), "passed": sum(row["passed"] for row in rows),
               "groups": Counter(row["kind"] for row in rows if row["passed"]), "external_calls": 0}
    (folder / "counseling-results.json").write_text(json.dumps({"summary": summary, "cases": rows}, ensure_ascii=True,
                                                             indent=2), encoding="utf-8")


if __name__ == "__main__":
    run(Path(argv[1]))
