#!/usr/bin/env python3
"""
MF_FUELPUSH_V1 — low fuel reaches a phone even when the app is closed.

After a complete sync the app hands the server the dates its own forecast
gives (warn, order by, runs out). The server only watches the dates.

Works on top of patch_alerts.py. Needs db/025_low_fuel_push.sql run once in
Supabase; until then the app works as before and sends nothing.
Usage:  python3 patch_fuel_push.py [path/to/index.html]   (idempotent)
"""
import os, re, shutil, subprocess, sys, tempfile

PATH = sys.argv[1] if len(sys.argv) > 1 else "index.html"
SENTINEL = "MF_FUELPUSH_V1"

HUNKS = [
    ('after a sync',
     r"""    if(_mfPullBad||MF_BILLING_COL===false||!_currentUser||!_mfIdle())localStorage""",
     r"""    { const _ok=!_readErrs.length&&!!(dipRes.data||dipRes.skip);   // MF_FUELPUSH_V1
      if(!only)_fuelSynced=_ok;
      if(_ok&&_fuelSynced&&_mfIdle())_fuelTell(); }
    if(_mfPullBad||MF_BILLING_COL===false||!_currentUser||!_mfIdle())localStorage"""),
    ('kind',
     r"""label:'Dip variation',        hint:'Outside the tank tolerance'}""",
     r"""label:'Tank stock',           hint:'Dip outside the tolerance, or fuel running low'}"""),
    ('open the page',
     r"""var ok=['dashboard','entry','history','report','dip',""",
     r"""var ok=['dashboard','entry','history','report','dip','order',"""),
    ('code',
     r"""// A short shift is often a credit bill nobody wrote down.""",
     r"""// ── MF_FUELPUSH_V1 — the server watches the dates while the app is closed ──
// Called only after this session has read everything and has nothing unsent, so
// a phone that was away cannot replace a newer forecast with an old one.
var _fuelSynced=false, _fuelTelling=false, _fuelNoServer=false;
function _fuelDates(){
  var cfg=orderCfg(), lim=_fuelAlertDays(cfg), today=_isoLocal(), out={};
  ['MSD','HSD'].forEach(function(t){
    var f=fuelForecast(t);
    if(f.confidence==='none'||f.level<0||f.daysLeft==null)return;
    var late=(f.incoming||[]).filter(function(i){ return i.date>f.runoutDate; })[0];
    out[t]={level:Math.round(f.level),per_day:Math.round(f.perDay),reserve:cfg.reserveL,
      warn_on:_slotShiftDays(today,Math.max(0,Math.floor(f.daysLeft-lim))),order_by:f.orderBy,runout:f.runoutDate,late:late?late.date:null};
  });
  return out;
}
async function _fuelTell(){
  if(_fuelTelling||_fuelNoServer||!_currentUser)return;
  _fuelTelling=true;
  try{
    var p=_fuelDates(), sig=_isoLocal()+JSON.stringify(p);
    if(localStorage.getItem('mf_fuel_told')===sig)return;
    var r=await _mfRpc('mf_fuel_forecast',{p:p});
    if(r.ok)localStorage.setItem('mf_fuel_told',sig);
    else if(r.missing)_fuelNoServer=true;                // the script has not been run; ask again next time the app opens
  }catch(e){ console.warn('fuel forecast not sent:',e); }
  finally{ _fuelTelling=false; }
}

// A short shift is often a credit bill nobody wrote down."""),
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
