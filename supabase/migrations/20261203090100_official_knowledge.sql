create table private.academic_knowledge (
  id text not null check (id ~ '^[a-f0-9]{64}$'),
  evidence_key text not null,
  source_code text not null check (source_code ~ '^(A(0[1-9]|1[0-3])|C(0[1-9]|1[01])|G0[12]|H0[1-3]|PORTAL)$'),
  source_kind text not null check (source_kind in ('rules','course','offering','syllabus','registration','facility')),
  source_url text check (source_url ~ '^https://([a-z0-9-]+\.)*yonsei\.ac\.kr(/|$)'),
  title text not null,
  locator text not null,
  fact text not null check (length(fact) between 1 and 1000),
  source_sha256 text not null check (source_sha256 ~ '^[a-f0-9]{64}$'),
  text_sha256 text not null check (text_sha256 ~ '^[a-f0-9]{64}$'),
  metadata jsonb not null default '{}',
  status text not null check (status in ('VERIFIED','ADOPTED','CONFLICT','UNVERIFIED')),
  model text not null check (model = 'e5-small-614241f6-v1'),
  embedding extensions.vector(384) not null check (extensions.vector_norm(embedding) > 0),
  current boolean not null default true,
  indexed_at timestamptz not null default statement_timestamp(),
  primary key (id, model)
);
create unique index academic_knowledge_current on private.academic_knowledge (evidence_key, model) where current;
create index academic_knowledge_scope on private.academic_knowledge (source_kind, (metadata->>'course'), (metadata->>'term')) where current;
alter table private.academic_knowledge enable row level security;
revoke all on private.academic_knowledge from public, anon, authenticated, service_role;

create function public.search_academic_knowledge(
  words text[], method text, input_model text, query_vector extensions.vector,
  requested_kind text default null, course text default null, academic_term text default null,
  cohort integer default null, route text default null, campus text default null,
  result_limit integer default 5
) returns table (id text, evidence_key text, source_code text, source_kind text, source_url text, title text,
                 locator text, fact text, metadata jsonb, status text, score double precision)
language plpgsql stable security definer set search_path = '' as $$
begin
  if method is null or method not in ('lexical','vector','hybrid')
    or result_limit is null or result_limit not between 1 and 20
    or coalesce(cardinality(words), 0) > 35 or exists(select 1 from unnest(words) w where length(w) not between 2 and 35)
    or (method <> 'lexical' and (input_model is distinct from 'e5-small-614241f6-v1'
      or extensions.vector_dims(query_vector) is distinct from 384 or extensions.vector_norm(query_vector) = 0))
  then raise sqlstate '22023'; end if;
  return query
  with matched as materialized (
    select d.* from private.academic_knowledge d
    where d.current and (requested_kind is null or d.source_kind = requested_kind)
      and (course is null or d.metadata->>'course' = course)
      and (academic_term is null or d.metadata->>'term' = academic_term)
      and (campus is null or d.metadata->>'campus' = campus)
      and (d.source_kind <> 'rules' or (
        (d.metadata->>'route') = route and cohort between (d.metadata->>'first')::integer and (d.metadata->>'last')::integer))
      and coalesce(d.metadata->>'availability','') <> 'cancelled'
  ), hits as (
    select m.id, sum(
      (case when strpos(lower(m.title), w) > 0 then 2.0 else 0.0 end) +
      (case when strpos(lower(m.fact), w) > 0 then 1.0 else 0.0 end)
    ) as relevance
    from matched m cross join unnest(words) w where method <> 'vector'
    group by m.id
  ), lexical as (
    select h.id, row_number() over(order by h.relevance desc, h.id) as rank
    from hits h where h.relevance > 0 order by h.relevance desc, h.id limit 30
  ), dense as (
    select d.id, row_number() over (order by d.embedding operator(extensions.<=>) query_vector, d.id) as rank
    from matched d where method <> 'lexical' and d.model = input_model
    order by d.embedding operator(extensions.<=>) query_vector, d.id limit 30
  ), ranked as (
    select coalesce(l.id,v.id) as id, (coalesce(1.0/(30+l.rank),0) + coalesce(1.0/(30+v.rank),0))::double precision as score
    from lexical l full join dense v on v.id=l.id
  )
  select m.id,m.evidence_key,m.source_code,m.source_kind,m.source_url,m.title,m.locator,m.fact,m.metadata,m.status,r.score
    from ranked r join matched m on m.id=r.id order by r.score desc,m.id limit result_limit;
end;
$$;
revoke all on function public.search_academic_knowledge(text[],text,text,extensions.vector,text,text,text,integer,text,text,integer)
  from public, anon, authenticated, service_role;
grant execute on function public.search_academic_knowledge(text[],text,text,extensions.vector,text,text,text,integer,text,text,integer)
  to authenticated;

create table public.agent_sessions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  profile_id uuid,
  context jsonb not null default '{}' check (jsonb_typeof(context)='object' and octet_length(context::text) <= 4096),
  revision integer not null default 0 check (revision >= 0),
  created_at timestamptz not null default statement_timestamp(),
  foreign key (profile_id,user_id) references public.student_profiles(id,user_id) on delete cascade
);
alter table public.agent_sessions enable row level security;
create policy agent_sessions_owner on public.agent_sessions for all to authenticated
using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
create index agent_sessions_owner_idx on public.agent_sessions(user_id, created_at desc);
revoke all on public.agent_sessions from public, anon, authenticated, service_role;
grant select, delete on public.agent_sessions to authenticated;
grant insert (profile_id) on public.agent_sessions to authenticated;
grant update (context,revision) on public.agent_sessions to authenticated;
