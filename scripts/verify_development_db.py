"""Verify the development schema and a data-preserving restart with synthetic data."""

import json
from secrets import token_urlsafe
from uuid import uuid4

from apps.api.a13_adopted import bundle
from scripts.check_phase03_http import BUCKET, PROFILES, LocalApi
from scripts.local_supabase import DEV_DIR, DEV_ID, ROOT, cli, start, status, stop

SCHEMA_CHECK = """
select
  (select jsonb_agg(version order by version) from supabase_migrations.schema_migrations) as migrations,
  (select count(*)::int from private.academic_rule_bundles) as rule_versions,
  (select jsonb_array_length(bundle->'packs') from private.academic_rule_bundles
    where source_sha256 = '{source_sha256}') as packs,
  exists(select from pg_extension where extname = 'vector') as vector_enabled,
  (select count(*)::int from pg_tables where schemaname = 'public' and rowsecurity
    and tablename in ('student_profiles','student_records','student_imports','student_certifications')) as student_rls,
  exists(select from pg_policies where schemaname = 'storage' and tablename = 'objects'
    and policyname = 'student_import_objects') as storage_policy,
  exists(select from storage.buckets where id = 'student-imports' and not public) as private_bucket,
  to_regclass('public.course_sections') is not null as sections,
  to_regclass('public.syllabi') is not null as syllabi,
  to_regclass('private.catalog_observations') is not null as catalog_observations,
  to_regclass('private.portal_collection_snapshots') is not null as portal_snapshots,
  has_table_privilege('service_role','private.portal_collection_snapshots','INSERT')
    and has_table_privilege('service_role','private.catalog_observations','INSERT')
    and not has_table_privilege('authenticated','private.portal_collection_snapshots','INSERT')
    and not has_table_privilege('anon','private.portal_collection_snapshots','SELECT') as collector_role_separation;
"""


def schema_snapshot():
    source_sha256 = bundle()["version"]
    if len(source_sha256) != 64 or any(char not in "0123456789abcdef" for char in source_sha256):
        raise ValueError("Unexpected A13 source hash")
    response = cli(DEV_DIR, DEV_ID, "db", "query", "--read-only", SCHEMA_CHECK.format(source_sha256=source_sha256))
    (state,) = json.loads(response)["rows"]
    expected = sorted(path.stem.split("_")[0] for path in (ROOT / "supabase/migrations").glob("*.sql"))
    assert state["migrations"] == expected and state["rule_versions"] >= 1 and state["packs"] == 19
    assert state["student_rls"] == 4
    assert all(state[key] for key in ("vector_enabled", "storage_policy", "private_bucket", "sections",
                                      "catalog_observations", "portal_snapshots", "collector_role_separation"))
    return state


def sign_in(api, credentials):
    return api.request("POST", "/auth/v1/token?grant_type=password", (200,), data=credentials)["access_token"]


def verify_restart():
    settings = status(DEV_DIR, DEV_ID)
    before = schema_snapshot()
    api = LocalApi(settings)
    (university,) = api.request("GET", "/rest/v1/universities?code=eq.YONSEI&select=id", (200,))
    credentials = {"email": f"persistence-{uuid4().hex}@example.com", "password": token_urlsafe(24)}
    admin = settings["SERVICE_ROLE_KEY"]
    user = api.request("POST", "/auth/v1/admin/users", (200, 201), bearer=admin,
                       data={**credentials, "email_confirm": True})["id"]
    file = f"{user}/synthetic-persistence.csv"
    content = b"term,credits\n2026-2,1\n"
    uploaded = False
    try:
        token = sign_in(api, credentials)
        (profile,) = api.request("POST", PROFILES, (201,), bearer=token, headers={"Prefer": "return=representation"},
                                 data={"user_id": user, "university_id": university["id"], "admission_year": 2026})
        api.request("POST", f"{BUCKET}/student-imports/{file}", (200, 201), bearer=token,
                    data=content, headers={"Content-Type": "text/csv"})
        uploaded = True
        stop(DEV_DIR, DEV_ID)
        updated = start(DEV_DIR, DEV_ID)
        if updated["API_URL"] != settings["API_URL"] or updated["PUBLISHABLE_KEY"] != settings["PUBLISHABLE_KEY"]:
            raise AssertionError("Development endpoint or publishable key changed after restart")
        api = LocalApi(updated)
        admin = updated["SERVICE_ROLE_KEY"]
        assert schema_snapshot() == before
        token = sign_in(api, credentials)
        assert api.request("GET", f"{PROFILES}?id=eq.{profile['id']}&select=id", (200,), bearer=token) == [
            {"id": profile["id"]}
        ]
        assert api.request("GET", f"{BUCKET}/authenticated/student-imports/{file}", (200,), bearer=token) == content
    finally:
        if uploaded:
            token = sign_in(api, credentials)
            removed = api.request("DELETE", f"{BUCKET}/student-imports", (200,), bearer=token,
                                  data={"prefixes": [file]})
            assert len(removed) == 1
        api.request("DELETE", f"/auth/v1/admin/users/{user}", (200, 204), bearer=admin)
    print(f"PASS: {len(before['migrations'])} migrations, {before['rule_versions']} A13 version(s), {before['packs']} packs")
    print(f"PASS: restart preserved schema, synthetic profile, and private Storage; syllabus table={before['syllabi']}")


if __name__ == "__main__":
    verify_restart()
