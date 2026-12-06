"""Run the offline Everytime fixture collection and emit private staging SQL."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from collectors.common.collection import (
    CollectionStopped,
    InvalidPage,
    TemporaryFailure,
)
from collectors.common.playwright_dom import offline_page
from collectors.everytime import community, reviews, timetable
from collectors.everytime.fixture_browser import FixtureBrowser

VERSIONS = {
    "review_summary": reviews.PARSER_VERSION,
    "lecture_review": reviews.PARSER_VERSION,
    "timetable_demand": timetable.PARSER_VERSION,
    "community_claim": community.PARSER_VERSION,
}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def normalize(rows):
    observations = {}
    for kind, key, observed, payload in rows:
        identity = (kind, key, observed)
        hashed = sha256(canonical(payload)).hexdigest()
        if identity in observations and observations[identity]["content_hash"] != hashed:
            raise InvalidPage("conflicting_observation")
        observations[identity] = {
            "kind": kind, "resource_key": key, "observed_at": observed, "payload": payload,
            "parser_version": VERSIONS[kind], "content_hash": hashed,
        }
    if len(observations) > 5000:
        raise InvalidPage("too_many_items")
    return [observations[key] for key in sorted(observations)]


def render_sql(batch):
    digest = canonical(batch).hex()
    return f"select private.import_everytime_fixture(convert_from(decode('{digest}', 'hex'), 'UTF8')::jsonb);\n"


def collect_fixture(browser, configuration):
    observed = configuration["observed_at"]
    rows = reviews.collect_reviews(browser, configuration["reviews"], observed)
    rows += timetable.collect_demand(browser, configuration["timetable"], configuration["term"], observed)
    rows += community.collect_community(browser, configuration["community"], configuration["board"],
                                        configuration["known_courses"], observed)
    return normalize(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path)
    parser.add_argument("--channel")
    parser.add_argument("--format", choices=["report", "sql"], default="report")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if args.live:
        parser.exit(2, "permission_required: Everytime live collection is disabled.\n")
    if args.fixture is None:
        parser.error("--fixture is required")
    try:
        with args.fixture.open("rb") as source:
            raw = source.read(4 * 1024 * 1024 + 1)
        if len(raw) > 4 * 1024 * 1024:
            raise InvalidPage("fixture_too_large")
        configuration = json.loads(raw)
        if configuration["source"] != "synthetic":
            raise InvalidPage("synthetic_fixture_required")
        with offline_page(channel=args.channel) as page:
            browser = FixtureBrowser(page, configuration["pages"].__getitem__)
            batch = collect_fixture(browser, configuration)
        matches = timetable.catalog_match_report(batch, configuration.get("catalog", []))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, InvalidPage, CollectionStopped, TemporaryFailure):
        parser.exit(2, "fixture collection failed\n")
    if args.format == "sql":
        print(render_sql(batch), end="")
    else:
        print(json.dumps({"source": "synthetic", "counts": Counter(row["kind"] for row in batch),
                          "catalog_match_review": matches}))


if __name__ == "__main__":
    main()
