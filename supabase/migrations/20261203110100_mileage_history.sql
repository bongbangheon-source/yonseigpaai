-- Expose only reviewed, public regular-registration summaries. Source rows remain private.
create or replace function public.query_yonsei_mileage(requested_course text default null, requested_section uuid default null,
  requested_term text default null, requested_campus text default null)
returns jsonb language sql stable security definer set search_path = '' as $$
  with sections as (
    select s.id, s.term, s.campus, s.section_key, s.status, s.item->>'instructors' as instructors,
      c.course_code, m.observed_at, m.summary, m.versions
    from private.yonsei_integrated_sections s
    join public.courses c on c.id=s.course_id
    left join lateral (
      select m.observed_at, (array_agg(distinct m.summary))[1] as summary,
        count(distinct m.summary) as versions
      from private.yonsei_section_mileage m where m.section_id=s.id
      group by m.observed_at order by m.observed_at desc limit 1
    ) m on true
    where (requested_course ~ '^[A-Z]{3}[0-9]{4}$' or requested_section is not null)
      and (requested_course is null or c.course_code=requested_course)
      and (requested_section is null or s.id=requested_section)
      and (requested_term is null or s.term=requested_term)
      and (requested_campus is null or s.campus=requested_campus)
  )
  select coalesce(jsonb_agg(jsonb_build_object('section_id',id,'term',term,'campus',campus,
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
    ) end) order by term desc, campus, section_key), '[]'::jsonb) from sections;
$$;
revoke all on function public.query_yonsei_mileage(text,uuid,text,text) from public, anon, authenticated, service_role;
grant execute on function public.query_yonsei_mileage(text,uuid,text,text) to anon, authenticated;
