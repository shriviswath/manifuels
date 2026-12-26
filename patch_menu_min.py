#!/usr/bin/env python3
"""
MF_MENU_MIN_V1 — on a screen 1000 px or wider the menu can be minimized, so the
page takes the full width. Needs patch_theme.py first.

  M1  The three-line button shows on wide screens too. There it hides the menu
      and brings it back; on a phone it works as before.
  M2  The choice is remembered on that computer (localStorage mf_menu_min).
  M3  While the menu is hidden, pages drop their own width limit.

Usage:  python3 patch_menu_min.py [path/to/index.html]   (idempotent)
"""
import os, re, shutil, subprocess, sys, tempfile

PATH = sys.argv[1] if len(sys.argv) > 1 else "index.html"
SENTINEL = "MF_MENU_MIN_V1"

HUNKS = [
    ("M1 button",
     '<button class="hamburger" id="hamburger-btn" onclick="toggleMenu()">',
     '<button class="hamburger" id="hamburger-btn" onclick="toggleMenu()" title="Menu" aria-label="Show or hide the menu">'),
    ("M1/M2 toggle",
     """function toggleMenu(){
  document.getElementById('sidebar').classList.toggle('open');""",
     """// MF_MENU_MIN_V1: on a wide screen the menu stays open; the button minimizes it.
try{ if(localStorage.getItem('mf_menu_min')==='1') document.documentElement.classList.add('mf-menu-min'); }catch(e){}
function toggleMenu(){
  if(window.matchMedia('(min-width:1000px)').matches){
    const min=document.documentElement.classList.toggle('mf-menu-min');
    try{ localStorage.setItem('mf_menu_min',min?'1':'0'); }catch(e){}
    return;
  }
  document.getElementById('sidebar').classList.toggle('open');"""),
    ("M1/M3 rules",
     """  #menu-overlay,#hamburger-btn,header .logo{display:none!important}
  #app-wrapper{padding-left:236px}
  header{justify-content:flex-end}
""",
     """  /* MF_MENU_MIN_V1: .mf-menu-min on <html> = menu hidden, page full width */
  #menu-overlay,html:not(.mf-menu-min) header .logo{display:none!important}
  html:not(.mf-menu-min) #app-wrapper{padding-left:236px}
  html:not(.mf-menu-min) header{justify-content:flex-end}
  .mf-menu-min #sidebar{left:-260px;visibility:hidden}
  .mf-menu-min .dash-wrap,.mf-menu-min .page>div[style*="max-width:1"]{max-width:none!important}
"""),
]


def main():
    src = open(PATH, encoding="utf-8").read()
    if SENTINEL in src:
        print(f"Nothing to do — {SENTINEL} already applied."); return
    out = src
    for name, old, new in HUNKS:
        if out.count(old) != 1:
            sys.exit(f"✗ {name}: anchor not found once — nothing written")
        out = out.replace(old, new); print("  ✓", name)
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
