"""Yonsei course and syllabus fixture adapter. Selectors are for synthetic HTML."""

import re

from collectors.common.collection import CollectionStopped, InvalidPage

ID = re.compile(r"[A-Za-z0-9_-]{1,50}")
SECTION = re.compile(r"[A-Z]{3}\d{4}-\d+-\d+")


class FixturePortal:
    def __init__(self, page, pages, start_pages):
        self.page = page
        self.pages = pages
        self.start_pages = start_pages

    def discover(self, term, department):
        page_id = self.start_pages.get((term, department))
        if not page_id:
            raise InvalidPage
        return page_id

    def fetch(self, page_id):
        if not ID.fullmatch(page_id) or page_id not in self.pages:
            raise InvalidPage
        html = self.pages[page_id]
        if isinstance(html, Exception):
            raise html
        return html

    def parse(self, html, term, department):
        self.page.set_content(html, wait_until="domcontentloaded")
        self.check_stop()
        root = self.page.locator("main[data-term][data-department]")
        if (root.count() != 1 or root.get_attribute("data-term") != term
                or root.get_attribute("data-department") != department):
            raise InvalidPage
        items = []
        for row in root.locator("[data-section][data-campus]").all():
            section = row.get_attribute("data-section") or ""
            campus = row.get_attribute("data-campus")
            status = row.get_attribute("data-status")
            syllabus = row.get_attribute("data-syllabus")
            if (not SECTION.fullmatch(section) or campus not in {"sinchon", "international"}
                    or status not in {"open", "cancelled"} or (syllabus and not ID.fullmatch(syllabus))):
                raise InvalidPage
            label = row.locator("[data-title]")
            if label.count() != 1 or not label.inner_text().strip():
                raise InvalidPage
            items.append({
                "section_key": f"{term}|{campus}|{section}", "status": status,
                "title": label.inner_text().strip(), "syllabus_fixture_id": syllabus,
            })
        next_page = root.locator("[data-next-page]")
        if next_page.count() > 1:
            raise InvalidPage
        token = next_page.get_attribute("data-next-page") if next_page.count() else None
        if token is not None and not ID.fullmatch(token):
            raise InvalidPage
        for item in items:
            if fixture_id := item["syllabus_fixture_id"]:
                item["syllabus"] = self.read_syllabus(fixture_id, item["section_key"])
        return items, token

    def read_syllabus(self, fixture_id, section_key):
        self.page.set_content(self.fetch(fixture_id), wait_until="domcontentloaded")
        self.check_stop()
        document = self.page.locator("article[data-section-key]")
        if document.count() != 1 or document.get_attribute("data-section-key") != section_key:
            raise InvalidPage
        summary = document.locator("[data-objectives]")
        if summary.count() != 1 or not summary.inner_text().strip():
            raise InvalidPage
        return {"objectives": summary.inner_text().strip()}

    def check_stop(self):
        signal = self.page.locator("[data-stop-reason]").first
        if signal.count():
            raise CollectionStopped(signal.get_attribute("data-stop-reason"))
