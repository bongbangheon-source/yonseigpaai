"""Resolve Korean request scope before choosing tools or changing planning constraints."""

import re
from dataclasses import dataclass, replace
from enum import StrEnum
from unicodedata import normalize


class Role(StrEnum):
    REQUEST = "request"
    BACKGROUND = "background"
    PRESERVE = "preserve"
    REFERENCE = "reference"
    QUOTATION = "quotation"
    HYPOTHESIS = "hypothesis"
    DEFER = "defer"


class Mode(StrEnum):
    REQUEST = "request"
    READ = "read"
    PREVIEW = "preview"
    SAVE = "save"
    SELECT = "select"
    HYPOTHETICAL = "hypothetical"


# Parse complete phrases. Unknown clauses containing a possible academic requirement stay actionable.
SOFT = re.compile(r"가능하면|되도록|가급적|되면\s*좋|했으면\s*좋|싶|선호")
HARD = re.compile(r"무조건|절대|반드시|필수|정확히|최대|최소|이하여야|이상이어야")
CODE = re.compile(r"(?<![A-Za-z0-9])[A-Z]{3}[0-9]{4}(?![A-Za-z0-9])", re.ASCII | re.IGNORECASE)
PLAN_DESCRIPTOR = r"(?:(?:장기|학기별|졸업|수강|개인별)\s*)*"
PLAN = rf"{PLAN_DESCRIPTOR}(?:로드맵|계획|대안)"
SAVED = re.compile(rf"(?:저장(?:한|했던|된|해\s*둔)|기존|활성|채택한|현재)\s*(?:\S+\s+)?{PLAN}")
SAVE = re.compile(r"저장\s*(?:해|해주세요|해줘|해\s*줘|할래|하고\s*싶|하자|하겠|합시다)(?!\s*(?:둔|놓은))")
NO_SAVE = re.compile(r"저장\s*(?:은\s*)?(?:하지\s*(?:마|말|않)|안\s*해|없이|보류|나중에)")
SELECT = re.compile(r"채택|활성화|되돌아|복원|돌아가고\s*싶|대안.{0,12}(?:으로\s*변경|선택해|선택하고)")
QUESTION = re.compile(r"알려|보여|조회|비교|설명|궁금|확인|볼\s*수|뭐|어떻게|되는지|달라지|가능\?")
COUNTERFACTUAL = re.compile(
    r"(?:만약|가정(?:으로|하면)|(?:빼|제외하|넣으|선택하|바꾸|없애|들이|듣는다면|듣는다고\s*하면)"
    r"(?:면|다면|했을\s*때)?).{0,40}(?:어떻게|달라|밀리|늦어|되는지|되는지|가능한지|가능\?|영향|검토|확인)"
)
QUOTED = re.compile(r'''["'“‘「『][^"'”’」』]{1,480}["'”’」』]\s*(?:라(?:고|는)|이?란|예시|뜻|문구|말)''')
PRESERVE = re.compile(
    r"(?:일단\s*|우선\s*)?(?:다른|나머지|기존|이전)(?:\s*조건|\s*항목| 건)?(?:은|는|을|이)?\s*"
    r"(?:그대로(?:\s*(?:유지|보존|둬|두고|두세요)(?:해\s*(?:줘|주세요)|요)?)?|"
    r"(?:우선\s*)?(?:유지|보존)해\s*(?:줘|주세요)|지금처럼\s*(?:가죠|가요|유지)(?:\s*주세요)?)"
)
BACKGROUND = (
    re.compile(r"(?:일단\s*|지금\s*|이번에\s*)?(?:진로|개인|시간|전체|졸업|학사|저장된)?"
               r"\s*(?:계획|조건|항목)\s*(?:이|에서|부터)?\s*(?:좀\s*)?"
               r"(?:바뀌었는데요|수정할게|수정|하나만|으로 시작할게|으로 시작할게요)"),
    re.compile(r"(?:졸업\s*|기존\s*)?계획에서\s*(?:이\s*)?조건\s*하나만"),
    re.compile(r"(?:이번에?\s*|지금\s*)?(?:반영할\s*조건|검토할\s*사항|확인할\s*게)"
               r"(?:은\s*이거야|\s*하나\s*(?:있어|있어요)|\s*있어요)"),
    re.compile(r"(?:아\s*|일단\s*)?정정할게(?:요)?|아\s*잠깐|부탁인데|꼭\s*부탁인데"),
    re.compile(r"기존\s*계획에서\s*한\s*가지만\s*물어볼게요"),
    re.compile(r"(?:선택지|대안|후보|가능성)(?:를|을)?\s*(?:다시\s*)?(?:열|살펴보|검토하|정리하)\s*ㄹ?게(?:요)?"),
)
PAST_STATE = re.compile(
    r"^(?:지난번(?:엔|에는)?|저번(?:엔|에는)?|예전(?:엔|에는)?|전에는|기존에는|원래는)\s+"
    r".+?(?:뺐|넣었|뒀|했|됐|들었|있었|없었|이었)(?:었)?(?:어(?:요)?|는데(?:요)?|습니다|다)$"
)
PAST_PERFECT = re.compile(
    r"(?:선호|필수|제외|고정|수강|포함|조건|제한).{0,40}"
    r"(?:뒀었|했었|들었었|빠졌었)(?:어(?:요)?|습니다|는데(?:요)?|다)$"
)
DEFER = re.compile(
    r"(?:결과\s*보고\s*(?:나서)?\s*더\s*물어볼게|"
    r"(?:시간표|세부\s*내역)\s*(?:얘긴|얘기는|은)?\s*(?:나중에|다음에)(?:\s*볼게요)?|먼저\s*결과만)"
)
DEFERRED_ACTION = re.compile(
    r"(?:(?:수강|등록|분반|조건|로드맵|계획|시간표|대안)\s+){0,3}"
    r"(?:확정|저장|변경|수정|재계산|재설계|재최적화|활성화|채택|복원|선택|(?:새로\s*)?만들기)"
    r"(?:하기)?(?:은|는|을|를)?\s*(?:다음에|나중에|이따가)"
    r"(?:\s*(?:할게|할래|하겠어|하겠습니다|요청할게|진행할게)(?:요)?)?"
)
SEPARATOR = re.compile(
    r'''(?P<quote>["'“‘「『][^"'”’」』]{1,480}["'”’」』])|(?P<split>[;!?？\r\n]+|(?<!\d)\.|\.(?!\d)|,\s*)|'''
    r"(?P<connect>(?:하고|하되|(?<!까)지만|하더라도|넣고|넣되|듣고|듣되|싶고|빼고|풀고|옮기고|바꾸고|끝내고|마치고|두고|"
    r"되고|되지만|유지해\s*주고|말고)\s+)"
    r"(?=(?:기존\s+|이번\s+)?(?:[A-Z]{3}\d{4}|계절|막학기|마지막|다음\s*학기|[월화수목금토](?:요일|공강)|"
    r"신촌|송도|국제|매\s*학기|최대|최소|절대로|학점|금융|데이터|오전|오후|평가|졸업|[0-9]{1,2}\s*학점))",
    re.IGNORECASE,
)
ALIASES = (
    (r"평량\s*평균", "평점평균"),
    (r"(?<![가-힣])다담학기|다다음학기", "다다음 학기"),
    (r"(?<![가-힣])담학기|다음학기", "다음 학기"),
    (r"막학기", "마지막 학기"),
    (r"([월화수목금토일])욜", r"\g<1>요일"),
    (r"(?<![가-힣])([월화수목금토일])공(?=$|[^가-힣]|은|는|을|를|으?로|만|도|강)강?", r"\g<1>요일 공강"),
    (r"(?<![가-힣])계절(?=(?:안|안듣|듣|제외|없이|\s+안|\s+제외))", "계절학기"),
    (r"학점\s*컷", "학점 상한"),
    (r"([34])천단위", r"\g<1>000단위"),
    (r"주ㅓ", "줘"),
    (r"넣어\s*주어$", "넣어 줘"),
    (r"\s*ㄱㄱ(?=$|[.!?])", " 해 줘"),
)
COMPOUND_PLAN = re.compile(r"로드맵\s*(?:과|랑|하고|및|,).{0,36}시간표")
FORBID_TIMETABLE = re.compile(r"시간표.{0,8}(?:제외|빼|말고|하지\s*마|나중에)")


@dataclass(frozen=True)
class Clause:
    original: str
    text: str
    start: int
    end: int
    role: Role
    strength: str
    codes: tuple[str, ...]


@dataclass(frozen=True)
class RequestMeaning:
    clauses: tuple[Clause, ...]
    mode: Mode
    normalized: str
    active: str
    saved_reference: bool
    preserve_existing: bool
    forbid_save: bool
    compound_schedule: bool


def normalized(text):
    # NFKC folds compatibility jamo before common typing errors can be identified.
    for pattern, replacement in ALIASES:
        text = re.sub(pattern, replacement, text)
    text = normalize("NFKC", text).replace("–", "-").replace("−", "-")
    return CODE.sub(lambda match: match[0].upper(), re.sub(r"[ \t]+", " ", text)).strip()


def spans(text):
    start = 0
    for match in SEPARATOR.finditer(text):
        if match.lastgroup == "quote":
            continue
        if match[0].strip() == "말고" and re.search(r"[월화수목금토일]요일(?:\s*공강)?\s*$", text[start:match.start()]):
            continue
        ending = match.end() if match.lastgroup == "connect" else match.start()
        yield start, ending
        start = match.end()
    yield start, len(text)


def past_state(text):
    return bool(PAST_STATE.fullmatch(text) or PAST_PERFECT.search(text))


def classify(text):
    if QUOTED.search(text):
        return Role.QUOTATION
    if COUNTERFACTUAL.search(text):
        return Role.HYPOTHESIS
    if PRESERVE.fullmatch(text):
        return Role.PRESERVE
    if DEFER.fullmatch(text) or DEFERRED_ACTION.fullmatch(text):
        return Role.DEFER
    if past_state(text) or any(pattern.fullmatch(text) for pattern in BACKGROUND):
        return Role.BACKGROUND
    return Role.REQUEST


LOCAL_COURSE_REFERENCE = re.compile(r"(?:그|해당)\s*과목")
REFERENCE_ACTION = re.compile(r"필수|포함|제외|빼|고정|선호")
IMPLICIT_COURSE_REFERENCE = re.compile(
    r"^(?:이번에는|이번엔|지금은|이제는|이젠)\s*(?:필수|선호|제외)\s*(?:과목|목록|조건)?"
    r"(?:에|에서|으로|로)?\s*(?:포함|추가|변경|해제|제거|빼|넣)"
)


def resolve_local_course_reference(clauses):
    mentioned = set()
    resolved = []
    for clause in clauses:
        if clause.role == Role.BACKGROUND and past_state(clause.text):
            mentioned.update(clause.codes)
        if clause.role == Role.REQUEST:
            mentioned.update(clause.codes)
            if len(mentioned) == 1 and not clause.codes and REFERENCE_ACTION.search(clause.text):
                code = next(iter(mentioned))
                if LOCAL_COURSE_REFERENCE.search(clause.text):
                    clause = replace(clause, text=LOCAL_COURSE_REFERENCE.sub(code, clause.text), codes=(code,))
                elif IMPLICIT_COURSE_REFERENCE.search(clause.text):
                    clause = replace(clause, text=f"{code} {clause.text}", codes=(code,))
        resolved.append(clause)
    return resolved


def interpret(message):
    clauses = []
    for start, end in spans(message):
        fragment = message[start:end]
        original = fragment.strip()
        if not original:
            continue
        start += len(fragment)-len(fragment.lstrip())
        end = start+len(original)
        text = normalized(original)
        role = classify(text)
        # Request politeness is not evidence of a hard scheduling constraint.
        strength = "HARD" if HARD.search(text) else "SOFT" if SOFT.search(text) else "UNSPECIFIED"
        clauses.append(Clause(original,text,start,end,role,strength,tuple(dict.fromkeys(CODE.findall(text)))))
    clauses = resolve_local_course_reference(clauses)
    text = normalized(message)
    actionable = ". ".join(item.text for item in clauses if item.role in {Role.REQUEST, Role.HYPOTHESIS})
    forbidden = bool(NO_SAVE.search(text)) or any(item.role == Role.DEFER and "저장" in item.text for item in clauses)
    preview = forbidden and bool(QUESTION.search(actionable))
    candidate_action = ". ".join(item.text for item in clauses if item.role == Role.REQUEST)
    if any(item.role == Role.HYPOTHESIS for item in clauses):
        mode = Mode.HYPOTHETICAL
    elif preview:
        mode = Mode.PREVIEW
    elif not forbidden and (SAVE.search(candidate_action) or text.rstrip(".!") == "저장"):
        mode = Mode.SAVE
    elif SELECT.search(candidate_action) and not QUESTION.search(candidate_action):
        mode = Mode.SELECT
    elif QUESTION.search(candidate_action):
        mode = Mode.READ
    else:
        mode = Mode.REQUEST
    return RequestMeaning(tuple(clauses),mode,text,actionable,bool(SAVED.search(candidate_action)),
                          any(item.role == Role.PRESERVE for item in clauses),forbidden,
                          bool(COMPOUND_PLAN.search(actionable) and not FORBID_TIMETABLE.search(actionable)))

CONDITION_RELEASE = re.compile(
    r"(?:공강(?:\s*조건)?|선호|제한|제약|금지|필수(?:\s*조건)?)"
    r"(?:은|는|이|가|을|를)?\s*(?:(?:더는|더\s*이상|아예|이제|굳이)\s*)*"
    r"필요(?:가|는)?\s*없(?:어도\s*돼|어요|어|습니다|다)?[.!]?$"
)


COURSE_RELATION = {
    "제외": "excluded", "금지": "excluded", "차단": "excluded",
    "필수": "required", "선호": "preferred", "고정": "fixed_terms",
}
COURSE_RELATION_RELEASE = re.compile(
    r"(?P<relation>제외|금지|차단|필수|선호|고정)"
    r"(?:\s*(?:조건|목록|과목))?(?:에서|은|는|을|를|로)?\s*"
    r"(?:해제|취소|제거|삭제|풀|빼(?!지\s*(?:말|마|않))|(?:하지|시키지|두지)\s*(?:말|마|않))"
)
COURSE_RELATION_KEEP = re.compile(
    r"(?P<relation>제외|금지|차단|필수|선호|고정)"
    r"(?:\s*(?:조건|목록|과목))?(?:은|는|을|를|이|가)?\s*(?:그대로|유지|보존)"
)
CANCEL_NEGATION = re.compile(r"(?:해제|취소|제거|삭제)\s*하지\s*(?:말|마|않)")
PERMIT_CLASS = re.compile(
    r"수업(?:을|이|은)?\s*(?:들어와도|있어도|잡혀도|잡아도|받아도|들어도|해도|배정해도)"
    r"\s*(?:돼|되|괜찮|좋)"
)


def course_release_relation(text):
    if CANCEL_NEGATION.search(text):
        return None
    if release := COURSE_RELATION_RELEASE.search(text):
        return COURSE_RELATION[release["relation"]]
    if re.search(r"다시\s*들어도\s*(?:돼|되|괜찮|좋)|빼지\s*(?:말|마|않)", text):
        return "excluded"
    return None


def course_preserve_relation(text):
    match = COURSE_RELATION_KEEP.search(text)
    return COURSE_RELATION[match["relation"]] if match else None


DAY_NAMES = "월화수목금토일"
DAY_REPLACEMENT = re.compile(
    r"([월화수목금토일])요일\s*공강(?:에서|을|를)?\s*(?:대신|말고)?\s*"
    r"([월화수목금토일])요일(?:을|를|으로|로)?(?:\s*공강)?"
)
EXPLICIT_DAY_SUBSTITUTION = re.compile(
    r"([월화수목금토일])요일\s*(?:대신|말고)\s*"
    r"([월화수목금토일])요일(?:은|는|을|를|으로|로)?\s*공강"
)
UNSCOPED_DAY_CHANGE = re.compile(
    r"([월화수목금토일])요일\s*(?:공강으?로|(?:으?로)\s*공강)\s*(?:변경|바꾸|바꿔|교체)"
)
CLOCK = re.compile(
    r"(오전|오후)?\s*(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분)?\s*(전까지|이후|이전|부터|까지만|까지)"
)
TIME_PROHIBITION = re.compile(r"잡지|넣지|피하|피해|제외|없(?:이|게)|금지|안\s*(?:들|잡|넣)")


def weekday_replacement(text):
    pair = DAY_REPLACEMENT.search(text) or EXPLICIT_DAY_SUBSTITUTION.search(text)
    if pair and re.search(r"바꾸|바꿔|옮기|옮겨|교체|변경|대신|말고", text):
        return DAY_NAMES.index(pair[1]), DAY_NAMES.index(pair[2])
    return None


def unscoped_weekday_target(text):
    match = UNSCOPED_DAY_CHANGE.search(text)
    return DAY_NAMES.index(match[1]) if match and weekday_replacement(text) is None else None


def clock_bounds(text):
    matches = list(CLOCK.finditer(text))
    bounds = []
    for index, match in enumerate(matches):
        period, hours, minutes, direction = match.groups()
        hour, minute = int(hours), int(minutes or 0)
        if hour > 24 or minute >= 60 or hour == 24 and minute or period and not 1 <= hour <= 12:
            return ()
        if period:
            hour = hour % 12 + (12 if period == "오후" else 0)
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        tail = text[match.end():end]
        if direction in {"까지만", "까지"} and re.search(r"^\s*(?:시작|개강)", tail):
            return ()
        before = direction in {"이전", "전까지", "까지만", "까지"}
        if TIME_PROHIBITION.search(tail):
            before = not before
        bounds.append(("latest_end" if before else "earliest_start", hour * 60 + minute))
    return tuple(bounds)


def clock_bound(text):
    return next(iter(clock_bounds(text)), None)
