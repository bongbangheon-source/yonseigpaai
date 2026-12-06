do $$
declare expected_sections integer;
begin

create temporary table archive_batch on commit drop as
select convert_from(decode('__ARCHIVE_BUNDLE__', 'hex'), 'UTF8')::jsonb as body;

create temporary table archive_syllabus on commit drop as
select s.* from archive_batch b
cross join lateral jsonb_to_recordset(b.body->'syllabi') as s(
  id uuid, ref text, checksum text, section_key text, text_hash text, document jsonb
);

insert into private.data_sources (id, source_type, title, uri_or_local_ref, checksum, permission_scope)
select id, 'portal_snapshot', 'Yonsei ' || ref, ref, checksum,
       '{"origin":"archived_official_export","scope":"local_development_review"}'::jsonb
from (
  select (body->'catalog'->>'id')::uuid as id, body->'catalog'->>'ref' as ref,
         body->'catalog'->>'checksum' as checksum from archive_batch
  union all select id, ref, checksum from archive_syllabus
) sources
on conflict (id) do nothing;

__ARCHIVE_OBSERVATIONS__

insert into public.campuses (university_id, code, name)
select u.id, c.code, c.label
from public.universities u cross join (values ('sinchon', '신촌'), ('international', '국제')) c(code, label)
where u.code = 'YONSEI'
on conflict (university_id, code) do nothing;

insert into public.departments (university_id, code, name)
select id, 'ECON', '경제학부' from public.universities where code = 'YONSEI'
on conflict (university_id, code) do nothing;

create temporary table archive_section on commit drop as
select o.section_key, o.normalized as item, (b.body->'catalog'->>'id')::uuid as source_id,
       u.id as university_id, t.id as term_id, c.id as campus_id, d.id as department_id
from archive_batch b
join private.catalog_observations o on o.source_sha256 = b.body->'catalog'->>'checksum'
join public.universities u on u.code = 'YONSEI'
join public.terms t on t.university_id = u.id and t.year = 2026 and t.semester_code = '2'
join public.campuses c on c.university_id = u.id and c.code = o.normalized->>'campus'
join public.departments d on d.university_id = u.id and d.code = 'ECON';

insert into public.courses (university_id, catalog_namespace, course_code, name_ko, credits, source_id, observed_at)
select distinct university_id, 'YONSEI', item->>'course_code', item->>'name', (item->>'credits')::numeric,
       source_id, now() from archive_section
on conflict (university_id, catalog_namespace, course_code) do nothing;

insert into public.course_sections (
  university_id, course_id, term_id, campus_id, offering_department_id, section_code, lab_code,
  credits, category, eligibility, language, delivery_mode, grading_type, status, source_id, observed_at
)
select a.university_id, c.id, a.term_id, a.campus_id, a.department_id, a.item->>'section_code', a.item->>'lab_code',
       (a.item->>'credits')::numeric, nullif(a.item->>'category', ''),
       jsonb_build_object('uic', a.item->'uic', 'year_policy', a.item->'year_policy'),
       nullif(a.item->>'language', ''), nullif(a.item->>'delivery', ''), nullif(a.item->>'grading', ''),
       a.item->>'status', a.source_id, now()
from archive_section a
join public.courses c on c.university_id = a.university_id and c.catalog_namespace = 'YONSEI'
                    and c.course_code = a.item->>'course_code'
on conflict (course_id, term_id, campus_id, section_code, lab_code) do nothing;

create temporary table archive_link on commit drop as
select a.section_key, s.id as section_id
from archive_section a
join public.courses c on c.university_id = a.university_id and c.catalog_namespace = 'YONSEI'
                    and c.course_code = a.item->>'course_code'
join public.course_sections s on s.course_id = c.id and s.term_id = a.term_id and s.campus_id = a.campus_id
  and s.section_code = a.item->>'section_code' and s.lab_code = a.item->>'lab_code'
  and ((s.source_id = a.source_id and c.name_ko = a.item->>'name'
        and s.credits = (a.item->>'credits')::numeric and s.status = a.item->>'status')
       or exists (select 1 from private.yonsei_section_sources l where l.section_id=s.id
                    and l.resource_key='live:yonsei:' || a.section_key));

  select (body->>'sections')::integer into strict expected_sections from archive_batch;
  if (select count(*) from archive_link) <> expected_sections then
    raise exception 'Archive section links do not match the C01 batch';
  end if;
  perform private.record_yonsei_syllabus(l.section_id, p.id, p.checksum, p.text_hash, now(), p.document)
    from archive_syllabus p join archive_link l using (section_key);
  if (select count(*) from archive_syllabus p join archive_link l using (section_key)
      join public.syllabi s on s.section_id = l.section_id and s.source_id = p.id
        and s.source_sha256 = p.checksum and s.text_hash = p.text_hash) <> (select count(*) from archive_syllabus) then
    raise exception 'Archive syllabus links do not match the PDF batch';
  end if;
end;
$$;
