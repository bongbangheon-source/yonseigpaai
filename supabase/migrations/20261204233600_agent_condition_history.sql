alter table public.agent_sessions
  add column baseline_context jsonb
    check (jsonb_typeof(baseline_context)='object' and octet_length(baseline_context::text)<=4096),
  add column prior_context jsonb
    check (jsonb_typeof(prior_context)='object' and octet_length(prior_context::text)<=4096);

grant update (baseline_context,prior_context) on public.agent_sessions to authenticated;
