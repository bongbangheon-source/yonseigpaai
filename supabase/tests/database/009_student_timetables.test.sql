begin;
create extension if not exists pgtap with schema extensions;
set local search_path = public, extensions;
select plan(12);

insert into auth.users (id,email) values
 ('d6000000-0000-4000-8000-000000000001','timetable-a@example.invalid'),
 ('d6000000-0000-4000-8000-000000000002','timetable-b@example.invalid');
insert into public.student_profiles (id,user_id,university_id,admission_year,major_type) values
 ('d6010000-0000-4000-8000-000000000001','d6000000-0000-4000-8000-000000000001',
  '20000000-0000-4000-8000-000000000001',2025,'single'),
 ('d6010000-0000-4000-8000-000000000002','d6000000-0000-4000-8000-000000000002',
  '20000000-0000-4000-8000-000000000001',2025,'single');
insert into public.student_roadmaps
 (id,profile_id,user_id,profile_version,catalogue_version,rules_version,rule_version,settings,plan)
 values ('d6020000-0000-4000-8000-000000000002','d6010000-0000-4000-8000-000000000002',
         'd6000000-0000-4000-8000-000000000002',repeat('a',64),repeat('b',64),repeat('c',64),'test','{}','{}');

select ok(not has_table_privilege('anon','public.student_timetables','select'),'anonymous cannot read timetables');
select ok(not has_column_privilege('authenticated','public.student_timetables','user_id','INSERT'),
          'authenticated client cannot substitute an owner');
select ok(not has_table_privilege('authenticated','public.student_timetables','update'),'saved versions are immutable');

set local role authenticated;
set local request.jwt.claim.sub = 'd6000000-0000-4000-8000-000000000001';
prepare create_timetable(uuid,uuid,uuid) as
  insert into public.student_timetables
   (profile_id,source_roadmap_id,supersedes_id,term,profile_version,catalogue_version,rules_version,roadmap_version,
    rule_version,settings,plan)
    values ($1,$2,$3,'2026-2',repeat('a',64),repeat('b',64),repeat('c',64),repeat('d',64),'test','{}','{}');
select lives_ok($$execute create_timetable('d6010000-0000-4000-8000-000000000001',null,null)$$,
                'owner saves a timetable');
select throws_ok($$execute create_timetable('d6010000-0000-4000-8000-000000000002',null,null)$$,
                  '42501',null,'another user profile is rejected');
select throws_ok($$execute create_timetable('d6010000-0000-4000-8000-000000000001',
                                           'd6020000-0000-4000-8000-000000000002',null)$$,
                  '42501',null,'another user roadmap is rejected');
select set_config('test.timetable_id',(select id::text from public.student_timetables),true);
select lives_ok($$execute create_timetable('d6010000-0000-4000-8000-000000000001',null,
                                           current_setting('test.timetable_id')::uuid)$$,
                'owner creates a revision linked to the original');
select is((select count(*) from public.student_timetables),2::bigint,'owner keeps both versions');
set local request.jwt.claim.sub = 'd6000000-0000-4000-8000-000000000002';
select is((select count(*) from public.student_timetables),0::bigint,'another user sees zero rows');
select results_eq($$delete from public.student_timetables returning 1$$,'select 1 where false',
                  'another user deletes zero rows');
select throws_ok($$execute create_timetable('d6010000-0000-4000-8000-000000000002',null,
                                            current_setting('test.timetable_id')::uuid)$$,
                  '23503',null,'another user cannot link a revision');
set local request.jwt.claim.sub = 'd6000000-0000-4000-8000-000000000001';
select results_eq($$delete from public.student_timetables where id = current_setting('test.timetable_id')::uuid
                    returning 1$$,'select 1','owner can delete a chosen version');
reset role;
select * from finish();
rollback;
