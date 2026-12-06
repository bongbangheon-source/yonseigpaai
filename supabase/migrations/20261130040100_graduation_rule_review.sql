create table private.graduation_rule_drafts (
  id uuid primary key default gen_random_uuid(),
  draft_key text not null check (draft_key <> ''),
  source_sha256 text not null check (source_sha256 ~ '^[a-f0-9]{64}$'),
  cohort_from integer check (cohort_from between 1900 and 9999),
  cohort_to integer check (cohort_to between cohort_from and 9999),
  route text not null check (route <> ''),
  rules jsonb not null check (jsonb_typeof(rules) = 'array' and rules <> '[]'::jsonb),
  review_reasons jsonb not null check (
    jsonb_typeof(review_reasons) = 'array' and review_reasons <> '[]'::jsonb
  ),
  review_status text not null default 'pending' check (review_status in ('pending', 'rejected')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (draft_key, source_sha256)
);

create index on private.graduation_rule_drafts (review_status, created_at);
alter table private.graduation_rule_drafts enable row level security;
revoke all on private.graduation_rule_drafts from public, anon, authenticated, service_role;
grant select, insert, update, delete on private.graduation_rule_drafts to service_role;
create trigger set_updated_at before update on private.graduation_rule_drafts
  for each row execute function private.set_updated_at();
