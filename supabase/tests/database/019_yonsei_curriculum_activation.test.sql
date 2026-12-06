begin;
select plan(4);
create temporary table baseline_curriculum as select public.yonsei_roadmap_manifest() as value;
insert into private.yonsei_curriculum_observations(academic_year,course_code,observation,verified)
values (2025,'ZZZ1001','{"year":2025,"code":"ZZZ1001","source_id":"synthetic"}',false);
select is((select count(*) from public.yonsei_curriculum_for_codes(array['ZZZ1001'])),0::bigint,
  'Inactive evidence is excluded from the owned curriculum lookup');
select is(public.yonsei_roadmap_manifest(),(select value from baseline_curriculum),
  'Preserving inactive observations does not change the active manifest');
update private.yonsei_curriculum_observations set verified=true
where academic_year=2025 and course_code='ZZZ1001';
select is((select count(*) from public.yonsei_curriculum_for_codes(array['ZZZ1001'])),1::bigint,
  'Verified evidence is visible to the scoped curriculum lookup');
select is((public.yonsei_roadmap_manifest()->>'curriculum')::integer,
  (select (value->>'curriculum')::integer+1 from baseline_curriculum),
  'Verification changes the active row count');
select * from finish();
rollback;
