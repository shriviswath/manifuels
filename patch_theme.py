#!/usr/bin/env python3
"""
MF_THEME_V1 — new look: near-black screens, dark grey cards, blue actions, and
a menu with a white line icon on a coloured tile for each page.

Styling only. No page, button, figure or calculation is moved or changed.

  T1  Colours: the :root palette, plus --accent (buttons, focus, selected).
      --petrol used to be both "petrol" and "button"; it now means petrol only.
  T2  Lettering: Inter, served from vendor/. The names 'Syne' and
      'JetBrains Mono' are written in well over a thousand inline styles and in
      the charts, so they are pointed at Inter here instead of being rewritten.
  T3  Icons: vendor/mf-icons.woff2 draws the app's symbols (fuel pump, ledger,
      bell …) as Lucide line icons in the colour of the text around them. The
      characters in the page stay as they were. Printed documents use Arial
      and are not affected.
  T4  Menu: section headings, rounded highlight, coloured icon tiles. On a
      screen 1000 px or wider it stays open at the side.

Usage:  python3 patch_theme.py [path/to/index.html]   (idempotent)
sw.js is changed separately, so both font files work offline.
"""
import os, re, shutil, subprocess, sys, tempfile

PATH = sys.argv[1] if len(sys.argv) > 1 else "index.html"
SENTINEL = "MF_THEME_V1"

ICONS = ("U+2139,U+21BA,U+21BB,U+23F0,U+23F1,U+23FB,U+24D8,U+2600,U+2695,U+2696,U+2699,U+26A0,U+26A1,"
         "U+26FD,U+2705,U+270E,U+2713,U+2715,U+2717,U+2726,U+2795,U+27A4,U+2B07,U+1F300-1FAFF")

FONT_OLD = '<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600;700&family=Syne:wght@400;700;800&display=swap" rel="stylesheet">\n'
FONT_NEW = "<style>\n/* MF_THEME_V1: both names below are Inter; see patch_theme.py */\n" + "".join(
    f"@font-face{{font-family:'{n}';src:url(vendor/inter.woff2) format('woff2');font-weight:400 800;font-display:swap}}\n"
    f"@font-face{{font-family:'{n}';src:url(vendor/mf-icons.woff2) format('woff2');font-weight:400 800;font-display:block;unicode-range:{ICONS}}}\n"
    for n in ("Syne", "JetBrains Mono")) + "</style>\n"

ROOT_OLD = """--bg:#121212;--s1:#181818;--s2:#1F1F1F;--s3:#262626;--border:#2F2F2F;--border2:#3D3D3D;
/* Accents carry meaning (MSD / HSD / shortage / surplus) — unchanged.        */
--petrol:#00d4a0;--diesel:#ffb020;--blue:#4da6ff;--red:#ff4d6a;--green:#3ddc84;--purple:#b57bff;
--text:#FFFFFF;--muted:#AAAAAA;--dim:#6E6E6E}"""
ROOT_NEW = """--bg:#000000;--s1:#161618;--s2:#1C1C1E;--s3:#2A2A2D;--border:#2C2C2F;--border2:#434347;
/* These carry meaning (MSD / HSD / shortage / surplus).                      */
--petrol:#00d4a0;--diesel:#ffb020;--blue:#4da6ff;--red:#ff4d6a;--green:#3ddc84;--purple:#c58bff;
/* MF_THEME_V1: --accent = filled buttons, --accent-t = the same blue as text. */
--accent:#0A6FE0;--accent-t:#5EB0FF;
--text:#FFFFFF;--muted:#A9A9B0;--dim:#8A8A91}"""

CSS = r"""<style>
/* ── MF_THEME_V1 ── kept last so it wins over the rules above it ───────────── */
html{background:var(--bg)}
body{font-variant-numeric:tabular-nums;-webkit-font-smoothing:antialiased}
button,input,select,textarea{font-variant-numeric:inherit}
input,select,textarea{color-scheme:dark}
[style*="Syne"][style*="letter-spacing"],#login-overlay [style*="letter-spacing"]{letter-spacing:.2px!important}
.logo,header .logo,.sidebar-logo{letter-spacing:.3px}
.shift-btn,.nav-current,.save-btn,.lbl,.sec,.card-head,.tblock-title,.bal-title,.stock-tbl th,.data-tbl th,.spill,.sa-chip,
.sb-t,.badge,.chart-title,.btn,.toast,.rv-h,.cust-box-t,.cust-actions button,.dash-greeting,.dash-quick-btn,.kpi-label,
.dash-card-title,.mini-lbl,.recent-shift-pill,.fuel-tank-name,.sc-title,.sc-btn,.range-btn,.pl-title,.pl-card .pl-lbl,
.pl-band-t,.wk-title,.wk-sec,.wk-tbl th,#aiBtn,.ai-title,.ai-card-t,.ai-tbl th,.ai-link,.ai-confirm{letter-spacing:.2px}

/* blue = something you can press or have selected */
.logo span,.sidebar-logo span,.nav-current span,.dash-greeting span,.alert-action,.dash-card-link:hover,.ai-mark,.ai-link,.ai-empty-m,
.wk-sec,.wk-sched>summary,.add-btn:hover,.range-btn:hover,.dash-quick-btn:hover,.ai-chip:hover:not(:disabled){color:var(--accent-t)}
.save-btn,.dash-quick-btn.primary,.dash-quick-btn.primary:hover,.sc-btn-confirm:not(.warn):not(.danger),.ib-yes,.ai-confirm,.ai-send{background:var(--accent);border-color:var(--accent);color:#fff}
[style*="background:var(--petrol)"][style*="color:#000"],[style*="background: var(--petrol)"][style*="color: rgb(0, 0, 0)"]{background:var(--accent)!important;color:#fff!important}
input:focus,textarea:focus,select:focus,.date-inp:focus,input.d:focus,.ai-compose textarea:focus,.ai-ex:hover,.add-btn:hover,
.range-btn:hover,.dash-quick-btn:hover,.ai-chip:hover:not(:disabled),.toast,#install-banner{border-color:var(--accent)}
.range-btn.active{background:var(--s3);border-color:var(--border2);color:#fff}
[style*="cursor:pointer"][style*="color:var(--petrol)"],#login-overlay span[style*="--petrol"]{color:var(--accent-t)!important}
#plQuickBtn,#aiBtn,#user-chip{background:var(--s3)!important;border-color:transparent!important;color:var(--text)!important}
.ai-bub{background:rgba(10,111,224,.28);border-color:rgba(94,176,255,.35)}
.ai-dots i{background:var(--accent-t)}
input[type=checkbox],input[type=radio]{accent-color:var(--accent)!important}
button:focus-visible{outline:2px solid var(--accent-t);outline-offset:2px}

/* surfaces */
header,nav{background:var(--bg)}
nav{border-bottom-color:transparent}
.nav-current{font-size:17px;font-weight:700}
.top-bar{background:var(--bg)}
.card,.dash-card,.kpi,.dash-hero,.tblock,.sbox,.chart-wrap,.pl-card,.bal-box,.wk,.pl-recon,.pl-warn{border-radius:14px}
.card,.dash-card,.kpi,.dash-hero,.tblock,.sbox,.chart-wrap,.pl-card{border-color:transparent}
.dash-hero{background:transparent;padding:4px 2px}
.dash-hero::before{display:none}
.alert-item,.recent-item,.overdue-item,.mini-card,.fuel-tank,.total-row,.cust-box,.wk-chk{border-radius:10px}
.alert-item,.overdue-item{border-left:0}
.btn,.save-btn,.dash-quick-btn,.range-btn,.sc-btn,.shift-pill,.ai-confirm,.add-btn{border-radius:10px}
.dash-quick-btn{border-color:transparent;font-size:12px;padding:10px 14px}
.dash-quick-btn:not(.primary):not(:hover){background:var(--s3)}
input[type=number],input[type=text],input[type=password],textarea,select,.date-inp{border-radius:9px;border-color:var(--border2)}

/* figures: coloured icon and name, white number */
.kpi[class],.pl-card[class],.pl-recon{border-left:0}
.kpi-top{justify-content:flex-start;gap:7px}
.kpi-icon{order:-1;font-size:16px;opacity:1;line-height:1}
.kpi-label{font-size:11.5px}
.kpi[class] .kpi-value{color:var(--text)}
.kpi.petrol .kpi-label,.kpi.petrol .kpi-icon{color:var(--petrol)}.kpi.diesel .kpi-label,.kpi.diesel .kpi-icon{color:var(--diesel)}
.kpi.blue .kpi-label,.kpi.blue .kpi-icon{color:var(--accent-t)}.kpi.green .kpi-label,.kpi.green .kpi-icon{color:var(--green)}
.kpi.red .kpi-label,.kpi.red .kpi-icon{color:var(--red)}.kpi.purple .kpi-label,.kpi.purple .kpi-icon{color:var(--purple)}
.alert-item .alert-icon{color:var(--accent-t)}.alert-item.warn .alert-icon{color:var(--diesel)}
.alert-item.danger .alert-icon{color:var(--red)}.alert-item.ok .alert-icon{color:var(--green)}

/* headings: bold white. A coloured dot or icon beside one keeps its colour; menu group names stay grey */
.logo span,.sidebar-logo span,.dash-greeting span,.sec,.card-head,.tblock-title,.bal-title,.chart-title,.dash-card-title,.kpi[class] .kpi-label,
.pl-title,.pl-title #pl_period,.pl-card .pl-lbl,.pl-band-t,.wk-title,.wk-sec,.rv-h,.cust-box-t,.sb-t,.sc-title,.ai-title,.ai-card-t,.ai-empty-l,
.stock-tbl th,.data-tbl th,.wk-tbl th,.ai-tbl th,.fuel-tank-name,.ts-name,
:is(div,span,b)[style*="Syne"][style*="letter-spacing"]:is([style*=";color:var(--muted)"],[style*=";color:var(--petrol)"],[style*=";color:var(--blue)"]),
div[style*="Syne"][style*="font-weight:800;font-size:13px;color:var(--"],#login-overlay [style*="letter-spacing:5px"] span{color:var(--text)!important;font-weight:800!important}
.fuel-tank-name[style*="petrol"]::first-letter{color:var(--petrol)}.fuel-tank-name[style*="diesel"]::first-letter{color:var(--diesel)}

/* menu */
#sidebar{background:var(--s1);border-right-color:var(--border)}
.sidebar-header{border-bottom:0;padding:18px 20px 6px}
.sidebar-nav{padding:4px 10px 18px}
.sidebar-section{font-size:12px;font-weight:600;letter-spacing:0;color:var(--muted);text-transform:lowercase;padding:16px 10px 6px}
.sidebar-section::first-letter{text-transform:uppercase}
#sidebar .nav-tab{font-weight:500;font-size:14.5px;letter-spacing:0;color:var(--text);padding:8px 10px;border-left:0;border-radius:10px;min-height:44px}
#sidebar .nav-tab.active{background:var(--s3);color:var(--text)}
#sidebar .nav-tab:hover:not(.active){background:rgba(255,255,255,.05)}
#sidebar .tab-icon{--t:#636368;display:inline-flex;align-items:center;justify-content:center;flex:0 0 28px;width:28px;height:28px;border-radius:7px;background:var(--t);color:#fff;font-size:17px;line-height:1}
#sidebar .owner-badge{font-size:12px;color:var(--muted);opacity:1}
#sidebar .nav-tab[onclick*="'entry'"] .tab-icon,#sidebar .nav-tab[onclick*="'stock'"] .tab-icon,#sidebar .nav-tab[onclick*="'fuelload'"] .tab-icon{--t:#DB7500}
#sidebar .nav-tab[onclick*="'tally'"] .tab-icon,#sidebar .nav-tab[onclick*="'ledger'"] .tab-icon,#sidebar .nav-tab[onclick*="'order'"] .tab-icon{--t:#1F9A44}
#sidebar .nav-tab[onclick*="'report'"] .tab-icon,#sidebar .nav-tab[onclick*="'oilreg'"] .tab-icon,#sidebar .nav-tab[onclick*="'dip'"] .tab-icon,#sidebar .nav-tab[onclick*="mfAiOpen"] .tab-icon{--t:#0A7CF0}
#sidebar .nav-tab[onclick*="'staff'"] .tab-icon,#sidebar .nav-tab[onclick*="'drawings'"] .tab-icon,#sidebar .nav-tab[onclick*="'notes'"] .tab-icon{--t:#A64FD6}
@media screen and (min-width:1000px){
  #sidebar{left:0;width:236px}
  #menu-overlay,#hamburger-btn,header .logo{display:none!important}
  #app-wrapper{padding-left:236px}
  header{justify-content:flex-end}
  nav{padding:0 20px}
}
@media(max-width:640px){.kpi-value{font-size:19px}.kpi-label{font-size:11px}}
</style>
"""

HUNKS = [
    ("T2/T3 fonts from vendor/", FONT_OLD, FONT_NEW),
    ("T1 palette", ROOT_OLD, ROOT_NEW),
    ("browser bar colour", '<meta name="theme-color" content="#00d4a0">', '<meta name="theme-color" content="#000000">'),
]


def main():
    src = open(PATH, encoding="utf-8").read()
    if SENTINEL in src:
        print("Nothing to do — MF_THEME_V1 already applied."); return
    out = src
    for name, old, new in HUNKS:
        if out.count(old) != 1:
            sys.exit(f"✗ {name}: anchor not found once — nothing written")
        out = out.replace(old, new); print("  ✓", name)
    i = out.rfind("</body>")
    if i < 0:
        sys.exit("✗ </body> not found — nothing written")
    out = out[:i] + CSS + out[i:]; print("  ✓ theme rules")
    scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", out, flags=re.S | re.I)
    with tempfile.TemporaryDirectory() as td:
        for n, js in enumerate(scripts):
            p = os.path.join(td, f"s{n}.js"); open(p, "w", encoding="utf-8").write(js)
            r = subprocess.run(["node", "--check", p], capture_output=True, text=True)
            if r.returncode:
                sys.exit(f"✗ node --check failed on script #{n}:\n{r.stderr}\nNothing written.")
    shutil.copyfile(PATH, PATH + ".bak")
    open(PATH, "w", encoding="utf-8").write(out)
    print(f"✓ {SENTINEL} applied; node --check passed on {len(scripts)} script(s); backup {PATH}.bak")


if __name__ == "__main__":
    main()
