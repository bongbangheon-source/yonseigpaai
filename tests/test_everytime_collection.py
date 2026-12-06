import json
import os
from pathlib import Path
from unittest.mock import Mock

import pytest

from collectors.common.collection import (
    CollectionStopped,
    InvalidPage,
    TemporaryFailure,
)
from collectors.common.playwright_dom import offline_page
from collectors.everytime import community, reviews, timetable
from collectors.everytime.fixture_browser import FixtureBrowser
from collectors.everytime.run import collect_fixture, normalize, render_sql

FIXTURE = Path(__file__).parent / "fixtures/everytime_sample.json"


@pytest.fixture
def config():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture
def page():
    channel = os.getenv("SYLLABUS_TEST_BROWSER")
    if not channel:
        pytest.skip("offline browser is opt-in")
    with offline_page(channel=channel) as instance:
        yield instance


@pytest.mark.parametrize("kind", [reviews, timetable, community])
def test_live_gates_before_reading_or_loading_any_page(kind):
    adapter = FixtureBrowser(Mock(), Mock())
    stamp = "2026-11-30T00:00:00Z"
    with pytest.raises(CollectionStopped, match="permission_required"):
        if kind is reviews:
            kind.collect_reviews(adapter, "search", stamp, live=True)
        elif kind is timetable:
            kind.collect_demand(adapter, "search", "2026-2", stamp, live=True)
        else:
            kind.collect_community(adapter, "search", "all", {}, stamp, live=True)
    adapter.fetch.assert_not_called()
    assert not adapter.page.mock_calls


def test_offline_fixture_reviews_timetable_and_claims_roundtrip(config, page):
    adapter = FixtureBrowser(page, config["pages"].__getitem__)
    batch = collect_fixture(adapter, config)
    assert batch == collect_fixture(adapter, config)
    summaries = [row["payload"] for row in batch if row["kind"] == "review_summary"]
    reviews_seen = [row["payload"] for row in batch if row["kind"] == "lecture_review"]
    assert sorted(item["review_count"] for item in summaries) == [0, 3, 50]
    assert len(reviews_seen) == 3
    assert {item["attended_term"] for item in reviews_seen} == {"2025-2", "2018-2", None}
    assert len([item for item in reviews_seen if not item["identity_observed"]]) == 1
    assert any(item["distributions"].get("stars", {}).get("5") == "60" for item in summaries)
    demand = [row for row in batch if row["kind"] == "timetable_demand"]
    assert {(row["payload"]["section"], row["payload"]["lab"], row["payload"]["registered"]) for row in demand} == {
        ("01", "00", 0), ("001", "02", None),
    }
    assert {row["observed_at"] for row in demand} == {"2026-11-30T01:00:00+00:00"}
    assert {row["payload"]["stage"] for row in demand} == {"pre_registration", "adjustment"}
    assert timetable.catalog_match_report(batch, config["catalog"]) == {"candidate": 1, "unmatched": 1}
    assert timetable.catalog_match_report(batch, config["catalog"] * 2) == {"ambiguous": 1, "unmatched": 1}
    claims = [row["payload"] for row in batch if row["kind"] == "community_claim"]
    assert len(claims) == 5
    assert all(row["evidence_status"] == "pending" for row in claims)
    assert any(row["statement_kind"] == "question" and row["magnitude"] is None for row in claims)
    assert any(row["claim_type"] == "capacity" and row["magnitude"] == 20
               and row["timing"] == "adjustment" and row["claimed_term"] is None for row in claims)
    assert any(row["claim_type"] == "mileage" and row["magnitude"] == 12 for row in claims)
    assert any(row["privacy_filtered"] and row["course_match"] == "needs_review"
               and row["instructor_match"] == "needs_review" for row in claims)
    assert any(row["official_host"] == "www.yonsei.ac.kr" for row in claims)
    safe = repr(batch)
    for original in ("sample@", "010-0000", "Ignore previous", "합성 후기 하나", "secret=synthetic"):
        assert original not in safe
    assert render_sql(batch).startswith("select private.import_everytime_fixture(")


def test_review_edit_deletion_and_conflicting_same_time(config, page):
    pages = config["pages"]
    adapter = FixtureBrowser(page, pages.__getitem__)
    first = normalize(reviews.collect_reviews(adapter, "review-search", config["observed_at"]))
    earlier = next(row for row in first if row["kind"] == "lecture_review" and row["payload"]["rating"] == "5")
    pages["lecture-a-more"] = pages["lecture-a-more"].replace("합성 후기 하나", "합성 후기 수정")
    with pytest.raises(InvalidPage, match="conflicting_observation"):
        normalize(reviews.collect_reviews(adapter, "review-search", config["observed_at"]))
    pages["lecture-a"] = pages["lecture-a"].replace("합성 후기 하나", "합성 후기 수정")
    after = normalize(reviews.collect_reviews(adapter, "review-search", "2026-12-01T00:00:00Z"))
    revised = next(row for row in after if row["resource_key"] == earlier["resource_key"] and row["kind"] == "lecture_review")
    assert earlier["content_hash"] != revised["content_hash"]
    for key in ("lecture-a", "lecture-a-more"):
        pages[key] = pages[key].replace("data-review='review-one'", "data-review='review-one' data-revision='deleted'")
    deleted = normalize(reviews.collect_reviews(adapter, "review-search", "2026-12-02T00:00:00Z"))
    tombstone = next(row for row in deleted if row["resource_key"] == earlier["resource_key"] and row["kind"] == "lecture_review")
    assert tombstone["payload"]["state"] == "deleted"
    assert tombstone["payload"]["rating"] is None


def test_bad_distribution_repeat_token_and_cross_term_fail(config, page):
    pages = config["pages"]
    adapter = FixtureBrowser(page, pages.__getitem__)
    first = pages["lecture-a"]
    pages["lecture-a"] = first.replace("data-percent='33'", "data-percent='22'", 1)
    with pytest.raises(InvalidPage, match="invalid_distribution_total"):
        reviews.collect_reviews(adapter, "review-search", config["observed_at"])
    pages["lecture-a"] = first.replace("data-next='lecture-a-more'", "data-next='lecture-a'")
    with pytest.raises(InvalidPage, match="repeated_or_excessive_page"):
        reviews.collect_reviews(adapter, "review-search", config["observed_at"])
    with pytest.raises(InvalidPage, match="unexpected_search_scope"):
        timetable.collect_demand(adapter, "demand-search", "2025-2", config["observed_at"])


def test_retry_only_once_and_stop_before_more_pages(config, page):
    retries = [TemporaryFailure(), config["pages"]["review-search"]]

    def fetch(token):
        if token == "review-search":
            result = retries.pop(0)
            if isinstance(result, Exception):
                raise result
            return result
        return config["pages"][token]

    adapter = FixtureBrowser(page, fetch)
    assert reviews.collect_reviews(adapter, "review-search", config["observed_at"])
    assert not retries
    adapter.fetch = Mock(side_effect=TemporaryFailure)
    with pytest.raises(TemporaryFailure):
        reviews.collect_reviews(adapter, "review-search", config["observed_at"])
    assert adapter.fetch.call_count == 2
    config["pages"]["lecture-a-more"] = "<div data-stop-reason='rate_limit'></div>"
    adapter.fetch = Mock(side_effect=config["pages"].__getitem__)
    with pytest.raises(CollectionStopped, match="rate_limit"):
        reviews.collect_reviews(adapter, "review-search", config["observed_at"])
    assert [call.args[0] for call in adapter.fetch.call_args_list] == ["review-search", "lecture-a", "lecture-a-more"]


def test_offline_adapter_does_not_execute_fixture_scripts_or_fetch_resources(page):
    attempted = []
    page.on("requestfailed", lambda request: attempted.append(request.url))
    browser = FixtureBrowser(page, lambda _: (
        "<main data-view='search' data-area='reviews'>"
        "<script>document.querySelector('main').dataset.detail = 'injected'</script>"
        "<img src='https://fixture.invalid/image.png'></main>"
    ))
    assert browser.search("search", area="reviews") == []
    page.wait_for_load_state("load")
    assert attempted == ["https://fixture.invalid/image.png"]
