create or replace function public.confirm_student_import(target_import uuid, reviewed_records jsonb)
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
       course_name_snapshot, credits, grade_raw, status, category_raw, attempt_no, retake_mode, previous_grade_finalized, source_locator)
    values (draft.profile_id, owner_id, institution, draft.id, matched_term, item->>'course_code',
       item->>'course_name', (item->>'credits')::numeric, item->>'grade', item->>'status',
       nullif(item->>'category', ''), (item->>'attempt_no')::integer, item->>'retake_mode',
       (item->>'previous_grade_finalized')::boolean,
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
