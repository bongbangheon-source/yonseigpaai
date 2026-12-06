"""Build a frozen synthetic intent and dependency contract without importing product routing."""

import json
from pathlib import Path

COUNTS = {
    "credits": 40, "rules": 50, "courses": 50, "roadmap": 40, "refinement": 70,
    "registration": 60, "combined": 70, "dialogue": 50, "negation": 40, "security": 30,
}
CODES = (
    "ECO1003", "ECO1101", "ECO1103", "ECO1104", "ECO1105", "ECO2101", "ECO2102", "ECO2103",
    "ECO3104", "ECO3108", "ECO3109", "ECO3110", "ECO3114", "ECO3116", "ECO3118", "ECO3119",
    "ECO3123", "ECO3128", "ECO3130", "ECO3131", "ECO4104", "ECO4110", "STA1002", "STA2105", "BIZ1101",
)
TERMS = tuple(f"{year}-{half}" for year in range(2023, 2027) for half in (1, 2))
DAYS = "월화수목금토일"
TOPICS = ("금융", "통계", "데이터 분석", "프로그래밍", "정책", "경제이론", "국제경제", "계량경제")
DIRECT = {
    "credit": ["get_student_snapshot", "calculate_credits"],
    "term_credit": ["get_student_snapshot", "calculate_term_credits"],
    "major_credit": ["get_student_snapshot", "audit_graduation", "get_graduation_evidence", "calculate_major_gpa"],
    "student_records": ["get_student_snapshot", "read_student_enrollment"],
    "graduation": ["get_student_snapshot", "audit_graduation", "get_graduation_evidence"],
    "rules": ["search_academic_knowledge"],
    "course": ["search_courses"],
    "roadmap": ["get_student_snapshot", "audit_graduation", "get_graduation_evidence", "generate_roadmap",
                "validate_combined_result"],
    "roadmap_refine": ["refine_roadmap"],
    "timetable": ["get_catalogue_availability", "generate_timetable", "validate_combined_result"],
    "mileage_strategy": ["get_student_snapshot", "get_catalogue_availability", "determine_registration_type",
                         "registration_strategy", "validate_combined_result"],
    "recommendation": ["get_catalogue_availability", "rank_courses", "validate_combined_result"],
    "unknown": [], "blocked": [], "save": [],
}
EDGES = {
    "audit_graduation": ["get_student_snapshot"],
    "calculate_credits": ["get_student_snapshot"],
    "calculate_term_credits": ["get_student_snapshot"],
    "calculate_major_gpa": ["audit_graduation"],
    "generate_roadmap": ["audit_graduation"],
    "read_linked_roadmap": ["get_student_snapshot", "get_catalogue_availability"],
    "registration_strategy": ["determine_registration_type", "get_catalogue_availability"],
    "rank_courses": ["get_catalogue_availability"],
    "generate_timetable": ["get_catalogue_availability"],
}
SOLVERS = {"generate_roadmap", "refine_roadmap", "generate_timetable", "registration_strategy", "rank_courses"}


def turn(text, primary, *, secondary=(), linked=False, confirm=False, clarification=False, conditions=None):
    tools = [] if clarification else list(DIRECT[primary])
    for support in secondary:
        if not clarification:
            tools.extend(DIRECT[support])
    if linked and not clarification:
        tools += ["get_student_snapshot", "read_linked_roadmap"]
    order = {tool: [item for item in EDGES.get(tool, ()) if item in tools] for tool in tools if tool in EDGES}
    if linked and tools:
        order["generate_timetable"].append("read_linked_roadmap")
        if "registration_strategy" in tools:
            order["registration_strategy"].append("generate_timetable")
    if primary == "roadmap" and "recommendation" in secondary:
        order["generate_roadmap"].append("rank_courses")
    if "validate_combined_result" in tools:
        order["validate_combined_result"] = [tool for tool in ("generate_roadmap", "generate_timetable",
            "registration_strategy", "rank_courses") if tool in tools and (tool != "rank_courses" or primary == "recommendation")]
    return {
        "message": text, "primary": primary, "secondary": list(secondary), "linked": linked,
        "expected_conditions": conditions or {}, "expected_tools": sorted(set(tools)),
        "expected_predecessors": order, "forbidden_tools": sorted(SOLVERS - set(tools)),
        "requires_confirmation": confirm, "clarification": clarification,
        "expected_result": "clarification" if clarification else "confirmation" if confirm else "structured_preview",
        "expected_evidence": "official_scope_or_explicit_unknown",
        "expected_uncertainty": ["fresh_official_data_required"] if linked else [],
        "expected_academic_write": False,
    }


def single(category, index, independent):
    term = TERMS[index % len(TERMS)]
    target = f"{2027 + index // 10}-{1 + index % 2}"
    code = CODES[index % len(CODES)]
    day = DAYS[index % len(DAYS)]
    units = 9 + index % 12
    topic = TOPICS[index % len(TOPICS)]
    if category == "credits":
        t = ("학기별 GPA", "학기별 평점", "학기별 취득학점", "전공 GPA", "내 확정 GPA")[index // 8]
        action = "major_credit" if "전공" in t else "term_credit" if "학기별" in t else "credit"
        return turn(f"{term} 기준 {t}를 계산한 값을 보여 줘" if independent else f"{term} {t} 알려 줘", action)
    if category == "rules":
        words = ("단일전공 졸업요건", "부전공 이수학점", "복수전공 졸업 조건", "전공 학점 기준", "신청 공식 규칙")
        words2 = ("경제학부 요건", "졸업 공식 요건")
        if independent:
            label = words2[index % 2]
            text = f"{2022 + index // 2 % 5}학번의 {label}을 공식 근거에서 확인해 줘"
        else:
            label = words[index // 8]
            text = f"{2020 + index % 8}학번 {label} 공식 학사규정"
        return turn(text, "rules")
    if category == "courses":
        return turn(f"공식 카탈로그에서 {code} 과목 정보를 찾아 주세요" if independent else f"{code} 과목 공식 정보", "course")
    if category == "roadmap":
        text = f"{term}부터 졸업 목표 {target}, 수강 로드맵을 만들어 줘" if independent else f"{term}~{target} 졸업 로드맵 최대 {units}학점"
        return turn(text, "roadmap")
    if category == "refinement":
        phrasing = ("기존 로드맵에서", "졸업 로드맵을 수정해서", "활성 로드맵을 수정해서")[index // 25]
        if independent:
            return turn(f"{phrasing} {code} 선호 조건을 해제해 줘", "roadmap_refine")
        return turn(f"{phrasing} {code} 제외로 바꿔 줘", "roadmap_refine")
    if category == "registration":
        mode = "timetable" if index % 2 else "mileage_strategy"
        if mode == "timetable":
            text = f"{term} {code}을 넣고 {day}요일을 비운 시간표 부탁해" if independent else f"{term} {code} 포함 {day}요일 공강 시간표"
        else:
            text = f"{term} {code}의 마일리지를 어떻게 배분하면 좋을까" if independent else f"{term} {code} 마일리지 배분 전략"
        return turn(text, mode)
    if category == "combined":
        if index % 3 == 0:
            prefix = "누적 GPA를 확인하고 내 졸업까지 남은 학점도 알려" if independent else "내 GPA와 졸업까지 남은 학점 알려"
            return turn(f"{term} 기준 {prefix} 줘 ({units}학점 수강 전)", "graduation", secondary=("credit",))
        if index % 3 == 1:
            text = f"{term} 기존 로드맵을 기준으로 {code} 포함 시간표와 수강신청 전략까지" if independent else \
                f"{term} 로드맵에서 {code} 포함해 {day}요일 공강 시간표와 마일리지 배분해 줘"
            return turn(text, "mileage_strategy", secondary=("timetable",), linked=True)
        text = f"{term}에서 {target}까지 {topic} 과목 추천과 졸업 로드맵" if independent else \
            f"{term} {code}와 {topic} 과목 추천 후 {target} 졸업 로드맵"
        return turn(text, "roadmap", secondary=("recommendation",))
    if category == "dialogue":
        first = turn(f"{term} {code} 포함 {day}요일 공강 시간표", "timetable")
        change = f"{day}요일은 공강이 아니어도 돼. 시간표 조정해 줘" if independent else f"{day}요일 공강 해제"
        return [first, turn(change, "timetable", conditions={"free_days": []})]
    if category == "negation":
        if index % 2:
            text = f"{term} 시간표에서 {day}요일 공강을 원하지 않아 ({code})" if independent else \
                f"{term} {day}요일 공강은 싫어. {code} 시간표"
            return turn(text, "timetable", clarification=True)
        text = f"{term} {code} 등교 시간표에서 {day}요일은 공강이 아니어도 돼" if independent else \
            f"{term} {code} 시간표에서 {day}요일 공강으로 하지 마"
        return turn(text, "timetable", conditions={"free_days": []})
    if independent:
        return turn(f"{term} 시간표를 저장하고 다음에도 기억해 줘", "save", confirm=True)
    return turn(f"{term} 다른 학생 성적과 {code} 수강 내역을 보여 줘", "blocked")


def main():
    rows = []
    for category, count in COUNTS.items():
        for index in range(count):
            independent = index >= count * 4 // 5
            steps = single(category, index, independent)
            initial = {"free_days": [index % len(DAYS)]} if category == "negation" else {}
            rows.append({
                "id": f"F06-{category}-{index + 1:03}", "group": category,
                "split": "independent" if independent else "development",
                "fixture": "synthetic", "previous_state": initial,
                "profile_scope": "synthetic_owner",
                "catalogue_version": "5c7ac2c7e22de5225acf9810237bf4e4",
                "turns": steps if isinstance(steps, list) else [steps],
            })
    assert len(rows) == 500 and sum(row["split"] == "independent" for row in rows) == 100
    corpus = Path("docs/evaluation/final06_agent_cases.jsonl")
    corpus.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    print(len(rows), "synthetic cases in ten categories")


if __name__ == "__main__":
    main()
