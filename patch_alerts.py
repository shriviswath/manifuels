#!/usr/bin/env python3
"""
MF_ALERTS_V1 — two alerts that work from the station's own entries.

1. Low fuel: warns while there is still time to get a tanker. Uses the Order
   Advisor's forecast as it is; the only new setting is how many days ahead.
2. Short shift: names the regular credit customers with nothing noted in that
   shift, before saving, on the dashboard and in the shift's detail.

Works on top of patch_pump_notes.py. No database change.
Usage:  python3 patch_alerts.py [path/to/index.html]   (idempotent)
"""
import os, re, shutil, subprocess, sys, tempfile

PATH = sys.argv[1] if len(sys.argv) > 1 else "index.html"
SENTINEL = "MF_ALERTS_V1"

HUNKS = [
    ('setting: field',
     r"""        <div><label>TANKER COMPARTMENTS (KL)</label>""",
     r"""        <div><label>WARN ME AT (DAYS OF FUEL LEFT)</label><input type="number" id="cfg_alert_days" min="1" step="1" oninput="saveOrderCfg()"></div><!-- MF_ALERTS_V1 -->
        <div><label>TANKER COMPARTMENTS (KL)</label>"""),
    ('setting: help',
     r"""        <b>Supplier minimum</b> is the load size they insist on when they will not
""",
     r"""        <b>Warn me at</b> puts a low-fuel alert under the bell. Left empty, it is one day before the order
        cut-off: lead time + safety buffer + 1.<br>
        <b>Supplier minimum</b> is the load size they insist on when they will not
"""),
    ('setting: default',
     r"""safetyDays:1, reserveL:500, compKL:'', splitLoads:false};""",
     r"""safetyDays:1, reserveL:500, compKL:'', splitLoads:false, alertDays:null};"""),
    ('setting: read',
     r"""      compKL:    c.compKL!=null?String(c.compKL):d.compKL,          // MF_DIPORDER_V1
""",
     r"""      compKL:    c.compKL!=null?String(c.compKL):d.compKL,          // MF_DIPORDER_V1
      alertDays: parseFloat(c.alertDays)>0?parseFloat(c.alertDays):null,   // MF_ALERTS_V1
"""),
    ('setting: save',
     r"""    reserveL:g('cfg_reserve_l',d.reserveL),
""",
     r"""    reserveL:g('cfg_reserve_l',d.reserveL),
    alertDays:(function(){ var e=document.getElementById('cfg_alert_days'), n=e?parseFloat(e.value):d.alertDays; return n>0?n:null; })(),   // MF_ALERTS_V1: empty = automatic
"""),
    ('setting: show',
     r"""  se('cfg_reserve_l',cfg.reserveL);
""",
     r"""  se('cfg_reserve_l',cfg.reserveL);
  { const _ad=document.getElementById('cfg_alert_days'); if(_ad){ if(document.activeElement!==_ad)_ad.value=cfg.alertDays||''; _ad.placeholder=_fuelAlertDays(Object.assign({},cfg,{alertDays:null}))+' (automatic)'; } }   // MF_ALERTS_V1
"""),
    ('alerts: add',
     r"""  // Cash shortages in last 3 shifts
  const recent3 = records.slice(0,3);
  const shortages = recent3.filter(r=>(r.bal||0)<-50);
""",
     r"""  // MF_ALERTS_V1
  try{ alerts.push(..._fuelAlerts()); }catch(e){ console.warn('fuel alert:',e); }
  let _named=[]; try{ _named=_shortAlerts(); alerts.push(..._named); }catch(e){ console.warn('short alert:',e); }

  // Cash shortages in last 3 shifts
  const recent3 = records.slice(0,3);
  const shortages = recent3.filter(r=>(r.bal||0)<-50 && !_named.some(a=>a.rec===r.id));
"""),
    ('alerts: dashboard tap',
     r"""onclick="showPage('${a.page}')">${a.action} →</div>`:''}""",
     r"""onclick="_alertGo('${a.page}','${a.rec||''}')">${a.action} →</div>`:''}"""),
    ('alerts: bell tap',
     r"""onclick="showPage('${a.page||'dashboard'}');closeGlobalAlerts()">""",
     r"""onclick="_alertGo('${a.page||'dashboard'}','${a.rec||''}');closeGlobalAlerts()">"""),
    ('before saving',
     r"""  if(bal>500){
    warnings.push(`Cash surplus of""",
     r"""  try{ const _ask=_shortAskText(-bal,_shortAskForm(-bal)); if(_ask)warnings.push(_ask); }catch(e){ console.warn('short ask:',e); }   // MF_ALERTS_V1
  if(bal>500){
    warnings.push(`Cash surplus of"""),
    ('after saving',
     r"""  if(typeof renderPackReg==='function')renderPackReg();
  renderHistory();
}

function renderHistory(){""",
     r"""  if(typeof renderPackReg==='function')renderPackReg();
  renderHistory();
  renderGlobalAlertBell();   // MF_ALERTS_V1
}

function renderHistory(){"""),
    ('shift detail',
     r"""  try{ html2+=_pcDetailHtml(r); }catch(e){}   // MF_PRICE_6AM_V1
""",
     r"""  try{ html2+=_pcDetailHtml(r); }catch(e){}   // MF_PRICE_6AM_V1
  try{ html2+=_shortDetailHtml(r); }catch(e){}   // MF_ALERTS_V1
"""),
    ('code',
     r"""function renderDashAlerts(){
""",
     r"""// ── MF_ALERTS_V1 — low fuel, and who to ask when a shift is short ─────────
function _alertCan(){ return !!_currentUser&&(_isOwner||_currentUser.role==='manager'); }
function _alertGo(page,rec){
  showPage(page);
  if(rec)setTimeout(function(){ viewShiftDetail(rec); },150);
}

// Days of fuel left at which to warn. One day before the order cut-off unless set.
function _fuelAlertDays(cfg){ return cfg.alertDays||Math.ceil((cfg.leadDays||0)+(cfg.safetyDays||0))+1; }
function _fuelAlerts(){
  if(!_alertCan())return [];
  var cfg=orderCfg(), lim=_fuelAlertDays(cfg), out=[];
  var L=function(n){ return Math.round(n).toLocaleString('en-IN')+' L'; };
  var D=function(iso){ return _dm(_slotDateObj(iso)); };
  ['MSD','HSD'].forEach(function(t){
    var f=fuelForecast(t), nm=t==='MSD'?'Petrol':'Diesel';
    if(f.confidence==='none')return;                     // too few days to forecast from
    if(f.level<0){                                       // the books are wrong, not the tank
      out.push({type:'warn',icon:'⛽',title:nm+' stock on paper is below zero',
        desc:'A tanker or a tank reading is missing, so the app cannot warn you before it runs low',action:'DIP',page:'dip'});
      return;
    }
    if(f.daysLeft==null||f.daysLeft>lim)return;
    var late=(f.incoming||[]).filter(function(i){ return i.date>f.runoutDate; })[0];
    out.push({type:f.orderInDays<=0?'danger':'warn',icon:'⛽',
      title:f.daysLeft>0?nm+' is enough for about '+f.daysLeft+' day'+(f.daysLeft>1?'s':''):nm+' is down to its reserve',
      desc:L(f.level)+' left, selling about '+L(f.perDay)+' a day. '+
        (f.daysLeft>0?'Reaches the '+L(cfg.reserveL)+' reserve around '+D(f.runoutDate)+'. ':'')+
        (late?'The tanker on order comes after that, on '+D(late.date)+'. Ask for it sooner.'
             :(f.orderInDays<=0?'Order today.':'Order by '+D(f.orderBy)+'.'))+
        (f.levelAge&&f.levelAge.days>=2?' Counted from the '+(f.levelAge.dip?'tank reading':'opening stock')+' of '+D(f.levelAge.date)+'.':''),
      action:'ORDER',page:'order'});
  });
  return out;
}

// A short shift is often a credit bill nobody wrote down. These are people to
// ask, not people who owe: at least 3 bills in the 60 days before, and nothing
// noted now. Someone whose usual bill is about the missing amount comes first.
var MF_SHORT_ASK=200;      // ₹, the same line the phone notification draws
function _shortAsk(date,short,noted,skipShift){
  var from=_slotShiftDays(date,-60), by={}, has={};
  noted.forEach(function(n){ has[String(n||'').toLowerCase()]=1; });
  ledger.forEach(function(e){
    if(!((e.amount||0)>0)||e.kind==='adjust'||e.fuel==='ADJUST'||!(e.date>=from&&e.date<=date))return;
    if(skipShift&&e.shiftId===skipShift)return;
    (by[e.customer]=by[e.customer]||[]).push(e.amount);
  });
  return Object.keys(by).filter(function(n){ return by[n].length>=3&&!has[n.toLowerCase()]; }).map(function(n){
    var a=by[n].sort(function(x,y){return x-y;}), m=a.length>>1, u=a.length%2?a[m]:(a[m-1]+a[m])/2;
    return {name:n,n:a.length,usual:u,near:Math.abs(u-short)<=u*0.25};
  }).sort(function(x,y){ return (y.near-x.near)||(y.n-x.n)||_nameCmp(x.name,y.name); }).slice(0,5);
}
// Credit typed straight into the Credit Ledger does not reach the shift's tally.
function _shortLoose(rec){
  return ledger.filter(function(e){ return !e.shiftId&&e.date===rec.date&&(e.amount||0)>0&&e.kind!=='adjust'&&e.fuel!=='ADJUST'; });
}
function _shortAskRec(rec){
  var short=-(rec.bal||0); if(short<MF_SHORT_ASK)return [];
  var loose=_shortLoose(rec);
  if(short-loose.reduce(function(s,e){return s+e.amount;},0)<MF_SHORT_ASK)return [];   // explained since
  var noted=ledger.filter(function(e){return e.shiftId===rec.id&&(e.amount||0)>0;}).concat(loose).map(function(e){return e.customer;})
    .concat(pumpNotes.filter(function(n){return n.customer&&_pnSlot(n)===rec.id;}).map(function(n){return n.customer;}));
  return _shortAsk(rec.date,short,noted,rec.id);
}
function _shortAskForm(short){
  if(short<MF_SHORT_ASK)return [];
  var noted=Object.keys(_shiftCreditByCustomer()).concat(_pnTotals(_curSlotId()).list.map(function(n){return n.customer;}));
  return _shortAsk(document.getElementById('shiftDate').value||_isoLocal(),short,noted,_curSlotId());
}
function _shortAskText(short,list){
  if(!list.length)return '';
  return '<strong>Was a credit bill missed?</strong> Regulars with nothing noted in this shift: '+
    list.map(function(x){ return _esc(x.name)+' (usually '+fmt(x.usual)+(x.near?', close to the missing amount':'')+')'; }).join(', ');
}
function _shortAlerts(){
  if(!_alertCan())return [];
  var now=Date.now();
  return records.filter(function(r){
    var end=mfSlotEnd(r).getTime(); return (r.bal||0)<=-MF_SHORT_ASK&&end>now-48*3600*1000; })
    .map(function(r){
      var l=_shortAskRec(r); if(!l.length)return null;
      return {type:'danger',icon:'💰',rec:r.id,page:'history',action:'CHECK',
        title:(r.shift==='night'?'Night':'Morning')+' shift of '+_dm(_slotDateObj(r.date))+' is short '+fmt(-r.bal),
        desc:'Nothing noted for: '+l.slice(0,3).map(function(x){return _esc(x.name);}).join(', ')+(l.length>3?' and '+(l.length-3)+' more':'')+'. Ask if one took fuel on credit.'};
    }).filter(Boolean);
}
function _shortDetailHtml(r){
  var l=_shortAskRec(r); if(!l.length)return '';
  return '<div style="background:var(--s3);border:1px solid var(--border);border-radius:6px;padding:12px;margin-bottom:10px">'+
    '<div style="font-weight:700;font-size:12px;color:var(--text);margin-bottom:4px">Was a credit bill missed?</div>'+
    '<div class="pn-m">These regulars have nothing noted in this shift. It does not mean they took fuel, so ask first. If one did, press EDIT on this shift and add the credit there.</div>'+
    l.map(function(x){ return '<div class="pn-r1" style="margin-top:8px"><div>'+_esc(x.name)+'<div class="pn-t">'+x.n+' bills in 60 days'+(x.near?' · close to the missing amount':'')+'</div></div><b>usually '+fmt(x.usual)+'</b></div>'; }).join('')+'</div>';
}

function renderDashAlerts(){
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
