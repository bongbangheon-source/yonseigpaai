create table private.mileage_fixture_snapshots (
  term text not null check (term ~ '^(19|20)[0-9]{2}-[1-4]$'),
  section_key text not null check (section_key ~ '^[A-Z]{3}[0-9]{4}-[0-9]{1,4}-[0-9]{1,4}$'),
  stage text not null check (stage in ('registration','adjustment','waitlist','unknown')),
  quota_kind text not null check (quota_kind in ('all','department','year')),
  quota_key text not null check (length(quota_key) <= 40 and ((quota_key = '') = (quota_kind = 'all'))),
  observed_at timestamptz not null,
  source_id uuid not null references private.data_sources(id),
  evidence jsonb not null check (jsonb_typeof(evidence) = 'object'
    and not (evidence ?| array['applicant','name','student_number','priority','applicant_rows'])
    and evidence @> '{"source_mode":"synthetic"}'::jsonb),
  primary key (term, section_key, stage, quota_kind, quota_key, observed_at, source_id)
);
alter table private.mileage_fixture_snapshots enable row level security;
revoke all on private.mileage_fixture_snapshots from public, anon, authenticated, service_role;
grant select, insert on private.mileage_fixture_snapshots to service_role;
