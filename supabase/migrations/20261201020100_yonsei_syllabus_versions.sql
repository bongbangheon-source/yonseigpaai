create table public.syllabi (
  id uuid primary key default gen_random_uuid(),
  section_id uuid not null references public.course_sections(id),
  revision integer not null check (revision > 0),
  source_id uuid not null references private.data_sources(id),
  source_sha256 text not null check (source_sha256 ~ '^[a-f0-9]{64}$'),
  text_hash text not null check (text_hash ~ '^[a-f0-9]{64}$'),
  published_at timestamptz,
  modified_at timestamptz,
  instructors jsonb check (jsonb_typeof(instructors) = 'array'),
  summary jsonb check (jsonb_typeof(summary) = 'array'),
  objectives jsonb check (jsonb_typeof(objectives) = 'array'),
  prerequisite_notes jsonb check (jsonb_typeof(prerequisite_notes) = 'array'),
  textbooks jsonb check (jsonb_typeof(textbooks) = 'array'),
  assessment jsonb check (jsonb_typeof(assessment) = 'object'),
  assessment_status text check (assessment_status in ('verified', 'conflict', 'pending')),
  exams jsonb check (jsonb_typeof(exams) = 'array'),
  assignment_details jsonb check (jsonb_typeof(assignment_details) = 'array'),
  teamwork_presence boolean,
  attendance jsonb check (jsonb_typeof(attendance) = 'array'),
  weekly_plan jsonb check (jsonb_typeof(weekly_plan) = 'array'),
  has_attachments boolean,
  conflict_flags jsonb not null default '[]' check (jsonb_typeof(conflict_flags) = 'array'),
  observed_at timestamptz not null,
  ingested_at timestamptz not null default now(),
  validation_status text not null default 'pending'
    check (validation_status in ('pending', 'verified', 'conflict', 'rejected', 'stale')),
  unique (section_id, revision),
  unique (section_id, source_sha256, text_hash)
);

alter table public.syllabi enable row level security;
revoke all on public.syllabi from public, anon, authenticated, service_role;
grant select, insert, update (validation_status) on public.syllabi to service_role;
grant select (id, section_id, revision, published_at, modified_at, instructors, summary, objectives,
              prerequisite_notes, textbooks, assessment, assessment_status, exams, assignment_details,
              teamwork_presence, attendance, weekly_plan, has_attachments, observed_at)
  on public.syllabi to anon, authenticated;
create policy verified_syllabus_read on public.syllabi for select to anon, authenticated
  using (validation_status = 'verified' and exists (
    select 1 from public.course_sections s where s.id = syllabi.section_id
      and s.status = 'open' and s.validation_status = 'verified'
  ));

-- The caller supplies only reviewed academic fields. Full responses and source locators stay private.
create function private.record_yonsei_syllabus(
  target_section uuid, target_source uuid, raw_hash text, normalized_hash text,
  observed timestamptz, document jsonb
) returns integer language plpgsql set search_path = '' as $$
declare
  result integer;
begin
  if jsonb_typeof(document) is distinct from 'object' or
     document - array['published_at','modified_at','instructors','summary','objectives','prerequisite_notes',
       'textbooks','assessment','assessment_status','exams','assignment_details','teamwork_presence',
       'attendance','weekly_plan','has_attachments','conflict_flags'] <> '{}'::jsonb then
    raise sqlstate '22023';
  end if;
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(target_section::text, 0));
  select revision into result from public.syllabi
    where section_id = target_section and source_sha256 = raw_hash and text_hash = normalized_hash;
  if found then return result; end if;

  insert into public.syllabi (section_id, revision, source_id, source_sha256, text_hash, observed_at,
    published_at, modified_at, instructors, summary, objectives, prerequisite_notes, textbooks,
    assessment, assessment_status, exams, assignment_details, teamwork_presence, attendance,
    weekly_plan, has_attachments, conflict_flags)
  select target_section, coalesce(max(s.revision), 0) + 1, target_source, raw_hash, normalized_hash, observed,
    (document->>'published_at')::timestamptz, (document->>'modified_at')::timestamptz,
    nullif(document->'instructors', 'null'::jsonb), nullif(document->'summary', 'null'::jsonb),
    nullif(document->'objectives', 'null'::jsonb), nullif(document->'prerequisite_notes', 'null'::jsonb),
    nullif(document->'textbooks', 'null'::jsonb), nullif(document->'assessment', 'null'::jsonb),
    document->>'assessment_status', nullif(document->'exams', 'null'::jsonb),
    nullif(document->'assignment_details', 'null'::jsonb), (document->>'teamwork_presence')::boolean,
    nullif(document->'attendance', 'null'::jsonb), nullif(document->'weekly_plan', 'null'::jsonb),
    (document->>'has_attachments')::boolean, coalesce(nullif(document->'conflict_flags', 'null'::jsonb), '[]')
  from public.syllabi s where s.section_id = target_section
  returning revision into result;
  return result;
end;
$$;
revoke execute on function private.record_yonsei_syllabus(uuid, uuid, text, text, timestamptz, jsonb)
  from public, anon, authenticated;
grant execute on function private.record_yonsei_syllabus(uuid, uuid, text, text, timestamptz, jsonb)
  to service_role;
