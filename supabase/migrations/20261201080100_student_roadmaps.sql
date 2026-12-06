create table public.student_roadmaps (
  id uuid primary key default gen_random_uuid(),
  profile_id uuid not null,
  user_id uuid not null default auth.uid(),
  profile_version text not null check (profile_version ~ '^[0-9a-f]{64}$'),
  catalogue_version text not null check (catalogue_version ~ '^[0-9a-f]{64}$'),
  rules_version text not null check (rules_version ~ '^[0-9a-f]{64}$'),
  rule_version text not null check (length(rule_version) between 1 and 160),
  settings jsonb not null check (jsonb_typeof(settings)='object' and octet_length(settings::text) <= 16384),
  plan jsonb not null check (jsonb_typeof(plan)='object' and octet_length(plan::text) <= 524288),
  created_at timestamptz not null default now(),
  foreign key (profile_id,user_id) references public.student_profiles(id,user_id) on delete cascade
);
create index on public.student_roadmaps (user_id,profile_id,created_at desc);
alter table public.student_roadmaps enable row level security;
revoke all on public.student_roadmaps from public,anon,authenticated,service_role;
grant select, delete on public.student_roadmaps to authenticated;
grant insert (profile_id,profile_version,catalogue_version,rules_version,rule_version,settings,plan)
  on public.student_roadmaps to authenticated;
create policy owner_roadmap_read on public.student_roadmaps for select to authenticated
  using ((select auth.uid())=user_id);
create policy owner_roadmap_create on public.student_roadmaps for insert to authenticated
  with check ((select auth.uid())=user_id and exists (
    select 1 from public.student_profiles p where p.id=profile_id and p.user_id=(select auth.uid())
  ));
create policy owner_roadmap_delete on public.student_roadmaps for delete to authenticated
  using ((select auth.uid())=user_id);
