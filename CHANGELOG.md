# Changelog

## [Unreleased]

Credit ledger, profit reporting and sync correctness, plus the first two pieces
of the transaction layer. Requires `db/013_soft_deletes.sql` and
`db/014_payments_and_locking.sql`; the client falls back safely if either is
not applied.

### Opening Day page (`MF_OPENDAY_V1`)
No database change. Owners and managers only.

- **One page for every opening figure:** nozzle meters, loose oil and packs on the
  counter, tank litres and cost, customer dues and advances, supplier dues, oil and
  pack counts with their purchase price. It lists what is still missing, also under
  the bell, until 14 days after the first real day.
- **The sheet is kept in the settings**, field by field (`config.openDay`), so it
  survives clearing the practice entries. "Put into the books" writes the ledger,
  Oil Register, shelf counts, Pack Register and opening stock. Pressing it again adds
  only what is not there and corrects what changed.
- **The first shift opens with these readings** and a different opening is flagged.
- **Oil sold from the opening shelf is costed** at the purchase price typed there.
  Before, with no oil bill entered, its full selling price counted as profit.
- When clearing entries, move `MF_RESET_AT` to that moment. The page relies on it to
  know that shelf counts from before are no longer in the books.

### Bug fixes, second pass (`MF_BUGFIX_V2`)
No database change.

- **A cleared attendance mark came back.** With two phones open they deleted and
  re-sent it to each other without stopping, and the shift could not be marked again
  from another phone.
- **Attendance before 1 Dec 2026** looked saved but the server skips it. The app now
  says so instead of keeping it on one phone. The missing-marks list starts there too.
- **Restoring a backup** lost the payment history, opening stock, its cost and the
  settings, and said it replaced everything when it did not. It now adds what is
  missing, keeps the newer of two copies, and asks before touching prices and settings.
  Payments and settings are now in the backup file.
- **Shifts wiped by the fresh start** are no longer reported as missing.
- **Opening stock dated before the fresh start** raises an alert: profit is costed from it.
- **An old copy opened on a weak signal** now offers RELOAD once the new version arrives.

### Shorter shift form (`MF_SHIFT_SHORT_V1`)
No database change; totals, drafts and the saved shift are the same as before.

- **The five oils sold in the most shifts come first** (last 60 shifts). The rest fold
  under "Sold another oil? Show 17 more". Until sales are saved it follows the stock list.
- An oil with a figure typed in is never folded away, also in a restored or edited shift.
- A sync no longer redraws the oil list while a figure is being typed in it.

### Load Advisor: tank status readings
No database change.

- **Enter the exact time of a tank reading.** A reading inside a shift splits that
  shift by time, where before it had to be a shift change.
- **Month till date** (optional) gives the usual sales a day from day one. It fades
  out over the first 14 full days as the app learns from the shifts.
- **The last two readings are checked against the entries between them**, once every
  shift between is saved. With month till date it can tell a wrong shift entry from a
  difference in the tank.

### Sales drop warning (`MF_SALESDROP_V1`)
No database change.

- **Owners and managers are told when petrol or diesel sells well below normal**, on
  the dashboard and under the bell, for 48 hours after the shift. One line per fuel.
- **Normal is the Load Advisor's usual sales** for that weekday and shift, learned
  only from full days before it. The limit is 25% below, or twice the station's own
  ups and downs if that is more. Replayed on 40 past days: 5 shift warnings, 2 slides.
- **A slower slide** is caught over the last three full days, from the 8th day on.
- Until four full days are saved it judges only a whole day, against the usual litres
  typed in Load Advisor. With nothing typed it stays silent.

### Shorter dashboard (`MF_DASH_SHORT_V1`)
No database change; every figure comes from the same functions as before.

- **The first screen** shows the latest saved day (petrol, diesel, profit, cash),
  payment dues (customers owe you, you owe suppliers) and the three most urgent alerts, with a button for the rest.
- **The other sections fold** under a line that says what is inside. They start closed
  on a phone and open on a computer; each device remembers what was opened or closed.
- Several customers owing over ₹25,000 are one alert, not one each.

### Load booking advisor (`MF_LOADADV_V1`)
Works without a database change. `db/027_load_booking_push.sql`, run once, adds the
notification for a closed phone.

- **Load Advisor page, dashboard card and bell alert** for owners and managers: which
  fuel to book and by when, 2 days before a tank goes below 2,500 L.
- **Litres are worked out on paper**: starting litres + loads − sales + testing. Shifts
  not saved yet are estimated and named. Entering the real litres again corrects the
  drift and shows the gap. None of it touches the fuel costing or the profit.
- **Usual sales** come from the last 42 full days: recent days count more, and each
  weekday has its own level once there are 14 days.
- **"I have booked it"** counts the load in, stops the alert, and warns if it will come
  too late or is overdue. It clears when the load is entered in Fuel Loads.
- Book stock is shown as an estimate again; dips and the Dip page stay removed.

### Fresh start (`MF_RESET_AT`)
The owner wiped the station's records on the server and a phone still holding the
old ones uploaded them again. Each phone now drops records from before the cut-off
once, on its next start. Later entries, staff, customers, prices and settings stay.

### Tank status and dips removed
No database change. `dip_readings` stays in the database, unread.

- **Gone:** the Dip & Variation page, the dashboard's live tank stock and "meters
  against tank", the Order Advisor and its forecast, tank status on Fuel Loads, the
  low-fuel, dip and variation alerts, the dip check in the audit checks, and the
  assistant's tank answers. `db/025_low_fuel_push.sql` was never run and is deleted.
- **The dashboard shows litres sold** of petrol and diesel instead: today, yesterday
  and this month.
- **Profit is unchanged.** Fuel is still costed from Fuel Loads and the opening
  stock, so both stay. The stock register and the CA quantity note count from the
  opening stock and no longer have dip columns.
- The scripts that built these parts (`patch_dip_*`, `patch_tank_simple`,
  `patch_atg_reverse`, `patch_recon`, `patch_fuel_push`) must not be run again.

### Nayara app stock box removed (`patch_remove_stock_box.py`)
Needs `patch_recon.py`. No database change.

- **The typed-in Nayara stock box is gone from the dashboard.** It was for viewing
  only, so dips, book stock, the variation and the forecast are unchanged.

### Meters against tank (`MF_RECON_V1`, `patch_recon.py`)
Needs `patch_fuel_push.py`. No database change.

- **Litres sold by the meters beside litres gone from the tank**, for each fuel,
  from one tank reading to the next: on the Dip page for the last 10 readings, and
  on the dashboard for owners and managers. Loads and test fuel poured back are
  counted. The limit is the one under Tank settings.
- **No verdict while a shift in between is not saved.** It says which shift.
- A flagged gap says what to check first: 0 L in a shift, a tanker missing, or
  litres that ran between shifts.
- **A total over many days is held to the % of litres sold**, not to one day's
  25 L. The 30-day alert, the 7-day leak check and the running total used to go
  red on normal gaps added together. The alert also names a bad day by itself.

### Low fuel on a closed phone (`MF_FUELPUSH_V1`, `patch_fuel_push.py`)
Needs `patch_alerts.py`, and `db/025_low_fuel_push.sql` run once in Supabase.
Until the script is run nothing is sent and the app works as before.

- **Owners and managers get a phone notification when a tank runs low**: once when
  it is time to warn, once when the order can wait no longer.
- The app sends its own forecast dates after a complete sync; the server only
  watches the dates. If no phone has synced for a week it stays quiet.
- It comes under "Tank stock" in Notifications, which was "Dip variation".

### Fuel and shortage alerts (`MF_ALERTS_V1`, `patch_alerts.py`)
Needs `patch_pump_notes.py`. No database change.

- **Low fuel is warned about while a tanker can still come.** Owners and managers
  see it on the dashboard and under the bell. It uses the Order Advisor's forecast,
  so a tanker on order counts; one that would come too late is pointed out. The
  number of days is set under Ordering rules; left empty it is lead time + safety
  buffer + 1.
- **A shift short by ₹200 or more names the regular credit customers with nothing
  noted in it**: before saving, and for owners and managers on the dashboard for
  two days and in the shift's detail. A regular has 3 bills or more in 60 days; one
  whose usual bill is near the missing amount comes first.
- The names go once the credit is added to the shift, or a bill of that date in the
  Credit Ledger covers the gap. The shortage itself still shows in that second case.

### Pump notes (`MF_PUMPNOTES_V1`, `patch_pump_notes.py`)
Needs `patch_bug_fixes.py`, and `db/023_pump_notes.sql` run once in Supabase.
Until the script is run the app works as before and the notes stay switched off.

- **Fuel given without cash is noted when it happens**, in the staff and manager
  logins: who took it, which fuel, how much, who filled it. Works offline.
- **The shift form counts the notes of its shift.** Saving the shift makes the
  customers' bills. Credit typed as well as noted is asked about first.
- **Money paid to an owner's own UPI has a place.** It counts only after an owner
  confirms it; the server enforces that. It shows in the tally, shift detail,
  business statement, workings and assistant. It is not booked as a drawing.
- **A note or confirmation that comes after the shift was saved** corrects that
  shift, unless it is locked or the customer has already paid on the bill.

### Bug fixes in the money paths (`MF_BUGFIX_V1`, `patch_bug_fixes.py`)
Needs `patch_topbar.py` first. No database change. Each fault was reproduced
on the old code before it was fixed.

Shift entry
- **Editing a shift no longer moves a new customer's credit to another name.**
  If their only bill was in that shift, it went to the first customer in the list.
- **No customer is picked for you.** The first name used to be selected, so an
  amount typed without choosing was billed to them. Money with no name, or below
  zero, is not saved.
- **Editing an old shift keeps its own pack, oil and counter prices**, and never
  changes today's. Shifts saved before this kept only the fuel price; pack and
  oil prices are worked out from their value and count where possible.
- **A blank closing count is no sale, and is pointed out.** Blank packs or loose
  oil used to count as all sold; a blank meter was passed over in silence.
- **Credit given and paid back in the same shift** can be edited, and deleting
  the shift no longer leaves the credit behind as a debt.
- **An edit stays on its own date and shift.** It could be saved over another one.
- **A sync no longer empties the 20 / 30 ml counts being typed.**

Ledger, reports, oil bills
- **A payment must be above zero**, and paise are rounded, so a bill can be
  cleared exactly. Same-day bills are paid morning first.
- **Wages build up month by month.** Three months with a mostly blank register
  used to cost one month, which overstated profit.
- **Loose oil cost** leaves out bottles with no purchase price on both sides.
- **Business PDF**: a used advance is no longer counted twice.
- **Oil bills**: "+ New item" asks for a name and adds it to stock; an item since
  deleted is no longer swapped for the first in the list; correcting an old bill
  leaves today's selling price alone unless that line's price is changed.
- Fuel loads need a date. The dip CSV total matches the page. Recent shifts on
  the dashboard are in date order.

### Top bar (`MF_TOPBAR_V1`, `patch_topbar.py`)
Needs `patch_menu_autohide.py` first. No database change.
- **The date and Morning/Night buttons sit in the true centre** of the window.
- **The time of the last sync is no longer shown there**; it looked like a
  second clock. Point at the green dot, or open Sync Health, to see it.
- **ASK is gone from the top bar.** It is on the dashboard and in the menu.
- **Alerts are a bell with its count in one rounded button.** The bell is red
  when something is urgent, amber for a warning, grey when all is clear.
- **Picking an alert closes the list.** The same click used to reopen it.

### Menu hides after a pick (`MF_MENU_AUTOHIDE_V1`, `patch_menu_autohide.py`)
Needs `patch_menu_min.py` first. No database change.
- **On a computer the menu works as on a phone**: the three-line button opens
  it, and it hides as soon as something is picked or the page beside it is
  clicked. Pages always use the full width. This replaces the menu that stayed
  open and the remembered choice below.

### Menu can be minimized (`MF_MENU_MIN_V1`, `patch_menu_min.py`)
Needs `patch_theme.py` first. No database change.
- **On a screen 1000 px or wider, the three-line button hides the menu** so the
  page fills the full width, and brings it back. Each computer remembers its
  choice. The phone menu works as before.

### Upkeep fixes (`MF_UPKEEP_V1`, `patch_upkeep_fixes.py`)
Needs `patch_speed.py` first. No database change.
- **Replacing a saved shift no longer leaves the wrong stock on the server**, on
  a weak connection too: an older copy waiting to be sent is dropped once a
  newer one has arrived.
- **Undoing a shift returns only what came off the shelf**, not what was typed.
- **Sign-out removes business records from the phone** after a full clean sync.
  Anything unsent, on its way or unreadable keeps them there.
- **A save refused because the session just ended is kept** and sent at the next
  sign-in. It used to be dropped.
- **A shift saved on a weak signal keeps its list of items sold.**
- **Angle brackets are stripped from server text**, so a name cannot act as page
  markup.

### Faster open, smaller syncs, no missed updates (`MF_SPEED_V1`, `patch_speed.py`)
No database change needed. `db/022_realtime_notes.sql` is optional.

Measured on a made-up nine-month station (548 shifts, 1,644 credit rows), 390 px
wide, processor slowed 4x, 150 ms per request:

| | Before | After |
|---|---|---|
| Dashboard visible after opening the app | 3.7 s | 0.8 s |
| Everything synced after opening | 9.6 s | 1.8 s |
| A full sync | 7.5 s, 28 requests | 0.7 s, 19 requests |
| One credit row changed on another phone | 4.3 s, 1,775 KB | 1.0 s, 464 KB |
| Alert check on every page change | 497 ms | 35 ms |

- **Tables are read together**, each in one request when it fits.
- **A change re-reads the tables that changed**, not all of them.
- **Book stock for a list of dips** sorts the entries once instead of reading
  every shift for every dip. Same figures to the last digit.
- **Only the open page is redrawn** after a sync.
- **A weak signal no longer blocks opening the app**: the saved copy opens after
  3 seconds and the new one is ready for next time (`sw.js`).
- **Fixed: a change that arrived during a sync was dropped** and stayed missing
  until something else changed.
- **Fixed: an entry parked while the outbox was being sent was erased.**
- **Fixed: a saved row was sent to the server again on every sync.** Times were
  compared as text, and the phone's "…Z" sorts after the server's "…+00:00".
- **Fixed: "live" was assumed once the channel was joined.** It now waits for
  the server to confirm. Tables are watched in four separate channels, so one
  table that is not published cannot stop the others.

### The assistant can change a statement — not its figures (`MF_STATEMENT_EDIT_V1`, `patch_statement_edit.py`)
Needs `patch_custom_report.py` first; run `patch_ai_assistant.py` after. No
database change.
- **Say what to change** after a statement is prepared: "remove the petrol
  section", "leave out stock health", "hide cost and margins", "add a note to
  the statement: …", "change the heading to …", "make it for August",
  "landscape". Each change gives a new card; the earlier cards still open
  what they showed.
- **Cut down, never altered.** Every change removes or labels. Tables are
  still printed from the entries by the same functions as the full report, so
  a figure that stays on the page is the figure in the books — tested by
  checking that every number on a shaped statement is on the plain one.
- **No way to change a figure.** The tool has no such option. Asked to
  ("change the diesel credit to 200000 in the pdf"), the answer is the app's
  own refusal: correct the entry, which is logged, and print again.
- **A note or heading carries only what was typed.** A number in it that the
  person did not type is refused, so the model cannot write a figure onto the
  page by way of a note. Printed as text, never as markup.
- **An extract says it is one.** With cost hidden or a table left out, a line
  under the heading says so. Hiding cost removes cost, margin, profit and
  stock-value columns and cards, the price-revision gain table, and the
  profit and checks sections.
- **Works when the model does not.** The change is read from the wording too,
  so the app makes it when the model only says it did. Only while the
  statement is fresh in the conversation, or is named ("…from the pdf"), so a
  question or a reminder ("make a note to call IOC") is not taken for an edit.
- **Costs nothing until used.** The tool and its instruction are sent to the
  model only once a statement exists in the conversation.
- `exportPeriodReport` takes `note`, `hideCost`, `drop` and `orient`;
  `mfReportParts(from, to, sections)` lists a statement's tables. With none
  of these the output is byte-for-byte what it was.

### New look (`MF_THEME_V1`, `patch_theme.py`)
Styling only: no database change, and no page, button or figure is moved or
changed.
- **Near-black screens, dark grey rounded cards, blue buttons.** Teal now means
  petrol only; it used to mean both petrol and "press here".
- **Menu:** a white line icon on a coloured tile for each page, quiet section
  headings, a rounded highlight on the open page. On a screen 1000 px or wider
  the menu stays open at the side.
- **Line icons everywhere** in place of emoji, coloured like the text beside
  them. They come from an icon font, so the text in the page is unchanged.
- **Headings are bold white** on every page; a coloured dot or icon beside a
  heading keeps its colour. Menu group names stay grey.
- **Plainer lettering** (Inter) in place of the wide capitals and typewriter
  figures. Both fonts are served from `vendor/` and work offline; Google Fonts
  is no longer loaded.
- Printed bills, statements and PDFs keep their own styling.

### A statement with only what was asked for (`MF_CUSTOM_REPORT_V1`, `patch_custom_report.py`)
Needs `patch_credit_by_fuel.py` first. No database change.
- **Ask the assistant for it**: "statement PDF of oil stock, MSD and HSD
  credit and oil sales for September" gives **one card and one PDF** holding
  those sections and nothing else. Profit and loss, petrol vs diesel, day by
  day, oil and stock, customer credit by fuel, expenses, dues, staff and the
  audit checks can be combined, for any period. Owners only.
- **The assistant chooses the sections; the app prints them.**
  `exportPeriodReport(opt)` takes `{from, to, sections, title}` and prints
  the named sections in the report's own order, renumbered. Each is built by
  the same function as the full report and the Reports page, so a figure
  cannot differ between them. With no options — the menu's Export Report
  (PDF) — the report is byte-for-byte what it was.
- **It still works when the model does not.** The sections are read from the
  wording as well, so the card is prepared by the app when the model forgets
  to, and is put first when the model prepares a stock document instead.
- **It says what is not month-end.** Oil stock, dues and what each customer
  owes are printed as they stand today; the card and the answer say so when
  the period has already ended.
- **Customer credit by fuel** is a report section and a view on Reports
  (💳 CREDIT BY FUEL, with CSV): by fuel, and by customer with received and
  owes today.
- **`patch_ai_assistant.py` now brings an installed assistant up to date**
  instead of stopping at "already applied": it swaps the assistant's block
  for its own version. Run it last, after any patch the assistant should know
  about. Build order does not matter — three orders give the same file.

### Credit by fuel (`MF_CREDIT_FUEL_V1`, `patch_credit_by_fuel.py`)
No database change; nothing is written to the ledger.
- **Business statement → 3. Customer credit** gains two tables. *Credit by
  fuel*: bills in the period, credit given, received and unpaid today, a row
  each for Petrol (MSD) and Diesel (HSD), and for Oil, Other and "MSD/HSD"
  bills where there are any. *Credit given in the period, by customer and
  fuel*.
- **Read, not estimated.** Every credit bill is saved with its fuel and every
  payment row with the bill it settled, so `_creditByFuel(from, to)` only
  adds them up. Given and received are the customer table's totals, split;
  unpaid today less advances held is its "Balance today". The statement
  prints that reconciliation under the table.
- **What cannot be split is shown as such.** A bill saved as "MSD/HSD" is its
  own row, not shared out between petrol and diesel. Money received without a
  bill is its own row. A balance moved between customers is not "credit
  given".
- **Assistant**: "how much diesel credit did we give in September?" — the
  credit tool takes a period and answers from the same engine; the
  statement's card says the split is in it. (Run `patch_ai_assistant.py`
  after this patch.)

### Assistant (`MF_AI_V1`, `patch_ai_assistant.py`)
Needs `db/021_ai_assistant.sql`, the `mf-ai` edge function and a free Groq key
to answer typed questions — steps in `docs/AI_ASSISTANT_SETUP.md`. Without
them the ⚡ buttons still work: they read the app directly.
- **A promised card always exists** (fix, 11 Oct 2026). Asked for "the
  statement pdf of oil stock, MSD, HSD credit, monthly oil sales … of last
  month September", the model answered "tap the card below to download the
  PDF" without calling `document`, so no card was drawn and the figure check
  had nothing to catch. Now, once the model has spoken (`_aiGuard`): a
  document that was asked for and not prepared is prepared by the app itself,
  or its own refusal is shown ("for owners only…"); a sentence that promises a
  document or a CONFIRM card that is not there is dropped or flagged ⚠; and
  the meta line says when the AI's wording was set aside or when nothing was
  looked up. A turn that ended in a card goes back to the model as the card,
  not as "…is ready, tap the button", which it was repeating.
- **A month by name is a period**: "September", "Sept 2026", `2026-09` — for
  the model and for the no-model path, which used to print October for a
  September request. "last moth" is read as last month.
- **Period documents come as a pair**, each card listing its sections: the
  business report (P&L, petrol vs diesel, oil sales and oil stock, expenses)
  and the business statement (transactions, credit, fuel stock, purchases).
- **Everyday words no longer pick a customer** in the no-model path ("oil",
  "credit", "sales", month names); the full name still does.
- **Ask in plain words**, from ✦ ASK in the header, the menu or the dashboard:
  sales and litres for any period, profit and why it moved, petrol vs diesel
  margin, who owes and who is overdue, one customer's account, supplier dues,
  tank levels and when to order, oil stock, staff pay, expenses, tanker loads,
  the audit checks, and how the app itself works.
- **The figures are the app's.** Each answer comes from a tool that wraps the
  existing engine (`_plCore`, `_plExtras`, `_custPosition`, `orderAdvice`,
  `payrollFor`, `_plAuditChecks`, `computeAlerts`…) — there is no second set
  of arithmetic to disagree with Reports. The model picks the tool and words
  the result; it never sees the database. Cards under the answer are drawn
  from the tool result, not from the model's text.
- **Invented figures are caught.** Every amount, litre figure and percentage
  in the model's sentence is checked against what the tools returned (or the
  exact sum or difference of two of them) and flagged ⚠ if it is not there.
- **"Why was profit lower" is arithmetic, not opinion**: the change in fuel
  gross profit is split exactly into a volume part and a margin part, plus
  oil/stock and expenses, and the answer says when the two periods do not
  hold the same number of shifts.
- **A comparison says which way it went, first.** Asked "why was profit
  lower?" on a day it rose, the live model listed the things that pulled it
  down and never said it rose — every figure real, the answer wrong. The
  comparison tools (profit and sales) now open with a verdict written by the
  app ("Net profit ROSE by ₹110: …"), each reason is marked as having raised
  or lowered profit, and the change is the difference of the two figures as
  shown, so it can be checked by eye. A period with a shift missing carries a
  plain caution sentence.
- **Statement PDFs**: customer statement and invoice, business statement and
  business report for a period, staff statement. The assistant opens the
  document the app already prints, from a button on a card.
- **Nothing is recorded without a tap.** "Record ₹5,000 from Kumar by GPay"
  and "make a note…" produce a card showing exactly what will happen; CONFIRM
  runs the app's own save. The activity log line ends "via assistant". A card
  older than 15 minutes refuses.
- **Owners and managers only**, decided on the server. Managers get no
  profit, margins, drawings, business statement or audit checks — those tools
  are not offered to the model for a manager, and refuse if called anyway.
- **The key is not in this file.** The `mf-ai` edge function holds it, checks
  the caller through `mf_ai_gate()` (role, per-minute and per-day limits), and
  falls back to a second model when the first is rate-limited. `mf_ai.usage`
  counts calls and tokens; it has no column for questions or answers.
- **Out of reach is not out of use.** No internet, allowance used up, or the
  server part not installed: the assistant says which, and answers the plain
  questions straight from the tools.
- `submitBulkPayment()` is split at its `confirm()`: the save is now
  `_bulkPayCommit()` — the same lines, moved not rewritten (only the
  activity-log line gains an optional "via" label) — shared by the ledger's
  RECORD button and the assistant's CONFIRM. No figure moves.

### Price revisions at 6 AM (`MF_PRICE_6AM_V1`, `patch_price_change_6am.py`)
No migration: the 6 AM readings ride in `shift_records.meters.rates` (jsonb).
- **Entry.** A revision takes effect at 6 AM, so "PRICE CHANGED AT 6 AM" is
  offered on the Morning shift only. Staff enter the meter reading taken at
  6 AM per machine; litres at the old rate are opening → 6 AM, at the new rate
  6 AM → closing. Typed "litres before / after" are gone, so the split cannot
  disagree with the meters. Each half is rounded to paise.
- **The panel closes on save.** It used to stay open on the next shift and
  block it with "Split is 0.000 L but meters show …".
- **The new rate goes everywhere on save**: rate box, saved rates (synced to
  every phone), rate history stamped 06:00, activity log. A corrected or
  back-filled older shift writes history only and never changes today's rate.
- **Fuel is costed at a moving average.** Each load is blended into what is in
  the tank when it arrives (book stock, capped at tank capacity); each shift is
  costed at the tank's average when it sold. The all-time average barely moved
  after a revision, so profit stayed wrong by nearly the whole revision for
  months. With flat prices the two methods give identical figures; historical
  profit moves only in periods after a cost change.
- **Stock gain / loss on a revision** — stock in the tank at the change × the
  change — is shown on the entry panel, shift detail, P&L cards, CA workings
  (2A-iv), statement, Petrol vs Diesel report and dashboard. It is a memo, not
  an extra profit line: it reaches gross profit as that stock is sold.
- The dashboard no longer raises "cost vs pump rate — check the tanker
  entries" when a recent revision explains the margin; a price cut is listed
  as a stock loss instead.
- Statement and "Pump rate periods" show both rates of a revised shift rather
  than a blended rate.

### Added
- **Payments are records.** Money received used to be added to `paid_back` on
  the bill and nothing else was kept, so a payment had no date of its own, no
  mode and no reference. Every payment now also writes to `ledger_payments` —
  from the per-bill button, the bulk panel, and the credit-back lines on a
  shift — and a customer's page shows a dated payment history grouped by
  reference. `paid_back` is unchanged and still drives every report, so no
  figure moves.
- **Shift locking.** A saved shift could be re-saved or deleted at any time and
  the P&L behind it changed with no record. Locking closes a shift to edits and
  deletion; unlocking is owner-only, requires a reason, and lands in the
  activity log. Clearing history now keeps locked shifts.
- Bulk payback on a customer account. One lump sum is laid across the unpaid
  bills oldest-first, with a live preview of where it lands before recording.
  Excess over the debt is held as an advance. Each bill it touches is stamped
  with a `PAY-` reference, mode and date.
- Net margin and a shift-count warning on the weekly profit widget. A profit
  drop caused by unentered shifts now looks different from a real one.

### Fixed — money
- One profit engine (`_plCore`) behind both the dashboard widget and the
  Reports page. The widget had its own formula: it counted oil, pack and
  counter-stock revenue at the top and none of their margin at the bottom
  while still deducting every shift expense, so selling lubricants made
  reported profit worse.
- Weekly profit is costed at each period's own end. The widget used an
  all-time weighted average, so last week's profit moved every time a tanker
  was recorded.
- The hydrometer draw no longer inflates COGS. Its litres are recovered from
  its rupee value at each shift's own pump rate and removed from the costed
  litres — fuel that went back in the tank was being charged for.
- "Last 7 days" was eight days (`date >= today-7`), and disagreed with both
  the weekly widget and the 7d report range. All three are seven days.
- The KPI tiles netted testing fuel out of revenue in some places and not
  others, so two tiles on one screen showed different revenue.

### Fixed — data integrity
- A delete now reaches other devices. `deleted_at` travels; devices drop their
  own copy instead of pushing the row back up. Deletes are also recoverable
  for the first time.
- The bulk ledger save no longer re-stamps every row. `saveLedger()` runs on
  every change and called `_touch()` on the whole ledger, so all rows shared
  one fresh timestamp — the merge resolves on that, so the last device to sync
  won every row and silently reverted the other's edits.

### Fixed — interface
- Customer cards are equal height and names no longer break mid-word.

### Fixed — repository
- The root `apply_all.sql` was a stale v2.1 copy holding only migrations
  001–003. Running it skipped 004–012, including `009_updated_at`, whose
  absence makes every write to four tables fail into the outbox. It is now a
  stub that refuses to run and points at `db/apply_all.sql`.
- `db/README.md` listed 8 of the 13 migrations.

## [2.1.0] — 2026-08-10

Correctness pass across accounting, dates and sync, plus repository structure.
No visual changes.

### Fixed — money
- Revenue no longer counts credit repayments as sales.
- COGS is the cost of goods **sold**, not stock purchased in the period.
- Supplier dues no longer subtract the payment twice.
- Fuel cost per litre is volume-weighted and never falls back to `basicPrice`.
- Staff advances are no longer expensed twice; wage cost is gross salary + bonus.
- Owner drawings moved below the profit line.
- Excess credit repayment is carried forward as an advance instead of discarded.
- Credit settlement is explicitly oldest-first.
- Loose oil converts litres to units of its source stock item.
- Line-level cost for counter stock, packs and loose oil.
- Money rounded to paise on save.

### Fixed — data integrity
- All dates use local time. UTC dates made night shifts default to the previous
  day and shifted month boundaries by one at each end.
- Re-saving a shift no longer double-deducts stock or duplicates ledger rows.
- Deleting a shift reverses stock and removes the credit rows it created.
- `clearHistory` now clears the server too.
- Offline writes are queued and retried instead of silently lost.
- Sync merges by id instead of replacing local data wholesale.
- Unique ids: `Date.now() + Math.random()` collided within a millisecond.

### Fixed — validation
- Mid-shift price-change split is checked against the metered litres.
- Meter continuity between consecutive shifts is checked.
- Testing fuel is entered in litres so it leaves tank stock.

### Added
- **Dip & Variation** — physical tank dip against book stock, cumulative.
- Carry-forward of the previous shift's closing meter readings.
- "n unsent" chip showing queued offline writes.

### Fixed — platform
- Real `sw.js`; the blob-URL service worker was rejected by Chrome and offline
  never worked.
- Static `manifest.json` instead of a generated blob.
- Polling every 5 minutes instead of 30 seconds (~4 GB/month of egress against
  a 5 GB free-tier allowance).
- Customer, staff, supplier and item names escaped before interpolation.

### Repository
- `deploy.yml` moved to `.github/workflows/` — it was in the root named
  `manifuels_complete_setup.sql` and had never run.
- Nightly `pg_dump` backup workflow, which also keeps the free-tier project
  from auto-pausing.
- Schema reconstructed into `db/001`–`005`; RLS and `station_id` staged as
  `db/006_rls_and_auth.sql.pending`.
- `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`.
