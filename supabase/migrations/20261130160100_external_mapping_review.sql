create table private.external_course_mapping_events (
  event_id uuid primary key,
  provider text not null check (provider in ('everytime', 'yonsei_portal')),
  external_key text not null check (external_key ~ '^[a-f0-9]{64}$'),
  university_id uuid not null references public.universities(id),
  revision integer not null check (revision > 0),
  state text not null check (state in ('needs_review','approved','rejected')),
  course_id uuid,
  section_id uuid references public.course_sections(id),
  instructor_key text check (instructor_key ~ '^[a-f0-9]{64}$'),
  source_id uuid not null references private.data_sources(id),
  algorithm_version text not null check (algorithm_version <> ''),
  evidence_code text not null check (evidence_code ~ '^[a-z0-9_]{1,64}$'),
  reviewer uuid references auth.users(id),
  created_at timestamptz not null default now(),
  unique (provider, external_key, university_id, revision),
  foreign key (university_id, course_id) references public.courses(university_id, id),
  check (state <> 'approved' or (course_id is not null and reviewer is not null)),
  check (state <> 'rejected' or reviewer is not null),
  check (section_id is null or course_id is not null)
);
alter table private.external_course_mapping_events enable row level security;
revoke all on private.external_course_mapping_events from public, anon, authenticated, service_role;
grant select, insert on private.external_course_mapping_events to service_role;

create function private.check_external_course_mapping() returns trigger
language plpgsql set search_path = '' as $$
declare
  previous integer;
begin
  perform pg_advisory_xact_lock(hashtextextended(new.provider || new.external_key || new.university_id::text, 0));
  if exists (select 1 from private.external_course_mapping_events pending
       where pending.event_id = new.event_id and
       (to_jsonb(pending) - 'created_at') = (to_jsonb(new) - 'created_at')) then
    return null;
  end if;
  select coalesce(max(revision), 0) into previous from private.external_course_mapping_events
    where provider = new.provider and external_key = new.external_key and university_id = new.university_id;
  if new.revision <> previous + 1 then raise sqlstate '40001'; end if;
  if new.section_id is not null and not exists
      (select 1 from public.course_sections where id = new.section_id
        and university_id = new.university_id and course_id = new.course_id) then raise sqlstate '23514'; end if;
  return new;
end;
$$;
revoke execute on function private.check_external_course_mapping() from public, anon, authenticated;
create trigger check_external_mapping before insert on private.external_course_mapping_events
for each row execute function private.check_external_course_mapping();

create view private.approved_external_course_mappings with (security_invoker = true) as
select * from (
  select distinct on (provider, external_key, university_id) *
  from private.external_course_mapping_events
  order by provider, external_key, university_id, revision desc
) latest where state = 'approved';
revoke all on private.approved_external_course_mappings from public, anon, authenticated, service_role;
grant select on private.approved_external_course_mappings to service_role;
