"""Freeze a new evaluation cohort after retiring H1 to regression."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from scripts.build_final05_fix_language_cases import edit, test_turn
from scripts.build_final065_fix_cases import annotation, signature
from scripts.build_final07_holdout import read_rows

CODES = ("ECO1002", "ECO1104", "ECO2102", "ECO3118", "ECO3131", "STA1002", "MAT1002", "BIZ3108")
TERMS = ("2024-1", "2025-2", "2026-2", "2027-1", "2028-2")
DAYS = "월화수목금"


def make_agent(group, number):
    term = TERMS[(number + 2) % 5]
    course = CODES[(number + 1) % 8]
    hours = 9 + number // 2
    a, b, retained = number % 5, (number + 2) % 5, (number + 4) % 5
    source, destination = DAYS[a], DAYS[b]
    term_fields = {"term": term}
    old = {}
    if group == "read_records":
        forms = (
            (f"{term}은 참고용이고 {course}도 예시로 적었어요. 이번 학기에 실제로 수강 중인 내 과목을 조회해 줘.", "student_records"),
            (f"내가 신청한 {term} 학기 과목 목록을 확인해 줘. 일반 과목 검색은 다음에 할게요. 참고 번호 {course}.", "student_records"),
            (f"지금까지 이수한 내 과목 목록을 보고 싶어. 다음 학기는 상담 뒤에 정할게. 메모 {term} {course}.", "student_records"),
            (f"{course}는 따로 보고 있어요. 내 취득학점과 누적 GPA만 계산해 주세요. {term}은 기록 정리 중입니다.", "credit"),
        )
        turns = [annotation(*forms[number % 4])]
    elif group == "academic":
        year = 2021 + number % 6
        forms = (
            (f"경제학부 부전공을 검토 중입니다. {year}학번의 공식 이수 기준을 확인해 주세요. 참고 과목 {course}.", "rules"),
            (f"내 졸업 진단 먼저 해 줘. {year}학번으로 아직 충족 못 한 요건이 있는지 확인하고 싶어. {term} {course}는 참고 메모야.", "graduation"),
            (f"{course}는 성적을 별도로 검토할게요. 내 전공 GPA만 알려 주세요. {term} 자료도 정리 중입니다.", "major_credit"),
            (f"내 성적을 학기별 GPA로 보여 주세요. 표의 파일명은 {term}-{course}인데 과목 검색은 다음에 할게요.", "term_credit"),
        )
        turns = [annotation(*forms[number % 4])]
    elif group == "catalogue":
        if number % 2:
            turns = [annotation(f"분반 자료가 있는지 볼게요. 공식 수강편람에서 {course}의 {term} 개설과목을 검색해 줘.", "course")]
        else:
            turns = [annotation(f"금융 쪽으로 진로를 생각하고 있어요. {term} 전공 과목 추천 부탁해요. {course}는 참고용 메모예요.",
                                "recommendation", term_fields)]
    elif group == "plan":
        goal = f"{2029 + number % 2}-{1 + number % 2}"
        turns = [annotation(f"졸업 목표 학기를 {goal}로 두고, {term}부터 쓸 졸업 로드맵을 만들어 주세요. 반드시 포함할 과목은 {course}입니다.",
                            "roadmap", term_fields | {"target_term": goal, "required": [course]})]
    elif group == "read_plan":
        old = term_fields | {"action": "timetable", "required": [course], "target": hours}
        turns = [annotation(f"기존 내 졸업 로드맵을 열어 주세요. 다음에 다시 계산할게요. {term}이나 {course}는 참고용으로 적은 거예요.", "roadmap_current")]
    elif group == "registration":
        if number % 2:
            turns = [annotation(f"{course}에 {hours}점 고정이 필요합니다. {term} 마일리지를 배분해 주세요.",
                                "mileage_strategy", term_fields | {f"mileage_locks.{course}": hours})]
        else:
            turns = [annotation(f"{term} 수강신청 전략과 시간표를 활성 로드맵에 맞춰 검토해 주세요. 메모 과목은 {course}입니다.",
                                "mileage_strategy", term_fields, secondary=("timetable",), linked=True)]
    elif group == "combination":
        if number % 2:
            turns = [annotation(f"내 확정 GPA를 보여 주고, 졸업하려면 얼마나 남았는지도 함께 진단해 줘. {term}의 {course}는 개인 메모야.",
                                "graduation", secondary=("credit",))]
        else:
            turns = [annotation(f"{term} 졸업 로드맵과 분반 시간표를 둘 다 만들어 줘. 필수 지정 과목은 {course}야.",
                                "roadmap", term_fields | {"required": [course]}, secondary=("timetable",))]
    elif group == "turns":
        base = term_fields | {"target": hours, "required": [course]}
        turns = [annotation(f"{course}는 필수로 넣고, {term} 수강 시간표를 {hours}학점으로 구성해 주세요.", "timetable", base),
                 annotation(f"수강 조건에 {source}요일 공강을 추가하고 시간표를 다시 확인해 줘.", "timetable", base | {"free_days": [a]}),
                 annotation(f"시간표는 {source}요일 말고 {destination}요일을 공강으로 지정해 줘.", "timetable", base | {"free_days": [b]}),
                 annotation(f"{destination}요일 공강 제한은 해제해 줘. 나머지 시간표 조건 유지.", "timetable", base | {"free_days": []}),
                 annotation("시간표 편집은 그만하고 내 학기별 평점을 보여 줘.", "term_credit", base | {"free_days": []})]
    elif group == "constraints":
        old = term_fields | {"action": "timetable", "free_days": sorted([a, retained]), "required": [course], "target": hours}
        turns = [annotation(f"{source}요일 대신 {destination}요일을 공강으로 바꿔 주세요. 시간표의 다른 요일은 그대로 유지해요.",
                            "timetable", term_fields | {"free_days": sorted([b, retained]), "required": [course], "target": hours})]
    else:
        old = term_fields | {"action": "timetable", "required": [course]}
        if number % 2:
            turns = [annotation(f"시간표 {term} 최대 {hours}학점에 최소 {hours + 3}학점으로 계획해 주세요. {course} 지정 조건 그대로예요.",
                                "timetable", old, clarification=True)]
        else:
            turns = [annotation(f"{term}에 만들 시간표는 {source}요일 공강을 싫어한다는 뜻은 아니야. {course}는 메모.",
                                "timetable", old, clarification=True)]
    return {"id": f"F07-H2-A-{group}-{number + 1:02}", "split": "independent", "group": group,
            "origin": "final07_synthetic_h2", "scenario_family": group, "official_data_version": "local-baseline",
            "previous_state": old, "turns": turns}


def make_language(group, number):
    code, retained = CODES[(number + 2) % 8], CODES[(number + 5) % 8]
    term = "2028-1" if number % 2 else "2027-2"
    day, other = number, (number + 3) % 5
    first, second = DAYS[day], DAYS[other]
    units = str(11 + number)
    existing = {"target_term": "2028-2", "required": [retained], "terms": [
        {"term": v, "cap": "18"} for v in ("2027-1", "2027-2", "2028-1", "2028-2")]}
    want = {"required": [retained]}
    keep = edit("required", "KEEP", [retained])
    unresolved = group >= 17
    if group == 0:
        text = f"졸업 목표는 현재 설정대로. 다른 변경은 없어. {code}는 반드시 포함해 주세요."
        operations = [edit("required", "ADD", [code])]
        want["required"] = sorted([code, retained])
    elif group == 1:
        text = f"현재 필수 과목 {retained}는 유지하고, {code}도 필수 포함으로 지정해 주세요."
        operations = [keep, edit("required", "ADD", [code])]
        want["required"] = sorted([code, retained])
    elif group in {2, 3, 4}:
        field, label, key = (("cap", "최대", "term_caps"), ("minimum", "최소", "term_minimum"),
                            ("desired", "희망", "term_desired"))[group - 2]
        text = f"다른 학기는 그대로 둬. {term}에는 {label} {units}학점으로 설정해 줘."
        operations = [edit(field, "SET", units, term, strength="SOFT" if group == 4 else "HARD")]
        want[key] = {term: units}
    elif group == 5:
        existing["excluded"] = [code]
        text = f"{code}는 다시 들어도 돼. {retained}는 필수로 유지해 줘."
        operations = [edit("excluded", "REMOVE", [code]), keep]
        want["excluded"] = []
    elif group in {6, 7}:
        field, label = (("required", "필수 조건"), ("preferred", "선호 조건"))[group - 6]
        existing[field] = sorted([code, retained])
        text = f"{code}의 {label}을 해제해 주세요. 그 외 조건은 기존대로 유지할래요."
        operations = [edit(field, "REMOVE", [code], strength="SOFT" if group == 7 else "HARD")]
        want[field] = [retained]
    elif group == 8:
        existing["excluded_weekdays"] = [day]
        text = f"{first}요일 말고 {second}요일을 공강으로 변경해 주세요. {retained} 필수 조건은 유지."
        operations = [edit("excluded_weekdays", "REPLACE", {"remove": [day], "add": [other]}), keep]
        want["excluded_weekdays"] = [other]
    elif group == 9:
        existing["excluded_weekdays"] = [day]
        text = f"{first}요일 공강은 해제하고 {retained}는 필수로 둬 주세요."
        operations = [edit("excluded_weekdays", "REMOVE", [day]), keep]
        want["excluded_weekdays"] = []
    elif group == 10:
        minutes = 60 * (15 + number)
        text = f"{15 + number}시까지 수업이 끝나게 해 주세요. {retained}는 지금처럼 필수로 유지해 줘."
        operations = [edit("latest_end", "SET", minutes), keep]
        want["latest_end"] = minutes
    elif group == 11:
        existing.update(earliest_start=540, latest_end=1050 + 15 * number)
        text = f"수업의 종료 시각 제한만 해제해 줘. {retained}는 기존 필수 상태로 유지."
        operations = [edit("latest_end", "CLEAR"), keep]
        want.update(latest_end=None, earliest_start=540)
    elif group == 12:
        text = f"다른 과목 배치는 유지. {term}에 수강할 과목 중 {code}를 고정해 줘."
        operations = [edit("fixed_terms", "SET", {code: term})]
        want.update(required=sorted([code, retained]), fixed_terms={code: term})
    elif group in {13, 14}:
        label, campus = (("국제", "international"), ("신촌", "sinchon"))[group - 13]
        text = f"{retained}는 필수로 유지해 주고 {label}캠퍼스만 허용해 주세요."
        operations = [keep, edit("campus_only", "SET", campus)]
        want["campus_only"] = campus
    elif group == 15:
        text = f"계절학기를 제외해 주세요. {code} 필수 추가도 반영해 줘."
        operations = [edit("seasonal_policy", "SET", "exclude"), edit("required", "ADD", [code])]
        want.update(required=sorted([code, retained]), seasonal_policy="exclude")
    elif group == 16:
        text = f"졸업 목표 학기를 {term}으로 변경해 주세요. {retained}는 계속 필수로 유지해 줘."
        operations = [edit("target_term", "SET", term), keep]
        want["target_term"] = term
    else:
        text = (f"{code}는 내가 찾아본 과목이야. 계획을 몇 군데 바꿔 줘.",
                f"{term} 조건 중 그때 얘기한 걸 변경해 줘. {code}와 관련 있는 것 같긴 해.",
                f"{first}요일에 대해서는 다른 쪽으로 선택해 줘. 조건 이름은 아직 못 정했어.")[group - 17]
        operations = []
        want = {}
    return {"id": f"F07-H2-L-{group:02}-{number:02}", "partition": "independent", "group": f"family_{group:02}",
            "existing": existing, "reference_plan": None, "turns": [test_turn(text, operations, want, unresolved=unresolved)]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first_holdout", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    groups = ("read_records", "academic", "catalogue", "plan", "read_plan", "registration", "combination", "turns", "constraints", "clarification")
    cohorts = {"agent": [make_agent(group, index) for group in groups for index in range(20)],
               "language": [make_language(group, index) for group in range(20) for index in range(5)]}
    args.destination.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for label, cases in cohorts.items():
        compared = read_rows(args.first_holdout / f"{label}-h1.jsonl") + read_rows(Path(f"docs/evaluation/final065fix2r10_{label}_cases.jsonl"))
        signature_set = {signature(row) for row in cases}
        assert len(signature_set) == len(cases) and signature_set.isdisjoint(signature(row) for row in compared)
        payload = b"".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode() + b"\n" for row in cases)
        with (args.destination / f"{label}-h2.jsonl").open("xb") as stream:
            stream.write(payload)
        manifest[label] = {"sha256": sha256(payload).hexdigest(), "count": len(cases), "groups": dict(Counter(row["group"] for row in cases))}
    with (args.destination / "manifest.json").open("x", encoding="utf-8") as stream:
        json.dump({"contract": "FINAL_07_H2", "synthetic": True, "evaluations": manifest}, stream, indent=2)


if __name__ == "__main__":
    main()
