# Station reader (`MF_STATION_V1`)

Reads the automation machine's PUMP STATUS and TANK STATUS pages and sends the
figures to the app's Live Station page. **Read only**: it can open the pages in
`SITE` and nothing else, redirects included. It has no code for pump control,
price, interlock or settings.

**Not ready to run yet.** The page and login addresses come from photos of the
screen. It has not met the real pages: they may fill in their figures with a
second request, which would have to be added. Until `VERIFIED` is set the reader
sends nothing. Check it against pages saved at the station first:

    python3 station_reader.py --check saved-page.html

## Before connecting
- Permission that covers the automation machine itself, and any rules that come with it.
- A spare network address given by whoever runs the network. Never pick one.
- A separate view-only login. Find out whether a second login signs out the first.
- A small computer of its own, with its own internet. Not the station computer.

## Setting up
1. Run `db/024_station_live.sql` once in Supabase.
2. In the app as owner: Live Station → MAKE READER KEY.
3. Copy `reader.example.json` to `reader.json` and fill it in. **Never upload
   it**: this repository is public.
4. `python3 station_reader.py --once` prints one reading and sends nothing.
   Compare every figure with the screen, then set `VERIFIED = True`.
5. `python3 station_reader.py` runs it.

## How a sale is worked out
From the running total of each nozzle, so no litre is lost if a reading is
missed. When the movement equals the machine's last sale, its rupee figure is
used; otherwise the row is marked "more than one sale" and valued at the price.
Testing fuel moves the meter too, so it shows as a sale here.

Tests: `python3 -m unittest test_station_reader`
