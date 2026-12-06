begin;
select plan(8);
select has_table('private','yonsei_registration_rules','Rules have a dedicated private store');
select ok((select relrowsecurity from pg_class where oid='private.yonsei_registration_rules'::regclass),'Rules use RLS');
select ok(not has_table_privilege('anon','private.yonsei_registration_rules','SELECT'),'No direct guest rule access');
select ok(not has_table_privilege('authenticated','private.yonsei_registration_rules','INSERT'),'No user rule writes');
select ok(not has_function_privilege('anon',
  'private.query_yonsei_catalogue(text,text,text,text,text,text,text,numeric,integer,boolean,integer,integer)',
  'EXECUTE'),'Internal projection is not granted');
select ok(has_function_privilege('anon',
  'public.query_yonsei_catalogue(text,text,text,text,text,text,text,numeric,integer,boolean,integer,integer)',
  'EXECUTE'),'Public catalogue keeps its guest grant');
select is((select count(*) from private.yonsei_registration_rules where source_id='C07' and strength='required'),
  1::bigint,'C07 hard evidence is seeded without requiring preexisting local data');
select is(public.query_yonsei_catalogue('sections',academic_term=>'2026-2')->'items','[]'::jsonb,
  'An empty source keeps the historical catalogue contract');
select * from finish();
rollback;
