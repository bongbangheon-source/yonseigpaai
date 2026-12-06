import asyncio
from base64 import b64encode
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import urlencode

import pytest

from collectors.yonsei import mileage_capture as mileage
from collectors.yonsei.live_pilot import (
    CATALOGUE_METADATA,
    COURSE_PATH,
    DEVICE_PATH,
    ENTRY,
    HOST,
    LANGUAGE_PATH,
    MENU_PATH,
    PREVIEW_PATH,
    QUEUE_HOST,
    SESSION_FIELDS_PATH,
    TERM_PATH,
    TIME_PATH,
    UNIT_PATH,
    PilotRoutes,
    device_body_shape,
    inspect_guest_response,
    public_device_form,
    public_menu_form,
    queue_operation,
    request_kind,
    review_post,
    stop_reason,
)
from collectors.yonsei.request_payload import parse_payload, payload_shape


def test_mileage_routes_require_bound_public_sample_and_refuse_rank():
    row = {**mileage.IDENTITY, "syy": "2025", "smtDivCd": "20", "syySmtDivCd": "202520"}
    fields = {**CATALOGUE_METADATA, "@d#": "@d1#", "@d1#": "dmCond", "@d1#tp": "dm",
              **{f"@d1#{key}": value for key, value in row.items()}}
    request = SimpleNamespace(
        url=f"https://{HOST}{mileage.SUMMARY_PATH}", method="POST", post_data_buffer=urlencode(fields).encode(),
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    prior = [COURSE_PATH, mileage.TERM_PATH]
    assert review_post(request, prior)["classification"] == "UNKNOWN"
    assert review_post(request, prior, allowed_mileage_path=mileage.SUMMARY_PATH)[
        "classification"
    ] == "APPROVED_AGGREGATE_READ"
    request.url = f"https://{HOST}{mileage.RANK_PATH}"
    assert review_post(request, prior, allowed_mileage_path=mileage.RANK_PATH)["classification"] == "SENSITIVE"
    request.url = f"https://{HOST}{mileage.SUMMARY_PATH}"
    request.post_data_buffer = urlencode({**fields, "@d1#corseDvclsNo": "02"}).encode()
    assert review_post(request, prior, allowed_mileage_path=mileage.SUMMARY_PATH)["classification"] == "UNKNOWN"


def browser_boot_form(**overrides):
    # The public client applies these transforms to its fallback menu/program IDs.
    values = {"_menuId": b64encode(str(322**3 + 78).encode()), "_menuNm": "",
              "_pgmId": b64encode(str(432**2 + 782).encode()), **overrides}
    return (urlencode(values) + "&").encode()


def browser_menu_form(**overrides):
    values = {"menuId": "M105675", "sysCd": "BIZ", "_menuId": b64encode(b"10933612729312676000"),
              "_menuNm": "", "_pgmId": b64encode(b"41400855566"), **overrides}
    return (urlencode(values) + "&").encode()


def test_normal_public_entry_and_observed_resource_are_allowlisted():
    assert request_kind(ENTRY, "GET") == "entry"
    assert request_kind(f"https://{HOST}/ui/contents/com/frame/singleFrame.clx.js", "GET") == "static"
    assert request_kind(ENTRY.replace("handbList", "gradeList"), "GET") is None
    assert request_kind(f"https://{HOST}/com/lgin/SsoCtr/j_login_change.do", "POST") is None
    assert request_kind(f"https://{HOST}@example.invalid/ui/f.js", "GET") is None
    assert request_kind(f"https://{HOST}/ui/%2e%2e/login.js", "GET") is None
    assert request_kind(f"https://{HOST}{DEVICE_PATH}", "POST") == "browser_type"
    assert request_kind(f"https://{HOST}{DEVICE_PATH}?identifier=value", "POST") is None
    assert request_kind(f"https://{HOST}{MENU_PATH}", "POST") == "public_menu"
    assert request_kind(f"https://{HOST}{MENU_PATH}?identifier=value", "POST") is None
    preview = f"https://{HOST}{PREVIEW_PATH}?width=0&height=0&menuId=M105675&pgmId=P004512"
    assert request_kind(preview, "GET") == "static"
    assert request_kind(preview + "&identifier=synthetic", "GET") is None


def test_official_queue_request_requires_public_action_and_no_user_data():
    query = urlencode({"opcode": "5101", "nfid": "0", "prefix": "NetFunnel.gRtype=5101;",
                       "sid": "service_1", "aid": "act_2", "js": "yes"})
    url = f"https://{QUEUE_HOST}/ts.wseq?{query}&1234567890123"
    request = SimpleNamespace(url=url, method="GET", resource_type="script", headers={})
    assert queue_operation(request) == "enter"
    request.url = url.replace("act_2", "act_9")
    assert queue_operation(request) is None
    request.url = url.replace("&1234567890123", "&user_data=synthetic&1234567890123")
    assert queue_operation(request) is None


def test_successful_catalogue_queue_reply_sets_admission():
    pytest.importorskip("playwright.async_api")

    async def run():
        pilot = PilotRoutes(2, search_flow=True)
        pilot.begin_search()
        query = urlencode({"opcode": "5101", "nfid": "0", "prefix": "NetFunnel.gRtype=5101;",
                           "sid": "service_1", "aid": "act_2", "js": "yes"})
        request = SimpleNamespace(url=f"https://{QUEUE_HOST}/ts.wseq?{query}&1234567890123",
                                  method="GET", resource_type="script", headers={})
        response = SimpleNamespace(status=200, headers={}, dispose=AsyncMock(),
                                   body=AsyncMock(return_value=b'NetFunnel.gControl.result="5101:200:";'))
        route = SimpleNamespace(request=request, fetch=AsyncMock(return_value=response), fulfill=AsyncMock())
        await pilot.handle(route)
        assert pilot.queue_admitted
        assert pilot.visited[0]["queue_code"] == 200
        route.fulfill.assert_awaited_once()

    asyncio.run(run())


def test_rank_followup_cannot_invalidate_or_extend_captured_public_summary():
    pytest.importorskip("playwright.async_api")

    async def run():
        pilot = PilotRoutes(2, search_flow=True)
        pilot.mileage_capture = {"rows": 1}
        request = SimpleNamespace(url=f"https://{HOST}{mileage.RANK_PATH}", method="POST", resource_type="xhr",
                                  headers={}, post_data_buffer=b"")
        route = SimpleNamespace(request=request, fetch=AsyncMock(), abort=AsyncMock())
        await pilot.handle(route)
        route.fetch.assert_not_called()
        route.abort.assert_awaited_once()
        assert pilot.stop is None
        assert pilot.mileage_capture == {"rows": 1}
        assert (HOST, mileage.RANK_PATH) in pilot.blocked

    asyncio.run(run())


@pytest.mark.parametrize(("code", "reason"), [(401, "access_denied"), (403, "access_denied"),
                                              (429, "rate_limit"), (302, "redirect_requires_review")])
def test_stop_statuses_are_not_retryable(code, reason):
    assert stop_reason(code) == reason


def test_retry_after_and_browser_challenge_are_stop_signals():
    assert stop_reason(503, {"retry-after": "60"}) == "rate_limit"
    assert stop_reason(200, {"cf-mitigated": "challenge"}) == "challenge"


def test_access_denial_aborts_remaining_routes():
    pytest.importorskip("playwright.async_api")

    async def run():
        pilot = PilotRoutes(3)
        request = SimpleNamespace(url=ENTRY, method="GET", resource_type="document")
        response = SimpleNamespace(status=403, headers={}, dispose=AsyncMock())
        first = SimpleNamespace(request=request, fetch=AsyncMock(return_value=response), abort=AsyncMock())
        second = SimpleNamespace(request=request, fetch=AsyncMock(), abort=AsyncMock())
        await pilot.handle(first)
        await pilot.handle(second)
        assert pilot.stop == "access_denied"
        first.fetch.assert_awaited_once_with(max_redirects=0, max_retries=0, timeout=15000)
        second.fetch.assert_not_called()
        second.abort.assert_awaited_once()

    asyncio.run(run())


def test_device_initialization_with_unexpected_data_stops_before_sending():
    pytest.importorskip("playwright.async_api")

    async def run():
        pilot = PilotRoutes(1)
        request = SimpleNamespace(url=f"https://{HOST}{DEVICE_PATH}", method="POST",
                                  resource_type="xhr", post_data_buffer=b"unexpected=value",
                                  headers={"content-type": "application/x-www-form-urlencoded"})
        route = SimpleNamespace(request=request, fetch=AsyncMock(), abort=AsyncMock())
        await pilot.handle(route)
        assert pilot.stop == "unexpected_device_payload"
        assert pilot.device_body == {"format": "form", "fields": [{"name": None, "type": "text"}]}
        route.fetch.assert_not_called()

    asyncio.run(run())


def test_public_device_form_only_accepts_reviewed_initialization_metadata():
    mime = "application/x-www-form-urlencoded; charset=UTF-8"
    body = browser_boot_form()
    assert public_device_form(mime, body)
    assert public_device_form(mime, body[:-1])
    assert not public_device_form(mime, body + b"&")
    assert not public_device_form(mime, body + b"_menuNm=")
    assert not public_device_form(mime, browser_boot_form(_menuNm="synthetic-identifier"))
    assert not public_device_form(mime, browser_boot_form(_pgmId="MTIzNDU2"))
    assert not public_device_form(mime, browser_boot_form(deviceId="synthetic-identifier"))
    assert not public_device_form("application/json", body)


def test_only_reviewed_browser_post_reaches_transport_unchanged():
    pytest.importorskip("playwright.async_api")

    async def run():
        pilot = PilotRoutes(3)
        body = browser_boot_form()
        common = {"method": "POST", "resource_type": "xhr", "post_data_buffer": body,
                  "headers": {"content-type": "application/x-www-form-urlencoded"}}
        request = SimpleNamespace(url=f"https://{HOST}{DEVICE_PATH}", **common)
        response = SimpleNamespace(status=200, headers={}, body=AsyncMock(return_value=b"fixture"),
                                   dispose=AsyncMock())
        device = SimpleNamespace(request=request, fetch=AsyncMock(return_value=response),
                                 fulfill=AsyncMock(), abort=AsyncMock())
        menu_payload = browser_menu_form()
        menu = SimpleNamespace(request=SimpleNamespace(url=f"https://{HOST}{MENU_PATH}",
                               **{**common, "post_data_buffer": menu_payload}),
                               fetch=AsyncMock(return_value=response), fulfill=AsyncMock(), abort=AsyncMock())
        discovery = SimpleNamespace(request=SimpleNamespace(
            url=f"https://{HOST}/com/lgin/SsoCtr/checkMyLoginInfo.do", **common),
            fetch=AsyncMock(), abort=AsyncMock())

        await pilot.handle(device)
        device.fetch.assert_awaited_once_with(max_redirects=0, max_retries=0, timeout=15000)
        assert request.post_data_buffer == body
        await pilot.handle(menu)
        menu.fetch.assert_awaited_once_with(max_redirects=0, max_retries=0, timeout=15000)
        assert menu.request.post_data_buffer == menu_payload
        await pilot.handle(discovery)
        discovery.fetch.assert_not_called()
        assert pilot.stop == "sensitive_request"

    asyncio.run(run())


def test_public_menu_form_only_accepts_public_catalogue_metadata():
    mime = "application/x-www-form-urlencoded"
    assert public_menu_form(mime, browser_menu_form())
    assert public_menu_form(mime, browser_menu_form(sysCd="MOB"))
    assert not public_menu_form(mime, browser_menu_form(menuId="M000000"))
    assert not public_menu_form(mime, browser_menu_form(myInfo="synthetic-identifier"))
    assert not public_menu_form(mime, browser_boot_form())


def test_observed_language_form_is_reviewed_and_payload_changes_are_held():
    pytest.importorskip("playwright.async_api")
    fields = {**CATALOGUE_METADATA, "@d1#pgmId": "P004512", "@d#": "@d1#", "@d1#": "dmCond", "@d1#tp": "dm"}

    def classify(path, **changes):
        body = (urlencode({**fields, **changes}) + "&").encode()
        request = SimpleNamespace(url=f"https://{HOST}{path}", post_data_buffer=body,
                                  headers={"content-type": "application/x-www-form-urlencoded"})
        return review_post(request, [MENU_PATH])["classification"]

    assert classify(LANGUAGE_PATH) == "LANGUAGE_RESOURCE"
    assert classify(LANGUAGE_PATH, **{"@d1#pgmId": "P000001"}) == "UNKNOWN"
    assert classify(LANGUAGE_PATH, **{"@d1#stuno": "synthetic"}) == "SENSITIVE"
    assert classify(SESSION_FIELDS_PATH) == "UNKNOWN"


def test_course_form_requires_an_approved_queue_and_excludes_student_fields():
    pytest.importorskip("playwright.async_api")
    keys = ("syy", "smtDivCd", "campsBusnsCd", "univCd", "faclyCd", "campsDivCd", "searchGbn", "xSlessyToken")
    fields = {**CATALOGUE_METADATA, "@d#": "@d1#", "@d1#": "dmCond", "@d1#tp": "dm",
              **{f"@d1#{key}": "synthetic" for key in keys}}
    request = SimpleNamespace(url=f"https://{HOST}{COURSE_PATH}",
                              headers={"content-type": "application/x-www-form-urlencoded"},
                              post_data_buffer=urlencode(fields).encode())
    assert review_post(request, [TIME_PATH])["classification"] == "UNKNOWN"
    assert review_post(request, [], queued_search=True)["classification"] == "UNKNOWN"
    assert review_post(request, [TIME_PATH], queued_search=True)["classification"] == "COURSE_READ"
    request.post_data_buffer = urlencode({**fields, "@d1#stuno": "synthetic"}).encode()
    assert review_post(request, [TIME_PATH], queued_search=True)["classification"] == "UNKNOWN"


def test_repeated_public_classification_still_checks_sensitive_fields():
    pytest.importorskip("playwright.async_api")
    url = f"https://{HOST}{UNIT_PATH}"
    prior = [TERM_PATH, *([UNIT_PATH] * 5)]
    row = {"dsNm": "dsUnivCd", "level": "B", "lv1": "s100", "lv2": "%", "lv3": "%",
           "sysinstDivCd": "%", "univGbn": "A", "findAuthGbn": "8", "syy": "2026", "smtDivCd": "2"}
    fields = {**CATALOGUE_METADATA, "@d#": "@d1#", "@d1#": "dmCond", "@d1#tp": "dm",
              **{f"@d1#{name}": value for name, value in row.items()}}
    request = SimpleNamespace(url=url, headers={"content-type": "application/x-www-form-urlencoded"},
                              post_data_buffer=urlencode(fields).encode())
    assert review_post(request, prior)["classification"] == "COMMON_METADATA_READ"
    request.post_data_buffer = urlencode({**fields, "@d1#stuno": "synthetic"}).encode()
    assert review_post(request, prior)["classification"] == "SENSITIVE"


def test_only_anonymous_catalogue_bootstrap_form_can_reach_session_lookup():
    pytest.importorskip("playwright.async_api")
    fields = {**CATALOGUE_METADATA, "columnList": ""}
    request = SimpleNamespace(url=f"https://{HOST}{SESSION_FIELDS_PATH}",
                              post_data_buffer=(urlencode(fields) + "&").encode(),
                              headers={"content-type": "application/x-www-form-urlencoded"})
    assert review_post(request, [TERM_PATH])["classification"] == "GUEST_INITIALIZATION_READ"
    assert review_post(request, [TERM_PATH, SESSION_FIELDS_PATH])["classification"] == "GUEST_INITIALIZATION_READ"
    request.post_data_buffer = urlencode({**fields, "columnList": "persNo"}).encode()
    assert review_post(request, [TERM_PATH])["classification"] == "UNKNOWN"
    request.post_data_buffer = urlencode({**fields, "columnList": "", "persNo": "synthetic"}).encode()
    assert review_post(request, [TERM_PATH])["classification"] == "SENSITIVE"


def test_guest_response_disposition_does_not_infer_blank_from_status():
    assert inspect_guest_response(b"") == "empty"
    assert inspect_guest_response(b'{"dmGlio":{"authGroup":"{}","persNo":null}}') == (
        "json_without_detected_private_fields"
    )
    assert inspect_guest_response(b'{"dmGlio":{"persNo":"synthetic"}}') == "private_fields"
    assert inspect_guest_response(b'{"dmGlio":{"authGroup":{"private":true}}}') == "private_fields"
    assert inspect_guest_response(b"unreviewed format") == "format_unverified"


@pytest.mark.parametrize(("body", "safe"), [(b"{}", True), (b'{"dmGlio":{"persNo":"synthetic"}}', False)])
def test_guest_ready_requires_review_and_delivery_of_the_original_response(body, safe):
    pytest.importorskip("playwright.async_api")

    async def run():
        pilot = PilotRoutes(1)
        pilot.posts.append(TERM_PATH)
        request = SimpleNamespace(url=f"https://{HOST}{SESSION_FIELDS_PATH}", method="POST", resource_type="xhr",
                                  post_data_buffer=urlencode({**CATALOGUE_METADATA, "columnList": ""}).encode(),
                                  headers={"content-type": "application/x-www-form-urlencoded"})
        response = SimpleNamespace(status=200, headers={}, body=AsyncMock(return_value=body), dispose=AsyncMock())
        route = SimpleNamespace(request=request, fetch=AsyncMock(return_value=response),
                                fulfill=AsyncMock(), abort=AsyncMock())
        await pilot.handle(route)
        assert pilot.guest_ready.is_set() == safe
        response.dispose.assert_awaited_once()
        if safe:
            route.fulfill.assert_awaited_once_with(status=200, headers={}, body=body)
        else:
            route.fulfill.assert_not_called()
            route.abort.assert_awaited_once()
            assert pilot.stop == "guest_response_review"

    asyncio.run(run())


def test_exbuilder_row_delimiters_preserve_dataset_order():
    pairs = [("@d1#cmmnCd", "one"), ("@d1#sts", ""), ("@d1#cmmnCd", "two"), ("@d1#sts", ""),
             ("@d#", "@d1#"), ("@d1#", "synthetic"), ("@d1#tp", "ds")]
    mime = "application/x-www-form-urlencoded"
    kind, fields = parse_payload(mime, urlencode(pairs).encode())
    assert kind == "exbuilder-form"
    assert fields["dataset"]["rows"] == [{"cmmnCd": "one", "sts": ""}, {"cmmnCd": "two", "sts": ""}]
    assert parse_payload(mime, urlencode(pairs[0:1] + pairs).encode()) == ("invalid", None)


@pytest.mark.parametrize(("mime", "body", "kind"), [
    ("application/json", b'{"pgmId":{"token":"hidden-value"}}', "json"),
    ("application/xml", b'<dmCond><pgmId>hidden-value</pgmId></dmCond>', "xml"),
    ("application/xml", b'<!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>', "unsafe_xml"),
    ("multipart/form-data; boundary=fixture", (b'--fixture\r\nContent-Disposition: form-data; '
     b'name="pgmId"\r\n\r\nhidden-value\r\n--fixture--\r\n'), "multipart"),
])
def test_mime_diagnostics_show_structure_without_values(mime, body, kind):
    observed, fields = parse_payload(mime, body)
    assert observed == kind
    assert "hidden-value" not in str(payload_shape(fields))


@pytest.mark.parametrize(("body", "expected"), [
    (b"data=%7B%22secret%22%3A%22value%22%7D&clientDevice=&opaque123=42",
     {"format": "form", "fields": [{"name": "data", "type": "dict"},
                                   {"name": "clientDevice", "type": "empty"},
                                   {"name": None, "type": "int"}]}),
    (b"invalid-field", {"format": "invalid_form"}),
    (b"data=%FF", {"format": "invalid_form"}),
    (b"%7B%7D", {"format": "json_in_form", "type": "dict", "empty": True}),
    (b'{"token":"private"}', {"format": "json_in_form", "type": "dict", "empty": False}),
])
def test_device_diagnostic_excludes_all_values_and_unknown_names(body, expected):
    assert device_body_shape("application/x-www-form-urlencoded; charset=UTF-8", body) == expected


@pytest.mark.parametrize("cookie", [False, True])
def test_only_session_free_static_responses_are_cached(cookie):
    pytest.importorskip("playwright.async_api")

    async def run():
        pilot = PilotRoutes(1)
        request = SimpleNamespace(url=f"https://{HOST}/resource/cleopatra.js",
                                  method="GET", resource_type="script")
        headers = {"set-cookie": "synthetic-cookie"} if cookie else {}
        response = SimpleNamespace(status=200, headers=headers, dispose=AsyncMock(),
                                   body=AsyncMock(return_value=b"synthetic"))
        first = SimpleNamespace(request=request, fetch=AsyncMock(return_value=response),
                                fulfill=AsyncMock(), abort=AsyncMock())
        second = SimpleNamespace(request=request, fetch=AsyncMock(),
                                 fulfill=AsyncMock(), abort=AsyncMock())

        await pilot.handle(first)
        await pilot.handle(second)
        second.fetch.assert_not_called()
        if cookie:
            assert pilot.stop == "request_budget"
            second.abort.assert_awaited_once()
        else:
            second.fulfill.assert_awaited_once_with(status=200, headers={}, body=b"synthetic")

    asyncio.run(run())


def test_independent_browser_assets_can_overlap_within_the_run_budget():
    pytest.importorskip("playwright.async_api")
    async def run():
        active = 0
        both_started = asyncio.Event()

        async def fetch(**_kwargs):
            nonlocal active
            active += 1
            if active == 2:
                both_started.set()
            await asyncio.wait_for(both_started.wait(), timeout=2)
            return SimpleNamespace(status=200, headers={}, body=AsyncMock(return_value=b"fixture"),
                                   dispose=AsyncMock())

        pilot = PilotRoutes(2)
        requests = [SimpleNamespace(url=ENTRY, method="GET", resource_type="document"),
                    SimpleNamespace(url=f"https://{HOST}/ui/file.js", method="GET",
                                    resource_type="script")]
        routes = [SimpleNamespace(request=request, fetch=fetch, fulfill=AsyncMock())
                  for request in requests]
        await asyncio.gather(*(pilot.handle(route) for route in routes))
        assert len(pilot.visited) == 2

    asyncio.run(run())
