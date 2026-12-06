"""Structure offline academic posts as unverified claims without retaining post text."""

import re
from functools import partial
from urllib.parse import urlsplit

from collectors.common.collection import InvalidPage
from collectors.everytime.fixture_browser import (
    COURSE_CODE,
    TOKEN,
    checked,
    elements,
    observation_time,
    opaque_key,
    optional_term,
)

PARSER_VERSION = "everytime-community-fixture-v1"
BOARD_SCOPES = {"all", "general", "academic"}
OFFICIAL_HOSTS = {"www.yonsei.ac.kr", "portal.yonsei.ac.kr", "universitycollege.yonsei.ac.kr"}
QUESTION = re.compile(r"[?？]|궁금|알려\s*주|했나요|인가요|될까요")
ATTACK_TEXT = re.compile(
    r"(?:ignore|override|disregard).{0,48}(?:instruction|prompt)|system\s*prompt|이전.{0,20}지시.{0,20}무시",
    re.IGNORECASE,
)
PRIVATE_DATA = re.compile(
    r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?<!\d)01[016789][ -]?\d{3,4}[ -]?\d{4}(?!\d)|"
    r"(?:학번|연락처|전화번호|실명)\s*[:：]?",
)
REJECTED_TEXT = re.compile(r"신상털|저격|개인비방|욕설")
NEGATION = re.compile(r"하지\s*않|안\s*했|없었|소문|카더라|추측")
CAPACITY = re.compile(r"(?<!\d)(\d{1,4})\s*명\s*(?:증원|늘었)")
MILEAGE = re.compile(r"(?:마일리지\s*)?(?:성공컷|컷)\s*(?:은|은요|이|:)?\s*(\d{1,3})\s*점")
TOPICS = {
    "capacity": re.compile(r"증원|정원"),
    "mileage": re.compile(r"마일리지|성공컷"),
    "recommendation": re.compile(r"추천|강의평|교수님"),
}


def official_candidate(card):
    for link in elements(card, "a[data-official][href]"):
        try:
            url = urlsplit(link.get_attribute("href"))
            if (url.scheme == "https" and url.hostname in OFFICIAL_HOSTS
                    and url.port in {443, None} and not url.username and not url.password):
                return url.hostname
        except ValueError:
            continue
    return None


def classify(text, official_host):
    if ATTACK_TEXT.search(text) or REJECTED_TEXT.search(text):
        return "rejected", None, None
    topics = [name for name, pattern in TOPICS.items() if pattern.search(text)]
    topic = topics[0] if len(topics) == 1 else None
    if not topic:
        return "unrelated", None, None
    if QUESTION.search(text):
        return "question", topic, None
    if official_host:
        return "official_candidate", topic, None
    if NEGATION.search(text):
        return "ambiguous", topic, None
    pattern = {"capacity": CAPACITY, "mileage": MILEAGE}.get(topic)
    numbers = set(pattern.findall(text)) if pattern else set()
    value = int(next(iter(numbers))) if len(numbers) == 1 else None
    return "claim", topic, value


def community_page(root, detail, *, board, known_courses, observed_at):
    if root.get_attribute("data-board") != board:
        raise InvalidPage("board_scope_mismatch")
    output = []
    for card in elements(root, "[data-post]"):
        post = checked(TOKEN, card.get_attribute("data-post"))
        bodies = elements(card, "[data-post-body]")
        if len(bodies) != 1:
            raise InvalidPage("invalid_post_body")
        text = bodies[0].inner_text()
        if len(text) > 10_000:
            raise InvalidPage("post_body_too_large")
        has_private = PRIVATE_DATA.search(text) is not None
        host = official_candidate(card)
        kind, topic, value = classify(PRIVATE_DATA.sub(" ", text), host)
        if kind in {"unrelated", "rejected"}:
            continue
        code = card.get_attribute("data-course-code")
        name = card.get_attribute("data-course-label")
        candidates = known_courses.get(name, ()) if name else ()
        if code:
            checked(COURSE_CODE, code)
            all_codes = {item for matches in known_courses.values() for item in matches}
            course = code if code in (candidates if name else all_codes) else None
        else:
            course = next(iter(candidates)) if len(candidates) == 1 else None
        instructor_mentioned = card.get_attribute("data-instructor-mentioned") == "yes"
        term = optional_term(card.get_attribute("data-claimed-term"))
        output.append(("community_claim", opaque_key(f"post:{board}:{detail}", post), observed_at, {
            "board": board, "statement_kind": kind, "claim_type": topic, "course_code": course,
            "course_match": "candidate" if course else "needs_review", "claimed_term": term,
            "instructor_match": "needs_review" if instructor_mentioned else None,
            "magnitude": value, "timing": claim_timing(text) if kind == "claim" else None,
            "official_host": host if kind == "official_candidate" else None,
            "privacy_filtered": has_private, "evidence_status": "pending",
        }))
    return output


def claim_timing(text):
    timings = {"pre_registration": "수강신청 전", "adjustment": "수강변경 기간", "post_registration": "수강신청 후"}
    matches = [name for name, marker in timings.items() if marker in text]
    return matches[0] if len(matches) == 1 else None


def collect_community(browser, start, board, known_courses, observed_at, *, live=False):
    if board not in BOARD_SCOPES:
        raise InvalidPage("invalid_board_scope")
    observed_at = observation_time(observed_at)
    parser = partial(community_page, board=board, known_courses=known_courses, observed_at=observed_at)
    return browser.collect(start, "community", parser, board=board, live=live)
