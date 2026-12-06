begin;
create extension if not exists pgtap with schema extensions;
set local search_path = public, extensions;
select plan(17);

insert into public.universities (code,name,country,timezone)
values ('YONSEI','Integration fixture','KR','Asia/Seoul') on conflict do nothing;
insert into public.campuses (university_id,code,name)
select id,'sinchon','Fixture campus' from public.universities where code='YONSEI' on conflict do nothing;
insert into public.departments (university_id,code,name)
select id,'ECON','Fixture economics' from public.universities where code='YONSEI' on conflict do nothing;
insert into public.terms (university_id,year,semester_code,status)
select id,2026,v.term,'planned' from public.universities cross join (values ('1'),('2')) v(term)
where code='YONSEI' on conflict do nothing;

insert into private.portal_collection_snapshots (resource_key,content_sha256,payload)
select 'live:yonsei:' || term || '|sinchon|ECO8001-' || section || '-00', repeat(hash,64),
  jsonb_build_object('source','yonsei_public_catalogue','source_sha256',repeat('a',64),
    'observed_at','2026-12-01T00:00:00Z','scope',jsonb_build_object('department','ECON'),
    'normalized',jsonb_build_object('status',status,'term',term,'campus','sinchon','course_code','ECO8001',
      'section_code',section,'lab_code','00','name',label,'credits','3','instructors','Fixture Professor',
      'meetings','[{"day":"월","periods":[1,2]}]'::jsonb,'rooms','["SYN101"]'::jsonb))
from (values ('2026-1','01','open','Earlier Name','1'),
             ('2026-2','01','cancelled','Current Name','2'),
             ('2026-2','02','open','Current Name','3')) a(term,section,status,label,hash);

select throws_ok($$select private.project_yonsei_catalogue(4,null,'[]')$$,'22023',
  'Unresolved official catalogue coverage or key','incomplete input aborts');
select throws_ok($$select private.project_yonsei_catalogue(3,null,jsonb_build_array(jsonb_build_object(
  'ref','H01','sha256',repeat('f',64),'rows','[{"source":"H01:R1C2","room":"SYN101","kind":"physical_seats","value":-1}]'::jsonb)))$$,
  '23514',null,'late failure rolls back catalogue and provenance');
select is((select count(*) from public.courses where course_code='ECO8001'),0::bigint,'rollback removes partial course');
select is((select count(*) from private.data_sources where checksum=repeat('a',64)),0::bigint,'rollback removes partial source');
select is(private.project_yonsei_catalogue(3,null,'[]')->>'section_changes','3','all section identities project');
select is(private.project_yonsei_catalogue(3,null,'[]')->>'section_changes','0','reprojection is idempotent');
select is((select count(*) from private.yonsei_section_sources),3::bigint,'exact sources linked');

select ok(not has_table_privilege('authenticated','private.yonsei_section_sources','SELECT')
    and not has_table_privilege('anon','private.room_capacity_observations','SELECT')
    and not has_table_privilege('anon','private.import_batches','SELECT'),'private rows cannot be read by client');
select ok(not has_function_privilege('authenticated','private.project_yonsei_catalogue(integer,jsonb,jsonb)','EXECUTE'),
  'student role cannot run importer');
set local role anon;
select is(jsonb_array_length(public.query_yonsei_catalogue('courses',search_text=>'Earlier Name')->'items'),1,
  'past name maps to one course');
select is(jsonb_array_length(public.query_yonsei_catalogue('sections',exact_code=>'ECO8001')->'items'),2,
  'recommendation pool excludes cancelled section only');
select is(jsonb_array_length(public.query_yonsei_catalogue('sections',exact_code=>'ECO8001',include_history=>true)->'items'),
  3,'history preserves cancellation and other term');
select is(jsonb_array_length(public.query_yonsei_catalogue('sections',academic_term=>'2026-2',campus_code=>'sinchon',
   instructor=>'Professor')->'items'),1,'term campus and professor combine on one section');
select is(public.query_yonsei_catalogue('sections')->'items'->0->>'syllabus_available','false','syllabus remains optional');
select is(public.query_yonsei_catalogue('sections')->>'registration_status','unknown','acquired term does not imply registration');
select ok(not ((public.query_yonsei_catalogue('sections')->'items'->0) ?| array['payload','source_id','content_sha256']),
  'safe projection excludes internal fields');
reset role;
insert into private.portal_collection_snapshots (resource_key,content_sha256,payload)
select resource_key,repeat('b',64),
  jsonb_set(jsonb_set(payload,'{observed_at}','"2026-12-02T00:00:00Z"'),'{normalized,status}','"cancelled"')
from private.portal_collection_snapshots where resource_key='live:yonsei:2026-2|sinchon|ECO8001-02-00';
select is(jsonb_array_length(public.query_yonsei_catalogue('sections',academic_term=>'2026-2')->'items'),0,
  'a new official cancellation immediately removes stale suggestion');

select * from finish();
rollback;
