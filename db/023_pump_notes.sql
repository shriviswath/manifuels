-- ════════════════════════════════════════════════════════════════════════════
-- ManiFuels — 023_pump_notes.sql                                MF_PUMPNOTES_V1
--
-- Fuel given without cash, noted at the pump when it happens:
--   credit     a customer took fuel on credit
--   owner_upi  the customer paid by UPI straight to an owner's own account
-- The shift form picks these up, so nothing has to be remembered at closing.
--
-- A payment to an owner counts only after an OWNER confirms it. That is decided
-- here, not on the phone: whatever a staff phone sends, the status stays as the
-- server has it, and a confirmed note can no longer be changed by staff.
--
-- Adds one table. Touches no existing table or figure.
-- Needs stage1_accounts.sql and stage2_lock.sql (both already run).
-- Run once in Supabase → SQL Editor. Safe to run again.
-- ════════════════════════════════════════════════════════════════════════════

do $$ begin
  if to_regprocedure('mf_auth.lock_table(text)') is null then
    raise exception 'Run stage1_accounts.sql and stage2_lock.sql first.';
  end if;
end $$;

create table if not exists public.pump_notes (
  id           bigint primary key,
  user_id      text not null default 'manifuels',   -- station id, not a person
  at           timestamptz not null default now(),  -- when the fuel was given
  date         date not null,                       -- the shift it belongs to
  shift        text not null check (shift in ('morning', 'night')),
  kind         text not null check (kind in ('credit', 'owner_upi')),
  customer     text not null default '',
  fuel         text not null default 'Other',       -- MSD | HSD | Other
  amount       numeric not null check (amount > 0),
  staff_id     bigint,
  staff_name   text not null default '',
  status       text not null default '',            -- owner_upi: waiting | confirmed | refused
  confirmed_by text,
  confirmed_at timestamptz,
  created_by   text,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  deleted_at   timestamptz
);
-- MF_VEHICLE_V1: also added when an earlier copy of this script was already run.
alter table public.pump_notes add column if not exists vehicle text not null default '';
create index if not exists pump_notes_date_idx on public.pump_notes (user_id, date desc);

-- ── who may confirm ─────────────────────────────────────────────────────────
create or replace function mf_auth.pump_note_guard() returns trigger
language plpgsql security definer set search_path = '' as $$
declare who text;
begin
  if auth.uid() is null then return new; end if;            -- SQL Editor
  -- A phone that was offline can send an older copy late. The newer one stays.
  if TG_OP = 'UPDATE' and new.updated_at < old.updated_at then return old; end if;

  if public.mf_is_owner() then
    if new.kind <> 'owner_upi' then
      new.status := ''; new.confirmed_by := null; new.confirmed_at := null;
    elsif TG_OP = 'INSERT' or new.status is distinct from old.status then
      select username into who from mf_auth.members where auth_uid = auth.uid();
      new.confirmed_by := case when new.status in ('confirmed', 'refused') then who end;
      new.confirmed_at := case when new.status in ('confirmed', 'refused') then now() end;
    else
      new.confirmed_by := old.confirmed_by; new.confirmed_at := old.confirmed_at;
    end if;
    return new;
  end if;

  if TG_OP = 'INSERT' then
    new.status := case when new.kind = 'owner_upi' then 'waiting' else '' end;
    new.confirmed_by := null; new.confirmed_at := null;
    return new;
  end if;
  if old.status = 'confirmed' then return old; end if;       -- staff cannot change or remove it
  new.kind := old.kind; new.status := old.status;
  new.confirmed_by := old.confirmed_by; new.confirmed_at := old.confirmed_at;
  return new;
end $$;
revoke all on function mf_auth.pump_note_guard() from public;

drop trigger if exists mf_pump_guard on public.pump_notes;
create trigger mf_pump_guard before insert or update on public.pump_notes
  for each row execute function mf_auth.pump_note_guard();

-- ── the same protection as every other table ────────────────────────────────
select mf_auth.lock_table('pump_notes');
revoke all on public.pump_notes from anon;
grant select, insert, update, delete on public.pump_notes to authenticated;

drop trigger if exists mf_stamp_actor on public.pump_notes;
create trigger mf_stamp_actor before insert or update on public.pump_notes
  for each row execute function mf_auth.stamp_actor('c');
drop trigger if exists mf_history on public.pump_notes;
create trigger mf_history after update or delete on public.pump_notes
  for each row execute function mf_auth.keep_history();

-- ── a note reaches the other phones at once ─────────────────────────────────
do $$ begin
  alter publication supabase_realtime add table public.pump_notes;
exception
  when duplicate_object then null;
  when undefined_object then raise notice 'No realtime publication here; phones will pick notes up with the next sync.';
end $$;
notify pgrst, 'reload schema';

-- ── check: this should show one row, locked = true ──────────────────────────
select relname as "table", relrowsecurity as locked from pg_class where oid = 'public.pump_notes'::regclass;
