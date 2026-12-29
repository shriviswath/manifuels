-- ════════════════════════════════════════════════════════════════════════════
-- ManiFuels — 027_load_booking_push.sql                         MF_LOADADV_V1
--
-- "Book a load" reaches a phone even when the app is closed.
--
-- The app works out the forecast (the Load Advisor's own) and hands the server
-- only the result per fuel: when to book, and when the tank goes below the
-- limit. The server watches those times and sends one notification when it is
-- time to book and one if the limit is reached. A load entered or a booking
-- noted moves the times and resets it.
--
-- Goes to owners and managers with tank messages on (category "dip"; add its
-- label back to MF_PUSH_CATS in index.html when this is run). Keeps the quiet
-- hours and the on/off switch. Touches no business table.
--
-- Run once in the Supabase SQL editor AFTER 015_notifications.sql.
-- Safe to run again.
-- ════════════════════════════════════════════════════════════════════════════

do $$ begin
  if to_regclass('mf_alert.queue') is null then
    raise exception 'Run 015_notifications.sql first.';
  end if;
end $$;

create table if not exists mf_alert.load_due(
  fuel    text primary key check (fuel in ('MSD', 'HSD')),
  book_at timestamptz not null,
  low_at  timestamptz not null,
  min_l   numeric not null,
  kl      numeric,                                 -- load that fits
  late    date,                                    -- a load is booked for this day, but it is late
  at      timestamptz not null default now()
);

-- What the app calls after a complete sync. A fuel left out has no forecast.
create or replace function public.mf_load_forecast(p jsonb) returns void
language plpgsql volatile security definer set search_path = '' as $$
declare t text; j jsonb;
begin
  if not public.mf_is_member() then raise exception 'not a member'; end if;
  foreach t in array array['MSD', 'HSD'] loop
    j := p->t;
    if j is null or jsonb_typeof(j) <> 'object' then
      delete from mf_alert.load_due where fuel = t;
      continue;
    end if;
    insert into mf_alert.load_due as f (fuel, book_at, low_at, min_l, kl, late, at)
    values (t, (j->>'book_at')::timestamptz, (j->>'low_at')::timestamptz, (j->>'min_l')::numeric,
            (j->>'kl')::numeric, (j->>'late')::date, now())
    on conflict (fuel) do update set book_at = excluded.book_at, low_at = excluded.low_at,
      min_l = excluded.min_l, kl = excluded.kl, late = excluded.late, at = excluded.at;
  end loop;
end $$;
revoke execute on function public.mf_load_forecast(jsonb) from public;
do $$ begin execute 'revoke execute on function public.mf_load_forecast(jsonb) from anon';
exception when undefined_object then null; end $$;
grant execute on function public.mf_load_forecast(jsonb) to authenticated;

create or replace function mf_alert.load_run() returns int language plpgsql as $$
declare
  s mf_alert.settings := mf_alert.cfg();
  now_ timestamptz := mf_alert.ist() at time zone 'Asia/Kolkata';
  h int := extract(hour from mf_alert.ist());
  f mf_alert.load_due; prev text; st text; nm text; lim text; n int := 0;
begin
  if not s.enabled then return 0; end if;
  if (case when s.quiet_from_hour > s.quiet_to_hour then h >= s.quiet_from_hour or h < s.quiet_to_hour
          else h >= s.quiet_from_hour and h < s.quiet_to_hour end) then return 0; end if;

  -- a week without a sync: loads and shifts are missing, so the times mean nothing
  for f in select * from mf_alert.load_due where at > now() - interval '7 days' loop
    select val into prev from mf_alert.state where key = 'load:' || f.fuel;
    prev := coalesce(prev, 'OK');
    st := case when now_ >= f.low_at then 'LOW' when now_ >= f.book_at then 'BOOK' else 'OK' end;
    -- a forecast that wobbles by a few hours must not tell twice
    if st = 'OK' and prev <> 'OK' and f.book_at < now_ + interval '1 day' then st := prev; end if;
    if st = 'BOOK' and prev = 'LOW' then st := prev; end if;
    if st = prev then continue; end if;

    if st <> 'OK' then
      nm := case f.fuel when 'MSD' then 'Petrol' else 'Diesel' end;
      lim := to_char(f.min_l, 'FM999G999G990') || ' L';
      insert into mf_alert.queue(cat, title, body, page, tag) values ('dip',
        '⛽ ' || case when f.late is not null then nm || ': ask about the load you booked'
                      else 'Book a ' || lower(nm) || ' load now' end,
        case when st = 'LOW' then nm || ' should be below ' || lim || ' by now.'
             else nm || ' goes below ' || lim || ' around ' || mf_alert.dshort((f.low_at at time zone 'Asia/Kolkata')::date) || '.' end ||
          case when f.late is not null then ' The booked load was expected ' || mf_alert.dshort(f.late) || '.'
               when f.kl is not null then ' ' || trim_scale(f.kl) || ' KL fits.' else '' end,
        'advisor', 'load:' || f.fuel);
      n := n + 1;
    end if;
    insert into mf_alert.state(key, val, at) values ('load:' || f.fuel, st, now())
      on conflict (key) do update set val = excluded.val, at = excluded.at;
  end loop;

  if n > 0 then perform mf_alert.ping(); end if;
  return n;
end $$;

revoke all on mf_alert.load_due from public;
revoke all on function mf_alert.load_run() from public;
do $$ begin
  execute 'revoke all on mf_alert.load_due from anon, authenticated';
  execute 'revoke all on function mf_alert.load_run() from anon, authenticated';
exception when undefined_object then null; end $$;

select cron.schedule('mf-load-booking', '*/10 * * * *', $cron$select mf_alert.load_run()$cron$);
notify pgrst, 'reload schema';

-- Check: this should show one row, ready = true
select to_regprocedure('public.mf_load_forecast(jsonb)') is not null as ready;
