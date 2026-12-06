create table private.academic_rule_bundles (
  source_sha256 text primary key check (source_sha256 ~ '^[a-f0-9]{64}$'),
  bundle jsonb not null check (jsonb_typeof(bundle) = 'object'
    and bundle->>'version' = source_sha256
    and jsonb_typeof(bundle->'packs') = 'array'
    and jsonb_typeof(bundle->'families') = 'object'),
  created_at timestamptz not null default now()
);
alter table private.academic_rule_bundles enable row level security;
revoke all on private.academic_rule_bundles from public, anon, authenticated, service_role;
grant select, insert on private.academic_rule_bundles to service_role;

create or replace function public.create_student_import(
  target_profile uuid, digest text, format text, version text, preview jsonb
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  owner_id uuid := auth.uid();
  draft public.student_imports;
begin
  if owner_id is null or not exists (
    select 1 from public.student_profiles where id = target_profile and user_id = owner_id
  ) then
    raise sqlstate 'P0002';
  end if;
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(target_profile::text || ':' || digest, 0));
  delete from public.student_imports
    where profile_id = target_profile and user_id = owner_id
      and status <> 'confirmed' and delete_after <= now();
  if version = 'student-yonsei-pdf-v2' then
    select * into draft from public.student_imports
      where profile_id = target_profile and user_id = owner_id and file_hash = digest
        and parser_version = 'student-yonsei-pdf-v1'
      for update;
    if found and draft.status <> 'confirmed' and not exists (
      select 1 from public.student_imports
        where profile_id = target_profile and user_id = owner_id
          and file_hash = digest and parser_version = version
    ) then
      update public.student_imports
        set parser_version = version, review_preview = preview, delete_after = now() + interval '24 hours'
        where id = draft.id
        returning * into draft;
    end if;
  end if;
  if draft.id is null or (draft.status <> 'confirmed' and draft.parser_version <> version) then
    insert into public.student_imports
      (profile_id, user_id, file_hash, file_type, parser_version, status, review_preview, delete_after)
      values (target_profile, owner_id, digest, format, version, 'needs_review', preview, now() + interval '24 hours')
      on conflict (profile_id, file_hash, parser_version) do nothing;
    select * into strict draft from public.student_imports
      where profile_id = target_profile and user_id = owner_id and file_hash = digest and parser_version = version;
  end if;
  return jsonb_build_object('id', draft.id, 'status', draft.status, 'preview', draft.review_preview,
                            'delete_after', draft.delete_after);
end;
$$;
