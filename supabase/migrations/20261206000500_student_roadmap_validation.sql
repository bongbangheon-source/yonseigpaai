-- Preserve legacy rows and their workspace pointers for history.
alter table public.student_roadmaps
  add column validation_state text not null default 'DRAFT'
    check (validation_state in ('DRAFT','VALIDATED_COMPLETE','VALIDATED_CONDITIONAL','VALIDATED_PARTIAL')),
  add column validated_at timestamptz,
  add constraint student_roadmap_validation_time
    check ((validation_state = 'DRAFT') = (validated_at is null));

revoke insert (profile_id,profile_version,catalogue_version,rules_version,rule_version,
               settings,plan,parent_id,request_id) on public.student_roadmaps from authenticated;
drop policy owner_roadmap_create on public.student_roadmaps;
drop function public.choose_student_roadmap(uuid,uuid,bigint,uuid);

create table private.roadmap_evidence_clock (
  singleton boolean primary key check (singleton),
  revision bigint not null default 0
);
insert into private.roadmap_evidence_clock(singleton) values (true);
create table private.roadmap_profile_clock (
  profile_id uuid primary key references public.student_profiles(id) on delete cascade,
  revision bigint not null default 0
);
insert into private.roadmap_profile_clock(profile_id) select id from public.student_profiles;
create table private.roadmap_attestations (
  roadmap_id uuid primary key references public.student_roadmaps(id) on delete cascade,
  fingerprint bytea not null,
  profile_epoch bigint not null,
  catalogue_epoch bigint not null,
  validator text not null check (validator = 'independent_academic_replay_v1'),
  audit_status text not null check (audit_status in ('conditional_requirements_met','requirements_remaining'))
);
revoke all on private.roadmap_evidence_clock, private.roadmap_profile_clock, private.roadmap_attestations
  from public, anon, authenticated, service_role;

create function private.advance_roadmap_profile_clock()
returns trigger language plpgsql security definer set search_path = ''
as $$
declare
  previous_profile uuid;
  current_profile uuid;
begin
  if TG_TABLE_NAME = 'student_profiles' then
    insert into private.roadmap_profile_clock(profile_id) values (new.id)
      on conflict (profile_id) do update set revision = private.roadmap_profile_clock.revision + 1;
    return null;
  end if;
  if TG_OP <> 'INSERT' then previous_profile := old.profile_id; end if;
  if TG_OP <> 'DELETE' then current_profile := new.profile_id; end if;
  update private.roadmap_profile_clock set revision = revision + 1
    where profile_id in (previous_profile, current_profile);
  return null;
end;
$$;
create trigger roadmap_profile_revision after insert or update on public.student_profiles
  for each row execute function private.advance_roadmap_profile_clock();

create function private.advance_roadmap_evidence_clock()
returns trigger language plpgsql security definer set search_path = ''
as $$
begin
  update private.roadmap_evidence_clock set revision = revision + 1 where singleton;
  return null;
end;
$$;
revoke all on function private.advance_roadmap_profile_clock(), private.advance_roadmap_evidence_clock()
  from public, anon, authenticated, service_role;

do $$
declare
  relation regclass;
begin
  foreach relation in array array['public.student_records','public.student_certifications',
      'public.student_imports','public.student_majors','public.student_review_preferences']::regclass[]
  loop
    execute format('create trigger roadmap_profile_revision after insert or update or delete on %s
      for each row execute function private.advance_roadmap_profile_clock()', relation);
  end loop;
  foreach relation in array array['public.courses','public.course_sections','public.terms',
      'public.campuses','public.departments','public.syllabi','public.graduation_rules',
      'public.requirement_groups','public.requirement_items','private.academic_rule_bundles',
      'private.yonsei_section_sources','private.portal_collection_snapshots',
      'private.catalog_observations']::regclass[]
  loop
    execute format('create trigger roadmap_evidence_revision after insert or update or delete or truncate on %s
      for each statement execute function private.advance_roadmap_evidence_clock()', relation);
  end loop;
end;
$$;

create function public.roadmap_validation_context(target_profile uuid)
returns jsonb language sql stable security definer set search_path = ''
as $$
  select jsonb_build_object('owner_id', p.user_id, 'profile_epoch', c.revision, 'catalogue_epoch', g.revision)
  from public.student_profiles p join private.roadmap_profile_clock c on c.profile_id = p.id
  cross join private.roadmap_evidence_clock g
  where p.id = target_profile and p.user_id = (select auth.uid()) and g.singleton
$$;

create function private.lock_roadmap_validation_context(
  target_profile uuid, target_owner uuid, profile_epoch bigint, catalogue_epoch bigint)
returns void language plpgsql security definer set search_path = ''
as $$
declare
  current_profile bigint;
  current_catalogue bigint;
begin
  perform 1 from public.student_profiles p where p.id = target_profile and p.user_id = target_owner for share;
  if not found then raise no_data_found using message = 'roadmap_profile_not_found'; end if;
  select revision into current_catalogue from private.roadmap_evidence_clock where singleton for share;
  select revision into current_profile from private.roadmap_profile_clock where profile_id = target_profile for share;
  if current_profile is null or current_catalogue is null
     or current_profile is distinct from profile_epoch or current_catalogue is distinct from catalogue_epoch then
    raise sqlstate 'PT409' using message = 'roadmap_validation_evidence_changed';
  end if;
end;
$$;

create function private.roadmap_fingerprint(item public.student_roadmaps)
returns bytea language sql immutable set search_path = ''
as $$
  select sha256(convert_to(jsonb_build_array(item.id, item.user_id, item.profile_id, item.settings, item.plan,
    item.profile_version, item.catalogue_version, item.rules_version, item.rule_version,
    item.validation_state, item.validated_at)::text,'UTF8'))
$$;

create function public.save_validated_student_roadmap(
  target_profile uuid, target_owner uuid, profile_epoch bigint, catalogue_epoch bigint,
  checked_plan jsonb, audit_status text)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  saved public.student_roadmaps%rowtype;
  state text;
begin
  perform private.lock_roadmap_validation_context(target_profile,target_owner,profile_epoch,catalogue_epoch);
  state := case
    when audit_status = 'conditional_requirements_met' and checked_plan#>>'{plan,status}' = 'CONDITIONAL_PLAN'
      then 'VALIDATED_CONDITIONAL'
    when audit_status in ('requirements_remaining','conditional_requirements_met') and checked_plan#>>'{plan,status}' = 'PARTIAL_PLAN'
      then 'VALIDATED_PARTIAL'
  end;
  if state is null or coalesce(checked_plan#>>'{plan,id}', '') !~ '^[0-9a-f]{64}$'
     or jsonb_typeof(checked_plan#>'{plan,terms}') is distinct from 'array' then
    raise invalid_parameter_value using message = 'roadmap_validation_required';
  end if;
  insert into public.student_roadmaps (
    profile_id,user_id,profile_version,catalogue_version,rules_version,rule_version,settings,plan,
    parent_id,request_id,validation_state,validated_at)
  values (target_profile,target_owner,checked_plan->>'profile_version',checked_plan->>'catalogue_version',
    checked_plan->>'rules_version',checked_plan->>'rule_version',checked_plan->'settings',checked_plan->'plan',
    (checked_plan->>'parent_id')::uuid,(checked_plan->>'request_id')::uuid,state,clock_timestamp())
  returning * into saved;
  insert into private.roadmap_attestations values
    (saved.id,private.roadmap_fingerprint(saved),profile_epoch,catalogue_epoch,'independent_academic_replay_v1',audit_status);
  return to_jsonb(saved);
end;
$$;

create function public.activate_validated_student_roadmap(
  target_profile uuid, target_owner uuid, profile_epoch bigint, catalogue_epoch bigint, target_plan uuid,
  expected_revision bigint, expected_plan uuid, allow_partial boolean)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  selected public.student_roadmaps%rowtype;
  workspace public.student_roadmap_workspaces%rowtype;
begin
  perform private.lock_roadmap_validation_context(target_profile,target_owner,profile_epoch,catalogue_epoch);
  select * into selected from public.student_roadmaps r
    where r.id = target_plan and r.user_id = target_owner and r.profile_id = target_profile for share;
  if not found then raise no_data_found using message = 'roadmap_not_found'; end if;
  if (selected.validation_state not in ('VALIDATED_COMPLETE','VALIDATED_CONDITIONAL')
       and (selected.validation_state <> 'VALIDATED_PARTIAL' or allow_partial is distinct from true))
     or not exists (select 1 from private.roadmap_attestations a
       where a.roadmap_id = selected.id and a.profile_epoch = activate_validated_student_roadmap.profile_epoch
         and a.catalogue_epoch = activate_validated_student_roadmap.catalogue_epoch
         and a.fingerprint = private.roadmap_fingerprint(selected)) then
    raise sqlstate 'PT409' using message = 'roadmap_validation_required_or_stale';
  end if;
  update public.student_roadmap_workspaces w set active_roadmap_id = selected.id, revision = w.revision + 1
    where w.profile_id = target_profile and w.user_id = target_owner and w.revision = expected_revision
      and w.active_roadmap_id is not distinct from expected_plan
    returning w.* into workspace;
  if not found then return jsonb_build_object('applied',false); end if;
  return jsonb_build_object('applied',true,'active_roadmap_id',workspace.active_roadmap_id,'revision',workspace.revision);
end;
$$;

revoke all on function private.lock_roadmap_validation_context(uuid,uuid,bigint,bigint),
  private.roadmap_fingerprint(public.student_roadmaps), public.roadmap_validation_context(uuid),
  public.save_validated_student_roadmap(uuid,uuid,bigint,bigint,jsonb,text),
  public.activate_validated_student_roadmap(uuid,uuid,bigint,bigint,uuid,bigint,uuid,boolean)
  from public, anon, authenticated, service_role;
grant execute on function public.roadmap_validation_context(uuid) to authenticated;
grant execute on function public.save_validated_student_roadmap(uuid,uuid,bigint,bigint,jsonb,text),
  public.activate_validated_student_roadmap(uuid,uuid,bigint,bigint,uuid,bigint,uuid,boolean) to service_role;
