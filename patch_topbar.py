#!/usr/bin/env python3
"""
MF_TOPBAR_V1 — the top bar.

  - The date and Morning/Night buttons sit in the true centre of the window.
  - The time of the last sync is no longer printed there (it read like a second
    clock); it is the tooltip of the green dot, and is still in Sync Health.
  - ASK is gone from the top bar. The assistant is on the dashboard and in the menu.
  - Alerts: a bell with its count in one rounded button, in place of a red
    badge that covered the sync dot. The bell is red when something is urgent,
    amber for a warning, grey when all is clear.
  - Picking an alert closes the list (the click used to reopen it).

Needs patch_menu_autohide.py.
Usage:  python3 patch_topbar.py [path/to/index.html]   (idempotent)
"""
import os, re, shutil, subprocess, sys, tempfile

PATH = sys.argv[1] if len(sys.argv) > 1 else "index.html"
SENTINEL = "MF_TOPBAR_V1"

HUNKS = [
    ('alert button',
     r"""<div style="display:flex;align-items:center;gap:8px;margin-left:8px">
      <div id="globalAlertBell" style="position:relative;cursor:pointer" onclick="toggleGlobalAlerts()" title="Alerts">
        <div id="globalAlertDot" style="width:7px;height:7px;border-radius:50%;background:var(--green)"></div>
        <div id="globalAlertBadge" style="display:none;position:absolute;top:-9px;right:-11px;min-width:15px;height:15px;padding:0 3px;border-radius:8px;background:var(--red);color:#fff;font-family:'JetBrains Mono',monospace;font-size:9px;font-weight:700;align-items:center;justify-content:center;line-height:1"></div>
        <div id="globalAlertPanel" class="alert-panel"></div>
      </div>
""",
     r"""<div class="hdr-end">
      <div id="globalAlertBell">
        <button id="globalAlertBtn" onclick="toggleGlobalAlerts()" title="Alerts" aria-label="Alerts"><span id="globalAlertDot">🔔</span><b id="globalAlertBadge" style="display:none"></b></button>
        <div id="globalAlertPanel" class="alert-panel"></div>
      </div>
"""),
    ('remove the last-sync time',
     r"""      <span id="sync-time-label" style="font-family:'JetBrains Mono',monospace;font-size:9px;color:var(--muted);letter-spacing:.5px"></span>
""",
     r""""""),
    ('remove ASK from the top bar',
     r"""      <button class="ai-only" id="aiBtn" onclick="mfAiOpen()" title="Ask the assistant">✦ ASK</button><!-- MF_AI_V1 -->
""",
     r""""""),
    ('last sync as a tooltip',
     r"""  var el = document.getElementById('sync-time-label');
  if(!el || !_lastSyncTime) return;
  var d = new Date(_lastSyncTime);
  var h = d.getHours().toString().padStart(2,'0');
  var m = d.getMinutes().toString().padStart(2,'0');
  var s = d.getSeconds().toString().padStart(2,'0');
  el.textContent = h + ':' + m + ':' + s;
  el.title = 'Last synced at ' + h + ':' + m + ':' + s;
""",
     r"""  var el = document.getElementById('sync-indicator');   // MF_TOPBAR_V1: a tooltip, not a second clock
  if(!el || !_lastSyncTime) return;
  el.title = 'Last synced at ' + new Date(_lastSyncTime).toLocaleTimeString('en-IN',{hour:'2-digit',minute:'2-digit'}) + '. Click to sync.';
"""),
    ('count and colour of the bell',
     r"""    dot.style.background='var(--green)';
  }else{
    badge.style.display='flex';
    badge.textContent = alerts.length>9?'9+':alerts.length;
    dot.style.background = dangerCount ? 'var(--red)' : 'var(--diesel)';
  }""",
     r"""    dot.style.color='var(--muted)';
  }else{
    badge.style.display='';
    badge.textContent = alerts.length>99?'99+':alerts.length;
    dot.style.color = dangerCount ? 'var(--red)' : 'var(--diesel)';
  }"""),
    ('heading in the alert list',
     r"""    panel.innerHTML = alerts.length ? alerts.map(a=>`""",
     r"""    panel.innerHTML = '<div class="alert-panel-t">Alerts</div>' + (alerts.length ? alerts.map(a=>`"""),
    ('heading in the alert list, end',
     r"""<div class="alert-desc">No warnings or pending actions</div></div></div>`;
  }
}
function toggleGlobalAlerts(){""",
     r"""<div class="alert-desc">No warnings or pending actions</div></div></div>`);
  }
}
function toggleGlobalAlerts(){"""),
    ('top bar rules',
     r"""
/* menu */
#sidebar{""",
     r"""
/* MF_TOPBAR_V1: equal side columns keep the middle group in the true centre */
header{display:grid;grid-template-columns:1fr auto 1fr;gap:10px}
header .logo{justify-self:start}
.hdr-end{justify-self:end;display:flex;align-items:center;gap:8px}
#user-chip{max-width:150px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#globalAlertBtn{display:flex;align-items:center;gap:6px;height:28px;padding:0 10px;border:0;border-radius:14px;background:var(--s3);color:var(--text);cursor:pointer}
#globalAlertBtn:hover{background:var(--border2)}
#globalAlertDot{font-family:'Syne',sans-serif;font-size:15px;line-height:1;color:var(--muted)}
#globalAlertBadge{font-family:'Syne',sans-serif;font-size:12px;font-weight:700;line-height:1}
.alert-panel{border-radius:14px;border-color:var(--border);padding:10px}
.alert-panel-t{font-weight:800;font-size:14px;padding:4px 4px 6px}
@media(max-width:900px){#dtChip{display:none}}
@media(max-width:760px){
  header{grid-template-columns:auto 1fr}
  .hdr-right{grid-column:1/-1;grid-row:2;justify-self:center}
  #user-chip{max-width:120px}
}

/* menu */
#sidebar{"""),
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
