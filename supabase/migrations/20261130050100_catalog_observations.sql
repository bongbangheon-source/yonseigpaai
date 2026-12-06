create table private.catalog_observations (
  source_sha256 text not null check (source_sha256 ~ '^[a-f0-9]{64}$'),
  section_key text not null,
  locator jsonb not null check (jsonb_typeof(locator) = 'object'),
  raw jsonb not null check (jsonb_typeof(raw) = 'object'),
  normalized jsonb not null check (jsonb_typeof(normalized) = 'object'),
  created_at timestamptz not null default now(),
  primary key (source_sha256, section_key)
);
create table private.catalog_parse_issues (
  source_sha256 text not null check (source_sha256 ~ '^[a-f0-9]{64}$'),
  source_row integer not null check (source_row > 0),
  issue_code text not null,
  created_at timestamptz not null default now(),
  primary key (source_sha256, source_row, issue_code)
);
alter table private.catalog_observations enable row level security;
alter table private.catalog_parse_issues enable row level security;
revoke all on private.catalog_observations, private.catalog_parse_issues
  from public, anon, authenticated, service_role;
grant select, insert on private.catalog_observations, private.catalog_parse_issues to service_role;

create view private.catalog_open_observations with (security_invoker = true) as
select * from private.catalog_observations where normalized ->> 'status' = 'open';
revoke all on private.catalog_open_observations from public, anon, authenticated;
grant select on private.catalog_open_observations to service_role;
