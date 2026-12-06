-- Owned, term-specific observations entered by the student. No assumption is made for existing rows.
alter table public.student_profiles
  add column registration_facts jsonb check (
    registration_facts is null or (
      jsonb_typeof(registration_facts)='object'
      and (registration_facts->>'term') ~ '^20[0-9]{2}-[12]$'
      and (registration_facts - array['term','academic_status','enrolled_terms','over_term',
                                     'return_status','return_approved','transcript_complete'])='{}'::jsonb
      and length(registration_facts::text)<=600
    )
  );

insert into private.yonsei_registration_rules
  (rule_key,version,term,campus,department,phase,dimension,strength,state,condition,
   source_id,source_locator,source_url)
values ('econ-priority-return',1,'2026-2','sinchon','ECON','econ_priority','other','required','verified',
  '{"any":[{"fact":"return_status","eq":"continuing"},{"all":[{"fact":"return_status","eq":"returning"},'
  '{"fact":"return_approved","eq":true}]}]}'::jsonb,
  'ECON-474879','2026-07-13 · 주의사항 9 · 7월 복학신청 및 승인 범위',
  'https://economics.yonsei.ac.kr/economics/community/under_notice.do?articleNo=474879&mode=view')
on conflict do nothing;
