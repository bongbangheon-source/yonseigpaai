begin;
select plan(17);

select ok(not has_function_privilege('anon',
  'public.openai_reserve(text,uuid,uuid,text,text,date,integer,integer)', 'execute'), 'anon cannot reserve');
select ok(not has_function_privilege('authenticated',
  'public.openai_settle(text,uuid,uuid,integer,integer,integer,integer,integer)', 'execute'), 'browser cannot settle');
select ok(not has_table_privilege('service_role','private.openai_attempts','update'), 'service uses narrowed RPC');
select is(public.openai_reserve('production', gen_random_uuid(), gen_random_uuid(), repeat('a',64),
  'gpt-6-luna', '2026-12-04', 1000, 128)->>'state','unavailable','production disabled by default');

insert into private.openai_limits values ('production', true, 200000, null, 0, 200000, 2, 2);
select is(public.openai_reserve('production','00000000-0000-4000-8000-000000000001',
  '00000000-0000-4000-8000-000000000011', repeat('a',64), 'gpt-6-luna','2026-12-04',1000,128)
  ->>'reserved_nanos','189000','maximum includes cache write rate and output limit');
select is(public.openai_reserve('production','00000000-0000-4000-8000-000000000001',
  '00000000-0000-4000-8000-000000000011', repeat('a',64), 'gpt-6-luna','2026-12-04',1000,128)
  ->>'state','duplicate','duplicate request is denied');
select is(public.openai_reserve('production','00000000-0000-4000-8000-000000000002',
  '00000000-0000-4000-8000-000000000012', repeat('b',64), 'gpt-6-luna','2026-12-04',1000,128)
  ->>'state','limit','second account shares the service cap');
select is(public.openai_settle('production','00000000-0000-4000-8000-000000000001',
  '00000000-0000-4000-8000-000000000012', 123,0,0,16,0)->>'state','unavailable','wrong account cannot settle');
select is(public.openai_settle('production','00000000-0000-4000-8000-000000000001',
  '00000000-0000-4000-8000-000000000011', 123,0,0,16,0)->>'cost_nanos','20300','actual integer charge');
select is(public.openai_settle('production','00000000-0000-4000-8000-000000000001',
  '00000000-0000-4000-8000-000000000011', 999,0,0,64,0)->>'cost_nanos','20300','settlement is idempotent');

update private.openai_attempts set created_at=clock_timestamp()-interval '40 days' where scope='production';
select is(public.openai_reserve('production','00000000-0000-4000-8000-000000000003',
  '00000000-0000-4000-8000-000000000011', repeat('c',64), 'gpt-6-luna','2026-12-04',1000,128)
  ->>'state','reserved','statements in a new UTC month use the new month bucket');
select is(public.openai_settle('production','00000000-0000-4000-8000-000000000003',
  '00000000-0000-4000-8000-000000000011', null,null,null,null,null)
  ->>'cost_nanos','189000','unknown usage retains the reservation');
select is(public.openai_reserve('production','00000000-0000-4000-8000-000000000004',
  '00000000-0000-4000-8000-000000000012', repeat('d',64), 'gpt-6-luna','2026-12-04',1000,128)
  ->>'state','uncertain','uncertain cost fails closed across accounts');
select ok(not has_function_privilege('service_role',
  'private.reconcile_openai_attempt(text,uuid,text,integer,integer,integer,integer,integer)', 'execute'),
  'reconciliation is restricted to DB operators');
select is(private.reconcile_openai_attempt('production','00000000-0000-4000-8000-000000000003',repeat('e',64),
  120,0,0,16,0)->>'cost_nanos','20000','verified reconciliation records actual cost');

select is(public.openai_reserve('final01_test',gen_random_uuid(),gen_random_uuid(),repeat('f',64),
  'gpt-5.4-mini-2026-03-17','2026-12-04',1000,128)->>'state','unavailable','historical models cannot reserve');
select ok(exists(select from private.openai_prices where model='gpt-5.4-mini-2026-03-17'),
  'historical rate remains available for prior settlements');
select * from finish();
rollback;
