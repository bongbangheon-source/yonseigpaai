"""Bounded browser pilot for the published Yonsei public catalogue entry."""

import argparse
import asyncio
import json
import os
import re
from base64 import b64encode
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from urllib.parse import parse_qs, parse_qsl, unquote_plus, urlsplit

from collectors.yonsei import mileage_capture as mileage
from collectors.yonsei.request_payload import (
    parse_payload,
    payload_shape,
    sensitive_fields,
)

HOST = "underwood1.yonsei.ac.kr"
QUEUE_HOST = "nfl.yonsei.ac.kr"
QUEUE_PATH = "/ts.wseq"
ENTRY_PATH = "/com/lgin/SsoCtr/initExtPageWork.do"
PREVIEW_PATH = "/ui/thirdparty/smarteditor2/preview.html"
ENTRY = f"https://{HOST}{ENTRY_PATH}?link=handbList&locale=ko"
APPROVAL = "D26"
DEVICE_PATH = "/com/cnst/PropCtr/findClientDevice.do"
MENU_PATH = "/com/cmsv/MenuCtr/findMenu.do"
LANGUAGE_PATH = "/com/cmsv/MenuCtr/findMultiLangList.do"
CODE_PATH = "/com/csys/sscm/CodeCtr/findCodeComboList.do"
GROUP_CODE_PATH = "/com/csys/sscm/CodeCtr/findGroupCodeComboList.do"
TERM_PATH = "/sch/sles/SlessyCtr/findSlesYySmtScheList.do"
UNIT_PATH = "/sch/sles/SlescsCtr/findSchSlesHandbList.do"
SESSION_FIELDS_PATH = "/com/cnst/PropCtr/findMyGLIOList.do"
COURSE_PATH = "/sch/sles/SlessyCtr/findAtnlcHandbList.do"
NOTICE_PATH = "/com/csys/sscm/DataCtr/findMenuNoticeOne.do"
BUTTON_LOG_PATH = "/com/csys/ssst/SlogCtr/saveButtnLog.do"
TIME_PATH = "/com/cnst/PropCtr/findCurrTimeMillis.do"
QUEUE_RESULT = re.compile(rb'''\.result\s*=\s*["']\d{4}:(\d{3}):''')
LOCAL_QUEUE_HOLDS = {"unexpected_request", "unverified_read_request", "sensitive_request"}
POST_PURPOSE = {
    DEVICE_PATH: "INITIALIZATION_READ",
    MENU_PATH: "INITIALIZATION_READ",
    LANGUAGE_PATH: "LANGUAGE_RESOURCE",
    TERM_PATH: "COMMON_METADATA_READ",
    UNIT_PATH: "COMMON_METADATA_READ",
    CODE_PATH: "COMMON_METADATA_READ",
    GROUP_CODE_PATH: "COMMON_METADATA_READ",
    COURSE_PATH: "COURSE_READ",
    TIME_PATH: "PUBLIC_CLOCK_READ",
    NOTICE_PATH: "PUBLIC_NOTICE_READ",
    mileage.TERM_PATH: "COMMON_METADATA_READ",
    mileage.SUMMARY_PATH: "APPROVED_AGGREGATE_READ",
    mileage.RANK_PATH: "SENSITIVE",
    "/com/lgin/SsoCtr/checkMyLoginInfo.do": "SENSITIVE",
    SESSION_FIELDS_PATH: "GUEST_INITIALIZATION_READ",
}
DISCOVERY = {
    "/com/lgin/SsoCtr/checkMyLoginInfo.do",
    "/sch/sles/SlescsCtr/findSchSlesHandbList.do",
    "/sch/sles/SlessyCtr/findSlesYySmtScheList.do",
    "/sch/sles/SlessyCtr/findAtnlcHandbList.do",
}
STATIC_PREFIXES = ("/ui/", "/resource/")
STATIC_EXTENSIONS = (".js", ".css", ".json", ".clx", ".png", ".gif", ".jpg", ".jpeg", ".svg", ".ico",
                     ".woff", ".woff2", ".ttf", ".webp")
MAX_BODY = 8 * 1024 * 1024
FORM_URLENCODED = "application/x-www-form-urlencoded"
# The public client encodes its fallback menu M000000 and program P000000.
# These values validate the browser's existing form and are never sent as overrides.
PUBLIC_DEVICE_FIELDS = {"_menuId": b64encode(b"33386326").decode(), "_menuNm": "",
                        "_pgmId": b64encode(b"187406").decode()}
# The entry page publishes M105675 and P004512 for the public catalogue.
PUBLIC_MENU_FIELDS = {"menuId": "M105675", "_menuId": b64encode(b"10933612729312676000").decode(),
                      "_menuNm": "", "_pgmId": b64encode(b"41400855566").decode()}
CHALLENGE_TITLE = re.compile(rb"<title[^>]*>[^<]*(captcha|access denied|just a moment)", re.IGNORECASE)
KNOWN_DEVICE_FIELDS = frozenset({
    "clientDevice", "browser", "browserName", "browserVersion", "os", "osName", "osVersion",
    "screenWidth", "screenHeight", "userAgent", "data", "_data", "metadata", "_metadata",
    "parameters", "parameter", "request", "submission", "locale", "timezone", *PUBLIC_MENU_FIELDS, "sysCd",
})


def only(values):
    return lambda fields: fields == values


CATALOGUE_METADATA = {key: val for key, val in PUBLIC_MENU_FIELDS.items() if key.startswith("_")}


def public_notice(fields):
    expected = {**CATALOGUE_METADATA, "menuId": PUBLIC_MENU_FIELDS["menuId"]}
    return (fields.keys() == expected.keys() | {"seqno", "locale"}
            and all(fields[key] == value for key, value in expected.items())
            and isinstance(fields["seqno"], str) and bool(re.fullmatch(r"[0-9]{1,8}", fields["seqno"]))
            and fields["locale"] in ("", "ko"))


def dataset_rule(alias, kind, rows_match):
    def matches(fields):
        dataset = fields.get("dataset", {})
        return ({key: val for key, val in fields.items() if key != "dataset"} == CATALOGUE_METADATA
                and dataset.get("alias") == alias and dataset.get("kind") == kind
                and rows_match(dataset["rows"]))

    return matches


INITIAL_TERM_ROW = {
    **dict.fromkeys(("syy", "smtDivCd", "campsBusnsCd", "univCd", "faclyCd", "hy", "searchGbn", "kwd", "allKwd",
                     "engChg", "lang", "campsDivCd", "stuno", "xSlessyToken"), ""),
    "cdt": "%", "kwdDivCd": "1", "prnGbn": "false",
}
PUBLIC_CODE_ROWS = [
    {"outDS": ds, "cmmnCd": code, "useYn": "", "textMode": "", "sts": ""}
    for ds, code in (("dsHyDivCd", "SLES0880"), ("dsCdt", "SLES0890"), ("dsCampsDivCd", "CSYS0220"))
]
PUBLIC_GROUP_ROWS = [{"outDS": "dsSmtDivCd", "cmmnCd": "CSYS0090", "grpCd": "01", "useYn": "1",
                      "textMode": "", "addAttrbuseYn": "", "sts": ""}]


def public_units(rows):
    if len(rows) != 1:
        return False
    row = rows[0]
    fixed = {"level": "B", "lv3": "%", "sysinstDivCd": "%", "univGbn": "A", "findAuthGbn": "8"}
    if (row.keys() != fixed.keys() | {"dsNm", "lv1", "lv2", "syy", "smtDivCd"}
            or any(row[key] != val for key, val in fixed.items())
            or not re.fullmatch(r"202[3-7]", row["syy"]) or not re.fullmatch(r"[1-4][0-9]?", row["smtDivCd"])):
        return False
    if row["dsNm"] == "dsCampsBusnsCd":
        return row["lv1"] == row["lv2"] == "%"
    if row["dsNm"] == "dsUnivCd":
        return bool(re.fullmatch(r"s[0-9]{1,6}", row["lv1"])) and row["lv2"] == "%"
    return row["dsNm"] == "dsFaclyCd" and all(re.fullmatch(r"s[0-9]{1,6}", row[key]) for key in ("lv1", "lv2"))


def public_course(rows):
    if len(rows) != 1:
        return False
    row = rows[0]
    required = {"syy", "smtDivCd", "campsBusnsCd", "univCd", "faclyCd", "campsDivCd", "searchGbn", "xSlessyToken"}
    # The published browser encodes scalar values independently and preserves
    # the column names. The guest student field must be absent or empty.
    return (required <= row.keys() <= INITIAL_TERM_ROW.keys()
            and not any(row.get(key) for key in ("stuno", "kwd", "allKwd"))
            and all(isinstance(value, str) and len(value) <= 2048 and value.isascii()
                    for value in row.values())
            and all(row[key] for key in required))


POST_RULES = {
    DEVICE_PATH: ("form", only(PUBLIC_DEVICE_FIELDS), None),
    MENU_PATH: ("form", lambda fields: fields in ({**PUBLIC_MENU_FIELDS, "sysCd": "BIZ"},
                                                 {**PUBLIC_MENU_FIELDS, "sysCd": "MOB"}), DEVICE_PATH),
    LANGUAGE_PATH: ("exbuilder-form", dataset_rule("dmCond", "dm", lambda rows: rows in (
        [{"pgmId": "P000000"}], [{"pgmId": "P004512"}],
    )), MENU_PATH),
    CODE_PATH: ("exbuilder-form", dataset_rule("dsCommExbuilderCodeParam", "ds", only(PUBLIC_CODE_ROWS)),
                LANGUAGE_PATH),
    GROUP_CODE_PATH: ("exbuilder-form", dataset_rule("dsCommExbuilderCodeGrpParam", "ds", only(PUBLIC_GROUP_ROWS)),
                      CODE_PATH),
    TERM_PATH: ("exbuilder-form", dataset_rule("dmCond", "dm", only([INITIAL_TERM_ROW])), GROUP_CODE_PATH),
    SESSION_FIELDS_PATH: ("form", only({**CATALOGUE_METADATA, "columnList": ""}), TERM_PATH),
    UNIT_PATH: ("exbuilder-form", dataset_rule("dmCond", "dm", public_units), TERM_PATH),
    NOTICE_PATH: ("form", public_notice, SESSION_FIELDS_PATH),
    TIME_PATH: ("form", only(CATALOGUE_METADATA), SESSION_FIELDS_PATH),
    COURSE_PATH: ("exbuilder-form", dataset_rule("dmCond", "dm", public_course), TIME_PATH),
}


def inspect_guest_response(body):
    if not body.strip():
        return "empty"
    try:
        response = json.loads(body)
    except (ValueError, RecursionError):
        return "format_unverified"
    if response is not None and not isinstance(response, (dict, list)):
        return "format_unverified"
    pending = [response]
    while pending:
        current = pending.pop()
        if isinstance(current, list):
            pending.extend(current)
        elif isinstance(current, dict):
            for key, value in current.items():
                name = key.casefold()
                if name in {"username", "email", "phone", "mobile", "empno"} and value not in (None, ""):
                    return "private_fields"
                if name in {"authgroup", "roles", "permissions", "islogin"} and value not in (
                    None, "", {}, [], "{}", "[]", "null", False, "0", "false", "N",
                ):
                    return "private_fields"
            pending.extend(current.values())
    if sensitive_fields(response):
        return "private_fields"
    return "json_without_detected_private_fields"


def live_allowed(approval):
    return approval == APPROVAL and all(
        os.environ.get(key) == "1" for key in ("ENABLE_YONSEI_COLLECTION", "ENABLE_LIVE_COLLECTION")
    )


def device_fields(content_type, body):
    mime = content_type.partition(";")[0].strip().lower()
    if mime != FORM_URLENCODED or len(body) > 8192:
        return None
    # The URL-encoded browser form terminates the last field with a separator.
    return parse_qsl(body.removesuffix(b"&").decode("utf-8"), keep_blank_values=True, strict_parsing=True,
                     errors="strict", max_num_fields=32)


def matches_public_form(content_type, body, expected):
    try:
        fields = device_fields(content_type, body)
    except ValueError:
        return False
    return fields is not None and len(fields) == len(expected) and dict(fields) == expected


def public_device_form(content_type, body):
    return matches_public_form(content_type, body, PUBLIC_DEVICE_FIELDS)


def public_menu_form(content_type, body):
    return any(matches_public_form(content_type, body, {**PUBLIC_MENU_FIELDS, "sysCd": code})
               for code in ("BIZ", "MOB"))


def device_body_shape(content_type, body):
    if content_type.partition(";")[0].strip().lower() != FORM_URLENCODED or len(body) > 8192:
        return {"format": "uninspected"}
    try:
        fields = device_fields(content_type, body)
    except ValueError:
        try:
            decoded = unquote_plus(body.decode("utf-8"), errors="strict")
            value = json.loads(decoded)
        except (ValueError, RecursionError):
            return {"format": "invalid_form"}
        report = {"format": "json_in_form", "type": type(value).__name__}
        if isinstance(value, (dict, list)):
            report["empty"] = not value
        return report
    report = []
    for name, value in fields:
        try:
            decoded = json.loads(value)
        except (ValueError, RecursionError):
            value_type = "empty" if not value else "text"
        else:
            value_type = type(decoded).__name__
        report.append({"name": name if name in KNOWN_DEVICE_FIELDS else None, "type": value_type})
    return {"format": "form", "fields": report}


def official_origin(parsed):
    return (parsed.scheme == "https" and parsed.hostname == HOST and parsed.port in (443, None)
            and parsed.username is None and parsed.password is None)


def request_kind(url, method):
    parsed = urlsplit(url)
    if not official_origin(parsed):
        return None
    if parsed.path == ENTRY_PATH and method == "GET":
        values = parse_qs(parsed.query, keep_blank_values=True)
        return "entry" if values == {"link": ["handbList"], "locale": ["ko"]} else None
    if parsed.path == PREVIEW_PATH and method == "GET":
        values = parse_qs(parsed.query, keep_blank_values=True)
        if (values.keys() == {"width", "height", "menuId", "pgmId"}
                and values["menuId"] == [PUBLIC_MENU_FIELDS["menuId"]] and values["pgmId"] == ["P004512"]
                and all(len(values[key]) == 1 and re.fullmatch(r"[0-9]{1,4}", values[key][0])
                        for key in ("width", "height"))):
            return "static"
        return None
    if parsed.path in DISCOVERY and method == "POST":
        return "read_request"
    if parsed.path == DEVICE_PATH and method == "POST" and not parsed.query:
        return "browser_type"
    if parsed.path == MENU_PATH and method == "POST" and not parsed.query:
        return "public_menu"
    if (method == "GET" and parsed.path.startswith(STATIC_PREFIXES)
            and parsed.path.endswith(STATIC_EXTENSIONS)
            and not any(part in {".", ".."} for part in parsed.path.split("/"))
            and "%" not in parsed.path):
        return "static"
    return None


def queue_operation(request):
    """Recognize the official client's anonymous queue transport without retaining its values."""
    url = urlsplit(request.url)
    if (request.method != "GET" or request.resource_type != "script" or url.scheme != "https"
            or url.netloc not in {QUEUE_HOST, f"{QUEUE_HOST}:443"} or url.path != QUEUE_PATH
            or "authorization" in request.headers):
        return None
    parts = url.query.split("&")
    if not re.fullmatch(r"[0-9]{13}", parts[-1]):
        return None
    try:
        fields = dict(parse_qsl("&".join(parts[:-1]), strict_parsing=True, max_num_fields=9))
    except ValueError:
        return None
    opcode = fields.get("opcode")
    operations = {"5101": "enter", "5002": "wait", "5003": "keepalive", "5004": "complete"}
    if (opcode not in operations or len(fields) != len(parts) - 1
            or fields.get("prefix") != f"NetFunnel.gRtype={opcode};"
            or fields.get("js") != "yes" or not re.fullmatch(r"[0-9]{1,12}", fields.get("nfid", ""))):
        return None
    keys = {"opcode", "nfid", "prefix", "js"}
    if opcode != "5004":
        keys |= {"sid", "aid"}
        if fields.get("sid") != "service_1" or fields.get("aid") != "act_2":
            return None
    if opcode != "5101":
        keys.add("key")
        if not re.fullmatch(r"[A-Za-z0-9./_+=:-]{1,768}", fields.get("key", "")):
            return None
    if "ttl" in fields and opcode in {"5101", "5002"} and re.fullmatch(r"[0-9]{1,2}", fields["ttl"]):
        keys.add("ttl")
    return operations[opcode] if fields.keys() == keys else None


def review_post(request, prior, *, queued_search=False, allowed_mileage_path=None, mileage_scope=mileage.SAMPLE):
    from playwright.async_api import Error

    url = urlsplit(request.url)
    content_type = request.headers.get("content-type", "")
    mime = content_type.partition(";")[0].strip().lower()
    body = request.post_data_buffer or b""
    parsed_format, fields = parse_payload(content_type, body)
    try:
        playwright_parsed = getattr(request, "post_data", None) is not None and request.post_data_json is not None
    except (Error, ValueError, RecursionError):
        playwright_parsed = False
    purpose = POST_PURPOSE.get(url.path, "UNKNOWN")
    rule = POST_RULES.get(url.path)
    if url.path == allowed_mileage_path and url.path in {mileage.TERM_PATH, mileage.SUMMARY_PATH}:
        summary = url.path == mileage.SUMMARY_PATH
        rule = ("exbuilder-form", dataset_rule("dmCond", "dm", lambda rows: mileage.public_mileage_form(
            rows, summary=summary, scope=mileage_scope)), mileage.TERM_PATH if summary else COURSE_PATH)
    classification = "UNKNOWN"
    dataset_name = None
    unit_term = None
    mileage_mismatch = None
    if not official_origin(url) or url.query:
        classification = "OUT_OF_SCOPE"
    elif (purpose == "SENSITIVE" or "authorization" in request.headers
          or (url.path != COURSE_PATH and sensitive_fields(fields))):
        classification = "SENSITIVE"
    elif (rule and (url.path not in {TIME_PATH, COURSE_PATH} or queued_search)
          and (url.path not in {mileage.TERM_PATH, mileage.SUMMARY_PATH} or url.path == allowed_mileage_path)):
        expected_format, validate, prerequisite = rule
        if parsed_format == expected_format and (prerequisite is None or prerequisite in prior) and validate(fields):
            if url.path == UNIT_PATH:
                row = fields["dataset"]["rows"][0]
                dataset_name = row["dsNm"]
                unit_term = f'{row["syy"]}-{row["smtDivCd"].removesuffix("0")}'
            classification = purpose
        elif url.path == allowed_mileage_path and parsed_format == expected_format:
            rows = fields.get("dataset", {}).get("rows", [])
            if len(rows) == 1 and isinstance(rows[0], dict):
                mileage_mismatch = sorted(key for key, value in mileage.identity(mileage_scope).items()
                                          if rows[0].get(key) != value)
    return {
        "path": url.path if official_origin(url) and url.path in POST_PURPOSE else None,
        "method": "POST",
        "purpose": purpose if official_origin(url) else "OUT_OF_SCOPE",
        "classification": classification,
        "dataset": dataset_name,
        "unit_term": unit_term,
        "mime": mime if mime in {FORM_URLENCODED, "application/json", "application/xml", "text/xml",
                                  "multipart/form-data", "text/plain"} else None,
        "format": parsed_format,
        "bytes": len(body),
        "playwright_parsed": playwright_parsed,
        "body": payload_shape(fields),
        "mileage_identity_mismatch": mileage_mismatch,
    }


def stop_reason(status, headers=None):
    if status in {401, 403}:
        return "access_denied"
    if status == 429 or (headers and "retry-after" in headers):
        return "rate_limit"
    if headers and headers.get("cf-mitigated") == "challenge":
        return "challenge"
    if 300 <= status < 400:
        return "redirect_requires_review"
    return None


def catalogue_document_shape(document):
    if not isinstance(document, dict):
        return {"type": type(document).__name__}
    rows = document.get("dsSles251")
    result = {"type": "object", "datasets": ["dsSles251"] if "dsSles251" in document else [],
              "rows": len(rows) if isinstance(rows, list) else None}
    if isinstance(rows, list):
        fields = {"syy", "smtDivCd", "campsDivNm", "estblDeprtNm", "rmvlcYn", "prctsCorseDvclsNo"}
        for key in fields:
            values = {str(row.get(key) or "") for row in rows if isinstance(row, dict)}
            result[key] = sorted({value if re.fullmatch(
                r"(?:[0-9]{1,4}|[NY]|(?:(?:상경대학\s*)?경제학(?:부|전공)|(?:신촌|국제)(?:캠퍼스)?))?", value,
            ) else "other" for value in values})
    return result


class PilotRoutes:
    def __init__(self, max_requests, *, search_flow=False):
        self.max_requests = max_requests
        self.visited = []
        self.blocked = set()
        self.cache = {}
        self.halted = asyncio.Event()
        self.guest_ready = asyncio.Event()
        self.units_ready = asyncio.Event()
        self.department_ready = {}
        self.stop = None
        self.device_body = None
        self.menu_body = None
        self.posts = []
        self.post_reviews = []
        self.search_flow = search_flow
        self.search_submitted = False
        self.queue_admitted = False
        self.queue_completed = asyncio.Event()
        self.course_sent = False
        self.mileage_armed = False
        self.mileage_scope = mileage.SAMPLE
        self.mileage_terms = []
        self.mileage_reason = None
        self.mileage_terms_ready = asyncio.Event()
        self.mileage_summary_ready = asyncio.Event()
        self.mileage_capture = None
        self.suppressed_button_logs = 0
        self.pending = {}
        self.network_idle = asyncio.Event()
        self.network_idle.set()
        self.started_at = monotonic()

    def elapsed(self):
        return round(monotonic() - self.started_at, 2)

    def department_list(self, term):
        return self.department_ready.setdefault(term, asyncio.Event())

    def begin_search(self):
        if self.search_submitted and not self.queue_completed.is_set():
            raise RuntimeError("Previous catalogue queue did not complete")
        self.search_submitted = True
        self.queue_admitted = False
        self.queue_completed.clear()
        self.course_sent = False
        self.posts = [path for path in self.posts if path != TIME_PATH]

    def halt(self, reason):
        if self.stop is None or reason in {"access_denied", "rate_limit", "challenge", "queue_access_denied"}:
            self.stop = reason
            self.halted.set()

    def begin_mileage(self, scope):
        self.mileage_scope = scope
        self.mileage_terms = []
        self.mileage_reason = None
        self.mileage_capture = None
        self.mileage_terms_ready.clear()
        self.mileage_summary_ready.clear()
        self.posts = [path for path in self.posts if path not in {mileage.TERM_PATH, mileage.SUMMARY_PATH}]
        self.mileage_armed = True

    async def handle(self, route):
        url = urlsplit(route.request.url)
        known_path = url.path in POST_PURPOSE or url.path in {ENTRY_PATH, PREVIEW_PATH}
        timing = {"method": route.request.method, "path": url.path if official_origin(url) and known_path else None,
                  "created_seconds": self.elapsed(), "phase": "queued"}
        self.pending[id(route)] = timing
        self.network_idle.clear()
        try:
            await self.handle_request(route)
        finally:
            self.pending.pop(id(route), None)
            if not self.pending:
                self.network_idle.set()

    async def handle_request(self, route):
        from playwright.async_api import Error

        request = route.request
        url = urlsplit(request.url)
        timing = self.pending.get(id(route), {})
        operation = queue_operation(request) if self.search_flow and self.search_submitted else None
        if operation == "complete" and not self.queue_admitted:
            operation = None
        cleanup = operation == "complete" and self.queue_admitted
        finish_after_local_hold = cleanup and self.stop in LOCAL_QUEUE_HOLDS
        if self.stop and not finish_after_local_hold:
            await route.abort()
            return
        if official_origin(url) and url.path == BUTTON_LOG_PATH and request.method == "POST":
            # Optional button-use telemetry is independent of the catalogue read.
            self.suppressed_button_logs += 1
            await route.abort()
            return
        if (official_origin(url) and request.method == "POST" and not self.mileage_armed
                and self.mileage_terms_ready.is_set()
                and url.path in {mileage.TERM_PATH, mileage.SUMMARY_PATH, mileage.RANK_PATH}):
            # Closing an unavailable popup can race its automatic follow-up request.
            self.blocked.add((HOST, url.path))
            await route.abort()
            return
        kind = request_kind(request.url, request.method)
        if operation:
            kind = "queue"
        elif kind is None and request.resource_type in {"image", "font", "media", "stylesheet"}:
            await route.abort()
            return
        if request.method == "POST":
            search_allowed = (self.search_submitted and self.queue_admitted and self.guest_ready.is_set()
                              and not self.course_sent)
            allowed_mileage_path = None
            if self.mileage_armed and self.guest_ready.is_set() and self.queue_completed.is_set():
                if mileage.TERM_PATH not in self.posts:
                    allowed_mileage_path = mileage.TERM_PATH
                elif self.mileage_terms_ready.is_set() and mileage.SUMMARY_PATH not in self.posts:
                    allowed_mileage_path = mileage.SUMMARY_PATH
            review = review_post(request, self.posts, queued_search=search_allowed,
                                 allowed_mileage_path=allowed_mileage_path, mileage_scope=self.mileage_scope)
            self.post_reviews.append(review)
            if url.path in {DEVICE_PATH, MENU_PATH}:
                shape = device_body_shape(request.headers.get("content-type", ""), request.post_data_buffer or b"")
                if url.path == DEVICE_PATH:
                    self.device_body = shape
                else:
                    self.menu_body = shape
            if review["classification"] in {"UNKNOWN", "SENSITIVE", "OUT_OF_SCOPE"}:
                self.blocked.add((url.hostname or "", url.path))
                if (review["classification"] == "SENSITIVE" and url.path == mileage.RANK_PATH
                        and (self.mileage_capture is not None or self.mileage_armed)):
                    # The popup can request individual rankings after rendering the aggregate.
                    await route.abort()
                    return
                if (review["classification"] == "UNKNOWN" and self.mileage_armed
                        and url.path in {mileage.TERM_PATH, mileage.SUMMARY_PATH}):
                    # A known read with a changed target/shape is rejected before transmission.
                    self.mileage_reason = "unverified_read_request"
                    self.mileage_terms_ready.set()
                    self.mileage_summary_ready.set()
                    await route.abort()
                    return
                if review["classification"] == "SENSITIVE":
                    self.halt("sensitive_request")
                else:
                    self.halt({DEVICE_PATH: "unexpected_device_payload", MENU_PATH: "unexpected_menu_payload"}.get(
                        url.path, "unverified_read_request" if url.path in POST_PURPOSE else "unexpected_request",
                    ))
                await route.abort()
                return
        elif kind is None:
            self.blocked.add((url.hostname or "", url.path))
            self.halt("mutation_request" if request.method in {"PUT", "PATCH", "DELETE"} else "unexpected_request")
            await route.abort()
            return
        if request.url in self.cache and kind == "static":
            headers, body = self.cache[request.url]
            await route.fulfill(status=200, headers=headers, body=body)
            return
        for attempt in range(1 if kind == "queue" else 2):
            if len(self.visited) >= self.max_requests:
                self.halt("request_budget")
                await route.abort()
                return
            if self.stop and not (cleanup and self.stop in LOCAL_QUEUE_HOLDS):
                await route.abort()
                return
            entry = {"method": request.method, "path": url.path, "status": None,
                     "classification": ("OFFICIAL_QUEUE" if operation else
                                        review["classification"] if request.method == "POST" else "PAGE_RESOURCE"),
                     "elapsed_seconds": self.elapsed(),
                     "created_seconds": timing.get("created_seconds")}
            if operation:
                entry["operation"] = operation
            self.visited.append(entry)
            if request.method == "POST":
                self.posts.append(url.path)
                if url.path == COURSE_PATH:
                    self.course_sent = True
            timing.update(phase="transmitting", sent_seconds=entry["elapsed_seconds"])
            try:
                # Inspect the genuine response before releasing it to the browser.
                response = await route.fetch(max_redirects=0, max_retries=0, timeout=15000)
            except Error:
                self.halt("transport_error")
                await route.abort()
                return
            try:
                entry["status"] = response.status
                entry["response_seconds"] = self.elapsed()
                timing["phase"] = "reading_response"
                if reason := stop_reason(response.status, response.headers):
                    self.halt(reason)
                    await route.abort()
                    return
                if kind != "queue" and response.status in {502, 503, 504} and attempt == 0 and request.method == "GET":
                    continue
                if response.status != 200:
                    self.halt("http_error")
                    await route.abort()
                    return
                body = await response.body()
                entry["body_seconds"] = self.elapsed()
                if self.stop and not (cleanup and self.stop in LOCAL_QUEUE_HOLDS):
                    await route.abort()
                    return
                if len(body) > MAX_BODY:
                    self.halt("body_too_large")
                    await route.abort()
                    return
                if "text/html" in response.headers.get("content-type", "") and CHALLENGE_TITLE.search(body):
                    self.halt("challenge")
                    await route.abort()
                    return
                if operation:
                    match = QUEUE_RESULT.search(body)
                    entry["queue_code"] = int(match[1]) if match else None
                    if entry["queue_code"] in {301, 302}:
                        self.halt("queue_access_denied")
                        await route.abort()
                        return
                    if operation in {"enter", "wait"} and entry["queue_code"] == 200:
                        self.queue_admitted = True
                if url.path in {mileage.TERM_PATH, mileage.SUMMARY_PATH}:
                    summary = url.path == mileage.SUMMARY_PATH
                    parse_started = monotonic()
                    try:
                        if not body.strip():
                            raise ValueError("empty_http_body")
                        document = json.loads(body)
                        if sensitive_fields(document):
                            raise ValueError("mileage_private_fields")
                        rows = mileage.public_rows(document, summary=summary)
                        if summary:
                            self.mileage_capture = rows and mileage.save_summary(
                                body, rows, source_url=f"https://{HOST}{mileage.SUMMARY_PATH}",
                                root=Path(__file__).resolve().parents[2] / "artifacts/private",
                                scope=self.mileage_scope,
                            )
                            if not self.mileage_capture:
                                self.mileage_reason = "official_summary_unavailable"
                        else:
                            self.mileage_terms = sorted({mileage.term_key(row) for row in rows
                                if re.fullmatch(r"20[0-9]{2}-[1-4]", mileage.term_key(row))})
                    except (ValueError, RecursionError) as error:
                        entry["validation_reason"] = (str(error) if type(error) is ValueError
                                                      else "mileage_json_unverified")
                        if entry["validation_reason"] == "mileage_private_fields":
                            self.halt("public_mileage_response_unverified")
                        self.mileage_reason = ("empty_http_body" if entry["validation_reason"] == "empty_http_body"
                                               else "public_mileage_response_unverified")
                        self.mileage_terms_ready.set()
                        self.mileage_summary_ready.set()
                        await route.abort()
                        return
                    entry["rows"] = len(rows)
                    entry["parse_ms"] = round(1000 * (monotonic() - parse_started), 3)
                if url.path == SESSION_FIELDS_PATH:
                    entry["response_bytes"] = len(body)
                    entry["guest_response"] = inspect_guest_response(body)
                    if entry["guest_response"] in {"format_unverified", "private_fields"}:
                        self.halt("guest_response_review")
                        await route.abort()
                        return
                if url.path == COURSE_PATH:
                    try:
                        course_document = json.loads(body)
                    except (RecursionError, ValueError):
                        course_document = None
                    entry["course_response_shape"] = catalogue_document_shape(course_document)
                    if sensitive_fields(course_document):
                        self.halt("course_private_fields")
                        await route.abort()
                        return
                headers = {key: value for key, value in response.headers.items()
                           if key.lower() not in {"content-encoding", "content-length", "transfer-encoding"}}
                if kind == "static" and "set-cookie" not in headers:
                    self.cache[request.url] = (headers, body)
                await route.fulfill(status=200, headers=headers, body=body)
                entry["delivered_seconds"] = self.elapsed()
                if operation == "complete" and entry["queue_code"] == 200:
                    self.queue_completed.set()
                if url.path == SESSION_FIELDS_PATH:
                    self.guest_ready.set()
                elif url.path == UNIT_PATH:
                    self.units_ready.set()
                    if review["dataset"] == "dsFaclyCd":
                        self.department_list(review["unit_term"]).set()
                elif url.path == mileage.TERM_PATH:
                    self.mileage_terms_ready.set()
                elif url.path == mileage.SUMMARY_PATH:
                    self.mileage_summary_ready.set()
                return
            finally:
                with suppress(Error):
                    await response.dispose()


async def frame_state(page):
    labels = ("조회", "학년도", "학기", "캠퍼스", "대학", "학과", "전공", "수강편람", "강의계획서", "엑셀")
    return [await frame.evaluate("""labels => {
        const text = document.body?.innerText || '';
        return {
            title: document.title === 'contents/com/frame/singleFrame' ? 'shell' :
                (document.title.includes('수강편람') ? 'catalogue' : (document.title ? 'other' : 'empty')),
            labels: labels.filter(label => text.includes(label)),
            inputs: document.querySelectorAll('input, select, [role=combobox]').length,
            tables: document.querySelectorAll('table, [role=grid]').length,
            buttons: document.querySelectorAll('button, [role=button]').length,
            iframes: document.querySelectorAll('iframe').length
        };
    }""", list(labels)) for frame in page.frames]


async def pilot(channel, max_requests, *, headed=False, max_seconds=300, after_initialize=None,
                capture_failure=False, assist_seconds=0, search_flow=False):
    from playwright.async_api import Error, async_playwright

    from collectors.yonsei.catalogue_ui import (
        observe_assisted_search,
        save_failure_diagnostics,
    )

    async def close_socket(socket):
        await socket.close()

    routes = PilotRoutes(max_requests, search_flow=search_flow)
    controls = []
    frames = []
    search = None
    assistance = None
    errors = {"console_error": 0, "page_error": 0}

    def observe_error(kind):
        errors[kind] += 1

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(channel=channel, headless=not headed)
        try:
            context = await browser.new_context(service_workers="block", accept_downloads=search_flow)
            try:
                await context.route("**/*", routes.handle)
                await context.route_web_socket("**/*", close_socket)
                page = await context.new_page()
                page.on("console", lambda msg: observe_error("console_error") if msg.type == "error" else None)
                page.on("pageerror", lambda _: observe_error("page_error"))
                try:
                    async with asyncio.timeout(max_seconds):
                        await page.goto(ENTRY, wait_until="load", timeout=0)
                        if not routes.stop:
                            # The entry document load can precede the catalogue's asynchronous bootstrap.
                            readiness = (routes.guest_ready.wait() if after_initialize else
                                         page.get_by_text("조회", exact=True).first.wait_for(timeout=80_000))
                            ready = asyncio.create_task(readiness)
                            halted = asyncio.create_task(routes.halted.wait())
                            try:
                                done, _ = await asyncio.wait({ready, halted}, return_when=asyncio.FIRST_COMPLETED)
                                if ready in done:
                                    await ready
                            finally:
                                for task in (ready, halted):
                                    task.cancel()
                                await asyncio.gather(ready, halted, return_exceptions=True)
                        if not routes.stop:
                            for name in ("조회", "학년도", "학기", "캠퍼스", "전공", "수강편람"):
                                if await page.get_by_text(name, exact=True).count():
                                    controls.append(name)
                            if after_initialize:
                                search = await after_initialize(page, routes)
                                if routes.queue_admitted and routes.stop in LOCAL_QUEUE_HOLDS:
                                    try:
                                        await asyncio.wait_for(routes.queue_completed.wait(), timeout=4)
                                    except TimeoutError:
                                        pass
                                if capture_failure and search.get("failure"):
                                    search["diagnostics"] = await save_failure_diagnostics(page, search, errors)
                                if assist_seconds and search.get("failure") and not routes.stop:
                                    assistance = await observe_assisted_search(page, routes, assist_seconds)
                except TimeoutError:
                    routes.halt("time_budget")
                except Error:
                    if not routes.stop:
                        routes.halt("render_unverified")
                if search is None and (search := getattr(routes, "catalogue_search", None)):
                    search["deadline"] = routes.stop
                    if capture_failure:
                        search["diagnostics"] = await save_failure_diagnostics(page, search, errors)
                try:
                    async with asyncio.timeout(3):
                        frames = await frame_state(page)
                except (Error, TimeoutError):
                    pass
            finally:
                await context.close()
        finally:
            await browser.close()
    blocked = [{"host": host, "path": path if host == QUEUE_HOST and path == QUEUE_PATH
                else path[:140] if host == HOST else None}
               for host, path in sorted(routes.blocked)]
    return {"stop_reason": routes.stop, "requests": routes.visited, "controls": controls,
            "blocked": blocked, "device_body": routes.device_body, "menu_body": routes.menu_body, "headed": headed,
            "post_reviews": routes.post_reviews, "frames": frames, "errors": errors, "search": search,
            "assistance": assistance,
            "elapsed_seconds": routes.elapsed(), "suppressed_button_logs": routes.suppressed_button_logs,
            "observed_at": datetime.now(UTC).isoformat()}


def main():
    from collectors.yonsei.catalogue_capture import REGULAR_TERMS

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approval-record", choices=[APPROVAL], required=True)
    parser.add_argument("--channel", default="msedge")
    parser.add_argument("--headed", action="store_true")
    parser.add_argument("--max-requests", type=int, choices=range(1, 321), metavar="1..320", default=120)
    parser.add_argument("--max-seconds", type=int, choices=range(10, 601), metavar="10..600", default=180)
    parser.add_argument("--search-economics-2026-2", action="store_true")
    parser.add_argument("--term", action="append", choices=REGULAR_TERMS, help="Economics term to collect. Repeat in visit order.")
    parser.add_argument("--also-international", action="store_true")
    parser.add_argument("--mileage-sample", action="store_true", help="Read the public 2025-2 ECO1101-01-00 summary.")
    parser.add_argument("--mileage-batch", type=Path, help="Resume a public mileage batch from a private JSON checkpoint.")
    parser.add_argument("--mileage-limit", type=int, choices=range(1, 201), metavar="1..200")
    parser.add_argument("--mileage-course")
    parser.add_argument("--mileage-section")
    parser.add_argument("--assist-seconds", type=int, choices=range(1, 61), metavar="1..60", default=0)
    args = parser.parse_args()
    if not live_allowed(args.approval_record):
        parser.exit(2, "Live pilot requires D26 and both live collection flags.\n")
    terms = list(dict.fromkeys(args.term or (["2026-2"] if args.search_economics_2026_2 else [])))
    if args.assist_seconds and not (args.headed and terms):
        parser.error("--assist-seconds requires --headed together with --term or --search-economics-2026-2.")
    if args.also_international and not terms:
        parser.error("--also-international requires --term or --search-economics-2026-2.")
    if args.mileage_sample and (terms != [mileage.TERM] or args.also_international):
        parser.error("--mileage-sample requires --term 2025-2 and the Sinchon campus.")
    if args.mileage_batch:
        from collectors.yonsei.mileage_batch import checkpoint_path, collect_batch

        if not terms or args.mileage_sample:
            parser.error("--mileage-batch requires --term and excludes --mileage-sample.")
        try:
            batch = checkpoint_path(args.mileage_batch)
        except ValueError as error:
            parser.error(str(error))
    after_initialize = None
    if terms:
        from collectors.yonsei.catalogue_ui import (
            observe_mileage_sample,
            search_economics_2026_2,
        )

        async def after_initialize(page, routes):
            results = []
            for term in terms:
                search = await search_economics_2026_2(page, routes, term=term)
                results.append(search)
                if args.mileage_sample and search.get("capture") and not routes.stop:
                    search["mileage"] = await observe_mileage_sample(page, routes)
                if args.mileage_batch and search.get("capture") and not routes.stop:
                    search["mileage_batch"] = await collect_batch(page, routes, search, batch, limit=args.mileage_limit,
                        course=args.mileage_course, section=args.mileage_section)
                if args.also_international and search.get("capture") and not routes.stop:
                    international = await search_economics_2026_2(page, routes, campus="international", term=term)
                    search["international"] = international
                    if args.mileage_batch and international.get("capture") and not routes.stop:
                        international["mileage_batch"] = await collect_batch(page, routes, international, batch,
                            limit=args.mileage_limit, course=args.mileage_course, section=args.mileage_section)
                if routes.stop or routes.search_submitted and not routes.queue_completed.is_set():
                    break
            if len(terms) == 1:
                return results[0]
            return {"term_results": results}
    lock = Path(__file__).resolve().parents[2] / "artifacts/private/yonsei-live.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        parser.exit(2, "A live pilot lock already exists. Check the active process.\n")
    try:
        report = asyncio.run(pilot(args.channel, args.max_requests, headed=args.headed, max_seconds=args.max_seconds,
                                   after_initialize=after_initialize, capture_failure=after_initialize is not None,
                                   assist_seconds=args.assist_seconds, search_flow=bool(terms)))
        print(json.dumps(report, ensure_ascii=False))
    finally:
        os.close(descriptor)
        lock.unlink()
    search = report["search"] or {}
    results = search.get("term_results", [search] if terms else [])
    complete = len(results) == len(terms) and all(
        item.get("capture") and (not args.also_international or item.get("international", {}).get("capture"))
        for item in results
    )
    return int(report["stop_reason"] is not None or not complete
               or args.mileage_sample and not search.get("mileage", {}).get("capture"))


if __name__ == "__main__":
    raise SystemExit(main())
