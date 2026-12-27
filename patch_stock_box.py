#!/usr/bin/env python3
"""
MF_STOCKBOX_V1 — the Nayara app's stock figures, typed in by hand and shown on
every phone's dashboard with the time they were read.

For viewing only. It is not a dip: it never touches book stock, variation, the
order forecast or a shift. A dip can only be timed at a shift change, so a
figure read at 8 PM and saved there would take the evening's sales off twice.

Works on top of patch_station_live.py. No database change: it rides in the
settings row that already syncs.
Usage:  python3 patch_stock_box.py [path/to/index.html]   (idempotent)
"""
import os, re, shutil, subprocess, sys, tempfile

PATH = sys.argv[1] if len(sys.argv) > 1 else "index.html"
SENTINEL = "MF_STOCKBOX_V1"

HUNKS = [
    ('dashboard box',
     r"""        <div id="dashFuelTanks"></div>
""",
     r"""        <div id="dashFuelTanks"></div>
        <div id="stockSeenBox"></div><!-- MF_STOCKBOX_V1 -->
"""),
    ('draw',
     r"""  document.getElementById('dashRateHsd').textContent = '₹'+(rates.hsd||'—')+'/L';
""",
     r"""  document.getElementById('dashRateHsd').textContent = '₹'+(rates.hsd||'—')+'/L';
  renderStockSeen();   // MF_STOCKBOX_V1
"""),
    ('sync: send',
     r"""    tankChart:   g('tankChart'),     // MF_DIPORDER_V1: dip cm → litres
""",
     r"""    tankChart:   g('tankChart'),     // MF_DIPORDER_V1: dip cm → litres
    stockSeen:   g('stockSeen'),     // MF_STOCKBOX_V1: figures read off the Nayara app
"""),
    ('sync: read',
     r"""_cfgMapMerge('fuelOrders', cfg.fuelOrders); }""",
     r"""_cfgMapMerge('fuelOrders', cfg.fuelOrders); _cfgMapMerge('stockSeen', cfg.stockSeen); }"""),
    ('code',
     r"""// ── 7. cause of a variation ─""",
     r"""// ── MF_STOCKBOX_V1 — stock as the Nayara app showed it, typed in by hand ──
// For viewing only: nothing here is read by book stock, variation or forecasts.
function _stockSeenAt(hhmm,now){            // a time still to come today was yesterday's
  var p=/^(\d{1,2}):(\d{2})/.exec(hhmm||''); if(!p)return null;
  var d=new Date(now); d.setHours(+p[1],+p[2],0,0);
  if(d.getTime()>now+5*60000)d.setDate(d.getDate()-1);
  return d;
}
function renderStockSeen(){
  var el=document.getElementById('stockSeenBox'); if(!el)return;
  var s=_cfgMap('stockSeen').m.now, can=_dipCan(), h='';
  if(!s&&!can){ el.innerHTML=''; return; }
  if(s){
    var t=new Date(s.t), min=Math.max(0,(Date.now()-t.getTime())/60000), L=function(n){ return (+n||0).toLocaleString('en-IN',{maximumFractionDigits:0})+' L'; };
    var ago=min<60?Math.round(min)+' min ago':min<2880?Math.round(min/60)+' h ago':Math.round(min/1440)+' days ago';
    h='<div class="ss-v"><span style="color:var(--petrol)">Petrol <b>'+L(s.ms)+'</b></span><span style="color:var(--diesel)">Diesel <b>'+L(s.hsd)+'</b></span></div>'+
      '<div class="ss-m"'+(min>120?' style="color:var(--diesel)"':'')+'>Read '+t.toLocaleString('en-IN',{day:'numeric',month:'short',hour:'numeric',minute:'2-digit'})+' · '+ago+(s.by?' · '+_esc(s.by):'')+'</div>';
  }
  el.innerHTML='<div class="ss-top"><span>NAYARA APP STOCK</span>'+(can?'<button class="dash-quick-btn" onclick="stockSeenOpen()">'+(s?'UPDATE':'ENTER')+'</button>':'')+'</div>'+
    (h||'<div class="ss-m">Nothing entered yet.</div>')+'<div class="ss-m">Typed in, for viewing only. Not used in stock calculations.</div>';
}
function stockSeenOpen(){
  if(!_dipCan()){ showToast('🔒 Only an owner or manager can enter this'); return; }
  var o=document.getElementById('stockSeenOv'); if(o)o.remove();
  var n=new Date(), pad=function(x){ return String(x).padStart(2,'0'); };
  o=document.createElement('div'); o.id='stockSeenOv';
  o.innerHTML='<div class="ss-sh"><b>Current Inventory in the Nayara app</b>'+
    '<label>PETROL — MS (LITRES)<input type="number" inputmode="decimal" id="ss_ms"></label>'+
    '<label>DIESEL — HSD (LITRES)<input type="number" inputmode="decimal" id="ss_hsd"></label>'+
    '<label>TIME SHOWN IN THE APP<input type="time" id="ss_t" value="'+pad(n.getHours())+':'+pad(n.getMinutes())+'"></label>'+
    '<div class="ss-e" id="ss_e"></div><div class="ss-b"><button class="dash-quick-btn" onclick="stockSeenClose()">CANCEL</button><button class="dash-quick-btn primary" onclick="stockSeenSave()">SAVE</button></div></div>';
  document.body.appendChild(o); document.getElementById('ss_ms').focus();
}
function stockSeenClose(){ var o=document.getElementById('stockSeenOv'); if(o)o.remove(); }
function stockSeenSave(){
  var v=function(id){ return document.getElementById(id).value; }, cfg=tankCfg(), bad='';
  var ms=v('ss_ms')===''?NaN:+v('ss_ms'), hsd=v('ss_hsd')===''?NaN:+v('ss_hsd'), t=_stockSeenAt(v('ss_t'),Date.now());
  if(!(ms>=0&&hsd>=0))bad='Enter the litres for both tanks.';
  else if(ms>cfg.capMSD)bad='Petrol is more than the '+cfg.capMSD+' L tank.';
  else if(hsd>cfg.capHSD)bad='Diesel is more than the '+cfg.capHSD+' L tank.';
  else if(!t)bad='Enter the time shown in the app.';
  if(bad){ document.getElementById('ss_e').textContent=bad; return; }
  _cfgMapPut('stockSeen','now',{ms:ms,hsd:hsd,t:t.toISOString(),by:_currentUser?_currentUser.username:''});
  stockSeenClose(); renderStockSeen(); showToast('✓ Saved for viewing. Stock calculations are unchanged.');
}

// ── 7. cause of a variation ─"""),
    ('look',
     r"""/* MF_STATION_V1 */
""",
     r"""/* MF_STOCKBOX_V1 */
#stockSeenBox:not(:empty){margin-top:12px;padding:12px;border-radius:12px;background:var(--s3)}
.ss-top{display:flex;justify-content:space-between;align-items:center;gap:10px;font-size:12px;font-weight:700;color:var(--text)}
.ss-v{display:flex;flex-wrap:wrap;gap:6px 20px;margin:8px 0 4px;font-size:13px}.ss-v b{font-size:17px;color:var(--text);margin-left:4px}
.ss-m{font-size:12px;color:var(--muted);line-height:1.5}
#stockSeenOv{position:fixed;inset:0;background:rgba(0,0,0,.75);z-index:950;display:flex;align-items:center;justify-content:center;padding:16px}
.ss-sh{background:var(--s1);border:1px solid var(--border2);border-radius:20px;padding:18px;width:100%;max-width:400px;box-sizing:border-box;color:var(--text)}
.ss-sh label{display:block;font-size:12px;font-weight:600;color:var(--muted);margin-top:14px}
.ss-sh input{display:block;width:100%;box-sizing:border-box;margin-top:6px;padding:10px 14px;border-radius:12px;border:1px solid var(--border2);background:var(--bg);color:var(--text);font-size:18px;color-scheme:dark}
.ss-e{color:var(--red);font-size:12px;min-height:18px;margin-top:10px}.ss-b{display:flex;gap:10px;justify-content:flex-end;margin-top:6px}
/* MF_STATION_V1 */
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
