-- Public clock for cache coherence; catalogue content and private identities are unchanged.
alter table private.roadmap_evidence_clock add column instance_id uuid not null default gen_random_uuid();

do $$
declare
  relation regclass;
begin
  foreach relation in array array['public.universities','private.yonsei_exchange_offerings',
      'private.yonsei_curriculum_observations','private.yonsei_registration_rules']::regclass[]
  loop
    execute format('create trigger roadmap_evidence_revision after insert or update or delete or truncate on %s
      for each statement execute function private.advance_roadmap_evidence_clock()', relation);
  end loop;
end;
$$;

create function public.yonsei_roadmap_catalogue_epoch()
returns text language sql stable security definer set search_path = ''
as $$
  select instance_id::text || ':' || revision::text from private.roadmap_evidence_clock where singleton
$$;
revoke all on function public.yonsei_roadmap_catalogue_epoch() from public,anon,authenticated,service_role;
grant execute on function public.yonsei_roadmap_catalogue_epoch() to anon,authenticated;
