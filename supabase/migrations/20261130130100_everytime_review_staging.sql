insert into private.data_sources (id, source_type, title, uri_or_local_ref, evidence_status)
values ('e7420a47-69a3-43a9-ac86-0d81f67b5847', 'synthetic', 'Everytime synthetic fixtures',
        'synthetic:everytime-fixtures', 'pending')
on conflict (id) do nothing;

create table private.everytime_review_observations (
  source_id uuid not null default 'e7420a47-69a3-43a9-ac86-0d81f67b5847'
    references private.data_sources (id) check (source_id = 'e7420a47-69a3-43a9-ac86-0d81f67b5847'),
  kind text not null check (kind in ('review_summary', 'lecture_review')),
  resource_key text not null check (resource_key ~ '^[a-f0-9]{64}$'),
  observed_at timestamptz not null,
  ingested_at timestamptz not null default now(),
  parser_version text not null check (parser_version <> ''),
  content_hash text not null check (content_hash ~ '^[a-f0-9]{64}$'),
  payload jsonb not null check (jsonb_typeof(payload) = 'object' and not (payload ?| array['text','body','author'])),
  primary key (source_id, kind, resource_key, observed_at, parser_version)
);
alter table private.everytime_review_observations enable row level security;
revoke all on private.everytime_review_observations from public, anon, authenticated, service_role;
grant select, insert on private.everytime_review_observations to service_role;

create view private.everytime_latest_review_revision with (security_invoker = true) as
  select distinct on (source_id, resource_key, parser_version) *
    from private.everytime_review_observations where kind = 'lecture_review'
    order by source_id, resource_key, parser_version, observed_at desc;
revoke all on private.everytime_latest_review_revision from public, anon, authenticated, service_role;
grant select on private.everytime_latest_review_revision to service_role;
