"""Check published Yonsei GET documents without retaining their original bodies."""

import argparse
import json
import os
import re
from datetime import UTC, datetime
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from collectors.yonsei.live_pilot import APPROVAL, ENTRY, live_allowed, stop_reason

CURRICULUM = "https://economics.yonsei.ac.kr/economics/department/curriculum.do"
TARGETS = {"portal-entry": ENTRY, "economics-curriculum": CURRICULUM}
MAX_BYTES = 2 * 1024 * 1024
COURSE = re.compile(r"ECO\d{4}")
ROOT = Path(__file__).resolve().parents[2]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class CurriculumRows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.codes = set()
        self.in_cell = False
        self.cell = []

    def handle_starttag(self, tag, attrs):
        if tag == "td":
            self.in_cell = True
            self.cell = []

    def handle_data(self, data):
        if self.in_cell:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag == "td" and self.in_cell:
            code = "".join(self.cell).strip()
            if COURSE.fullmatch(code):
                self.codes.add(code)
            self.in_cell = False


def describe(name, body):
    html = body.decode("utf-8-sig")
    if re.search(r"<title[^>]*>[^<]*(captcha|access denied|just a moment|접근 차단)", html, re.IGNORECASE):
        return {"state": "challenge"}
    if name == "portal-entry":
        if "<base" in html and "singleFrame.clx.js" in html:
            return {"state": "public_shell_only", "section_count": 0}
    elif "학부교과목" in html:
        rows = CurriculumRows()
        rows.feed(html)
        if rows.codes:
            return {"state": "course_definitions_only", "course_definition_count": len(rows.codes),
                    "section_count": 0}
    return {"state": "format_unverified"}


def read_page(response, deadline, clock):
    body = bytearray()
    while len(body) <= MAX_BYTES:
        if clock() >= deadline:
            return None, "time_budget"
        chunk = response.read1(min(65536, MAX_BYTES + 1 - len(body)))
        if clock() >= deadline:
            return None, "time_budget"
        if not chunk:
            return body, None
        body.extend(chunk)
    return None, "body_too_large"


def probe(targets, max_requests, max_seconds, *, opener=None, clock=monotonic, pace=None):
    opener = opener or build_opener(ProxyHandler({}), NoRedirect())
    started = clock()
    events = []
    result = {"observed_at": datetime.now(UTC).isoformat(), "requests": events}
    for name in targets:
        for attempt in range(2):
            if len(events) >= max_requests:
                return {**result, "stop_reason": "request_budget", "elapsed_seconds": round(clock() - started, 2)}
            if pace:
                pace()
            remaining = max_seconds - (clock() - started)
            if remaining <= 0:
                return {**result, "stop_reason": "time_budget", "elapsed_seconds": round(clock() - started, 2)}
            event = {"target": name, "method": "GET", "elapsed_seconds": round(clock() - started, 2)}
            events.append(event)
            try:
                with opener.open(Request(TARGETS[name], headers={"Accept": "text/html"}),
                                 timeout=min(15, remaining)) as response:
                    event["status"] = response.status
                    headers = {key.lower(): value for key, value in response.headers.items()}
                    reason = stop_reason(response.status, headers)
                    if reason:
                        event["state"] = reason
                    elif response.status != 200 or response.headers.get_content_type() != "text/html":
                        event["state"] = "format_unverified"
                    else:
                        body, reason = read_page(response, started + max_seconds, clock)
                        if reason:
                            event["state"] = reason
                        else:
                            event.update(describe(name, body), sha256=sha256(body).hexdigest())
            except HTTPError as error:
                error.close()
                event["status"] = error.code
                headers = {key.lower(): value for key, value in error.headers.items()} if error.headers else {}
                event["state"] = stop_reason(error.code, headers) or (
                    "temporary" if error.code in {502, 503, 504} else "http_error"
                )
            except (URLError, TimeoutError, OSError):
                event["state"] = "temporary"
            except UnicodeError:
                event["state"] = "format_unverified"
            if event["state"] == "temporary" and attempt == 0:
                continue
            if event["state"] not in {"public_shell_only", "course_definitions_only"}:
                return {**result, "stop_reason": event["state"], "elapsed_seconds": round(clock() - started, 2)}
            break
    return {**result, "stop_reason": None, "elapsed_seconds": round(clock() - started, 2)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("targets", nargs="+", choices=TARGETS)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--approval-record", choices=[APPROVAL])
    parser.add_argument("--max-requests", type=int, choices=range(1, 5), default=2)
    parser.add_argument("--max-seconds", type=int, choices=range(10, 91), default=45)
    args = parser.parse_args()
    targets = tuple(dict.fromkeys(args.targets))
    if not args.live:
        print(json.dumps({"mode": "dry-run", "targets": targets, "network_requests": 0, "database_writes": 0}))
        return 0
    if not live_allowed(args.approval_record):
        parser.exit(2, "Live probe requires D26 and both live collection flags.\n")
    lock = ROOT / "artifacts/private/yonsei-live.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        parser.exit(2, "A live Yonsei request run is already locked.\n")
    try:
        result = probe(targets, args.max_requests, args.max_seconds)
        print(json.dumps(result, ensure_ascii=False))
    except KeyboardInterrupt:
        return 130
    finally:
        os.close(descriptor)
        lock.unlink()
    return int(result["stop_reason"] is not None)


if __name__ == "__main__":
    raise SystemExit(main())
