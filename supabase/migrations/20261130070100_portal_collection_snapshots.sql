create table private.portal_collection_snapshots (
  resource_key text not null check (resource_key <> ''),
  content_sha256 text not null check (content_sha256 ~ '^[a-f0-9]{64}$'),
  payload jsonb not null check (jsonb_typeof(payload) = 'object'),
  observed_at timestamptz not null default now(),
  primary key (resource_key, content_sha256)
);
alter table private.portal_collection_snapshots enable row level security;
revoke all on private.portal_collection_snapshots from public, anon, authenticated, service_role;
grant select, insert on private.portal_collection_snapshots to service_role;
