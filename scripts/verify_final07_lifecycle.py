"""Check active-plan preservation after real loopback faults and duplicate requests."""

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

import httpx2 as httpx

from scripts.benchmark_final07_http import decoded, new_student, renew, write_result
from scripts.check_phase03_http import LocalApi
from scripts.final065_supabase import environment, settings
from scripts.local_supabase import ROOT


def process_env(config):
    environ = {key: value for key, value in os.environ.items() if not key.startswith(("OPENAI_", "STUDENT_"))}
    return environ | {"STUDENT_SUPABASE_URL": config["API_URL"], "STUDENT_SUPABASE_PUBLISHABLE_KEY": config["PUBLISHABLE_KEY"],
                      "STUDENT_ROADMAP_SERVICE_KEY": config["SERVICE_ROLE_KEY"], "LLM_MODE": "BASIC",
                      "ENABLE_EXTERNAL_AI_PROCESSING": "false"}


def workspace(client, base):
    value = decoded(client.get(base + "/workspace"), 200)
    return (value["active_roadmap_id"], value["revision"], tuple(row["id"] for row in value["versions"]))


def check_response(response, expected, code=None):
    assert response.status_code == expected, response.status_code
    if code:
        assert response.json().get("code") == code, response.json().get("code")


class Evidence:
    def __init__(self, output):
        self.output = output
        self.checks = []

    def run(self, name, task, after=None):
        try:
            task()
            if after:
                after()
        except (AssertionError, httpx.HTTPError, KeyError, ValueError) as error:
            detail = str(error)[:120] if isinstance(error, AssertionError) else None
            self.checks.append({"id": name, "passed": False, "error": type(error).__name__, "observed": detail})
        else:
            self.checks.append({"id": name, "passed": True})
        self.save(False)

    def save(self, complete):
        write_result(self.output, {"scope": "synthetic-loopback-runtime", "complete": complete,
                                   "total": len(self.checks), "passed": sum(row["passed"] for row in self.checks),
                                   "cases": self.checks})


def work_during_outage(origin, owner, base, expected):
    with httpx.Client(base_url=origin, headers=owner.client.headers, timeout=10) as disconnected:
        response = disconnected.get(base + "/workspace")
        assert response.status_code in {502, 503}, response.status_code
        assert response.json().get("data") is None
    assert workspace(owner.client, base) == expected


def run(owner, peer, api, origin, unavailable_origin, evidence):
    client = owner.client
    base = owner.prefix + "/roadmaps"
    initial = workspace(client, base)
    initial_records = decoded(client.get(f"/v1/student/snapshot?profile_id={owner.profile}"), 200)["courses"]

    def preserved():
        assert workspace(client, base) == initial
        assert decoded(client.get(f"/v1/student/snapshot?profile_id={owner.profile}"), 200)["courses"] == initial_records

    same_request = owner.save_payload

    def replay():
        row = decoded(client.post(base, json=same_request), 201)
        assert row["id"] == owner.roadmap

    def concurrent_retry():
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: client.post(base, json=same_request), range(2)))
        assert [decoded(response, 201)["id"] for response in responses] == [owner.roadmap] * 2

    def cancelled_preview():
        try:
            client.post(base + "/preview", json=owner.base, timeout=httpx.Timeout(10, read=0.01))
        except httpx.ReadTimeout:
            return
        raise AssertionError("live solver did not reach the client read deadline")

    def reconnect():
        renew(api, owner)
        with httpx.Client(base_url=origin, timeout=15, headers=client.headers) as fresh:
            assert workspace(fresh, base) == initial

    def stale_preferences():
        path = owner.prefix + "/planning-preferences"
        settings = decoded(client.get(path), 200)
        invalid = settings | {"revision": "2000-01-01T00:00:00Z", "preferred_credits": "12"}
        check_response(client.put(path, json=invalid), 409, "preferences_changed")
        assert decoded(client.get(path), 200) == settings

    imports = f"/v1/imports?profile_id={owner.profile}"
    evidence.run("corrupted_upload_preserves_academic_state", lambda: check_response(client.post(
        imports, headers={"Content-Type": "application/pdf"}, content=b"malformed synthetic data"), 422), preserved)
    evidence.run("duplicate_save_returns_original", replay, preserved)
    evidence.run("concurrent_save_replay_returns_same_version", concurrent_retry, preserved)
    evidence.run("same_request_different_plan_rejected", lambda: check_response(client.post(
        base, json=same_request | {"plan_id": "0" * 64}), 409, "roadmap_request_id_reused"), preserved)
    evidence.run("stale_activation_leaves_previous_plan", lambda: check_response(client.post(
        f"{base}/{owner.roadmap}/activate", json={"confirmation": True, "expected_revision": initial[1] - 1,
                                                 "expected_plan": owner.roadmap, "allow_partial": True}),
        409, "roadmap_selection_changed"), preserved)
    evidence.run("invalid_active_plan_expectation_leaves_previous_plan", lambda: check_response(client.post(
        f"{base}/{owner.roadmap}/activate", json={"confirmation": True, "expected_revision": initial[1],
                                                 "expected_plan": str(uuid4()), "allow_partial": True}),
        409, "roadmap_selection_changed"), preserved)
    evidence.run("preview_disconnection_preserves_active", cancelled_preview, preserved)
    evidence.run("fresh_connection_restores_owned_plan", reconnect, preserved)
    evidence.run("outdated_preferences_write_preserves_state", stale_preferences, preserved)
    evidence.run("peer_plan_revalidation_denied", lambda: check_response(peer.client.post(
        f"{base}/{owner.roadmap}/revalidate"), 404), preserved)
    evidence.run("unreachable_database_preserves_real_workspace",
                 lambda: work_during_outage(unavailable_origin, owner, base, initial), preserved)
    with httpx.Client(base_url=origin, timeout=15) as anonymous:
        evidence.run("missing_session_does_not_clear_plan", lambda: check_response(
            anonymous.get(base + "/workspace"), 401), preserved)
        evidence.run("missing_refresh_does_not_remove_records", lambda: check_response(
            anonymous.post("/v1/session/refresh"), 401), preserved)
    return initial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / "tests"))
    from test_study_browser import server, unused_port

    evidence = Evidence(args.output)
    with environment("dev", suffix="f07load") as (directory, project):
        config = settings(directory, project)
        port, outage, missing = (unused_port() for _ in range(3))
        assert len({port, outage, missing}) == 3
        origin, outage_origin = f"http://127.0.0.1:{port}", f"http://127.0.0.1:{outage}"

        def api_server(port, origin, env):
            return server([sys.executable, "-m", "uvicorn", "apps.api.main:app", "--host", "127.0.0.1", "--port", str(port)],
                          cwd=ROOT, url=origin + "/health", env=env)

        with ExitStack() as accounts:
            auth = LocalApi(config)
            env = process_env(config)
            with (api_server(port, origin, env),
                  api_server(outage, outage_origin, env | {"STUDENT_SUPABASE_URL": f"http://127.0.0.1:{missing}"})):
                owner, peer = (new_student(accounts, auth, config["SERVICE_ROLE_KEY"], origin) for _ in range(2))
                before = run(owner, peer, auth, origin, outage_origin, evidence)
            with httpx.Client(base_url=origin, timeout=3, headers=owner.client.headers) as disconnected:
                def stopped():
                    try:
                        disconnected.get(owner.prefix + "/roadmaps/workspace")
                    except httpx.ConnectError:
                        return
                    raise AssertionError("the stopped test server still accepted connections")

                evidence.run("stopped_api_reports_connection_failure", stopped)
            with api_server(port, origin, env):
                def restored():
                    assert workspace(owner.client, owner.prefix + "/roadmaps") == before

                evidence.run("real_api_restart_restores_active_version", restored)
    evidence.save(True)
    results = json.loads(args.output.read_bytes())
    print(f"Recovery HTTP {results['passed']}/{results['total']}")
    raise SystemExit(int(results["passed"] != results["total"]))


if __name__ == "__main__":
    main()
