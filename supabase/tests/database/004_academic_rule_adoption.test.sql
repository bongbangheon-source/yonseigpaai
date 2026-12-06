begin;
create extension if not exists pgtap with schema extensions;
set local search_path = public, extensions;
select plan(8);

select ok(not has_table_privilege('anon', 'private.academic_rule_bundles', 'SELECT'), 'anonymous cannot read rule bundles');
select ok(not has_table_privilege('authenticated', 'private.academic_rule_bundles', 'INSERT'), 'students cannot publish rule bundles');
select ok(has_table_privilege('service_role', 'private.academic_rule_bundles', 'SELECT, INSERT'), 'server can read and import');
select ok(not has_table_privilege('service_role', 'private.academic_rule_bundles', 'UPDATE'), 'stored source version is immutable');

insert into auth.users(id, email) values ('94000000-0000-4000-8000-000000000001', 'a13-review@example.invalid');
insert into public.student_profiles(id, user_id, university_id, admission_year)
values ('94000000-0000-4000-8000-000000000002', '94000000-0000-4000-8000-000000000001',
        '20000000-0000-4000-8000-000000000001', 2026);
set local role authenticated;
set local request.jwt.claim.sub = '94000000-0000-4000-8000-000000000001';

create temporary table parser_upgrade as
select public.create_student_import('94000000-0000-4000-8000-000000000002', repeat('1', 64),
  'pdf', 'student-yonsei-pdf-v1', '{"layout":1}') as original;
select is(public.create_student_import('94000000-0000-4000-8000-000000000002', repeat('1', 64),
  'pdf', 'student-yonsei-pdf-v2', '{"layout":2}')->>'id', (select original->>'id' from parser_upgrade),
  'v2 upgrades the existing draft in place');
select is((select review_preview->>'layout' from public.student_imports where file_hash = repeat('1', 64)),
  '2', 'updated draft contains the new preview');
reset role;
update public.student_imports set status = 'confirmed', delete_after = null, parser_version = 'student-yonsei-pdf-v1',
  review_preview = null where file_hash = repeat('1', 64);
set local role authenticated;
select is(public.create_student_import('94000000-0000-4000-8000-000000000002', repeat('1', 64),
  'pdf', 'student-yonsei-pdf-v2', '{"layout":2}')->>'status', 'confirmed', 'v2 preserves confirmed v1 records');
select is((select count(*) from public.student_imports where file_hash = repeat('1', 64)), 1::bigint,
  're-upload does not create a second confirmed history');

select * from finish();
rollback;
