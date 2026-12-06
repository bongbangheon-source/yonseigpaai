create table public.student_timetables (
  id uuid primary key default gen_random_uuid(),
  profile_id uuid not null,
  user_id uuid not null default auth.uid(),
  term text not null check (term ~ '^20[0-9]{2}-[1234]$'),
  profile_version text not null check (profile_version ~ '^[0-9a-f]{64}$'),
  catalogue_version text not null check (catalogue_version ~ '^[0-9a-f]{64}$'),
  rules_version text not null check (rules_version ~ '^[0-9a-f]{64}$'),
  roadmap_version text not null check (roadmap_version ~ '^[0-9a-f]{64}$'),
  rule_version text not null check (length(rule_version) between 1 and 160),
  source_roadmap_id uuid,
  supersedes_id uuid,
  settings jsonb not null check (jsonb_typeof(settings) = 'object' and octet_length(settings::text) <= 32768),
  plan jsonb not null check (jsonb_typeof(plan) = 'object' and octet_length(plan::text) <= 524288),
  created_at timestamptz not null default now(),
  foreign key (profile_id,user_id) references public.student_profiles(id,user_id) on delete cascade
);
create index on public.student_timetables (user_id,profile_id,created_at desc);
alter table public.student_timetables enable row level security;
revoke all on public.student_timetables from public,anon,authenticated,service_role;
grant select, delete on public.student_timetables to authenticated;
grant insert (profile_id,term,profile_version,catalogue_version,rules_version,roadmap_version,rule_version,
              source_roadmap_id,supersedes_id,settings,plan) on public.student_timetables to authenticated;
create policy owner_timetable_read on public.student_timetables for select to authenticated
  using ((select auth.uid()) = user_id);
create policy owner_timetable_create on public.student_timetables for insert to authenticated
  with check ((select auth.uid()) = user_id and exists (
    select 1 from public.student_profiles p where p.id = profile_id and p.user_id = (select auth.uid())
  ) and (source_roadmap_id is null or exists (
    select 1 from public.student_roadmaps r
    where r.id = source_roadmap_id and r.profile_id = student_timetables.profile_id and r.user_id = (select auth.uid())
  )) and (supersedes_id is null or exists (
    select 1 from public.student_timetables prior
    where prior.id = supersedes_id and prior.profile_id = student_timetables.profile_id
      and prior.user_id = (select auth.uid())
  )));
create policy owner_timetable_delete on public.student_timetables for delete to authenticated
  using ((select auth.uid()) = user_id);
