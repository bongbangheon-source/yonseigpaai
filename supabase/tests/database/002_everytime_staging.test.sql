begin;
create extension if not exists pgtap with schema extensions;
set local search_path = public, extensions;
select plan(12);

select ok(not has_table_privilege('anon', 'private.everytime_review_observations', 'SELECT'), 'anon cannot read reviews');
select ok(not has_table_privilege('authenticated', 'private.timetable_demand', 'SELECT'), 'user cannot read demand staging');
select ok(not has_table_privilege('authenticated', 'private.everytime_community_claims', 'SELECT'), 'user cannot read claims');
select ok(not has_function_privilege('authenticated', 'private.import_everytime_fixture(jsonb)', 'EXECUTE'), 'user cannot import');
select ok(has_function_privilege('service_role', 'private.import_everytime_fixture(jsonb)', 'EXECUTE'), 'service can import');

set local role service_role;
select is(private.import_everytime_fixture(jsonb_build_array(
  jsonb_build_object('kind', 'lecture_review', 'resource_key', repeat('f', 64), 'parser_version', 'pg-tap',
    'observed_at', '2026-11-30T03:00:00Z', 'content_hash', repeat('a', 64), 'payload', '{"state":"active"}'::jsonb),
  jsonb_build_object('kind', 'lecture_review', 'resource_key', repeat('f', 64), 'parser_version', 'pg-tap',
    'observed_at', '2026-12-01T03:00:00Z', 'content_hash', repeat('b', 64), 'payload', '{"state":"deleted"}'::jsonb),
  jsonb_build_object('kind', 'timetable_demand', 'parser_version', 'pg-tap', 'observed_at', '2026-11-30T03:00:00Z',
    'payload', '{"term":"2026-2","campus":"sinchon","course_code":"TST1001","section":"001","lab":"00","stage":"adjustment","registered":0}'::jsonb),
  jsonb_build_object('kind', 'community_claim', 'resource_key', repeat('f', 64), 'parser_version', 'pg-tap',
    'observed_at', '2026-11-30T03:00:00Z', 'content_hash', repeat('a', 64),
    'payload', '{"statement_kind":"question","evidence_status":"pending","magnitude":null}'::jsonb)
)), 4, 'insert a synthetic batch and a later deletion revision');
select is(private.import_everytime_fixture(jsonb_build_array(
  jsonb_build_object('kind', 'lecture_review', 'resource_key', repeat('f', 64), 'parser_version', 'pg-tap',
    'observed_at', '2026-11-30T03:00:00Z', 'content_hash', repeat('a', 64), 'payload', '{"state":"active"}'::jsonb)
)), 0, 'repeat import is idempotent');
select is((select payload->>'state' from private.everytime_latest_review_revision
   where resource_key = repeat('f', 64) and parser_version = 'pg-tap'), 'deleted', 'latest revision is deleted');
select is((select registered from private.timetable_demand where course_code = 'TST1001'
  and parser_version = 'pg-tap' and section = '001' and lab = '00' and stage = 'adjustment'), 0,
  'preserves explicit zero and leading zero identity');
select is((select validation_status from private.everytime_community_claims
  where resource_key = repeat('f', 64) and parser_version = 'pg-tap'), 'pending', 'claims enter private review');
select throws_ok($statement$
  select private.import_everytime_fixture(jsonb_build_array(
    jsonb_build_object('kind', 'lecture_review', 'resource_key', repeat('f', 64), 'parser_version', 'pg-tap',
      'observed_at', '2026-11-30T03:00:00Z', 'content_hash', repeat('c', 64), 'payload', '{"state":"active"}'::jsonb)
  ))
$statement$, '23505', null, 'conflicting observations at the same instant fail');
select throws_ok($statement$
  select private.import_everytime_fixture(jsonb_build_array(
    jsonb_build_object('kind', 'community_claim', 'resource_key', repeat('b', 64), 'parser_version', 'pg-tap',
      'observed_at', '2026-11-30T03:00:00Z', 'content_hash', repeat('a', 64),
      'payload', '{"statement_kind":"claim","evidence_status":"pending","body":"synthetic"}'::jsonb)
  ))
$statement$, '23514', null, 'raw body payload is disallowed');
reset role;
select * from finish();
rollback;
