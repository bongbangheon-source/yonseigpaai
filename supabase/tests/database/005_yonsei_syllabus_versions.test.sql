begin;
create extension if not exists pgtap with schema extensions;
set local search_path = public, extensions;
select plan(12);

select has_table('public', 'syllabi', 'Syllabi relate to existing sections');
select ok((select relrowsecurity from pg_class where oid = 'public.syllabi'::regclass), 'RLS is enabled');
select ok(not has_column_privilege('anon', 'public.syllabi', 'source_sha256', 'SELECT'), 'Source hash stays private');
select ok(not has_table_privilege('authenticated', 'public.syllabi', 'INSERT'), 'Students cannot write revisions');
select ok(not has_function_privilege('authenticated',
  'private.record_yonsei_syllabus(uuid,uuid,text,text,timestamptz,jsonb)', 'EXECUTE'),
  'Authenticated role cannot invoke the writer');

set local role service_role;
select is(private.record_yonsei_syllabus(
  '70000000-0000-4000-8000-000000000001', '10000000-0000-4000-8000-000000000001',
  repeat('a', 64), repeat('b', 64), '2026-12-01 00:00:00+00',
  '{"weekly_plan":[],"teamwork_presence":null,"assessment":{"midterm":0}}'
), 1, 'A first normalized document receives revision one');
select is(private.record_yonsei_syllabus(
  '70000000-0000-4000-8000-000000000001', '10000000-0000-4000-8000-000000000001',
  repeat('a', 64), repeat('b', 64), '2026-12-01 00:01:00+00',
  '{"weekly_plan":[],"teamwork_presence":null,"assessment":{"midterm":0}}'
), 1, 'Replaying the same source and normalized content returns its original revision');
select is(private.record_yonsei_syllabus(
  '70000000-0000-4000-8000-000000000001', '10000000-0000-4000-8000-000000000001',
  repeat('c', 64), repeat('d', 64), '2026-12-01 00:02:00+00', '{"teamwork_presence":true}'
), 2, 'Changed content adds a revision');
select ok((select teamwork_presence is null and assessment->>'midterm' = '0' from public.syllabi where revision = 1),
  'Revision one preserves observed zero and unknown teamwork');
select throws_ok($$
  select private.record_yonsei_syllabus(
    '70000000-0000-4000-8000-000000000001', '10000000-0000-4000-8000-000000000001',
    repeat('d',64), repeat('e',64), now(), '{"opaque_field":true}'
  )
$$, '22023', null, 'Unexpected source fields leave the batch unapplied');
reset role;
set local role anon;
select is((select count(id)::integer from public.syllabi), 0, 'Pending revisions remain private');
reset role;
update public.syllabi set validation_status = 'verified' where revision = 2;
set local role authenticated;
select is((select count(id)::integer from public.syllabi), 1, 'Only the verified revision of an open section is readable');
reset role;
select * from finish();
rollback;
