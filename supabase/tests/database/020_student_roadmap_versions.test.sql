begin;
create extension if not exists pgtap with schema extensions;
set local search_path = public, extensions;
select plan(29);

insert into auth.users (id,email) values
 ('d5000000-0000-4000-8000-000000000001','roadmap-a@example.invalid'),
 ('d5000000-0000-4000-8000-000000000002','roadmap-b@example.invalid');
insert into public.student_profiles (id,user_id,university_id,admission_year,major_type) values
 ('d5010000-0000-4000-8000-000000000001','d5000000-0000-4000-8000-000000000001',
  '20000000-0000-4000-8000-000000000001',2025,'single'),
 ('d5010000-0000-4000-8000-000000000002','d5000000-0000-4000-8000-000000000002',
  '20000000-0000-4000-8000-000000000001',2025,'single');


create function pg_temp.selected(version bigint, expected bigint, prior bigint, partial boolean default false)
returns boolean language sql as $$
  select (public.activate_validated_student_roadmap(
    'd5010000-0000-4000-8000-000000000001','d5000000-0000-4000-8000-000000000001',
    (select revision from private.roadmap_profile_clock where profile_id='d5010000-0000-4000-8000-000000000001'),
    (select revision from private.roadmap_evidence_clock), (select id from public.student_roadmaps where version_number=version),
    expected, (select id from public.student_roadmaps where version_number=prior),partial)->>'applied')::boolean
$$;

create function pg_temp.save_fixture(kind text, request uuid default null, parent bigint default null)
returns jsonb language sql as $$
  select public.save_validated_student_roadmap(
    'd5010000-0000-4000-8000-000000000001','d5000000-0000-4000-8000-000000000001',
    (select revision from private.roadmap_profile_clock where profile_id='d5010000-0000-4000-8000-000000000001'),
    (select revision from private.roadmap_evidence_clock),jsonb_build_object('settings','{}'::jsonb,
      'plan',jsonb_build_object('id',repeat('f',64),'status',kind,'terms',jsonb_build_array(jsonb_build_object('term','2027-1'))),
      'profile_version',repeat('a',64),'catalogue_version',repeat('b',64),'rules_version',repeat('c',64),'rule_version','test',
      'request_id',request,'parent_id',(select id from public.student_roadmaps where version_number=parent)),
    case when kind='PARTIAL_PLAN' then 'requirements_remaining' else 'conditional_requirements_met' end)
$$;

select ok(not has_table_privilege('anon','public.student_roadmap_workspaces','select'),'anonymous has no workspace access');
select ok(not has_table_privilege('authenticated','public.student_roadmap_workspaces','update'),'selection writes use CAS');
select ok(not has_function_privilege('anon','public.save_validated_student_roadmap(uuid,uuid,bigint,bigint,jsonb,text)','execute'),
  'anonymous cannot create a proof');
select ok(not has_function_privilege('authenticated','public.save_validated_student_roadmap(uuid,uuid,bigint,bigint,jsonb,text)','execute'),
  'authenticated cannot create a proof');
select ok(not has_function_privilege('authenticated',
 'public.activate_validated_student_roadmap(uuid,uuid,bigint,bigint,uuid,bigint,uuid,boolean)','execute'),
  'authenticated cannot execute validated activation');
select ok(to_regprocedure('public.choose_student_roadmap(uuid,uuid,bigint,uuid)') is null,'old activation is removed');
select ok(not has_table_privilege('authenticated','private.roadmap_attestations','insert'),'proof metadata is server-only');
select ok(not has_table_privilege('service_role','public.student_roadmaps','insert'),'service uses the constrained function');

select is((pg_temp.save_fixture('CONDITIONAL_PLAN','d5020000-0000-4000-8000-000000000001')->>'version_number')::bigint,
          1::bigint,'initial version is assigned');
select is((select active_roadmap_id from public.student_roadmap_workspaces),null::uuid,'saving leaves selection unchanged');
select throws_ok($$select pg_temp.save_fixture('CONDITIONAL_PLAN','d5020000-0000-4000-8000-000000000001')$$,
  '23505',null,'request is unique within a profile');
select is(pg_temp.selected(1,0,null),true,'explicit verified selection succeeds');
select is((pg_temp.save_fixture('CONDITIONAL_PLAN',null,1)->>'version_number')::bigint,2::bigint,'alternative has next version');
select is((select count(*) from private.roadmap_attestations),2::bigint,'each saved version has its own proof');
select is((select count(distinct fingerprint) from private.roadmap_attestations),2::bigint,
 'identical visible selections still produce distinct plan fingerprints');
select ok((select every(a.fingerprint=private.roadmap_fingerprint(r)) from public.student_roadmaps r
           join private.roadmap_attestations a on a.roadmap_id=r.id),'proof binds the persisted plan and settings');
do $$
declare
  stored public.student_roadmaps%rowtype;
  previous bytea;
begin
  select * into stored from public.student_roadmaps where version_number=1;
  previous := private.roadmap_fingerprint(stored);
  stored.settings := jsonb_build_object('target_term','2027-1');
  perform set_config('roadmap.check_fingerprint_varies', (previous <> private.roadmap_fingerprint(stored))::text, true);
end;
$$;
select is(current_setting('roadmap.check_fingerprint_varies'),'true','independent settings changes produce a different fingerprint');
select is(pg_temp.selected(2,0,null),false,'old write loses CAS');
select is(pg_temp.selected(2,1,1),true,'owner chooses child with matching revision');
select is(pg_temp.selected(1,2,2),true,'owner can restore verified parent');

insert into public.student_roadmaps
 (profile_id,user_id,profile_version,catalogue_version,rules_version,rule_version,settings,plan)
 values ('d5010000-0000-4000-8000-000000000001','d5000000-0000-4000-8000-000000000001',
         repeat('a',64),repeat('b',64),repeat('c',64),'test','{}','{}');
select is((select validation_state from public.student_roadmaps where version_number=3),'DRAFT','legacy history has no proof');
select throws_ok('select pg_temp.selected(3,3,1)','PT409',null,'the legacy draft cannot be selected');
select is((pg_temp.save_fixture('PARTIAL_PLAN')->>'validation_state'),'VALIDATED_PARTIAL','partially validated version is recorded');
select throws_ok('select pg_temp.selected(4,3,1)','PT409',null,'partial result needs explicit consent');
select is(pg_temp.selected(4,3,1,true),true,'explicit partial acknowledgement admits checked partial result');

update public.student_profiles set admission_year=2024 where id='d5010000-0000-4000-8000-000000000001';
select throws_ok('select pg_temp.selected(1,4,4)','PT409',null,'academic change invalidates previous attestation');
select is((pg_temp.save_fixture('CONDITIONAL_PLAN')->>'version_number')::bigint,5::bigint,'regeneration creates next version');
update private.roadmap_evidence_clock set revision=revision+1 where singleton;
select throws_ok('select pg_temp.selected(5,4,4)','PT409',null,'catalogue epoch change invalidates previous attestation');

set local role authenticated;
set local request.jwt.claim.sub = 'd5000000-0000-4000-8000-000000000002';
select is((select count(*) from public.student_roadmap_workspaces),0::bigint,'peer sees no workspace');
reset role;
select * from finish();
rollback;
