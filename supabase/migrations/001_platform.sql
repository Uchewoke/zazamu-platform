-- =====================================================================
-- Zazamu Platform — core schema: accounts, balance ledger, API keys,
-- model catalog, request queue. Run once (supabase db push, or SQL Editor).
-- Money is USD in numeric(12,6) so per-request prices like $0.0031 are exact.
-- =====================================================================

-- ---------- ACCOUNTS (one per user: prepaid USD balance) ----------
create table if not exists public.accounts (
  id                 uuid primary key references auth.users(id) on delete cascade,
  email              text,
  balance_usd        numeric(12,6) not null default 0 check (balance_usd >= 0),
  stripe_customer_id text unique,
  max_concurrent     integer not null default 10,   -- in-flight requests allowed
  suspended          boolean not null default false,
  created_at         timestamptz not null default now()
);

-- ---------- LEDGER (every balance change; ref makes each change happen once) ----------
create table if not exists public.ledger (
  id          bigserial primary key,
  account_id  uuid not null references public.accounts(id) on delete cascade,
  amount_usd  numeric(12,6) not null,       -- + top-up / refund, − usage
  reason      text not null,                -- signup_bonus, top_up, usage, refund
  ref         text unique,                  -- "req:<id>", "refund:<id>", "checkout:<id>"
  created_at  timestamptz not null default now()
);
create index if not exists ledger_account_idx on public.ledger(account_id, created_at desc);

-- ---------- API KEYS (only a SHA-256 hash is stored; the key is shown once) ----------
create table if not exists public.api_keys (
  id           uuid primary key default gen_random_uuid(),
  account_id   uuid not null references public.accounts(id) on delete cascade,
  name         text not null,
  prefix       text not null,                -- first chars, shown in the dashboard
  key_hash     text not null unique,
  last_used_at timestamptz,
  revoked_at   timestamptz,
  created_at   timestamptz not null default now()
);
create index if not exists api_keys_account_idx on public.api_keys(account_id);

-- ---------- MODELS (the catalog: what customers can call, at what price, run where) ----------
create table if not exists public.models (
  id             text primary key,             -- public id, e.g. "flux/schnell"
  name           text not null,
  description    text not null default '',
  category       text not null check (category in ('text-to-image','image-to-image','image-to-video','text-to-video','audio','utility')),
  provider       text not null check (provider in ('fal','runpod','local')),
  upstream_id    text not null,                -- fal endpoint id, RunPod endpoint id, or local handler name
  price_unit     text not null check (price_unit in ('request','image','megapixel','second')),
  price_usd      numeric(12,6) not null,       -- what customers pay per unit
  cost_usd       numeric(12,6) not null default 0, -- what it costs us per unit (margin tracking)
  input_schema   jsonb not null,               -- JSON Schema for customer input (additionalProperties false)
  fixed_input    jsonb not null default '{}',  -- always sent upstream, overrides customer input
  example_input  jsonb not null default '{}',
  enabled        boolean not null default true,
  sort           integer not null default 100,
  created_at     timestamptz not null default now()
);

-- ---------- REQUESTS (one API call = one job; also the worker's queue) ----------
create table if not exists public.requests (
  id                  uuid primary key default gen_random_uuid(),
  account_id          uuid not null references public.accounts(id) on delete cascade,
  api_key_id          uuid references public.api_keys(id) on delete set null,
  model_id            text not null references public.models(id),
  status              text not null default 'IN_QUEUE'
                      check (status in ('IN_QUEUE','IN_PROGRESS','COMPLETED','FAILED','CANCELLED')),
  input               jsonb not null,
  output              jsonb,
  error               text,
  units               numeric(12,4) not null,       -- billed units (images, megapixels, seconds…)
  price_usd           numeric(12,6) not null,       -- charged to the customer
  cost_usd            numeric(12,6),                -- our upstream cost
  provider            text not null,
  upstream_request_id text,
  webhook_url         text,
  webhook_status      integer,
  attempts            integer not null default 0,
  source              text not null default 'api' check (source in ('api','playground')),
  created_at          timestamptz not null default now(),
  started_at          timestamptz,
  completed_at        timestamptz,
  updated_at          timestamptz not null default now()
);
create index if not exists requests_account_idx on public.requests(account_id, created_at desc);
create index if not exists requests_queue_idx on public.requests(status, created_at) where status in ('IN_QUEUE','IN_PROGRESS');

create or replace function public.touch_updated_at() returns trigger
language plpgsql as $$ begin new.updated_at = now(); return new; end $$;
drop trigger if exists requests_touch on public.requests;
create trigger requests_touch before update on public.requests
  for each row execute function public.touch_updated_at();

-- ---------- New user → account + small free balance to try the API ----------
create or replace function public.handle_new_user() returns trigger
language plpgsql security definer set search_path = public as $$
declare bonus numeric := 0.50;
begin
  insert into public.accounts (id, email, balance_usd) values (new.id, new.email, bonus);
  insert into public.ledger (account_id, amount_usd, reason, ref)
    values (new.id, bonus, 'signup_bonus', 'signup:' || new.id);
  return new;
end $$;
drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created after insert on auth.users
  for each row execute function public.handle_new_user();

-- ---------- submit_request: checks limits, charges the balance and queues the job, atomically ----------
-- Returns the new request id. Raises: insufficient_balance, too_many_requests, account_suspended.
create or replace function public.submit_request(
  p_account uuid, p_api_key uuid, p_model text, p_input jsonb, p_units numeric,
  p_price numeric, p_provider text, p_webhook text, p_source text
) returns uuid language plpgsql security definer set search_path = public as $$
declare acc public.accounts; inflight int; req_id uuid := gen_random_uuid();
begin
  select * into acc from public.accounts where id = p_account for update;
  if acc.id is null then raise exception 'account_not_found'; end if;
  if acc.suspended then raise exception 'account_suspended'; end if;
  select count(*) into inflight from public.requests
   where account_id = p_account and status in ('IN_QUEUE','IN_PROGRESS');
  if inflight >= acc.max_concurrent then raise exception 'too_many_requests'; end if;
  if acc.balance_usd < p_price then raise exception 'insufficient_balance'; end if;

  update public.accounts set balance_usd = balance_usd - p_price where id = p_account;
  insert into public.requests (id, account_id, api_key_id, model_id, input, units, price_usd, provider, webhook_url, source)
    values (req_id, p_account, p_api_key, p_model, p_input, p_units, p_price, p_provider, p_webhook, p_source);
  insert into public.ledger (account_id, amount_usd, reason, ref)
    values (p_account, -p_price, 'usage', 'req:' || req_id);
  return req_id;
end $$;

-- ---------- add_funds: idempotent by ref (same ref twice = no-op) ----------
create or replace function public.add_funds(p_account uuid, p_amount numeric, p_reason text, p_ref text)
returns boolean language plpgsql security definer set search_path = public as $$
begin
  insert into public.ledger (account_id, amount_usd, reason, ref) values (p_account, p_amount, p_reason, p_ref);
  update public.accounts set balance_usd = balance_usd + p_amount where id = p_account;
  return true;
exception when unique_violation then
  return false;
end $$;

-- ---------- refund_request: give back a failed/cancelled request's price, once ----------
create or replace function public.refund_request(p_request uuid)
returns boolean language plpgsql security definer set search_path = public as $$
declare r public.requests;
begin
  select * into r from public.requests where id = p_request;
  if r.id is null or r.price_usd = 0 then return false; end if;
  return public.add_funds(r.account_id, r.price_usd, 'refund', 'refund:' || r.id);
end $$;

-- ---------- cancel_request: only while still queued; refunds ----------
create or replace function public.cancel_request(p_request uuid, p_account uuid)
returns boolean language plpgsql security definer set search_path = public as $$
declare n int;
begin
  update public.requests set status = 'CANCELLED', completed_at = now()
   where id = p_request and account_id = p_account and status = 'IN_QUEUE';
  get diagnostics n = row_count;
  if n = 0 then return false; end if;
  perform public.refund_request(p_request);
  return true;
end $$;

-- ---------- claim_next_request: worker takes the oldest queued job ----------
create or replace function public.claim_next_request()
returns setof public.requests language plpgsql security definer set search_path = public as $$
begin
  return query
  update public.requests r
     set status = 'IN_PROGRESS', started_at = now(), attempts = r.attempts + 1
   where r.id = (
     select id from public.requests
      where status = 'IN_QUEUE'
      order by created_at
      for update skip locked
      limit 1)
  returning r.*;
end $$;

-- ---------- requeue_stuck_requests: worker crashed mid-job → retry, or fail + refund after 3 tries ----------
create or replace function public.requeue_stuck_requests(p_minutes int default 20)
returns int language plpgsql security definer set search_path = public as $$
declare n int := 0; r record;
begin
  for r in select id, attempts from public.requests
            where status = 'IN_PROGRESS' and updated_at < now() - make_interval(mins => p_minutes)
            for update skip locked loop
    if r.attempts >= 3 then
      update public.requests set status = 'FAILED', error = 'Request timed out', completed_at = now() where id = r.id;
      perform public.refund_request(r.id);
    else
      update public.requests set status = 'IN_QUEUE' where id = r.id;
    end if;
    n := n + 1;
  end loop;
  return n;
end $$;

-- Only the server (service role) may call money/queue functions
revoke execute on function public.submit_request(uuid,uuid,text,jsonb,numeric,numeric,text,text,text) from public, anon, authenticated;
revoke execute on function public.add_funds(uuid,numeric,text,text)   from public, anon, authenticated;
revoke execute on function public.refund_request(uuid)                from public, anon, authenticated;
revoke execute on function public.cancel_request(uuid,uuid)           from public, anon, authenticated;
revoke execute on function public.claim_next_request()                from public, anon, authenticated;
revoke execute on function public.requeue_stuck_requests(int)         from public, anon, authenticated;

-- ---------- Row Level Security: users read only their own rows; models are public ----------
alter table public.accounts enable row level security;
alter table public.ledger   enable row level security;
alter table public.api_keys enable row level security;
alter table public.models   enable row level security;
alter table public.requests enable row level security;

drop policy if exists "own account" on public.accounts;
create policy "own account" on public.accounts for select using (auth.uid() = id);
drop policy if exists "own ledger" on public.ledger;
create policy "own ledger" on public.ledger for select using (auth.uid() = account_id);
drop policy if exists "own keys" on public.api_keys;
create policy "own keys" on public.api_keys for select using (auth.uid() = account_id);
drop policy if exists "own requests" on public.requests;
create policy "own requests" on public.requests for select using (auth.uid() = account_id);
drop policy if exists "public catalog" on public.models;
create policy "public catalog" on public.models for select using (enabled);
-- All writes go through server routes / the worker with the service role key.
