create extension if not exists vector with schema extensions;
create schema private;
revoke all on schema private from public, anon, authenticated;
grant usage on schema private to service_role;

create function private.set_updated_at() returns trigger
language plpgsql set search_path = '' as $$
begin
  new.updated_at := statement_timestamp();
  return new;
end;
$$;
revoke execute on function private.set_updated_at() from public, anon, authenticated;

create table private.data_sources (
  id uuid primary key default gen_random_uuid(),
  source_type text not null check (source_type in
    ('official', 'portal_snapshot', 'student_review', 'community_claim', 'inferred', 'synthetic')),
  title text not null,
  uri_or_local_ref text not null,
  checksum text check (checksum ~ '^[a-f0-9]{64}$'),
  version text,
  published_on date,
  effective_from date,
  effective_to date check (effective_to >= effective_from),
  permission_scope jsonb not null default '{}',
  evidence_status text not null default 'pending'
    check (evidence_status in ('pending', 'verified', 'conflict', 'rejected', 'stale')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table private.collection_permissions (
  id uuid primary key default gen_random_uuid(),
  provider text not null,
  allowed_scopes jsonb not null default '{}',
  status text not null default 'pending' check (status in ('pending', 'approved', 'revoked', 'expired')),
  approved_at timestamptz,
  expires_at timestamptz check (expires_at > approved_at),
  evidence_ref text,
  reviewer uuid references auth.users(id) on delete set null,
  check (status <> 'approved' or (approved_at is not null and evidence_ref is not null)),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table private.collection_logs (
  id uuid primary key default gen_random_uuid(),
  provider text not null,
  module text not null,
  started_at timestamptz not null default now(),
  ended_at timestamptz check (ended_at >= started_at),
  status text not null check (status in ('running', 'succeeded', 'failed', 'blocked', 'cancelled')),
  requested_count integer not null default 0 check (requested_count >= 0),
  saved_count integer not null default 0 check (saved_count >= 0),
  error_code text,
  sanitized_detail text,
  permission_id uuid references private.collection_permissions(id),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index on private.collection_logs (permission_id);

create table private.import_batches (
  id uuid primary key default gen_random_uuid(),
  source_id uuid not null references private.data_sources(id),
  importer_version text not null,
  row_counts jsonb not null default '{}',
  checksum text not null check (checksum ~ '^[a-f0-9]{64}$'),
  report_ref text,
  status text not null check (status in ('pending', 'succeeded', 'failed', 'needs_review')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (source_id, checksum, importer_version)
);

create table private.validation_issues (
  id uuid primary key default gen_random_uuid(),
  source_id uuid references private.data_sources(id),
  entity_type text not null,
  entity_id uuid,
  issue_code text not null,
  severity text not null check (severity in ('low', 'medium', 'high')),
  status text not null default 'pending' check (status in ('pending', 'resolved', 'rejected')),
  safe_detail text,
  resolved_by uuid references auth.users(id) on delete set null,
  resolved_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index on private.validation_issues (source_id, status);

do $$
declare table_name text;
begin
  foreach table_name in array array[
    'data_sources', 'collection_permissions', 'collection_logs', 'import_batches', 'validation_issues'
  ] loop
    execute format('alter table private.%I enable row level security', table_name);
    execute format('revoke all on private.%I from public, anon, authenticated, service_role', table_name);
    execute format('grant select, insert, update, delete on private.%I to service_role', table_name);
    execute format('create trigger set_updated_at before update on private.%I
        for each row execute function private.set_updated_at()', table_name);
  end loop;
end;
$$;

create table public.universities (
  id uuid primary key default gen_random_uuid(),
  code text not null unique,
  name text not null,
  country text not null,
  timezone text not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table public.campuses (
  id uuid primary key default gen_random_uuid(),
  university_id uuid not null references public.universities(id),
  code text not null,
  name text not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (university_id, code),
  unique (university_id, id)
);

create table public.departments (
  id uuid primary key default gen_random_uuid(),
  university_id uuid not null references public.universities(id),
  code text not null,
  name text not null,
  parent_id uuid,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (university_id, code),
  unique (university_id, id),
  foreign key (university_id, parent_id) references public.departments(university_id, id),
  check (id <> parent_id)
);
create index on public.departments (university_id, parent_id);

create table public.terms (
  id uuid primary key default gen_random_uuid(),
  university_id uuid not null references public.universities(id),
  year integer not null check (year between 1900 and 9999),
  semester_code text not null check (btrim(semester_code) <> ''),
  ordinal integer,
  starts_on date,
  ends_on date check (ends_on >= starts_on),
  status text not null check (status in ('planned', 'published', 'closed')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (university_id, year, semester_code),
  unique (university_id, id)
);

do $$
declare table_name text;
begin
  foreach table_name in array array['universities', 'campuses', 'departments', 'terms'] loop
    execute format('alter table public.%I enable row level security', table_name);
    execute format('revoke all on public.%I from public, anon, authenticated, service_role', table_name);
    execute format('grant select on public.%I to anon, authenticated', table_name);
    execute format('grant select, insert, update, delete on public.%I to service_role', table_name);
    execute format('create policy catalog_read on public.%I
        for select to anon, authenticated using (true)', table_name);
    execute format('create trigger set_updated_at before update on public.%I
        for each row execute function private.set_updated_at()', table_name);
  end loop;
end;
$$;
