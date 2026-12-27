#!/usr/bin/env python3
"""
Removes the "Nayara app stock" dashboard box (MF_STOCKBOX_V1) by undoing the
hunks of patch_stock_box.py. Nothing else read its figures. Run after
patch_recon.py, whose dashboard hunk is anchored on the box. No database change.
Usage:  python3 patch_remove_stock_box.py [path/to/index.html]   (idempotent)
"""
import os, re, shutil, subprocess, sys, tempfile
from patch_stock_box import HUNKS as ADDED

PATH = sys.argv[1] if len(sys.argv) > 1 else "index.html"

# What each hunk added is the part of `new` around the untouched `old`.
HUNKS = [(name, new.replace(old, "", 1)) for name, old, new in ADDED if name != "sync: read"]
HUNKS.append(("sync: read", " _cfgMapMerge('stockSeen', cfg.stockSeen);"))


def main():
    src = open(PATH, encoding="utf-8").read()
    if "MF_STOCKBOX_V1" not in src:
        print("Nothing to do — the Nayara app stock box is not there."); return
    out = src
    for name, added in HUNKS:
        if out.count(added) != 1:
            sys.exit(f"✗ {name}: not found once — nothing written")
        out = out.replace(added, ""); print("  ✓ removed", name)
    if re.search(r"stockSeen|StockSeen|MF_STOCKBOX_V1", out):
        sys.exit("✗ something still refers to the box — nothing written")
    scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", out, flags=re.S | re.I)
    with tempfile.TemporaryDirectory() as td:
        for n, js in enumerate(scripts):
            p = os.path.join(td, f"s{n}.js"); open(p, "w", encoding="utf-8").write(js)
            r = subprocess.run(["node", "--check", p], capture_output=True, text=True)
            if r.returncode:
                sys.exit(f"✗ node --check failed on script #{n}:\n{r.stderr}\nNothing written.")
    shutil.copyfile(PATH, PATH + ".bak")
    open(PATH, "w", encoding="utf-8").write(out)
    print(f"✓ box removed; node --check passed on {len(scripts)} script(s); backup {PATH}.bak")


if __name__ == "__main__":
    main()
