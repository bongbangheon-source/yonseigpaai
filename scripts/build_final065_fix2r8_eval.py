"""Freeze FIX 2 synthetic independent expectations without importing product code."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from scripts.build_final05_fix_language_cases import BASE, edit, test_turn
from scripts.build_final06_agent_cases import CODES, COUNTS
from scripts.build_final065_fix_cases import annotation, signature

EVAL = Path("docs/evaluation")
TERMS = ("2024-2", "2025-1", "2026-2", "2027-1", "2027-2")
DAYS = "월화수목금"


def agent_case(group, index):
    terms = TERMS[(index * 2 + 1) % len(TERMS)]
    code = CODES[(index * 7 + 6) % len(CODES)]
    other = CODES[(index * 7 + 9) % len(CODES)]
    load = 9 + index % 12
    day = (index * 3 + 2) % 5
    replacement = (day + 2) % 5
    term = {"term": terms}
    previous = {}
    grade = annotation
    if group == "credits":
        suffix, action = (
            (f"{terms} 자료를 검토 중입니다. 확정 취득학점과 내 누적 GPA를 알려 주세요.", "credit"),
            (f"{terms} 성적을 포함해서 학기별 평량 평균을 표로 확인할 수 있을까요?", "term_credit"),
            (f"{code} 성적은 나중에 따로 볼게요. 전공 GPA만 계산해서 알려 주세요.", "major_credit"),
            (f"지금 수강 중인 과목 목록을 볼 수 있나요? 기록 기준으로 적어 둔 학기는 {terms}입니다.", "student_records"),
        )[index % 4]
        turns = [grade(f"{code} 메모가 있어요. {suffix}", action)]
    elif group == "rules":
        cohort = 2021 + index % 8
        if index % 2:
            text = f"{cohort}학번 경제학부 이중전공의 졸업요건과 적용 기준을 공식 학칙에서 확인해 주세요. {code}는 자료 대조용입니다."
            turns = [grade(text, "rules")]
        else:
            text = f"내 {cohort}학번 졸업 진단을 해 주세요. 현재 부족한 졸업요건이 궁금해요. 참고 학기 {terms}, 과목 {code}."
            turns = [grade(text, "graduation")]
    elif group == "courses":
        if index % 2:
            turns = [grade(f"개설 분반을 찾을게요. {code}가 {terms} 수강편람에 있나요?", "course")]
        else:
            turns = [grade(f"{terms} 수강용으로 금융 분야의 전공 과목을 추천해 주세요. 참고 과목은 {code}.",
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
            text=f"{terms} 수강신청 전략과 시간표를 저장된 로드맵 기준으로 맞춰 줘. 메모 과목은 {code}."
            turns=[grade(text,"mileage_strategy",term,secondary=("timetable",),linked=True)]
        elif index % 3 == 1:
            text=f"{terms} 수강 시간표를 만들어 줘. {code}는 필수, 정확히 {load}학점 그리고 {DAYS[day]}요일 공강."
            turns=[grade(text,"timetable",term|{"target":load,"minimum":load,"maximum":load,"required":[code],"free_days":[day]})]
        else:
            text=f"{terms} 마일리지 배분을 잡아 주세요. {code}에 {load}점은 고정하고 싶습니다."
            turns=[grade(text,"mileage_strategy",term|{f"mileage_locks.{code}":load})]
    elif group == "combined":
        if index % 2:
            text=f"내 확정 GPA와 졸업하려면 아직 부족한 학점을 같이 확인해 주세요. {terms} 기록을 보고 있고 {code}는 참고용이에요."
            turns=[grade(text,"graduation",secondary=("credit",))]
        else:
            text=f"{terms}부터 쓸 졸업 로드맵과 수강 시간표를 각각 검토해 줘. {code}는 반드시 포함해 줘."
            turns=[grade(text,"roadmap",term|{"required":[code]},secondary=("timetable",))]
    elif group == "dialogue":
        base=term|{"target":load,"required":[code]}
        turns=[
           grade(f"{terms} 시간표를 부탁해. {load}학점으로 하고 {code}는 필수로 포함.", "timetable", base),
           grade(f"시간표에 {DAYS[day]}요일 공강을 추가로 넣어 주세요. 기존 조건 유지.", "timetable",base|{"free_days":[day]}),
           grade(f"시간표의 {DAYS[day]}요일 공강에서 {DAYS[replacement]}요일 공강으로 옮기고 싶어.", "timetable",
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
            turns=[grade(f"활성 졸업 로드맵을 불러서 보여 주세요. 변경은 나중에 할래요. {terms}와 {code}는 참고 메모.","roadmap_current")]
        else:
            turns=[grade(f"{terms} 시간표가 필요해요. 최대 {load}학점인데 최소 {load+2}학점으로 해 줘. 기록 {code}.",
                         "timetable",previous,clarification=True)]
    return {"id":f"F065F2-R8-A-{group}-{index+1:02}","split":"independent","group":group,
            "origin":"fix2_r8_new_synthetic","scenario_family":group,"official_data_version":"local-baseline",
            "previous_state":previous,"turns":turns}

def language_case(index):
    family, variant = divmod(index,5)
    base = BASE | {"terms":[{"term":"2027-1","cap":"18"},{"term":"2027-2","cap":"18"},{"term":"2028-1","cap":"18"}],
                   "target_term":"2028-1"}
    a = CODES[(family * 4 + variant * 7 + 5) % len(CODES)]
    b = CODES[(family * 4 + variant * 7 + 11) % len(CODES)]
    day = (variant * 3 + 1) % 5
    preserve = (day + 3) % 5
    move = (day + 2) % 5
    term = f"2027-{1 + variant % 2}"
    start = 8 + variant % 4
    end = 14 + variant
    number = 8 + variant
    existing = base | {"required":[b]}
    result = {"required":[b]}
    unresolved = conflict = False
    if family == 0:
        user = (f"학정번호 {a}를 필수로 추가해 주세요.",f"이 계획에서 {a}는 반드시 포함할 과목이에요.",
                f"{a}는 전공 계획에서 꼭 넣어 줘.",f"다른 조건은 그대로 두세요. {a} 필수 포함.",
                f"기존 조건은 그대로 두고 {a}도 반드시 포함하고 싶어.")[variant]
        ops=[edit("required","ADD",[a])]
        result["required"]=sorted({a,b})
    elif family == 1:
        user=f"다른 조건은 유지해 주세요. {term} 최소 {number}학점 유지."
        ops=[edit("minimum","SET",str(number),term)]
        result["term_minimum"]={term:str(number)}
    elif family == 2:
        user=f"{term}에 {a}를 고정해 주세요. 나머지 조건은 그대로 두세요."
        ops=[edit("fixed_terms","SET",{a:term})]
        result.update(fixed_terms={a:term},required=sorted({a,b}))
    elif family == 3:
        existing["excluded_weekdays"]=sorted([day,preserve])
        user=f"{DAYS[day]}요일에는 수업 배정해도 돼요. {DAYS[preserve]}요일 공강은 유지해 주세요."
        ops=[edit("excluded_weekdays","REMOVE",[day]),edit("excluded_weekdays","KEEP",[preserve])]
        result["excluded_weekdays"]=[preserve]
    elif family == 4:
        existing["excluded_weekdays"]=sorted([day,preserve])
        user=f"{DAYS[day]}요일 공강 대신 {DAYS[move]}요일 공강으로 교체해 줘. {DAYS[preserve]}요일은 공강으로 유지."
        ops=[edit("excluded_weekdays","REPLACE",{"remove":[day],"add":[move]}),edit("excluded_weekdays","KEEP",[preserve])]
        result["excluded_weekdays"]=sorted([move,preserve])
    elif family == 5:
        user=f"수업 시작은 오전 {start}시 이후이고 종료는 {end}시까지만 허용해 줘."
        ops=[edit("earliest_start","SET",start*60),edit("latest_end","SET",end*60)]
        result.update(earliest_start=start*60,latest_end=end*60)
    elif family == 6:
        existing["seasonal_policy"]="allow"
        user=f"2027-2부터 2028-1까지는 계절학기를 빼 줘. {a}는 반드시 포함해 주세요."
        ops=[edit("seasonal_overrides","ADD",{"2027-4":"exclude"}),edit("required","ADD",[a])]
        result.update(seasonal_policy="allow",seasonal_overrides={"2027-4":"exclude"},required=sorted({a,b}))
    elif family == 7:
        user=f"2028-1부터 다음 정규 학기까지만 계절학기를 제외해 줘. {a} 과목은 기존 조건대로."
        ops=[]
        unresolved=True
    elif family == 8:
        existing["excluded"]=[a,b]
        existing["required"]=[]
        user=f"{a}는 다시 들어도 돼. {b}의 기존 제외 조건은 유지해 줘."
        ops=[edit("excluded","REMOVE",[a]),edit("excluded","KEEP",[b])]
        result={"excluded":[b],"required":[]}
    elif family == 9:
        existing["required"]=sorted({a,b})
        user=f"{a}는 필수 목록에서 제거하고 {b}는 필수로 유지해 줘."
        ops=[edit("required","REMOVE",[a]),edit("required","KEEP",[b])]
    elif family == 10:
        existing["preferred"]=sorted({a,b})
        user=f"{a} 쪽 선호 조건 해제해 줘. 나머지는 그대로 두세요."
        ops=[edit("preferred","REMOVE",[a],strength="SOFT")]
        result["preferred"]=[b]
    elif family == 11:
        existing.update(earliest_start=480+variant*15,latest_end=1260)
        user="오전 시작 시각 제한은 그대로 두세요. 종료 시각 제한만 해제해 주세요."
        ops=[edit("earliest_start","KEEP"),edit("latest_end","CLEAR")]
        result.update(earliest_start=480+variant*15,latest_end=None)
    elif family == 12:
        existing["interests"]=["policy"]
        user=f"{a}는 필수 추가. 관심 분야에 금융 과목도 넣고 싶어요."
        ops=[edit("required","ADD",[a]),edit("interests","ADD",["finance"],strength="SOFT")]
        result.update(required=sorted({a,b}),interests=["finance","policy"])
    elif family == 13:
        campus,name=("sinchon","신촌") if variant%2 else ("international","국제")
        user=f"{a}는 필수로 남겨 줘. 통학 때문에 {name}캠퍼스만 허용해 주세요."
        ops=[edit("required","ADD",[a]),edit("campus_only","SET",campus)]
        result.update(required=sorted({a,b}),campus_only=campus)
    elif family == 14:
        existing["campus_only"]="sinchon"
        user=f"신촌 캠퍼스 제한을 취소해 줘. {a}는 반드시 포함해 주세요."
        ops=[edit("campus_only","CLEAR"),edit("required","ADD",[a])]
        result.update(campus_only=None,required=sorted({a,b}))
    elif family == 15:
        existing["seasonal_policy"]="allow"
        user=f"{term} 계획에서 계절학기는 안 들어도 돼요. {a}는 필수로 포함해 주세요."
        ops=[edit("required","ADD",[a])]
        result.update(required=sorted({a,b}),seasonal_policy="allow")
    elif family == 16:
        user=f"{term} 최소 {number}학점으로 하고, {term} 상한은 {number+5}학점으로 설정해 줘."
        ops=[edit("minimum","SET",str(number),term),edit("cap","SET",str(number+5),term)]
        result.update(term_minimum={term:str(number)},term_caps={term:str(number+5)})
    elif family == 17:
        existing["preferred"]=[a]
        user=f"예전엔 {a}를 선호로 뒀었어. 이번에는 필수 과목으로 추가해 줘."
        ops=[edit("required","ADD",[a])]
        result.update(required=sorted({a,b}),preferred=[a])
    elif family == 18:
        existing["excluded_weekdays"]=sorted([day,preserve])
        user=f"{DAYS[move]}요일 공강으로 변경해 줘. {a}는 기존 조건을 유지."
        ops=[]
        unresolved=True
    else:
        user=f"만약 {a}를 빼면 언제 졸업하는지 검토만 부탁해요. {term} 계획 변경은 다음에."
        ops=[]
        unresolved=True
    return {"id":f"F065F2-R8-L-{index+1:03}","partition":"independent","group":f"scope-{family:02}",
            "origin":"fix2_r8_new_synthetic","existing":existing,"reference_plan":None,
            "turns":[test_turn(user,ops,result,unresolved=unresolved,conflict=conflict)]}


def read(name):
    return list(map(json.loads,(EVAL/name).read_bytes().splitlines()))


def write_once(name, data):
    path=EVAL/(name+".jsonl")
    payload=b"".join(json.dumps(row,ensure_ascii=False,separators=(",",":")).encode()+b"\n" for row in data)
    with path.open("xb") as handle:
        handle.write(payload)
    print(name,len(data),sha256(payload).hexdigest())


def main():
    old_agent=read("final065fix_agent_cases.jsonl")
    old_language=read("final065fix_language_release.jsonl")
    agent=[agent_case(group,n) for group,quota in COUNTS.items() for n in range(quota*2//5)]
    language=[language_case(i) for i in range(100)]
    development=[r for r in old_agent if r["split"]=="development"]
    regression_and_dev=[r for r in old_language if r["partition"]!="independent"]
    assert len(agent)==200 and len(language)==100
    assert len(development)==800 and len(regression_and_dev)==500
    for generated,prior in ((agent,old_agent+read("final065fix2_agent_independent.jsonl")),
                            (language,old_language+read("final065fix2_language_independent.jsonl"))):
        keys={signature(row) for row in generated}
        assert len(keys)==len(generated)
        assert not keys & {signature(row) for row in prior}
    combined=development+agent
    assert sum(len(row["turns"])>1 for row in combined)==100
    assert sum(len(row["turns"])>=5 for row in combined)>=60
    assert Counter(row["partition"] for row in regression_and_dev+language)=={
        "regression":300,"new_development":200,"independent":100
    }
    write_once("final065fix2r8_agent_cases",combined)
    write_once("final065fix2r8_agent_independent",agent)
    write_once("final065fix2r8_language_cases",regression_and_dev+language)
    write_once("final065fix2r8_language_independent",language)


if __name__=="__main__":
    main()
