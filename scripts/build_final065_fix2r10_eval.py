"""Freeze FIX 2 synthetic independent expectations without importing product code."""

import json
from hashlib import sha256
from pathlib import Path

from scripts.build_final06_agent_cases import CODES, COUNTS
from scripts.build_final065_fix_cases import annotation, signature

EVAL = Path("docs/evaluation")
TERMS = ("2024-1", "2025-2", "2026-1", "2026-2", "2027-1")
DAYS = "월화수목금"


def agent_case(group, index):
    terms = TERMS[(index * 2 + 1) % len(TERMS)]
    code = CODES[(index * 11 + 3) % len(CODES)]
    other = CODES[(index * 11 + 7) % len(CODES)]
    load = 10 + index % 11
    day = (index * 2 + 1) % 5
    replacement = (day + 3) % 5
    term = {"term": terms}
    previous = {}
    grade = annotation
    if group == "credits":
        suffix, action = (
            (f"{terms} 자료를 검토 중입니다. 지금까지 확정한 내 취득 학점과 누적 GPA를 확인해 주세요.", "credit"),
            (f"{terms} 성적을 포함해서 학기별 평량 평균을 표로 확인할 수 있을까요?", "term_credit"),
            (f"{code} 개별 결과는 별도로 보고, 지금은 전공 GPA만 따로 계산해 주세요.", "major_credit"),
            (f"이번 학기 수강 중인 내 과목 목록을 먼저 보고 싶어. 참고 학기: {terms}.", "student_records"),
        )[index % 4]
        turns = [grade(f"{code} 메모가 있어요. {suffix}", action)]
    elif group == "rules":
        cohort = 2021 + index % 8
        if index % 2:
            text = f"{cohort}학번의 경제학 부전공 요건 중 필요한 이수 기준을 공식 규정에서 찾아 주세요. {code}는 참고용입니다."
            turns = [grade(text, "rules")]
        else:
            text = f"내 {cohort}학번 졸업 진단을 해 주세요. 현재 부족한 졸업요건이 궁금해요. 참고 학기 {terms}, 과목 {code}."
            turns = [grade(text, "graduation")]
    elif group == "courses":
        if index % 2:
            turns = [grade(f"공식 수강편람에서 {terms} {code}의 개설 분반을 찾아 주세요.", "course")]
        else:
            turns = [grade(f"{terms} 전공선택 가운데 금융 분야 과목을 추천해 줘. {code}는 여기에 적은 참고 과목이에요.",
                           "recommendation", term)]
    elif group == "roadmap":
        goal = f"{2028 + index % 2}-{1 + (index // 3) % 2}"
        text = f"졸업 로드맵을 작성해 주세요. 시작은 {terms}, 목표 졸업 학기는 {goal}까지. {code}는 꼭 포함해 줘."
        turns = [grade(text, "roadmap", term | {"target_term":goal, "required":[code]})]
    elif group == "refinement":
        protected = (day + 1) % 5
        previous = term | {"action":"timetable","target":load,"required":[code],"free_days":sorted([day,protected])}
        text = (f"{code}는 계속 필수로 두고, 시간표에서 {DAYS[day]}요일 공강 대신 "
                f"{DAYS[replacement]}요일 공강으로 변경해 줘. 이전의 다른 조건은 그대로 두세요.")
        turns = [grade(text, "timetable",term|{"target":load,"required":[code],"free_days":sorted([replacement,protected])})]
    elif group == "registration":
        if index % 3 == 0:
            text=f"저장된 로드맵에 맞춰 {terms} 시간표와 수강신청 전략을 준비해 주세요. {code}는 참고입니다."
            turns=[grade(text,"mileage_strategy",term,secondary=("timetable",),linked=True)]
        elif index % 3 == 1:
            text=f"{terms} 수강 시간표를 만들어 줘. {code}는 필수, 정확히 {load}학점 그리고 {DAYS[day]}요일 공강."
            turns=[grade(text,"timetable",term|{"target":load,"minimum":load,"maximum":load,"required":[code],"free_days":[day]})]
        else:
            text=f"{terms} 마일리지 배분을 잡아 주세요. {code}에 {load}점은 고정하고 싶습니다."
            turns=[grade(text,"mileage_strategy",term|{f"mileage_locks.{code}":load})]
    elif group == "combined":
        if index % 2:
            text=f"내 확정 GPA를 알려 주고 졸업요건에서 부족한 학점도 확인해 줘. 성적 기준 메모는 {terms}, {code}."
            turns=[grade(text,"graduation",secondary=("credit",))]
        else:
            text=f"{terms}부터 볼 졸업 로드맵 및 시간표가 필요합니다. {code}를 꼭 포함해 주세요."
            turns=[grade(text,"roadmap",term|{"required":[code]},secondary=("timetable",))]
    elif group == "dialogue":
        base=term|{"target":load,"required":[code]}
        turns=[
           grade(f"{terms} 시간표를 부탁해. {load}학점으로 하고 {code}는 필수로 포함.", "timetable", base),
           grade(f"{DAYS[day]}요일 공강도 추가해 주세요. 시간표에서 다른 제약은 유지해 줘.", "timetable",base|{"free_days":[day]}),
           grade(f"기존 시간표의 {DAYS[day]}요일 공강을 {DAYS[replacement]}요일 공강으로 교체해 주세요.", "timetable",
                 base|{"free_days":[replacement]}),
           grade(f"{DAYS[replacement]}요일엔 수업을 받아도 돼. 시간표는 다시 확인해 줘.", "timetable",base|{"free_days":[]}),
           grade(f"이 시간표 조건 그대로 두고 학기별 평점평균만 확인해 줘. {other}는 개인 메모야.","term_credit",
                 base|{"free_days":[]}),
        ]
    elif group == "negation":
        previous=term|{"action":"timetable","required":[code],"free_days":[day]}
        if index % 2:
            text=f"{terms} 시간표 다시. {DAYS[day]}요일 공강은 이제 없어도 되고 {code}는 빼지 말아 주세요."
            turns=[grade(text,"timetable",term|{"required":[code],"free_days":[]})]
        else:
            text=f"{terms} 시간표 조건이야. {DAYS[day]}요일 공강은 원하지 않는다는 뜻은 아니야. {code}는 참고."
            turns=[grade(text,"timetable",previous,clarification=True)]
    else:
        previous=term|{"required":[code]}
        if index % 2:
            turns=[grade(f"저장한 학기별 로드맵을 조회해 주세요. 계획 재계산은 다음에 할게요. {terms}와 {code}는 메모에만 둘게요.","roadmap_current")]
        else:
            turns=[grade(f"{terms} 시간표가 필요해요. 최대 {load}학점인데 최소 {load+2}학점으로 해 줘. 기록 {code}.",
                         "timetable",previous,clarification=True)]
    return {"id":f"F065F2-R10-A-{group}-{index+1:02}","split":"independent","group":group,
            "origin":"fix2_r10_new_synthetic","scenario_family":group,"official_data_version":"local-baseline",
            "previous_state":previous,"turns":turns}

def items(name):
    return list(map(json.loads,(EVAL/name).read_bytes().splitlines()))


def write_once(name, data):
    path=EVAL/(name+".jsonl")
    payload=b"".join(json.dumps(row,ensure_ascii=False,separators=(",",":")).encode()+b"\n" for row in data)
    with path.open("xb") as handle:
        handle.write(payload)
    print(name,len(data),sha256(payload).hexdigest())


def main():
    old=items("final065fix_agent_cases.jsonl")
    old+=items("final065fix2_agent_independent.jsonl")+items("final065fix2r8_agent_independent.jsonl")
    development=[r for r in old if r["split"]=="development"]
    agent=[agent_case(group,n) for group,quota in COUNTS.items() for n in range(quota*2//5)]
    keys={signature(row) for row in agent}
    assert len(agent)==len(keys)==200 and len(development)==800
    assert not keys & {signature(row) for row in old}
    combined=development+agent
    assert sum(len(row["turns"])>1 for row in combined)==100
    assert sum(len(row["turns"])>=5 for row in combined)>=60
    write_once("final065fix2r10_agent_cases",combined)
    write_once("final065fix2r10_agent_independent",agent)
    for content,n in (("language_cases",600),("language_independent",100)):
        raw=(EVAL/f"final065fix2r8_{content}.jsonl").read_bytes()
        assert len(raw.splitlines())==n
        with (EVAL/f"final065fix2r10_{content}.jsonl").open("xb") as handle:
            handle.write(raw)
        print(content,n,sha256(raw).hexdigest())


if __name__=="__main__":
    main()
