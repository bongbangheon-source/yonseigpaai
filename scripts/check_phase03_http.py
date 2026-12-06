"""Exercise Auth, Data API and Storage against the isolated Phase 03 stack."""

import argparse
import json
import os
import re
import subprocess
from http.client import HTTPConnection
from pathlib import Path
from secrets import token_urlsafe
from urllib.parse import urlsplit
from uuid import uuid4

PROJECT_ID = "yonsei_planner_phase03_stack"
UNIVERSITY = "20000000-0000-4000-8000-000000000001"
BUCKET = "/storage/v1/object"
PROFILES = "/rest/v1/student_profiles"


def local_status(cli: Path, workdir: Path):
    config = json.loads((workdir / "supabase/config.jsonc").read_text(encoding="utf-8"))
    if (config["project_id"] != PROJECT_ID or not config.get("experimental", {}).get("stack")
            or (workdir / "supabase/.temp/project-ref").exists()
            or (workdir / "supabase/.link.json").exists()):
        raise ValueError("Phase 03 isolated workdir required")
    env = {name: value for name, value in os.environ.items()
           if not name.upper().startswith(("SUPABASE_", "DATABASE_", "NEXT_PUBLIC_"))
           or name.upper() == "SUPABASE_HOME"}
    env.update(SUPABASE_TELEMETRY_DISABLED="1", DO_NOT_TRACK="1")
    result = subprocess.run(
        [str(cli), "status", "--workdir", str(workdir), "--output-format", "json"],
        check=False, cwd=workdir, capture_output=True, env=env, timeout=30,
    )
    if result.returncode:
        raise RuntimeError(f"Isolated Supabase status failed (exit {result.returncode})")
    return json.loads(result.stdout)["env"]


class LocalApi:
    def __init__(self, settings):
        url = urlsplit(settings["API_URL"])
        if (url.scheme != "http" or url.hostname not in {"127.0.0.1", "::1", "localhost"}
                or not url.port or url.username or url.password or url.path not in ("", "/")
                or url.query or url.fragment):
            raise ValueError("Loopback Supabase API URL required")
        self.host = url.hostname
        self.port = url.port
        self.key = settings["PUBLISHABLE_KEY"]

    def request(self, method, path, expected, *, bearer=None, data=None, headers=None):
        request_headers = {"apikey": self.key, **(headers or {})}
        if bearer:
            request_headers["Authorization"] = f"Bearer {bearer}"
        if data is not None and not isinstance(data, bytes):
            data = json.dumps(data).encode()
            request_headers["Content-Type"] = "application/json"
        connection = HTTPConnection(self.host, self.port, timeout=25)
        try:
            connection.request(method, path, body=data, headers=request_headers)
            with connection.getresponse() as result:
                body = result.read()
                if result.status not in expected:
                    raise AssertionError(
                        f"{method} {path.partition('?')[0]}: HTTP {result.status}, expected {expected}"
                    )
                if "application/json" in result.getheader("Content-Type", "") and body:
                    return json.loads(body)
                return body
        finally:
            connection.close()


def verify_permissions(api, admin, *, university=UNIVERSITY, verify_catalog_fixture=True):
    users = []
    uploads = []
    csv = b"course,credits\nSYN1001,3\n"
    writable = {"Prefer": "return=representation"}
    csv_header = {"Content-Type": "text/csv"}
    signed_in = []
    try:
        for label in ("a", "b"):
            email = f"phase03-{label}-{uuid4().hex}@example.com"
            password = token_urlsafe(24)
            credentials = {"email": email, "password": password}
            created = api.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin,
                                  data={**credentials, "email_confirm": True})
            users.append(created["id"])
            session = api.request("POST", "/auth/v1/token?grant_type=password", (200,),
                                  data=credentials)
            user = created["id"]
            token = session["access_token"]
            records = api.request("POST", PROFILES, (201,), bearer=token, headers=writable,
                                  data={"user_id": user, "university_id": university,
                                        "admission_year": 2026})
            signed_in.append((user, token, records[0]["id"]))
            file = f"{user}/synthetic.csv"
            api.request("POST", f"{BUCKET}/student-imports/{file}", (200, 201),
                        bearer=token, data=csv, headers=csv_header)
            uploads.append((file, token))

        a, a_token, a_profile = signed_in[0]
        b, b_token, b_profile = signed_in[1]
        for user, token, other_profile in ((a, a_token, b_profile), (b, b_token, a_profile)):
            rows = api.request("GET", f"{PROFILES}?select=user_id", (200,), bearer=token)
            assert rows == [{"user_id": user}], "A/B profile read isolation"
            target = f"{PROFILES}?id=eq.{other_profile}"
            assert api.request("PATCH", target, (200,), bearer=token, headers=writable,
                               data={"progression_year": 2}) == [], "A/B profile update isolation"
            assert api.request("DELETE", target, (200,), bearer=token,
                               headers=writable) == [], "A/B profile delete isolation"
        api.request("GET", f"{PROFILES}?select=id", (401, 403))
        api.request("GET", "/auth/v1/admin/users", (401, 403), bearer=a_token)
        api.request("GET", "/rest/v1/courses?select=course_code&limit=0", (200,))
        if verify_catalog_fixture:
            assert api.request("GET", "/rest/v1/courses?select=course_code", (200,)) == [
                {"course_code": "SYN1001"}
            ], "anonymous catalog read excludes pending sources"
            target = f"/rest/v1/universities?id=eq.{university}"
            api.request("PATCH", target, (403,), bearer=a_token, data={"name": "Denied"})
            api.request("PATCH", target, (200,), bearer=admin, headers=writable,
                        data={"name": "Synthetic University A"})
        api.request("GET", "/rest/v1/data_sources", (406,), bearer=a_token,
                    headers={"Accept-Profile": "private"})
        print("PASS: A/B REST isolation, anonymous restrictions, catalog and server-role privileges")

        for owner, own_token, other_token in ((a, a_token, b_token), (b, b_token, a_token)):
            protected = f"{BUCKET}/authenticated/student-imports/{owner}/synthetic.csv"
            assert api.request("GET", protected, (200,), bearer=own_token) == csv
            api.request("GET", protected, (400, 401, 403, 404), bearer=other_token)
            api.request("GET", protected, (400, 401, 403, 404))
            api.request("GET", f"{BUCKET}/public/student-imports/{owner}/synthetic.csv",
                        (400, 401, 403, 404))
            api.request("POST", f"{BUCKET}/student-imports/{owner}/denied.csv",
                        (400, 401, 403, 404), bearer=other_token, data=csv, headers=csv_header)
            assert api.request("POST", f"{BUCKET}/list/student-imports", (200,), bearer=other_token,
                               data={"prefix": owner}) == [], "cross-user Storage listing"
            api.request("DELETE", f"{BUCKET}/student-imports", (200, 400, 401, 403, 404),
                        bearer=other_token, data={"prefixes": [f"{owner}/synthetic.csv"]})
            assert api.request("GET", protected, (200,), bearer=own_token) == csv, "cross-user delete"
        print("PASS: private Storage upload, own read and cross-user/anonymous restrictions")
    finally:
        for file, token in uploads:
            deleted = api.request("DELETE", f"{BUCKET}/student-imports", (200,), bearer=token,
                                  data={"prefixes": [file]})
            assert len(deleted) == 1, "owner can remove test object"
        for user in users:
            api.request("DELETE", f"/auth/v1/admin/users/{user}", (200, 204), bearer=admin)


def verify_client_bundle(settings, web=None):
    web = web or Path(__file__).resolve().parents[1] / "apps/web"
    bundle = web / ".next/static"
    javascript = list(bundle.rglob("*.js"))
    if not javascript:
        raise AssertionError("Build the web client before checking its assets")
    prerendered = [p for p in (web / ".next/server/app").rglob("*")
                   if p.suffix in {".html", ".rsc"}]
    sources = [p for p in (web / "app").rglob("*") if p.suffix in {".ts", ".tsx", ".js", ".jsx"}]
    keys = [settings[key].encode() for key in ("SERVICE_ROLE_KEY", "SECRET_KEY")]
    marker = re.compile(rb"SUPABASE_SERVICE_ROLE_KEY|sb_secret_[A-Za-z0-9_-]{16,}")
    for path in sources + javascript + prerendered:
        content = path.read_bytes()
        if any(key in content for key in keys) or marker.search(content):
            raise AssertionError("Server credential found in web source or browser assets")
    print("PASS: no server credential in web source or built browser assets")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", required=True, type=Path)
    parser.add_argument("--workdir", required=True, type=Path)
    args = parser.parse_args()
    settings = local_status(args.cli.resolve(), args.workdir.resolve())
    verify_permissions(LocalApi(settings), settings["SERVICE_ROLE_KEY"])
    verify_client_bundle(settings)


if __name__ == "__main__":
    main()
