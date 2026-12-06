begin;
create extension if not exists pgtap with schema extensions;
set local search_path = public, extensions;
select plan(14);

insert into auth.users (id,email) values
 ('da010000-0000-4000-8000-000000000001','planning-a@example.invalid'),
 ('da010000-0000-4000-8000-000000000002','planning-b@example.invalid');
insert into public.student_profiles (id,user_id,university_id,admission_year) values
 ('da020000-0000-4000-8000-000000000001','da010000-0000-4000-8000-000000000001',
  '20000000-0000-4000-8000-000000000001',2025),
 ('da020000-0000-4000-8000-000000000002','da010000-0000-4000-8000-000000000002',
  '20000000-0000-4000-8000-000000000001',2025);

select ok(not has_table_privilege('anon','public.student_freshman_strategies','select'), 'anonymous cannot read strategies');
select ok(not has_column_privilege('authenticated','public.student_freshman_strategies','plan','update'), 'plan snapshot cannot be edited');
select ok(not has_column_privilege('authenticated','public.student_freshman_strategies','user_id','insert'), 'owner is derived from session');
set local role authenticated;
set local request.jwt.claim.sub = 'da010000-0000-4000-8000-000000000001';
select is((select admission_semester from student_profiles), null::smallint, 'legacy profile input is optional');
select lives_ok($q$update student_profiles set admission_semester=2,target_term='2090-2',preferred_credits=15.5,
 preferred_campus='sinchon',default_free_days='{4}', default_preferred_free_days='{0}'$q$,'owner can store future preferences');
select is((select target_term from student_profiles),'2090-2','future term reads without a catalogue link');
select throws_ok($q$update student_profiles set preferred_credits=31$q$,'23514',null,'credit limit enforced in database');
select throws_ok($q$update student_profiles set default_preferred_free_days='{4}'$q$,'23514',null,'overlapping defaults rejected');
select lives_ok($q$insert into student_freshman_strategies(profile_id,name,term,strategy_id,settings,plan)
 values ('da020000-0000-4000-8000-000000000001','first','2026-2',repeat('a',64),'{"settings":{"term":"2026-2"}}','{}')$q$,
 'owner can save a term-specific strategy');
select throws_ok($q$insert into student_freshman_strategies(profile_id,name,term,strategy_id,settings,plan)
 values ('da020000-0000-4000-8000-000000000002','peer','2026-2',repeat('b',64),'{"settings":{"term":"2026-2"}}','{}')$q$,
 '42501',null,'owner cannot attach to a peer profile');
select results_eq($q$update student_freshman_strategies set name='changed' returning name$q$,
 $q$values ('changed'::text)$q$,'owner can rename');
set local request.jwt.claim.sub = 'da010000-0000-4000-8000-000000000002';
select is((select count(*) from student_freshman_strategies),0::bigint,'peer cannot read');
select is_empty($q$update student_freshman_strategies set name='peer' returning id$q$,'peer cannot rename');
select is_empty($q$delete from student_freshman_strategies returning id$q$,'peer cannot delete');
reset role;
select * from finish();
rollback;
