-- ════════════════════════════════════════════════════════════════════════════
-- ManiFuels — 025_low_fuel_push.sql                             MF_FUELPUSH_V1
--
-- Low fuel reaches a phone even when the app is closed.
--
-- The app works out the forecast (the Order Advisor's own) and hands the server
-- only its result per tank: the day to warn, the day to order by, the day the
-- reserve is reached. The server checks those dates and sends one notification
-- when it is time to warn and one when the order can wait no longer. A tanker
-- entered or an order recorded moves the dates and resets it.
--
-- Goes to owners and managers who have tank notifications on. Keeps the quiet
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

create table if not exists mf_alert.fuel(
  tank      text primary key check (tank in ('MSD', 'HSD')),
  level_l   numeric not null,
  per_day   numeric not null,
  reserve_l numeric not null,
  warn_on   date not null,
  order_by  date not null,
  runout    date not null,
  late      date,                                  -- a tanker on order that comes after runout
  at        timestamptz not null default now()
);

-- What the app calls after a complete sync. A tank left out has no forecast.
create or replace function public.mf_fuel_forecast(p jsonb) returns void
language plpgsql volatile security definer set search_path = '' as $$
declare t text; j jsonb;
begin
  if not public.mf_is_member() then raise exception 'not a member'; end if;
  foreach t in array array['MSD', 'HSD'] loop
    j := p->t;
    if j is null or jsonb_typeof(j) <> 'object' then
      delete from mf_alert.fuel where tank = t;
      continue;
    end if;
    insert into mf_alert.fuel as f (tank, level_l, per_day, reserve_l, warn_on, order_by, runout, late, at)
    values (t, (j->>'level')::numeric, (j->>'per_day')::numeric, (j->>'reserve')::numeric,
            (j->>'warn_on')::date, (j->>'order_by')::date, (j->>'runout')::date, (j->>'late')::date, now())
    on conflict (tank) do update set level_l = excluded.level_l, per_day = excluded.per_day,
      reserve_l = excluded.reserve_l, warn_on = excluded.warn_on, order_by = excluded.order_by,
      runout = excluded.runout, late = excluded.late, at = excluded.at;
  end loop;
end $$;
revoke execute on function public.mf_fuel_forecast(jsonb) from public;
do $$ begin execute 'revoke execute on function public.mf_fuel_forecast(jsonb) from anon';
exception when undefined_object then null; end $$;
grant execute on function public.mf_fuel_forecast(jsonb) to authenticated;

create or replace function mf_alert.fuel_run() returns int language plpgsql as $$
declare
  s mf_alert.settings := mf_alert.cfg();
  now_ timestamp := mf_alert.ist();
  today date := now_::date;
  h int := extract(hour from now_);
  f mf_alert.fuel; prev text; st text; nm text; days int; n int := 0; quiet boolean;
begin
  if not s.enabled then return 0; end if;
  quiet := case when s.quiet_from_hour > s.quiet_to_hour then h >= s.quiet_from_hour or h < s.quiet_to_hour
                else h >= s.quiet_from_hour and h < s.quiet_to_hour end;
  if quiet then return 0; end if;

  -- a week without a sync: tankers and shifts are missing, so the dates mean nothing
  for f in select * from mf_alert.fuel where at > now() - interval '7 days' loop
    select val into prev from mf_alert.state where key = 'fuel:' || f.tank;
    prev := coalesce(prev, 'OK');
    st := case when today < f.warn_on then 'OK' when today >= f.order_by then 'ORDER' else 'WARN' end;
    -- a forecast that wobbles by a day must not warn twice
    if st = 'OK' and prev <> 'OK' and f.warn_on < today + 2 then st := prev; end if;
    if st = 'WARN' and prev = 'ORDER' then st := prev; end if;
    if st = prev then continue; end if;

    if st <> 'OK' then
      nm := case f.tank when 'MSD' then 'Petrol' else 'Diesel' end;
      days := f.runout - today;
      insert into mf_alert.queue(cat, title, body, page, tag) values ('dip',
        '⛽ ' || case when days > 0 then nm || ' is enough for about ' || days || case when days = 1 then ' day' else ' days' end
                      else nm || ' is down to its reserve' end,
        'About ' || to_char(f.level_l, 'FM999G999G990') || ' L by the last entries, selling ' ||
          to_char(f.per_day, 'FM999G999G990') || ' L a day. ' ||
          case when f.late is not null then 'The tanker on order comes too late, on ' || mf_alert.dshort(f.late) || '. Ask for it sooner.'
               when st = 'ORDER' then 'Order today.'
               else 'Order by ' || mf_alert.dshort(f.order_by) || '.' end,
        'order', 'fuel:' || f.tank);
      n := n + 1;
    end if;
    insert into mf_alert.state(key, val, at) values ('fuel:' || f.tank, st, now())
      on conflict (key) do update set val = excluded.val, at = excluded.at;
  end loop;

  if n > 0 then perform mf_alert.ping(); end if;
  return n;
end $$;

revoke all on mf_alert.fuel from public;
revoke all on function mf_alert.fuel_run() from public;
do $$ begin
  execute 'revoke all on mf_alert.fuel from anon, authenticated';
  execute 'revoke all on function mf_alert.fuel_run() from anon, authenticated';
exception when undefined_object then null; end $$;

select cron.schedule('mf-low-fuel', '*/10 * * * *', $cron$select mf_alert.fuel_run()$cron$);
notify pgrst, 'reload schema';

-- Check: this should show one row, ready = true
select to_regprocedure('public.mf_fuel_forecast(jsonb)') is not null as ready;
