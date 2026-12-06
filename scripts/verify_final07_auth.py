"""Verify auth against a dedicated loopback Supabase and local mail inbox."""

import argparse
import json
import os
import re
from pathlib import Path
from secrets import token_urlsafe
from time import monotonic, sleep
from uuid import uuid4

import httpx2 as httpx
from fastapi.testclient import TestClient

from apps.api.main import app
from scripts.check_phase03_http import LocalApi
from scripts.final065_supabase import environment, settings


def received_code(port, address):
    root = f"http://127.0.0.1:{port}"
    deadline = monotonic() + 15
    with httpx.Client(base_url=root, timeout=2) as inbox:
        while monotonic() < deadline:
            response = inbox.get("/api/v1/messages")
            response.raise_for_status()
            for item in response.json()["messages"]:
                if not any(person["Address"] == address for person in item["To"]):
                    continue
                detail = inbox.get(f"/api/v1/message/{item['ID']}")
                detail.raise_for_status()
                packet = detail.json()
                match = re.search(r"Recovery code:\s*(\d{6,10})", packet.get("Text", "") + packet.get("HTML", ""))
                if match:
                    return match[1]
            sleep(0.4)
    raise RuntimeError("The synthetic recovery email did not arrive in the local inbox")


def require(response, status):
    assert response.status_code == status, (response.request.method, response.request.url.path, response.status_code)
    return response.json().get("data")


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def exercise(config, port):
    api = LocalApi(config)
    identities = []
    rows = []
    with TestClient(app) as client:
        try:
            def signup():
                credentials = {"email": f"final07-auth-{uuid4().hex}@example.invalid", "password": token_urlsafe(24)}
                response = client.post("/v1/signup", json=credentials)
                token = require(response, 201)["access_token"]
                assert token
                identities.append(api.request("GET", "/auth/v1/user", (200,), bearer=token)["id"])
                assert "HttpOnly" in response.headers["set-cookie"] and "refresh_token" not in response.text
                return credentials, token

            credentials, signed_up = signup()
            _, peer = signup()
            rows.append("signup_and_http_only_cookie")
            require(client.post("/v1/session", json=credentials | {"password": token_urlsafe(24)}), 400)
            response = client.post("/v1/session", json=credentials)
            initial = require(response, 200)["access_token"]
            rows.append("invalid_and_valid_password")
            refresh = response.cookies.get("planner_refresh")
            assert refresh
            refreshed = client.post("/v1/session/refresh", headers={"Cookie": f"planner_refresh={refresh}"})
            current = require(refreshed, 200)["access_token"]
            assert current and refreshed.cookies.get("planner_refresh")
            rows.append("localized_refresh")
            profile = require(client.post("/v1/student/profiles", headers=bearer(signed_up),
                                          json={"admission_year": 2025, "progression_year": 2, "major_type": "single"}), 201)
            path = f"/v1/student/snapshot?profile_id={profile['id']}"
            require(client.get(path, headers=bearer(current)), 200)
            require(client.get(path, headers=bearer(peer)), 404)
            rows.append("account_switch_isolation")
            require(client.delete("/v1/session", headers=bearer(current)), 200)
            renewal = refreshed.cookies.get("planner_refresh")
            expired = client.post("/v1/session/refresh", headers={"Cookie": f"planner_refresh={renewal}"})
            require(expired, 401)
            assert "Max-Age=0" in expired.headers["set-cookie"]
            rows.append("logout_revokes_refresh")
            require(client.post("/v1/password/reset", json={"email": credentials["email"]}), 202)
            code = received_code(port, credentials["email"])
            changed = token_urlsafe(24)
            bad_code = code[:-1] + str((int(code[-1]) + 1) % 10)
            require(client.post("/v1/password/reset/confirm",
                                json={"email": credentials["email"], "code": bad_code, "password": changed}), 400)
            updated = require(client.post("/v1/password/reset/confirm",
                                          json={"email": credentials["email"], "code": code, "password": changed}), 200)
            assert updated["password_updated"] is True
            require(client.post("/v1/session", json=credentials), 400)
            require(client.post("/v1/session", json=credentials | {"password": changed}), 200)
            rows.append("mail_received_invalid_code_denied_new_password_accepted")
            assert initial
        finally:
            for identity in identities:
                api.request("DELETE", f"/auth/v1/admin/users/{identity}", (200, 204), bearer=config["SERVICE_ROLE_KEY"])
    return {"database": "isolated_loopback", "synthetic": True, "external_email": False,
            "passed": len(rows), "checks": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with environment("test", suffix="f07auth") as (directory, project):
        config = settings(directory, project)
        local = json.loads((directory / "supabase/config.jsonc").read_bytes())
        assert local["local_smtp"]["enabled"]
        os.environ.update(STUDENT_SUPABASE_URL=config["API_URL"],
                          STUDENT_SUPABASE_PUBLISHABLE_KEY=config["PUBLISHABLE_KEY"],
                          AUTH_PASSWORD_RECOVERY_ENABLED="true")
        evidence = exercise(config, local["local_smtp"]["port"])
    args.output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(f"{evidence['passed']} live auth checks passed")


if __name__ == "__main__":
    main()
