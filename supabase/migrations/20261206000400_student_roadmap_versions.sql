alter table public.student_roadmaps
  add column version_number bigint,
  add column parent_id uuid references public.student_roadmaps(id) on delete set null,
  add column request_id uuid;

with numbered as (
  select id, row_number() over (partition by profile_id order by created_at, id) as number
  from public.student_roadmaps
)
update public.student_roadmaps r set version_number = n.number from numbered n where r.id = n.id;
alter table public.student_roadmaps
  alter column version_number set not null,
  add unique (profile_id, version_number),
  add unique (profile_id, request_id);
grant insert (parent_id, request_id) on public.student_roadmaps to authenticated;

create table public.student_roadmap_workspaces (
  profile_id uuid primary key,
  user_id uuid not null,
  active_roadmap_id uuid references public.student_roadmaps(id) on delete set null,
  revision bigint not null default 0 check (revision >= 0),
  last_version bigint not null default 0 check (last_version >= 0),
  foreign key (profile_id, user_id) references public.student_profiles(id, user_id) on delete cascade
);

insert into public.student_roadmap_workspaces (profile_id, user_id, last_version)
select profile_id, user_id, max(version_number) from public.student_roadmaps group by profile_id, user_id;
alter table public.student_roadmap_workspaces enable row level security;
revoke all on public.student_roadmap_workspaces from public, anon, authenticated, service_role;
grant select on public.student_roadmap_workspaces to authenticated;
create policy owner_workspace_read on public.student_roadmap_workspaces for select to authenticated
  using ((select auth.uid()) = user_id);

create function public.assign_student_roadmap_version()
returns trigger language plpgsql security definer set search_path = ''
as $$
begin
  if not exists (
    select 1 from public.student_profiles p
    where p.id = new.profile_id and p.user_id = new.user_id
  ) or (new.parent_id is not null and not exists (
    select 1 from public.student_roadmaps r
    where r.id = new.parent_id and r.profile_id = new.profile_id and r.user_id = new.user_id
  )) then
    raise insufficient_privilege using message = 'roadmap_profile_mismatch';
  end if;

  insert into public.student_roadmap_workspaces as workspace (profile_id, user_id, last_version)
    values (new.profile_id, new.user_id, 1)
    on conflict (profile_id) do update set last_version = workspace.last_version + 1
    returning last_version into new.version_number;
  return new;
end;
$$;
revoke all on function public.assign_student_roadmap_version() from public, anon, authenticated, service_role;
create trigger assign_roadmap_version before insert on public.student_roadmaps
  for each row execute function public.assign_student_roadmap_version();

create function public.choose_student_roadmap(target_profile uuid, target_plan uuid,
                                                expected_revision bigint, expected_plan uuid)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  chosen public.student_roadmap_workspaces%rowtype;
begin
  if not exists (
    select 1 from public.student_roadmaps r
    where r.id = target_plan and r.profile_id = target_profile and r.user_id = (select auth.uid())
  ) then
    raise no_data_found using message = 'roadmap_not_found';
  end if;

  update public.student_roadmap_workspaces w
    set active_roadmap_id = target_plan, revision = w.revision + 1
    where w.profile_id = target_profile and w.user_id = (select auth.uid())
      and w.revision = expected_revision and w.active_roadmap_id is not distinct from expected_plan
    returning w.* into chosen;

  if not found then
    return jsonb_build_object('applied', false);
  end if;
  return jsonb_build_object('applied', true, 'active_roadmap_id', chosen.active_roadmap_id,
                            'revision', chosen.revision);
end;
$$;
revoke all on function public.choose_student_roadmap(uuid, uuid, bigint, uuid) from public, anon, authenticated, service_role;
grant execute on function public.choose_student_roadmap(uuid, uuid, bigint, uuid) to authenticated;
