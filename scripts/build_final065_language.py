"""Freeze 300 additional planning condition and conversation cases."""

import json
from pathlib import Path

from scripts.build_final05_fix_language_cases import (
    BASE,
    CODES,
    DAYS,
    TOPIC_KEYS,
    TOPICS,
    edit,
    test_turn,
)

INPUT = Path("docs/evaluation/final05_fix_language_cases.jsonl")
OUTPUT = Path("docs/evaluation/final065_language_cases.jsonl")


def added(index):
    variant, branch = divmod(index, 15)
    slot = (variant + branch) % len(CODES)
    code, keep = CODES[slot], CODES[(slot + 3 + variant // 10) % len(CODES)]
    day = (variant + branch) % 6
    next_day = (day + 1 + variant // 6) % 6
    target = "2027-1" if variant % 2 == 0 else "2027-2"
    units = str(10 + variant % 8)
    topic, topic_key = (
        TOPICS[variant % len(TOPICS)],
        TOPIC_KEYS[variant % len(TOPIC_KEYS)],
    )
    split = "new_development" if index < 200 else "new_independent"
    held = split == "new_independent"
    initial = BASE | {
        "preferred": [keep],
        "preferred_terms": {keep: "2027-1" if variant < 10 else "2027-2"},
    }
    family = (
        "course",
        "term_limit",
        "desired",
        "term_minimum",
        "days",
        "negative",
        "negative",
        "negative",
        "negative",
        "topics",
        "fixed_term",
        "campus",
        "hours",
        "references",
        "dialogue",
    )[branch]
    final = {"preferred": [keep], "preferred_terms": initial["preferred_terms"]}
    if branch == 0:
        text = (
            f"학정코드 {code} 빠지지 않게 필수로 넣어줘"
            if held
            else f"시간표 얘긴 나중에. {code}는 꼭 넣어요."
        )
        turns = [
            test_turn(
                text, [edit("required", "ADD", [code])], final | {"required": [code]}
            )
        ]
    elif branch == 1:
        text = (
            f"막학기인 {target}, {units}학점 이하여야 해요"
            if held
            else f"일단 {target} 최대 {units}학점으로 정해"
        )
        turns = [
            test_turn(
                text,
                [edit("cap", "SET", units, target)],
                final | {"term_caps": {target: units}},
            )
        ]
    elif branch == 2:
        text = (
            f"강제 아님. {target}에 {units}학점 정도면 좋겠다"
            if held
            else f"{target} {units}학점 정도 선호해요"
        )
        turns = [
            test_turn(
                text,
                [edit("desired", "SET", units, target, "SOFT")],
                final | {"term_desired": {target: units}},
            )
        ]
    elif branch == 3:
        text = (
            f"{target}에는 {units}학점 이상은 필요해요"
            if held
            else f"{target} 최소 {units}학점 유지"
        )
        turns = [
            test_turn(
                text,
                [edit("minimum", "SET", units, target)],
                final | {"term_minimum": {target: units}},
            )
        ]
    elif branch == 4:
        text = (
            f"꼭 부탁인데 {DAYS[day]}욜 공강 가능하면 해 줘"
            if held
            else f"{DAYS[day]}요일 공강은 꼭 필요합니다"
        )
        turns = [
            test_turn(
                text,
                [edit("excluded_weekdays", "ADD", [day])],
                final | {"excluded_weekdays": [day]},
            )
        ]
    elif branch == 5:
        initial["excluded"] = [code]
        text = (
            f"그 학정번호 {code}, 제외를 계속할 필요는 없어요"
            if held
            else f"정정할게. {code} 제외하지 마"
        )
        turns = [
            test_turn(
                text,
                [edit("excluded", "REMOVE", [code])],
                final | {"excluded": [], "required": []},
            )
        ]
    elif branch == 6:
        initial["excluded_weekdays"] = [day]
        text = (
            f"{DAYS[day]}요일 공강이 아니어도 괜찮아"
            if held
            else f"{DAYS[day]}요일 공강은 아예 필요 없어"
        )
        turns = [
            test_turn(
                text,
                [edit("excluded_weekdays", "REMOVE", [day])],
                final | {"excluded_weekdays": []},
            )
        ]
    elif branch == 7:
        initial["seasonal_policy"] = "allow"
        text = (
            f"{target} 전까지 계절학기에는 등록하지 말아 줘"
            if held
            else f"{target}까지 계절학기 듣지 말자"
        )
        turns = [
            test_turn(
                text,
                [edit("seasonal_policy", "SET", "exclude")],
                final | {"seasonal_policy": "exclude"},
            )
        ]
    elif branch == 8:
        initial["seasonal_policy"] = "allow"
        text = (
            f"{target} 전에 계절학기를 듣는 게 필수는 아니잖아"
            if held
            else f"{target} 계획은 계절학기 안 들어도 돼"
        )
        turns = [test_turn(text, [], final | {"seasonal_policy": "allow"})]
    elif branch == 9:
        initial["interests"] = [topic_key]
        text = (
            f"이제 {topic} 분야 선호 조건을 지워 주시겠어요"
            if held
            else f"{topic} 분야는 이제 선호하지 않아"
        )
        turns = [
            test_turn(
                text,
                [edit("interests", "REMOVE", [topic_key], strength="SOFT")],
                final | {"interests": []},
            )
        ]
    elif branch == 10:
        text = (
            f"시간 계획 수정. {code}는 {target}로 고정해요"
            if held
            else f"{code} {target}에 고정"
        )
        turns = [
            test_turn(
                text,
                [edit("fixed_terms", "SET", [code], target)],
                final | {"fixed_terms": {code: target}, "required": [code]},
            )
        ]
    elif branch == 11:
        campus = "신촌" if index % 2 else "국제"
        value = "sinchon" if index % 2 else "international"
        text = (
            f"이동은 하지 않을 거라 {campus}캠퍼스만요"
            if held
            else f"{target} 계획은 {campus}캠퍼스만으로 제한"
        )
        turns = [
            test_turn(
                text,
                [edit("campus_only", "SET", value)],
                final | {"campus_only": value},
            )
        ]
    elif branch == 12:
        hour = 11 + index % 3
        text = (
            f"{hour}시 이전 수업은 잡지 않게 해 주세요"
            if held
            else f"{target} 계획은 {hour}시 이후 수업"
        )
        turns = [
            test_turn(
                text,
                [edit("earliest_start", "SET", hour * 60)],
                final | {"earliest_start": hour * 60},
            )
        ]
    elif branch == 13:
        text = (
            f"{code} 빼면 어떻게 되는지만 확인. 확정은 다음에."
            if held
            else f"'{code} 빼줘'라는 문구 뜻 알려줘."
        )
        turns = [test_turn(text, [], final | {"excluded": []}, unresolved=True)]
    else:
        text = (
            f"출석 때문에 {DAYS[day]}요일은 공강이 꼭 필요해요"
            if held
            else f"{DAYS[day]}요일 공강"
        )
        swap = (
            f"{DAYS[day]}요일 공강 대신 {DAYS[next_day]}요일을 공강으로 할게요"
            if held
            else f"{DAYS[day]}요일 공강을 {DAYS[next_day]}요일 공강으로 바꿔줘"
        )
        turns = [
            test_turn(
                text,
                [edit("excluded_weekdays", "ADD", [day])],
                final | {"excluded_weekdays": [day]},
            ),
            test_turn(
                swap,
                [
                    edit(
                        "excluded_weekdays",
                        "REPLACE",
                        {"remove": [day], "add": [next_day]},
                    )
                ],
                final | {"excluded_weekdays": [next_day]},
            ),
        ]
    prefixes = (
        "일단 다른 조건은 그대로. ",
        "졸업 계획에서 이 조건 하나만. ",
        "지금 개인 조건 수정할게. ",
        "기존 계획에서 한 가지만 물어볼게요. ",
        "이번에 반영할 조건은 이거야. ",
    )
    if held:
        prefixes = (
            "지금 진로 계획 바뀌었는데요. ",
            "이전 조건은 우선 보존해 주세요. ",
            "검토할 사항 하나 있어. ",
            "지금 저장된 항목으로 시작할게. ",
            "다른 건 지금처럼 가죠. ",
        )
    turns[0]["text"] = prefixes[variant % len(prefixes)] + turns[0]["text"]
    return {
        "id": f"F065-L-{index + 1:03}",
        "partition": split,
        "group": family,
        "origin": "new_synthetic",
        "existing": initial,
        "reference_plan": None,
        "turns": turns,
    }


def main():
    old = [
        case | {"partition": "regression", "origin": "frozen_final05"}
        for case in map(json.loads, INPUT.read_bytes().splitlines())
    ]
    new = [added(i) for i in range(300)]
    assert len(old) == 300 and len({case["id"] for case in old + new}) == 600
    OUTPUT.write_bytes(
        b"".join(
            json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            + b"\n"
            for row in old + new
        )
    )


if __name__ == "__main__":
    main()
