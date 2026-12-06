-- Official catalogue observations can recur with the same content after a status change.
alter table private.portal_collection_snapshots
  add column source_observation_key text generated always as (
    case when payload->>'source' = 'yonsei_public_catalogue'
      then payload->>'observed_at' else '' end
  ) stored not null,
  drop constraint portal_collection_snapshots_pkey,
  add primary key (resource_key, content_sha256, source_observation_key);

create view private.latest_yonsei_catalogue_sections with (security_invoker = true) as
select resource_key, content_sha256, payload, source_observed_at
from (
  select resource_key, content_sha256, payload,
         source_observation_key::timestamptz as source_observed_at,
         rank() over (partition by resource_key order by source_observation_key::timestamptz desc) as recency
  from private.portal_collection_snapshots
  where payload->>'source' = 'yonsei_public_catalogue'
) versions
where recency = 1;

create view private.yonsei_open_catalogue_sections with (security_invoker = true) as
select resource_key, content_sha256, payload, source_observed_at
from (
  select latest.*, count(*) over (partition by resource_key) as version_count
  from private.latest_yonsei_catalogue_sections latest
) latest
where version_count = 1 and payload#>>'{normalized,status}' = 'open';

-- Old file observations remain available, but cannot supply an open alternative
-- when the latest official portal observation cancels the same exact section.
create or replace view private.catalog_open_observations with (security_invoker = true) as
select baseline.* from private.catalog_observations baseline
where normalized->>'status' = 'open'
  and (
    not exists (
      select 1 from private.latest_yonsei_catalogue_sections official
      where official.resource_key = 'live:yonsei:' || baseline.section_key
    )
    or exists (
      select 1 from private.yonsei_open_catalogue_sections official
      where official.resource_key = 'live:yonsei:' || baseline.section_key
    )
  );

revoke all on private.latest_yonsei_catalogue_sections, private.yonsei_open_catalogue_sections
  from public, anon, authenticated, service_role;
grant select on private.latest_yonsei_catalogue_sections, private.yonsei_open_catalogue_sections to service_role;
