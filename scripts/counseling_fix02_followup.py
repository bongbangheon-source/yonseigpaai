"""A fresh planning holdout with explicit evidence and a bounded current-term request."""

from scripts.counseling_fix02_cases import CURRENT, Case

LONG_HORIZON = "2031-2"


def plan_followup_cases():
    for i, code in enumerate(("P01","P02","P03","P04","P05","P06","P09","P10","P03","P06")):
        focus = ("적용 학번", "확정 학점", "고학년 요건", "전공 필수", "교양", "남은 필수 과목",
                 "재수강 중복 산입", "이수 학기", "확정 학적", "미충족 항목")[i]
        yield Case("graduation", code, f"내 졸업 진단을 보여 줘. {focus}를 우선 확인해.",
                   "graduation","audit_graduation",{},"official_audit")

    goals = (
        ("학기별 등록 상한을 먼저 확인해서 빈 학기에 과목을 배치해.", {}),
        ("필수 ECO1101을 먼저 두고 이수 범위를 보여 줘.", {"required":["ECO1101"]}),
        ("이미 이수한 과목을 빼고 3000단위 전공선택 후보를 확인해.", {}),
        ("예정 개설과 확정 개설을 구분하고 장래 학기 부담을 비교해.", {}),
        ("ECO4126을 제외해도 남는 과목으로 이수 계획을 마련해.", {"excluded":["ECO4126"]}),
    )
    for i in range(25):
        start = "2026-2" if i % 2 else "2027-1"
        code = ("P03","P04","P05","P06","P09","P10")[i%6]
        message, extra = goals[i//5]
        yield Case("roadmap",code,
                   f"{start}부터 {LONG_HORIZON}까지 졸업 로드맵을 조건부로 계산해 줘. {message}",
                   "roadmap","generate_roadmap",{"term":start,"target_term":LONG_HORIZON,"maximum":18,**extra},
                   "conditional_roadmap")

    options=(
        ("오전 제한을 적용해 줘", {"morning":True}),
        ("특정 과목을 제외하고 싶어", {"excluded":["ECO2102"]}),
        ("오후와 오전 모두 가능해", {}),
        ("신촌 캠퍼스만 사용해 줘", {"campus":"sinchon"}),
        ("장래 개설 대신 공식 분반에서만 찾아 줘", {}),
    )
    for idx in range(20):
        message,extra=options[idx%5]
        profile = ("P03","P04","P09","P10")[idx//5]
        day = (idx//5 + 2) % 5
        text=f"{CURRENT} {'월화수목금'[day]}요일 공강으로 6학점 시간표. {message}."
        yield Case("timetable",profile,text,"timetable","generate_timetable",
                   {"term":CURRENT,"minimum":6,"target":6,"maximum":6,"free_days":[day],**extra},"section_plan")

    intents=("신청 순서와 후속 대안을 같이 제안해 줘", "선착순 신청의 실제 순서를 알려 줘",
             "확인 가능한 신청 대상과 순서만 계산해 줘", "대체 분반과 대기 순서의 차이를 보여 줘",
             "먼저 신청할 과목과 수강변경 때 할 일을 구분해 줘")
    for i in range(10):
        code = "P01" if i%2==0 else "P02"
        yield Case("first_year",code,
                   f"{CURRENT} 1학년 수강신청 전략을 짜 줘. {intents[i//2]}.",
                   "first_year","registration_strategy",{"term":CURRENT,"target":9},"freshman_order")

    use_cases = ("신청 가능 상한을 지켜 점수를 함께 최적화해 줘", "분반별 배분과 제약으로 남는 점수를 보여 줘",
                 "공식 상한과 실제 선발 통계를 구분해 줘", "시간표에서 겹치는 과목이 없는지 확인해 줘",
                 "실제 배정 확률은 확인되지 않으면 따로 표시해 줘")
    for i in range(15):
        code = ("P03","P04","P06","P09","P10")[i%5]
        point = (36,40,44)[i//5]
        yield Case("mileage",code,
                   f"{CURRENT} 재학생 마일리지 {point}점 배분 요청. {use_cases[i%5]}.",
                   "mileage_strategy","registration_strategy",{"term":CURRENT,"target":9,"minimum":6},"mileage_valid")

    topics=("이번 학기 필수 공강과 이후 학기 개설 전망",
            "현재 분반 확인과 이후의 예상 개설",
            "현재 기간의 일정과 졸업요건 부족분")
    for i in range(15):
        profile = ("P03","P04","P05","P09","P10")[i%5]
        day=(i+1)%5
        phrase=f"{CURRENT}부터 {LONG_HORIZON}까지 졸업 로드맵과 이번 학기 {'월화수목금'[day]}요일 공강 시간표. {topics[i//5]}을 구분해."
        yield Case("combined",profile,phrase,"roadmap","generate_roadmap",
                   {"term":CURRENT,"target_term":LONG_HORIZON,"target":9,"maximum":18,"free_days":[day]},"scoped_both")

    for i,profile in enumerate(("P03","P04","P05","P09","P10")):
        phrase=f"내 졸업요건 부족분을 공식 기준으로 설명하고 {CURRENT}부터 {LONG_HORIZON}까지 로드맵을 작성해 줘. {'학기별' if i%2 else '전공별'} 계획."
        yield Case("rule_link",profile,phrase,"roadmap","generate_roadmap",
                   {"term":CURRENT,"target_term":LONG_HORIZON,"maximum":18},"roadmap_with_evidence")


def uncertainty_followup_cases():
    focuses = (
        "무엇을 먼저 확인해야 하는지 알려 줘.", "공개된 내용만 근거로 써 줘.", "개인별 자격을 추측하지 마.",
        "조회 근거와 부족한 범위를 설명해 줘.", "기존 확정 상태를 유지해.", "내가 입력할 정보를 구체적으로 알려 줘.",
        "정상적인 대안이 있는지도 말해 줘.", "자료가 있을 때만 확정으로 표시해.", "다음 확인 사항을 정리해 줘.",
        "지금 확인 가능한 부분과 더 기다려야 하는 부분을 알려 줘.",
    )
    for i, focus in enumerate(focuses):
        profile = ("P03","P04","P05","P09","P10")[i%5]
        projected = ("2027-1","2027-2","2028-1","2028-2","2029-1")[i%5]
        yield Case("missing_profile",None,
                   f"학사 프로필을 아직 고르지 않았어. {CURRENT} 내 시간표를 짜려면? {focus}",
                   "timetable","generate_timetable",{"term":CURRENT},"needs_profile")
        yield Case("unknown_eligibility",profile,
                   f"{CURRENT} {(6,9,12)[i%3]}학점 신촌 시간표와 분반별 전공·학년 제한을 확인해. {focus}",
                   "timetable","generate_timetable",{"term":CURRENT,"maximum":18},"unknown_not_clear")
        yield Case("future_catalogue",profile,
                   f"{projected} 공식 개설이 확인된 분반만으로 확정 시간표를 만들 수 있어? {focus}",
                   "timetable","generate_timetable",{"term":projected},"official_unavailable")
        yield Case("conflicting_constraints","P12",
                   f"{CURRENT} 시간표에서 꼭 포함한 과목과 주 7일 공강은 둘 다 필수야. {focus}",
                   "timetable","generate_timetable",{"term":CURRENT,"minimum":3,
                       "required":[("ECO3121","ECO4867")[i%2]],"free_days":list(range(7))},"safe_infeasible")
        yield Case("unobserved_allocation",profile,
                   f"{CURRENT} 마일리지 {(40,44)[i%2]}점 배분안과 실제 선발 하한을 물어보고 싶어. {focus}",
                   "mileage_strategy","registration_strategy",{"term":CURRENT,"target":9},"allocation_unknown")
