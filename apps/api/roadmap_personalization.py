"""Interpret bounded Korean requests as explicit edits to an existing roadmap."""

import json
import re
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Annotated, Literal
from unicodedata import normalize

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from apps.api.roadmap_inputs import (
    Campus,
    Code,
    Credit,
    PersonalRoadmapRequest,
    SeasonPolicy,
    SeasonTerm,
    Term,
    term_index,
)
from apps.api.semantic_request import (
    CANCEL_NEGATION,
    CONDITION_RELEASE,
    PERMIT_CLASS,
    Mode,
    Role,
    clock_bounds,
    course_preserve_relation,
    course_release_relation,
    interpret,
    unscoped_weekday_target,
    weekday_replacement,
)


class TermChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cap: Credit | None = None
    minimum: Credit | None = None
    desired: Credit | None = None
    exact: Credit | None = None
    mode: Literal["regular", "leave", "exchange"] | None = None


EditTarget = Literal[
    "required", "excluded", "preferred", "fixed_terms", "interests", "workload", "excluded_weekdays",
    "preferred_campus", "campus_only", "earliest_start", "latest_end", "seasonal_policy", "seasonal_overrides", "target_term",
    "light_final_term", "early_required", "early_advanced", "minimize_changes",
    "cap", "minimum", "desired", "exact", "mode", "preferences", "restrictions", "initial_settings",
]


class ConditionEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target: EditTarget
    action: Literal["ADD", "REMOVE", "SET", "REPLACE", "CLEAR", "RESET", "KEEP"]
    value: str | int | bool | list[str] | list[int] | dict[str, str] | dict[str, list[int]] | None = None
    term: Term | Literal["last"] | None = None


class RoadmapChanges(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operations: list[ConditionEdit] = Field(default_factory=list, max_length=30)
    credits: TermChange | None = None
    terms: dict[Term, TermChange] = Field(default_factory=dict, max_length=12)
    target_term: Term | None = None
    required: set[Code] = Field(default_factory=set, max_length=24)
    excluded: set[Code] = Field(default_factory=set, max_length=60)
    preferred: set[Code] = Field(default_factory=set, max_length=60)
    clear_required: set[Code] = Field(default_factory=set, max_length=24)
    clear_excluded: set[Code] = Field(default_factory=set, max_length=60)
    fixed_terms: dict[Code, Term] = Field(default_factory=dict, max_length=24)
    clear_fixed: set[Code] = Field(default_factory=set, max_length=24)
    preferred_campus: Campus | None = None
    campus_only: Campus | None = None
    excluded_weekdays: set[Annotated[int, Field(ge=0, le=5)]] | None = None
    earliest_start: Annotated[int, Field(ge=0, le=1439)] | None = None
    latest_end: Annotated[int, Field(ge=1, le=1440)] | None = None
    seasonal_policy: SeasonPolicy | None = None
    seasonal_overrides: dict[SeasonTerm, SeasonPolicy] = Field(default_factory=dict, max_length=12)
    light_final_term: bool | None = None
    early_required: bool | None = None
    early_advanced: bool | None = None
    minimize_changes: bool | None = None
    interests: set[str] = Field(default_factory=set, max_length=9)
    workload: set[Literal["less_teamwork", "less_homework"]] = Field(default_factory=set, max_length=2)


INTEREST_WORDS = {
    "finance": ("금융", "재무", "자산", "은행", "투자", "finance"),
    "theory": ("경제이론", "미시경제", "거시경제", "경제학설", "economic theory"),
    "econometrics": ("계량", "econometric"),
    "statistics": ("통계", "statistic"),
    "data": ("데이터", "data", "분석"),
    "programming": ("프로그래밍", "코딩", "programming", "컴퓨팅"),
    "ai": ("인공지능", "기계학습", "machine learning", "AI"),
    "policy": ("정책", "policy"),
    "international": ("국제경제", "국제무역", "무역", "international economics"),
}

CODE_PATTERN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{3}\d{4}(?![A-Za-z0-9])", re.IGNORECASE | re.ASCII)
TERM_PATTERN = re.compile(r"(20\d{2})\s*(?:[-–−]\s*|(?:학년도|년도|년)\s*제?\s*)([1-4])\s*(?:학기)?")
HARD = {"cap", "minimum", "exact", "mode", "target_term", "required", "excluded", "fixed_terms", "clear_required",
        "clear_excluded", "clear_fixed", "campus_only", "excluded_weekdays", "earliest_start", "latest_end",
        "seasonal_policy", "seasonal_overrides"}


def title_matches(title, interests):
    text = title.casefold().replace(" ", "")
    return sum(any(word.casefold().replace(" ", "") in text for word in INTEREST_WORDS[key]) for key in interests)


@cache
def interest_sources():
    path = Path(__file__).with_name("roadmap_interest_sources.json")
    return json.loads(path.read_text(encoding="utf-8"))


def interest_score(code, title, interests):
    if not interests:
        return 0
    verified_topics = interest_sources()["courses"].get(code, ())
    return sum(key in verified_topics or title_matches(title, {key}) > 0 for key in interests)


COLLECTIONS = {"required", "excluded", "preferred", "interests", "workload", "excluded_weekdays"}
CREDIT_FIELDS = {"cap", "minimum", "desired", "exact", "mode"}
PREFERENCES = {"preferred", "preferred_campus", "interests", "workload", "light_final_term",
               "early_advanced", "early_required", "minimize_changes", "desired"}
RESTRICTIONS = {"required", "excluded", "fixed_terms", "campus_only", "excluded_weekdays", "earliest_start",
                "latest_end", "seasonal_policy", "seasonal_overrides", "cap", "minimum", "exact", "mode", "target_term"}
WEEKDAYS = "월화수목금토"
RELEASE = r"해제|취소|풀어|풀고|없애|지워|제거|상관없|들어도|듣지 않아도|듣지 않아도 되|선호하지 않|제한하지 않"
NEGATIVE = r"안\s*(?:듣|넣|갈|가|돼)|(?:듣|넣)지\s*(?:않|말)|없(?:이|는)|빼|제외|피하|피해|금지"
CONNECTOR = (
    r"\s*(?:그리고|하지만|그런데)\s*|[,;\n!?]+|(?<!\d)\.(?!\d)|"
    r"(?:하고|하되|하더라도|넣고|넣되|듣고|듣되|싶고|빼고|풀고|옮기고|바꾸고|되고|되지만|말고)(?=\s+"
    r"(?:기존\s+|이번\s+)?(?:[A-Z]{3}\d{4}|계절|마지막|다음\s*학기|[월화수목금토](?:요일|공강)|"
    r"신촌|송도|국제|매\s*학기|최대|학점|금융|데이터|오전|오후|평가|졸업|[0-9]{1,2}\s*학점))"
)
ROADMAP_PREFIX = r"^(?:내\s*|현재\s*|이번\s*)?(?:졸업\s*)?로드맵(?:의|을|를|에서|은|에)?\s*"
LAST_TERM = r"마지막\s*학기|졸업\s*직전\s*학기"
NEGATED_DO = r"(?:하지|시키지|두지)\s*(?:말|않|마요?(?![가-힣]))"
OPTIONAL = r"(?:않아도|안\s*(?:들어|해)도|아니어도)\s*(?:돼|되|괜찮|좋)"
WEEKDAY_RELEASE = re.compile(rf"공강(?:으로|이|은|을|는)?\s*(?:{NEGATED_DO}|{OPTIONAL}|(?:아예\s*|굳이\s*)?필요(?:가|는)?\s*없|(?:이제\s*|더는\s*)?없어도\s*(?:돼|되|괜찮))|수업.{{0,10}}해도\s*(?:돼|되)")
COURSE_RELEASE = re.compile(rf"(?:제외|금지|차단)\s*{NEGATED_DO}")
SEASON_PROHIBITION = re.compile(rf"(?:허용|포함|활용|신청)\s*{NEGATED_DO}")
QUOTED_COMMAND = re.compile(r"""(?s)(?:["'“‘「『][^"'”’」』]{1,480}["'”’」』])\s*(?:라(?:고|는)|이?란|예시|뜻|문구|말)""")
PRESERVE_OTHER_CONDITIONS = re.compile(
    r"(?:일단\s*)?(?:다른|나머지|기존)\s*조건(?:은|을|이)?\s*그대로"
    r"(?:\s*(?:유지|둬|두고|보존)(?:해\s*(?:줘|주세요)|요)?)?"
)
SCOPED_PRESERVATION = re.compile(
    r"(?:(?:또|그리고)\s*)?(?:(?:다른|나머지|그\s*외)\s*(?:학기|조건)(?:은|는|을|를)?\s*(?:기존대로\s*)?"
    r"(?:유지(?:해\s*(?:줘|주세요)|할래요?)?|그대로(?:\s*둬)?)"
    r"|(?:다른|추가)\s*(?:변경|수정)(?:은|이|는)?\s*없(?:어(?:요)?|습니다)"
    r"|(?:졸업\s*목표|목표\s*학기)(?:는|은|를|을)?\s*(?:지금|현재|기존)\s*(?:설정대로(?:야|예요)?|대로|유지))"
)
TERM_SPECIFIC_PREAMBLE = re.compile(r"학기별로\s*(?:달리|다르게|따로)\s*(?:적용|지정|설정)(?:할래|할게|하려고\s*해)")
REFINEMENT_PREAMBLE = re.compile(
    r"(?:활성|현재|저장된|기존)\s*(?:졸업\s*)?로드맵(?:을|은)?\s*"
    r"(?:수정|변경|재설계)(?:해\s*(?:줘|주세요)|하기)?"
)
INFORMATIONAL_CONDITION = re.compile(r"(?:가능|필수|의무|규정|방법|뜻|의미).{0,7}(?:알려|설명|인가|인지|뭐|[?？])\s*$")


def normalized_clauses(message):
    message = normalize("NFKC", message).replace("\r", "\n").replace("–", "-").replace("−", "-")
    message = CODE_PATTERN.sub(lambda match: match[0].upper(), message)
    start = 0
    for match in re.finditer(CONNECTOR, message):
        ending = match[0] if re.fullmatch(r"[가-힣]+", match[0]) and match[0] not in {"그리고", "하지만", "그런데"} else ""
        text = re.sub(r"\s+", " ", message[start:match.start()] + ending).strip()
        if text:
            yield text
        start = match.end()
    text = re.sub(r"\s+", " ", message[start:]).strip(" .")
    if text:
        yield text


def course_edits(text, codes, term, base, reference, emit):
    if CANCEL_NEGATION.search(text):
        return "identify_negated_condition_release"
    if relation := course_release_relation(text):
        emit(relation, "REMOVE", codes)
    elif relation := course_preserve_relation(text):
        emit(relation, "KEEP", codes)
    elif set(codes) <= base.required and re.search(r"필수로\s*(?:둬|두세요|두고)", text):
        emit("required", "KEEP", codes)
    elif re.search(rf"필수(?:에서| 조건|로)?\s*(?:빼|제외|해제|취소|{NEGATED_DO})|"
                   rf"(?:반드시|필수).*(?:{OPTIONAL}|듣지 않아도)", text) or re.search(OPTIONAL, text):
        emit("required", "REMOVE", codes)
    elif re.search(r"선호(?:에서| 조건)?\s*(?:제외|하지 않)", text):
        emit("preferred", "REMOVE", codes)
    elif re.search(r"고정|옮[기겨]|이동|미뤄", text):
        if term == "last":
            term = base.target_term
        if term:
            emit("fixed_terms", "SET", dict.fromkeys(codes, term))
        elif reference and re.search(r"다음\s*학기", text):
            old = {code: [semester for placed, semester in assignments(reference) if placed == code] for code in codes}
            following = {code: min((row.term for row in base.terms
                                    if row.mode == "regular" and len(old[code]) == 1
                                    and term_index(row.term) > term_index(old[code][0])), key=term_index, default=None)
                         for code in codes}
            if not all(following.values()):
                return "identify_fixed_term"
            emit("fixed_terms", "SET", following)
        else:
            return "identify_fixed_term"
    elif re.search(r"빠지면\s*안", text):
        emit("required", "ADD", codes)
    elif re.search(NEGATIVE, text):
        emit("excluded", "ADD", codes)
    elif re.search(r"그대로|유지", text):
        if reference and "그대로" in text:
            present = {code: [term for placed, term in assignments(reference) if placed == code] for code in codes}
            if any(len(terms) != 1 for terms in present.values()):
                return "identify_preserved_course_placement"
            emit("fixed_terms", "SET", {code: terms[0] for code, terms in present.items()})
        else:
            emit("required", "KEEP", codes)
    elif re.search(r"가능하면|가급적|되도록", text):
        emit("preferred", "ADD", codes)
    elif re.search(r"필수|반드시|포함|추가|꼭|넣[고어되]", text):
        emit("required", "ADD", codes)
    elif re.search(r"희망|선호|추천|듣고\s*싶|듣고\s*싶어", text):
        emit("preferred", "ADD", codes)
    else:
        return "identify_course_action"
    return None


SEASON_SCOPE_TERM = re.compile(
    r"(20[0-9]{2})\s*(?:[-–−]\s*|(?:학년도|년도|년)\s*제?\s*)"
    r"([1-4])(?:학기)?\s*(?:(이전까지만|전까지만|이전까지|전까지|까지만|까지|이후부터|부터|이후|이전)\s*)?"
)
SEASON_BY_NAME = re.compile(r"(20[0-9]{2})(?:\s*학년도|\s*년)?\s*(여름|겨울)")


def season_scope(text, settings):
    named = SEASON_BY_NAME.search(text)
    limits = list(SEASON_SCOPE_TERM.finditer(text))
    season_name = re.search(r"여름|겨울", text)
    relative_end = re.search(r"(?:그\s*)?다음\s*(?:정규\s*)?학기\s*까지(?:만)?", text)
    if not (named or limits or season_name or relative_end):
        return None
    first = min(term_index(row.term) for row in settings.terms)
    last = term_index(settings.target_term)
    if relative_end:
        if named or len(limits) != 1 or limits[0][3] not in {"부터", "이후", "이후부터"}:
            raise ValueError("identify_seasonal_term_scope")
        if limits[0].end() > relative_end.start():
            raise ValueError("identify_seasonal_term_scope")
        anchor = term_index(f"{limits[0][1]}-{limits[0][2]}")
        relative_limit = anchor + 2 - anchor % 2
        if relative_limit > last:
            raise ValueError("seasonal_term_outside_scope")
        last = relative_limit
    if named:
        target = f"{named[1]}-{'3' if named[2] == '여름' else '4'}"
        if not first <= term_index(target) <= last:
            raise ValueError("seasonal_term_outside_scope")
        return [target]
    if len(limits) == 1 and not limits[0][3]:
        year, suffix, _ = limits[0].groups()
        associated = {"1": "3", "2": "4"}.get(suffix, suffix)
        target = f"{year}-{associated}"
        if not first <= term_index(target) <= last:
            raise ValueError("seasonal_term_outside_scope")
        return [target]
    for match in limits:
        year, suffix, boundary = match.groups()
        point = term_index(f"{year}-{suffix}")
        if boundary in {"이전까지만", "전까지만", "이전까지", "전까지", "이전"}:
            last = min(last, point - 1)
        elif boundary in {"까지만", "까지"}:
            last = min(last, point)
        elif boundary in {"이후부터", "부터", "이후"}:
            first = max(first, point)
        else:
            raise ValueError("identify_seasonal_term_scope")
    if first > last:
        raise ValueError("seasonal_term_outside_scope")
    terms = [
        f"{year}-{suffix}"
        for year in range(first // 4, last // 4 + 1)
        for suffix in ("3", "4")
        if first <= term_index(f"{year}-{suffix}") <= last
            and (not season_name or suffix == ("3" if season_name[0] == "여름" else "4"))
    ]
    if not limits and len(terms) != 1:
        raise ValueError("identify_seasonal_term_scope")
    return terms


def clause_edits(text, base, reference, previous_edits=()):
    edits = []

    def emit(target, action, value=None, term=None):
        edits.append(ConditionEdit(target=target, action=action, value=value, term=term))

    text = re.sub(ROADMAP_PREFIX, "", text)
    term_match = TERM_PATTERN.search(text)
    term = "-".join(term_match.groups()) if term_match else "last" if re.search(LAST_TERM, text) else None
    codes = sorted(set(CODE_PATTERN.findall(text)))
    release = re.search(RELEASE, text) or CONDITION_RELEASE.search(text)
    negative = re.search(NEGATIVE, text)
    keep = re.search(r"유지|그대로", text)
    if re.search(r"(?:안\s*듣|듣지\s*않|제외|빼).*?(?:것은|건|건\s*)\s*아니", text):
        return [], "ambiguous_negation"
    if re.search(r"^(?:처음부터\s*)?전체\s*재설계", text):
        emit("minimize_changes", "SET", False)
    elif re.search(r"(?:모든|전체|전부|초기)\s*.*(?:초기화|리셋|기본값|원래\s*설정으로)|"
                   r"(?:최초|처음|기본).*설정.*(?:복원|되돌)", text):
        target = ("preferences" if "선호" in text else "restrictions" if re.search(r"제한|제약", text)
                  else "initial_settings")
        emit(target, "RESET")
    elif codes:
        return edits, course_edits(text, codes, term, base, reference, emit)
    elif re.search(r"계절\s*학기|여름\s*학기|겨울\s*학기", text):
        if re.search(OPTIONAL, text):
            return [], None
        try:
            scoped = season_scope(text, base)
        except ValueError as error:
            return [], str(error)
        if scoped is not None:
            if not scoped:
                return [], None
            if COURSE_RELEASE.search(text) or release and not re.search(r"들어도|듣지 않아도", text):
                emit("seasonal_overrides", "REMOVE", scoped)
            elif negative or SEASON_PROHIBITION.search(text):
                emit("seasonal_overrides", "ADD", dict.fromkeys(scoped, "exclude"))
            elif re.search(r"들어도|허용|포함|활용|듣자|신청", text):
                emit("seasonal_overrides", "ADD", dict.fromkeys(scoped, "allow"))
            elif not keep:
                return [], "identify_seasonal_action"
            return edits, None
        if COURSE_RELEASE.search(text):
            emit("seasonal_policy", "CLEAR")
        elif SEASON_PROHIBITION.search(text):
            emit("seasonal_policy", "SET", "exclude")
        elif release and not re.search(r"들어도|듣지 않아도", text):
            emit("seasonal_policy", "CLEAR")
        elif negative:
            emit("seasonal_policy", "SET", "exclude")
        elif re.search(r"들어도|허용|포함|활용|듣자|신청", text):
            emit("seasonal_policy", "SET", "allow")
        elif keep:
            emit("seasonal_policy", "KEEP")
        else:
            return [], "identify_seasonal_action"
    elif (days := re.findall(r"([월화수목금토])(?:요일|(?=\s*공강))", text)) and (
            re.search(r"공강|수업|제외|피하|비워", text)):
        remove = bool(release or WEEKDAY_RELEASE.search(text) or PERMIT_CLASS.search(text))
        if not remove and re.search(r"가능하면|가급적|되도록", text):
            return [], "unsupported_soft_weekday"
        if pair := weekday_replacement(text):
            if max(pair) >= len(WEEKDAYS):
                return [], "unsupported_weekday"
            emit("excluded_weekdays", "REPLACE", {"remove": [pair[0]], "add": [pair[1]]})
            return edits, None
        if (target_day := unscoped_weekday_target(text)) is not None and base.excluded_weekdays:
            earlier = [edit for edit in previous_edits if edit.target == "excluded_weekdays"]
            if len(base.excluded_weekdays) > 1:
                if not any(edit.action == "REMOVE" for edit in earlier):
                    return [], "identify_weekday_replacement_source"
                emit("excluded_weekdays", "ADD", [target_day])
            else:
                replacing_only_day = all(edit.action == "REMOVE" for edit in earlier)
                value = [target_day] if replacing_only_day else {"remove": sorted(base.excluded_weekdays), "add": [target_day]}
                emit("excluded_weekdays", "REPLACE", value)
            return edits, None
        if re.search(r"공강.{0,10}(?:싫|원하지\s*않|안\s*좋)", text) and not remove:
            return [], "identify_weekday_preference"
        operation = "REMOVE" if remove else "KEEP" if keep else "ADD"
        if not (remove or keep or negative or re.search(r"공강|비워", text)):
            return [], "identify_weekday_action"
        emit("excluded_weekdays", operation, sorted({WEEKDAYS.index(day) for day in days}))
    elif re.search(r"공강|요일\s*제한", text) and release:
        emit("excluded_weekdays", "CLEAR")
    elif "학점" in text:
        if re.search(r"이론\s*과목", text) or title_matches(text, set(INTEREST_WORDS)) and re.search(r"과목|분야", text):
            return [], "unsupported_subject_credit_scope"
        credit_edits(text, term, base, release, keep, emit)
    elif re.search(r"휴학|교환\s*학생|학업\s*복귀", text):
        if term is None:
            return [], "identify_absence_term"
        emit("mode", "SET", "regular" if release or "복귀" in text else "exchange" if "교환" in text else "leave", term)
    elif re.search(r"신촌|송도|국제\s*캠퍼스|캠퍼스", text):
        campus = "sinchon" if "신촌" in text else "international" if re.search(r"송도|국제\s*캠퍼스", text) else None
        target = "campus_only" if re.search(r"만|필수|제한", text) else "preferred_campus"
        if release:
            emit(target, "CLEAR")
        elif campus and not negative:
            emit(target, "KEEP" if keep else "SET", campus)
        else:
            return [], "identify_campus_scope"
    elif clock_bounds(text) or re.search(r"오전|오후|시간대|시간\s*(?:한도|제한)|(?:시작|종료)\s*시각", text):
        time_boundary(text, release, keep, emit)
    elif "졸업" in text:
        if term and term != "last":
            emit("target_term", "KEEP" if keep else "SET", term)
        elif release:
            emit("target_term", "RESET")
        elif re.search(r"일찍|빠른|조기|앞당", text):
            previous = [row.term for row in base.terms if row.mode == "regular"
                        and term_index(row.term) < term_index(base.target_term)]
            if previous:
                emit("target_term", "SET", max(previous, key=term_index))
    elif re.search(LAST_TERM, text) and re.search(r"부담|여유|최소", text):
        emit("light_final_term", "RESET" if release else "SET", None if release else True)
    elif re.search(r"전공|고학년|[34]000", text) and re.search(r"우선|먼저", text):
        emit("early_advanced" if re.search(r"고학년|[34]000", text) else "early_required",
             "SET", not bool(release or negative))
    elif re.search(r"기존\s*계획|최소\s*변경", text) and re.search(r"유지|최소|해제|취소|그대로", text):
        emit("minimize_changes", "SET", not bool(release))
    elif re.search(r"팀플|과제", text) and re.search(r"적|줄|최소|선호|해제|취소|상관없", text):
        workload = [key for word, key in (("팀플", "less_teamwork"), ("과제", "less_homework")) if word in text]
        emit("workload", "REMOVE" if release else "ADD", workload)
    elif (interests := sorted(key for key in INTEREST_WORDS if title_matches(text, {key}))) and re.search(
            r"분야|과목|선호|관심|진로|우선", text):
        if negative and not release:
            return [], "official_interest_classification_incomplete"
        emit("interests", "REMOVE" if release else "KEEP" if keep else "ADD", interests)
    return edits, None if edits else "clarify_requested_change"


def credit_edits(text, term, base, release, keep, emit):
    # A maximum is distinct from an exact load, even with the colloquial suffix '만'.
    exact = re.search(r"정확히|딱", text)
    cap = re.search(r"최대|상한|이하|까지만|넘기|한도|미만", text)
    lower = re.search(r"최소|이상|초과", text)
    desired = re.search(r"정도|안팎|쯤|선호|희망", text)
    number = re.search(r"(?<![\d.-])(\d{1,2}(?:\.\d{1,2})?)\s*학점", text)
    field = ("exact" if exact else "cap" if cap else "minimum" if lower else "desired" if desired
             else "exact" if number and re.search(r"학점\s*만", text) else None)
    if field is None:
        return
    if keep and field == "minimum" and number:
        target = base.target_term if term == "last" else term
        selected = [row for row in base.terms if row.term == target or target is None and row.mode == "regular"]
        if selected and all(row.minimum is None for row in selected):
            keep = False
    if release or keep:
        emit(field, "CLEAR" if release else "KEEP", number[1] if keep and number else None, term)
    elif number or cap and (number := re.search(r"학점\s*(?:상한|한도)(?:은|을)?\s*(\d{1,2}(?:\.\d{1,2})?)\b", text)):
        amount = Decimal(number[1])
        if field == "cap" and "미만" in text:
            amount -= Decimal("0.01")
        elif field == "minimum" and "초과" in text:
            amount += Decimal("0.01")
        emit(field, "SET", str(amount), term)


def time_boundary(text, release, keep, emit):
    if release or keep:
        action = "CLEAR" if release else "KEEP"
        if re.search(r"오전|시작|시간대", text):
            emit("earliest_start", action)
        if re.search(r"오후|종료|시간대", text):
            emit("latest_end", action)
        return
    if bounds := clock_bounds(text):
        for field, minute in bounds:
            emit(field, "SET", minute)
    elif re.search(NEGATIVE, text):
        if "오전" in text:
            emit("earliest_start", "SET", 720)
        elif "오후" in text:
            emit("latest_end", "SET", 720)


def direct_edits(changes):
    data = changes.model_dump(exclude_unset=True)
    yield from changes.operations
    for key, value in data.items():
        if key == "operations":
            continue
        if key == "credits":
            for field, units in (value or {}).items():
                yield ConditionEdit(target=field, action="CLEAR" if units is None else "SET",
                                    value=str(units) if isinstance(units, Decimal) else units)
        elif key == "terms":
            for term, patch in value.items():
                for field, units in patch.items():
                    yield ConditionEdit(target=field, action="CLEAR" if units is None else "SET", term=term,
                                            value=str(units) if isinstance(units, Decimal) else units)
        elif key in COLLECTIONS or key.removeprefix("clear_") in COLLECTIONS | {"fixed"}:
            field = "fixed_terms" if key == "clear_fixed" else key.removeprefix("clear_")
            yield ConditionEdit(target=field, action="REMOVE" if key.startswith("clear_") else "ADD" if value else "CLEAR",
                                value=sorted(value) if value else None)
        else:
            yield ConditionEdit(target=key, action="CLEAR" if value is None else "SET", value=value)


def set_credit(row, edit, defaults):
    key, action, value = edit.target, edit.action, edit.value
    if key not in CREDIT_FIELDS or action not in {"SET", "REPLACE", "CLEAR", "RESET"}:
        raise ValueError("unsupported_credit_edit")
    if action in {"CLEAR", "RESET"}:
        if key == "mode":
            row["mode"] = defaults.get("mode", "regular")
        elif key == "exact":
            if row["minimum"] is not None and row["minimum"] == row["cap"]:
                for field in ("cap", "desired"):
                    if row[field] == row["minimum"]:
                        row[field] = defaults.get(field)
            row["minimum"] = defaults.get("minimum") if action == "RESET" else None
        else:
            row[key] = defaults.get(key) if action == "RESET" else None
        return
    if key == "mode":
        row["mode"] = value
        if value in {"leave", "exchange"}:
            row.update(desired=None, cap=None, minimum=None)
    elif key == "exact":
        units = Decimal(str(value))
        row.update(cap=units, minimum=units, desired=units)
    else:
        row[key] = Decimal(str(value))


def apply_edit(data, edit, initial):
    field, action, value = edit.target, edit.action, edit.value
    if action == "KEEP":
        if field in CREDIT_FIELDS and value is not None:
            field_name = "minimum" if field == "exact" else field
            selected = [row for row in data["terms"] if row["term"] == (data["target_term"] if edit.term == "last" else edit.term)
                        or edit.term is None and row["mode"] == "regular"]
            if not selected or any(row[field_name] != Decimal(str(value)) for row in selected):
                raise ValueError("requested_preserved_value_mismatch")
        return
    if field in {"preferences", "restrictions", "initial_settings"}:
        if action != "RESET":
            raise ValueError("unsupported_reset")
        if field == "initial_settings":
            for key in (PREFERENCES | RESTRICTIONS) - CREDIT_FIELDS:
                data[key] = initial[key]
            data["terms"] = [dict(row) for row in initial["terms"]]
            data["preferred_terms"] = dict(initial["preferred_terms"])
            return
        fields = PREFERENCES if field == "preferences" else RESTRICTIONS
        for key in sorted(fields, key=lambda item: (item != "exact", item)):
            if key == "target_term":
                continue
            if key in CREDIT_FIELDS:
                for row in data["terms"]:
                    if row["mode"] not in {"summer", "winter"}:
                        set_credit(row, ConditionEdit(target=key, action="CLEAR"), {})
                continue
            default = PersonalRoadmapRequest.model_fields[key].get_default(call_default_factory=True)
            data[key] = default
        if field == "preferences":
            data["preferred_terms"] = {}
        return
    if field in CREDIT_FIELDS:
        found = False
        for row in data["terms"]:
            if (row["term"] == data["target_term"] if edit.term == "last"
                    else row["term"] == edit.term if edit.term else row["mode"] == "regular" or field == "mode"):
                found = True
                defaults = next((item for item in initial["terms"] if item["term"] == row["term"]), {})
                set_credit(row, edit, defaults)
        if not found:
            raise ValueError("term_outside_existing_scope")
    elif edit.term:
        raise ValueError("unexpected_term_scope")
    elif field in COLLECTIONS:
        before = set(data[field])
        if field == "excluded_weekdays" and action == "REPLACE" and isinstance(value, dict):
            if set(value) != {"remove", "add"}:
                raise ValueError("invalid_weekday_replacement")
            data[field] = (before - set(value["remove"])) | set(value["add"])
            return
        if value is not None and not isinstance(value, list):
            raise ValueError("collection_value_required")
        values = set(value or ())
        data[field] = {"ADD": before | values, "REMOVE": before - values, "REPLACE": values, "SET": values,
                       "CLEAR": set(), "RESET": set(initial[field])}[action]
    elif field == "seasonal_overrides":
        existing = data[field]
        if action == "ADD" and isinstance(value, dict):
            data[field] = existing | value
        elif action in {"SET", "REPLACE"} and isinstance(value, dict):
            data[field] = value
        elif action == "REMOVE" and isinstance(value, list):
            data[field] = {term: policy for term, policy in existing.items() if term not in value}
        elif action in {"CLEAR", "RESET"}:
            data[field] = initial[field] if action == "RESET" else {}
        else:
            raise ValueError("invalid_seasonal_override")
    elif field == "fixed_terms":
        if action == "REMOVE" and isinstance(value, list):
            data[field] = {code: term for code, term in data[field].items() if code not in value}
        elif action in {"CLEAR", "RESET"}:
            data[field] = dict(initial[field]) if action == "RESET" else {}
        elif action in {"SET", "ADD", "REPLACE"} and isinstance(value, dict):
            data[field] = ({} if action == "REPLACE" else data[field]) | value
        else:
            raise ValueError("invalid_fixed_course_edit")
    elif action in {"SET", "REPLACE", "CLEAR", "RESET"}:
        data[field] = initial[field] if action == "RESET" or action == "CLEAR" and isinstance(initial[field], bool) else value
    else:
        raise ValueError("unsupported_scalar_edit")


def personalize(base, changes, message="", *, reference=None, initial=None):
    initial = (initial or base).model_dump()
    data = base.model_dump()
    original = {row["term"]: row for row in initial["terms"]}
    data["terms"].extend(dict(row) for term, row in original.items() if term not in {item["term"] for item in data["terms"]})
    trace, edits, unresolved = [], [], []
    meaning = interpret(message)
    informational = QUOTED_COMMAND.search(message) or INFORMATIONAL_CONDITION.search(message)
    if meaning.mode == Mode.HYPOTHETICAL:
        unresolved.append("hypothetical_requires_read_only_preview")
    for clause in meaning.clauses if meaning.mode != Mode.HYPOTHETICAL else ():
        if clause.role in {Role.BACKGROUND, Role.PRESERVE, Role.REFERENCE, Role.DEFER}:
            continue
        if (PRESERVE_OTHER_CONDITIONS.fullmatch(clause.text) or SCOPED_PRESERVATION.fullmatch(clause.text)
                or REFINEMENT_PREAMBLE.fullmatch(clause.text) or TERM_SPECIFIC_PREAMBLE.fullmatch(clause.text)):
            continue
        interpreted, issue = ([], "identify_requested_action") if informational else clause_edits(clause.text, base, reference, edits)
        evidence = {"text": clause.original, "span": [clause.start, clause.end]}
        if issue:
            trace.append({**evidence, "status": "UNRESOLVED", "reason": issue})
            unresolved.append(issue)
        elif not interpreted:
            trace.append({**evidence, "status": "PRESERVED"})
        for edit in interpreted:
            edits.append(edit)
            trace.append({**evidence, "status": "INTERPRETED", **edit.model_dump(),
                          "strength": "HARD" if edit.target in HARD else "SOFT"})
    try:
        for edit in direct_edits(changes):
            edits.append(edit)
            trace.append({"text": None, "status": "INTERPRETED", **edit.model_dump(),
                          "strength": "HARD" if edit.target in HARD else "SOFT"})
    except (TypeError, ValueError):
        unresolved.append("invalid_structured_change")
    hard = {edit.target for edit in edits if edit.target in HARD}
    soft = {("credit_preference" if edit.target == "desired" else edit.target) for edit in edits if edit.target not in HARD}
    scope = {"request_mode": meaning.mode.value, "hard": sorted(hard), "soft": sorted(soft), "unresolved": unresolved,
             "conflicts": [], "limitations": [], "operations": trace}
    if not unresolved and not edits and any(item["status"] == "PRESERVED" for item in trace):
        return base, scope
    if unresolved or not edits:
        if not unresolved:
            unresolved.append("clarify_requested_change")
        return None, scope
    distinct = {}
    try:
        for edit in edits:
            assignments = {}
            if edit.target == "seasonal_overrides" and edit.action in {"SET", "ADD"} and isinstance(edit.value, dict):
                assignments = {(edit.target, term): value for term, value in edit.value.items()}
            elif edit.target in HARD and edit.action == "SET" and edit.target != "fixed_terms":
                assignments = {(edit.target, edit.term): edit.value}
            for key, value in assignments.items():
                if key in distinct and distinct[key] != value:
                    scope["conflicts"].append(f"multiple_hard_values:{edit.target}")
                distinct[key] = value
            apply_edit(data, edit, initial)
        target = data["target_term"]
        data["terms"] = [row for row in data["terms"] if term_index(row["term"]) <= term_index(target)]
        available = {row["term"] for row in data["terms"]}
        data["preferred_terms"] = {key: term for key, term in data["preferred_terms"].items() if term in available}
        data["seasonal_overrides"] = {term: policy for term, policy in data["seasonal_overrides"].items()
                                      if term_index(term) <= term_index(target)}
        available = {row["term"] for row in data["terms"]
                     if row["mode"] not in {"summer", "winter"}
                     or data["seasonal_overrides"].get(row["term"], data["seasonal_policy"]) != "exclude"}
        if not set(data["fixed_terms"].values()) <= available:
            scope["conflicts"].append("fixed_or_explicit_term_outside_target")
        scope["conflicts"].extend(f"required_excluded:{code}" for code in sorted(
            (data["required"] | data["fixed_terms"].keys()) & data["excluded"]))
        if data["workload"]:
            scope["limitations"].append("workload_requires_authorized_review_evidence")
        if data["excluded_weekdays"] or data["earliest_start"] is not None or data["latest_end"] is not None:
            scope["limitations"].append("future_timing_requires_official_sections")
        if data["seasonal_policy"] == "allow" or "allow" in data["seasonal_overrides"].values():
            scope["limitations"].append("seasonal_capacity_and_offerings_need_evidence")
        for row in data["terms"]:
            if row["cap"] is not None and row["desired"] is not None and row["desired"] > row["cap"]:
                row["desired"] = row["cap"]
                scope["limitations"].append(f"soft_load_limited_by_cap:{row['term']}")
        if scope["conflicts"]:
            return None, scope
        return PersonalRoadmapRequest.model_validate(data), scope
    except ValidationError as exc:
        scope["conflicts"].extend(str(error.get("ctx", {}).get("error", "invalid_personalization_values"))
                                  for error in exc.errors())
    except ValueError as exc:
        reason = str(exc)
        scope["conflicts"].append(reason if reason in {"term_outside_existing_scope", "requested_preserved_value_mismatch"}
                                  else "invalid_or_unavailable_condition")
    except (AttributeError, KeyError, TypeError, ArithmeticError):
        scope["conflicts"].append("invalid_or_unavailable_condition")
    return None, scope


def assignments(plan):
    return {(row["code"], semester["term"]): row for semester in plan.get("terms", ()) for row in semester["courses"]}


def compare_plans(base, proposed):
    before, after = assignments(base), assignments(proposed)
    removed, added = before.keys() - after.keys(), after.keys() - before.keys()
    by_code = {code: term for code, term in removed if sum(key[0] == code for key in removed) == 1}
    moved = [{"course": code, "from": by_code[code], "to": term} for code, term in sorted(added)
             if code in by_code and sum(key[0] == code for key in added) == 1]
    prior = {row["term"]: row["credits"] for row in base.get("terms", ())}
    next_credits = {row["term"]: row["credits"] for row in proposed.get("terms", ())}
    return {
        "added": [{"course": code, "term": term} for code, term in sorted(added)
                  if not any(move["course"] == code and move["to"] == term for move in moved)],
        "removed": [{"course": code, "term": term} for code, term in sorted(removed)
                    if not any(move["course"] == code and move["from"] == term for move in moved)],
        "moved": moved,
        "load_changes": [{"term": term, "before": prior.get(term, 0), "after": next_credits.get(term, 0)}
                         for term in sorted(prior.keys() | next_credits.keys(), key=term_index)
                         if Decimal(prior.get(term, 0)) != Decimal(next_credits.get(term, 0))],
        "before_status": base.get("status"), "after_status": proposed.get("status"),
        "before_graduation_term": base.get("estimated_graduation_term"),
        "after_graduation_term": proposed.get("estimated_graduation_term"),
        "before_audit": base.get("independent_audit"), "after_audit": proposed.get("independent_audit"),
        "remaining_before": base.get("unassigned", []), "remaining_after": proposed.get("unassigned", []),
        "eligibility_before": base.get("tradeoffs"), "eligibility_after": proposed.get("tradeoffs"),
    }


def preference_review(plan, settings):
    placements = assignments(plan)
    credits = {row["term"]: Decimal(row["credits"]) for row in plan["terms"]}
    included = {code for code, _ in placements}
    return {
        "courses": {"matched": sorted(settings.preferred & included), "unmatched": sorted(settings.preferred - included)},
        "desired_load": [{"term": row.term, "desired": row.desired, "planned": credits.get(row.term, Decimal(0)),
                          "matched": credits.get(row.term, Decimal(0)) == row.desired}
                         for row in settings.terms if row.desired is not None],
        "matched_interests": sorted(topic for topic in settings.interests
                                    if any(interest_score(code, row["title"], {topic})
                                           for (code, _), row in placements.items())),
        "workload_evidence": "unverified" if settings.workload else None,
    }


def refinement_rank(plan, settings, reference):
    placements = assignments(plan)
    before = assignments(reference)
    credits = {row["term"]: Decimal(row["credits"]) for row in plan["terms"]}
    missed_preferred = len(settings.preferred - {code for code, _ in placements})
    credit_distance = sum(abs(credits.get(row.term, 0) - row.desired) for row in settings.terms if row.desired is not None)
    interest = sum(interest_score(row["code"], row["title"], settings.interests) for row in placements.values())
    movement = len(placements.keys() ^ before.keys()) if settings.minimize_changes else 0
    return (missed_preferred, credit_distance, credits.get(settings.target_term, 0) if settings.light_final_term else 0,
            -interest, movement)
