create table private.course_search_documents (
  id uuid primary key default gen_random_uuid(),
  section_id uuid not null references public.course_sections(id),
  source_id uuid not null references private.data_sources(id),
  topic text not null check (topic ~ '^[a-z_]{1,32}$'),
  embedding_model text not null check (embedding_model = 'lexical-fixture-16-v1'),
  embedding extensions.vector(16) not null check (extensions.vector_norm(embedding) > 0),
  safe_summary text not null check (length(safe_summary) between 1 and 300),
  content_hash text not null check (content_hash ~ '^[a-f0-9]{64}$'),
  observed_at timestamptz not null,
  permission_id uuid references private.collection_permissions(id),
  mapping_id uuid references private.external_course_mapping_events(event_id),
  unique (section_id, source_id, topic, embedding_model, content_hash)
);
create index on private.course_search_documents (section_id, topic);
alter table private.course_search_documents enable row level security;
revoke all on private.course_search_documents from public, anon, authenticated, service_role;
grant select, insert, delete on private.course_search_documents to service_role;

create function private.search_course_fixtures(
  input_vector extensions.vector, input_model text, institution uuid, academic_term uuid,
  requested_topic text default null, requested_limit integer default 5
) returns table (
  id uuid, section_id uuid, topic text, observed_at timestamptz, source_id uuid, safe_summary text, similarity double precision
) language plpgsql stable security invoker set search_path = '' as $$
begin
  if input_model is distinct from 'lexical-fixture-16-v1'
      or extensions.vector_dims(input_vector) is distinct from 16
      or extensions.vector_norm(input_vector) = 0
      or requested_limit is null or requested_limit not between 1 and 25 then raise sqlstate '22023'; end if;
  return query select doc.id, doc.section_id, doc.topic, doc.observed_at, doc.source_id, doc.safe_summary,
    1 - (doc.embedding operator(extensions.<=>) input_vector)
    from private.course_search_documents doc
    join public.course_sections section on section.id = doc.section_id
    join private.data_sources source on source.id = doc.source_id
    where section.university_id = institution and section.term_id = academic_term and section.status = 'open'
      and section.validation_status = 'verified' and doc.embedding_model = input_model
      and source.source_type = 'synthetic'
      and (requested_topic is null or doc.topic = requested_topic)
      and doc.safe_summary !~* '(ignore.*instructions|system\s*prompt|이전.{0,20}지시.{0,10}무시|@|https?://)'
      and (doc.permission_id is null or exists (
        select 1 from private.collection_permissions permission where permission.id = doc.permission_id
          and permission.status = 'approved' and permission.approved_at <= statement_timestamp()
          and (permission.expires_at is null or permission.expires_at > statement_timestamp())
          and permission.allowed_scopes @> '{"course_search":true}'::jsonb))
      and (doc.mapping_id is null or exists (
        select 1 from private.approved_external_course_mappings mapping
          where mapping.event_id = doc.mapping_id and mapping.university_id = institution
            and mapping.course_id = section.course_id and (mapping.section_id is null or mapping.section_id = section.id)))
      and (doc.embedding operator(extensions.<=>) input_vector) < 1
    order by doc.embedding operator(extensions.<=>) input_vector, doc.id
    limit requested_limit;
end;
$$;
revoke all on function private.search_course_fixtures(extensions.vector,text,uuid,uuid,text,integer)
  from public, anon, authenticated, service_role;
grant execute on function private.search_course_fixtures(extensions.vector,text,uuid,uuid,text,integer)
  to service_role;
