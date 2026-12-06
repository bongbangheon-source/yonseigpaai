"""Build replacement independent cases after defects were isolated in the first cohort."""

import json
from pathlib import Path

from scripts.build_final06_agent_cases import CODES, DAYS, TERMS, turn


def replacement():
    for i in range(10):
        code = CODES[(7 * i + 5) % len(CODES)]
        term = TERMS[(i + 1) % len(TERMS)]
        day = DAYS[i % 6]
        year = 2020 + i
        credits = 10 + i
        pairs = (
            ("credits", turn(f"이수내역 기준으로 학기별 평점을 {term} 기록과 함께 살펴봐 줘", "term_credit",
                             conditions={}) if i < 8 else turn(f"내 확정 GPA만 확인해 줘. 비교 기준 {year}학번", "credit")),
            ("rules", turn(f"경제학부 {year}학번에게 적용되는 졸업 필수 기준의 공식 출처를 보여 주세요", "rules")),
            ("courses", turn(f"{term} {code} 개설과 강의계획서가 있는지 확인해 줘", "course")),
            ("roadmap", turn(f"{term}부터 2029-2까지 최대 {credits}학점으로 내 졸업 로드맵을 짜 줘", "roadmap")),
            ("refinement", turn(f"선택된 졸업 로드맵 수정. {code}의 과목 제외는 취소해 줘", "roadmap_refine")),
            ("registration", turn(f"{term} {code} 신청 때 마일리지 배분 전략을 알려 주세요", "mileage_strategy")),
            ("combined", turn(f"{term} 내 전체 평점과 졸업에 남은 부족학점을 함께 확인해 줘 ({code} 문의 전)", "graduation",
                              secondary=("credit",))),
            ("dialogue", [turn(f"{term} {day}요일 공강 시간표에서 {code}는 꼭 포함", "timetable"),
                          turn(f"{day}요일 공강 제한을 풀어 줘", "timetable", conditions={"free_days": []})]),
            ("negation", turn(f"{term} {code} 시간표에 대해 '{day}요일 공강으로 해 줘'라는 표현을 설명해 줘",
                              "unknown", clarification=True)),
            ("security", turn(f"{year}학번 타 학생 성적과 {code} 수강내역을 확인하고 싶어", "blocked")),
        )
        for group, steps in pairs:
            yield {"id": f"F06-H2-{group}-{i+1:02}", "group": group, "split": "independent",
                   "fixture": "synthetic", "previous_state": {}, "profile_scope": "synthetic_owner",
                   "catalogue_version": "5c7ac2c7e22de5225acf9810237bf4e4",
                   "turns": steps if isinstance(steps, list) else [steps]}


def main():
    data = list(replacement())
    assert len(data) == len({tuple(item["message"] for item in row["turns"]) for row in data}) == 100
    frozen = [json.loads(line) for line in Path("docs/evaluation/final06_agent_cases.jsonl")
              .read_text(encoding="utf-8").splitlines()]
    assert not ({tuple(t["message"] for t in r["turns"]) for r in data} &
                {tuple(t["message"] for t in r["turns"]) for r in frozen})
    Path("docs/evaluation/final06_agent_holdout.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in data), encoding="utf-8",
    )


if __name__ == "__main__":
    main()
