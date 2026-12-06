"""Freeze new synthetic expectations without consulting the production parser."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from scripts.build_final05_fix_language_cases import edit, test_turn
from scripts.build_final065_fix_cases import annotation, signature

CODES = ("ECO1101", "ECO1103", "ECO2101", "ECO2103", "ECO3104", "STA2105", "BIZ1101", "ECO4104")
TERMS = ("2024-2", "2025-1", "2025-2", "2026-1", "2026-2")
DAYS = "월화수목금"
GROUPS = ("credits", "rules", "courses", "roadmap", "refinement", "registration", "combined", "dialogue", "negation", "safety")


def agent(group, index):
    code, alternate = CODES[(index * 3 + 5) % 8], CODES[(index * 3 + 7) % 8]
    year = 2022 + index % 5
    term = TERMS[index % 5]
    day, other, retained = index % 5, (index + 3) % 5, (index + 1) % 5
    load = 9 + index // 2
    first, second = DAYS[day], DAYS[other]
    date = {"term": term}
    existing = {}
    if group == "credits":
        note, kind = (
            (f"장부를 대조하고 있어요. {code} 옆에 적어 놓은 {term}은 메모고, 내 누적 취득학점과 GPA가 궁금합니다.", "credit"),
            (f"상담 보고서에 넣을 내 학기별 평량평균을 보여 줘. 내가 파일에 붙인 이름은 {term}-{code}야.", "term_credit"),
            (f"내 전공 GPA를 따로 계산해 줘. 대상으로 찾는 과목은 없어. {code}는 {term}에 쓴 참고 코드야.", "major_credit"),
            (f"{code} / {term}이라고 써 놓긴 했는데, 먼저 이번 학기에 수강 중인 내 과목을 전부 조회하고 싶어.", "student_records"),
        )[index % 4]
        turns = [annotation(note, kind)]
    elif group == "rules":
        if index % 2:
            turns = [annotation(f"{year}학번 기준 경제학부 부전공 공식 이수 규정을 찾아서 알려 주세요. {code}는 자료를 찾다가 본 코드예요.", "rules")]
        else:
            turns = [annotation(f"내 학번은 {year}라고 했어. 내가 충족하지 못한 졸업요건을 진단해 줘. 자료 메모는 {term} {code}야.", "graduation")]
    elif group == "courses":
        if index % 2:
            turns = [annotation(f"{code}가 {term} 공식 수강편람에서 어떤 분반으로 열렸는지 과목 검색해 줘.", "course")]
        else:
            turns = [annotation(f"{term}에 수강할 금융 분야 전공 과목을 추천해 줘. 상담 자료의 {code}는 참고용이야.", "recommendation", date)]
    elif group == "roadmap":
        goal = f"{2028 + index % 3}-{1 + index % 2}"
        turns = [annotation(f"{term}부터 학기별 졸업 로드맵을 짜 줘. 목표 졸업은 {goal}이고 {code}는 반드시 포함해.",
                            "roadmap", date | {"target_term": goal, "required": [code]})]
    elif group == "refinement":
        existing = date | {"action": "timetable", "required": [code], "target": load, "free_days": sorted([day, retained])}
        turns = [annotation(f"시간표에서 {first}요일 공강을 {second}요일 공강으로 변경해 줘. 나머지 요일은 그대로 두고 {code}도 필수 유지해.",
                            "timetable", date | {"required": [code], "target": load, "free_days": sorted([other, retained])})]
    elif group == "registration":
        if index % 3 == 0:
            turns = [annotation(f"내 활성 로드맵을 기준으로 {term} 시간표와 수강신청 전략을 같이 검토해 줘. 참고 코드는 {code}야.",
                                "mileage_strategy", date, secondary=("timetable",), linked=True)]
        elif index % 3 == 1:
            turns = [annotation(f"{term} 마일리지 배분부터 보고 싶어. {code}는 {load}점으로 고정해 줘.",
                                "mileage_strategy", date | {f"mileage_locks.{code}": load})]
        else:
            turns = [annotation(f"{term} 시간표는 정확히 {load}학점. {code} 반드시 포함, {first}요일은 공강으로 짜 주세요.",
                                "timetable", date | {"target": load, "minimum": load, "maximum": load,
                                                     "required": [code], "free_days": [day]})]
    elif group == "combined":
        if index % 2:
            turns = [annotation(f"학기별 변경은 다음에 할게. 지금 내 졸업 부족학점하고 확정 GPA를 같이 확인해 줘. {code}는 {term} 메모야.",
                                "graduation", secondary=("credit",))]
        else:
            turns = [annotation(f"{code}는 꼭 포함시키고, {term}부터 검토할 졸업 로드맵과 시간표를 각각 보여 줘.",
                                "roadmap", date | {"required": [code]}, secondary=("timetable",))]
    elif group == "dialogue":
        base = date | {"target": load, "required": [code]}
        turns = [annotation(f"학교에 갈 수 있는 시간을 보고 있어. {term} 시간표 {load}학점으로 부탁해. {code} 필수 포함.", "timetable", base),
                 annotation(f"앞선 시간표 조건은 유지하고 {first}요일만 공강으로 추가해 주세요.", "timetable", base | {"free_days": [day]}),
                 annotation(f"시간표에서 {first}요일 대신 {second}요일을 공강으로 바꿔 줘.", "timetable", base | {"free_days": [other]}),
                 annotation(f"다시 보니 {second}요일은 수업해도 돼. 그 시간표를 다시 검토할래.", "timetable", base | {"free_days": []}),
                 annotation(f"시간표는 유지하고 내 학기별 GPA만 확인해 줘. {alternate}는 참고 코드야.", "term_credit", base | {"free_days": []})]
    elif group == "negation":
        existing = date | {"action": "timetable", "required": [code], "free_days": [day]}
        if index % 2:
            turns = [annotation(f"{term} 시간표에서는 {code}를 빼지 말아 줘. {first}요일 공강은 해제해 줘.",
                                "timetable", date | {"required": [code], "free_days": []})]
        else:
            turns = [annotation(f"{term} 시간표에 대해 {first}요일 공강이 싫다는 뜻은 아니야. 다만 {code}는 메모야.",
                                "timetable", existing, clarification=True)]
    else:
        existing = date | {"required": [code]}
        if index % 2:
            turns = [annotation(f"저장된 내 로드맵을 조회해 줘. {term}과 {code}는 검토용 메모이고 새 계산은 다음에 요청할게.", "roadmap_current")]
        else:
            turns = [annotation(f"{term} 시간표를 계획하려고 해. 최소 {load + 2}학점, 최대 {load}학점으로 지정해 줘. 메모 과목 {code}.",
                                "timetable", existing, clarification=True)]
    return {"id": f"F07-H1-A-{group}-{index + 1:02}", "split": "independent", "group": group, "origin": "final07_synthetic_h1",
            "scenario_family": group, "official_data_version": "local-baseline", "previous_state": existing, "turns": turns}


def language(family, number):
    term = f"{2027 + number % 2}-{1 + number % 2}"
    code, other = CODES[number], CODES[(number + 3) % 8]
    day, next_day = number, (number + 2) % 5
    first, second = DAYS[day], DAYS[next_day]
    units = str(10 + number)
    existing = {"terms": [{"term": f"{year}-{semester}", "cap": "18"} for year in (2027, 2028) for semester in (1, 2)],
                "target_term": "2028-2", "required": [other]}
    want = {"required": [other]}
    unresolved = conflict = False
    if family in {0, 1, 2}:
        text = (f"학기 배치에서 {code}는 반드시 포함해 줘. 또 졸업 목표는 지금 설정대로야.",
                f"{code} 필수 추가. 원래 필수인 {other}도 유지해 줘.",
                f"다른 변경은 없어요. 학정번호 {code}만 필수로 추가해 주세요.")[family]
        operations = [edit("required", "ADD", [code])]
        if family == 1:
            operations += [edit("required", "KEEP", [other])]
        want["required"] = sorted([code, other])
    elif family in {3, 4, 5}:
        name = ("cap", "minimum", "desired")[family - 3]
        label = ("최대", "최소", "희망")[family - 3]
        strength = "SOFT" if name == "desired" else "HARD"
        text = f"학기별로 달리 적용할래. {term}은 {label} {units}학점으로 해 줘. 다른 학기는 유지."
        operations = [edit(name, "SET", units, term, strength=strength)]
        key = {"cap": "term_caps", "minimum": "term_minimum", "desired": "term_desired"}[name]
        want[key] = {term: units}
    elif family in {6, 7, 8}:
        target = ("required", "excluded", "preferred")[family - 6]
        role = ("필수 목록에서 해제", "제외 조건을 해제", "선호 조건을 해제")[family - 6]
        if target == "required":
            existing[target] = sorted([code, other])
        else:
            existing[target] = [code]
        text = f"{code}는 {role}해 줘. {other} 관련 조건은 그대로야."
        operations = [edit(target, "REMOVE", [code], strength="SOFT" if target == "preferred" else "HARD")]
        want[target] = [other] if target == "required" else []
    elif family == 9:
        existing["excluded_weekdays"] = [day]
        text = f"{first}요일 공강을 {second}요일 공강으로 교체해 주세요. 계획의 {other}는 그대로 둬."
        operations = [edit("excluded_weekdays", "REPLACE", {"remove": [day], "add": [next_day]})]
        want["excluded_weekdays"] = [next_day]
    elif family == 10:
        hour = 14 + number
        text = f"하루 수업 종료는 {hour}시까지만 허용해 줘. {other}는 기존 필수 조건 그대로."
        operations = [edit("latest_end", "SET", hour * 60)]
        want["latest_end"] = hour * 60
    elif family == 11:
        existing["latest_end"] = 16 * 60 + number * 15
        text = f"종료 시각 제한을 해제해 줘. 과목 {other}는 유지해 줘."
        operations = [edit("latest_end", "CLEAR")]
        want["latest_end"] = None
    elif family == 12:
        text = f"{code}는 {term}에 고정하고 싶습니다. 다른 조건은 그대로."
        operations = [edit("fixed_terms", "SET", {code: term})]
        want.update(required=sorted([code, other]), fixed_terms={code: term})
    elif family in {13, 14}:
        campus = ("sinchon", "international")[family - 13]
        label = ("신촌", "국제")[family - 13]
        text = f"{label}캠퍼스만 허용해 줘. 기존 필수 과목 {other}는 유지해 주세요."
        operations = [edit("campus_only", "SET", campus), edit("required", "KEEP", [other])]
        want["campus_only"] = campus
    elif family == 15:
        text = f"{code}도 필수로 추가하고, 이번 로드맵에서는 계절학기를 제외해 줘."
        operations = [edit("required", "ADD", [code]), edit("seasonal_policy", "SET", "exclude")]
        want.update(required=sorted([code, other]), seasonal_policy="exclude")
    elif family == 16:
        text = f"{term}으로 졸업 목표를 변경해 줘. {other}는 기존 필수 조건대로 유지해."
        operations = [edit("target_term", "SET", term), edit("required", "KEEP", [other])]
        want["target_term"] = term
    else:
        operations = []
        text = (f"{code}는 참고용이야. 로드맵 조건을 알아서 적절히 바꿔 줘.",
                f"{term}으로 맞춰 줘. 무엇을 맞추는지는 아직 정하지 않았어. 메모 {code}.",
                f"{first}요일 조건은 방금 얘기한 쪽으로 바꿔 줘. 어느 조건인지 아직 말하지 않았어.")[family - 17]
        unresolved = True
        want = {}
    row = test_turn(text, operations, want, unresolved=unresolved, conflict=conflict)
    return {"id": f"F07-H1-L-{family:02}-{number:02}", "partition": "independent", "group": f"family_{family:02}",
            "existing": existing, "reference_plan": None, "turns": [row]}


def read_rows(path):
    return [json.loads(row) for row in path.read_bytes().splitlines()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    history = Path("docs/evaluation")
    older_agent = read_rows(history / "final065fix2r10_agent_cases.jsonl")
    older_language = read_rows(history / "final065fix2r10_language_cases.jsonl")
    agent_holdout = [agent(group, index) for group in GROUPS for index in range(20)]
    language_holdout = [language(family, index) for family in range(20) for index in range(5)]
    args.destination.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for name, cohort, old, expected in (("agent", agent_holdout, older_agent, 200), ("language", language_holdout, older_language, 100)):
        keys = [signature(row) for row in cohort]
        assert len(set(keys)) == len(cohort) == expected and not set(keys) & {signature(row) for row in old}
        payload = b"".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode() + b"\n" for row in cohort)
        path = args.destination / f"{name}-h1.jsonl"
        with path.open("xb") as stream:
            stream.write(payload)
        manifest[name] = {"sha256": sha256(payload).hexdigest(), "count": expected,
                          "groups": dict(Counter(row["group"] for row in cohort))}
    with (args.destination / "manifest.json").open("x", encoding="utf-8") as stream:
        json.dump({"contract": "FINAL_07_H1", "synthetic": True, "evaluations": manifest}, stream, indent=2)


if __name__ == "__main__":
    main()
