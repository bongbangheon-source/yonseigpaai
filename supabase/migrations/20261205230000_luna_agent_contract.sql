create or replace function public.openai_reserve(budget_scope text, request_key uuid, account uuid,
  digest text, model_id text, price_date date, max_input integer, max_output integer)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
  policy private.openai_limits%rowtype;
  rate private.openai_prices%rowtype;
  now_at timestamptz := clock_timestamp();
  day_start timestamptz := date_trunc('day', now_at, 'UTC');
  month_start timestamptz := date_trunc('month', now_at, 'UTC');
  maximum bigint;
  monthly bigint;
  lifetime bigint;
  user_spent bigint;
  user_calls bigint;
  running bigint;
begin
  select * into policy from private.openai_limits where scope=budget_scope for update;
  if not found or not policy.enabled or model_id is distinct from 'gpt-6-luna' or request_key is null or account is null or digest is null
      or digest !~ '^[0-9a-f]{64}$' or max_input is null or max_output is null
      or max_input not between 1 and 4096 or max_output not between 16 and 512 then
    return jsonb_build_object('state','unavailable');
  end if;
  if exists(select from private.openai_attempts where scope=budget_scope and (request_id=request_key
          or (account_id=account and fingerprint=digest and state='pending'))) then
    return jsonb_build_object('state','duplicate');
  end if;
  if exists(select from private.openai_attempts where scope=budget_scope and
      (state in ('unresolved','overrun') or state='pending' and created_at < now_at - interval '2 minutes')) then
    return jsonb_build_object('state','uncertain');
  end if;
  select * into rate from private.openai_prices where model=model_id and version=price_date;
  if not found or exists(select from private.openai_prices where model=model_id and version>price_date) then
    return jsonb_build_object('state','price_unavailable');
  end if;
  maximum := max_input::bigint * rate.write_rate + max_output::bigint * rate.output_rate;
  select coalesce(sum(coalesce(charged,reserved)) filter(where created_at>=month_start),0),
         coalesce(sum(coalesce(charged,reserved)),0),
         coalesce(sum(coalesce(charged,reserved)) filter(where created_at>=day_start and account_id=account),0),
         count(*) filter(where created_at>=day_start and account_id=account),
         count(*) filter(where state='pending')
    into monthly,lifetime,user_spent,user_calls,running from private.openai_attempts where scope=budget_scope;
  if monthly + maximum > policy.monthly_limit
     or lifetime + maximum + policy.prior_spend > policy.lifetime_limit
     or user_spent + maximum > policy.user_daily_limit or user_calls >= policy.user_daily_calls then
    return jsonb_build_object('state','limit');
  end if;
  if running >= policy.concurrent_limit then
    return jsonb_build_object('state','busy');
  end if;
  insert into private.openai_attempts(scope,request_id,account_id,fingerprint,model,price_version,created_at,
      input_cap,output_cap,reserved,state)
  values(budget_scope,request_key,account,digest,model_id,price_date,now_at,max_input,max_output,maximum,'pending');
  return jsonb_build_object('state','reserved','reserved_nanos',maximum);
end $$;

alter table public.agent_sessions
  add column older_context jsonb
    check (jsonb_typeof(older_context)='object' and octet_length(older_context::text)<=4096),
  add column recent_request_ids uuid[] not null default '{}'
    check (cardinality(recent_request_ids)<=16);

grant update (older_context,recent_request_ids) on public.agent_sessions to authenticated;
