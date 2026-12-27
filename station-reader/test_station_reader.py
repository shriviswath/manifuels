"""python3 -m unittest test_station_reader   (from this folder)

The pages here are rebuilt from photos of the screen with made-up figures, not saved from the machine."""
import threading, unittest, urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock
import station_reader as R

NOZ = [("1-1", "HSD", "100.27", "1500100.10", "1.99", "200.00"), ("1-2", "HSD", "0.00", "1200200.20", "0.00", "0.00"),
       ("2-3", "MS", "108.75", "1800300.30", "1.84", "200.00"), ("2-4", "MS", "108.75", "800400.40", "1.84", "200.00")]
def pump(noz=NOZ, by_row=True):
    cells = [[f"Gilbarco[{n}]", f"Product :{p}", f"RSP: {r}", f"ToT: {t}", "Mode: RFID Auth", f"Vol :{v} Ltr.", f"Amt:{a} Rs."] for n, p, r, t, v, a in noz]
    rows = zip(*cells) if by_row else cells
    return "<script>var x='ToT: 1';</script><a>Stop</a><a>Start</a><table>" + "".join(
        "<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</table>"
def tank():
    def one(cap, vol, dip, temp): return "".join(f"<tr><td>{k}</td><td>: {v}</td></tr>" for k, v in [
        ("Capacity", cap), ("NET VOLUME(Ltr)", vol), ("Density Status", "ErrorCode(199)"), ("Density@15(kg/m3)", "-"), ("Density(kg/m3)", 0),
        ("Den. Float Height", 0), ("Dip(mm)", dip), ("Gross Volume(Ltr)", vol), ("Water Dip(mm)", "0.00"), ("Water(Ltr)", "0.00"),
        ("Temperature(C)", temp), ("Ullage(Ltr)", "7999.50"), ("Todays Sale(Ltr)", "700.00"), ("Month Till Date(Ltr)", "18000.00"), ("Delivery", "Idle")])
    return ("<table>" + one(15000, "7000.50", "840.00", "28.60") + "</table><table>" + one(20000, "9000.25", "900.00", "28.90") + "</table>"
            "<table><tr><th>TANK NO.</th><th>PRODUCT</th><th>VOLUME(LTR.)</th><th>DIP(MM.)</th><th>CAPACITY(LTR.)</th></tr>"
            "<tr><td>1</td><td>MS</td><td>7000.50</td><td>840.00</td><td>15000.00</td></tr>"
            "<tr><td>2</td><td>HSD</td><td>9000.25</td><td>900.00</td><td>20000.00</td></tr></table>")

class Pages(unittest.TestCase):
    def test_pump_either_layout(self):
        for by_row in (True, False):
            z = R.read_pumps(pump(by_row=by_row))
            self.assertEqual([(x["nozzle"], x["product"], x["price"], x["total"], x["amount"]) for x in z],
                             [(n, p, float(r), float(t), float(a)) for n, p, r, t, v, a in NOZ])
    def test_tanks(self):
        t = R.read_tanks(tank())
        self.assertEqual([(x["product"], x["volume"], x["dip_mm"], x["water"], x["temp"]) for x in t],
                         [("MS", 7000.50, 840.0, 0, 28.6), ("HSD", 9000.25, 900.0, 0, 28.9)])
    def test_changed_page_is_refused(self):
        for bad in (pump().replace("ToT: 800400.40", "ToT: --"), "<p>Login</p>"):
            with self.assertRaises(R.NotUnderstood): R.read_pumps(bad)
        with self.assertRaises(R.NotUnderstood): R.read_tanks(tank().replace("<td>7000.50</td>", "<td>1.00</td>"))

class Sales(unittest.TestCase):
    def go(self, was, now, litres=2.0, amount=200.0):
        return R.sales_between({"1-1": was}, [dict(nozzle="1-1", product="HSD", price=100.27, total=now, litres=litres, amount=amount)], "t")
    def test_one(self):
        s, _ = self.go(100.0, 102.0); self.assertEqual((s[0]["amount"], s[0]["single"]), (200.0, True))
    def test_missed_readings_keep_every_litre(self):
        s, _ = self.go(100.0, 110.0); self.assertEqual((s[0]["to"] - s[0]["from"], s[0]["amount"], s[0]["single"]), (10.0, 1002.7, False))
    def test_backwards_or_huge_is_not_a_sale(self):
        for now in (99.0, 900000.0):
            s, notes = self.go(100.0, now); self.assertEqual((s, len(notes)), ([], 1))
    def test_first_reading_is_not_a_sale(self):
        self.assertEqual(R.sales_between({}, R.read_pumps(pump()), "t"), ([], []))

class Station(unittest.TestCase):
    def setUp(self):
        t = self; t.seen = []; t.noz = list(NOZ); t.kick = False; t.redirect = False
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def out(self, body, code=200, **h):
                self.send_response(code)
                for k, v in h.items(): self.send_header(k.replace("_", "-"), v)
                self.end_headers(); self.wfile.write(body.encode())
            def do_GET(self):
                t.seen.append("GET " + self.path)
                form = '<input name="userId" type="text"><input name="passWd" type="password">'
                if self.path == "/login_page.php" or "ok=1" not in (self.headers.get("Cookie") or "") or t.kick:
                    t.kick = False; return self.out(form)
                if t.redirect: return self.out("", 302, Location="/pump_control.php")
                self.out({"/status_pump.php": pump(t.noz), "/status_tank.php": tank()}[self.path])
            def do_POST(self):
                t.seen.append("POST " + self.path)
                f = urllib.parse.parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
                good = f == {"txt_username": ["view"], "txt_password": ["x&y"], "bos_session": ["BESSAR"], "btn_clicked": ["1"]}
                self.out("1" if good else "3", 200, **({"Set_Cookie": "ok=1"} if good else {}))
        t.srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=t.srv.serve_forever, daemon=True).start()
        t.addCleanup(t.srv.server_close); t.addCleanup(t.srv.shutdown)
        t.m = R.Machine(f"http://127.0.0.1:{t.srv.server_port}", "view", "x&y")
    def test_only_the_listed_pages(self):
        self.m.read()
        self.assertEqual(self.seen, ["GET /login_page.php", "POST /function_logincheck.php", "GET /status_pump.php", "GET /status_tank.php"])
        self.seen.clear()
        for path, form in (("/pump_control.php", None), ("/status_pump.php?stop=1", None), ("/status_pump.php", {"stop": 1}), ("/configure.php", None)):
            with self.assertRaises(R.Refused): self.m._open(path, form)
        self.assertEqual(self.seen, [])
    def test_redirect_to_control_is_not_followed(self):
        self.m.read(); self.redirect = True; self.seen.clear()
        with self.assertRaises(R.Refused): self.m.read()
        self.assertEqual(self.seen, ["GET /status_pump.php"])
    def test_wrong_password_is_tried_once(self):
        self.m.password = "bad"
        with self.assertRaises(R.Refused): self.m.read()      # main() stops on this
        self.assertEqual(sum(x.startswith("POST") for x in self.seen), 1)
    def test_logged_out_then_back(self):
        self.m.read(); self.kick = True
        with self.assertRaises(R.LoggedOut): self.m.read()
        self.assertEqual(len(self.m.read()[0]), 4)
    def test_no_internet_keeps_the_sale(self):
        import os, tempfile
        path, sent = os.path.join(tempfile.mkdtemp(), "s.json"), []
        state = R.load_state(path)
        with mock.patch.object(R, "log"), mock.patch.object(R, "push", side_effect=lambda c, n, t, s: sent.append(list(s))) as push:
            R.step(self.m, {}, state, path)
            self.noz[0] = ("1-1", "HSD", "100.27", "1500102.09", "1.99", "200.00")
            ok, push.side_effect = push.side_effect, OSError("no internet")
            with self.assertRaises(OSError): R.step(self.m, {}, state, path)
            state = R.load_state(path)                       # power cut: only the file survives
            push.side_effect = ok; R.step(self.m, {}, state, path); R.step(self.m, {}, state, path)
        self.assertEqual([[x["amount"] for x in s] for s in sent], [[], [200.0], []])
    def test_will_not_start_while_a_page_is_unknown(self):
        with mock.patch.dict(R.SITE, pump=None), self.assertRaises(SystemExit): R.Machine("http://127.0.0.1", "a", "b")

if __name__ == "__main__": unittest.main()
