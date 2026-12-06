"""Interpret a turn while retaining the existing typed academic conversation state."""

import re
from dataclasses import dataclass

from apps.api.academic_chat import (
    DAYS,
    PLAN_ACTIONS,
    ROADMAP_TARGET,
    TERM,
    Context,
    classify_request,
    current_term,
    mileage_codes,
    next_term,
    updated_context,
)
from apps.api.roadmap_personalization import (
    NEGATED_DO,
    OPTIONAL,
    QUOTED_COMMAND,
    WEEKDAY_RELEASE,
)
from apps.api.semantic_request import (
    CANCEL_NEGATION,
    PERMIT_CLASS,
    PLAN_DESCRIPTOR,
    Mode,
    Role,
    clock_bound,
    clock_bounds,
    course_preserve_relation,
    course_release_relation,
    interpret,
    unscoped_weekday_target,
    weekday_replacement,
)

REGISTRATION_GOAL = re.compile(r"수강\s*신청.{0,22}(?:전략|어떻게|순서|실패|계획)|"
                               r"(?:등록|신청).{0,12}실패|어떻게.{0,12}신청|신청해야|"
                               r"마일리지.{0,18}(?:배분|재배분|고정|사용)")
SCHEDULE_GOAL = re.compile(r"시간표|공강|등교일|교시|(?:오전|야간|오후).{0,12}(?:수업|제외)")
AUDIT_GOAL = re.compile(r"졸업.{0,22}(?:부족|남았|남은|진단|충족|요건에?\s*맞)|(?:부족|남은).{0,14}졸업")
CREDIT_GOAL = re.compile(r"GPA|평(?:량)?\s*점\s*평균|평량평균|평점|취득\s*학점|몇\s*학점\s*(?:들었|땄)|현재\s*학점", re.IGNORECASE)
TARGET_GPA = re.compile(r"목표\s*(?:(?:누적|평균)\s*)?(?:GPA|평점)", re.IGNORECASE)
ROADMAP_GOAL = re.compile(r"로드맵|학기별.{0,18}(?:과목|수강|계획)|졸업할\s*때까지")
CONTINUATION = re.compile(r"조건|공강|재최적화|다시|유지|고정|가중치|우선|취소|제외|포함|분반|성공|실패|해제|"
                          r"재배분|기존보다|상관\s*없|그대로|그것|그 과목|제한.{0,8}풀|늘려|줄여")
SOFT = re.compile(r"가급적|가능하면|되도록|선호|최대한")
REMOVE = re.compile(r"없애|해제|취소|풀(?:고|어|면)|상관\s*없|필요(?:는|가)?\s*없|필수가\s*아니|"
                    r"조건.{0,7}빼\s*줘|제외하지\s*말")
COURSE_ROLE = re.compile(r"포함|필수|꼭|반드시|제외|희망|선호|고정|최소|빠지면\s*안")
MILEAGE_POINT = re.compile(r"(?<!\d)(\d{1,2})\s*(?:마일리지|점)")
ACADEMIC_RECOMMENDATION = re.compile(r"강의|수업|수강|교수|과목|분반|전공|교양|팀플|과제|시험|학점")
DAY_ABBREVIATION = re.compile(r"(?<![가-힣])([월화수목금토일])공(?=$|[^가-힣]|은|는|을|를|으?로|만|도)")
AMBIGUOUS_EDIT = re.compile(r"(?:^|[,.!?])\s*(?:그(?:것|거)(?:만|은|는|을|를)?\s*(?:빼|삭제|제외)|"
                            r"그 과목 말고 다른 분반|(?:그 조건.{0,14})?처음 조건.{0,10}돌아)")
LINKED_ROADMAP = re.compile(r"(?:활성|저장한|저장된|현재|기존|내)\s*(?:졸업\s*)?(?:로드맵|계획)|로드맵(?:에서|의|에 있는|을 기준)")
SAVED_PLAN_VIEW = re.compile(
    rf"(?:저장(?:된|한|해\s*둔)|활성|채택한|기존)\s*(?:내\s*)?{PLAN_DESCRIPTOR}(?:로드맵|계획)"
    r"(?:을|를|은|는)?\s*(?:읽어|불러|조회|보여|열어)"
)
DAY_OPPOSED = re.compile(r"공강.{0,10}(?:싫|원하지\s*않|안\s*좋)")
CREDIT_COMPARISON = re.compile(r"B0[12]|(?:포탈|포털).{0,12}(?:학적|학점|GPA|평점).{0,12}(?:비교|대조)", re.IGNORECASE)
ENROLLMENT_READ = re.compile(r"알려|보여|조회|확인|보고\s*싶|볼\s*수|정리해|뭐|목록|내역|명단")
ENROLLMENT_OBJECT = re.compile(r"과목|수업|목록|명단|내역")
CURRENT_ENROLLMENT = re.compile(r"수강\s*중|듣고\s*있|(?:요즘|현재|지금|이번\s*학기).{0,12}(?:듣는|수강\s*내역)")
CURRENT_ENROLLMENT_TERM = re.compile(r"이번\s*학기|현재|지금|요즘")
COMPLETED_ENROLLMENT = re.compile(r"이수(?:한|했|완료)|수강(?:했던|했)|들었던|끝낸")
APPLIED_ENROLLMENT = re.compile(r"신청(?:한|했)|등록(?:한|했)|수강한")
ENROLLMENT_REFERENCE = re.compile(r"^(?:참고(?:용)?(?:으로)?\s*(?:학기|과목|학정\s*번호|코드)|메모)\b")
ENROLLMENT_AS_OF = re.compile(rf"{TERM.pattern}\s*기준")
RELATIVE_CREDITS = re.compile(r"(?:기존|현재|지금)(?:보다|에서)?\s*(\d{1,2}(?:\.\d)?)\s*학점(?:만)?\s*"
                              r"(늘|높|추가|줄|낮)")


@dataclass(frozen=True)
class EnrollmentRead:
    scope: str
    term: str | None


@dataclass(frozen=True)
class RequestIntents:
    primary: str
    secondary: tuple[str, ...] = ()
    needs: tuple[str, ...] = ()
    linked_roadmap: bool = False
    hypothetical: bool = False
    enrollment: EnrollmentRead | None = None


def enrollment_request(meaning, *, today=None):
    reads = set()
    for part in meaning.clauses:
        clause = part.text
        if (part.role != Role.REQUEST or ENROLLMENT_REFERENCE.search(clause)
                or ROADMAP_GOAL.search(clause) or SCHEDULE_GOAL.search(clause) or REGISTRATION_GOAL.search(clause)
                or not ENROLLMENT_OBJECT.search(clause) or not ENROLLMENT_READ.search(clause)):
            continue
        terms = {f"{match[1]}-{match[2]}" for match in TERM.finditer(clause)}
        relative_term = resolve_term(clause, Context(), today=today)
        if relative_term:
            terms.add(relative_term)
        if COMPLETED_ENROLLMENT.search(clause):
            scope = "completed"
        elif CURRENT_ENROLLMENT.search(clause):
            scope = "current"
            if not terms or CURRENT_ENROLLMENT_TERM.search(clause) and not ENROLLMENT_AS_OF.search(clause):
                terms.add(current_term(today))
        elif APPLIED_ENROLLMENT.search(clause) and terms:
            scope = "requested_term"
        else:
            continue
        if len(terms) > 1:
            return RequestIntents("student_records", needs=("enrollment_term_conflict",))
        reads.add(EnrollmentRead(scope, next(iter(terms), None)))
    if len(reads) > 1:
        return RequestIntents("student_records", needs=("enrollment_term_conflict",))
    if reads:
        return RequestIntents("student_records", enrollment=reads.pop())
    return None


def choose_intents(message, legacy, previous):
    old = classify_request(message, legacy["intent"], previous)
    if old in {"blocked", "save"}:
        return old, ()
    if LINKED_ROADMAP.search(message) and re.search(r"시간표|수강\s*신청\s*전략|마일리지\s*배분", message):
        if REGISTRATION_GOAL.search(message):
            return "mileage_strategy", ("timetable",)
        if "시간표" in message:
            return "timetable", ()
    if old in {"roadmap_current", "roadmap_conditions", "roadmap_refine", "roadmap_compare", "roadmap_choose"}:
        return old, ()
    if SAVED_PLAN_VIEW.search(message):
        return "roadmap_current", ()
    if CREDIT_COMPARISON.search(message):
        return "credit_comparison", ()
    if re.search(r"전공(?:만|에서|의)?(?:\s*계산한|\s*산입)?\s*(?:GPA|평점)", message, re.IGNORECASE):
        return "major_credit", ()
    if re.search(r"학기별.{0,5}(?:GPA|평점|취득학점)", message, re.IGNORECASE):
        return "term_credit", ()
    if TARGET_GPA.search(message):
        return "credit_goal", ()
    if re.search(r"수강\s*변경.{0,30}순번.{0,10}초기화", message):
        return "registration", ()
    official_rules = (re.search(r"학번", message) and re.search(r"요건|기준|필수|규정", message)
                      and re.search(r"공식|학칙", message)
                      and not re.search(r"내\s|부족|남은|시간표|로드맵", message))
    if official_rules or old == "unknown" and re.search(r"학사\s*규정|학칙", message):
        return "rules", ()
    if "공식" in message and re.search(r"대기\s*(?:순번|번호)|선착순.{0,10}(?:안내|기준|규칙)", message):
        return "registration", ()
    if mileage_codes(message) and re.search(r"과거|지난\s*학기|작년|이전\s*학기|20\d{2}", message) and re.search(
        r"신청.{0,8}경쟁|경쟁률|지원.{0,8}경쟁", message
    ) and not REGISTRATION_GOAL.search(message):
        return "mileage_history", ()
    if re.search(r"(?:단일|이중|제2|부)\s*전공.{0,20}(?:이수|필수|요건|학점)", message) and re.search(
        r"공식|규정|기준|학번", message
    ) and not re.search(r"내 (?:현재 |확정 )?(?:졸업|학점|이수)|로드맵|시간표", message):
        return "rules", ()
    if message.strip(" .?!") == "추천":
        return "unknown", ()
    if (old == "recommendation" and not previous.action and not ACADEMIC_RECOMMENDATION.search(message)
            and not mileage_codes(message)):
        return "unknown", ()
    registration = bool(REGISTRATION_GOAL.search(message))
    declared_freshman = bool(re.search(r"신입생|(?<!\d)1\s*학년", message))
    schedule = bool(SCHEDULE_GOAL.search(message))
    wants_review = bool(re.search(r"학점\s*잘|강의평|교수.{0,12}추천|평가\s*가중치", message))
    audit = bool(AUDIT_GOAL.search(message)) and (old not in {"rules", "registration"} or
                                                   bool(re.search(r"내\s|부족|맞춰|맞게", message)))
    credit = bool(CREDIT_GOAL.search(message))
    roadmap = bool(ROADMAP_GOAL.search(message))
    registration_edit = (
        previous.action in {"mileage_strategy", "freshman"} and bool(CONTINUATION.search(message))
        and not (old == "timetable" and TERM.search(message) and "시간표" in message)
        and old not in {"capacity", "rules", "registration", "mileage_history", "credit", "graduation", "roadmap", "review"}
    )
    planning_edit = previous.action in {"timetable", "roadmap"} and old in {"unknown", "course", "recommendation"} and (
        re.search(r"제한.{0,8}(?:풀|해제|취소)|분반.{0,7}(?:변경|교체)|공강.{0,8}(?:해제|취소|유지)", message)
        or mileage_codes(message) and re.search(r"포함|필수|꼭 넣|제외|희망|선호", message)
    )
    if declared_freshman and (registration or re.search(r"신청.{0,10}순서", message)) and "정원" not in message:
        primary = "first_year"
    elif "경쟁" in message and "분반" in message and not registration:
        primary = "competition_compare"
    elif registration and (old not in {"mileage_history", "capacity", "registration"}
                           or schedule or credit or wants_review or "실패" in message
                           or re.search(r"\d\s*학점", message)):
        primary = "mileage_strategy"
    elif registration_edit or planning_edit:
        primary = previous.action
    elif roadmap:
        primary = "roadmap"
    elif re.search(r"과목.{0,12}추천|추천.{0,12}과목", message) and re.search(r"전공|교양|부족|관심|분야", message):
        primary = "recommendation"
    elif schedule and old in {"recommendation", "review", "timetable", "unknown", "search", "course"}:
        primary = "timetable"
    elif credit and audit:
        primary = "graduation"
    elif credit and not wants_review and not re.search(r"가중치|추천", message):
        primary = "credit"
    elif old in {"unknown", "course"} and re.search(r"강의평|리뷰|평가 후기|팀플 평가", message):
        primary = "review"
    elif old == "unknown" and re.search(r"학사편입.*이수|이중전공.*요건", message):
        primary = "rules"
    else:
        primary = old
    secondary = []
    if credit and primary in {"graduation", "roadmap", "timetable", "mileage_strategy"}:
        secondary.append("credit")
    if audit and primary in {"credit", "roadmap", "timetable", "mileage_strategy", "recommendation"}:
        secondary.append("graduation")
    if wants_review and primary in {"timetable", "mileage_strategy"}:
        secondary.append("recommendation")
    if primary == "roadmap" and re.search(r"추천.{0,12}과목|과목.{0,12}추천", message):
        secondary.append("recommendation")
    return primary, tuple(secondary)


def resolve_term(message, state, *, today=None):
    year = int(current_term(today)[:4])
    explicit = re.search(r"(?<!\d)(내년|올해|작년|\d{4}\s*(?:학년도|년)?)\s*[- ]?\s*([12])\s*학기", message)
    if explicit:
        label = explicit[1]
        return f"{(year + {'내년': 1, '올해': 0, '작년': -1}[label]) if label in {'내년', '올해', '작년'} else int(label[:4])}-{explicit[2]}"
    if "다다음 학기" in message:
        return next_term(next_term(current_term(today)))
    if re.search(r"(?<!\d)20\d{2}\s*-\s*[12](?!\d)", message) and state.term is not None:
        return state.term
    if "다음 학기" in message:
        return next_term(current_term(today))
    if "이번 학기" in message:
        return current_term(today)
    if "지난 학기" in message:
        this_year, half = map(int, current_term(today).split("-"))
        return f"{this_year if half == 2 else this_year - 1}-{3 - half}"
    return state.term


def _apply_day_phrase(values, clause, previous):
    if switch := weekday_replacement(clause):
        for field in ("free_days", "mileage_soft_days"):
            values[field].discard(switch[0])
        clause = f"{DAYS[switch[1]]}요일 공강"
    elif (target := unscoped_weekday_target(clause)) is not None:
        for field in ("free_days", "mileage_soft_days"):
            values[field].difference_update(getattr(previous, field))
        clause = f"{DAYS[target]}요일 공강"
    interval = re.search(r"([월화수목금토일])요일부터\s*([월화수목금토일])요일까지", clause)
    days = {DAYS.index(day) for day in re.findall(r"([월화수목금토일])요일", clause)}
    if interval and DAYS.index(interval[1]) <= DAYS.index(interval[2]):
        days.update(range(DAYS.index(interval[1]), DAYS.index(interval[2]) + 1))
    if not days or not (re.search(r"공강|비워|안 돼|제외", clause) or PERMIT_CLASS.search(clause)) or re.search(r"포기하면|완화하면", clause):
        return
    if PERMIT_CLASS.search(clause) or WEEKDAY_RELEASE.search(clause) or REMOVE.search(clause) and not re.search(r"요일(?:은|는|을|를)?\s*(?:빼|제외)", clause):
        values["free_days"].difference_update(days)
        values["mileage_soft_days"].difference_update(days)
    elif SOFT.search(clause) and not re.search(r"유지|그대로", clause):
        values["mileage_soft_days"].update(days - previous.free_days)
        values["mileage_soft_days"].difference_update(days & previous.free_days)
        values["free_days"].difference_update(days - previous.free_days)
        values["free_days"].update(days & previous.free_days)
    elif re.search(r"유지|그대로", clause):
        values["free_days"].update(days & previous.free_days)
        values["mileage_soft_days"].update(days & previous.mileage_soft_days)
    elif re.search(r"요일(?:으)?로\s*공강\s*(?:변경|바꿔)", clause):
        values["free_days"] = days
        values["mileage_soft_days"].difference_update(days)
    else:
        values["free_days"].update(days)
        values["mileage_soft_days"].difference_update(days)


def _apply_course_phrase(values, clause, previous):
    codes = set(mileage_codes(clause))
    release = course_release_relation(clause)
    preserve = course_preserve_relation(clause)
    if not codes or not (release or preserve or COURSE_ROLE.search(clause)):
        return
    points = MILEAGE_POINT.search(clause)
    relations = {"excluded": "excluded", "required": "required", "preferred": "preferred_courses"}
    if release in relations or preserve in relations:
        for relation, field in relations.items():
            values[field].difference_update(codes)
            if release != relation:
                values[field].update(getattr(previous, field) & codes)
    elif re.search(rf"필수가\s*아니|필수.{{0,8}}(?:제외|해제|취소|{NEGATED_DO})|"
                   rf"(?:필수|반드시).*(?:{OPTIONAL}|듣지 않아도)", clause) or re.search(OPTIONAL, clause):
        values["required"].difference_update(codes)
    elif "고정" in clause and REMOVE.search(clause):
        for code in codes:
            values["mileage_locks"].pop(code, None)
    elif points and len(codes) == 1 and 1 <= int(points[1]) <= 36:
        code = next(iter(codes))
        if "최소" in clause or "이상" in clause:
            values["mileage_floors"][code] = int(points[1])
        elif re.search(r"고정|넣고|넣어|배분", clause):
            values["mileage_locks"][code] = int(points[1])
    elif re.search(r"제외|넣지\s*(?:말|마|않)|듣지\s*(?:말|마)", clause):
        values["excluded"].update(codes)
        values["required"].difference_update(codes)
    elif SOFT.search(clause):
        values["preferred_courses"].update(codes)
        values["required"].difference_update(codes - previous.required)
    elif re.search(r"포함|꼭|필수|반드시|빠지면\s*안", clause):
        values["required"].update(codes)
        values["excluded"].difference_update(codes)
    elif re.search(r"희망|선호", clause):
        values["preferred_courses"].update(codes)


def apply_conditions(message, state, previous, meaning=None):
    values = state.model_dump()
    clauses = (meaning or interpret(message)).clauses
    for part in clauses:
        if part.role != Role.REQUEST:
            continue
        clause = part.text
        _apply_day_phrase(values, clause, previous)
        _apply_course_phrase(values, clause, previous)
        bounds = clock_bounds(clause)
        if bounds:
            for field in ("morning", "evening", "exclude_afternoon", "mileage_soft_morning", "mileage_soft_evening"):
                values[field] = getattr(previous, field)
            if part.strength != "SOFT" and not re.search(OPTIONAL, clause):
                for field, minute in bounds:
                    values[field] = minute
        else:
            for word, hard, soft in (("오전", "morning", "mileage_soft_morning"),
                                     ("야간", "evening", "mileage_soft_evening")):
                if word not in clause:
                    continue
                if REMOVE.search(clause):
                    values[hard] = values[soft] = False
                elif re.search(r"피하|피해|제외|빼|없이", clause):
                    soft_requested = bool(SOFT.search(clause))
                    values[hard] = getattr(previous, hard) or not soft_requested
                    values[soft] = soft_requested and not values[hard]
            if "오후" in clause and re.search(r"제외|빼|없이", clause) and not SOFT.search(clause):
                values["exclude_afternoon"] = not REMOVE.search(clause)
        instructor = re.search(r"(?<![가-힣])([가-힣]{2,5})\s*교수(?:님)?(?:은|는|을|를)?"
                               r"\s*(?:위주|선호|제외|빼)", clause)
        if instructor:
            field = "excluded_instructors" if re.search(r"제외|빼", instructor[0]) else "preferred_instructors"
            values[field].add(instructor[1])
        for word, field, maximum in (("휴식", "minimum_break", 180), ("이동", "travel_minutes", 240)):
            limit = re.search(word + r".{0,10}?(\d{1,3})\s*분", clause)
            if limit and 1 <= int(limit[1]) <= maximum:
                values[field] = int(limit[1])
    exact = re.search(r"(?:정확히|딱)\s*(\d{1,2}(?:\.\d)?)\s*학점|(\d{1,2}(?:\.\d)?)\s*학점\s*(?:정확히|딱)", message)
    if exact:
        amount = float(exact[1] or exact[2])
        values.update(minimum=amount, target=amount, maximum=amount)
    if re.search(r"(?:캠퍼스\s*제한|(?:신촌|국제캠)(?:만|\s*제한)).{0,8}(?:해제|취소|없애|풀어|풀고)|양\s*캠퍼스", message):
        values["campus"] = None
    if re.search(r"시간표 조건 없이|(?:시간표|시간)\s*(?:제약|조건|제한)(?:을|를)?\s*(?:전부|모두|전체)\s*(?:해제|취소|없애)", message):
        values.update(free_days=set(), mileage_soft_days=set(), morning=False, evening=False,
                      earliest_start=None, latest_end=None, mileage_soft_morning=False, mileage_soft_evening=False, campus=None,
                      exclude_afternoon=False, mileage_attendance_limit=None, mileage_minimize_attendance=False,
                      minimum_break=0, travel_minutes=None)
    elif re.search(r"공강\s*(?:조건을?\s*)?(?:전체|모두|전부)\s*(?:해제|취소|없애)", message):
        values.update(free_days=set(), mileage_soft_days=set())
    if "대체과목" in message and re.search(r"허용|가능|괜찮", message):
        values["allow_substitutions"] = True
    priority = re.search(r"(공강|오전|등교일|교수|희망\s*과목|빈교시).{0,8}(?:우선순위|최우선|가장\s*중요)", message)
    if priority:
        keys = {"공강": "free_days", "오전": "hours", "등교일": "attendance", "교수": "instructors",
                "희망과목": "courses", "빈교시": "gaps"}
        key = keys[re.sub(r"\s", "", priority[1])]
        values["priorities"] = (key, *(name for name in values["priorities"] if name != key))
    budget = re.search(r"마일리지\s*(?:가용|남은|총)?\s*(\d{1,2})점|(\d{1,2})점\s*(?:만|까지)\s*(?:쓰|사용|배분)", message)
    if budget and int(budget[1] or budget[2]) <= 72:
        values["mileage_budget"] = int(budget[1] or budget[2])
    if re.search(r"신입생|(?<!\d)1\s*학년", message):
        values.update(registration_entry="first_entry", freshman_year=1, mileage_year=1)
    if re.search(r"일반\s*재학생|(?:[2-4])\s*학년\s*재학생", message):
        values["registration_entry"] = "regular"
    for keyword, entry in (("복학", "returning"), ("편입", "transfer"), ("우선 신청 대상", "priority")):
        if keyword in message and not re.search(keyword + r".{0,6}(?:아니|제외)", message):
            values["registration_entry"] = entry
    cohort = re.search(r"(?<!\d)(20\d{2}|\d{2})\s*학번", message)
    if cohort and values["registration_entry"] == "first_entry":
        values["declared_cohort"] = int(cohort[1]) + (2000 if len(cohort[1]) == 2 else 0)
    return Context.model_validate(values)


def analyze_request(message, legacy, previous, *, today=None, meaning=None):
    meaning = meaning or interpret(message)
    message = DAY_ABBREVIATION.sub(r"\g<1>요일 공강", meaning.active or meaning.normalized)
    if legacy["intent"] == "blocked":
        return RequestIntents("blocked"), previous
    if not meaning.active and any(part.role == Role.DEFER for part in meaning.clauses):
        return RequestIntents("unknown", needs=("deferred_action",)), previous
    if meaning.mode == Mode.HYPOTHETICAL:
        options = [part for part in meaning.clauses if part.role == Role.HYPOTHESIS]
        if len(options) == 1 and len(options[0].codes) == 1 and re.search(r"빼면|제외하면", options[0].text):
            return RequestIntents("roadmap_refine", hypothetical=True), previous
        return RequestIntents("roadmap_compare", needs=("hypothetical_scope",), hypothetical=True), previous
    if any(part.role == Role.QUOTATION for part in meaning.clauses) or QUOTED_COMMAND.search(message):
        return RequestIntents("unknown", needs=("quoted_condition",)), previous

    if legacy["intent"] == "save" and meaning.mode != Mode.SAVE:
        legacy = legacy | {"intent": "unknown"}
    if meaning.mode == Mode.SAVE:
        return RequestIntents("save"), previous
    primary, secondary = choose_intents(message, legacy, previous)
    if primary in {"blocked", "save"}:
        return RequestIntents(primary), previous
    if enrollment := enrollment_request(meaning, today=today):
        return enrollment, previous
    if primary == "roadmap" and meaning.compound_schedule and "timetable" not in secondary:
        secondary = (*secondary, "timetable")
    linked = primary in {"timetable", "mileage_strategy"} and bool(meaning.saved_reference or LINKED_ROADMAP.search(message))
    action = "freshman" if primary == "first_year" else primary
    regular_planning = action in PLAN_ACTIONS
    if regular_planning and DAY_OPPOSED.search(message) and not WEEKDAY_RELEASE.search(message):
        return RequestIntents(primary, secondary, ("ambiguous_weekday_preference",), linked), previous
    if regular_planning:
        if AMBIGUOUS_EDIT.search(message) or CANCEL_NEGATION.search(message):
            return RequestIntents(primary, secondary, ("ambiguous_edit",)), previous
        if len(previous.free_days | previous.mileage_soft_days) > 1 and any(
            unscoped_weekday_target(part.text) is not None for part in meaning.clauses if part.role == Role.REQUEST
        ):
            return RequestIntents(primary, secondary, ("identify_weekday_replacement_source",), linked), previous
        # Planning turns share conditions. Only an explicit reset discards them.
        reset = bool(re.search(r"전체\s*조건\s*초기화|처음부터\s*다시", message))
        basis = Context() if reset else previous
        if basis.action and action != basis.action:
            basis = basis.model_copy(update={"action": action})
        resolved = updated_context(message, action, basis, legacy, carry_forward=not reset)
        if resolved.term is None and action in {"mileage_strategy", "timetable", "freshman", "roadmap", "recommendation"}:
            resolved = resolved.model_copy(update={"term": current_term(today)})
        labelled = ROADMAP_TARGET.search(message) if action == "roadmap" else None
        term_text = message[:labelled.start()] + " " + message[labelled.end():] if labelled else message
        term = resolve_term(term_text, resolved, today=today)
        if term != previous.term:
            resolved = resolved.model_copy(update={"term": term, "mileage_sections": {}, "mileage_held": set(),
                                                   "mileage_locks": {}, "mileage_floors": {}, "mileage_budget": None,
                                                   "freshman_sections": {}, "freshman_order": [],
                                                   "freshman_held": set(), "freshman_failed": set()})
        state = apply_conditions(message, resolved, basis, meaning)
        if action != "roadmap" and any(part.role == Role.REQUEST and part.strength == "SOFT" and clock_bound(part.text)
                                       for part in meaning.clauses):
            return RequestIntents(primary, secondary, ("unsupported_soft_clock",), linked), previous
        if relative := RELATIVE_CREDITS.search(message):
            if basis.target is None:
                return RequestIntents(primary, secondary, ("missing_credit_base",)), previous
            target = basis.target + float(relative[1]) * (-1 if relative[2] in {"줄", "낮"} else 1)
            if not 0 <= target <= 30:
                return RequestIntents(primary, secondary, ("target_credit_conflict",)), previous
            limits = {"minimum": target, "maximum": target} if basis.minimum == basis.target == basis.maximum else {}
            state = state.model_copy(update={"target": target, **limits})
    elif primary == "competition_compare":
        match = TERM.search(message)
        state = previous.model_copy(update={"term": f"{match[1]}-{match[2]}" if match else
                                            resolve_term(message, previous, today=today) or current_term(today)})
    else:
        state = previous
    needs = []
    if regular_planning:
        if state.maximum is not None and state.minimum is not None and state.minimum > state.maximum:
            needs.append("credit_bounds_conflict")
        if (state.target is not None and state.maximum is not None and state.target > state.maximum
                or state.target is not None and state.minimum is not None and state.target < state.minimum):
            needs.append("target_credit_conflict")
        if state.morning and state.exclude_afternoon or (
            state.earliest_start is not None and state.latest_end is not None and state.earliest_start >= state.latest_end
        ):
            needs.append("hours_conflict")
        if state.required & state.excluded:
            needs.append("course_constraints_conflict")
    return RequestIntents(primary, secondary, tuple(needs), linked), previous if needs else state
