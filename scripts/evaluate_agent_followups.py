"""Freeze and score distinct synthetic BASIC follow-up sessions."""

import argparse
import json
from collections import Counter
from datetime import date
from hashlib import sha256

from apps.api.academic_chat import Context
from apps.api.agent import parse_intent
from apps.api.agent_intents import analyze_request


def cases():
    days = ("월", "화", "수", "목", "금")
    frames = (
        ("{old}요일 공강을 풀고 {new}요일을 비워 줘", {"free_days": "new"}),
        ("{old}공 말고 {new}공으로 바꿔", {"free_days": "new"}),
        ("신촌 캠퍼스 제한은 취소하고 다른 조건 유지", {"campus": None, "free_days": "old"}),
        ("신촌 제한만 해제", {"campus": None, "free_days": "old"}),
        ("기존보다 3학점만 늘려", {"target": "higher", "free_days": "old"}),
        ("오전 수업은 상관없어", {"morning": False, "free_days": "old"}),
        ("가능하면 {old}요일 공강도", {"free_days": "old"}),
        ("딱 18학점으로 변경, 필수과목은 유지하고 재배분해", {"target": 18, "minimum": 18, "maximum": 18}),
        ("그것만 빼 줘", {"needs": True, "free_days": "old"}),
        ("저장해 주세요", {"confirmation": True, "free_days": "old"}),
    )
    for index, (text, fields) in enumerate(frames):
        for old, day in enumerate(days):
            for credits in (9, 12):
                new = (old + 1) % len(days)
                values = {"old": [old], "new": [new], "higher": credits + 3}
                prior = Context(action="mileage_strategy", term="2026-2", target=credits, required={"ECO1101"},
                                campus="sinchon", free_days={old}, morning=True)
                yield index, text.format(old=day, new=days[new]), prior.model_dump(mode="json"), {
                    field: values.get(value, value) for field, value in fields.items()
                }


def independent_cases():
    frames = (
        ("복학생 수강신청 전략도 보고 싶어. 공강은 유지.", {"registration_entry": "returning"}),
        ("ECO1101은 필수가 아니야.", {"required": []}),
        ("ECO1101 마일리지 고정 취소해 줘.", {"mileage_locks": {}}),
        ("기존에서 3학점 줄여 줘.", {"target": "lower"}),
        ("다른 건 유지한다. 그 과목 말고 다른 분반으로 바꿔 줘.", {"needs": True}),
        ("{day}요일 공강은 그대로 두고 ECO1003도 포함해 줘.", {"required": ["ECO1003", "ECO1101"]}),
        ("전부 그대로 저장해 줘.", {"confirmation": True}),
        ("처음 조건으로 돌아가 줘.", {"needs": True}),
        ("오전 제한은 유지하고 국제캠으로만 짜 줘.", {"morning": True, "campus": "international"}),
        ("가급적 {day}요일을 공강으로. 나머지 배분은 알아서 해 줘.", {}),
    )
    for group, (message, expected) in enumerate(frames):
        for index, day in enumerate("월화수목금"):
            for credits in (12, 15):
                previous = Context(action="mileage_strategy", term="2026-2", target=credits, required={"ECO1101"},
                                   campus="sinchon", free_days={index}, morning=True, mileage_locks={"ECO1101": 7})
                fields = {"free_days": [index],
                          **{key: credits - 3 if value == "lower" else value for key, value in expected.items()}}
                yield group, message.format(day=day), previous.model_dump(mode="json"), fields


def score(*, independent=False):
    records = list(independent_cases() if independent else cases())
    digest = sha256(json.dumps(records, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    stats = Counter()
    for group, message, data, fields in records:
        previous = Context.model_validate(data)
        intents, state = analyze_request(message, parse_intent(message), previous, today=date(2026, 12, 4))
        result = state.model_dump(mode="json") | {"needs": bool(intents.needs), "confirmation": intents.primary == "save"}
        expected = {"required": ["ECO1101"], **fields}
        stats[group] += all(sorted(result[k]) == v if isinstance(v, list) else result[k] == v
                            for k, v in expected.items())
    return {"digest": digest, "cases": len(records), "matches": sum(stats.values()), "groups": dict(stats)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--independent", action="store_true")
    print(json.dumps(score(independent=parser.parse_args().independent)))
