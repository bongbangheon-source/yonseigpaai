create table private.everytime_community_claims (
  source_id uuid not null default 'e7420a47-69a3-43a9-ac86-0d81f67b5847'
    references private.data_sources (id) check (source_id = 'e7420a47-69a3-43a9-ac86-0d81f67b5847'),
  resource_key text not null check (resource_key ~ '^[a-f0-9]{64}$'),
  observed_at timestamptz not null,
  ingested_at timestamptz not null default now(),
  parser_version text not null check (parser_version <> ''),
  content_hash text not null check (content_hash ~ '^[a-f0-9]{64}$'),
  validation_status text not null default 'pending' check (validation_status in ('pending','conflict','rejected')),
  payload jsonb not null check (
    jsonb_typeof(payload) = 'object'
    and not (payload ?| array['text','body','author','url','posted_at'])
    and payload->>'statement_kind' in ('claim','question','official_candidate','ambiguous')
    and payload->>'evidence_status' = 'pending'
  ),
  primary key (source_id, resource_key, observed_at, parser_version)
);
alter table private.everytime_community_claims enable row level security;
revoke all on private.everytime_community_claims from public, anon, authenticated, service_role;
grant select, insert on private.everytime_community_claims to service_role;

create function private.import_everytime_fixture(batch jsonb)
returns integer language plpgsql security invoker set search_path = '' as $$
declare
  row_data jsonb;
  item jsonb;
  item_kind text;
  stamp timestamptz;
  version text;
  resource text;
  stored_hash text;
  new_count integer;
  inserted integer := 0;
  demand private.timetable_demand;
begin
  if jsonb_typeof(batch) is distinct from 'array' then raise sqlstate '22023'; end if;
  if jsonb_array_length(batch) > 5000 then raise sqlstate '22023'; end if;
  for row_data in select value from jsonb_array_elements(batch) loop
    item := row_data->'payload';
    item_kind := row_data->>'kind';
    stamp := (row_data->>'observed_at')::timestamptz;
    version := row_data->>'parser_version';
    resource := row_data->>'resource_key';
    if item_kind in ('review_summary', 'lecture_review') then
      insert into private.everytime_review_observations
        (kind, resource_key, observed_at, parser_version, content_hash, payload)
      values (item_kind, resource, stamp, version, row_data->>'content_hash', item)
      on conflict do nothing;
      get diagnostics new_count = row_count;
      select content_hash into strict stored_hash from private.everytime_review_observations
        where kind = item_kind and resource_key = resource and observed_at = stamp and parser_version = version;
      if stored_hash is distinct from row_data->>'content_hash' then raise sqlstate '23505'; end if;
    elsif item_kind = 'timetable_demand' then
      insert into private.timetable_demand
        (term, campus, course_code, section, lab, observed_at, parser_version, stage, registered)
      values (item->>'term', coalesce(item->>'campus', 'unresolved'), item->>'course_code', item->>'section',
              item->>'lab', stamp, version, item->>'stage', (item->>'registered')::integer)
      on conflict do nothing;
      get diagnostics new_count = row_count;
      select * into strict demand from private.timetable_demand
        where term = item->>'term' and campus = coalesce(item->>'campus', 'unresolved')
          and course_code = item->>'course_code' and section = item->>'section' and lab = item->>'lab'
          and observed_at = stamp;
      if (demand.stage, demand.registered, demand.parser_version)
          is distinct from (item->>'stage', (item->>'registered')::integer, version) then
        raise sqlstate '23505';
      end if;
    elsif item_kind = 'community_claim' then
      insert into private.everytime_community_claims (resource_key, observed_at, parser_version, content_hash, payload)
      values (resource, stamp, version, row_data->>'content_hash', item)
      on conflict do nothing;
      get diagnostics new_count = row_count;
      select content_hash into strict stored_hash from private.everytime_community_claims
        where resource_key = resource and observed_at = stamp and parser_version = version;
      if stored_hash is distinct from row_data->>'content_hash' then raise sqlstate '23505'; end if;
    else
      raise sqlstate '22023';
    end if;
    inserted := inserted + new_count;
  end loop;
  return inserted;
end;
$$;
revoke all on function private.import_everytime_fixture(jsonb) from public, anon, authenticated, service_role;
grant execute on function private.import_everytime_fixture(jsonb) to service_role;
