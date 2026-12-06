begin;
select plan(10);
select ok(bool_and(relrowsecurity), 'All supplemental evidence tables have RLS')
  from pg_class where oid in ('private.yonsei_course_equivalences'::regclass,
    'private.yonsei_exchange_offerings'::regclass, 'private.yonsei_curriculum_observations'::regclass);
select ok(not has_table_privilege('anon','private.yonsei_course_equivalences','SELECT'), 'No guest identity-table reads');
select ok(not has_table_privilege('authenticated','private.yonsei_curriculum_observations','INSERT'), 'No student curriculum writes');
select ok(not has_table_privilege('authenticated','private.yonsei_exchange_offerings','UPDATE'), 'No student offering writes');
select ok(not has_function_privilege('anon','public.yonsei_course_equivalences(text[])','EXECUTE'), 'No guest identity RPC');
select ok(has_function_privilege('authenticated','public.yonsei_course_equivalences(text[])','EXECUTE'), 'Student identity RPC allowed');
insert into private.yonsei_course_equivalences values
  ('ZZA1001','ZZA1002','2026-2','2026-2',true,'VERIFIED','Synthetic evidence A',repeat('a',64)),
  ('ZZB1001','ZZB1002','2026-2','2026-2',true,'VERIFIED','Synthetic evidence B',repeat('b',64));
select is((select status from public.yonsei_course_equivalences(array['ZZA1002'])), 'VERIFIED', 'Code-scoped relation is returned');
select is((select count(*) from public.yonsei_course_equivalences(array['ZZC1001'])), 0::bigint, 'Unrelated code exposes no rows');
insert into private.yonsei_course_equivalences values
  ('ZZA1001','ZZA1002','2026-2','2027-2',true,'VERIFIED','Synthetic conflicting evidence',repeat('c',64));
select is((select count(*) from public.yonsei_course_equivalences(array['ZZA1002']) where status='CONFLICT'),
  2::bigint, 'Conflicting observed scopes return conflict in both rows');
select throws_ok($$select public.yonsei_roadmap_evidence('archive', -1)$$, '22023', null, 'Out-of-range pagination rejected');
select * from finish();
rollback;
