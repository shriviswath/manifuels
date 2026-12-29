-- Fresh start guard. The owner wiped the station's records on 28 Dec 2026, and
-- twice a device on an old copy of the app uploaded them all again. The server
-- now ignores a new row that was made before the fresh start, whichever app
-- version sends it. The sender gets a normal "saved" answer, so it does not retry.
-- Safe to run more than once. To remove: drop function mf_auth.skip_before_reset() cascade;

create or replace function mf_auth.skip_before_reset() returns trigger
language plpgsql set search_path to '' as $f$
declare
  cut constant timestamptz := '2026-12-28 17:30:00+00';   -- same moment as MF_RESET_AT in index.html
  att_from constant date := '2026-12-01';                 -- December may be marked late, for salaries
  r jsonb := to_jsonb(new);
  old_row boolean;
begin
  if TG_TABLE_NAME = 'shift_records' then
    old_row := (r->>'saved_at')::timestamptz < cut;
  elsif TG_TABLE_NAME = 'staff_attendance' then
    -- carries no time of its own from the app, only the day it is for;
    -- every wiped mark is from October 2026 or earlier
    old_row := (r->>'date')::date < att_from;
  else
    -- the app's ids are the time they were made, in microseconds; small ids come from a sequence
    old_row := (r->>'id')::bigint between 1000000000000000 and (extract(epoch from cut) * 1000000)::bigint - 1;
  end if;
  if old_row then return null; end if;
  return new;
end $f$;

do $$
declare t text;
begin
  foreach t in array array['shift_records','staff_attendance','ledger_entries','ledger_payments','fuel_loads',
                           'dip_readings','oil_invoices','pack_register','staff_payments','owner_drawings','notes'] loop
    execute format('drop trigger if exists mf_a_fresh_start on public.%I', t);
    execute format('create trigger mf_a_fresh_start before insert on public.%I for each row execute function mf_auth.skip_before_reset()', t);
  end loop;
end $$;
