begin;
create extension if not exists pgtap with schema extensions;
set local search_path=public,extensions;
select plan(13);
insert into auth.users(id,email) values
 ('d9000000-0000-4000-8000-000000000001','chat-a@example.invalid'),
 ('d9000000-0000-4000-8000-000000000002','chat-b@example.invalid');
insert into private.academic_knowledge
(id,evidence_key,source_code,source_kind,title,locator,fact,source_sha256,text_sha256,metadata,status,model,embedding)
values
 (repeat('a',64),'rules-a','A13','rules','economics elective','sheet 2 D9','elective requirement',repeat('a',64),
  repeat('a',64),'{"route":"minor","first":2023,"last":2024}', 'ADOPTED','e5-small-614241f6-v1',
  array_fill(1::real,array[384])::vector),
 (repeat('b',64),'cancelled','PORTAL','offering','ECO9999 cancelled','2026-2','ECO9999',repeat('b',64),
  repeat('b',64),'{"course":"ECO9999","term":"2026-2","availability":"cancelled"}', 'VERIFIED','e5-small-614241f6-v1',
  array_fill(1::real,array[384])::vector);
select ok(not has_table_privilege('authenticated','private.academic_knowledge','select'),'index storage private');
select ok(not has_function_privilege('anon',
  'public.search_academic_knowledge(text[],text,text,extensions.vector,text,text,text,integer,text,text,integer)','execute'),
  'anonymous search blocked');
select ok(not has_table_privilege('anon','public.agent_sessions','select'),'anonymous sessions blocked');
select throws_ok($q$update private.academic_knowledge set source_code='B01'$q$,
 '23514',null,'common index rejects personal sources');
select throws_ok($q$update private.academic_knowledge set model='synthetic'$q$,
 '23514',null,'common index rejects synthetic vectors');
set local role authenticated;
set local request.jwt.claim.sub='d9000000-0000-4000-8000-000000000001';
select lives_ok($q$insert into public.agent_sessions(profile_id) values(null)$q$,'owner can create session');
select is((select count(*) from public.agent_sessions),1::bigint,'owner reads own session');
select is((select count(*) from public.search_academic_knowledge(array['elective'],'hybrid','e5-small-614241f6-v1',
 array_fill(1::real,array[384])::vector, 'rules',null,null,2024,'minor')),1::bigint,'scope match returns evidence');
select is((select count(*) from public.search_academic_knowledge(array['elective'],'lexical',null,null,
 'rules',null,null,2025,'minor')),0::bigint,'incorrect cohort excluded');
select is((select count(*) from public.search_academic_knowledge(array['eco9999'],'lexical',null,null,
 'offering','ECO9999','2026-2')),0::bigint,'cancelled section excluded');
select throws_ok($q$select * from public.search_academic_knowledge(array['elective'],'vector','e5-small-614241f6-v1',
 array[1,2]::vector)$q$,'22023',null,'wrong vector dimension rejected');
set local request.jwt.claim.sub='d9000000-0000-4000-8000-000000000002';
select is((select count(*) from public.agent_sessions),0::bigint,'another user cannot read session');
with removed as (delete from public.agent_sessions returning id) select is((select count(*) from removed),
 0::bigint,'another user cannot delete session');
reset role;
select * from finish();
rollback;
