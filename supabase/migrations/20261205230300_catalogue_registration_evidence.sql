alter table public.student_profiles drop constraint student_profiles_registration_facts_check;
alter table public.student_profiles add check (registration_facts is null or (
    jsonb_typeof(registration_facts)='object'
    and coalesce((registration_facts->>'term') ~ '^20[0-9]{2}-[12]$', false)
    and (registration_facts - array['term','academic_status','enrolled_terms','over_term','return_status',
                                    'return_requested','return_approved','return_approved_on',
                                    'transcript_complete'])='{}'::jsonb
    and length(registration_facts::text)<=650
));
update private.yonsei_registration_rules set state='superseded'
where rule_key='econ-priority-return' and version=1;
insert into private.yonsei_registration_rules
(rule_key,version,term,campus,department,phase,dimension,strength,state,condition,source_id,source_locator,source_url)
select rule_key,2,term,campus,department,phase,dimension,strength,'verified',
  '{"any":[{"fact":"return_status","eq":"continuing"},{"all":[{"fact":"return_status","eq":"returning"},{"fact":"return_requested","eq":true}]}]}'::jsonb,
  source_id,'2026-07-13 · 주의사항 9 · 7월 중 1차 복학신청 후 우선수강신청',source_url
from private.yonsei_registration_rules where rule_key='econ-priority-return' and version=1;

create or replace function public.query_yonsei_catalogue(
  view_name text, search_text text default '', exact_code text default null,
  academic_term text default null, campus_code text default null, department_code text default null,
  instructor text default null, requested_credits numeric default null, requested_level integer default null,
  include_history boolean default false, page_size integer default 100, page_offset integer default 0
) returns jsonb language plpgsql stable security definer set search_path = '' as $$
declare result jsonb;
begin
  result := private.query_yonsei_catalogue(view_name,search_text,exact_code,academic_term,campus_code,department_code,
    instructor,requested_credits,requested_level,include_history,page_size,page_offset);
  if view_name <> 'sections' then
    return result;
  end if;
  return jsonb_set(result,'{items}',(
    select coalesce(jsonb_agg(item || jsonb_build_object('registration_rules',rules.body,'registration_archive',archive.body) order by sequence),'[]')
    from jsonb_array_elements(result->'items') with ordinality as page(item, sequence)
    cross join lateral (
      select coalesce(jsonb_agg(jsonb_build_object(
        'key',r.rule_key,'version',r.version,'phase',r.phase,'dimension',r.dimension,
        'strength',r.strength,'state',r.state,'condition',r.condition,'covers',r.covers,'failure',r.failure,
        'source',jsonb_strip_nulls(jsonb_build_object('id',r.source_id,'version',r.version,
          'locator',r.source_locator,'url',r.source_url,'sha256',r.source_hash))
      ) order by r.rule_key,r.version),'[]') body
      from private.yonsei_registration_rules r
      where r.term=item->>'term' and r.campus=item->>'campus' and r.department=item->>'department'
        and r.state <> 'superseded'
        and (r.section_key is null or r.section_key=concat_ws('-',item->>'course_code',item->>'section',item->>'lab'))
        and (r.syllabus_hash is null or exists (
          select 1 from public.syllabi s where s.section_id=(item->>'id')::uuid
            and s.revision=(item#>>'{syllabus,revision}')::int
            and s.source_sha256=r.syllabus_hash and s.validation_status in ('pending','verified')
        ))
    ) rules
    left join lateral (
      select case when count(*)=1 then jsonb_agg(jsonb_build_object(
        'source','C01','sha256',a.source_sha256,'locator',a.locator,'uic',a.normalized->'uic',
        'notes_present',nullif(a.raw->>'notes','') is not null,
        'delivery',nullif(a.normalized->>'delivery','')
      ))->0 end body
      from private.catalog_observations a
      where a.section_key=concat_ws('|',item->>'term',item->>'campus',
                                    concat_ws('-',item->>'course_code',item->>'section',item->>'lab'))
        and item->>'term'='2026-2' and a.normalized->>'status'='open'
    ) archive on true
  ));
end;
$$;
