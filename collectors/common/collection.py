"""Bounded collection workflow shared by provider adapters."""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from time import monotonic, sleep
from typing import Protocol


class TemporaryFailure(Exception):
    """Retryable transport error."""


class CollectionStopped(Exception):
    """Cancellation or an authentication, rate-limit, or challenge stop signal."""


class InvalidPage(Exception):
    """Page identity or pagination failed validation."""


class PortalAdapter(Protocol):
    def discover(self, term: str, department: str) -> str: ...
    def fetch(self, page_id: str) -> str: ...
    def parse(self, html: str, term: str, department: str) -> tuple[list[dict], str | None]: ...


@dataclass(frozen=True)
class CollectionReport:
    status: str
    pages: int = 0
    rows: int = 0
    inserted: int = 0
    stale: bool = False
    reason: str | None = None


def interval_pacer(seconds, *, clock=monotonic, wait=sleep):
    if seconds < 0:
        raise ValueError("Invalid pace interval")
    ready = clock()

    def pace():
        nonlocal ready
        if (remaining := ready - clock()) > 0:
            wait(remaining)
        ready = clock() + seconds

    return pace


def collect(adapter, persist, term, department, *, stop, pace, live=False,
            last_success: datetime | None = None, now: datetime | None = None):
    # Batch collection stays off until the separate live pilot validates row selectors.
    if live:
        return CollectionReport("permission_required")

    stale = last_success is None or (now or datetime.now(UTC)) - last_success > timedelta(days=1)
    pages, snapshots = set(), {}
    try:
        if stop():
            raise CollectionStopped
        page = adapter.discover(term, department)
        while page:
            if page in pages or len(pages) >= 50:
                raise InvalidPage
            for attempt in range(2):
                if stop():
                    raise CollectionStopped
                pace()
                try:
                    html = adapter.fetch(page)
                    rows, next_page = adapter.parse(html, term, department)
                    break
                except TemporaryFailure:
                    if attempt:
                        raise
            pages.add(page)
            for item in rows:
                key = item["section_key"]
                if key in snapshots:
                    raise InvalidPage
                payload = json.dumps(item, ensure_ascii=False, sort_keys=True)
                snapshots[key] = {
                    "resource_key": key,
                    "content_sha256": hashlib.sha256(payload.encode()).hexdigest(),
                    "payload": item,
                }
            page = next_page
        if stop():
            raise CollectionStopped
    except CollectionStopped as error:
        reason = str(error)
        if reason not in {"authentication", "rate_limit", "challenge"}:
            reason = "cancelled"
        return CollectionReport("stopped", len(pages), len(snapshots), stale=stale, reason=reason)
    except (TemporaryFailure, InvalidPage):
        return CollectionReport("failed", len(pages), len(snapshots), stale=stale)
    if not snapshots:
        return CollectionReport("empty", len(pages), stale=stale)
    return CollectionReport("ok", len(pages), len(snapshots), persist(list(snapshots.values())))


def render_snapshot_sql(snapshots):
    encoded = json.dumps(snapshots, ensure_ascii=False).encode().hex()
    return f"""insert into private.portal_collection_snapshots (resource_key, content_sha256, payload)
select resource_key, content_sha256, payload
from jsonb_to_recordset(convert_from(decode('{encoded}', 'hex'), 'UTF8')::jsonb)
as s(resource_key text, content_sha256 text, payload jsonb)
on conflict (resource_key, content_sha256, source_observation_key) do nothing;
"""
