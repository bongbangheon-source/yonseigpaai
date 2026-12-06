"""Restore only the synthetic Phase 03 test database into a disposable database."""

import json
import os
import subprocess
from secrets import token_urlsafe
from urllib.parse import unquote, urlsplit
from uuid import UUID, uuid4

from scripts.check_phase03_http import LocalApi
from scripts.local_supabase import DEV_DB_PORT, DEV_ID, TEST_DIR, TEST_ID, status


def docker(*args, env=None, data=None):
    output = subprocess.run(
        ["docker", *args], env=env, input=data, capture_output=True, check=False, encoding="utf-8", timeout=120,
    )
    if output.returncode:
        detail = output.stderr.strip().splitlines()
        raise RuntimeError(f"{args[0]} failed: {detail[0] if detail else output.returncode}")
    return output.stdout.strip()


def run():
    settings = status(TEST_DIR, TEST_ID)
    origin = urlsplit(settings["DB_URL"])
    if (origin.hostname != "127.0.0.1" or origin.port in {None, 54322, DEV_DB_PORT}
            or origin.path != "/postgres" or not origin.username or not origin.password):
        raise RuntimeError("Unexpected isolated database address")
    image = docker("inspect", "--format", "{{.Config.Image}}", f"supabase_db_{DEV_ID}")
    suffix = uuid4().hex[:12]
    tool = f"rem16-pg-client-{suffix}"
    environment = os.environ | {
        "PGHOST": "host.docker.internal", "PGPORT": str(origin.port), "PGCONNECT_TIMEOUT": "5",
        "PGUSER": unquote(origin.username), "PGPASSWORD": unquote(origin.password),
    }
    docker("run", "--detach", "--rm", "--pull", "never", "--name", tool, "--cap-drop", "ALL", "--user", "postgres",
           "--env", "PGHOST", "--env", "PGPORT", "--env", "PGUSER", "--env", "PGPASSWORD",
           "--env", "PGCONNECT_TIMEOUT", "--entrypoint", "sleep", image, "180", env=environment)
    try:
        return restore(settings, tool, suffix)
    finally:
        docker("stop", tool)


def restore(settings, tool, suffix):
    def db_command(*args):
        return docker("exec", tool, *args)

    def query(db, sql, connection=()):
        return db_command("psql", "-XqAtw", *connection, "-d", db, "-v", "ON_ERROR_STOP=1", "-c", sql)

    api = LocalApi(settings)
    if query("postgres", "select count(*) from auth.users") != "0":
        raise RuntimeError("The isolated DB must contain only the synthetic restore account.")
    if query("postgres", "select count(*) from storage.objects") != "0":
        raise RuntimeError("The isolated DB must contain no Storage objects.")
    admin = settings["SERVICE_ROLE_KEY"]
    creds = {"email": f"rem16-restore-{uuid4().hex}@example.invalid", "password": token_urlsafe(24)}
    account = api.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin,
                          data=creds | {"email_confirm": True})
    suffix = uuid4().hex[:12]
    target, archive = f"rem16_restore_{suffix}", "/tmp/test.dump"
    cluster, socket = "/tmp/rem16-pg", "/tmp/rem16-socket"
    destination = ("-h", socket, "-p", "55432", "-U", "postgres")
    try:
        (university,) = api.request("GET", "/rest/v1/universities?code=eq.SYNTHETIC-A&select=id", (200,))
        bearer = api.request("POST", "/auth/v1/token?grant_type=password", (200,), data=creds)["access_token"]
        headers = {"Prefer": "return=representation"}
        profile, = api.request("POST", "/rest/v1/student_profiles", (201,), bearer=bearer, headers=headers, data={
            "user_id": account["id"], "university_id": university["id"], "admission_year": 2026,
            "admission_semester": 1, "target_term": "2090-2", "preferred_credits": 15,
        })
        api.request("POST", "/rest/v1/student_freshman_strategies", (201,), bearer=bearer, headers=headers, data={
            "profile_id": profile["id"], "name": "Synthetic restore strategy", "term": "2026-1",
            "strategy_id": "a" * 64, "settings": {"settings": {"term": "2026-1"}}, "plan": {},
        })
        checked = """
        select json_build_object(
          'settings', (select count(*) from public.student_profiles
              where target_term='2090-2' and admission_semester=1 and preferred_credits=15),
          'strategies', (select count(*) from public.student_freshman_strategies),
          'migrations', (select count(*) from supabase_migrations.schema_migrations),
          'rls', (select count(*) from pg_tables where schemaname='public' and rowsecurity
              and tablename in ('student_profiles','student_freshman_strategies')),
          'anonymous_strategy_select', has_table_privilege('anon','public.student_freshman_strategies','select'),
          'authenticated_strategy_select',
            has_table_privilege('authenticated','public.student_freshman_strategies','select')
        )
        """
        before = json.loads(query("postgres", checked))
        assert (before["settings"], before["strategies"], before["rls"], before["anonymous_strategy_select"]) == (
            1, 1, 2, False,
        )
        assert before["authenticated_strategy_select"]
        db_command("pg_dump", "-Fc", "-w", "--exclude-table-data=vault.*", "-f", archive, "postgres")
        role_definitions = query("postgres", """
            select format('create role %I %s;', rolname, case when rolsuper then 'superuser' else 'nosuperuser' end)
            from pg_roles where rolname !~ '^pg_' and rolname <> 'postgres'
        """)
        db_command("initdb", "-D", cluster, "--auth-local=peer", "--auth-host=scram-sha-256")
        db_command("mkdir", "-m", "700", socket)
        db_command("pg_ctl", "-D", cluster, "-l", "/tmp/rem16-postgres.log", "-w",
                   "-o", f"-k {socket} -p 55432 -c listen_addresses=''", "start")
        query("postgres", role_definitions, destination)
        db_command("createdb", "-w", *destination, "-T", "template0", target)
        db_command("pg_restore", "-w", *destination, "--single-transaction",
                   "--exit-on-error", "-d", target, archive)
        after = json.loads(query(target, checked, destination))
        assert before == after
        filters = """begin; set local role authenticated;
        set local request.jwt.claim.sub = '{}';
        select count(*) from public.student_freshman_strategies; rollback;"""
        owner_rows = query(target, filters.format(UUID(account["id"])), destination).splitlines()
        peer_rows = query(target, filters.format(uuid4()), destination).splitlines()
        assert owner_rows == ["1"] and peer_rows == ["0"]
        return {"test_database_restore": True, "owner_peer_rls": True, **after}
    finally:
        api.request("DELETE", f"/auth/v1/admin/users/{account['id']}", (200, 204), bearer=admin)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
