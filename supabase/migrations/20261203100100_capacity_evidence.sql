-- Canonical room identity includes campus. The old cross-campus candidate view remains available.
create view private.capacity_room_observations with (security_invoker=true) as
select r.locator, r.room, r.kind, r.seats, r.lower_seats, r.upper_seats,
       split_part(r.locator,':',1) source_code,
       case when split_part(r.locator,':',1)='H02' then 'international' else 'sinchon' end campus
from private.room_capacity_observations r
where split_part(r.locator,':',1) in ('H01','H02','H03');

create function public.query_yonsei_capacity(requested_course text default null, requested_section uuid default null,
  requested_room text default null, requested_campus text default null, requested_term text default null)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare result jsonb;
begin
  if (requested_course is null and requested_section is null and requested_room is null)
    or (requested_course is not null and requested_course !~ '^[A-Z]{3}[0-9]{4}$')
    or length(requested_room)>60 or (requested_campus is not null and requested_campus not in ('sinchon','international'))
    or (requested_term is not null and requested_term !~ '^20[0-9]{2}-[12]$')
  then raise sqlstate '22023'; end if;
  if requested_room is not null then
    return jsonb_build_object('rooms', coalesce((
      select jsonb_agg(to_jsonb(r) order by r.campus,r.room,r.locator)
      from private.capacity_room_observations r
      where strpos(r.room,regexp_replace(upper(normalize(requested_room,NFKC)),'[[:space:]]+','','g'))>0
        and (requested_campus is null or requested_campus=r.campus)
    ), '[]'::jsonb));
  end if;
  with selected as (
    select s.*, c.course_code from private.yonsei_integrated_sections s
    join public.courses c on c.id=s.course_id where c.catalog_namespace='YONSEI'
      and (requested_course is null or requested_course=c.course_code)
      and (requested_section is null or requested_section=s.id)
      and (requested_campus is null or requested_campus=s.campus)
      and (requested_term is null or requested_term=s.term)
    order by s.term desc,s.campus,s.section_code,s.lab_code limit 200
  ), rows as (
    select s.term,s.campus,s.course_code,s.section_code as section,s.lab_code as lab,
       s.id as section_id,s.status as availability,s.is_current,s.observed_at,s.delivery_mode,
       coalesce(s.item->'rooms','[]'::jsonb) as rooms,
       coalesce((select jsonb_agg(to_jsonb(r) order by r.room,r.locator)
         from private.capacity_room_observations r where r.campus=s.campus and exists (
          select 1 from jsonb_array_elements_text(coalesce(s.item->'rooms','[]'::jsonb)) label(value)
          where r.room=regexp_replace(upper(normalize(label.value,NFKC)), '[[:space:]]+', '', 'g'))), '[]'::jsonb)
          as room_evidence,
       coalesce((select jsonb_agg(obs order by obs->>'observed_at') from (
         select jsonb_build_object('observed_at',m.observed_at,'total',m.summary->'total_quota',
           'major',m.summary->'major_quota','grades',(select jsonb_object_agg(j.key,j.value)
             from jsonb_each(m.summary) j where j.key ~ '^year_[1-6]_quota$'),
           'applicants',case when (m.summary->>'applicants')::int>=5 then m.summary->'applicants' end,
           'definition','public_mileage_summary','stage','historical_mileage','source','yonsei_public_mileage_summary') obs
         from private.yonsei_section_mileage m where m.section_id=s.id and m.summary->>'total_quota' is not null
         union all
         select jsonb_build_object('observed_at',p.payload->>'observed_at','published_on',p.payload->>'published_on',
           'total',p.payload#>'{normalized,total_quota}',
           'registered',case when (p.payload#>>'{normalized,registered}')::int=0
             or (p.payload#>>'{normalized,registered}')::int>=5 then p.payload#>'{normalized,registered}' end,
           'definition','uic_first_base_quota','stage','after_uic_first','source','yonsei_official_uic_first_quota',
           'source_url',p.payload->>'source_url','locator',p.payload->>'locator')
         from private.portal_collection_snapshots p
         where p.resource_key='official:yonsei:uic-first:' || s.term || '|' || s.campus || '|' || s.section_key
           and p.payload->>'source'='yonsei_official_uic_first_quota'
           and p.payload#>>'{scope,term}'=s.term and p.payload#>>'{scope,campus}'=s.campus
           and p.payload#>>'{scope,section}'=s.section_key
       ) evidence), '[]'::jsonb) as quota_evidence,
       coalesce((select jsonb_agg(distinct jsonb_build_object(
          'at',p.payload->>'observed_at','rooms',p.payload#>'{normalized,rooms}'))
          from private.portal_collection_snapshots p where p.resource_key=s.resource_key
          and p.payload->>'source'='yonsei_public_catalogue' and p.payload#>'{normalized,rooms}' is not null),
        '[]'::jsonb) as room_history
    from selected s
  ) select jsonb_build_object(
    'items',coalesce((select jsonb_agg(to_jsonb(rows) order by term desc,campus,section,lab) from rows),'[]'),
    'notices',coalesce((select jsonb_agg(distinct jsonb_build_object(
      'term',p.payload->>'term','course_code',p.payload->>'course_code','scope','military',
      'quota',p.payload->'seat_count','delta',p.payload#>'{change,delta}','effective_on',p.payload#>>'{change,date}',
      'observed_at',p.payload->>'observed_at','source_url',p.payload->>'notice_url'))
      from private.portal_collection_snapshots p
      where p.payload->>'source'='yonsei_official_military_course_notice'
        and (p.payload->>'seat_count' is not null or jsonb_typeof(p.payload->'change')='object')
        and p.payload->>'course_code'=requested_course
        and (requested_term is null or requested_term=p.payload->>'term')
        and p.payload->>'notice_url' like 'https://www.yonsei.ac.kr/%'), '[]')
    ) into result;
  return result;
end;
$$;
revoke all on private.capacity_room_observations from public, anon, authenticated, service_role;
revoke all on function public.query_yonsei_capacity(text,uuid,text,text,text) from public, anon, authenticated, service_role;
grant execute on function public.query_yonsei_capacity(text,uuid,text,text,text) to anon,authenticated;
