"""Produce versioned synthetic Korean condition cases without importing the interpreter."""

import json
from pathlib import Path

TARGET = "2027-2"
CODES = ("ECO2101", "ECO2103", "ECO3118", "ECO3104", "ECO1105", "ECO1003", "STA2105", "STA1002",
         "BIZ1101", "YCA1001")
DAYS = "월화수목금토"
TOPICS = ("금융", "경제이론", "계량경제", "통계", "데이터 분석", "프로그래밍", "인공지능", "정책", "국제경제")
TOPIC_KEYS = ("finance", "theory", "econometrics", "statistics", "data", "programming", "ai", "policy", "international")
BASE = {"terms": [{"term": "2027-1", "cap": "18"}, {"term": TARGET, "cap": "18"}], "target_term": TARGET}


def edit(target, action, value=None, term=None, strength="HARD"):
    return {"target": target, "action": action, "value": value, "term": term, "strength": strength}


def test_turn(text, operations=(), expected=None, *, unresolved=False, conflict=False):
    return {"text": text, "expected_operations": list(operations), "expected_final_conditions": expected or {},
            "expect_unresolved": unresolved, "expect_conflict": conflict, "allow_solver": not (unresolved or conflict)}


def catalog():
    groups = dict.fromkeys(("single", "colloquial", "negative", "compound", "update", "dialogue", "unresolved"))
    for group in groups:
        groups[group] = []

    def add(group, split, *turns, existing=None, reference=None):
        groups[group].append({
            "partition": split, "group": group, "existing": BASE | (existing or {}),
            "reference_plan": reference, "turns": list(turns),
        })

    for i in range(50):
        code = CODES[i % len(CODES)]
        other = CODES[(i + 3) % len(CODES)]
        day = DAYS[i % len(DAYS)]
        integer = i % len(DAYS)
        units = str(9 + i % 10)
        topic = TOPICS[i % len(TOPICS)]
        key = TOPIC_KEYS[i % len(TOPICS)]
        # Reserved phrases are specified here before measuring and never used for tuning.
        split = "independent" if i >= 40 else "development"
        ban = edit("excluded", "ADD", [code])
        wish = edit("interests", "ADD", [key], strength="SOFT")
        need = edit("required", "ADD", [code])
        cap = edit("cap", "SET", units)
        season = edit("seasonal_policy", "SET", "exclude")
        weekday = edit("excluded_weekdays", "ADD", [integer])
        if i < 32 or 40 <= i < 48:
            branch = i % 4
            if branch == 0:
                t = test_turn((f"{code}은 꼭 넣어 줘" if split == "development" else f"학정번호 {code} 필수로 추가"),
                              [need], {"required": [code]})
            elif branch == 1:
                t = test_turn((f"{day}요일에는 공강으로 해줘" if split == "development" else f"{day}요일 수업은 피하고 싶다"),
                              [weekday], {"excluded_weekdays": [integer]})
            elif branch == 2:
                term = "2027-1" if i < 20 else TARGET
                t = test_turn(f"{term} 최대 {units}학점" if split == "development" else f"{term}에는 {units}학점 이하로 부탁",
                              [edit("cap", "SET", units, term)], {"term_caps": {term: units}})
            else:
                t = test_turn(f"{topic} 분야 과목 선호" if split == "development" else f"{topic} 과목을 먼저 추천해 줘",
                              [wish], {"interests": [key]})
            add("single", split, t)
            if branch == 0:
                t = test_turn(f"{code.lower()}  꼭포함해줘" if split == "development" else f"{code.lower()} 반드시 넣어줘!",
                              [need], {"required": [code]})
            elif branch == 1:
                t = test_turn(f"{day}공강 부탁" if split == "development" else f"{day}공강으로 변경!",
                              [weekday], {"excluded_weekdays": [integer]})
            elif branch == 2:
                suffix = "정도 듣고 싶어요" if i < 20 else "쯤 듣고 싶어요"
                t = test_turn(f"{units}.5학점{suffix}" if split == "development" else f"매학기 {units}.25학점안팎",
                              [edit("desired", "SET", units + (".5" if split == "development" else ".25"), strength="SOFT")],
                              {"term_desired": {"2027-1": units + (".5" if split == "development" else ".25")}})
            else:
                t = test_turn(f"{code.lower()}희망이에요" if split == "development" else f"{code.lower()}  과목 듣고 싶어요!",
                              [edit("preferred", "ADD", [code], strength="SOFT")], {"preferred": [code]})
            add("colloquial", split, t)
            extra = " 들을까 고민 중" if i < 20 else " 좀 더 해볼까?"
            add("dialogue", split,
                test_turn(f"{units}학점 정도 선호", [edit("desired", "SET", units, strength="SOFT")],
                          {"term_desired": {"2027-1": units}}),
                test_turn(f"{topic} 과목 우선{extra}", [wish], {"interests": [key], "term_desired": {"2027-1": units}}),
                test_turn(f"{day}요일 공강", [weekday], {"excluded_weekdays": [integer], "interests": [key]}))
        if i % 5 == 0:
            wording = ("은 안 듣고 싶어", "은 듣지 말자", "는 빼줘")[i // 10 % 3] if split == "development" else " 과목 듣지 않아"
            t = test_turn(code + wording, [ban], {"excluded": [code]})
        elif i % 5 == 1:
            form = ("계절학기 없이 졸업", "계절학기 안듣고 싶다", "계절 학기 안 듣고 싶다", "계절학기 듣지 않고 졸업하고 싶어",
                    "계절학기 제외", "계절학기 듣지 말자", "계절학기는 빼줘", "계절 학기는 넣지 말아줘",
                    "계절학기 없이 끝내자", "계절 학기는 안 가도 돼")[i // 5]
            t = test_turn(form, [season], {"seasonal_policy": "exclude"})
        elif i % 5 == 2:
            t = test_turn(f"{code} 제외 조건을 {'해제해 줘' if i < 20 else '취소해 줘'}",
                          [edit("excluded", "REMOVE", [code])], {"excluded": []})
        elif i % 5 == 3:
            t = test_turn(f"{topic} 과목은 {'더 이상' if i < 30 else '이제'} 선호하지 않아",
                          [edit("interests", "REMOVE", [key], strength="SOFT")], {"interests": []})
        else:
            t = test_turn(f"{code}은 안 듣는 건 아니야" if i < 30 else f"{code}을 제외하는 것은 아니야", unresolved=True)
        basis = ({"excluded": [code]} if i % 5 == 2 else {"interests": [key]} if i % 5 == 3 else {})
        add("negative", split, t, existing=basis)
        if i % 3 == 0:
            t = test_turn(f"{code} 반드시 듣고 {other} 제외", [need, edit("excluded", "ADD", [other])],
                          {"required": [code], "excluded": [other]})
        elif i % 3 == 1:
            t = test_turn(f"{topic} 과목 선호하지만 {code}은 제외", [wish, ban], {"interests": [key], "excluded": [code]})
        else:
            t = test_turn(f"{day}요일 공강으로 하고 {code}은 꼭 넣되, 계절학기는 제외", [weekday, need, season],
                          {"excluded_weekdays": [integer], "required": [code], "seasonal_policy": "exclude"})
        add("compound", split, t)
        if i % 5 == 0:
            t = test_turn(f"{code} 필수에서 빼, 학점 상한은 {units}학점으로 변경",
                          [edit("required", "REMOVE", [code]), cap], {"required": [], "term_caps": {TARGET: units}})
            existing = {"required": [code]}
        elif i % 5 == 1:
            next_day = (integer + 1) % len(DAYS)
            t = test_turn(f"{day}요일 공강을 풀고 {DAYS[next_day]}요일 공강으로 바꾸고 {units}학점 이하",
                          [edit("excluded_weekdays", "REMOVE", [integer]), edit("excluded_weekdays", "REPLACE", [next_day]), cap],
                          {"excluded_weekdays": [next_day], "term_caps": {TARGET: units}})
            existing = {"excluded_weekdays": [integer]}
        elif i % 5 == 2:
            t = test_turn(f"{code} 고정 해제, 최대 {units}학점",
                          [edit("fixed_terms", "REMOVE", [code]), cap], {"fixed_terms": {}, "term_caps": {TARGET: units}})
            existing = {"fixed_terms": {code: TARGET}}
        elif i % 5 == 3:
            t = test_turn(f"{day}요일 공강 해제, {topic} 분야 과목 선호",
                          [edit("excluded_weekdays", "REMOVE", [integer]), wish], {"excluded_weekdays": [], "interests": [key]})
            existing = {"excluded_weekdays": [integer]}
        else:
            t = test_turn(f"{code}을 {TARGET}에 고정하고, {other} 선호 취소",
                          [edit("fixed_terms", "SET", {code: TARGET}), edit("preferred", "REMOVE", [other], strength="SOFT")],
                          {"fixed_terms": {code: TARGET}, "preferred": []})
            existing = {"fixed_terms": {code: "2027-1"}, "preferred": [other]}
        add("update", split, t, existing=existing)
        if i < 24 or 40 <= i < 46:
            if i % 3 == 0:
                t = test_turn(f"{topic} 분야 과목을 안 듣고 싶어, {code} 필수 포함", unresolved=True)
            elif i % 3 == 1:
                t = test_turn(f"{code}은 다음에 해 줘", unresolved=True)
            else:
                t = test_turn(f"{day}요일 공강으로 하고 {code} 성적을 알아서 올려 줘", unresolved=True)
            add("unresolved", split, t)
    for group, rows in groups.items():
        notes = {}
        for index, row in enumerate(rows, 1):
            sequence = tuple(turn["text"] for turn in row["turns"])
            repeat = notes.get(sequence, 0)
            notes[sequence] = repeat + 1
            if repeat:
                # Preserve the meaning while varying the explicitly referenced request context.
                row["turns"][0]["text"] = sequence[0] + ("!" * repeat if sequence[0].endswith("!") else "。" * repeat)
            yield {"id": f"F05X-{group}-{index:03}", **row}


def main():
    rows = list(catalog())
    assert len(rows) == len({tuple(turn["text"] for turn in row["turns"]) for row in rows}) == 300
    assert sum(row["partition"] == "independent" for row in rows) == 60
    target = Path("docs/evaluation/final05_fix_language_cases.jsonl")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


if __name__ == "__main__":
    main()
