begin;
create extension if not exists pgtap with schema extensions;
set local search_path = public, extensions;
select plan(9);

insert into auth.users (id,email) values
 ('d5000000-0000-4000-8000-000000000001','roadmap-a@example.invalid'),
 ('d5000000-0000-4000-8000-000000000002','roadmap-b@example.invalid');
insert into public.student_profiles (id,user_id,university_id,admission_year,major_type) values
 ('d5010000-0000-4000-8000-000000000001','d5000000-0000-4000-8000-000000000001',
  '20000000-0000-4000-8000-000000000001',2025,'single'),
 ('d5010000-0000-4000-8000-000000000002','d5000000-0000-4000-8000-000000000002',
  '20000000-0000-4000-8000-000000000001',2025,'single');

select ok(not has_table_privilege('anon','public.student_roadmaps','select'),'anonymous cannot read roadmaps');
select ok(not has_column_privilege('authenticated','public.student_roadmaps','user_id','INSERT'),
          'request cannot substitute an owner');
select ok(not has_table_privilege('authenticated','public.student_roadmaps','update'),
          'saved roadmap is immutable');
insert into public.student_roadmaps
 (profile_id,user_id,profile_version,catalogue_version,rules_version,rule_version,settings,plan)
 values ('d5010000-0000-4000-8000-000000000001','d5000000-0000-4000-8000-000000000001',
         repeat('a',64),repeat('b',64),repeat('c',64),'test','{}','{}');
select ok(not has_any_column_privilege('authenticated','public.student_roadmaps','insert'),
          'authenticated cannot create trusted or legacy rows directly');
select ok(not has_column_privilege('authenticated','public.student_roadmaps','validation_state','update'),
          'authenticated cannot set validation metadata');
set local role authenticated;
set local request.jwt.claim.sub = 'd5000000-0000-4000-8000-000000000001';
select is((select count(*) from public.student_roadmaps),1::bigint,'owner reads own plan');
set local request.jwt.claim.sub = 'd5000000-0000-4000-8000-000000000002';
select is((select count(*) from public.student_roadmaps),0::bigint,'another user sees no plan');
select results_eq($remove$delete from public.student_roadmaps returning 1$remove$,
 'select 1 where false','another user deletes zero rows');
set local request.jwt.claim.sub = 'd5000000-0000-4000-8000-000000000001';
select results_eq($remove$delete from public.student_roadmaps returning 1$remove$,
 'select 1','owner can delete saved plan');
reset role;
select * from finish();
rollback;
