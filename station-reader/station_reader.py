#!/usr/bin/env python3
"""
ManiFuels station reader — MF_STATION_V1

Runs on a small computer at the station. Opens the automation machine's PUMP
STATUS and TANK STATUS pages the way a browser does, and sends the figures to
the app. Python 3.8+, nothing to install.

READ ONLY. It can open the pages listed in SITE and nothing else: any other
address, a redirect to one included, is refused before it is sent. The single
form it ever fills in is the login. There is no code here for pump control,
price, interlock or settings.

  python3 station_reader.py --check page.html     read a saved page, send nothing
  python3 station_reader.py --once                one reading, print it, send nothing
  python3 station_reader.py                       run

Settings: reader.json beside this file (copy reader.example.json). It holds a
password and the reader key: never upload it anywhere.
"""
import html.parser, http.cookiejar, json, os, re, sys, time
import urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))

# The only paths this program may open, as seen on the station's screen.
SITE = {
    "login": "/login_page.php",
    "login_post": "/function_logincheck.php",   # the only address a form is sent to
    "pump":  "/status_pump.php",
    "tank":  "/status_tank.php",
}
# Set to True once --once has shown the same figures as the machine's own screen.
# Until then the reader sends nothing: the pages may fill in their figures with a
# second request, and that address is not known yet.
VERIFIED = False
MAX_JUMP = 20000.0        # litres on one nozzle between two readings; more is a misread


class Refused(Exception): pass
class NotUnderstood(Exception): pass
class LoggedOut(Exception): pass


# ── reading a page ──────────────────────────────────────────────────────────
class _Page(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.text, self.inputs, self._skip = [], [], 0
    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"): self._skip += 1
        if tag == "input": self.inputs.append(dict(attrs))
    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip: self._skip -= 1
    def handle_data(self, d):
        if not self._skip and d.strip(): self.text.append(d.strip())

def parse(markup):
    p = _Page(); p.feed(markup); p.close()
    return p

NUM = r"(-?[\d,]+(?:\.\d+)?)"
def _all(text, label, value=NUM):
    return re.findall(label + r"\s*:\s*" + value, text, flags=re.I)
def _f(s): return float(s.replace(",", ""))

def _columns(text, count, fields, what):
    """Each label appears once per nozzle (or tank), always in the same order,
    whether the page is laid out by row or by column. If any label is missing
    or repeated the whole page is refused: a wrong figure is worse than none."""
    out = [dict() for _ in range(count)]
    for key, label, value, conv in fields:
        got = _all(text, label, value)
        if len(got) != count:
            raise NotUnderstood(f"{what}: {len(got)} × '{key}' for {count} {what}s")
        for o, v in zip(out, got): o[key] = conv(v)
    return out

def read_pumps(markup):
    text = " ".join(parse(markup).text)
    names = re.findall(r"\[\s*(\d+\s*-\s*\d+)\s*\]", text)
    if not names or len(set(names)) != len(names):
        raise NotUnderstood("no nozzles on the page")
    rows = _columns(text, len(names), [
        ("product", "Product", r"(MS|HSD)\b", str.upper),
        ("price",   "RSP", NUM, _f),
        ("total",   "ToT", NUM, _f),
        ("litres",  r"\bVol", NUM, _f),
        ("amount",  r"\bAmt", NUM, _f)], "nozzle")
    for r, n in zip(rows, names): r["nozzle"] = n.replace(" ", "")
    return rows

def read_tanks(markup):
    text = " ".join(parse(markup).text)
    n = len(_all(text, r"NET VOLUME\s*\(Ltr\)"))
    if not n: raise NotUnderstood("no tanks on the page")
    rows = _columns(text, n, [
        ("capacity", r"\bCapacity", NUM, _f),
        ("volume",   r"NET VOLUME\s*\(Ltr\)", NUM, _f),
        ("dip_mm",   r"(?<!Water )\bDip\s*\(mm\)", NUM, _f),
        ("water",    r"\bWater\s*\(Ltr\)", NUM, _f),
        ("temp",     r"Temperature\s*\(C\)", NUM, _f)], "tank")
    # The products are only named in the small table under the tanks.
    table = re.findall(r"\b(\d+)\s+(MS|HSD)\s+" + NUM, text)
    if len(table) != n: raise NotUnderstood("tank table does not match the tanks")
    for r, (_, product, vol) in zip(rows, table):
        if abs(_f(vol) - r["volume"]) > 0.01: raise NotUnderstood("tank table is in another order")
        r["product"] = product
    return rows


# ── sales, from the meters ──────────────────────────────────────────────────
def sales_between(last, nozzles, at):
    """The running total never loses litres, even if a reading is missed. The
    'last sale' figures are used only when they explain the whole movement."""
    out, notes = [], []
    for z in nozzles:
        was = last.get(z["nozzle"])
        last[z["nozzle"]] = z["total"]
        if was is None or z["total"] == was: continue
        moved = round(z["total"] - was, 2)
        if moved < 0 or moved > MAX_JUMP:
            notes.append(f"nozzle {z['nozzle']}: meter went {was} → {z['total']}; not counted as a sale")
            continue
        single = abs(moved - z["litres"]) <= 0.011
        out.append({"nozzle": z["nozzle"], "product": z["product"], "from": was, "to": z["total"],
                    "amount": z["amount"] if single else round(moved * z["price"], 2),
                    "single": single, "at": at})
    return out, notes


# ── the machine ─────────────────────────────────────────────────────────────
class Machine:
    def __init__(self, base, user, password):
        self.base = urllib.parse.urlsplit(base)
        if self.base.scheme != "http" or self.base.path not in ("", "/"):
            raise SystemExit("reader.json: 'machine' should look like http://10.0.0.1")
        missing = [k for k, v in SITE.items() if not v]
        if missing:
            raise SystemExit("Not ready: page address not known yet for " + ", ".join(missing))
        self.user, self.password = user, password
        me = self
        class Guard(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                me.allowed(newurl, "GET")
                return super().redirect_request(req, fp, code, msg, headers, newurl)
        self.http = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), Guard(),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.logged_in = False

    def allowed(self, url, method):
        u = urllib.parse.urlsplit(url)
        pages = {SITE["login"], SITE["pump"], SITE["tank"]}
        ok = (u.scheme, u.netloc) == (self.base.scheme, self.base.netloc) and not u.query and (
            (method == "GET" and u.path in pages) or (method == "POST" and u.path == SITE["login_post"]))
        if not ok: raise Refused(f"{method} {u.path or url} is not one of the reader's pages")

    def _open(self, path, form=None):
        url = f"{self.base.scheme}://{self.base.netloc}{path}"
        self.allowed(url, "POST" if form else "GET")
        data = urllib.parse.urlencode(form).encode() if form else None
        with self.http.open(urllib.request.Request(url, data=data), timeout=15) as r:
            return r.read(2_000_000).decode("utf-8", "replace")

    def login(self):
        self._open(SITE["login"])                  # starts the session, as a browser would
        answer = self._open(SITE["login_post"], {
            "txt_username": self.user, "txt_password": self.password,
            "bos_session": "BESSAR", "btn_clicked": "1"}).strip().strip('"')
        if answer != "1":
            # Stop, never retry: repeated wrong logins could lock the station's account.
            raise Refused("the machine did not accept the login")
        self.logged_in = True

    def page(self, which):
        if not self.logged_in: self.login()
        m = self._open(SITE[which])
        if any((f.get("type") or "").lower() == "password" for f in parse(m).inputs):
            self.logged_in = False
            raise LoggedOut("the machine asked for the login again")
        return m

    def read(self):
        try:
            return read_pumps(self.page("pump")), read_tanks(self.page("tank"))
        except NotUnderstood:
            self.logged_in = False                 # it may be a login page in another form
            raise


# ── sending ─────────────────────────────────────────────────────────────────
def push(cfg, nozzles, tanks, sales):
    body = json.dumps({"p_key": cfg["reader_key"], "p": {"nozzles": nozzles, "tanks": tanks, "sales": sales}}).encode()
    req = urllib.request.Request(cfg["app_url"].rstrip("/") + "/rest/v1/rpc/mf_station_push", data=body, headers={
        "apikey": cfg["app_key"], "Authorization": "Bearer " + cfg["app_key"], "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)

def load_state(path):
    try:
        with open(path, encoding="utf-8") as f: s = json.load(f)
        return {"last": dict(s["last"]), "queue": list(s["queue"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"last": {}, "queue": []}

def save_state(path, state):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(state, f); f.flush(); os.fsync(f.fileno())
    os.replace(path + ".tmp", path)      # a power cut leaves the old file or the new one, never half

def log(*a): print(datetime.now().strftime("%d-%m %H:%M:%S"), *a, flush=True)

def step(machine, cfg, state, state_path):
    nozzles, tanks = machine.read()
    new, notes = sales_between(state["last"], nozzles, datetime.now(timezone.utc).isoformat())
    for n in notes: log("!", n)
    state["queue"] += new
    if new or notes or not os.path.exists(state_path): save_state(state_path, state)
    batch = state["queue"][:200]
    push(cfg, nozzles, tanks, batch)
    if batch:
        del state["queue"][:len(batch)]
        save_state(state_path, state)
        log(f"{len(batch)} sale(s) sent")

def main():
    if sys.argv[1:2] == ["--check"] and len(sys.argv) == 3:
        with open(sys.argv[2], encoding="utf-8", errors="replace") as f: m = f.read()
        for name, fn in (("nozzles", read_pumps), ("tanks", read_tanks)):
            try: print(name, json.dumps(fn(m), indent=1))
            except NotUnderstood as e: print(name, "— not on this page:", e)
        return
    try:
        with open(os.path.join(HERE, "reader.json"), encoding="utf-8") as f: cfg = json.load(f)
    except OSError:
        sys.exit("Copy reader.example.json to reader.json and fill it in first.")
    machine = Machine(cfg["machine"], cfg["user"], cfg["password"])
    if sys.argv[1:] == ["--once"]:
        print(json.dumps(dict(zip(("nozzles", "tanks"), machine.read())), indent=1)); return
    if sys.argv[1:]: sys.exit(__doc__)
    if not VERIFIED: sys.exit("Not checked against the real machine yet. Use --once and compare with its screen.")
    every = max(5, int(cfg.get("every_seconds", 10)))
    path = os.path.join(HERE, "reader-state.json")
    state, fails = load_state(path), 0
    log("Reader started. Read only.")
    while True:
        try:
            step(machine, cfg, state, path); fails = 0
        except Refused as e:
            sys.exit(f"Stopped: {e}")
        except (OSError, ValueError, NotUnderstood, LoggedOut) as e:   # URLError is an OSError
            fails += 1; log("!", type(e).__name__, e)
        # Back off when something is wrong, so a wrong password is not tried over and over.
        time.sleep(every if not fails else min(600, every * 2 ** min(fails, 6)))

if __name__ == "__main__":
    main()
