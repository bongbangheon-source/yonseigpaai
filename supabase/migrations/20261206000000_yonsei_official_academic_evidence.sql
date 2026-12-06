-- Official course identity records are server-written and scoped to academic terms.
create table private.yonsei_course_equivalences (
  original text not null check (original ~ '^[A-Z]{2,8}[0-9]{3,6}$'),
  replacement text not null check (replacement ~ '^[A-Z]{2,8}[0-9]{3,6}$'),
  from_term text not null check (from_term ~ '^20[0-9]{2}-[1-4]$'),
  through_term text check (through_term ~ '^20[0-9]{2}-[1-4]$'),
  retake boolean not null,
  status text not null check (status in ('VERIFIED','UNVERIFIED','CONFLICT')),
  source text not null check (length(source) between 1 and 250),
  source_sha256 text not null check (source_sha256 ~ '^[0-9a-f]{64}$'),
  primary key (original,replacement,from_term,source_sha256),
  check (original <> replacement)
);
alter table private.yonsei_course_equivalences enable row level security;
revoke all on private.yonsei_course_equivalences from public, anon, authenticated, service_role;

create function public.yonsei_course_equivalences(course_codes text[])
returns table(original text,replacement text,from_term text,through_term text,retake boolean,status text,source text)
language sql stable security definer set search_path = '' as $$
  select e.original,e.replacement,e.from_term,e.through_term,e.retake,
         case when count(*) over (partition by e.original,e.replacement,e.from_term) > 1
              then 'CONFLICT' else e.status end,
         e.source
  from private.yonsei_course_equivalences e
  where e.original=any(course_codes) or e.replacement=any(course_codes)
  order by e.original,e.replacement,e.from_term,e.source,e.source_sha256
$$;
revoke all on function public.yonsei_course_equivalences(text[]) from public, anon, authenticated, service_role;
grant execute on function public.yonsei_course_equivalences(text[]) to authenticated;

alter table public.student_records add column retake_mode text
  check (retake_mode in ('counted','exception'));
alter table public.student_records add column previous_grade_finalized boolean;
