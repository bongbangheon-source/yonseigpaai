create table private.review_score_observations (
  id uuid primary key default gen_random_uuid(),
  source_id uuid not null references private.data_sources(id),
  permission_id uuid references private.collection_permissions(id),
  origin text not null check (origin in ('archive_d','archive_i','reviewed','synthetic')),
  source_revision text not null check (source_revision ~ '^[a-zA-Z0-9_.-]{1,80}$'),
  observation_key text not null check (observation_key ~ '^[a-f0-9]{64}$'),
  course_id uuid not null references public.courses(id),
  scope text not null check (scope in ('course','instructor','section')),
  instructor text check (length(instructor) between 1 and 100),
  section_id uuid references public.course_sections(id),
  verified boolean not null default false,
  observed_on date,
  review_term text check (review_term ~ '^(19|20)[0-9]{2}-[1-4]$'),
  metric text not null check (metric in ('rating','grade','teamwork','assignment')),
  scale text not null check (scale in ('stars_1_5','three_percent','archive_rate_20_100','normalized_0_100')),
  raw numeric[],
  mean numeric not null check (mean between 0 and 100),
  sample_count integer check (sample_count between 1 and 1000000),
  original_count integer check (original_count between sample_count and 1000000),
  deduplication text not null check (deduplication in ('not_applicable','conservative','review_verified')),
  created_at timestamptz not null default now(),
  unique (source_id, observation_key),
  check ((scope = 'course' and instructor is null and section_id is null)
      or (scope = 'instructor' and instructor is not null and section_id is null)
      or (scope = 'section' and instructor is not null and section_id is not null)),
  check (review_term is null or sample_count is not null),
  check (scale <> 'stars_1_5' or (review_term is null and cardinality(raw)=1 and raw[1] between 1 and 5
    and mean=raw[1]*20) is true),
  check (scale <> 'three_percent' or (review_term is null and cardinality(raw)=3
    and raw[1] between 0 and 100 and raw[2] between 0 and 100 and raw[3] between 0 and 100
    and raw[1]+raw[2]+raw[3] between 99 and 101
    and abs(mean-(100*raw[1]+50*raw[2])/nullif(raw[1]+raw[2]+raw[3],0)) < 0.00001) is true),
  check (scale <> 'archive_rate_20_100' or (metric='rating' and scope='course' and review_term is not null))
);
create index on private.review_score_observations (course_id, scope, observed_on desc);
alter table private.review_score_observations enable row level security;
revoke all on private.review_score_observations from public,anon,authenticated,service_role;

create function public.approved_review_evidence(available_until date, course_codes text[] default null)
returns jsonb language sql stable security definer set search_path = '' as $$
  select coalesce(pg_catalog.jsonb_agg(pg_catalog.to_jsonb(published)), '[]'::jsonb)
  from (
    select c.course_code as code, r.scope, r.instructor, r.section_id, r.observed_on, r.review_term, r.metric,
      r.scale, r.raw, r.mean, r.sample_count, r.original_count, r.origin, r.source_revision, r.deduplication
    from private.review_score_observations r
    join public.courses c on c.id=r.course_id
    join public.universities u on u.id=c.university_id and u.code='YONSEI'
    join private.data_sources s on s.id=r.source_id
    join private.collection_permissions p on p.id=r.permission_id
    left join private.yonsei_integrated_sections section on section.id=r.section_id and section.course_id=c.id
    where r.verified and c.validation_status='verified'
      and s.evidence_status='verified' and s.permission_scope @> '{"recommendation_service":true}'
      and p.status='approved' and p.approved_at <= pg_catalog.now()
      and (p.expires_at is null or p.expires_at > pg_catalog.now())
      and p.allowed_scopes @> '{"recommendation_service":true}'
      and (r.scope <> 'section' or (section.status='open' and section.is_current))
      and r.scale <> 'archive_rate_20_100'
      and r.observed_on <= least(available_until, current_date)
      and (course_codes is null or (cardinality(course_codes) <= 200 and c.course_code=any(course_codes)))
    order by c.course_code, r.scope, r.observed_on desc, r.source_revision, r.metric, r.review_term
    limit 10000
  ) published
$$;
revoke all on function public.approved_review_evidence(date,text[]) from public,anon,authenticated,service_role;
grant execute on function public.approved_review_evidence(date,text[]) to anon,authenticated;

create table public.student_review_preferences (
  profile_id uuid primary key,
  user_id uuid not null default auth.uid(),
  rating numeric not null check (rating between 0 and 1000),
  grade numeric not null check (grade between 0 and 1000),
  teamwork numeric not null check (teamwork between 0 and 1000),
  assignment numeric not null check (assignment between 0 and 1000),
  foreign key (profile_id,user_id) references public.student_profiles(id,user_id) on delete cascade,
  check (rating+grade+teamwork+assignment > 0)
);
alter table public.student_review_preferences enable row level security;
revoke all on public.student_review_preferences from public,anon,authenticated,service_role;
grant select on public.student_review_preferences to authenticated;
grant insert (profile_id,rating,grade,teamwork,assignment),
      update (rating,grade,teamwork,assignment) on public.student_review_preferences to authenticated;
create policy owner_review_preference_read on public.student_review_preferences for select to authenticated
  using ((select auth.uid())=user_id);
create policy owner_review_preference_save on public.student_review_preferences for insert to authenticated
  with check ((select auth.uid())=user_id and exists (select 1 from public.student_profiles p
    where p.id=profile_id and p.user_id=(select auth.uid())));
create policy owner_review_preference_edit on public.student_review_preferences for update to authenticated
  using ((select auth.uid())=user_id) with check ((select auth.uid())=user_id);
