begin;
create extension if not exists pgtap with schema extensions;
set local search_path = public, extensions;
select no_plan();

select ok(
  exists (select 1 from pg_extension where extname = 'vector'),
  'pgvector is installed'
);
select is(
  ('[1,0,0]'::extensions.vector(3) <=> '[0,1,0]'::extensions.vector(3)),
  1.0::double precision, 'cosine distance works with a synthetic vector'
);
select is((select count(*) from universities), 2::bigint, 'synthetic seed is applied once');
select is((select lab_code from course_sections), '00', 'section lab code retains leading zeroes');
select ok(
  (select not public and file_size_limit = 10485760 from storage.buckets where id = 'student-imports'),
  'imports bucket is private and size limited'
);
select throws_ok(
  $$update courses set credits = -1 where course_code = 'SYN1001'$$,
  '23514', null, 'negative credit is rejected'
);
select throws_ok(
  $$insert into universities (code, name, country, timezone)
    values ('SYNTHETIC-A', 'Duplicate', 'KR', 'Asia/Seoul')$$,
  '23505', null, 'duplicate university code is rejected'
);
select throws_ok(
  $$update course_sections set campus_id = '30000000-0000-4000-8000-000000000002'$$,
  '23503', null, 'a section cannot use a campus from another university'
);
select throws_ok(
  $$update course_sections set term_id = '50000000-0000-4000-8000-000000000099'$$,
  '23503', null, 'a section cannot use a missing term'
);

insert into auth.users (id, aud, role, email)
values
  ('a0000000-0000-4000-8000-000000000001', 'authenticated', 'authenticated', 'sql-a@example.invalid'),
  ('a0000000-0000-4000-8000-000000000002', 'authenticated', 'authenticated', 'sql-b@example.invalid');

insert into student_profiles (id, user_id, university_id, admission_year)
values
  ('b0000000-0000-4000-8000-000000000001', 'a0000000-0000-4000-8000-000000000001',
   '20000000-0000-4000-8000-000000000001', 2026),
  ('b0000000-0000-4000-8000-000000000002', 'a0000000-0000-4000-8000-000000000002',
   '20000000-0000-4000-8000-000000000001', 2026);
insert into student_imports (id, profile_id, user_id, file_hash, file_type, parser_version)
values ('c0000000-0000-4000-8000-000000000002', 'b0000000-0000-4000-8000-000000000002',
        'a0000000-0000-4000-8000-000000000002', repeat('b', 64), 'text/csv', 'synthetic');

set local role authenticated;
set local request.jwt.claim.sub = 'a0000000-0000-4000-8000-000000000001';
select is((select count(*) from student_profiles), 1::bigint, 'A can see only their own profile');
select is((select count(*) from student_imports), 0::bigint, 'A cannot read B imports');
with changed as (
  update student_profiles set progression_year = 2
  where id = 'b0000000-0000-4000-8000-000000000002'
  returning id
)
select is((select count(*) from changed), 0::bigint, 'A cannot update B profile');
select throws_ok(
  $$update student_profiles set user_id = 'a0000000-0000-4000-8000-000000000002'$$,
  '42501', null, 'A cannot transfer their profile to B'
);
select throws_ok(
  $$insert into student_imports (profile_id, user_id, file_hash, file_type, parser_version)
    values ('b0000000-0000-4000-8000-000000000002', 'a0000000-0000-4000-8000-000000000001',
            repeat('a',64), 'text/csv', 'synthetic')$$,
  '23503', null, 'A cannot attach their import to B profile'
);
select throws_ok(
  $$insert into student_records
    (profile_id, user_id, university_id, import_id, course_name_snapshot, status)
    values ('b0000000-0000-4000-8000-000000000001', 'a0000000-0000-4000-8000-000000000001',
            '20000000-0000-4000-8000-000000000001', 'c0000000-0000-4000-8000-000000000002',
            'Synthetic record', 'completed')$$,
  '23503', null, 'A cannot attach their record to B import'
);
select throws_ok(
  $$select * from private.data_sources$$, '42501', null, 'client cannot access private provenance'
);
select throws_ok(
  $$select source_id from courses$$, '42501', null, 'client cannot access internal provenance ID'
);
select throws_ok(
  $$update universities set name = 'Denied'$$,
  '42501', null, 'authenticated user cannot write common catalog'
);
select throws_ok(
  $$delete from credit_audits$$, '42501', null, 'client cannot alter server-generated audits'
);
reset role;

set local role anon;
select is((select count(course_code) from courses), 1::bigint, 'anonymous catalog hides pending courses');
select throws_ok(
  $$select * from student_profiles$$, '42501', null, 'anonymous cannot read student profiles'
);
select throws_ok(
  $$update universities set name = 'Denied'$$, '42501', null, 'anonymous cannot write common catalog'
);
reset role;

set local role service_role;
select lives_ok(
  $$update universities set name = name where code = 'SYNTHETIC-A'$$,
  'server role can update common catalog'
);
select is((select count(*) from private.data_sources
  where id = '10000000-0000-4000-8000-000000000001'), 1::bigint, 'server role can read seeded provenance');
reset role;

select * from finish();
rollback;
