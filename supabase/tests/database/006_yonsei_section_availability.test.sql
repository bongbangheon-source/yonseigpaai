begin;
create extension if not exists pgtap with schema extensions;
set local search_path = public, extensions;
select plan(13);

select ok(not has_table_privilege('anon', 'private.yonsei_open_catalogue_sections', 'SELECT')
    and not has_table_privilege('authenticated', 'private.latest_yonsei_catalogue_sections', 'SELECT'),
    'official availability and observation details retain private access');
select ok(has_table_privilege('service_role', 'private.portal_collection_snapshots', 'INSERT')
    and not has_table_privilege('service_role', 'private.portal_collection_snapshots', 'DELETE'),
    'collector retains append-only access');

set local role service_role;

create function pg_temp.observe(section_key text, course_status text, captured_at text, content text)
returns integer language sql as $$
  with added as (
    insert into private.portal_collection_snapshots (resource_key, content_sha256, payload)
    values ('live:yonsei:' || section_key, repeat(content, 64),
      jsonb_build_object('source', 'yonsei_public_catalogue', 'observed_at', captured_at,
        'source_sha256', repeat('d', 64),
        'normalized', jsonb_build_object('status', course_status, 'instructors', 'Synthetic Instructor')))
    on conflict (resource_key, content_sha256, source_observation_key) do nothing
    returning 1
  )
  select count(*)::int from added;
$$;

insert into private.catalog_observations (source_sha256, section_key, locator, raw, normalized)
values (repeat('a', 64), '2026-2|sinchon|SYN7001-01-00', '{}', '{}', '{"status":"open"}');
select is(pg_temp.observe('2026-2|sinchon|SYN7001-01-00', 'open', '2026-10-01T00:00:00Z', 'a'), 1,
  'first official observation inserts');
select is(pg_temp.observe('2026-2|sinchon|SYN7001-01-00', 'cancelled', '2026-10-03T00:00:00Z', 'b'), 1,
  'cancellation appends a new observation');
do $$
begin
  perform pg_temp.observe('2026-2|sinchon|SYN7001-02-00', 'open', '2026-10-03T00:00:00Z', 'a');
  perform pg_temp.observe('2026-2|sinchon|SYN7001-01-01', 'open', '2026-10-03T00:00:00Z', 'a');
  perform pg_temp.observe('2026-2|international|SYN7001-01-00', 'open', '2026-10-03T00:00:00Z', 'a');
  perform pg_temp.observe('2026-1|sinchon|SYN7001-01-00', 'open', '2026-10-03T00:00:00Z', 'a');
end;
$$;
select is((select payload#>>'{normalized,status}' from private.latest_yonsei_catalogue_sections
  where resource_key = 'live:yonsei:2026-2|sinchon|SYN7001-01-00'), 'cancelled',
  'admin can read the latest cancellation');
select is((select count(*) from private.catalog_open_observations where section_key like '%SYN7001%'), 0::bigint,
  'older open file cannot override official cancellation');
select is((select count(*) from private.catalog_observations where section_key like '%SYN7001%'), 1::bigint,
  'older file observation is preserved');
select results_eq($$select resource_key from private.yonsei_open_catalogue_sections
  where resource_key like '%SYN7001%' order by resource_key$$, $$ values
  ('live:yonsei:2026-1|sinchon|SYN7001-01-00'), ('live:yonsei:2026-2|international|SYN7001-01-00'),
  ('live:yonsei:2026-2|sinchon|SYN7001-01-01'), ('live:yonsei:2026-2|sinchon|SYN7001-02-00') $$,
  'same course on a different section, lab, campus or term stays eligible');

select is(pg_temp.observe('2026-2|sinchon|SYN7001-01-00', 'open', '2026-10-05T00:00:00Z', 'a'), 1,
  'reopening with identical original content appends');
select is(pg_temp.observe('2026-2|sinchon|SYN7001-01-00', 'open', '2026-10-05T00:00:00Z', 'a'), 0,
  'exact capture replay is idempotent');
select is(pg_temp.observe('2026-2|sinchon|SYN7001-01-00', 'cancelled', '2026-10-04T00:00:00Z', 'b'), 1,
  'late arrival of older official capture appends to history');
select results_eq($$select source_observed_at, payload->>'source_sha256', payload#>>'{normalized,instructors}'
  from private.yonsei_open_catalogue_sections where resource_key = 'live:yonsei:2026-2|sinchon|SYN7001-01-00'$$,
  $$select '2026-10-05T00:00:00Z'::timestamptz, repeat('d',64), 'Synthetic Instructor'::text$$,
  'latest official timestamp wins and reopening retains provenance');
select is((select count(*) from private.portal_collection_snapshots
  where resource_key = 'live:yonsei:2026-2|sinchon|SYN7001-01-00'), 4::bigint,
  'open, cancelled and reopened versions remain in history');

reset role;
select * from finish();
rollback;
