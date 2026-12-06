"""Parse registrations displayed in synthetic timetable results."""

import re
from collections import Counter
from functools import partial

from collectors.common.collection import InvalidPage
from collectors.everytime.fixture_browser import (
    COURSE_CODE,
    TERM,
    checked,
    elements,
    integer,
    observation_time,
)

PARSER_VERSION = "everytime-demand-fixture-v1"
STAGES = {"pre_registration", "registration", "adjustment", "post_registration", "unknown"}
CAMPUSES = {"sinchon", "international"}
SECTION = re.compile(r"[0-9]{1,4}")


def demand_page(root, _detail, *, term, observed_at):
    result = []
    for row in elements(root, "[data-section]"):
        code = checked(COURSE_CODE, row.get_attribute("data-course-code"))
        section = checked(SECTION, row.get_attribute("data-section"))
        lab = checked(SECTION, row.get_attribute("data-lab"))
        campus = row.get_attribute("data-campus")
        stage = row.get_attribute("data-stage") or "unknown"
        if campus not in CAMPUSES | {None} or stage not in STAGES:
            raise InvalidPage("invalid_observation_scope")
        registered = integer(row, "data-registered", 100_000)
        key = f"{term}|{campus or 'unresolved'}|{code}|{section}|{lab}"
        result.append(("timetable_demand", key, observed_at, {
            "term": term, "campus": campus, "course_code": code, "section": section, "lab": lab,
            "stage": stage, "registered": registered, "matching_status": "needs_review",
        }))
    return result


def collect_demand(browser, start, term, observed_at, *, live=False):
    term = checked(TERM, term)
    observed_at = observation_time(observed_at)
    return browser.collect(start, "timetable", partial(demand_page, term=term, observed_at=observed_at),
                           term=term, live=live)


def catalog_match_report(batch, catalog):
    """Report exact identity candidates without publishing a cross-provider mapping."""
    fields = ("term", "campus", "course_code", "section", "lab")
    keys = Counter(tuple(row[field] for field in fields) for row in catalog)
    counts = Counter()
    for row in batch:
        if row["kind"] != "timetable_demand":
            continue
        payload = row["payload"]
        if payload["campus"] is None:
            counts["unknown_campus"] += 1
            continue
        matches = keys[tuple(payload[field] for field in fields)]
        label = "candidate" if matches == 1 else "ambiguous" if matches else "unmatched"
        counts[label] += 1
    return dict(counts)
