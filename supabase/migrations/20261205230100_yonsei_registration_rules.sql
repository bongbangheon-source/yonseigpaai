-- Public evidence only. Student facts remain behind the existing owner policies.
create table private.yonsei_registration_rules (
  rule_key text not null,
  version int not null check (version > 0),
  term text not null check (term ~ '^20[0-9]{2}-[12]$'),
  campus text not null check (campus in ('sinchon','international')),
  department text not null,
  phase text,
  section_key text check (section_key ~ '^[A-Z]{3}[0-9]{4}-[0-9]{2}-[0-9]{2}$'),
  syllabus_hash text check (syllabus_hash is null or (syllabus_hash ~ '^[0-9a-f]{64}$' and section_key is not null)),
  dimension text not null check (dimension in ('year','major','other','prerequisites')),
  strength text not null check (strength in ('required','recommended','reference')),
  state text not null check (state in ('verified','unknown','conflicting','superseded')),
  condition jsonb not null check (jsonb_typeof(condition) in ('object','boolean')),
  covers boolean not null default false,
  failure text,
  source_id text not null,
  source_locator text not null,
  source_url text check (source_url ~ '^https://([a-z0-9-]+\.)*yonsei\.ac\.kr/'),
  source_hash text check (source_hash ~ '^[0-9a-f]{64}$'),
  primary key (rule_key, version),
  check (phase is not null or section_key is not null),
  check (not covers or (state='verified' and strength='required'))
);
create index yonsei_registration_rules_scope
  on private.yonsei_registration_rules (term,campus,department,section_key)
  where state <> 'superseded';
alter table private.yonsei_registration_rules enable row level security;
revoke all on private.yonsei_registration_rules from public, anon, authenticated, service_role;

-- Publish a syllabus assertion only when the exact source PDF is attached to its section.
insert into private.yonsei_registration_rules
  (rule_key,version,term,campus,department,section_key,syllabus_hash,dimension,strength,state,
   condition,covers,failure,source_id,source_locator,source_hash)
select rule_key,1,'2026-2','sinchon','ECON',section_key,source_hash,'prerequisites',
  strength,state,condition,covers,failure,source_id,locator,source_hash
from (values
  ('c04-required','C04','C04 PDF 3쪽 · A01','cbd4ddf461336ea34ccfa183d4c00234a3774a7c9fa6e1690a4ca569e589f5e1',
    'ECO2102-03-00','required','verified','{"fact":"completed","has":"ECO1103"}'::jsonb,true,'prerequisite_missing'),
  ('c04-math-recommended','C04','C04 PDF 2–3쪽','cbd4ddf461336ea34ccfa183d4c00234a3774a7c9fa6e1690a4ca569e589f5e1',
    'ECO2102-03-00','recommended','verified','true'::jsonb,false,null),
  ('c05-micro-recommended','C05','C05 PDF 2쪽','67e46d6574e69a7f8b2d35e623c9d3ca3cc15c2a72649fbf578bb46db09fcf3e',
    'ECO3101-03-00','recommended','verified','true'::jsonb,false,null),
  ('c06-unresolved-subjects','C06','C06 PDF 2쪽 · 필수 과목의 정확한 인정 코드 및 대체 범위 미확인',
    '0fb2a2c68f6d44a556497e7270e6741032f15cb05bea085155ee0332950dfd7b',
    'ECO3104-01-00','required','unknown','false'::jsonb,false,null),
  ('c06-theory-recommended','C06','C06 PDF 2쪽','0fb2a2c68f6d44a556497e7270e6741032f15cb05bea085155ee0332950dfd7b',
    'ECO3104-01-00','recommended','verified','true'::jsonb,false,null),
  ('c07-required','C07','C07 PDF 2쪽 · A01','e1dee1405de3d18a9674575c3de73607d826beff297b458b9eae5f9ad60ebb5d',
    'ECO3106-02-00','required','verified','{"fact":"completed","has":"ECO2102"}'::jsonb,true,'prerequisite_missing'),
  ('c07-econometrics-recommended','C07','C07 PDF 2쪽','e1dee1405de3d18a9674575c3de73607d826beff297b458b9eae5f9ad60ebb5d',
    'ECO3106-02-00','recommended','verified','true'::jsonb,false,null),
  ('c09-theory-recommended','C09','C09 PDF 2쪽','aec727505a3b6e5468e9165e8c9aeb21da98776a8fb256314beca1ac76bf6bf4',
    'ECO3134-01-00','recommended','verified','true'::jsonb,false,null),
  ('c10-required','C10','C10 PDF 3쪽 · A01','7259f36c4f69d5b4c0ac745c33ad8beec660c87f4f375410afae7415ecbf1ecd',
    'ECO4126-01-00','required','verified','{"fact":"completed","has":"ECO3119"}'::jsonb,true,'prerequisite_missing')
) as evidence(rule_key,source_id,locator,source_hash,section_key,strength,state,condition,covers,failure)
on conflict do nothing;

insert into private.yonsei_registration_rules
  (rule_key,version,term,campus,department,phase,dimension,strength,state,condition,
   source_id,source_locator,source_url)
select key,1,'2026-2','sinchon','ECON','econ_priority',dimension,'required','verified',condition,
  'ECON-474879','2026-07-13 · ' || locator,
  'https://economics.yonsei.ac.kr/economics/community/under_notice.do?articleNo=474879&mode=view'
from (values
 ('econ-priority-major','major','{"fact":"primary_major","eq":"ECON"}'::jsonb,'대상 및 주의사항 7'),
 ('econ-priority-year','year','{"any":[{"fact":"year","in":[3,4]},{"fact":"over_term","eq":true}]}'::jsonb,'대상 및 제출일시'),
 ('econ-priority-course-level','other','{"fact":"level","in":[3,4]}'::jsonb,'주의사항 6'),
 ('econ-priority-uic','other','{"fact":"uic_first","eq":false}'::jsonb,'주의사항 6, 15'),
 ('econ-priority-retake','other','{"fact":"is_retake","eq":false}'::jsonb,'주의사항 4')
) as evidence(key,dimension,condition,locator)
on conflict do nothing;

insert into private.yonsei_registration_rules
  (rule_key,version,term,campus,department,phase,dimension,strength,state,condition,
   failure,source_id,source_locator,source_url)
values
 ('2026-2-regular-year',1,'2026-2','sinchon','ECON','general_mileage','year','required','verified',
  '{"fact":"year","gte":2}','year_restriction','REG-943624','2026-07-13 · 수강신청 일정',
  'https://yonsei.ac.kr/bbs/sc/58/943624/artclView.do'),
 ('2026-2-separate-first-year',1,'2026-2','sinchon','ECON','freshman_separate','year','required','verified',
  '{"fact":"year","eq":1}','year_restriction','REG-943624','2026-07-13 · 수강신청 일정',
  'https://yonsei.ac.kr/bbs/sc/58/943624/artclView.do')
on conflict do nothing;

-- Preserve the existing bounded and privacy-filtered catalogue projection as the base.
alter function public.query_yonsei_catalogue(text,text,text,text,text,text,text,numeric,integer,boolean,integer,integer)
  set schema private;
revoke all on function private.query_yonsei_catalogue(text,text,text,text,text,text,text,numeric,integer,boolean,integer,integer)
  from public, anon, authenticated, service_role;

create function public.query_yonsei_catalogue(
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
    select coalesce(jsonb_agg(item || jsonb_build_object('registration_rules',rules.body) order by sequence),'[]')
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
  ));
end;
$$;
revoke all on function public.query_yonsei_catalogue(text,text,text,text,text,text,text,numeric,integer,boolean,integer,integer)
  from public, anon, authenticated, service_role;
grant execute on function public.query_yonsei_catalogue(text,text,text,text,text,text,text,numeric,integer,boolean,integer,integer)
  to anon, authenticated;
