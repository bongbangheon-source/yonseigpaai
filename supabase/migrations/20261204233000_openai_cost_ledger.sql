create table private.openai_prices (
  model text not null,
  version date not null,
  input_rate integer not null check (input_rate > 0),
  cache_rate integer not null check (cache_rate >= 0 and cache_rate <= input_rate),
  write_rate integer not null check (write_rate >= input_rate),
  output_rate integer not null check (output_rate > 0),
  primary key (model, version)
);

insert into private.openai_prices values
  ('gpt-6-luna', '2026-12-04', 100, 10, 125, 500),
  ('gpt-5.4-mini-2026-03-17', '2026-12-04', 750, 75, 750, 4500);

create table private.openai_limits (
  scope text primary key check (scope in ('final01_test', 'production')),
  enabled boolean not null default false,
  monthly_limit bigint not null check (monthly_limit > 0),
  lifetime_limit bigint check (lifetime_limit > 0),
  prior_spend bigint not null default 0 check (prior_spend >= 0),
  user_daily_limit bigint not null check (user_daily_limit > 0),
  user_daily_calls integer not null check (user_daily_calls > 0),
  concurrent_limit integer not null check (concurrent_limit > 0)
);

insert into private.openai_limits values ('final01_test', true, 1800000000, 1800000000, 0, 1800000000, 1000, 1);

create table private.openai_attempts (
  scope text not null references private.openai_limits(scope),
  request_id uuid not null,
  account_id uuid not null,
  fingerprint text not null check (fingerprint ~ '^[0-9a-f]{64}$'),
  model text not null,
  price_version date not null,
  created_at timestamptz not null,
  input_cap integer not null,
  output_cap integer not null,
  reserved bigint not null check (reserved > 0),
  charged bigint check (charged >= 0),
  state text not null check (state in ('pending', 'settled', 'unresolved', 'overrun')),
  input_count integer,
  cached_count integer,
  written_count integer,
  output_count integer,
  reasoning_count integer,
  primary key (scope, request_id),
  foreign key (model, price_version) references private.openai_prices(model, version)
);
create index openai_attempts_scope_time on private.openai_attempts(scope, created_at);
create index openai_attempts_owner_time on private.openai_attempts(scope, account_id, created_at);

alter table private.openai_prices enable row level security;
alter table private.openai_limits enable row level security;
alter table private.openai_attempts enable row level security;
revoke all on private.openai_prices, private.openai_limits, private.openai_attempts
  from public, anon, authenticated, service_role;

create function public.openai_reserve(budget_scope text, request_key uuid, account uuid,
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
  if not found or not policy.enabled or request_key is null or account is null or digest is null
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

create function public.openai_settle(budget_scope text, request_key uuid, account uuid,
  input_count integer, cached_count integer, written_count integer, output_count integer, reasoning_count integer)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
  entry private.openai_attempts%rowtype;
  rate private.openai_prices%rowtype;
  amount bigint;
  outcome text;
begin
  perform scope from private.openai_limits where scope=budget_scope for update;
  select * into entry from private.openai_attempts where scope=budget_scope
    and request_id=request_key and account_id=account;
  if not found then return jsonb_build_object('state','unavailable'); end if;
  if entry.state <> 'pending' then
    return jsonb_build_object('state',entry.state,'cost_nanos',coalesce(entry.charged,entry.reserved));
  end if;
  if input_count is null or cached_count is null or written_count is null or output_count is null
     or reasoning_count is null or least(input_count,cached_count,written_count,output_count,reasoning_count)<0
     or cached_count::bigint+written_count>input_count or reasoning_count>output_count then
    update private.openai_attempts set state='unresolved' where scope=budget_scope and request_id=request_key;
    return jsonb_build_object('state','unresolved','cost_nanos',entry.reserved);
  end if;
  select * into strict rate from private.openai_prices where model=entry.model and version=entry.price_version;
  amount := (input_count::bigint-cached_count-written_count)*rate.input_rate
    + cached_count::bigint*rate.cache_rate + written_count::bigint*rate.write_rate + output_count::bigint*rate.output_rate;
  outcome := case when input_count>entry.input_cap or output_count>entry.output_cap or amount>entry.reserved
    then 'overrun' else 'settled' end;
  update private.openai_attempts a set state=outcome,charged=amount,
    input_count=openai_settle.input_count,cached_count=openai_settle.cached_count,written_count=openai_settle.written_count,
    output_count=openai_settle.output_count,reasoning_count=openai_settle.reasoning_count
    where a.scope=budget_scope and a.request_id=request_key;
  return jsonb_build_object('state',outcome,'cost_nanos',amount);
end $$;

revoke all on function public.openai_reserve(text,uuid,uuid,text,text,date,integer,integer),
  public.openai_settle(text,uuid,uuid,integer,integer,integer,integer,integer) from public, anon, authenticated;
grant execute on function public.openai_reserve(text,uuid,uuid,text,text,date,integer,integer),
  public.openai_settle(text,uuid,uuid,integer,integer,integer,integer,integer) to service_role;
