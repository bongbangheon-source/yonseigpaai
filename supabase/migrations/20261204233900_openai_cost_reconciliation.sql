alter table private.openai_attempts add column receipt_hash text
  check (receipt_hash ~ '^[0-9a-f]{64}$');

-- A DB operator supplies totals from a verified, off-ledger provider receipt.
-- A stale hold is never released merely because its timer elapsed.
create function private.reconcile_openai_attempt(budget_scope text, request_key uuid, receipt text,
  billed_input integer, billed_cache integer, billed_cache_write integer, billed_output integer, billed_reasoning integer)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  entry private.openai_attempts%rowtype;
begin
  if receipt is null or receipt !~ '^[0-9a-f]{64}$' or billed_input is null or billed_cache is null
     or billed_cache_write is null or billed_output is null or billed_reasoning is null
     or least(billed_input,billed_cache,billed_cache_write,billed_output,billed_reasoning)<0
     or billed_cache::bigint+billed_cache_write>billed_input or billed_reasoning>billed_output then
    raise sqlstate '22023';
  end if;
  perform scope from private.openai_limits where scope=budget_scope for update;
  select * into strict entry from private.openai_attempts where scope=budget_scope and request_id=request_key;
  if entry.receipt_hash=receipt then
    return jsonb_build_object('state',entry.state,'cost_nanos',entry.charged);
  end if;
  if entry.state <> 'unresolved' and not (
    entry.state='pending' and entry.created_at < clock_timestamp()-interval '2 minutes'
  ) then
    raise sqlstate '22023';
  end if;
  update private.openai_attempts set state='pending',receipt_hash=receipt
    where scope=budget_scope and request_id=request_key;
  return public.openai_settle(budget_scope,request_key,entry.account_id,
    billed_input,billed_cache,billed_cache_write,billed_output,billed_reasoning);
end $$;

revoke all on function private.reconcile_openai_attempt(text,uuid,text,integer,integer,integer,integer,integer)
  from public, anon, authenticated, service_role;
