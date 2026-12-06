create table public.student_profiles (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  university_id uuid not null references public.universities(id),
  admission_year integer not null check (admission_year between 1900 and 9999),
  progression_year integer check (progression_year > 0),
  admission_type text,
  primary_department_id uuid,
  major_type text,
  target_graduation_term_id uuid,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (user_id, university_id),
  unique (id, user_id),
  unique (id, user_id, university_id),
  foreign key (university_id, primary_department_id) references public.departments(university_id, id),
  foreign key (university_id, target_graduation_term_id) references public.terms(university_id, id)
);
create index on public.student_profiles (university_id, primary_department_id);
create index on public.student_profiles (university_id, target_graduation_term_id);

create table public.student_majors (
  id uuid primary key default gen_random_uuid(),
  profile_id uuid not null,
  user_id uuid not null,
  university_id uuid not null,
  department_id uuid not null,
  major_role text not null,
  status text not null,
  admitted_on date,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  foreign key (profile_id, user_id, university_id)
    references public.student_profiles(id, user_id, university_id) on delete cascade,
  foreign key (university_id, department_id) references public.departments(university_id, id),
  unique (profile_id, department_id, major_role)
);
create index on public.student_majors (university_id, department_id);

create table public.student_imports (
  id uuid primary key default gen_random_uuid(),
  profile_id uuid not null,
  user_id uuid not null,
  storage_object_key text,
  file_hash text not null check (file_hash ~ '^[a-f0-9]{64}$'),
  file_type text not null,
  parser_version text not null,
  status text not null default 'pending'
    check (status in ('pending', 'parsed', 'needs_review', 'confirmed', 'failed')),
  confirmed_at timestamptz,
  delete_after timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  foreign key (profile_id, user_id) references public.student_profiles(id, user_id) on delete cascade,
  unique (id, profile_id, user_id),
  unique (profile_id, file_hash, parser_version),
  check (storage_object_key is null or
    (split_part(storage_object_key, '/', 1) = user_id::text
     and length(split_part(storage_object_key, '/', 2)) > 0))
);

create table public.student_records (
  id uuid primary key default gen_random_uuid(),
  profile_id uuid not null,
  user_id uuid not null,
  university_id uuid not null,
  import_id uuid,
  course_id uuid,
  source_course_code text,
  term_id uuid,
  section_code text,
  course_name_snapshot text not null,
  credits numeric(6,2) check (credits >= 0),
  grade_raw text,
  grade_points numeric(8,4) check (grade_points >= 0),
  category_raw text,
  status text not null check (status in
    ('registered', 'in_progress', 'completed', 'failed', 'not_passed', 'withdrawn',
     'recognized', 'replaced', 'retake_excluded', 'unknown')),
  retake_group_id uuid,
  attempt_no integer check (attempt_no > 0),
  excluded_from_credit boolean not null default false,
  excluded_from_gpa boolean not null default false,
  manual_override boolean not null default false,
  source_locator jsonb not null default '{}',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  foreign key (profile_id, user_id, university_id)
    references public.student_profiles(id, user_id, university_id) on delete cascade,
  foreign key (import_id, profile_id, user_id)
    references public.student_imports(id, profile_id, user_id) on delete cascade,
  foreign key (university_id, course_id) references public.courses(university_id, id),
  foreign key (university_id, term_id) references public.terms(university_id, id)
);
create index on public.student_records (profile_id, user_id, university_id);
create index on public.student_records (import_id, profile_id, user_id);
create index on public.student_records (university_id, course_id);
create index on public.student_records (university_id, term_id);

create table public.student_certifications (
  id uuid primary key default gen_random_uuid(),
  profile_id uuid not null,
  user_id uuid not null,
  certificate_type text not null,
  value jsonb,
  state text not null check (state in ('verified', 'unverified', 'not_met', 'unknown')),
  verified_at timestamptz,
  source_ref jsonb not null default '{}',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  foreign key (profile_id, user_id) references public.student_profiles(id, user_id) on delete cascade,
  unique (profile_id, certificate_type)
);

create table public.credit_audits (
  id uuid primary key default gen_random_uuid(),
  profile_id uuid not null,
  user_id uuid not null,
  university_id uuid not null,
  import_id uuid,
  rule_id uuid,
  snapshot_hash text not null check (snapshot_hash ~ '^[a-f0-9]{64}$'),
  completed_credits numeric(6,2) check (completed_credits >= 0),
  planned_credits numeric(6,2) check (planned_credits >= 0),
  portal_snapshot jsonb,
  engine_result jsonb,
  differences jsonb,
  status text not null check (status in ('pending', 'verified', 'conflict', 'stale')),
  algorithm_version text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  foreign key (profile_id, user_id, university_id)
    references public.student_profiles(id, user_id, university_id) on delete cascade,
  foreign key (import_id, profile_id, user_id)
    references public.student_imports(id, profile_id, user_id) on delete cascade,
  foreign key (university_id, rule_id) references public.graduation_rules(university_id, id)
);
create index on public.credit_audits (profile_id, user_id, university_id);
create index on public.credit_audits (import_id, profile_id, user_id);
create index on public.credit_audits (university_id, rule_id);

do $$
declare table_name text;
begin
  foreach table_name in array array[
    'student_profiles', 'student_majors', 'student_imports', 'student_records',
    'student_certifications', 'credit_audits'
  ] loop
    execute format('alter table public.%I enable row level security', table_name);
    execute format('revoke all on public.%I from public, anon, authenticated, service_role', table_name);
    execute format('grant select, insert, update, delete on public.%I to service_role', table_name);
    execute format('create index on public.%I (user_id, created_at)', table_name);
    execute format('create policy owner_read on public.%I for select to authenticated
        using ((select auth.uid()) = user_id)', table_name);
    if table_name <> 'credit_audits' then
      execute format('grant select, insert, update, delete on public.%I to authenticated', table_name);
      execute format('create policy owner_insert on public.%I for insert to authenticated
          with check ((select auth.uid()) = user_id)', table_name);
      execute format('create policy owner_update on public.%I for update to authenticated
          using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id)', table_name);
      execute format('create policy owner_delete on public.%I for delete to authenticated
          using ((select auth.uid()) = user_id)', table_name);
    else
      grant select on public.credit_audits to authenticated;
    end if;
    execute format('create trigger set_updated_at before update on public.%I
        for each row execute function private.set_updated_at()', table_name);
  end loop;
end;
$$;

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
  'student-imports', 'student-imports', false, 10485760,
  array['application/pdf', 'text/csv',
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'image/png', 'image/jpeg']
);

create policy student_import_objects on storage.objects
  for all to authenticated
  using (
    bucket_id = 'student-imports' and (storage.foldername(name))[1] = (select auth.uid())::text
  )
  with check (
    bucket_id = 'student-imports' and (storage.foldername(name))[1] = (select auth.uid())::text
  );
