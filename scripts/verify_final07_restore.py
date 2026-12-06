"""Restore synthetic student data and Storage in a dedicated loopback stack."""

import argparse
import subprocess
import sys
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from scripts.benchmark_final07_http import (
    db_container,
    decoded,
    new_student,
    write_result,
)
from scripts.check_phase03_http import LocalApi
from scripts.final065_supabase import environment, settings
from scripts.local_supabase import ROOT
from scripts.verify_final07_lifecycle import process_env, workspace

SUFFIX = "f07restore"
TABLES = (
    "student_profiles", "student_majors", "student_imports", "student_records",
    "student_roadmaps", "student_roadmap_workspaces", "student_timetables",
)
FILE = b"course_code,credits\nECO1101,3\n"


def db(container, *args, input_data=None):
    result = subprocess.run(["docker", "exec", "-i", container, *args], input=input_data,
                            capture_output=True, timeout=90, check=False)
    if result.returncode:
        raise RuntimeError(f"Isolated backup command {args[0]} failed ({result.returncode})")
    return result.stdout


def query(container, statement):
    return db(container, "psql", "-U", "postgres", "-XqAt", "-v", "ON_ERROR_STOP=1", "-c", statement).strip()


def exercise(client, peer_client, owner, timetable, api, container, admin):
    token = client.headers["Authorization"].removeprefix("Bearer ")
    peer = peer_client.headers["Authorization"].removeprefix("Bearer ")
    (identity,) = api.request("GET", "/rest/v1/student_profiles?select=user_id", (200,), bearer=token)
    key = f"{identity['user_id']}/round009-synthetic.csv"
    bucket = "/storage/v1/object/student-imports"
    object_api = f"{bucket}/{key}"
    protected = f"/storage/v1/object/authenticated/student-imports/{key}"
    csv_headers = {"Content-Type": "text/csv"}
    deletes = {"prefixes": [key]}
    api.request("POST", object_api, (200, 201), bearer=token, data=FILE, headers=csv_headers)
    try:
        stored_bytes = api.request("GET", protected, (200,), bearer=token)
        assert stored_bytes == FILE
        assert query(container, "select count(*) from auth.users") == b"2"
        assert query(container, "select count(*) from public.student_profiles") == b"2"

        def snapshot():
            records = decoded(client.get(f"/v1/student/snapshot?profile_id={owner.profile}"), 200)["courses"]
            imports = decoded(client.get(f"/v1/imports?profile_id={owner.profile}"), 200)["items"]
            plans = decoded(client.get(owner.prefix + "/timetables"), 200)
            assert records and imports and any(row["id"] == timetable for row in plans)
            return {
                "workspace": workspace(client, owner.prefix + "/roadmaps"),
                "course_ids": sorted(row["id"] for row in records),
                "import_ids": sorted(row["id"] for row in imports),
                "timetables": sorted((row["id"], row["plan"]) for row in plans),
            }

        before = snapshot()
        assert before["workspace"][:2] == (owner.roadmap, owner.active_revision)
        archive = db(container, "pg_dump", "-U", "postgres", "--data-only", "--no-owner", "--no-privileges",
                     *(f"--table=public.{table}" for table in TABLES), "postgres")
        assert archive

        start = perf_counter()
        api.request("DELETE", bucket, (200,), bearer=admin, data=deletes)
        query(container, "delete from public.student_profiles")
        assert query(container, "select count(*) from public.student_profiles") == b"0"
        # Preserve the original revisions and timestamps while replaying the isolated backup.
        db(container, "psql", "-U", "postgres", "-Xq", "-v", "ON_ERROR_STOP=1", "--single-transaction",
           "-f", "-", input_data=b"SET session_replication_role = replica;\n" + archive)
        api.request("POST", object_api, (200, 201), bearer=token, data=stored_bytes, headers=csv_headers)
        assert snapshot() == before
        assert api.request("GET", protected, (200,), bearer=token) == stored_bytes
        api.request("GET", protected, (400, 401, 403, 404), bearer=peer)
        assert peer_client.get(owner.prefix + "/roadmaps/workspace").status_code == 404
        assert peer_client.get(owner.prefix + "/timetables").status_code == 404
        return {"synthetic": True, "restored_api_state": True, "active_roadmap_revision_preserved": True,
                "saved_timetable_and_import_history_preserved": True, "storage_owner_access": True,
                "peer_denied": True, "storage_sha256": sha256(stored_bytes).hexdigest(),
                "backup_sha256": sha256(archive).hexdigest(), "restore_seconds": round(perf_counter() - start, 2)}
    finally:
        api.request("DELETE", bucket, (200,), bearer=admin, data=deletes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / "tests"))
    from test_study_browser import server, unused_port

    with environment("dev", suffix=SUFFIX) as (directory, project):
        container = db_container(project)
        if query(container, "select count(*) from auth.users") != b"0":
            raise RuntimeError("Restore verification requires the dedicated empty synthetic stack")
        config = settings(directory, project)
        api, admin = LocalApi(config), config["SERVICE_ROLE_KEY"]
        port = unused_port()
        origin = f"http://127.0.0.1:{port}"
        with ExitStack() as stack:
            stack.enter_context(server([sys.executable, "-m", "uvicorn", "apps.api.main:app", "--host", "127.0.0.1",
                                        "--port", str(port)], cwd=ROOT, url=origin + "/health", env=process_env(config)))
            owner, peer = (new_student(stack, api, admin, origin) for _ in range(2))
            path = owner.prefix + "/timetables"
            request = {"term": "2026-2", "required": ["ECO1101"], "target": 3, "maximum": 3}
            preview = decoded(owner.client.post(path + "/preview", json=request), 200)
            saved = decoded(owner.client.post(path, json={
                "settings": request, "input_version": preview["input_version"], "confirmation": True,
                "section_ids": [section["id"] for section in preview["sections"]],
            }), 201)
            result = exercise(owner.client, peer.client, owner, saved["id"], api, container, admin)
    write_result(args.output, result)
    print("Synthetic Storage and database restore verified through actual APIs")


if __name__ == "__main__":
    main()
