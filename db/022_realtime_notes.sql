-- ManiFuels — 022_realtime_notes.sql   (optional)
--
-- `notes` was never added to the realtime publication, so a note written on one
-- phone reached the others only when something else synced. The app works
-- without this: until it is applied, notes are re-read along with other changes.
--
-- Adds one table to the publication. Touches no data, no grants and no
-- policies, so it is safe after the security lock. Idempotent.

do $$
begin
  if to_regclass('public.notes') is null then
    raise notice 'notes table not present, nothing to do';
    return;
  end if;
  begin
    alter publication supabase_realtime add table public.notes;
  exception
    when duplicate_object then null;   -- already published
  end;
end $$;

-- Verify: lists every table that sends live changes.
--   select tablename from pg_publication_tables
--   where pubname='supabase_realtime' order by tablename;
