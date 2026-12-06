"""Extract cumulative statistics and review revisions as separate observations."""

import re
from decimal import Decimal
from functools import partial

from collectors.common.collection import InvalidPage
from collectors.everytime.fixture_browser import (
    TOKEN,
    checked,
    elements,
    integer,
    observation_time,
    opaque_key,
    optional_term,
)

PARSER_VERSION = "everytime-review-fixture-v1"
DISTRIBUTIONS = {
    "stars": {"1", "2", "3", "4", "5"},
    "grade": {"generous", "ordinary", "strict"},
    "teamwork": {"none", "some", "many"},
    "assignment": {"none", "some", "many"},
}


def number(value, maximum):
    if value is None:
        return None
    if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,2})?", value) or Decimal(value) > maximum:
        raise InvalidPage("invalid_numeric_value")
    return Decimal(value)


def distributions(summary):
    groups = {}
    for row in elements(summary, "[data-distribution]"):
        group = row.get_attribute("data-distribution")
        bucket = row.get_attribute("data-bucket")
        if group not in DISTRIBUTIONS or bucket not in DISTRIBUTIONS[group]:
            raise InvalidPage("invalid_distribution_bucket")
        values = groups.setdefault(group, {})
        value = number(row.get_attribute("data-percent"), 100)
        if bucket in values or value is None:
            raise InvalidPage("invalid_distribution")
        values[bucket] = value
    for group, values in groups.items():
        if values.keys() != DISTRIBUTIONS[group] or abs(sum(values.values()) - 100) > Decimal("0.5") * len(values):
            raise InvalidPage("invalid_distribution_total")
    return {group: {key: format(value.normalize(), "f") for key, value in values.items()}
            for group, values in groups.items()}


def review_page(root, detail, *, observed_at):
    lecture = opaque_key("lecture", detail)
    rows = []
    summaries = elements(root, "[data-review-summary]")
    if len(summaries) > 1:
        raise InvalidPage("ambiguous_review_summary")
    if summaries:
        block = summaries[0]
        rating = number(block.get_attribute("data-rating"), 5)
        count = integer(block, "data-count", 1_000_000)
        bins = distributions(block)
        if (rating is not None and rating < 1) or (count == 0 and (rating is not None or bins)):
            raise InvalidPage("inconsistent_empty_review_summary")
        rows.append(("review_summary", lecture, {
            "review_count": count, "rating": str(rating.normalize()) if rating is not None else None,
            "distributions": bins,
        }))
    for card in elements(root, "[data-review]"):
        external = card.get_attribute("data-review")
        status = card.get_attribute("data-revision") or "active"
        if status not in {"active", "deleted"}:
            raise InvalidPage("invalid_review_revision")
        term = optional_term(card.get_attribute("data-attended-term"))
        rating = number(card.get_attribute("data-rating"), 5)
        if rating is not None and rating < 1:
            raise InvalidPage("invalid_review_rating")
        likes = integer(card, "data-likes", 1_000_000)
        bodies = elements(card, "[data-review-body]")
        if len(bodies) > 1:
            raise InvalidPage("ambiguous_review_body")
        body = " ".join(bodies[0].inner_text().split()) if bodies and status == "active" else ""
        if len(body) > 10_000:
            raise InvalidPage("review_body_too_large")
        body_digest = opaque_key("synthetic-review-body", body) if body else None
        item = {"lecture_key": lecture, "attended_term": term, "rating": str(rating.normalize()) if rating is not None else None,
                "likes": likes, "state": status, "identity_observed": bool(external), "body_digest": body_digest}
        if status == "deleted":
            if not external:
                raise InvalidPage("unidentified_review_deletion")
            item.update(attended_term=None, rating=None, likes=None)
        if external:
            key = opaque_key(lecture, checked(TOKEN, external))
        elif body_digest:
            key = opaque_key(lecture, f"{term}|{rating}|{body_digest}")
        else:
            raise InvalidPage("missing_review_identity")
        rows.append(("lecture_review", key, item))
    return [(kind, key, observed_at, item) for kind, key, item in rows]


def collect_reviews(browser, start, observed_at, *, live=False):
    observed_at = observation_time(observed_at)
    return browser.collect(start, "reviews", partial(review_page, observed_at=observed_at), live=live)
