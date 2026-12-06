begin;
create extension if not exists pgtap with schema extensions;
set local search_path=public,extensions;
select plan(13);

insert into auth.users (id,email) values
 ('d8010000-0000-4000-8000-000000000001','mileage-a@example.invalid'),
 ('d8010000-0000-4000-8000-000000000002','mileage-b@example.invalid');
insert into public.student_profiles (id,user_id,university_id,admission_year,major_type) values
 ('d8020000-0000-4000-8000-000000000001','d8010000-0000-4000-8000-000000000001',
  '20000000-0000-4000-8000-000000000001',2025,'single'),
 ('d8020000-0000-4000-8000-000000000002','d8010000-0000-4000-8000-000000000002',
  '20000000-0000-4000-8000-000000000001',2025,'single');

select ok(not has_table_privilege('anon','public.student_mileage_strategies','select'),'anonymous cannot read plans');
select ok(not has_table_privilege('service_role','public.student_mileage_strategies','select'),'API needs no admin grants');
select ok(not has_table_privilege('authenticated','public.student_mileage_strategies','update'),'saved rows immutable');
select ok(not has_column_privilege('authenticated','public.student_mileage_strategies','user_id','insert'),
 'client cannot choose another owner');
set local role anon;
select is(public.query_yonsei_mileage_batch(array['ZZZ0000','ZZZ0000']), '[]'::jsonb, 'unknown and duplicate codes safe');
select throws_ok($q$select public.query_yonsei_mileage_batch(array[null]::text[])$q$,
 '22023',null,'batch does not widen the public projection');
select throws_ok($q$select public.query_yonsei_mileage_batch(array_fill('ECO1101'::text,array[81]))$q$,
 '22023',null,'batch is bounded');
reset role;

set local role authenticated;
set local request.jwt.claim.sub='d8010000-0000-4000-8000-000000000001';
select lives_ok($q$insert into public.student_mileage_strategies(profile_id,term,input_version,settings,allocations)
 values ('d8020000-0000-4000-8000-000000000001','2026-2',repeat('a',64),'{}','{}')$q$,'owner can save');
select is((select count(*) from public.student_mileage_strategies),1::bigint,'owner can read');
select throws_ok($q$insert into public.student_mileage_strategies(profile_id,term,input_version,settings,allocations)
 values ('d8020000-0000-4000-8000-000000000002','2026-2',repeat('a',64),'{}','{}')$q$,
 '42501',null,'cannot attach a plan to another profile');
set local request.jwt.claim.sub='d8010000-0000-4000-8000-000000000002';
select is((select count(*) from public.student_mileage_strategies),0::bigint,'peer cannot read');
select is_empty($q$delete from public.student_mileage_strategies returning id$q$,'peer cannot delete');
set local request.jwt.claim.sub='d8010000-0000-4000-8000-000000000001';
select results_eq($q$delete from public.student_mileage_strategies returning profile_id$q$,
 $q$values ('d8020000-0000-4000-8000-000000000001'::uuid)$q$,'owner can delete');
reset role;
select * from finish();
rollback;
