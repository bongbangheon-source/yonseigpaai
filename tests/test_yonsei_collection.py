import os
from unittest.mock import Mock

import pytest

from collectors.common.collection import (
    TemporaryFailure,
    collect,
    interval_pacer,
    render_snapshot_sql,
)
from collectors.common.playwright_dom import offline_page
from collectors.yonsei.fixture_adapter import FixturePortal

TERM = "2026-2"
DEPT = "SYN"


def test_live_gate_runs_before_any_io():
    adapter, persist = Mock(), Mock()
    report = collect(adapter, persist, TERM, DEPT, stop=lambda: False, pace=lambda: None, live=True)
    assert report.status == "permission_required"
    assert not adapter.mock_calls and not persist.mock_calls


def test_retry_and_atomic_failure():
    adapter, persist = Mock(), Mock()
    adapter.discover.return_value = "first"
    adapter.fetch.side_effect = [TemporaryFailure(), "page", "page"]
    adapter.parse.side_effect = [([{"section_key": "key"}], "first")]
    pace = Mock()
    report = collect(adapter, persist, TERM, DEPT, stop=lambda: False, pace=pace)
    assert report.status == "failed" and report.stale
    assert adapter.fetch.call_count == pace.call_count == 2
    persist.assert_not_called()


def test_stop_before_persist_preserves_previous_snapshot():
    adapter, persist = Mock(), Mock()
    adapter.discover.return_value = "first"
    adapter.parse.return_value = ([{"section_key": "key"}], None)
    stop = Mock(side_effect=[False, False, True])
    report = collect(adapter, persist, TERM, DEPT, stop=stop, pace=lambda: None)
    assert report.status == "stopped"
    persist.assert_not_called()


def test_interval_paces_only_subsequent_reads():
    instant = [0.0]
    waits = []

    def wait(seconds):
        waits.append(seconds)
        instant[0] += seconds

    pace = interval_pacer(2, clock=lambda: instant[0], wait=wait)
    pace()
    pace()
    assert waits == [2]


def fixture_pages():
    main = f'<main data-term="{TERM}" data-department="{DEPT}">'
    return {
        "first": main + '<div data-section="SYN1001-01-00" data-campus="sinchon" '
        'data-status="open" data-syllabus="s1"><span data-title>Synthetic Course</span></div>'
        '<a data-next-page="second"></a></main>',
        "second": main + '<div data-section="SYN1002-01-00" data-campus="international" '
        'data-status="cancelled"><span data-title>Synthetic Cancelled</span></div></main>',
        "s1": f'<article data-section-key="{TERM}|sinchon|SYN1001-01-00">'
        '<p data-objectives>Synthetic objective</p></article>',
        "empty": main + "</main>",
        "blocked": '<main data-stop-reason="challenge"></main>',
        "auth": '<main data-stop-reason="authentication"></main>',
        "limited": '<main data-stop-reason="rate_limit"></main>',
    }


def test_offline_browser_pagination_syllabus_and_empty():
    channel = os.getenv("SYLLABUS_TEST_BROWSER")
    if not channel:
        pytest.skip("Set SYLLABUS_TEST_BROWSER to run the optional offline browser test")
    captured = []
    with offline_page(channel) as page:
        pages = fixture_pages()
        for first, status, reason in (
            ("first", "ok", None), ("empty", "empty", None),
            ("blocked", "stopped", "challenge"), ("auth", "stopped", "authentication"),
            ("limited", "stopped", "rate_limit"),
        ):
            portal = FixturePortal(page, pages, {(TERM, DEPT): first})
            report = collect(portal, lambda rows: captured.extend(rows) or len(rows),
                             TERM, DEPT, stop=lambda: False, pace=lambda: None)
            assert (report.status, report.reason) == (status, reason)
    assert len(captured) == 2
    assert captured[0]["payload"]["syllabus"] == {"objectives": "Synthetic objective"}
    assert captured[1]["payload"]["status"] == "cancelled"
    assert "on conflict (resource_key, content_sha256, source_observation_key) do nothing" in render_snapshot_sql(captured)
