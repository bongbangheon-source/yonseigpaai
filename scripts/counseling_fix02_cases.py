"""Predeclared FIX-02 planning and insufficient-evidence evaluation cases."""

from dataclasses import dataclass

CURRENT = "2026-2"
HORIZON = "2028-2"
NO_FRIDAY = (4,)
DAYS = ("월", "화", "수", "목", "금")


@dataclass(frozen=True)
class Student:
    code: str
    cohort: int
    entry_semester: int
    year: int
    major_type: str
    history: tuple
    note: str


def completed(code, term, grade="A0", attempt=1):
    return (code, term, 3, grade, "completed", attempt)


ECON_INTRO = completed("ECO1103", "2025-1")
PROFILES = (
    Student("P01", 2026, 2, 1, "single", (), "first admission semester"),
    Student("P02", 2026, 1, 1, "single", (completed("ECO1103", "2026-1"),), "continuing first year"),
    Student("P03", 2025, 1, 2, "single", (ECON_INTRO, completed("ECO1104", "2025-2"),
                                          completed("ECO1101", "2026-1")), "economics second year"),
    Student("P04", 2024, 1, 3, "single", (completed("ECO1103", "2024-1"), completed("ECO1101", "2024-2"),
                                          completed("ECO1104", "2025-1"), completed("ECO2102", "2025-2")),
            "economics third year"),
    Student("P05", 2023, 1, 4, "single", (completed("ECO1103", "2023-2"), completed("ECO1104", "2024-1"),
                                            completed("ECO1101", "2024-1"), completed("ECO2102", "2025-2"),
                                            completed("ECO3102", "2026-1")), "fourth year with remaining requirements"),
    Student("P06", 2023, 1, 3, "single", (completed("ECO1101", "2023-2", "B0"),
                                         completed("ECO1103", "2024-1")), "earlier adopted rule cohort"),
    Student("P07", 2024, 1, 3, "double", (completed("ECO1101", "2024-1"), completed("ECO1103", "2024-2"),
                                          completed("ECO2102", "2025-2")), "double major, published economics requirements"),
    Student("P08", 2025, 1, 2, "minor", (ECON_INTRO, completed("ECO1101", "2025-2")), "economics minor"),
    Student("P09", 2025, 1, 2, "single", (("ECO1103", "2025-1", 3, "F", "failed", 1),
                                          completed("ECO1103", "2026-1", "B0", 2)), "two attempts, only three earned credits"),
    Student("P10", 2023, 1, 2, "single", (completed("ECO1103", "2024-1"), completed("ECO1101", "2026-1")),
            "delayed progression; no inferred separate registration window"),
    Student("P11", 2025, 1, 2, "single", (), "no confirmed transcript"),
    Student("P12", 2025, 1, 2, "single", (ECON_INTRO,), "impossible hard constraints in evaluation cases"),
)


@dataclass(frozen=True)
class Case:
    group: str
    profile: str | None
    message: str
    intent: str
    tool: str
    state: dict
    criterion: str


def plan_cases():
    for i, profile in enumerate(PROFILES[:10]):
        prompt = (
            "내 확정 이수를 기준으로 졸업 진단해 줘.",
            "전공에서 부족한 졸업요건부터 진단해 주세요.",
            "취득한 과목 기준으로 남은 졸업 요건을 진단해 줘.",
            "전공기초·전공필수와 남은 졸업요건을 진단해 주세요.",
            "앞으로 추가 이수해야 할 졸업요건을 진단해 주세요.",
            "내 입학 학번으로 적용되는 졸업 기준을 진단해 줘.",
            "내 졸업 진단에서 두 전공의 적용 범위를 확인해 주세요.",
            "경제학 부전공으로 이미 확정한 학점을 포함해서 내 졸업 진단해 줘.",
            "재수강 이수 뒤 실제 졸업학점 부족분을 진단해 줘.",
            "재학 기간과 다른 내 적용 학번으로 졸업 진단 부탁해.",
        )[i]
        yield Case("graduation", profile.code, prompt, "graduation", "audit_graduation", {}, "official_audit")

    roadmap_frames = (
        "전공 필수 과목부터 배치하고 목표 학기까지 남는 요건을 알려 줘.",
        "전공기초 다음에 들을 과목을 학기별로 정리해 주세요.",
        "미래 개설이 바뀔 수 있으니 예상 과목을 구분해 줘.",
        "학기별 학점 상한을 넘기지 않고 선수 관계를 확인해 줘.",
        "목표 학기까지 이수할 후보와 그 후 남는 요건을 같이 보여 줘.",
    )
    for i in range(25):
        profile = PROFILES[2 + i % 8].code
        first, last = ("2026-2", "2028-2") if i % 2 else ("2026-2", "2029-2")
        limit = (12, 15, 18)[i % 3]
        yield Case("roadmap", profile, f"{first}부터 {last}까지 로드맵. {roadmap_frames[i//5]}",
                   "roadmap", "generate_roadmap", {"term": first, "target_term": last, "maximum": limit},
                   "conditional_roadmap")

    schedule_frames = ("오전 수업 없이", "선호 과목이 겹치면 다른 분반으로", "등교 요일을 확인해서",
                       "신촌 캠퍼스에서", "실제 개설 분반만 사용해서")
    for i in range(20):
        day = i % 5
        credit = (6, 9, 12, 9)[i//5]
        profile = PROFILES[2 + i % 8].code
        state = {"term": CURRENT, "free_days": [day], "minimum": credit, "target": credit, "maximum": credit}
        if i % 3 == 1:
            state["required"] = ["ECO3121"]
        elif i % 3 == 2:
            state["excluded"] = ["ECO2102"]
        yield Case("timetable", profile,
                   f"신촌 {CURRENT} {DAYS[day]}요일 공강에 {credit}학점 시간표, {schedule_frames[i%5]} 만들어 줘.",
                   "timetable", "generate_timetable", state, "section_plan")

    entry_frames = ("입학 직후 신청할 순서", "공강을 고려한 우선 신청 순서", "다른 분반도 예비로 두는 신청 순서",
                    "필수 과목부터 신청하는 순서", "신청 창에 맞춘 순서")
    for i in range(10):
        credit = (6, 9, 12, 9, 12)[i % 5]
        yield Case("first_year", "P01" if i < 5 else "P02",
                   f"{CURRENT} 1학년 선착순 수강신청 전략 부탁해. {entry_frames[i%5]}를 {credit}학점 목표로 보고 싶어.",
                   "first_year", "registration_strategy", {"term": CURRENT, "target": credit}, "freshman_order")

    mileage_frames = ("배분 뒤 남는 점수도 확인", "과목별 상한 포함", "필수 시간표 조건을 우선", "다른 선택지도 계산",
                      "점수 배분의 이유도 보여 줘")
    for i in range(15):
        day = (i + 1) % 5
        credit = (9, 12, 15)[i % 3]
        yield Case("mileage", PROFILES[2 + i % 4].code,
                   f"{CURRENT} {DAYS[day]}요일 공강에 {credit}학점 수강 마일리지 {36+i}점 배분해. {mileage_frames[i%5]}.",
                   "mileage_strategy", "registration_strategy",
                   {"term": CURRENT, "free_days": [day], "target": credit, "minimum": 6}, "mileage_valid")

    for i in range(15):
        day = (i + 2) % 5
        text = (f"2028-2까지 졸업할 과목을 여러 학기에 나눠 담고 {DAYS[day]}요일 공강 시간표도 비교해 줘."
                if i < 10 else f"2028-2 졸업 로드맵과 이번 학기 {DAYS[day]}요일 공강 시간표도 보고 싶어.")
        yield Case("combined", PROFILES[2 + i % 7].code, text + f" 목표 {(6,9,12)[i%3]}학점.",
                   "roadmap", "generate_roadmap", {"term": CURRENT, "target_term": HORIZON,
                    "target": (6,9,12)[i%3], "maximum": 18, "free_days": [day]}, "scoped_both")

    for i, profile in enumerate(PROFILES[2:7]):
        yield Case("rule_link", profile.code,
                   f"내 {profile.cohort}학번 졸업에 부족한 요건을 공식 근거와 함께 확인하고 {HORIZON} 로드맵 부탁해.",
                   "roadmap", "generate_roadmap", {"term": CURRENT, "target_term": HORIZON, "maximum": 18},
                   "roadmap_with_evidence")


def uncertainty_cases():
    checks = (
        "어떤 공식 근거를 확인해야 해?", "조건을 임의로 풀지 마.", "확인되지 않은 정보는 구분해 줘.",
        "다음에 확인할 일을 알려 줘.", "과목을 확정할 수 있는지 먼저 설명해 줘.",
        "기존 조건을 보존하고 확인해 줘.", "가능한 범위도 함께 알려 줘.", "확정할 자료가 있는 부분만 보여 줘.",
        "실제 등록 결과도 알 수 있어?", "확인해야 할 항목을 구체적으로 알려 주세요.",
    )
    for i, tail in enumerate(checks):
        yield Case("missing_profile", None, f"{CURRENT} {DAYS[i%5]}요일 공강 개인 시간표를 생성해 줘. {tail}",
                   "timetable", "generate_timetable", {"term": CURRENT}, "needs_profile")
        yield Case("unknown_eligibility", PROFILES[2+i%7].code,
                   f"{CURRENT} 신촌 {(6,9,12)[i%3]}학점 시간표에서 신청 자격을 확인해 줘. {tail}",
                   "timetable", "generate_timetable", {"term": CURRENT,"maximum": 18}, "unknown_not_clear")
        yield Case("future_catalogue", PROFILES[2+i%7].code,
                   f"2027-1 {(6,9,12)[i%3]}학점 확정 분반 시간표 부탁해. {tail}",
                   "timetable", "generate_timetable", {"term": "2027-1"}, "official_unavailable")
        yield Case("conflicting_constraints", PROFILES[2+i%7].code,
                   f"{CURRENT} 시간표에서 ECO3121은 꼭 포함하고 사용자 공강 조건을 모두 유지해. {tail}",
                   "timetable", "generate_timetable",
                   {"term": CURRENT, "minimum": 3, "required": ["ECO3121"], "free_days": list(range(7))},
                   "safe_infeasible")
        yield Case("unobserved_allocation", PROFILES[2+i%4].code,
                   f"{CURRENT} 마일리지 {(36+i)}점 배분하고 실제 선발 결과도 알려 줘. {tail}",
                   "mileage_strategy", "registration_strategy", {"term": CURRENT, "target": 9},
                   "allocation_unknown")
