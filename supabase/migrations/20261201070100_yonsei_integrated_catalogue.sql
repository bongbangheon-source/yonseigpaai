-- Preserve the native catalogue keys and link each adopted section to its exact observation.
create table private.yonsei_section_sources (
  section_id uuid primary key references public.course_sections(id),
  resource_key text not null unique,
  content_sha256 text not null,
  source_observation_key text not null,
  foreign key (resource_key, content_sha256, source_observation_key)
    references private.portal_collection_snapshots(resource_key, content_sha256, source_observation_key)
);

create table private.yonsei_course_names (
  course_id uuid references public.courses(id),
  source_id uuid references private.data_sources(id),
  name_ko text not null,
  name_en text,
  primary key (course_id, source_id)
);

create table private.room_capacity_observations (
  source_id uuid references private.data_sources(id),
  locator text,
  room text not null,
  kind text not null check (kind in ('room_capacity', 'physical_seats', 'range')),
  seats integer check (seats >= 0),
  lower_seats integer check (lower_seats >= 0),
  upper_seats integer check (upper_seats >= lower_seats),
  primary key (source_id, locator),
  check ((kind = 'range' and seats is null and lower_seats is not null and upper_seats is not null)
    or (kind <> 'range' and seats is not null and lower_seats is null and upper_seats is null))
);
create index on private.room_capacity_observations (room);

alter table private.yonsei_section_sources enable row level security;
alter table private.yonsei_course_names enable row level security;
alter table private.room_capacity_observations enable row level security;
revoke all on private.yonsei_section_sources, private.yonsei_course_names, private.room_capacity_observations
  from public, anon, authenticated, service_role;
grant select on private.yonsei_section_sources, private.yonsei_course_names, private.room_capacity_observations
  to service_role;

create function private.project_yonsei_catalogue(expected_sections integer, dictionary jsonb, facilities jsonb)
returns jsonb language plpgsql set search_path = '' as $$
declare
  course_changes integer;
  section_changes integer;
  link_changes integer;
  room_changes integer;
begin
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('project_yonsei_catalogue', 0));
  create temporary table yonsei_project_input on commit drop as
  select s.resource_key, s.content_sha256, p.source_observation_key, s.source_observed_at as observed_at,
         item, s.payload->>'source_sha256' as source_hash,
         md5('yonsei-catalogue:' || (s.payload->>'source_sha256'))::uuid as source_id,
         u.id university_id, t.id term_id, cp.id campus_id, d.id department_id,
         (item->>'course_code') code, (item->>'section_code') section_code, (item->>'lab_code') lab_code
  from private.latest_yonsei_catalogue_sections s
  join private.portal_collection_snapshots p on p.resource_key=s.resource_key
    and p.content_sha256=s.content_sha256 and p.payload=s.payload
  cross join lateral (select s.payload->'normalized' item) n
  join public.universities u on u.code='YONSEI'
  left join public.terms t on t.university_id=u.id and t.year::text || '-' || t.semester_code=item->>'term'
  left join public.campuses cp on cp.university_id=u.id and cp.code=item->>'campus'
  left join public.departments d on d.university_id=u.id and d.code=s.payload#>>'{scope,department}';

  if expected_sections is null or expected_sections < 1
     or (select count(*) from pg_temp.yonsei_project_input) <> expected_sections
     or (select count(distinct resource_key) from pg_temp.yonsei_project_input) <> expected_sections
     or exists (select from pg_temp.yonsei_project_input x where
          x.term_id is null or x.campus_id is null or x.department_id is null
          or x.source_hash is null or x.source_hash !~ '^[0-9a-f]{64}$'
          or x.code is null or x.code !~ '^[A-Z]{3}[0-9]{4}$'
          or x.section_code is null or x.lab_code is null
          or x.resource_key <> 'live:yonsei:' || (x.item->>'term') || '|' || (x.item->>'campus')
            || '|' || x.code || '-' || x.section_code || '-' || x.lab_code
          or (x.item->>'status') is null or x.item->>'status' not in ('open','cancelled')
          or nullif(btrim(x.item->>'name'), '') is null or x.item->>'credits' is null) then
    raise sqlstate '22023' using message = 'Unresolved official catalogue coverage or key';
  end if;

  insert into private.data_sources (id,source_type,title,uri_or_local_ref,checksum,permission_scope,evidence_status)
  select distinct source_id, 'portal_snapshot', 'Yonsei public course catalogue', 'yonsei_public_catalogue',
     source_hash, '{"common_academic_read":true}'::jsonb, 'verified'
  from pg_temp.yonsei_project_input
  on conflict (id) do nothing;

  insert into private.data_sources (id,source_type,title,uri_or_local_ref,checksum,permission_scope,evidence_status)
  select md5('yonsei-local:' || s.ref || ':' || s.checksum)::uuid, 'official',
    'Yonsei ' || s.ref, s.ref, s.checksum, '{"local_evidence":true}'::jsonb, 'verified'
  from (
    select 'A01' ref, dictionary->>'sha256' checksum where dictionary is not null
    union all select doc->>'ref', doc->>'sha256' from pg_catalog.jsonb_array_elements(facilities) doc
  ) s on conflict (id) do nothing;

  with official as (
    select distinct on (university_id,code) university_id,code,department_id,source_id,observed_at,item
    from pg_temp.yonsei_project_input
    order by university_id,code,item->>'term' desc,observed_at desc,resource_key
  ), names as (
    select * from pg_catalog.jsonb_to_recordset(dictionary->'courses') as n(code text,name_ko text,name_en text)
  )
  insert into public.courses as current
    (university_id,catalog_namespace,course_code,name_ko,name_en,credits,level,department_id,source_id,
     observed_at,validation_status)
  select coalesce(o.university_id,u.id),'YONSEI',coalesce(o.code,n.code),coalesce(o.item->>'name',n.name_ko),
    n.name_en,(o.item->>'credits')::numeric,substring(coalesce(o.code,n.code),4,1)::int,
    coalesce(o.department_id,d.id),coalesce(o.source_id,md5('yonsei-local:A01:'||(dictionary->>'sha256'))::uuid),
    coalesce(o.observed_at,(select created_at from private.data_sources
                            where id=md5('yonsei-local:A01:'||(dictionary->>'sha256'))::uuid)),'verified'
  from official o full join names n on o.code=n.code
  cross join public.universities u
  left join public.departments d on d.university_id=u.id and d.code='ECON'
  where u.code='YONSEI'
  on conflict (university_id,catalog_namespace,course_code) do update
    set name_ko=excluded.name_ko, name_en=coalesce(excluded.name_en,current.name_en),
        credits=excluded.credits, level=excluded.level, department_id=excluded.department_id,
        source_id=excluded.source_id, observed_at=excluded.observed_at, validation_status=excluded.validation_status
  where (current.name_ko,current.name_en,current.credits,current.level,current.department_id,
         current.source_id,current.observed_at,current.validation_status)
      is distinct from (excluded.name_ko,coalesce(excluded.name_en,current.name_en),excluded.credits,excluded.level,
                        excluded.department_id,excluded.source_id,excluded.observed_at,excluded.validation_status);
  get diagnostics course_changes = row_count;

  insert into private.yonsei_course_names (course_id,source_id,name_ko,name_en)
  select c.id, md5('yonsei-local:A01:'||(dictionary->>'sha256'))::uuid, n.name_ko, n.name_en
  from pg_catalog.jsonb_to_recordset(dictionary->'courses') as n(code text,name_ko text,name_en text)
  join public.courses c on c.catalog_namespace='YONSEI' and c.course_code=n.code
  join public.universities u on u.id=c.university_id and u.code='YONSEI'
  on conflict do nothing;

  insert into public.course_sections as current (
    university_id,course_id,term_id,campus_id,offering_department_id,section_code,lab_code,credits,category,
    target_years,eligibility,language,delivery_mode,grading_type,status,source_id,observed_at,validation_status
  )
  select x.university_id,c.id,x.term_id,x.campus_id,x.department_id,x.section_code,x.lab_code,
    (item->>'credits')::numeric,nullif(item->>'category',''),
    array(select value::int from pg_catalog.jsonb_array_elements_text(item->'target_years')),
    jsonb_build_object('year_policy',item->'year_policy','uic',item->'uic'),
    nullif(item->>'language',''),nullif(item->>'delivery',''),nullif(item->>'grading',''),
    item->>'status',x.source_id,x.observed_at,'verified'
  from pg_temp.yonsei_project_input x
  join public.courses c on c.university_id=x.university_id and c.catalog_namespace='YONSEI' and c.course_code=x.code
  on conflict (course_id,term_id,campus_id,section_code,lab_code) do update
    set offering_department_id=excluded.offering_department_id, credits=excluded.credits, category=excluded.category,
        target_years=excluded.target_years, eligibility=excluded.eligibility, language=excluded.language,
        delivery_mode=excluded.delivery_mode, grading_type=excluded.grading_type, status=excluded.status,
        source_id=excluded.source_id, observed_at=excluded.observed_at, validation_status=excluded.validation_status
  where (current.offering_department_id,current.credits,current.category,current.target_years,current.eligibility,
         current.language,current.delivery_mode,current.grading_type,current.status,current.source_id,
         current.observed_at,current.validation_status)
      is distinct from (excluded.offering_department_id,excluded.credits,excluded.category,excluded.target_years,
                        excluded.eligibility,excluded.language,excluded.delivery_mode,excluded.grading_type,
                        excluded.status,excluded.source_id,excluded.observed_at,excluded.validation_status);
  get diagnostics section_changes = row_count;

  insert into private.yonsei_section_sources as current
  select s.id,x.resource_key,x.content_sha256,x.source_observation_key
  from pg_temp.yonsei_project_input x
  join public.courses c on c.university_id=x.university_id and c.catalog_namespace='YONSEI' and c.course_code=x.code
  join public.course_sections s on s.course_id=c.id and s.term_id=x.term_id and s.campus_id=x.campus_id
    and s.section_code=x.section_code and s.lab_code=x.lab_code
  on conflict (section_id) do update
    set content_sha256=excluded.content_sha256, source_observation_key=excluded.source_observation_key
  where (current.content_sha256,current.source_observation_key)
    is distinct from (excluded.content_sha256,excluded.source_observation_key);
  get diagnostics link_changes = row_count;

  insert into private.room_capacity_observations (source_id,locator,room,kind,seats,lower_seats,upper_seats)
  select md5('yonsei-local:' || (doc->>'ref') || ':' || (doc->>'sha256'))::uuid,
    r.source,r.room,r.kind,r.value,r.lower,r.upper
  from pg_catalog.jsonb_array_elements(facilities) doc
  cross join lateral pg_catalog.jsonb_to_recordset(doc->'rows')
    as r(source text,room text,kind text,value int,lower int,upper int)
  on conflict do nothing;
  get diagnostics room_changes = row_count;

  if (select count(*) from pg_temp.yonsei_project_input x join private.yonsei_section_sources l
        using (resource_key,content_sha256,source_observation_key)) <> expected_sections then
    raise sqlstate '23514' using message = 'Service projection does not cover the official catalogue';
  end if;
  drop table pg_temp.yonsei_project_input;
  return jsonb_build_object('observations',expected_sections,'course_changes',course_changes,
    'section_changes',section_changes,'link_changes',link_changes,'room_changes',room_changes);
end;
$$;
revoke all on function private.project_yonsei_catalogue(integer,jsonb,jsonb) from public, anon, authenticated, service_role;

create view private.yonsei_integrated_sections with (security_invoker = true) as
select s.id, s.course_id, l.resource_key, cp.code campus, t.year::text || '-' || t.semester_code term,
       d.code department, s.section_code, s.lab_code, s.credits, s.category, s.language,
       s.delivery_mode, s.grading_type, s.target_years, s.eligibility,
       p.payload->'normalized' item, p.payload->>'source' origin,
       case when official.versions = 1 then official.status else 'unknown' end status,
       official.observed_at,
       official.versions = 1 and official.content_sha256=l.content_sha256
         and official.observation_key=l.source_observation_key and s.validation_status='verified' is_current,
       split_part(l.resource_key,'|',3) section_key
from private.yonsei_section_sources l
join public.course_sections s on s.id=l.section_id
join public.courses c on c.id=s.course_id and c.validation_status='verified'
join public.terms t on t.id=s.term_id
join public.campuses cp on cp.id=s.campus_id
join public.departments d on d.id=s.offering_department_id
join private.portal_collection_snapshots p using (resource_key,content_sha256,source_observation_key)
join (
  select resource_key, count(*) versions, min(pending.payload#>>'{normalized,status}') status,
    max(pending.source_observed_at) observed_at,
    min(pending.content_sha256) content_sha256, min(pending.payload->>'observed_at') observation_key
  from private.latest_yonsei_catalogue_sections pending group by resource_key
) official on official.resource_key=l.resource_key;

create view private.yonsei_section_room_candidates with (security_invoker = true) as
select s.id section_id, label.value portal_room, r.*,
       (select count(distinct (other.seats,other.lower_seats,other.upper_seats)) > 1
        from private.room_capacity_observations other where other.room=r.room and other.kind=r.kind) conflict
from private.yonsei_integrated_sections s
cross join lateral pg_catalog.jsonb_array_elements_text(s.item->'rooms') label(value)
join private.room_capacity_observations r
 on r.room=regexp_replace(upper(normalize(label.value,NFKC)), '[[:space:]]+', '', 'g');

create view private.yonsei_section_schedule_evidence with (security_invoker = true) as
select s.id section_id, s.item->'meetings' meetings, s.item->>'schedule_raw' portal_schedule,
       archive.raw->>'schedule' archive_schedule, archive.source_sha256 archive_checksum
from private.yonsei_integrated_sections s
left join private.catalog_observations archive
 on archive.section_key=substring(s.resource_key from length('live:yonsei:') + 1)
  and archive.normalized->'meetings'=s.item->'meetings';

create view private.yonsei_section_mileage with (security_invoker = true) as
select s.id section_id, p.payload->'normalized' summary,
       (p.payload->>'observed_at')::timestamptz observed_at
from private.yonsei_integrated_sections s
join private.portal_collection_snapshots p on
  p.resource_key='live:yonsei:mileage:' || s.term || '|' || s.campus || '|' || s.section_key
  and p.payload->>'source'='yonsei_public_mileage_summary'
  and p.payload#>>'{scope,term}'=s.term and p.payload#>>'{scope,campus}'=s.campus
  and p.payload#>>'{scope,section}'=s.section_key;

revoke all on private.yonsei_integrated_sections, private.yonsei_section_room_candidates,
  private.yonsei_section_schedule_evidence,
  private.yonsei_section_mileage from public, anon, authenticated, service_role;
grant select on private.yonsei_integrated_sections, private.yonsei_section_room_candidates,
  private.yonsei_section_schedule_evidence,
  private.yonsei_section_mileage to service_role;

-- Only this explicit projection can cross the public REST boundary.
create function public.query_yonsei_catalogue(
  view_name text, search_text text default '', exact_code text default null,
  academic_term text default null, campus_code text default null, department_code text default null,
  instructor text default null, requested_credits numeric default null, requested_level integer default null,
  include_history boolean default false, page_size integer default 100, page_offset integer default 0
) returns jsonb language plpgsql stable security definer set search_path = '' as $$
declare result jsonb;
begin
  if view_name is null or view_name not in ('courses','sections')
      or page_size is null or page_size not between 1 and 200 or page_offset is null or page_offset not between 0 and 10000
      or length(coalesce(search_text,'')) > 80 or length(coalesce(instructor,'')) > 80
      or include_history is null
      or (exact_code is not null and exact_code !~ '^[A-Z]{3}[0-9]{4}$')
      or (academic_term is not null and academic_term !~ '^20[0-9]{2}-[12]$') then
    raise sqlstate '22023';
  end if;

  with sections_all as materialized (
    select * from private.yonsei_integrated_sections
  ), names as (
    select s.course_id, h.payload#>>'{normalized,name}' name, h.payload#>>'{normalized,term}' term,
      'yonsei_public_catalogue' origin
    from sections_all s join private.portal_collection_snapshots h using (resource_key)
    union
    select s.course_id, archive.normalized->>'name', s.term, 'C01'
    from sections_all s join private.catalog_observations archive
      on archive.section_key=substring(s.resource_key from length('live:yonsei:') + 1)
    union
    select course_id, name_ko, null, 'A01' from private.yonsei_course_names
  ), eligible_sections as materialized (
    select s.* from sections_all s
    where (academic_term is null or s.term=academic_term)
      and (campus_code is null or s.campus=campus_code)
      and (department_code is null or s.department=department_code)
      and (requested_credits is null or s.credits=requested_credits)
      and (instructor is null or strpos(lower(coalesce(s.item->>'instructors','')),lower(instructor))>0)
      and (include_history or s.status='open' and s.is_current)
  ), matching_courses as (
    select c.id,c.course_code,c.name_ko,c.name_en,c.credits,c.level,d.code department,c.observed_at
    from public.courses c join public.universities u on u.id=c.university_id and u.code='YONSEI'
    left join public.departments d on d.id=c.department_id
    where c.catalog_namespace='YONSEI' and c.validation_status='verified'
      and (exact_code is null or c.course_code=exact_code)
      and (department_code is null or d.code=department_code)
      and (requested_level is null or c.level=requested_level)
      and (coalesce(search_text,'')='' or strpos(lower(c.course_code),lower(search_text))>0
        or strpos(lower(c.name_ko),lower(search_text))>0 or strpos(lower(coalesce(c.name_en,'')),lower(search_text))>0
        or exists (select 1 from names n where n.course_id=c.id and strpos(lower(n.name),lower(search_text))>0))
      and (view_name='sections' or
        ((academic_term is null and campus_code is null and instructor is null
          and (requested_credits is null or c.credits=requested_credits))
         or exists (select 1 from eligible_sections s where s.course_id=c.id)))
  ), course_page as (
    select * from matching_courses where view_name='courses'
    order by course_code limit page_size offset page_offset
  ), section_page as (
    select s.*, c.course_code from eligible_sections s join matching_courses c on c.id=s.course_id
    where view_name='sections'
    order by term desc, course_code, campus, section_code, lab_code limit page_size offset page_offset
  ), course_history as (
    select s.course_id,min(term) first_term,max(term) last_term,jsonb_agg(distinct campus) campuses
    from sections_all s join course_page c on c.id=s.course_id group by s.course_id
  ), course_names as (
    select n.course_id,jsonb_agg(jsonb_build_object('name',n.name,'term',n.term,'source',n.origin)
      order by n.term,n.name,n.origin) observations,
      count(distinct n.name) filter (where n.term=h.last_term and n.origin='yonsei_public_catalogue') latest_names
    from names n join course_page c on c.id=n.course_id left join course_history h on h.course_id=c.id
    group by n.course_id
  ), course_rows as (
    select c.course_code,
      to_jsonb(c)-'id' || jsonb_build_object(
        'name_observations',coalesce(n.observations,'[]'::jsonb),
        'name_status',case when n.latest_names>1 then 'review_required' else 'verified' end,
        'first_term',h.first_term,'last_term',h.last_term,'campuses',coalesce(h.campuses,'[]'::jsonb),
        'evidence','verified') body
    from course_page c left join course_history h on h.course_id=c.id left join course_names n on n.course_id=c.id
  ), syllabus_versions as (
    select distinct on (s.section_id) s.section_id,s.revision,s.assessment_status,s.validation_status,
      s.observed_at,case when s.validation_status='verified' then s.teamwork_presence end teamwork_presence
    from public.syllabi s join section_page page on page.id=s.section_id
    where s.validation_status not in ('rejected','stale')
    order by s.section_id,coalesce(s.modified_at,s.published_at,s.observed_at) desc,s.revision desc
  ), mileage as (
    select distinct on (page.id) page.id section_id, p.payload->'normalized' summary,
      (p.payload->>'observed_at')::timestamptz observed_at
    from section_page page join private.portal_collection_snapshots p on
      p.resource_key='live:yonsei:mileage:' || page.term || '|' || page.campus || '|' || page.section_key
      and p.payload->>'source'='yonsei_public_mileage_summary'
      and p.payload#>>'{scope,term}'=page.term and p.payload#>>'{scope,campus}'=page.campus
      and p.payload#>>'{scope,section}'=page.section_key
    order by page.id,observed_at desc
  ), section_rows as (
    select s.*, jsonb_build_object(
      'id',s.id,'course_code',s.course_code,'name',s.item->>'name',
      'term',s.term,'campus',s.campus,'section',s.section_code,'lab',s.lab_code,
      'department',s.department,'credits',s.credits,'category',s.category,'status',s.status,
      'observed_at',s.observed_at,'source',s.origin,'evidence',case when s.is_current then 'verified' else 'review_required' end,
      'eligible_for_selection',s.is_current and s.status='open',
      'instructors',nullif(s.item->>'instructors',''),'meetings',coalesce(s.item->'meetings','[]'::jsonb),
      'rooms',coalesce(s.item->'rooms','[]'::jsonb),'language',s.language,'delivery',s.delivery_mode,
      'grading',s.grading_type,'target_years',s.target_years,'eligibility',s.eligibility,
      'syllabus_available',p.section_id is not null,
      'syllabus',case when p.section_id is not null then to_jsonb(p)-'section_id' end,
      'official_quota',(m.summary->>'total_quota')::int,
      'official_quota_status',case when (m.summary->>'total_quota') is not null then 'historical_observation' else 'unknown' end,
      'physical_capacity_status',case when exists (
        select 1 from pg_catalog.jsonb_array_elements_text(s.item->'rooms') label(value)
        join private.room_capacity_observations r
          on r.room=regexp_replace(upper(normalize(label.value,NFKC)), '[[:space:]]+', '', 'g'))
        then 'room_candidate' else 'unknown' end,
      'mileage',case when m.section_id is not null then jsonb_build_object('observed_at',m.observed_at,
        'source','yonsei_public_mileage_summary','quota',m.summary->'total_quota',
        'major_quota',m.summary->'major_quota','per_course_cap',m.summary->'per_course_cap',
        'applicants',case when (m.summary->>'applicants')::int>=5 then m.summary->'applicants' end,
        'application_min',case when (m.summary->>'applicants')::int>=5 then m.summary->'application_min' end,
        'allocation_cutoff',null) end
    ) body
    from section_page s left join syllabus_versions p on p.section_id=s.id left join mileage m on m.section_id=s.id
  )
  select jsonb_build_object(
      'items',coalesce(case when view_name='courses' then
        (select jsonb_agg(body order by course_code) from course_rows)
        else (select jsonb_agg(body order by term desc,course_code,campus,section_code,lab_code) from section_rows)
        end,'[]'::jsonb),
      'terms',coalesce((select jsonb_agg(distinct term order by term desc) from sections_all),'[]'::jsonb),
      'latest_observed_term',(select max(term) from sections_all),
      'current_term',null,'registration_status','unknown','limit',page_size,'offset',page_offset)
  into result;
  return result;
end;
$$;
revoke all on function public.query_yonsei_catalogue(text,text,text,text,text,text,text,numeric,integer,boolean,integer,integer)
  from public, anon, authenticated, service_role;
grant execute on function public.query_yonsei_catalogue(text,text,text,text,text,text,text,numeric,integer,boolean,integer,integer)
  to anon, authenticated;
