-- Resolve the official section view and its observations once per request.
create function private.project_yonsei_mileage(requested_courses text[], requested_section uuid,
  requested_term text, requested_campus text)
returns jsonb language sql stable set search_path = '' as $$
  with sections as materialized (
    select s.id, s.term, s.campus, s.section_key, s.status, s.item->>'instructors' as instructors, c.course_code
    from private.yonsei_integrated_sections s
    join public.courses c on c.id=s.course_id
    where (requested_courses is not null or requested_section is not null)
      and (requested_courses is null or c.course_code=any(requested_courses))
      and (requested_section is null or s.id=requested_section)
      and (requested_term is null or s.term=requested_term)
      and (requested_campus is null or s.campus=requested_campus)
  ), matches as (
    select s.id, p.payload->'normalized' as summary, (p.payload->>'observed_at')::timestamptz as observed_at
    from sections s
    join private.portal_collection_snapshots p on
      p.resource_key='live:yonsei:mileage:' || s.term || '|' || s.campus || '|' || s.section_key
      and p.payload->>'source'='yonsei_public_mileage_summary'
      and p.payload#>>'{scope,term}'=s.term and p.payload#>>'{scope,campus}'=s.campus
      and p.payload#>>'{scope,section}'=s.section_key
  ), latest as (
    select distinct on (id) id, observed_at, (array_agg(distinct summary))[1] as summary,
      count(distinct summary) as versions
    from matches group by id,observed_at order by id,observed_at desc
  )
  select coalesce(jsonb_agg(jsonb_build_object('section_id',s.id,'term',term,'campus',campus,
    'course_code',course_code,'section_key',section_key,'status',status,'instructors',instructors,
    'observation_status',case when versions>1 then 'conflict' when versions=1 then 'verified' else 'unknown' end,
    'observation',case when versions=1 then jsonb_build_object(
      'observed_at',observed_at,'stage','historical_mileage','population','portal_reported_total',
      'quota',summary->'total_quota','major_quota',summary->'major_quota',
      'grade_quotas',jsonb_build_array(summary->'year_1_quota',summary->'year_2_quota',summary->'year_3_quota',
        summary->'year_4_quota',summary->'year_5_quota',summary->'year_6_quota'),
      'per_course_cap',summary->'per_course_cap',
      'applicants',case when (summary->>'applicants')::int not between 1 and 4 then summary->'applicants' end,
      'aggregate_suppressed',coalesce((summary->>'applicants')::int between 1 and 4,false),
      'application_min',case when (summary->>'applicants')::int >= 5 then summary->'application_min' end,
      'application_max',case when (summary->>'applicants')::int >= 5 then summary->'application_max' end,
      'application_mean',case when (summary->>'applicants')::int >= 5 then summary->'application_mean' end
    ) end) order by term desc,campus,section_key,s.id), '[]'::jsonb)
  from sections s left join latest m on m.id=s.id;
$$;
revoke all on function private.project_yonsei_mileage(text[],uuid,text,text) from public, anon, authenticated, service_role;

create or replace function public.query_yonsei_mileage(requested_course text default null, requested_section uuid default null,
  requested_term text default null, requested_campus text default null)
returns jsonb language sql stable security definer set search_path = '' as $$
  select case when requested_course ~ '^[A-Z]{3}[0-9]{4}$' or requested_section is not null then
    private.project_yonsei_mileage(
      case when requested_course is not null then array[requested_course] end,
      requested_section, requested_term, requested_campus)
    else '[]'::jsonb end;
$$;

create or replace function public.query_yonsei_mileage_batch(requested_courses text[])
returns jsonb language plpgsql stable security definer set search_path = '' as $$
begin
  if requested_courses is null or cardinality(requested_courses) > 80 or exists (
    select from unnest(requested_courses) as codes(code) where code is null or code !~ '^[A-Z]{3}[0-9]{4}$'
  ) then
    raise exception 'invalid_mileage_batch' using errcode = '22023';
  end if;
  return private.project_yonsei_mileage(requested_courses,null,null,null);
end;
$$;
