#!/usr/bin/env python3
"""
MF_RECON_V1 — meters against tank, for each fuel and each day.

Between two tank readings, litres sold by the meters (test fuel taken out)
should equal litres gone from the tank (reading before + loads - reading after).
The difference is the same variation the Dip page always had; this shows both
sides of it, and gives no verdict while a shift in between is not saved.

A total over many days is now held to a limit that grows with the litres sold,
not to the one-day limit, so normal daily gaps no longer add up to a red alert.

Works on top of patch_fuel_push.py. No database change.
Usage:  python3 patch_recon.py [path/to/index.html]   (idempotent)
"""
import os, re, shutil, subprocess, sys, tempfile

PATH = sys.argv[1] if len(sys.argv) > 1 else "index.html"
SENTINEL = "MF_RECON_V1"

HUNKS = [
    ('dip page: style',
     r"""      .ts-prev{font-family""",
     r"""      /* MF_RECON_V1 */
      .rc-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:12px}
      .rc-box{border:1px solid var(--border);border-radius:8px;padding:12px;min-width:0}
      .rc-top{display:flex;justify-content:space-between;align-items:baseline;gap:10px;font-size:13px;font-weight:700}
      .rc-m{font-size:12px;color:var(--muted);line-height:1.6}
      .rc-l{display:flex;justify-content:space-between;gap:10px;font-size:13px;padding:5px 0;border-bottom:1px solid var(--border)}
      .rc-l b{white-space:nowrap}
      .rc-t{width:100%;border-collapse:collapse;font-size:12px;margin-top:10px;font-variant-numeric:tabular-nums}
      .rc-t th{font-size:11px;font-weight:600;color:var(--muted);text-align:right;padding:4px 0 4px 6px}
      .rc-t td{text-align:right;padding:6px 0 6px 6px;border-top:1px solid var(--border)}
      .rc-t th:first-child,.rc-t td:first-child{text-align:left;padding-left:0}
      .ts-prev{font-family"""),
    ('dip page: card',
     r"""    <div class="dash-card" style="margin-bottom:12px;display:none" id="dip_manual_card">""",
     r"""    <div class="dash-card" style="margin-bottom:12px" id="recon_card"><!-- MF_RECON_V1 -->
      <div class="dash-card-head"><div class="dash-card-title">⚖ METERS AGAINST TANK</div></div>
      <div class="rc-m" style="margin-bottom:10px">Litres the pumps sold against litres that left the tank, from one reading to the next.
        Read the tank at the same time as the pump meters: fuel sold in between shows up here as a gap.</div>
      <div class="rc-grid" id="recon_body"></div>
    </div>

    <div class="dash-card" style="margin-bottom:12px;display:none" id="dip_manual_card">"""),
    ('dashboard: box',
     r"""        <div id="stockSeenBox"></div><!-- MF_STOCKBOX_V1 -->
""",
     r"""        <div id="reconBox"></div><!-- MF_RECON_V1 -->
        <div id="stockSeenBox"></div><!-- MF_STOCKBOX_V1 -->
"""),
    ('dashboard: draw',
     r"""  renderStockSeen();   // MF_STOCKBOX_V1
""",
     r"""  renderReconDash();   // MF_RECON_V1
  renderStockSeen();   // MF_STOCKBOX_V1
"""),
    ('leaks: 7-day tank loss',
     r"""  try{if(typeof dipReadings!=='undefined'&&dipReadings.length){const tol=(typeof tankCfg==='function'?tankCfg().tol:20)||20;
    ['MSD','HSD'].forEach(function(t){const v=dipReadings.filter(x=>x.type===t&&x.date>=w0&&x.date<=lastDay&&!(typeof _dipBeforeOpening==='function'&&_dipBeforeOpening(x))).reduce((s,x)=>s+(typeof _dipLiveVar==='function'?_dipLiveVar(x):(x.variation||0)),0);   // MF_ATG_REVERSE_V1
      if(v<-tol){""",
     r"""  try{if(typeof dipReadings!=='undefined'&&dipReadings.length){
    ['MSD','HSD'].forEach(function(t){const _s=_reconSum(_reconRows(t,w0).filter(x=>x.date<=lastDay)), v=_s.open;   // MF_RECON_V1
      if(_s.bad&&v<0){"""),
    ('alert: day, then 30 days',
     r"""    // MF_DIPORDER_V1: a variation with an explaining cause no longer alerts
    var total=mine.filter(function(r){return !r.explained;}).reduce(function(s,r){return s+(r.variation||0);},0);
    if(Math.abs(total)<=cfg.tol)return;
    var rate=(typeof _fuelWAC==='function'?_fuelWAC(t):0);
""",
     r"""    // MF_DIPORDER_V1: a variation with an explaining cause no longer alerts
    // MF_RECON_V1: nor does one that is only waiting for a shift to be saved
    var rr=_reconRows(t,from), sum=_reconSum(rr), total=sum.open, day=rr[rr.length-1];
    var rate=(typeof _fuelWAC==='function'?_fuelWAC(t):0);
    if(day&&day.bad&&day.date>=_daysAgo(1)){
      out.push({type:day.gap<0?'danger':'warn',icon:'📏',
        title:(t==='MSD'?'Petrol':'Diesel')+': '+(day.gap<0?_rcL(-day.gap)+' more left the tank than the meters sold':'meters sold '+_rcL(day.gap)+' more than left the tank'),
        desc:'Reading of '+_rcPt(day.to)+'. Allowed gap '+_rcL(day.tol)+(rate>0?' — worth '+fmt(Math.abs(day.gap)*rate)+' at cost':''),
        action:'DIP →',page:'dip'});
      return;
    }
    if(!sum.bad)return;
"""),
    ('dip row: litres sold',
     r"""  o.tol=(typeof _dipTolBook==='function')?_dipTolBook(b):tankCfg().tol;
  var _m=""",
     r"""  o.tol=(typeof _dipTolBook==='function')?_dipTolBook(b):tankCfg().tol;
  o.net=b.sold-b.tested;   // MF_RECON_V1
  var _m="""),
    ('dip page: draw',
     r"""  try{ _renderAtgList(); }catch(e){ console.warn('ATG list:',e); }
""",
     r"""  try{ _renderAtgList(); }catch(e){ console.warn('ATG list:',e); }
  try{ renderRecon(); }catch(e){ console.warn('recon:',e); }   // MF_RECON_V1
"""),
    ('history: running total, litres',
     r"""  var cum={MSD:0,HSD:0};
  rows.forEach(function(r){
    if(!r.unused)cum[r.type]=(cum[r.type]||0)+(r.variation||0);   // MF_ATG_REVERSE_V1
""",
     r"""  var cum={MSD:0,HSD:0}, cumNet={MSD:0,HSD:0};
  rows.forEach(function(r){
    if(!r.unused){ cum[r.type]=(cum[r.type]||0)+(r.variation||0); cumNet[r.type]+=r.net||0; }   // MF_ATG_REVERSE_V1, MF_RECON_V1
"""),
    ('history: running total, colour',
     r"""    var cc=Math.abs(cum[r.type])<=cfg.tol?""",
     r"""    var cc=Math.abs(cum[r.type])<=_dipTolSum(cumNet[r.type])?"""),
    ('kpi: colour',
     r"""    kp.push({cls:Math.abs(total)<=cfg.tol?""",
     r"""    kp.push({cls:Math.abs(total)<=_dipTolSum(mine.reduce(function(a,r){return a+(r.net||0);},0))?"""),
    ('settings: help',
     r"""        since the dip before it — so a 3,000 L day and a quiet day are not held to the same 25 L.
""",
     r"""        since the dip before it — so a 3,000 L day and a quiet day are not held to the same 25 L.
        A total over many days uses the same % of all the litres sold in it.<!-- MF_RECON_V1 -->
"""),
    ('logic',
     r"""// ── 8. monthly loss report + daily chart ────────────────────────────────
""",
     r"""// ── MF_RECON_V1 — litres sold by the meters against litres gone from the tank ──
// A reading error does not build up over many days: each reading ends one
// period and starts the next. What does build up (evaporation, meter drift)
// follows the litres sold, so a total is held to the % and not to one day's 25 L.
function _dipTolSum(net){ var c=tankCfg(); return _r2(Math.max(c.tol||0,((c.tolPct||0)/100)*Math.max(0,net||0))); }
function _rcL(n){ return Math.round(n).toLocaleString('en-IN')+' L'; }
function _rcPt(p){ return p.rank===0?_tsDM(_tsAddDay(p.date,-1))+' 6 PM':_tsDM(p.date)+(p.rank===1?' 9 AM':' 6 PM'); }
// Measured points of one tank, oldest first: the dated opening stock, then the
// last reading of each day. Two at the same point: the one saved last.
function _reconPoints(type){
  var pts=[], asOf=_openingAsOf(), used={};
  if(asOf)pts.push({date:asOf,rank:_slotRank(_openingAsOfSlot()),L:type==='MSD'?(fuelOpeningMSD||0):(fuelOpeningHSD||0)});
  dipReadings.filter(function(d){ return d.type===type&&!_dipBeforeOpening(d)&&isFinite(parseFloat(d.observed)); })
    .sort(function(a,b){ return _posCmp(a.date,_slotRank(a.slot),b.date,_slotRank(b.slot))||(String(a.savedAt||'')<String(b.savedAt||'')?-1:1); })
    .forEach(function(d){
      var p={date:d.date,rank:_slotRank(d.slot),L:parseFloat(d.observed),dips:[d]}, l=pts[pts.length-1];
      if(l&&_posCmp(l.date,l.rank,p.date,p.rank)===0)pts[pts.length-1]=p;       // same point, saved later
      else if(l&&l.dips&&l.date===p.date){ p.dips=l.dips.concat(d); pts[pts.length-1]=p; }
      else pts.push(p);
    });
  return pts;
}
// One row per day read, from the day `from` on. gap < 0: the tank lost more than
// the meters sold. A row with a shift not saved in it is `wait` and is not judged.
function _reconRows(type,from){
  var pts=_reconPoints(type), ix=_tankIndex(), by={}, out=[];
  records.forEach(function(r){ by[r.date+'|'+_shiftRank(r.shift)]=r; });
  for(var i=1;i<pts.length;i++){
    var a=pts[i-1], b=pts[i]; if(from&&String(b.date)<from)continue;
    var mv=_tankMovement(type,a,b,ix), x={type:type,date:b.date,from:a,to:b,loaded:mv.loaded,sold:mv.sold,tested:mv.tested,missing:[],between:0,zero:null};
    x.net=_r2(mv.sold-mv.tested); x.gone=_r2(a.L+mv.loaded-b.L); x.gap=_r2(x.net-x.gone); x.tol=_dipTolBook(mv);
    var next=function(c){ return c.rank===2?{date:_tsAddDay(c.date,1),rank:1}:{date:c.date,rank:c.rank+1}; };
    var prev=by[a.date+'|'+a.rank]||(a.rank===0?by[_tsAddDay(a.date,-1)+'|2']:null), guard=0;
    for(var c=next(a);_posCmp(c.date,c.rank,b.date,b.rank)<=0&&guard++<800;c=next(c)){
      var r=by[c.date+'|'+c.rank];
      if(!r){ x.missing.push(c); prev=null; continue; }
      if(!((type==='MSD'?r.msdT:r.hsdT)>0)&&(type==='MSD'?r.hsdT:r.msdT)>0)x.zero=c;
      // opening above the closing before it: litres that ran and are in no shift
      if(prev&&prev.meters&&r.meters)['1','2'].forEach(function(n){
        var k=type.toLowerCase()+n, p=parseFloat(prev.meters[k+'_cur']), q=parseFloat(r.meters[k+'_prev']);
        if(p>0&&q-p>=0.5)x.between+=q-p; });
      prev=r;
    }
    var m=(b.dips||[]).map(function(d){ return _dipMetaGet(d.id); }).map(function(e){ return e&&_dipCause(e.cause); }).filter(function(e){ return e&&e[2]; })[0];
    x.cause=m?m[1]:'';
    x.wait=x.missing.length>0;
    x.over=!x.wait&&Math.abs(x.gap)>x.tol;
    x.bad=x.over&&!m;
    out.push(x);
  }
  return out;
}
// Total of the rows that can be judged. `open` leaves out the explained ones.
function _reconSum(rows){
  var s={n:0,wait:0,net:0,gone:0,gap:0,open:0};
  rows.forEach(function(x){
    if(x.wait){ s.wait++; return; }
    s.n++; s.net+=x.net; s.gone+=x.gone; s.gap+=x.gap; if(!(x.over&&x.cause))s.open+=x.gap;
  });
  s.tol=_dipTolSum(s.net); s.bad=Math.abs(s.open)>s.tol; return s;
}
function _rcTone(gap,bad){ return !bad?'var(--green)':(gap<0?'var(--red)':'var(--diesel)'); }
function _rcGap(n){ return (n<0?'−':'+')+_rcL(Math.abs(n)); }
function _rcShift(c){ return (c.rank===2?'Night':'Morning')+' shift of '+_tsDM(c.date); }
function _rcVerdict(x){
  if(x.wait)return {c:'var(--muted)',t:'Waiting',d:_rcShift(x.missing[0])+(x.missing.length>1?' and '+(x.missing.length-1)+' more':'')+' not saved, so the two sides cannot be compared yet.'};
  if(!x.over)return {c:'var(--green)',t:'Normal',d:'Within the allowed '+_rcL(x.tol)+'.'};
  if(!x.bad)return {c:'var(--green)',t:'Explained',d:_esc(x.cause)+'.'};
  var w=(typeof _fuelWAC==='function')?_fuelWAC(x.type,x.date):0, h;
  if(x.zero)h=_rcShift(x.zero)+' has 0 L of this fuel. Check its meter readings.';
  else if(Math.abs(x.gap)>=1000)h='A gap this large is usually a tanker missing or dated wrong in Fuel Loads, or a reading typed wrong.';
  else if(x.gap<0&&x.between>0)h=_rcL(x.between)+' ran through the pumps between shifts and is in no shift. Check the opening readings.';
  else h=x.gap<0?'Check for a sale not entered, test fuel not poured back, or a leak.':'Check the test fuel, the meter readings and the load received.';
  return {c:_rcTone(x.gap,true),t:x.gap<0?'Short':'Over',d:'More than the allowed '+_rcL(x.tol)+(w>0?', worth '+fmt(Math.abs(x.gap)*w)+' at cost':'')+'. '+h};
}
function renderRecon(){
  var el=document.getElementById('recon_body'); if(!el)return;
  el.innerHTML=['MSD','HSD'].map(function(t){
    var rows=_reconRows(t,_daysAgo(30)), x=rows[rows.length-1];
    var name='<span style="color:var(--'+(t==='MSD'?'petrol':'diesel')+')">'+(t==='MSD'?'Petrol':'Diesel')+'</span>';
    if(!x)return '<div class="rc-box"><div class="rc-top">'+name+'</div><div class="rc-m">Needs two tank readings in the last 30 days. Enter one at each 9 AM shift change.</div></div>';
    var v=_rcVerdict(x), s=_reconSum(rows), L=function(k,b){ return '<div class="rc-l"><span>'+k+'</span><b>'+b+'</b></div>'; };
    return '<div class="rc-box"><div class="rc-top">'+name+'<span style="color:'+v.c+'">'+v.t+(x.wait?'':' '+_rcGap(x.gap))+'</span></div>'+
      '<div class="rc-m">'+_rcPt(x.from)+' to '+_rcPt(x.to)+'</div>'+
      L('Sold by the meters'+(x.tested?'<div class="rc-m">'+_rcL(x.sold)+' less '+_rcL(x.tested)+' test fuel poured back</div>':''),_rcL(x.net))+
      L('Gone from the tank<div class="rc-m">'+_rcL(x.from.L)+(x.loaded?' + '+_rcL(x.loaded)+' received':'')+' − '+_rcL(x.to.L)+' left</div>',_rcL(x.gone))+
      '<div class="rc-m" style="margin-top:6px">'+v.d+'</div>'+
      '<table class="rc-t"><thead><tr><th>Up to</th><th>Meters</th><th>Tank</th><th>Gap</th></tr></thead><tbody>'+
      rows.slice(-10).reverse().map(function(r){ var q=_rcVerdict(r);
        return '<tr><td>'+_rcPt(r.to)+'</td><td>'+(r.wait?'—':_rcL(r.net))+'</td><td>'+(r.wait?'—':_rcL(r.gone))+'</td><td style="color:'+q.c+';font-weight:700;white-space:nowrap">'+(r.wait?'waiting':_rcGap(r.gap)+(r.bad?' ⚠':' ✓'))+'</td></tr>'; }).join('')+
      '</tbody></table>'+(s.n?'<div class="rc-m" style="margin-top:8px">Last 30 days: <b style="color:'+_rcTone(s.open,s.bad)+'">'+_rcGap(s.gap)+'</b> on '+_rcL(s.net)+' sold'+
        (s.net>0?' ('+(Math.abs(s.gap)/s.net*100).toFixed(2)+'%)':'')+', allowed '+_rcL(s.tol)+(s.wait?'. '+s.wait+' waiting, not counted':'')+'.</div>':'')+'</div>';
  }).join('');
}
// The same verdict on the dashboard, for owners and managers.
function renderReconDash(){
  var el=document.getElementById('reconBox'); if(!el)return;
  if(!_alertCan()){ el.innerHTML=''; return; }
  var h=['MSD','HSD'].map(function(t){
    var rows=_reconRows(t,_daysAgo(30)), x=rows[rows.length-1]; if(!x)return ''; var v=_rcVerdict(x);
    return '<div class="rc-l"><span>'+(t==='MSD'?'Petrol':'Diesel')+'<div class="rc-m">Meters '+_rcL(x.net)+' · tank '+_rcL(x.gone)+' · to '+_rcPt(x.to)+'</div></span>'+
      '<b style="color:'+v.c+'">'+v.t+(x.wait?'':' '+_rcGap(x.gap))+'</b></div>'; }).join('');
  el.innerHTML=h?'<div class="rc-top" style="margin-top:12px;font-size:12px"><span>METERS AGAINST TANK</span><span class="dash-card-link" onclick="showPage(\'dip\')">DAYS →</span></div>'+h:'';
}

// ── 8. monthly loss report + daily chart ────────────────────────────────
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
