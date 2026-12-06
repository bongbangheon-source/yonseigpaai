with official as (
  select resource_key, source_observed_at, content_sha256, payload->'normalized' item,
    payload->>'source_sha256' source_sha256 from private.latest_yonsei_catalogue_sections
), service as (
  select i.*,s.status service_status,d.checksum
  from private.yonsei_integrated_sections i
  join public.course_sections s using (id)
  join private.data_sources d on d.id=s.source_id
), term_totals as (
  select term,jsonb_build_array(count(*) filter (where campus='sinchon'),
    count(*) filter (where campus='international'),count(*) filter (where status='cancelled')) counts
  from service group by term
), archived as (
  select * from private.import_batches where importer_version='ybigta-archive-audit-v2'
  order by created_at desc limit 1
), rooms as (
  select room,kind,count(distinct (seats,lower_seats,upper_seats)) versions
  from private.room_capacity_observations group by room,kind
)
select
  (select count(*) from service) integrated,
  (select count(*) from service where service_status='open') open,
  (select count(*) from service where service_status='cancelled') cancelled,
  (select count(*) from official o full join service s using (resource_key) where
    (o.item,o.item->>'status',(o.item->>'credits')::numeric,o.source_observed_at,o.source_sha256,
     nullif(o.item->>'category',''),nullif(o.item->>'language',''),nullif(o.item->>'delivery',''),
     nullif(o.item->>'grading',''))
    is distinct from
    (s.item,s.service_status,s.credits,s.observed_at,s.checksum,s.category,s.language,s.delivery_mode,s.grading_type)
    or s.id is null or not s.is_current) missing_or_mismatched,
  (select jsonb_object_agg(term,counts) from term_totals) terms,
  (select count(*) from service where resource_key like 'live:yonsei:2026-2|%'
     and exists (select 1 from private.catalog_observations a
       where 'live:yonsei:' || a.section_key=service.resource_key)) archive_sections,
  (select count(*) from public.syllabi a join service s on s.id=a.section_id) linked_syllabi,
  (select count(*) from public.syllabi a join service s on s.id=a.section_id
     where a.assessment_status='conflict') syllabus_conflicts,
  (select jsonb_build_object('assessment',count(a.assessment),'exams',count(a.exams),
     'assignments',count(a.assignment_details),'teamwork',count(a.teamwork_presence),
     'attendance',count(a.attendance),'textbooks',count(a.textbooks),'prerequisites',count(a.prerequisite_notes),
     'named_instructors',count(a.instructors),'modified_at',count(a.modified_at))
   from public.syllabi a join service s on s.id=a.section_id) syllabus_field_coverage,
  (select count(distinct course_id) from service) observed_courses,
  (select count(*) from public.courses c join public.universities u on u.id=c.university_id
     where u.code='YONSEI' and c.catalog_namespace='YONSEI' and c.validation_status='verified') catalogue_courses,
  (select count(*) from private.yonsei_course_names) dictionary_names,
  (select count(*) from public.courses c join public.universities u on u.id=c.university_id
     where u.code='YONSEI' and c.name_en is not null) english_names,
  (select count(*) from service where nullif(btrim(item->>'instructors'),'') is null) blank_instructors,
  (select count(*) from service where item->>'instructors' ~ '[,/·]') listed_multiple_instructors,
  (select count(*) from (select course_id from service group by course_id
     having count(distinct term)>1 and count(distinct nullif(item->>'instructors',''))>1) x) changing_instructors,
  (select count(*) from service where jsonb_array_length(item->'meetings')>0) schedule_observations,
  (select count(*) from service where exists (select 1 from jsonb_array_elements(item->'meetings') t
     where t->>'day' is not null and jsonb_array_length(t->'periods')>0)) parsed_schedule_sections,
  (select count(*) from service where exists (select 1 from jsonb_array_elements(item->'meetings') t
     where t->>'status'='unresolved')) unparsed_schedule_sections,
  (select count(distinct section_id) from private.yonsei_section_schedule_evidence
     where portal_schedule is not null or archive_schedule is not null) original_schedule_links,
  (select count(*) from private.room_capacity_observations) room_observations,
  (select count(*) from rooms where kind='range' and versions>1) room_conflicts,
  (select count(distinct section_id) from private.yonsei_section_room_candidates) room_candidate_sections,
  (select count(*) from private.yonsei_section_mileage) mileage_matches,
  (select count(*) from private.everytime_review_observations) raw_reviews,
  (select count(*) from private.import_batches where importer_version in
     ('ybigta-archive-audit-v1','ybigta-archive-audit-v2')) previous_audits,
  (select jsonb_array_length(row_counts->'coverage') from archived) audit_courses,
  (select count(*) from archived cross join lateral jsonb_array_elements(row_counts->'coverage') c
     where c->>'course_code' like 'ECO%') audit_economics,
  (select coalesce(sum((c->>'review_count')::int),0) from archived
     cross join lateral jsonb_array_elements(row_counts->'coverage') c where c->>'course_code'='ECO1003')
    eco1003_i_reviews,
  (select (row_counts#>>'{catalogue_mapping,counts,CANCELLED_SECTION_CANDIDATE}')::int from archived)
    cancelled_review_candidates,
  (select coalesce((row_counts#>>'{catalogue_mapping,counts,VERIFIED_SECTION}')::int,0) from archived) verified_reviews,
  not has_table_privilege('anon','private.yonsei_section_sources','SELECT')
    and not has_table_privilege('authenticated','private.import_batches','SELECT')
    and not has_table_privilege('anon','private.yonsei_section_mileage','SELECT')
    and not has_function_privilege('authenticated','private.project_yonsei_catalogue(integer,jsonb,jsonb)','execute')
    as privacy;
