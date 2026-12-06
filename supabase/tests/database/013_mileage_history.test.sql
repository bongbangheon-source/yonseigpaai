begin;
create extension if not exists pgtap with schema extensions;
set local search_path=public,extensions;
select plan(5);
select ok(not has_table_privilege('anon','private.yonsei_section_mileage','select'),'raw mileage view is private');
select ok(not has_table_privilege('authenticated','private.portal_collection_snapshots','select'),'signed-in users cannot read raw snapshots');
select ok(not has_function_privilege('service_role','public.query_yonsei_mileage(text,uuid,text,text)','execute'),
  'service role does not need the public projection');
set local role anon;
select is(public.query_yonsei_mileage(), '[]'::jsonb, 'scope required for anonymous queries');
select is(public.query_yonsei_mileage(requested_course=>'ZZZ0000'), '[]'::jsonb, 'unknown course is empty');
reset role;
select * from finish();
rollback;
