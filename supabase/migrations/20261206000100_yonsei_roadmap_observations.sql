-- The exchange workbook is dated offering evidence, never registration permission.
create table private.yonsei_exchange_offerings (
  term text not null check (term ~ '^20[0-9]{2}-[12]$'),
  campus text not null check (campus in ('sinchon','international')),
  course_code text not null check (course_code ~ '^[A-Z]{3}[0-9]{4}$'),
  division text not null check (division ~ '^[0-9]{2}$'),
  lab text not null check (lab ~ '^[0-9]{2}$'),
  observation jsonb not null check (jsonb_typeof(observation)='object'),
  primary key (term,campus,course_code,division,lab)
);
create table private.yonsei_curriculum_observations (
  academic_year integer not null check (academic_year between 2023 and 2026),
  course_code text not null check (course_code ~ '^[A-Z]{3}[0-9]{4}$'),
  observation jsonb not null check (jsonb_typeof(observation)='object'),
  primary key (academic_year,course_code)
);
alter table private.yonsei_exchange_offerings enable row level security;
alter table private.yonsei_curriculum_observations enable row level security;
revoke all on private.yonsei_exchange_offerings, private.yonsei_curriculum_observations
  from public, anon, authenticated, service_role;

create function public.yonsei_roadmap_manifest()
returns jsonb language sql stable security definer set search_path = '' as $$
  with sections as (
    select count(*) n, md5(jsonb_agg(to_jsonb(s) order by s.id,s.term)::text) version
    from private.yonsei_integrated_sections s
    where exists (select 1 from public.courses c where c.id=s.course_id and c.catalog_namespace='YONSEI')
  ), courses as (
    select count(*) n, md5(jsonb_agg(to_jsonb(c) order by c.course_code)::text) version
    from public.courses c join public.universities u on u.id=c.university_id and u.code='YONSEI'
    where c.catalog_namespace='YONSEI' and c.validation_status='verified'
  ), archive as (
    select count(*) n, md5(jsonb_agg(to_jsonb(a) order by term,campus,course_code,division,lab)::text) version
    from private.yonsei_exchange_offerings a
  ), curriculum as (
    select count(*) n, md5(jsonb_agg(to_jsonb(a) order by academic_year,course_code)::text) version
    from private.yonsei_curriculum_observations a
  )
  select jsonb_build_object('sections',sections.n,'courses',courses.n,'archive',archive.n,'curriculum',curriculum.n,
    'version',md5(concat_ws('|', sections.version,courses.version,archive.version,curriculum.version,
      (select jsonb_agg(to_jsonb(r) order by rule_key,version)::text from private.yonsei_registration_rules r))))
  from sections,courses,archive,curriculum
$$;

create function public.yonsei_roadmap_evidence(kind text, page_offset integer)
returns jsonb language plpgsql stable security definer set search_path = '' as $$
begin
  if page_offset not between 0 and 10000 or page_offset is null then
    raise sqlstate '22023';
  end if;
  if kind='archive' then
    return coalesce((select jsonb_agg(observation order by term,campus,course_code,division,lab) from
      (select * from private.yonsei_exchange_offerings
       order by term,campus,course_code,division,lab limit 200 offset page_offset) page),'[]'::jsonb);
  elsif kind='curriculum' then
    return coalesce((select jsonb_agg(observation order by academic_year,course_code) from
      (select * from private.yonsei_curriculum_observations
       order by academic_year,course_code limit 200 offset page_offset) page),'[]'::jsonb);
  end if;
  raise sqlstate '22023';
end
$$;
revoke all on function public.yonsei_roadmap_manifest(), public.yonsei_roadmap_evidence(text,integer)
  from public, anon, authenticated, service_role;
grant execute on function public.yonsei_roadmap_manifest(), public.yonsei_roadmap_evidence(text,integer)
  to anon, authenticated;


create function public.yonsei_curriculum_for_codes(course_codes text[])
returns setof jsonb language sql stable security definer set search_path = '' as $$
  select observation from private.yonsei_curriculum_observations
  where course_code=any(course_codes)
  order by academic_year,course_code
$$;
revoke all on function public.yonsei_curriculum_for_codes(text[]) from public, anon, authenticated, service_role;
grant execute on function public.yonsei_curriculum_for_codes(text[]) to authenticated;
