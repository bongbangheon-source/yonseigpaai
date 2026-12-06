"""Describe each original partial case from captured execution evidence."""

import argparse
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

CAUSES = {
    "credit_capacity": ("INFEASIBLE_CONSTRAINTS", "B", "계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음"),
    "unverified_schedule": ("ELIGIBILITY_UNKNOWN", "D", "시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인"),
    "first_year_evidence": ("ELIGIBILITY_UNKNOWN", "D", "신청 순서 생성 성공. 신입생 전용 자격·정원은 분반별 추가 확인 필요"),
    "allocation_evidence": ("ALLOCATION_EVIDENCE_MISSING", "D", "공동 배분을 계산했으나 실제 선발·배정 결과를 확보하지 못함"),
    "goal_term_missing": ("STUDENT_PROFILE_INCOMPLETE", "B", "최초 프로필에 목표 졸업 학기가 없음. 시간표 계산만으로 로드맵 요구를 충족하지 못함"),
    "adapter": ("AGENT_ADAPTER_ERROR", "A", "로드맵 또는 같은 요청의 시간표 출력이 불완전함"),
    "other": ("OTHER", "D", "기존 도구 출력에서 단일 주원인을 확정할 근거 부족"),
}


def explain(row, after, old_hybrid):
    group = row["fixture"][0]
    snapshot = row["basic"]["response"]
    result = snapshot.get("result") or {}
    history = (result.get("totals") or {}).get("confirmed")
    capacity = sum((Decimal(str(term["effective"])) for term in result.get("term_limits", {}).values()), Decimal(0))
    if group == "roadmap" and "credit_cap_below_remaining_credits" in result.get("reasons", []):
        reason = "credit_capacity"
    elif group == "timetable" and result.get("selected_ids") and result.get("warnings"):
        reason = "unverified_schedule"
    elif group == "first_year" and result.get("ordered_registration_actions"):
        reason = "first_year_evidence"
    elif group == "mileage" and result.get("allocations") and result.get("predicted_success_probabilities") is None:
        reason = "allocation_evidence"
    elif group == "combined":
        changed = (after["hybrid"]["response"].get("planning_outcome") or {}).get("missing_inputs", [])
        reason = "goal_term_missing" if "target_graduation_term" in changed else "adapter"
    else:
        reason = "other"
    code, scope, description = CAUSES[reason]
    normalized = after["hybrid"]["response"].get("planning_outcome") or {}
    policy = result.get("policy") or {}
    before_plan = snapshot.get("primary_intent")
    return {"id": row["id"], "group": group, "cause": code, "category": scope, "description": description,
            "request": row["fixture"][3], "expected": {"intent": row["fixture"][1], "tool": row["fixture"][2],
                                                     "rule": row["fixture"][5]},
            "student": next((tool.get("profile") for tool in row["basic"]["tools"] if "profile" in tool), None),
            "published_warnings": result.get("warnings", []), "solver_reasons": result.get("reasons", []),
            "plan_before": result.get("status", result.get("validation_status")),
            "basic_before": before_plan, "hybrid_previous_trace_only": old_hybrid.get("actual"),
            "catalogue_term": (result.get("term") or {}).get("term") if isinstance(result.get("term"), dict)
            else result.get("target_term"),
            "confirmed_credits": history, "effective_capacity": str(capacity) if capacity else None,
            "credits": result.get("credits", result.get("planned_credits")),
            "sections": len(result.get("selected_ids") or (result.get("primary_timetable") or {}).get("selected_ids", [])),
            "allocation": result.get("allocated_mileage"), "entry_type": policy.get("entry"),
            "diagnosis": normalized,
            "regression": {mode: {"status": after[mode]["status"],
                                  "workflow": after[mode]["response"].get("workflow_status"),
                                  "selected": after[mode]["response"].get("primary_intent"),
                                  "result": after[mode]["response"].get("planning_outcome")} for mode in ("basic", "hybrid")}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, required=True)
    parser.add_argument("--previous-hybrid", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    def read(file):
        return json.loads(file.read_text(encoding="utf-8-sig"))

    before, after, previous = read(args.before), read(args.after), read(args.previous_hybrid)
    assert before["contract"] == after["contract"] == previous["definition"]["hash"]
    matched = zip(before["results"], after["results"], previous["rows"], strict=True)
    items = [explain(a,b,h["hybrid"]) for a,b,h in matched if a["basic"]["status"] == "PARTIAL"]
    assert len(items) == len({row["id"] for row in items}) == 75
    with args.output.open("x", encoding="utf-8") as result:
        json.dump({"contract": before["contract"], "causes": Counter(row["cause"] for row in items),
                   "categories": Counter(row["category"] for row in items), "items": items},
                  result, ensure_ascii=False, indent=2)
    print(json.dumps(Counter(row["cause"] for row in items)))
