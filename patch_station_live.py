#!/usr/bin/env python3
"""
MF_STATION_V1 — Live Station page: nozzle meters, tanks and sales, straight from
the automation machine. Owners and managers. Shows figures only: it changes no
shift, stock figure or bill, and nothing in it can reach the pumps.

Needs patch_pump_notes.py, and db/024_station_live.sql run once in Supabase.
Until then the page stays hidden. The figures come from station-reader/.
Usage:  python3 patch_station_live.py [path/to/index.html]   (idempotent)
"""
import os, re, shutil, subprocess, sys, tempfile

PATH = sys.argv[1] if len(sys.argv) > 1 else "index.html"
SENTINEL = "MF_STATION_V1"

HUNKS = [
    ('menu',
     r"""    <div class="sidebar-section">SHIFT</div>
""",
     r"""    <button class="nav-tab st-only" style="display:none" onclick="showPage('station');closeMenu()"><span class="tab-icon">📡</span>Live Station</button><!-- MF_STATION_V1 -->
    <div class="sidebar-section">SHIFT</div>
"""),
    ('page',
     r"""<!-- ════ PUMP NOTES — MF_PUMPNOTES_V1 ════ -->
""",
     r"""<!-- ════ LIVE STATION — MF_STATION_V1 ════ -->
<div class="page" id="page-station" style="padding:16px"><div style="max-width:900px;margin:0 auto" id="st_page"></div></div>

<!-- ════ PUMP NOTES — MF_PUMPNOTES_V1 ════ -->
"""),
    ('page name',
     r"""  pump:'💳 PUMP NOTES',   // MF_PUMPNOTES_V1
""",
     r"""  pump:'💳 PUMP NOTES',   // MF_PUMPNOTES_V1
  station:'📡 LIVE STATION',   // MF_STATION_V1
"""),
    ('open the page',
     r"""  if(p==='pump')renderPump();   // MF_PUMPNOTES_V1
""",
     r"""  if(p==='pump')renderPump();   // MF_PUMPNOTES_V1
  if(p==='station')stOpen();   // MF_STATION_V1
"""),
    ('first draw',
     r"""        _pnRedraw();   // MF_PUMPNOTES_V1
        if(typeof renderDashboard""",
     r"""        _pnRedraw();   // MF_PUMPNOTES_V1
        stLoad();   // MF_STATION_V1: shows the menu item if the server is ready
        if(typeof renderDashboard"""),
    ('code',
     r"""var pumpNotes=[];
try{""",
     r"""// ── MF_STATION_V1 — Live Station ─────────────────────────────────────────
// Shows what station-reader/ sent to db/024. Only shows: nothing here is
// written into a shift, a stock figure or a bill.
var _stData=null, _stErr='', _stTimer=null, _stBusy=false;
// The running shift by the station's clock: 6 PM → 9 AM, 9 AM → 6 PM, India time.
function _stShift(now){
  var ist=new Date(now+19800000), h=ist.getUTCHours();
  var day=Date.UTC(ist.getUTCFullYear(),ist.getUTCMonth(),ist.getUTCDate())-19800000;
  if(h<9)return {from:day-6*3600000,label:'MORNING shift · since 6 PM yesterday'};
  if(h<18)return {from:day+9*3600000,label:'NIGHT shift · since 9 AM'};
  return {from:day+18*3600000,label:'MORNING shift · since 6 PM'};
}
async function stLoad(){
  if(_stBusy||!_currentUser||!(_isOwner||_currentUser.role==='manager'))return;
  _stBusy=true;
  try{
    var r=await _mfRpc('mf_station_live',{p_from:new Date(_stShift(Date.now()).from).toISOString()});
    if(r.ok&&r.data&&r.data.allowed){ _stData=r.data; _stErr=''; document.querySelectorAll('.st-only').forEach(function(e){ e.style.display=''; }); }
    else _stErr=r.missing?'':(r.msg||'');
  }finally{ _stBusy=false; }
  renderStation();
}
function _stActive(){ return !!document.querySelector('#page-station.active'); }
function stOpen(){
  renderStation(); stLoad();
  if(!_stTimer)_stTimer=setInterval(function(){
    if(!_stActive()){ clearInterval(_stTimer); _stTimer=null; return; }
    if(!document.hidden)stLoad();
  },15000);
}
function _stAgo(s){ return s<90?Math.round(s)+' seconds':s<5400?Math.round(s/60)+' minutes':s<172800?Math.round(s/3600)+' hours':Math.round(s/86400)+' days'; }
function _stL(n){ return (+n||0).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2}); }
function renderStation(){
  var el=document.getElementById('st_page'); if(!el||!_stActive())return;
  var d=_stData, h='';
  if(!d){ el.innerHTML='<div class="dash-card">'+_esc(_stErr||'Loading…')+'</div>'; return; }
  var col=function(p){ return p==='MS'?'var(--petrol)':'var(--diesel)'; }, name=function(p){ return p==='MS'?'Petrol':'Diesel'; };
  var s=d.state, age=s?(Date.parse(d.now)-Date.parse(s.seen_at))/1000:0, live=s&&age<90&&!_stErr;
  h+='<div class="dash-card st-top"><b style="color:'+(live?'var(--green)':'var(--red)')+'">'+
     (!s?'NOT CONNECTED YET':live?'● LIVE':'● NOT LIVE')+'</b><span>'+
     (!s?'The reader at the station has not sent anything.':
       _stErr?'Could not refresh: '+_esc(_stErr)+' These figures are old.':
       live?'Last reading '+_stAgo(age)+' ago':'Last reading '+_stAgo(age)+' ago. The figures below are from then. Check the reader and its internet.')+'</span></div>';
  if(s){
    var sum={}; (d.since||[]).forEach(function(x){ var q=sum[x.product]||(sum[x.product]={l:0,a:0}); q.l+=+x.litres; q.a+=+x.amount; });
    h+='<div class="st-h">'+_stShift(Date.parse(d.now)).label+'</div><div class="st-g">'+['MS','HSD'].map(function(p){
      var q=sum[p]||{l:0,a:0};
      return '<div class="dash-card"><div style="color:'+col(p)+'">'+name(p)+' sold</div><div class="st-n">'+_stL(q.l)+' L</div><div class="st-m">'+fmt(q.a)+'</div></div>'; }).join('')+'</div>';
    h+='<div class="st-h">NOZZLES</div><div class="st-g">'+s.nozzles.map(function(z){
      var x=(d.since||[]).find(function(y){ return y.nozzle===z.nozzle; });
      return '<div class="dash-card"><div style="color:'+col(z.product)+'">'+name(z.product)+' '+_esc(z.nozzle)+'</div><div class="st-n">'+_stL(z.total)+'</div><div class="st-m">meter · '+
        (+z.price?'₹'+_stL(z.price)+' a litre':'<span style="color:var(--red)">no price set</span>')+'<br>this shift '+_stL(x&&x.litres)+' L</div></div>'; }).join('')+'</div>';
    h+='<div class="st-h">TANKS</div><div class="st-g">'+s.tanks.map(function(t){
      var pc=+t.capacity?Math.max(0,Math.min(100,t.volume/t.capacity*100)):0;
      return '<div class="dash-card"><div style="color:'+col(t.product)+'">'+name(t.product)+'</div><div class="st-n">'+_stL(t.volume)+' L</div><div class="st-bar"><i style="width:'+pc.toFixed(1)+'%;background:'+col(t.product)+'"></i></div><div class="st-m">dip '+_stL(t.dip_mm)+' mm · '+
        (+t.water?'<span style="color:var(--red)">water '+_stL(t.water)+' L</span>':'no water')+' · '+_esc(t.temp)+' °C</div></div>'; }).join('')+'</div>';
    h+='<div class="st-h">SALES THIS SHIFT</div><div class="dash-card">'+((d.sales||[]).map(function(x){
      return '<div class="st-r"><span>'+new Date(x.at).toLocaleTimeString('en-IN',{hour:'numeric',minute:'2-digit',timeZone:'Asia/Kolkata'})+'</span><span style="color:'+col(x.product)+'">'+name(x.product)+' '+_esc(x.nozzle)+
        (x.single?'':'<em>more than one sale</em>')+'</span><span>'+_stL(x.litres)+' L</span><b>'+fmt(+x.amount)+'</b></div>'; }).join('')||'<div class="st-m">None yet.</div>')+
      ((d.sales||[]).length>=60?'<div class="st-m" style="padding-top:8px">The last 60 are shown.</div>':'')+'</div>';
  }
  if(_isOwner)h+='<div class="st-m" style="margin:16px 0 8px">'+(d.key?'Reader key made on '+new Date(d.key.made_at).toLocaleDateString('en-IN',{timeZone:'Asia/Kolkata'})+' by '+_esc(d.key.made_by||'—')+'.':'No reader key yet.')+
    '</div><button class="dash-quick-btn" onclick="stNewKey()">MAKE '+(d.key?'NEW ':'')+'READER KEY</button>';
  el.innerHTML=h;
}
async function stNewKey(){
  if(_stData&&_stData.key&&!confirm('Make a new reader key?\n\nThe reader at the station stops sending until the new key is put in it.'))return;
  var r=await _mfRpc('mf_station_new_key');
  if(!r.ok){ alert('No key was made: '+r.msg); return; }
  prompt('Copy this key into reader.json on the station reader. It is shown only once.',r.data);
  stLoad();
}

var pumpNotes=[];
try{"""),
    ('look',
     r"""/* MF_PUMPNOTES_V1 */
""",
     r"""/* MF_STATION_V1 */
#sidebar .nav-tab[onclick*="'station'"] .tab-icon{--t:#1F9A44}
.st-top{display:flex;gap:12px;align-items:baseline;flex-wrap:wrap;font-size:13px;line-height:1.5}
.st-top b{white-space:nowrap}
.st-h{font-weight:700;font-size:12px;color:var(--text);margin:18px 0 8px}
.st-g{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;font-size:13px;font-weight:600}
.st-n{font-size:18px;font-weight:700;color:var(--text);margin:4px 0;overflow-wrap:anywhere}
.st-m{font-size:12px;color:var(--muted);line-height:1.5;font-weight:400}
.st-bar{height:6px;border-radius:3px;background:var(--s3);overflow:hidden;margin:6px 0}.st-bar i{display:block;height:100%}
.st-r{display:grid;grid-template-columns:74px 1fr auto 78px;gap:8px;padding:9px 0;border-bottom:1px solid var(--border);font-size:13px;color:var(--text)}
.st-r b{text-align:right}.st-r em{display:block;font-style:normal;font-size:11px;color:var(--muted)}
/* MF_PUMPNOTES_V1 */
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
