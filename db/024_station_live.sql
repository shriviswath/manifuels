-- ════════════════════════════════════════════════════════════════════════════
-- ManiFuels — 024_station_live.sql                              MF_STATION_V1
--
-- Live figures from the automation machine at the station: nozzle meters, tank
-- levels, and each sale as the meter moves. A small reader at the station sends
-- them; the app only shows them.
--
--   • The reader holds a key that can do ONE thing: add station figures here.
--     It cannot read anything, and cannot reach any business table.
--   • Only a fingerprint of the key is kept. Making a new key ends the old one.
--   • Owners and managers can see the figures. Only an owner can make a key.
--   • Nothing here changes a shift, a stock figure or a bill.
--
-- The tables sit in their own schema, which the app keys cannot open directly.
-- Needs stage1_accounts.sql and stage2_lock.sql (both already run).
-- Run once in Supabase → SQL Editor. Safe to run again.
-- ════════════════════════════════════════════════════════════════════════════

do $$ begin
  if to_regclass('mf_auth.members') is null then
    raise exception 'Run stage1_accounts.sql and stage2_lock.sql first.';
  end if;
end $$;

create schema if not exists mf_station;
revoke all on schema mf_station from public, anon, authenticated;

create table if not exists mf_station.reader (
  id        int primary key default 1 check (id = 1),
  key_hash  bytea not null,
  made_at   timestamptz not null default now(),
  made_by   text
);
create table if not exists mf_station.state (
  id       int primary key default 1 check (id = 1),
  seen_at  timestamptz not null,          -- server time of the last good reading
  nozzles  jsonb not null,
  tanks    jsonb not null
);
create table if not exists mf_station.sales (
  nozzle      text not null,
  meter_to    numeric not null,
  meter_from  numeric not null,
  product     text not null check (product in ('MS', 'HSD')),
  litres      numeric generated always as (meter_to - meter_from) stored,
  amount      numeric not null check (amount >= 0),
  single      boolean not null,           -- false: more than one sale went by between two readings
  at          timestamptz not null,
  primary key (nozzle, meter_to),         -- the same sale sent twice is kept once
  check (meter_to > meter_from)
);
create index if not exists station_sales_at on mf_station.sales (at desc);
alter table mf_station.reader enable row level security;   -- no policies: reached only
alter table mf_station.state  enable row level security;   -- through the functions below
alter table mf_station.sales  enable row level security;

create or replace function mf_station.my_role() returns text
language sql stable security definer set search_path = '' as $$
  select role from mf_auth.members where auth_uid = auth.uid();
$$;
revoke all on function mf_station.my_role() from public;

-- ── the reader's one door ───────────────────────────────────────────────────
create or replace function public.mf_station_push(p_key text, p jsonb) returns json
language plpgsql security definer set search_path = '' as $$
declare n int := 0;
begin
  if not exists (select 1 from mf_station.reader
                  where key_hash = sha256(convert_to(coalesce(p_key, ''), 'UTF8'))) then
    raise exception 'reader key not accepted' using errcode = '28000';
  end if;
  if length(p::text) > 200000
     or jsonb_typeof(p->'nozzles') is distinct from 'array' or jsonb_array_length(p->'nozzles') not between 1 and 16
     or jsonb_typeof(p->'tanks')   is distinct from 'array' or jsonb_array_length(p->'tanks') > 8
     or jsonb_typeof(p->'sales')   is distinct from 'array' or jsonb_array_length(p->'sales') > 200 then
    raise exception 'reading not understood' using errcode = '22023';
  end if;

  insert into mf_station.sales (nozzle, meter_from, meter_to, product, amount, single, at)
  select left(s->>'nozzle', 20), (s->>'from')::numeric, (s->>'to')::numeric, s->>'product',
         (s->>'amount')::numeric, (s->>'single')::boolean, least((s->>'at')::timestamptz, now())
    from jsonb_array_elements(p->'sales') s
  on conflict (nozzle, meter_to) do nothing;
  get diagnostics n = row_count;

  insert into mf_station.state (id, seen_at, nozzles, tanks) values (1, now(), p->'nozzles', p->'tanks')
  on conflict (id) do update set seen_at = excluded.seen_at, nozzles = excluded.nozzles, tanks = excluded.tanks;
  return json_build_object('ok', true, 'new_sales', n);
end $$;

-- ── what the app shows ──────────────────────────────────────────────────────
create or replace function public.mf_station_live(p_from timestamptz) returns json
language plpgsql stable security definer set search_path = '' as $$
declare r text := mf_station.my_role();
begin
  if r is null or r not in ('owner', 'manager') then return json_build_object('allowed', false); end if;
  return json_build_object(
    'allowed', true,
    'now', now(),
    'key', (select json_build_object('made_at', made_at, 'made_by', made_by) from mf_station.reader),
    'state', (select json_build_object('seen_at', seen_at, 'nozzles', nozzles, 'tanks', tanks) from mf_station.state),
    'since', (select coalesce(json_agg(x), '[]') from (
        select nozzle, product, sum(litres) as litres, sum(amount) as amount, count(*) as entries
          from mf_station.sales where at >= p_from group by nozzle, product order by nozzle) x),
    'sales', (select coalesce(json_agg(x), '[]') from (
        select nozzle, product, litres, amount, single, at
          from mf_station.sales where at >= p_from order by at desc, nozzle limit 60) x));
end $$;

-- ── an owner makes the reader's key; it is shown once ───────────────────────
create or replace function public.mf_station_new_key() returns text
language plpgsql security definer set search_path = '' as $$
declare k text;
begin
  if not public.mf_is_owner() then raise exception 'Only an owner can make a reader key.'; end if;
  k := replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', '');
  insert into mf_station.reader (id, key_hash, made_at, made_by)
  values (1, sha256(convert_to(k, 'UTF8')), now(), (select username from mf_auth.members where auth_uid = auth.uid()))
  on conflict (id) do update set key_hash = excluded.key_hash, made_at = excluded.made_at, made_by = excluded.made_by;
  return k;
end $$;

revoke all on function public.mf_station_push(text, jsonb), public.mf_station_live(timestamptz),
  public.mf_station_new_key() from public, anon, authenticated;
grant execute on function public.mf_station_push(text, jsonb)   to anon;           -- the key is the check
grant execute on function public.mf_station_live(timestamptz)   to authenticated;
grant execute on function public.mf_station_new_key()           to authenticated;
notify pgrst, 'reload schema';

-- ── check: three rows ───────────────────────────────────────────────────────
select proname as "function" from pg_proc where proname like 'mf\_station\_%' order by 1;
