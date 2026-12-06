-- Batch the existing reviewed projection without granting access to private observations.
create function public.query_yonsei_mileage_batch(requested_courses text[])
returns jsonb language plpgsql stable security invoker set search_path = '' as $$
begin
  if requested_courses is null or cardinality(requested_courses) > 80 or exists (
    select from unnest(requested_courses) as codes(code) where code is null or code !~ '^[A-Z]{3}[0-9]{4}$'
  ) then
    raise exception 'invalid_mileage_batch' using errcode = '22023';
  end if;
  return coalesce((select jsonb_agg(observation order by code, observation->>'term', observation->>'section_key')
    from (select distinct code from unnest(requested_courses) as codes(code)) as requested
    cross join lateral jsonb_array_elements(public.query_yonsei_mileage(requested_course=>code)) as items(observation)),
    '[]'::jsonb);
end;
$$;
revoke all on function public.query_yonsei_mileage_batch(text[]) from public, anon, authenticated, service_role;
grant execute on function public.query_yonsei_mileage_batch(text[]) to anon, authenticated;

create table public.student_mileage_strategies (
  id uuid primary key default gen_random_uuid(),
  profile_id uuid not null,
  user_id uuid not null default auth.uid(),
  term text not null check (term ~ '^20[0-9]{2}-[12]$'),
  input_version text not null check (input_version ~ '^[0-9a-f]{64}$'),
  settings jsonb not null check (jsonb_typeof(settings)='object' and octet_length(settings::text)<=32768),
  allocations jsonb not null check (jsonb_typeof(allocations)='object' and octet_length(allocations::text)<=4096),
  created_at timestamptz not null default statement_timestamp(),
  foreign key (profile_id,user_id) references public.student_profiles(id,user_id) on delete cascade
);
create index student_mileage_owner_idx on public.student_mileage_strategies(user_id,profile_id,created_at desc);
alter table public.student_mileage_strategies enable row level security;
revoke all on public.student_mileage_strategies from public, anon, authenticated, service_role;
grant select, delete on public.student_mileage_strategies to authenticated;
grant insert (profile_id,term,input_version,settings,allocations) on public.student_mileage_strategies to authenticated;
create policy mileage_strategy_read on public.student_mileage_strategies for select to authenticated
  using ((select auth.uid())=user_id);
create policy mileage_strategy_create on public.student_mileage_strategies for insert to authenticated
  with check ((select auth.uid())=user_id and exists (
    select from public.student_profiles p where p.id=profile_id and p.user_id=(select auth.uid())
  ));
create policy mileage_strategy_delete on public.student_mileage_strategies for delete to authenticated
  using ((select auth.uid())=user_id);
