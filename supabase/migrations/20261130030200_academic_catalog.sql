create table public.courses (
  id uuid primary key default gen_random_uuid(),
  university_id uuid not null references public.universities(id),
  catalog_namespace text not null,
  course_code text not null,
  name_ko text not null,
  name_en text,
  credits numeric(6,2) check (credits >= 0),
  level integer check (level >= 0),
  description text,
  department_id uuid,
  active_from date,
  active_to date check (active_to >= active_from),
  source_id uuid not null references private.data_sources(id),
  observed_at timestamptz not null,
  ingested_at timestamptz not null default now(),
  validation_status text not null default 'pending'
    check (validation_status in ('pending', 'verified', 'conflict', 'rejected', 'stale')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (university_id, catalog_namespace, course_code),
  unique (university_id, id),
  foreign key (university_id, department_id) references public.departments(university_id, id)
);
create index on public.courses (university_id, course_code);
create index on public.courses (university_id, department_id);
create index on public.courses (source_id);

create table public.course_sections (
  id uuid primary key default gen_random_uuid(),
  university_id uuid not null references public.universities(id),
  course_id uuid not null,
  term_id uuid not null,
  campus_id uuid not null,
  offering_department_id uuid not null,
  section_code text not null check (btrim(section_code) <> ''),
  lab_code text not null check (btrim(lab_code) <> ''),
  credits numeric(6,2) not null check (credits >= 0),
  category text,
  target_years integer[],
  eligibility jsonb not null default '{}',
  language text,
  delivery_mode text,
  grading_type text,
  status text not null check (status in ('open', 'cancelled', 'planned')),
  notes text,
  source_id uuid not null references private.data_sources(id),
  observed_at timestamptz not null,
  ingested_at timestamptz not null default now(),
  validation_status text not null default 'pending'
    check (validation_status in ('pending', 'verified', 'conflict', 'rejected', 'stale')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (course_id, term_id, campus_id, section_code, lab_code),
  foreign key (university_id, course_id) references public.courses(university_id, id),
  foreign key (university_id, term_id) references public.terms(university_id, id),
  foreign key (university_id, campus_id) references public.campuses(university_id, id),
  foreign key (university_id, offering_department_id) references public.departments(university_id, id)
);
create index on public.course_sections (term_id, course_id, status);
create index on public.course_sections (term_id, campus_id);
create index on public.course_sections (campus_id);
create index on public.course_sections (offering_department_id);
create index on public.course_sections (source_id);

create table public.graduation_rules (
  id uuid primary key default gen_random_uuid(),
  university_id uuid not null,
  department_id uuid not null,
  cohort_from integer not null check (cohort_from between 1900 and 9999),
  cohort_to integer check (cohort_to between cohort_from and 9999),
  admission_type text not null,
  major_role text not null,
  major_type text not null,
  version text not null check (btrim(version) <> ''),
  valid_from date,
  valid_to date check (valid_to >= valid_from),
  status text not null default 'pending'
    check (status in ('pending', 'verified', 'conflict', 'rejected', 'stale')),
  source_id uuid not null references private.data_sources(id),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (university_id, department_id, cohort_from, admission_type, major_role, major_type, version),
  unique (university_id, id),
  foreign key (university_id, department_id) references public.departments(university_id, id)
);
create index on public.graduation_rules (university_id, cohort_from, major_type, status);
create index on public.graduation_rules (source_id);

create table public.requirement_groups (
  id uuid primary key default gen_random_uuid(),
  rule_id uuid not null references public.graduation_rules(id) on delete cascade,
  parent_group_id uuid,
  key text not null,
  label text not null,
  operator text not null check (operator in ('AND', 'OR', 'CHOOSE_N', 'MIN', 'CERT')),
  required_credits numeric(6,2) check (required_credits >= 0),
  required_count integer check (required_count >= 0),
  required_flag boolean,
  overlap_policy text not null,
  priority integer,
  applicability jsonb not null default '{}',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (rule_id, key),
  unique (rule_id, id),
  foreign key (rule_id, parent_group_id) references public.requirement_groups(rule_id, id),
  check (id <> parent_group_id)
);
create index on public.requirement_groups (rule_id, parent_group_id);

create table public.requirement_items (
  id uuid primary key default gen_random_uuid(),
  university_id uuid not null,
  rule_id uuid not null,
  group_id uuid not null,
  item_type text not null,
  course_id uuid,
  area_key text,
  min_level integer check (min_level >= 0),
  min_credits numeric(6,2) check (min_credits >= 0),
  count integer check (count >= 0),
  value_bool boolean,
  predicate jsonb not null default '{}',
  source_id uuid not null references private.data_sources(id),
  locator jsonb not null default '{}',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  foreign key (university_id, rule_id) references public.graduation_rules(university_id, id),
  foreign key (rule_id, group_id) references public.requirement_groups(rule_id, id) on delete cascade,
  foreign key (university_id, course_id) references public.courses(university_id, id)
);
create index on public.requirement_items (rule_id, group_id);
create index on public.requirement_items (university_id, course_id);
create index on public.requirement_items (source_id);

do $$
declare table_name text;
begin
  foreach table_name in array array[
    'courses', 'course_sections', 'graduation_rules', 'requirement_groups', 'requirement_items'
  ] loop
    execute format('alter table public.%I enable row level security', table_name);
    execute format('revoke all on public.%I from public, anon, authenticated, service_role', table_name);
    execute format('grant select, insert, update, delete on public.%I to service_role', table_name);
    execute format('create trigger set_updated_at before update on public.%I
        for each row execute function private.set_updated_at()', table_name);
  end loop;
end;
$$;

grant select (
  id, university_id, catalog_namespace, course_code, name_ko, name_en, credits, level,
  description, department_id, active_from, active_to, observed_at, validation_status
) on public.courses to anon, authenticated;
create policy verified_course_read on public.courses for select to anon, authenticated
  using (validation_status = 'verified');

grant select (
  id, university_id, course_id, term_id, campus_id, offering_department_id, section_code,
  lab_code, credits, category, target_years, eligibility, language, delivery_mode,
  grading_type, status, observed_at, validation_status
) on public.course_sections to anon, authenticated;
create policy verified_section_read on public.course_sections for select to anon, authenticated
  using (validation_status = 'verified' and exists (
    select 1 from public.courses c where c.id = course_sections.course_id
      and c.validation_status = 'verified'
  ));

-- Rules and their locators are consumed on the server in this phase.
