"""Build the replacement synthetic independent language partition before its first run."""

import json
from pathlib import Path

from scripts.build_final065_fix_cases import (
    BASE,
    CODES,
    DAYS,
    edit,
    signature,
    test_turn,
    write,
)


def case(index):
    variant, family = divmod(index, 10)
    day = variant % 5
    preserved_day = (day + 2 + variant // 5) % 5
    code = CODES[(variant + family) % len(CODES)]
    other = CODES[(variant * 3 + family + 2 + variant // len(CODES)) % len(CODES)]
    term = "2027-1" if variant % 2 else "2027-2"
    units = str(8 + variant)
    state = BASE | {"required": [other]}
    final = {"required": [other]}

    if family == 0:
        state["excluded_weekdays"] = [day, preserved_day]
        phrase = f"{DAYS[day]}요일에도 수업이 들어와도 돼요. {DAYS[preserved_day]}요일 공강은 유지해 주세요."
        operations = [edit("excluded_weekdays", "REMOVE", [day]), edit("excluded_weekdays", "KEEP", [preserved_day])]
        final["excluded_weekdays"] = [preserved_day]
    elif family == 1:
        state["preferred"] = [code]
        phrase = f"{code}를 선호 목록에 넣어 뒀었어요. 이번에는 필수 과목에 포함해 줘."
        operations = [edit("required", "ADD", [code])]
        final["required"] = sorted([code, other])
    elif family == 2:
        phrase = f"{term}엔 {units}.5학점 이하로 해 줘. {code} 필수는 별도로 추가."
        operations = [edit("cap", "SET", units+".5", term), edit("required", "ADD", [code])]
        final.update(term_caps={term:units+".5"}, required=sorted([code,other]))
    elif family == 3:
        state["earliest_start"] = 540 + 15 * variant
        phrase = f"기존에 설정한 오전 시작 시간 제한을 풀어 주세요. {code}는 반드시 포함."
        operations = [edit("earliest_start", "CLEAR"), edit("required","ADD",[code])]
        final.update(earliest_start=None,required=sorted([code,other]))
    elif family == 4:
        phrase = f"{code}는 {term}에 고정하고 기존 필수 과목은 그대로 두세요."
        operations = [edit("fixed_terms", "SET", {code:term})]
        final.update(fixed_terms={code:term},required=sorted([code,other]))
    elif family == 5:
        state["excluded"] = [code,other]
        state["required"] = []
        phrase = f"선택지를 다시 열게. {code}만 제외에서 해제해 주세요."
        operations = [edit("excluded", "REMOVE", [code])]
        final = {"required": [], "excluded": [other]}
    elif family == 6:
        state["seasonal_policy"] = "allow"
        phrase = f"{term}부터 다음 정규 학기까지는 계절학기 신청하지 않게 해 주세요."
        operations = []
        final = {}
    elif family == 7:
        hour = 13 + variant % 6
        phrase = f"{term} 계획에서 모든 수업은 늦어도 {hour}시까지만. {code}는 꼭 넣어 줘."
        operations = [edit("latest_end", "SET", hour*60), edit("required","ADD",[code])]
        final.update(latest_end=hour*60,required=sorted([code,other]))
    elif family == 8:
        state["interests"] = ["finance","policy"]
        phrase = f"{other}는 현행 필수로 유지해 줘. 금융 분야 선호만 취소해 줘."
        operations = [edit("required","KEEP",[other]),edit("interests","REMOVE",["finance"],strength="SOFT")]
        final["interests"] = ["policy"]
    else:
        phrase = f"{code} 빼야 한다면 졸업 시기가 어떻게 달라져요? {term}에 제출하는 계획은 그대로 두세요."
        operations = []
        final = {}

    unresolved = family in (6,9)
    if family != 3:
        state["earliest_start"] = 480 + 15 * variant
        if not unresolved:
            final["earliest_start"] = state["earliest_start"]
    return {"id":f"F065FIX-L2-{index+1:03}", "partition":"independent","group":f"condition2-{family:02}",
            "origin":"replacement_synthetic","existing":state,"reference_plan":None,
            "turns":[test_turn(phrase,operations,final,unresolved=unresolved)]}


def main():
    initial=Path("docs/evaluation/final065fix_language_cases.jsonl")
    first=[json.loads(row) for row in initial.read_bytes().splitlines()]
    fresh=[case(index) for index in range(100)]
    assert len({signature(row) for row in fresh}) == len(fresh)
    assert not {signature(row) for row in first} & {signature(row) for row in fresh}
    shared=[row for row in first if row["partition"]!="independent"]
    assert len(shared)==500
    write("final065fix_language_release", shared+fresh)
    write("final065fix_language_release_independent", fresh)


if __name__=="__main__":
    main()
