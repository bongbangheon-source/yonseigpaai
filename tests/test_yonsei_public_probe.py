import json
from email.message import Message
from io import BytesIO
from urllib.error import HTTPError, URLError

import pytest

from collectors.yonsei import public_probe
from collectors.yonsei.live_pilot import live_allowed


class Response(BytesIO):
    status = 200

    def __init__(self, body):
        super().__init__(body)
        self.headers = Message()
        self.headers["Content-Type"] = "text/html"


def run_probe(*replies, max_requests=2, max_seconds=40):
    class Opener:
        def open(self, request, *, timeout):
            assert request.get_method() == "GET"
            assert request.get_header("Cookie") is None
            assert 0 < timeout <= 15
            reply = next(queue)
            if isinstance(reply, Exception):
                raise reply
            return Response(reply)

    queue = iter(replies)
    times = iter(range(0, 60, 10))
    elapsed = 0

    def pace():
        nonlocal elapsed
        elapsed = next(times)

    return public_probe.probe(tuple(public_probe.TARGETS), max_requests, max_seconds,
                              opener=Opener(), clock=lambda: elapsed, pace=pace)


def test_public_pages_supply_zero_sections():
    result = run_probe(b'<base><script src="singleFrame.clx.js"></script>',
                       '<th>학부교과목</th><td>ECO1001</td><td>ECO1001</td>'.encode())
    shell, curriculum = result["requests"]
    assert result["stop_reason"] is None
    assert shell["state"] == "public_shell_only"
    assert curriculum["state"] == "course_definitions_only"
    assert shell["section_count"] == curriculum["section_count"] == 0
    assert curriculum["course_definition_count"] == 1
    assert curriculum["elapsed_seconds"] - shell["elapsed_seconds"] == 10


@pytest.mark.parametrize(("status", "header", "reason"), [
    (401, None, "access_denied"), (403, None, "access_denied"),
    (429, None, "rate_limit"), (503, "Retry-After", "rate_limit"),
    (302, None, "redirect_requires_review"),
])
def test_stop_responses_are_never_retried(status, header, reason):
    headers = Message()
    if header:
        headers[header] = "180"
    result = run_probe(HTTPError(public_probe.ENTRY, status, "", headers, None))
    assert result["stop_reason"] == reason
    assert len(result["requests"]) == 1


def test_abnormal_body_stops_without_next_request():
    assert run_probe(b'<title>CAPTCHA</title>')["stop_reason"] == "challenge"
    assert run_probe(b'unknown page')["stop_reason"] == "format_unverified"


def test_transient_retry_respects_both_budgets():
    error = URLError("temporary")
    result = run_probe(error, error)
    assert result["stop_reason"] == "temporary"
    assert [event["elapsed_seconds"] for event in result["requests"]] == [0, 10]
    assert run_probe(error, max_requests=1)["stop_reason"] == "request_budget"
    assert run_probe(error, max_seconds=10)["stop_reason"] == "time_budget"


def test_body_read_discards_partial_or_oversized_content(monkeypatch):
    times = iter((0, 10))
    assert public_probe.read_page(BytesIO(b"partial"), 10, lambda: next(times)) == (None, "time_budget")
    monkeypatch.setattr(public_probe, "MAX_BYTES", 4)
    assert public_probe.read_page(BytesIO(b"large"), 10, lambda: 0) == (None, "body_too_large")


def test_cli_requires_opt_in_and_defaults_to_dry_run(monkeypatch, capsys):
    monkeypatch.setattr(public_probe, "probe", lambda *args: pytest.fail("Unexpected network request"))
    monkeypatch.setenv("ENABLE_YONSEI_COLLECTION", "1")
    monkeypatch.delenv("ENABLE_LIVE_COLLECTION", raising=False)
    monkeypatch.setattr("sys.argv", ["public_probe", "portal-entry"])
    assert public_probe.main() == 0
    assert json.loads(capsys.readouterr().out)["network_requests"] == 0
    monkeypatch.setattr("sys.argv", ["public_probe", "portal-entry", "--live", "--approval-record", "D26"])
    with pytest.raises(SystemExit) as failure:
        public_probe.main()
    assert failure.value.code == 2
    monkeypatch.setenv("ENABLE_LIVE_COLLECTION", "1")
    assert live_allowed("D26")
    assert not live_allowed(None)
