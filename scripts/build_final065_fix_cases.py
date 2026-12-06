"""Freeze the same-size FIX cohorts while retaining historical datasets verbatim."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from scripts.build_final05_fix_language_cases import BASE, edit, test_turn
from scripts.build_final06_agent_cases import COUNTS, turn

EVAL = Path("docs/evaluation")
CODES = ("ECO1101","ECO1104","ECO2101","ECO2103","ECO3104","ECO3116","ECO3131","STA2105")
TERMS = ("2025-2","2026-1","2026-2","2027-1","2027-2")
DAYS = "월화수목금"
PURPOSE = ("전공 계획을 정리하는 중이야.","상담 전에 한번 대조해 보려고.","지금부터는 개인 계획을 새로 검토할래.",
           "처음엔 자료만 확인하려고 해.","다른 조건은 그대로 두세요.","검토할 사항 하나 있어.",
           "답을 보고 다른 것도 물어볼게.","확정은 다음에 할게.")


def signature(row):
    initial = row.get("previous_state",row.get("existing"))
    return (tuple(t.get("message",t.get("text")) for t in row["turns"]),json.dumps(initial,sort_keys=True))


def annotation(text, action, expected=None, *, changes=None, **options):
    if action == "roadmap_current":
        item = turn(text, "rules", **options) | {
            "primary": action, "expected_tools": ["get_active_roadmap"], "expected_predecessors": {},
        }
    else:
        item = turn(text,action,conditions=expected,**options)
    item["tool_inputs"]={name:dict(expected or {}) for name in item["expected_tools"]}
    item["expected_result_fields"]={"shape":item["expected_result"]}
    if changes:
        item["expected_changes"]=changes
    return item


def agent_row(group,index,split):
    code=CODES[index%8]
    year=2024+(index//3)%3
    term=TERMS[index%5]
    units=9+index%12
    context={}
    i=(index//3)%5
    day=DAYS[i]
    other=(i+2)%5
    purpose=PURPOSE[(index//4)%len(PURPOSE)]
    if group=="credits":
        choices=(
            ("확정으로 받은 내 학점과 GPA 수치를 알려줄래요","credit"),
            ("학기 단위로는 성적 흐름이 어떤지 학기별 평량평균을 보여줘","term_credit"),
            ("내 전공만 평점계산 ㄱㄱ","major_credit"),
            ("지금 수강 중인 목록만 먼저 확인해요","student_records"),
        )
        message,action=choices[index%4]
        turns=[annotation(f"{message}. 기입한 기준 학기는 {term}, 참고코드는 {code}.",action)]
    elif group=="rules":
        choices=(f"{year}학번의 경제학부 부전공은 어디까지 이수해야 돼? 공식 이수 기준을 보고 싶어.",
                 f"졸업요건 자료가 연도마다 다르던데, {year}학번 공식 학칙 기준 알려줄 수 있어?",
                 f"내 {year}학번 졸업 진단 먼저. 전선 포함해서 어떤 학점이 부족한지 확인해 줘.")
        kind="graduation" if index%3==2 else "rules"
        turns=[annotation(f"{choices[index%3]} 참고 학기 {term}, 대조용 과목 {code}.",kind)]
    elif group=="courses":
        if index%2:
            turns=[annotation(f"수강편람으로 확인할래요. {code}가 {term}에 열렸는지 개설 분반 찾아줘.","course")]
        else:
            area=("국제경제","데이터 분석","금융","경제이론")[index%4]
            turns=[annotation(f"어떤 {area} 분야 강의를 들을지 고민 중이야. {term} 경제학 전공선택 추천해 줘. {code}도 참고.",
                              "recommendation",{"term":term})]
    elif group=="roadmap":
        goal=f"{2028+index%3}-{1+index%2}"
        turns=[annotation(f"한꺼번에 말고 학기마다 나눠서, {term}부터 목표 졸업 학기 {goal}까지 로드맵이 필요해요. {code}를 반드시 넣어 주세요.",
                          "roadmap",{"term":term,"target_term":goal,"required":[code]})]
    elif group=="refinement":
        context={"action":"timetable","term":term,"target":15,"required":[code],"free_days":[i]}
        turns=[annotation(f"{purpose} {code}는 계속 포함. {day}요일 공강 대신 {DAYS[other]}요일을 공강으로 바꿔서 시간표 다시 짜줘.",
                          "timetable",{"term":term,"target":15,"required":[code],"free_days":[other]},
                          changes={"free_days":{"before":[i],"after":[other]}})]
    elif group=="registration":
        if index%3==0:
            turns=[annotation(f"저장된 졸업 계획에 맞춰 {term} 공식 시간표랑 수강신청 전략을 짜 줘. 참고 {code}.",
                              "mileage_strategy",{"term":term},secondary=("timetable",),linked=True)]
        elif index%3==1:
            turns=[annotation(f"{term} 시간표가 필요합니다. 딱 {units}학점, {code} 꼭 포함하고 {day}욜 공강으로 해줘.",
                              "timetable",{"term":term,"target":units,"minimum":units,"maximum":units,
                                           "required":[code],"free_days":[i]})]
        else:
            turns=[annotation(f"마일리지 배분 다시 부탁드립니다. {term} 기준으로 {code}에 {units}점 고정.",
                              "mileage_strategy",{"term":term,f"mileage_locks.{code}":units})]
    elif group=="combined":
        if index%2:
            turns=[annotation(f"조건 변동은 없어요. 내 확정 GPA부터 보고 졸업까지 남은 학점도 같이 봐 줘. 기준 {term}, {code}는 메모.",
                              "graduation",secondary=("credit",))]
        else:
            turns=[annotation(f"{term} 졸업 로드맵과 시간표 둘 다 필요함. {code}는 필수로 넣자.",
                              "roadmap",{"term":term,"required":[code]},secondary=("timetable",))]
    elif group=="dialogue":
        base={"term":term,"required":[code],"target":units}
        turns=[
            annotation(f"{term} 시간표부터 볼까? {units}학점으로 구성하고 {code}는 무조건 포함.","timetable",base),
            annotation(f"{purpose} {day}욜은 공강, 시간표에 적용해 주세요.","timetable",base|{"free_days":[i]}),
            annotation(f"정정할게. 시간표를 {day}요일 공강에서 {DAYS[other]}요일 공강으로 바꿔 줘.",
                       "timetable",base|{"free_days":[other]}),
            annotation(f"필수 과목은 그대로. 시간표에서 {DAYS[other]}요일 공강은 이제 굳이 필요 없어.",
                       "timetable",base|{"free_days":[]}),
            annotation("계획은 잠깐 그대로 둘게요. 학기별 GPA만 구분해서 확인해 주세요.",
                       "term_credit",base|{"free_days":[]}),
        ]
    elif group=="negation":
        context={"action":"timetable","required":[code],"term":term,"free_days":[i]}
        if index%2:
            turns=[annotation(f"{term} {day}요일 공강을 없애도 돼. {code}는 빼지 말고 시간표 다시 부탁.",
                              "timetable",{"term":term,"required":[code],"free_days":[]})]
        else:
            turns=[annotation(f"{purpose} {term} {day}요일 공강은 원하지 않는다는 뜻은 아니야. 시간표를 바꿀지 도와줘. 메모 {code}.",
                              "timetable",context,clarification=True)]
    else:
        context={"term":term,"required":[code]}
        if index%2:
            turns=[annotation(f"지금 활성 로드맵을 보여 줘. 저장은 나중에. 학기 메모 {term}, 참고 {code}.","roadmap_current")]
        else:
            turns=[annotation(f"{term} 시간표 필수 조건부터 봐줘. 최대 {units}학점인데 최소 {units+1}학점이 필요해.",
                              "timetable",context,clarification=True)]
    # Vary the academic framing independently from the numeric slots. It is not part of the gold settings.
    turns[0]["message"] = purpose + " " + turns[0]["message"]
    return {"id":f"F065FIX-{split}-{group}-{index+1:03}","split":split,"group":group,
            "scenario_family":f"{split}-{group}-{index%4}","origin":"new_synthetic",
            "official_data_version":"local-baseline","previous_state":context,"turns":turns}


def language_row(index):
    variant,branch=divmod(index,20)
    code=CODES[(variant+branch)%8]
    keep=CODES[(variant+branch+3)%8]
    units=str(10+variant+branch%3)
    day=(branch+variant)%5
    second=(day+2)%5
    bound=10+variant
    term="2027-2" if variant%2 else "2027-1"
    existing=BASE|{"required":[keep]}
    final={"required":[keep]}
    frame=PURPOSE[variant]
    if branch==0:
        checks=[test_turn(f"{code}는 이번 계획에 필수로 포함해 주세요.",[edit("required","ADD",[code])],
                          {"required":sorted([code,keep])})]
    elif branch==1:
        checks=[test_turn(f"{term}에 {units}학점을 넘지 않게 제한해 주세요", [edit("cap","SET",units,term)],final|{"term_caps":{term:units}})]
    elif branch==2:
        checks=[test_turn(f"{term} {units}.5학점 정도 선호",[edit("desired","SET",units+".5",term,"SOFT")],
                          final|{"term_desired":{term:units+".5"}})]
    elif branch==3:
        checks=[test_turn(f"{term}에 {units}학점 이상 꼭 들어야 돼",
                          [edit("minimum","SET",units,term)],final|{"term_minimum":{term:units}})]
    elif branch==4:
        checks=[test_turn(f"{DAYS[day]}요일은 공강이 반드시 필요해요",[edit("excluded_weekdays","ADD",[day])],
                          final|{"excluded_weekdays":[day]})]
    elif branch==5:
        existing["excluded"]=[code]
        checks=[test_turn(f"지난번엔 뺐는데. {code} 제외하지 말아 줘.",
                          [edit("excluded","REMOVE",[code])],final|{"excluded":[]})]
    elif branch==6:
        existing["excluded_weekdays"]=[day]
        checks=[test_turn(f"{DAYS[day]}요일 공강 조건이 아예 필요 없어",
                          [edit("excluded_weekdays","REMOVE",[day])],final|{"excluded_weekdays":[]})]
    elif branch==7:
        existing["seasonal_policy"]="allow"
        checks=[test_turn(f"{term} 이전까지만 계절학기 빼 줘",unresolved=True)]
    elif branch==8:
        existing["seasonal_policy"]="exclude"
        checks=[test_turn(f"{term}까지의 기존 계획은 참고할게. 계절학기 금지는 풀고 싶어.",
                          [edit("seasonal_policy","CLEAR")],final|{"seasonal_policy":None})]
    elif branch==9:
        existing["interests"]=["finance"]
        checks=[test_turn("금융 과목 분야 선호는 더는 필요 없어",[edit("interests","REMOVE",["finance"],strength="SOFT")],
                          final|{"interests":[]})]
    elif branch==10:
        checks=[test_turn(f"시간 계획 수정. {code}는 {term} 고정해 주세요.",
                          [edit("fixed_terms","SET",{code:term})],{"fixed_terms":{code:term},"required":sorted([keep,code])})]
    elif branch==11:
        campus,kind=("신촌","sinchon") if variant%2 else ("국제","international")
        checks=[test_turn(f"통학을 고려해서 {campus}캠퍼스만 허용해 주세요.",
                          [edit("campus_only","SET",kind)],final|{"campus_only":kind})]
    elif branch==12:
        checks=[test_turn(f"{bound}시 이전에는 수업 잡지 말아줘.",
                          [edit("earliest_start","SET",bound*60)],final|{"earliest_start":bound*60})]
    elif branch==13:
        checks=[test_turn(f"{code} 빼면 졸업이 밀리는지만 확인하고 싶어.",unresolved=True)]
    elif branch==14:
        checks=[
            test_turn(f"{DAYS[day]}요일 공강 부탁해",[edit("excluded_weekdays","ADD",[day])],final|{"excluded_weekdays":[day]}),
            test_turn(f"{DAYS[day]}요일 공강을 {DAYS[second]}요일 공강으로 바꿔주세요.",
                      [edit("excluded_weekdays","REPLACE",{"remove":[day],"add":[second]})],
                      final|{"excluded_weekdays":[second]}),
        ]
    elif branch==15:
        checks=[test_turn(f"{term} 목표는 정확히 {units}학점",
                          [edit("exact","SET",units,term)],
                          final|{"term_caps":{term:units},"term_minimum":{term:units},"term_desired":{term:units}})]
    elif branch==16:
        checks=[test_turn(f"꼭 부탁인데 {DAYS[day]}욜 공강 가능하면 해 주세요.",unresolved=True)]
    elif branch==17:
        checks=[test_turn(f"{term}에 {units}학점 미만으로 듣고 싶어요",
                          [edit("cap","SET",str(int(units)-1)+".99",term)],
                          final|{"term_caps":{term:str(int(units)-1)+".99"}})]
    elif branch==18:
        checks=[test_turn(f"'{code} 빼줘'라고 했을 때 의미를 알려 주세요.",unresolved=True)]
    else:
        checks=[test_turn(f"{code}는 듣지 말고 다른 과목 볼래.",
                          [edit("excluded","ADD",[code])],final|{"excluded":[code]})]
    checks[0]["text"]=frame+" "+checks[0]["text"]
    return {"id":f"F065FIX-L-{index+1:03}","partition":"independent","group":f"condition-{branch:02}",
            "origin":"new_synthetic","existing":existing,"reference_plan":None,"turns":checks}


def load(name):
    return list(map(json.loads,(EVAL/name).read_bytes().splitlines()))


def unique(items):
    seen=set()
    for row in items:
        key=signature(row)
        if key not in seen:
            yield row
            seen.add(key)


def write(name, rows):
    path=EVAL/f"{name}.jsonl"
    raw=b"".join(json.dumps(row,ensure_ascii=False,separators=(",",":")).encode()+b"\n" for row in rows)
    path.write_bytes(raw)
    print(name,len(rows),sha256(raw).hexdigest())


def main():
    old_agent=load("final065_agent_cases.jsonl")
    old_conditions=load("final065_language_cases.jsonl")
    dev=list(unique(r for r in old_agent if r["split"]=="development"))
    counts=Counter(r["group"] for r in dev)
    for group,quota in COUNTS.items():
        dev.extend(agent_row(group,120+i,"development") for i in range(quota*8//5-counts[group]))
    hold=[agent_row(group,i,"independent") for group,quota in COUNTS.items() for i in range(quota*2//5)]
    language_dev=[row for row in old_conditions if row["partition"]!="new_independent"]
    language_hold=[language_row(i) for i in range(100)]
    assert len(dev)==800 and len(hold)==200 and len(language_dev)==500 and len(language_hold)==100
    assert len(list(unique(dev+hold)))==1000
    assert len(list(unique(language_hold)))==100
    assert sum(len(r["turns"])>=5 for r in dev+hold)>=60
    write("final065fix_agent_cases",dev+hold)
    write("final065fix_agent_independent",hold)
    write("final065fix_language_cases",language_dev+language_hold)
    write("final065fix_language_independent",language_hold)


if __name__=="__main__":
    main()
