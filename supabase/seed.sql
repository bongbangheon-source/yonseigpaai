-- Phase 03 local fixture. All records are synthetic.
insert into private.data_sources (id, source_type, title, uri_or_local_ref, evidence_status)
values ('10000000-0000-4000-8000-000000000001', 'synthetic', 'Synthetic fixture',
        'synthetic:phase03', 'verified')
on conflict (id) do nothing;

insert into public.universities (id, code, name, country, timezone)
values
  ('20000000-0000-4000-8000-000000000001', 'SYNTHETIC-A', 'Synthetic University A', 'KR', 'Asia/Seoul'),
  ('20000000-0000-4000-8000-000000000002', 'SYNTHETIC-B', 'Synthetic University B', 'KR', 'Asia/Seoul')
on conflict (id) do nothing;

insert into public.campuses (id, university_id, code, name)
values
  ('30000000-0000-4000-8000-000000000001', '20000000-0000-4000-8000-000000000001',
   'MAIN', 'Synthetic Main'),
  ('30000000-0000-4000-8000-000000000002', '20000000-0000-4000-8000-000000000002',
   'MAIN', 'Synthetic Other')
on conflict (id) do nothing;

insert into public.departments (id, university_id, code, name)
values ('40000000-0000-4000-8000-000000000001', '20000000-0000-4000-8000-000000000001',
        'SYN', 'Synthetic Department')
on conflict (id) do nothing;

insert into public.terms (id, university_id, year, semester_code, status)
values ('50000000-0000-4000-8000-000000000001', '20000000-0000-4000-8000-000000000001',
        2026, '2', 'published')
on conflict (id) do nothing;

insert into public.courses (
  id, university_id, catalog_namespace, course_code, name_ko, credits, department_id,
  source_id, observed_at, validation_status
) values
  ('60000000-0000-4000-8000-000000000001', '20000000-0000-4000-8000-000000000001',
   'SYN', 'SYN1001', 'Synthetic Course', 3, '40000000-0000-4000-8000-000000000001',
   '10000000-0000-4000-8000-000000000001', '2026-01-01 00:00:00+00', 'verified'),
  ('60000000-0000-4000-8000-000000000002', '20000000-0000-4000-8000-000000000001',
   'SYN', 'SYN1002', 'Synthetic Pending Course', 1, '40000000-0000-4000-8000-000000000001',
   '10000000-0000-4000-8000-000000000001', '2026-01-01 00:00:00+00', 'pending')
on conflict (id) do nothing;

insert into public.course_sections (
  id, university_id, course_id, term_id, campus_id, offering_department_id,
  section_code, lab_code, credits, status, source_id, observed_at, validation_status
) values (
  '70000000-0000-4000-8000-000000000001', '20000000-0000-4000-8000-000000000001',
  '60000000-0000-4000-8000-000000000001', '50000000-0000-4000-8000-000000000001',
  '30000000-0000-4000-8000-000000000001', '40000000-0000-4000-8000-000000000001',
  '01', '00', 3, 'open', '10000000-0000-4000-8000-000000000001',
  '2026-01-01 00:00:00+00', 'verified'
)
on conflict (id) do nothing;

insert into public.graduation_rules (
  id, university_id, department_id, cohort_from, admission_type, major_role, major_type,
  version, status, source_id
) values (
  '80000000-0000-4000-8000-000000000001', '20000000-0000-4000-8000-000000000001',
  '40000000-0000-4000-8000-000000000001', 2026, 'regular', 'primary', 'single',
  'synthetic-v1', 'pending', '10000000-0000-4000-8000-000000000001'
)
on conflict (id) do nothing;
