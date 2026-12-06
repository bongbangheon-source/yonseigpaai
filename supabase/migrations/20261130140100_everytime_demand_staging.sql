create table private.timetable_demand (
  source_id uuid not null default 'e7420a47-69a3-43a9-ac86-0d81f67b5847'
    references private.data_sources (id) check (source_id = 'e7420a47-69a3-43a9-ac86-0d81f67b5847'),
  term text not null check (term ~ '^(19|20)[0-9]{2}-[1-4]$'),
  campus text not null check (campus in ('sinchon', 'international', 'unresolved')),
  course_code text not null check (course_code ~ '^[A-Z]{3}[0-9]{4}$'),
  section text not null check (section ~ '^[0-9]{1,4}$'),
  lab text not null check (lab ~ '^[0-9]{1,4}$'),
  stage text not null check (stage in ('pre_registration','registration','adjustment','post_registration','unknown')),
  registered integer check (registered between 0 and 100000),
  observed_at timestamptz not null,
  ingested_at timestamptz not null default now(),
  parser_version text not null check (parser_version <> ''),
  validation_status text not null default 'pending' check (validation_status in ('pending','conflict','rejected')),
  primary key (source_id, term, campus, course_code, section, lab, observed_at)
);
alter table private.timetable_demand enable row level security;
revoke all on private.timetable_demand from public, anon, authenticated, service_role;
grant select, insert on private.timetable_demand to service_role;
