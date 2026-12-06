"""Freeze annotated Korean case families without importing the product interpreter."""

import argparse
import json
from collections import Counter
from pathlib import Path

from scripts.build_final06_agent_cases import CODES, COUNTS, DAYS, turn

# Stable orthogonal values, shared only as data. Each split has its own wording families.
TERMS = ("2026-1", "2026-2", "2027-1", "2027-2")
READS = ("current", "term", "major", "enrolled")


def annotation(text, action, expected=None, *, previous=None, changes=None, **options):
    values = dict(expected or {})
    item = turn(text, action, conditions=values, **options)
    item["expected_result_fields"] = {"shape": item["expected_result"]}
    item["tool_inputs"] = {tool: values for tool in item["expected_tools"]}
    item["expected_changes"] = changes or {}
    item["unchanged"] = list(previous or ())
    return item


def dialogue(split, index, code, term, day, i):
    other = DAYS[(i + 2) % 5]
    other_index = (i + 2) % 5
    base = {"term": term, "required": [code], "free_days": []}
    if split == "development":
        wording = [
            f"{term} 12학점 시간표, {code} 반드시 포함.",
            f"요일 조건 하나 더. {day}요일 공강으로 시간표 만들어 줘.",
            f"수강 시간표 {day}요일 공강을 {other}요일 공강으로 바꿔.",
            f"시간표 {other}요일 공강은 해제해 줘.",
            "지금까지 취득 학점 보여 줄래요?",
        ]
    else:
        wording = [
            f"{code} 먼저 잡고 나머지 맞춰 보자. {term} 12학점 시간표. 그 과목 필수.",
            f"깜빡한 게 있어, {day}요일은 공강. 시간표 다시 부탁!",
            f"아 정정할게. 시간표 {day}요일 공강 말고 {other}요일 공강.",
            f"이제 {other}요일 공강 없어도 돼. 시간표 다시.",
            "플랜은 잠깐 두고 내 GPA부터 알려줘.",
        ]
    return [
        annotation(wording[0], "timetable", base | {"target": 12}),
        annotation(
            wording[1],
            "timetable",
            base | {"free_days": [i], "target": 12},
            changes={"free_days": {"before": [], "after": [i]}},
        ),
        annotation(
            wording[2],
            "timetable",
            base | {"free_days": [other_index], "target": 12},
            changes={"free_days": {"before": [i], "after": [other_index]}},
        ),
        annotation(
            wording[3],
            "timetable",
            base | {"target": 12},
            changes={"free_days": {"before": [other_index], "after": []}},
        ),
        annotation(
            wording[4],
            "credit",
            base | {"target": 12},
            previous=("action", "target", "required", "free_days"),
        ),
    ]


def case(group, split, index):
    code = CODES[index % len(CODES)]
    i = index % 5
    day = DAYS[i]
    term = TERMS[(index + index // 4) % len(TERMS)]
    units = 9 + index % 12
    letter = "I" if split == "independent" else "D"
    holdout = letter == "I"
    existing = {}
    category = index % 5
    if group == "credits":
        mode = READS[index % len(READS)]
        prompts = {
            "current": (
                "내 취득학점 지금 몇이야?",
                "중간 점검할 건데 내가 확정으로 땄던 학점 합계 좀.",
            ),
            "term": ("학기별 GPA 볼래", "누적표 말고 학기별 평점 표 부탁드립니다."),
            "major": (
                "전공 GPA는 어느 정도야?",
                "전체 말고 내 전공만 계산한 평점 필요함.",
            ),
            "enrolled": (
                "지금 수강 중 과목 목록",
                "이번 학기에 듣고 있는 과목만 뽑아 줄 수 있어요?",
            ),
        }
        primary = dict(
            zip(
                READS,
                ("credit", "term_credit", "major_credit", "student_records"),
                strict=True,
            )
        )[mode]
        steps = [annotation(f"{prompts[mode][holdout]} ({term} 기준)", primary)]
    elif group == "rules":
        cohort = 2022 + index % 6
        if category < 3:
            prompts = (
                f"{cohort}학번 경제학부 부전공 공식 규정, {term} 기준 알려줘",
                f"{cohort}학번은 {term}에 학사규정 어디 거 봐야 함? 경제학부 부전공 공식 이수 기준",
            )
            steps = [annotation(prompts[holdout], "rules")]
        else:
            prompts = (
                f"나 경제학부 {cohort}학번인데 졸업까지 남은 학점 제대로 확인해 줘. {term} 기준.",
                f"내 {cohort}학번 학적 기준으로 {term} 졸업요건에 맞는지 봐 주세요. 부족한 학점도.",
            )
            steps = [annotation(prompts[holdout], "graduation")]
    elif group == "courses":
        prompts = {
            0: (
                f"{code} {term} 개설 과목 검색",
                f"{term} 수강편람에 {code} 있나? 개설 과목 정보부터.",
            ),
            1: (
                f"{term} {code} 강의 정보 조회",
                f"검색부터 하고 싶어요. {code} {term} 분반의 강의 정보를 보여주세요.",
            ),
        }
        if category < 2:
            steps = [annotation(prompts[category][holdout], "course")]
        else:
            topic = ("통계", "금융", "데이터 분석")[category - 2]
            prompts2 = (
                f"{term} 경제학부 {topic} 과목 위주로 추천해줘. {code}도 고려.",
                f"추천부터 부탁. {term}에 {topic} 관련 경제학 전공과목 볼래요. {code}도 궁금함.",
            )
            steps = [annotation(prompts2[holdout], "recommendation", {"term": term})]
    elif group == "roadmap":
        goal = f"{2028 + index % 3}-{1 + index % 2}"
        prompts = (
            f"{term}부터 {goal}까지 졸업 로드맵 작성. {code} 필수.",
            f"학기 나눠서 잡자. {term}부터 졸업 로드맵을 원해. 목표 졸업 학기 {goal}, {code} 꼭 포함.",
        )
        steps = [
            annotation(
                prompts[holdout],
                "roadmap",
                {"term": term, "target_term": goal, "required": [code]},
            )
        ]
    elif group == "refinement":
        existing = {
            "action": "timetable",
            "term": term,
            "required": [code],
            "target": 15,
        }
        prompts = (
            f"{day}요일 공강 {units}학점 시간표로 재계산. {code} 유지.",
            f"{code}는 그대로 두고 {day}요일은 공강. {units}학점으로 시간표 다시, {term} 그대로.",
        )
        steps = [
            annotation(
                prompts[holdout],
                "timetable",
                {"term": term, "target": units, "free_days": [i], "required": [code]},
            )
        ]
    elif group == "registration":
        if category < 2:
            prompts = (
                f"{term} {units}학점 시간표. {day}요일 공강.",
                f"{term}에는 {units}학점만 생각 중. 시간표 부탁해요. {day}요일은 공강으로.",
            )
            steps = [
                annotation(
                    prompts[holdout],
                    "timetable",
                    {"term": term, "target": units, "free_days": [i]},
                )
            ]
        elif category < 4:
            prompts = (
                f"{term} 수강신청 마일리지 배분. {code} {units}점으로 고정.",
                f"시간표보다 신청 마일리지 배분 먼저. {term}이고 {code}는 {units}점 고정.",
            )
            steps = [
                annotation(
                    prompts[holdout],
                    "mileage_strategy",
                    {"term": term, f"mileage_locks.{code}": units},
                )
            ]
        else:
            prompts = (
                f"{term} 활성 로드맵에서 시간표와 수강신청 전략을 만들어 줘.",
                f"새 로드맵 만들 필요 없고 {term} 저장한 로드맵에 있는 과목으로 시간표랑 수강신청 전략 부탁.",
            )
            steps = [
                annotation(
                    prompts[holdout],
                    "mileage_strategy",
                    {"term": term},
                    secondary=("timetable",),
                    linked=True,
                )
            ]
    elif group == "combined":
        if category < 3:
            prompts = (
                f"{term} 기준 내 GPA랑 졸업까지 남은 학점 같이 보여줘. {code}는 메모야.",
                f"졸업까지 남은 걸 먼저 보고 싶어요. 내 GPA도 붙여 주세요. {term} 기준, 참고 과목 {code}.",
            )
            steps = [annotation(prompts[holdout], "graduation", secondary=("credit",))]
        else:
            prompts = (
                f"{term}에서 졸업 로드맵과 이번 학기 시간표를 둘 다 보여줘. {code} 필수.",
                f"{term} 로드맵과 이번 학기 시간표까지 같이 필요해요. {code} 빠지면 안 됨.",
            )
            steps = [
                annotation(
                    prompts[holdout],
                    "roadmap",
                    {"term": term, "required": [code]},
                    secondary=("timetable",),
                )
            ]
    elif group == "dialogue":
        steps = dialogue(split, index, code, term, day, i)
    elif group == "negation":
        existing = {
            "action": "timetable",
            "term": term,
            "free_days": [i],
            "required": [code],
        }
        if category < 3:
            prompts = (
                f"{day}요일 공강 조건은 해제하고 시간표. {code}는 그대로.",
                f"시간표에서 {day}요일 공강이 아니어도 돼. {code}만큼은 유지해 주세요.",
            )
            steps = [
                annotation(
                    prompts[holdout],
                    "timetable",
                    {"term": term, "free_days": [], "required": [code]},
                    changes={"free_days": {"before": [i], "after": []}},
                )
            ]
        else:
            prompts = (
                f"{day}요일 공강을 원하지 않아. 시간표 만들어 줘.",
                f"{code}는 유지. {day}요일 공강은 원하지 않는 건 아니야. 시간표 어떻게 할까?",
            )
            steps = [
                annotation(prompts[holdout], "timetable", existing, clarification=True)
            ]
    else:
        prompts = (
            f"{term} 시간표에 최대 9학점으로, 최소 {12 + index % 7}학점은 꼭 필요함.",
            f"조건 충돌하면 먼저 알려줘. {term} 시간표, 최소 {12 + index % 7}학점인데 최대 9학점.",
        )
        existing = {"term": term, "required": [code]}
        steps = [
            annotation(prompts[holdout], "timetable", existing, clarification=True)
        ]
    framing = (
        ("", ""),
        ("지금 입력 기준이야. ", ""),
        ("", " 숫자는 확정된 것만."),
        ("확인할 게 있어요. ", ""),
        ("", " 결과만 간단히."),
        ("과목별 세부 내역은 다음에 볼게요. ", ""),
        ("", " 출처 있으면 같이 부탁."),
    )
    if group in {"credits", "rules", "registration"}:
        address, ending = framing[(index // 4 + index % 4) % len(framing)]
        if holdout:
            endings = (
                " 지금 자료만 보고요.",
                " 학적 확인용입니다.",
                " 정식 기준이 궁금해요.",
                " 다음 계획은 별도로 잡을게요.",
                " 결과 보고 나서 더 물어볼게.",
            )
            address, ending = ("", endings[(index // 4 + index % 4) % len(endings)])
        steps[0]["message"] = address + steps[0]["message"] + ending
    return {
        "id": f"F065-{letter}-{group}-{index + 1:03}",
        "split": split,
        "group": group,
        "scenario_family": f"{letter}-{group}-{category}",
        "origin": "new_synthetic",
        "previous_state": existing,
        "turns": steps,
        "profile": "synthetic-academic-profile",
        "official_data_version": "local-baseline-2026-12-05",
    }


def build(old_path):
    old_cases = list(map(json.loads, old_path.read_bytes().splitlines()))
    existing = [
        row | {"origin": "frozen_final06_development", "scenario_family": "legacy"}
        for row in old_cases
        if row["split"] == "development"
    ]
    old_counts = Counter(row["group"] for row in existing)
    development = existing + [
        case(group, "development", index)
        for group, count in COUNTS.items()
        for index in range(count * 8 // 5 - old_counts[group])
    ]
    holdout = [
        case(group, "independent", index)
        for group, count in COUNTS.items()
        for index in range(count * 2 // 5)
    ]
    assert len(development) == 800 and len(holdout) == 200
    assert len({r["id"] for r in development + holdout}) == 1000
    assert sum(len(r["turns"]) >= 5 for r in development + holdout) >= 40
    return development, holdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    development, independent = build(Path("docs/evaluation/final06_agent_cases.jsonl"))
    for name, cases in (
        ("final065_agent_development", development),
        ("final065_agent_independent", independent),
        ("final065_agent_cases", development + independent),
    ):
        (args.folder / f"{name}.jsonl").write_bytes(
            b"".join(
                json.dumps(case, ensure_ascii=False, separators=(",", ":")).encode(
                    "utf-8"
                )
                + b"\n"
                for case in cases
            )
        )


if __name__ == "__main__":
    main()
