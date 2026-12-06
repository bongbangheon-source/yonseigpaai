-- Confirmed first-year previews stay attached to their owner and source profile.
create table public.student_freshman_strategies (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid(),
  profile_id uuid not null,
  name text not null check (char_length(trim(name)) between 1 and 80),
  term text not null check (term ~ '^20[0-9]{2}-[12]$'),
  strategy_id text not null check (strategy_id ~ '^[0-9a-f]{64}$'),
  settings jsonb not null check (jsonb_typeof(settings) = 'object' and octet_length(settings::text) <= 32768
    and (settings #>> '{settings,term}') is not distinct from term),
  plan jsonb not null check (jsonb_typeof(plan) = 'object' and octet_length(plan::text) <= 524288),
  created_at timestamptz not null default statement_timestamp(),
  updated_at timestamptz not null default statement_timestamp(),
  foreign key (profile_id, user_id) references public.student_profiles(id, user_id) on delete cascade
);
create index student_freshman_owner_idx on public.student_freshman_strategies(user_id, profile_id, updated_at desc);
create trigger set_updated_at before update on public.student_freshman_strategies
  for each row execute function private.set_updated_at();
alter table public.student_freshman_strategies enable row level security;
revoke all on public.student_freshman_strategies from public, anon, authenticated, service_role;
grant select, delete on public.student_freshman_strategies to authenticated;
grant insert (profile_id, name, term, strategy_id, settings, plan) on public.student_freshman_strategies to authenticated;
grant update (name) on public.student_freshman_strategies to authenticated;
create policy owner_read on public.student_freshman_strategies for select to authenticated
  using ((select auth.uid()) = user_id);
create policy owner_create on public.student_freshman_strategies for insert to authenticated
  with check ((select auth.uid()) = user_id and exists (
    select from public.student_profiles p where p.id = profile_id and p.user_id = (select auth.uid())
  ));
create policy owner_rename on public.student_freshman_strategies for update to authenticated
  using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
create policy owner_delete on public.student_freshman_strategies for delete to authenticated
  using ((select auth.uid()) = user_id);
