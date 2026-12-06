"""Freeze cross-scope requests for the post-ROUND-003 product audit."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from scripts.build_final05_fix_language_cases import edit, test_turn
from scripts.build_final065_fix_cases import annotation, signature
from scripts.build_final07_holdout import read_rows

CODES = ("ECO1001", "ECO1105", "ECO2103", "ECO3104", "ECO4201", "MAT1011", "STA3126", "BIZ2119")
TERMS = ("2025-1", "2025-2", "2026-1", "2027-2", "2028-1")
DAYS = "월화수목금"


def agent(case, index):
    term = TERMS[(index * 2 + 1) % 5]
    course = CODES[(index * 3 + 2) % 8]
    semester = {"term": term}
    load = 8 + index // 2
    source, destination, spare = index % 5, (index + 2) % 5, (index + 4) % 5
    first, second = DAYS[source], DAYS[destination]
    old = {}
    if case == 0:
        turns = [annotation(f"개설 정보는 다음에 볼게. 현재 수강 중인 내 과목 목록을 먼저 조회해 줘. {term}과 {course}는 참고용이야.",
                            "student_records")]
    elif case == 1:
        year = 2023 + index % 4
        note = (
            f"{course}는 수업 메모에 있던 과목이야.",
            f"{course}를 찾는 요청은 나중에 따로 보낼게.",
            f"{course}는 참고로 적어 뒀고 지금은 이수요건이 궁금해.",
        )[index // len(CODES)]
        turns = [annotation(f"{year}학번 경제학부 부전공의 공식 이수요건을 알려 줘. {note}", "rules")]
    elif case == 2:
        turns = [annotation(f"공식 수강편람에 {course}가 {term}에 열렸는지 실제 과목 검색해 주세요.", "course")]
    elif case == 3:
        goal = f"{2029 + index % 3}-{1 + index % 2}"
        turns = [annotation(f"목표 졸업 학기 {goal}. {course}는 반드시 포함하고 시작 학기는 {term}부터인 졸업 로드맵을 만들어 주세요.",
                            "roadmap", semester | {"target_term": goal, "required": [course]})]
    elif case == 4:
        old = semester | {"action": "timetable", "target": load, "required": [course], "free_days": sorted([source, spare])}
        turns = [annotation(f"시간표 변경 부탁해요. {first}요일 대신 {second}요일을 공강으로 지정해 주세요."
                            f" {course} 조건과 나머지 요일은 그대로.", "timetable",
                            semester | {"target": load, "required": [course], "free_days": sorted([destination, spare])})]
    elif case == 5:
        turns = [annotation(f"{term}에서 마일리지 배분을 준비하고 있어. {course}에 쓸 점수만 {load}점으로 고정할래.",
                            "mileage_strategy", semester | {f"mileage_locks.{course}": load})]
    elif case == 6:
        turns = [annotation(f"내 졸업 진단과 누적 GPA를 함께 보고 싶습니다. 자료를 정리하던 메모는 {term}의 {course}입니다.",
                            "graduation", secondary=("credit",))]
    elif case == 7:
        baseline = semester | {"target": load, "required": [course]}
        turns = [annotation(f"{term} 시간표는 {load}학점 정도 부탁해. {course} 필수야.", "timetable", baseline),
                 annotation(f"시간표에서 {first}요일 공강도 추가해 주세요. 학점과 필수 과목은 유지.", "timetable", baseline | {"free_days": [source]}),
                 annotation(f"{first}요일 대신 {second}요일을 공강으로 바꾼 시간표가 필요해.", "timetable", baseline | {"free_days": [destination]}),
                 annotation(f"정정. {second}요일엔 수업해도 돼. 시간표는 나머지 조건 그대로.", "timetable", baseline | {"free_days": []}),
                 annotation("내 학기별 GPA만 확인할래. 앞에서 잡은 시간표 조건은 유지해 줘.", "term_credit", baseline | {"free_days": []})]
    elif case == 8:
        old = semester | {"action": "timetable", "required": [course], "target": load}
        turns = [annotation(f"저장한 내 학기별 로드맵을 보여 주세요. 다시 계산하는 건 다음에 할게. {term} {course}는 참고로 써 둔 거야.",
                            "roadmap_current")]
    else:
        old = semester | {"action": "timetable", "required": [course]}
        turns = [annotation(f"{term} 시간표에 최대 {load}학점과 최소 {load + 1}학점을 동시에 적용해 줘. {course}는 기존 조건이야.",
                            "timetable", old, clarification=True)]
    return {"id": f"F07-H3-A-{case:02}-{index + 1:02}", "split": "independent", "group": f"family_{case:02}",
            "origin": "final07_synthetic_h3", "scenario_family": f"family_{case:02}",
            "official_data_version": "local-baseline", "previous_state": old, "turns": turns}


def language(case, index):
    code, old = CODES[index], CODES[(index + 4) % 8]
    term = "2029-1" if index % 2 else "2028-2"
    a, b = index, (index + 1) % 5
    first, second = DAYS[a], DAYS[b]
    amount = str(9 + index)
    baseline = {"target_term": "2029-2", "required": [old], "terms": [
        {"term": value, "cap": "18"} for value in ("2028-1", "2028-2", "2029-1", "2029-2")]}
    result = {"required": [old]}
    keep = edit("required", "KEEP", [old])
    unresolved = case >= 17
    if case == 0:
        text = f"다른 수정은 없어요. {code}를 필수로 추가해 주세요. 목표 학기는 기존 설정대로예요."
        operations = [edit("required", "ADD", [code])]
        result["required"] = sorted([code, old])
    elif case == 1:
        text = f"{old}는 필수로 유지해 주고 {code}를 필수 목록에 추가해 주세요."
        operations = [keep, edit("required", "ADD", [code])]
        result["required"] = sorted([code, old])
    elif case in {2, 3, 4}:
        key, title, field = (("cap", "최대", "term_caps"), ("minimum", "최소", "term_minimum"), ("desired", "희망", "term_desired"))[case - 2]
        text = f"학기별로 따로 설정할게. {term}만 {title} {amount}학점으로 설정해 주세요. 그 외 조건은 기존대로 유지할래요."
        operations = [edit(key, "SET", amount, term, strength="SOFT" if case == 4 else "HARD")]
        result[field] = {term: amount}
    elif case in {5, 6, 7}:
        field, label = (("excluded", "제외 조건"), ("required", "필수 목록"), ("preferred", "선호 조건"))[case - 5]
        baseline[field] = sorted([code, old]) if case == 6 else [code]
        text = f"{code}의 {label}을 해제해 주세요. 기존 필수 과목 {old}는 유지해 줘."
        operations = [edit(field, "REMOVE", [code], strength="SOFT" if case == 7 else "HARD"), keep]
        result[field] = [old] if case == 6 else []
    elif case == 8:
        baseline["excluded_weekdays"] = [a]
        text = f"{first}요일 대신 {second}요일을 공강으로 지정해 줘. {old}는 필수로 유지해 주세요."
        operations = [edit("excluded_weekdays", "REPLACE", {"remove": [a], "add": [b]}), keep]
        result["excluded_weekdays"] = [b]
    elif case == 9:
        baseline["excluded_weekdays"] = [a]
        text = f"{first}요일 공강 설정을 해제해 줘. {old} 필수 조건만 유지해 주세요."
        operations = [edit("excluded_weekdays", "REMOVE", [a]), keep]
        result["excluded_weekdays"] = []
    elif case == 10:
        hour = 13 + index
        text = f"종료 시각은 {hour}시까지만 허용해 주세요. {old}는 필수로 둬."
        operations = [edit("latest_end", "SET", hour * 60), keep]
        result["latest_end"] = hour * 60
    elif case == 11:
        baseline["latest_end"] = 1050 + 15 * index
        text = f"수업 종료 시각 제한은 해제. {old}는 필수로 유지."
        operations = [edit("latest_end", "CLEAR"), keep]
        result["latest_end"] = None
    elif case == 12:
        text = f"과목 {code}를 {term}에 고정해 주세요. 다른 조건은 유지해 줘."
        operations = [edit("fixed_terms", "SET", {code: term})]
        result.update(required=sorted([code, old]), fixed_terms={code: term})
    elif case in {13, 14}:
        label, value = (("신촌", "sinchon"), ("국제", "international"))[case - 13]
        text = f"{old}는 필수로 유지해 주고 {label}캠퍼스만 제한으로 적용해 주세요."
        operations = [keep, edit("campus_only", "SET", value)]
        result["campus_only"] = value
    elif case == 15:
        text = f"{code}는 필수로 지정해 줘. 계절학기는 빼 줘."
        operations = [edit("required", "ADD", [code]), edit("seasonal_policy", "SET", "exclude")]
        result.update(required=sorted([code, old]), seasonal_policy="exclude")
    elif case == 16:
        text = f"{old}의 필수 조건을 유지해 줘. 목표 졸업 학기는 {term}으로 변경해 주세요."
        operations = [keep, edit("target_term", "SET", term)]
        result["target_term"] = term
    else:
        text = (f"{code} 근처에 적은 조건을 바꿔 줘. 과목의 변경 내용은 아직 정하지 않았어.",
                f"기존 계획의 각 과목 배치를 항목별로 유지하려는데, 거기에 어떤 배치가 있는지 모르겠어. 참고 {code}.",
                f"{second}요일 쪽의 그 조건을 수정해 줘. 어느 조건인지 아직 정하지 않았어.")[case - 17]
        operations, result = [], {}
    return {"id": f"F07-H3-L-{case:02}-{index:02}", "partition": "independent", "group": f"family_{case:02}",
            "existing": baseline, "reference_plan": None, "turns": [test_turn(text, operations, result, unresolved=unresolved)]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    destination = args.directory / "holdout-h3"
    destination.mkdir(parents=True, exist_ok=True)
    cohorts = {"agent": [agent(case, n) for case in range(10) for n in range(20)],
               "language": [language(case, n) for case in range(20) for n in range(5)]}
    manifest = {}
    for group, rows in cohorts.items():
        baseline = read_rows(Path(f"docs/evaluation/final065fix2r10_{group}_cases.jsonl"))
        for version in (1, 2):
            baseline.extend(read_rows(args.directory / f"holdout-h{version}" / f"{group}-h{version}.jsonl"))
        keys = {signature(row) for row in rows}
        assert len(keys) == len(rows) and keys.isdisjoint(signature(row) for row in baseline)
        payload = b"".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode() + b"\n" for row in rows)
        with (destination / f"{group}-h3.jsonl").open("xb") as stream:
            stream.write(payload)
        manifest[group] = {"sha256": sha256(payload).hexdigest(), "count": len(rows), "groups": dict(Counter(row["group"] for row in rows))}
    with (destination / "manifest.json").open("x", encoding="utf-8") as stream:
        json.dump({"contract": "FINAL_07_H3", "synthetic": True, "evaluations": manifest}, stream, indent=2)


if __name__ == "__main__":
    main()
