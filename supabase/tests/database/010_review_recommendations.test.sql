begin;
create extension if not exists pgtap with schema extensions;
set local search_path=public,extensions;
select plan(14);

insert into auth.users (id,email) values
 ('d7000000-0000-4000-8000-000000000001','weights-a@example.invalid'),
 ('d7000000-0000-4000-8000-000000000002','weights-b@example.invalid');
insert into public.student_profiles (id,user_id,university_id,admission_year,major_type) values
 ('d7010000-0000-4000-8000-000000000001','d7000000-0000-4000-8000-000000000001',
  '20000000-0000-4000-8000-000000000001',2025,'single'),
 ('d7010000-0000-4000-8000-000000000002','d7000000-0000-4000-8000-000000000002',
  '20000000-0000-4000-8000-000000000001',2025,'single');
insert into private.data_sources (id,source_type,title,uri_or_local_ref,evidence_status,permission_scope) values
 ('d7020000-0000-4000-8000-000000000001','synthetic','Fixture','private-location','verified',
  '{"recommendation_service":true}');
insert into private.collection_permissions (id,provider,allowed_scopes,status,approved_at,evidence_ref) values
 ('d7030000-0000-4000-8000-000000000001','synthetic','{"recommendation_service":true}',
  'approved','2024-01-01','private-approval');
insert into public.universities (code,name,country,timezone)
 values ('YONSEI','Yonsei test identity','KR','Asia/Seoul') on conflict (code) do nothing;
insert into public.courses (id,university_id,catalog_namespace,course_code,name_ko,source_id,observed_at,validation_status) values
 ('d7040000-0000-4000-8000-000000000001',(select id from public.universities where code='YONSEI'),'YONSEI','ECO7999','Fixture',
  'd7020000-0000-4000-8000-000000000001','2024-01-01','verified');

insert into private.review_score_observations
 (source_id,permission_id,origin,source_revision,observation_key,course_id,scope,verified,observed_on,
   metric,scale,raw,mean,sample_count,deduplication)
values
 ('d7020000-0000-4000-8000-000000000001','d7030000-0000-4000-8000-000000000001','synthetic','fixture',repeat('a',64),
  'd7040000-0000-4000-8000-000000000001','course',true,'2024-07-01','rating','stars_1_5',array[4],80,30,'not_applicable'),
 ('d7020000-0000-4000-8000-000000000001',null,'synthetic','fixture',repeat('b',64),
  'd7040000-0000-4000-8000-000000000001','course',true,'2024-06-01','rating','stars_1_5',array[2],40,30,'not_applicable');
insert into private.review_score_observations
 (source_id,permission_id,origin,source_revision,observation_key,course_id,scope,verified,observed_on,
   metric,scale,raw,mean,sample_count,deduplication)
select source_id,permission_id,origin,source_revision,observation_key,course_id,scope,verified,observed_on,
   metric,scale,raw,mean,sample_count,deduplication from private.review_score_observations
on conflict(source_id,observation_key) do nothing;
select is((select count(*) from private.review_score_observations),2::bigint,'replay keeps two observations');
select throws_ok($bad$insert into private.review_score_observations
 (source_id,origin,source_revision,observation_key,course_id,scope,metric,scale,raw,mean,deduplication)
 values ('d7020000-0000-4000-8000-000000000001','synthetic','fixture',repeat('d',64),
 'd7040000-0000-4000-8000-000000000001','course','rating','stars_1_5',array[6],100,'not_applicable')$bad$,
 '23514',null,'malformed rating refused');
select is((select count(*) from private.review_score_observations),2::bigint,'failed transaction contributes no row');
select ok(not has_table_privilege('anon','public.student_review_preferences','select'),'anonymous cannot read weights');
select ok(not has_table_privilege('authenticated','private.review_score_observations','select'),'scores table stays private');
select ok(not has_column_privilege('authenticated','public.student_review_preferences','user_id','insert'),
 'client cannot assign an owner');
set local role anon;
select is(jsonb_array_length(public.approved_review_evidence('2024-12-01',array['ECO7999'])),1,
 'projection includes exactly one authorized observation');
select is(jsonb_array_length(public.approved_review_evidence('2024-06-30',null)),0,'future observation excluded');
select ok(public.approved_review_evidence('2024-12-01',null)::text not like '%private-%',
 'projection strips local source and approval evidence references');
reset role;
set local role authenticated;
set local request.jwt.claim.sub='d7000000-0000-4000-8000-000000000001';
select is(public.save_student_review_weights('d7010000-0000-4000-8000-000000000001',40,30,20,10)->>'rating','40',
 'owner can save weights');
select is(public.save_student_review_weights('d7010000-0000-4000-8000-000000000001',60,20,10,10)->>'rating','60',
 'owner can update atomically');
select throws_ok($bad$select public.save_student_review_weights('d7010000-0000-4000-8000-000000000001',0,0,0,0)$bad$,
 '23514',null,'zero weights rejected');
set local request.jwt.claim.sub='d7000000-0000-4000-8000-000000000002';
select is((select count(*) from public.student_review_preferences),0::bigint,'another user sees no weights');
select throws_ok($bad$select public.save_student_review_weights('d7010000-0000-4000-8000-000000000001',60,20,10,10)$bad$,
 '42501',null,'another user cannot write those weights');
reset role;
select * from finish();
rollback;
