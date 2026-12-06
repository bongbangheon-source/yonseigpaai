alter table public.student_imports
  add column review_preview jsonb check (jsonb_typeof(review_preview) = 'object');

alter table public.student_certifications
  add column import_id uuid,
  add foreign key (import_id, profile_id, user_id)
    references public.student_imports(id, profile_id, user_id) on delete cascade;

create function public.create_student_import(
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
  delete from public.student_imports
    where profile_id = target_profile and user_id = owner_id
      and status <> 'confirmed' and delete_after <= now();
  insert into public.student_imports
    (profile_id, user_id, file_hash, file_type, parser_version, status, review_preview, delete_after)
    values (target_profile, owner_id, digest, format, version, 'needs_review', preview, now() + interval '24 hours')
    on conflict (profile_id, file_hash, parser_version) do nothing;
  select * into strict draft from public.student_imports
    where profile_id = target_profile and user_id = owner_id
      and file_hash = digest and parser_version = version;
  return jsonb_build_object('id', draft.id, 'status', draft.status, 'preview', draft.review_preview,
                            'delete_after', draft.delete_after);
end;
$$;

create function public.confirm_student_import(target_import uuid, reviewed_records jsonb)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  owner_id uuid := auth.uid();
  draft public.student_imports;
  institution uuid;
  item jsonb;
  certificate record;
  enrollment_rows jsonb;
  certificates jsonb;
  matched_term uuid;
begin
  select * into draft from public.student_imports
    where id = target_import and user_id = owner_id for update;
  if not found then raise sqlstate 'P0002'; end if;
  if draft.status = 'confirmed' then
    return jsonb_build_object('id', draft.id, 'status', 'confirmed');
  end if;
  if draft.status <> 'needs_review' or draft.delete_after is null or draft.delete_after <= now()
      or draft.review_preview is null then raise sqlstate '22023'; end if;
  enrollment_rows := reviewed_records->'records';
  certificates := reviewed_records->'certificates';
  if jsonb_typeof(enrollment_rows) is distinct from 'array'
      or jsonb_typeof(certificates) is distinct from 'object' then raise sqlstate '22023'; end if;
  if jsonb_array_length(enrollment_rows) not between 1 and 5000 then raise sqlstate '22023'; end if;
  select university_id into strict institution from public.student_profiles
    where id = draft.profile_id and user_id = owner_id;
  for item in select value from jsonb_array_elements(enrollment_rows) loop
    select id into matched_term from public.terms
      where university_id = institution and year = split_part(item->>'term', '-', 1)::integer
        and semester_code = split_part(item->>'term', '-', 2);
    if not found then raise sqlstate '22023'; end if;
    insert into public.student_records
      (profile_id, user_id, university_id, import_id, term_id, source_course_code,
       course_name_snapshot, credits, grade_raw, status, category_raw, attempt_no, source_locator)
    values (draft.profile_id, owner_id, institution, draft.id, matched_term, item->>'course_code',
       item->>'course_name', (item->>'credits')::numeric, item->>'grade', item->>'status',
       nullif(item->>'category', ''), (item->>'attempt_no')::integer,
       jsonb_build_object('row', (item->>'source_row')::integer));
  end loop;
  for certificate in select key, value from jsonb_each(certificates) loop
    if certificate.key not in ('rc', 'english') or jsonb_typeof(certificate.value) <> 'boolean' then
      raise sqlstate '22023';
    end if;
    insert into public.student_certifications
      (profile_id, user_id, certificate_type, value, state, import_id, source_ref)
    values (draft.profile_id, owner_id, certificate.key, certificate.value, 'unverified', draft.id,
            '{"kind":"user_review"}'::jsonb)
    on conflict (profile_id, certificate_type) do update
      set value = excluded.value, state = excluded.state, import_id = excluded.import_id,
          source_ref = excluded.source_ref
      where student_certifications.state in ('unverified', 'unknown');
  end loop;
  update public.student_imports set status = 'confirmed', confirmed_at = now(),
    review_preview = null, delete_after = null where id = draft.id;
  return jsonb_build_object('id', draft.id, 'status', 'confirmed');
end;
$$;

revoke all on function public.create_student_import(uuid, text, text, text, jsonb) from public, anon;
revoke all on function public.confirm_student_import(uuid, jsonb) from public, anon;
grant execute on function public.create_student_import(uuid, text, text, text, jsonb) to authenticated;
grant execute on function public.confirm_student_import(uuid, jsonb) to authenticated;
