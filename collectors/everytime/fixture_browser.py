"""Network-free inspection of synthetic Everytime-shaped pages."""

import re
from datetime import UTC, datetime
from hashlib import sha256

from collectors.common.collection import (
    CollectionStopped,
    InvalidPage,
    TemporaryFailure,
)

TOKEN = re.compile(r"[a-zA-Z0-9_-]{1,80}")
TERM = re.compile(r"(?:19|20)[0-9]{2}-[1-4]")
COURSE_CODE = re.compile(r"[A-Z]{3}[0-9]{4}")
STOP_REASONS = {"authentication", "challenge", "rate_limit", "access_denied"}
MAX_PAGES = 25
MAX_NODES = 200
MAX_HTML = 512 * 1024


def checked(pattern, value):
    if not value or not pattern.fullmatch(value):
        raise InvalidPage("invalid_field")
    return value


def optional_term(value):
    return checked(TERM, value) if value is not None else None


def observation_time(value):
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo is None:
            raise ValueError
        return stamp.astimezone(UTC).isoformat()
    except (ValueError, TypeError, OverflowError):
        raise InvalidPage("invalid_observed_at") from None


def opaque_key(scope, value):
    return sha256(f"{scope}\0{value}".encode()).hexdigest()


def integer(node, name, maximum):
    value = node.get_attribute(name)
    if value is None:
        return None
    if not re.fullmatch(r"[0-9]{1,9}", value) or int(value) > maximum:
        raise InvalidPage("invalid_count")
    return int(value)


def elements(root, selector):
    items = root.locator(selector)
    if items.count() > MAX_NODES:
        raise InvalidPage("too_many_rows")
    return items.all()


class FixtureBrowser:
    def __init__(self, page, fetch, *, stop=lambda: False):
        self.page = page
        self.fetch = fetch
        self.stop = stop

    def open(self, token, kind):
        checked(TOKEN, token)
        for attempt in range(2):
            if self.stop():
                raise CollectionStopped("cancelled")
            try:
                content = self.fetch(token)
                break
            except TemporaryFailure:
                if attempt:
                    raise
            except KeyError:
                raise InvalidPage("missing_fixture") from None
        if not isinstance(content, str) or len(content.encode()) > MAX_HTML:
            raise InvalidPage("invalid_fixture")
        self.page.set_content(content, wait_until="domcontentloaded")
        signal = self.page.locator("[data-stop-reason]")
        if signal.count():
            reason = signal.first.get_attribute("data-stop-reason")
            raise CollectionStopped(reason if reason in STOP_REASONS else "cancelled")
        root = self.page.locator("main[data-view]")
        if root.count() != 1 or root.get_attribute("data-view") != kind:
            raise InvalidPage("unexpected_view")
        return root

    def search(self, start, *, area, term=None, board=None):
        root = self.open(start, "search")
        if (root.get_attribute("data-area") != area or root.get_attribute("data-term") != term
                or root.get_attribute("data-board") != board):
            raise InvalidPage("unexpected_search_scope")
        details = [checked(TOKEN, item.get_attribute("data-detail")) for item in elements(root, "[data-detail]")]
        return list(dict.fromkeys(details))

    def collect(self, start, area, parser, *, term=None, board=None, live=False):
        if live:
            raise CollectionStopped("permission_required")
        items = []
        for detail in self.search(start, area=area, term=term, board=board):
            cursor = detail
            visited = set()
            while cursor is not None:
                if cursor in visited or len(visited) >= MAX_PAGES:
                    raise InvalidPage("repeated_or_excessive_page")
                visited.add(cursor)
                root = self.open(cursor, area)
                if (root.get_attribute("data-detail-key") != detail
                        or (term is not None and root.get_attribute("data-term") != term)):
                    raise InvalidPage("detail_scope_mismatch")
                items.extend(parser(root, detail))
                if len(items) > 5000:
                    raise InvalidPage("too_many_items")
                cursor = root.get_attribute("data-next")
        if self.stop():
            raise CollectionStopped("cancelled")
        return items
