#!/usr/bin/env python3
"""
MF_BUGFIX_V1 — faults found in the money paths, each reproduced before it was fixed.

  Shift entry
  - A credit given and paid back in one shift no longer blocks an edit, nor
    stays behind as a debt when the shift is deleted.
  - An edited shift keeps its own pack, oil and counter prices, and leaves
    today's prices alone (cancel, save and a sync in between included).
  - An edit cannot slide onto another date or shift.
  - A blank closing count is no sale, and is pointed out. It used to sell the lot.
  - Re-saving an edit keeps a new customer's credit on that customer. It went to
    the first name in the list.
  - No customer is picked for you. A row with money and no name is not saved.
  - A sync no longer empties the 20 / 30 ml counts being typed.
  Ledger, reports, oil bills
  - Payments must be above zero; paise are rounded, so ₹1.10 can clear ₹1.10.
  - Same-day bills are paid morning first.
  - Wages build up month by month; three months used to cost one.
  - Loose oil from a bottle with no purchase price no longer lowers the cost.
  - Business PDF: a used advance is not counted twice.
  - "+ New item" on an oil bill makes the item; a deleted item is not swapped for
    the first one in the list; correcting an old bill keeps today's price.
  - Dip CSV total matches the page; recent shifts are in date order.

Needs patch_topbar.py. No database change.
Usage:  python3 patch_bug_fixes.py [path/to/index.html]   (idempotent)
"""
import os, re, shutil, subprocess, sys, tempfile

PATH = sys.argv[1] if len(sys.argv) > 1 else "index.html"
NEEDS = "MF_TOPBAR_V1"
SENTINEL = "MF_BUGFIX_V1"

# (name, old, new, times it must occur)
HUNKS = [
    # ── rates ──
    ('pack manager: 40 ml rate',
     r"""          oninput="document.getElementById('pack_rate').value=this.value;queueSaveRates();calc()"
          onchange="saveRatesNow()"
""",
     r"""          oninput="if(!_editingShiftId){document.getElementById('pack_rate').value=this.value;queueSaveRates();calc()}"
          onchange="if(this.value!=='')saveRates({pack:this.value})"
""", 1),
    ('20 / 30 ml counts survive a sync',
     r"""  const enabled=packSizesConfig.filter(p=>p.enabled);
  if(!enabled.length){c.innerHTML='';return;}
  c.innerHTML=enabled.map(ps=>`""",
     r"""  const enabled=packSizesConfig.filter(p=>p.enabled);
  if(!enabled.length){c.innerHTML='';return;}
  // MF_BUGFIX_V1: a sync redraws these cards; what is typed in them stays.
  const _had={}, _foc=(document.activeElement&&c.contains(document.activeElement))?document.activeElement.id:'';
  c.querySelectorAll('input[id]').forEach(e=>{ if(!/_rate$/.test(e.id)||e.id===_foc||_editingShiftId)_had[e.id]=e.value; });
  setTimeout(calc,0);
  c.innerHTML=enabled.map(ps=>`""", 1),
    ('20 / 30 ml rate box',
     r"""value="${ps.rate}" oninput="updatePackRate(${ps.size},this.value);calc()"></div>""",
     r"""value="${ps.rate}" oninput="if(!_editingShiftId&&this.value!=='')updatePackRate(${ps.size},this.value);calc()"></div>""", 1),
    ('20 / 30 ml counts survive a sync, end',
     r"""id="pack${ps.size}_val">—</span></div>
    </div>
  `).join('');
}
""",
     r"""id="pack${ps.size}_val">—</span></div>
    </div>
  `).join('');
  Object.keys(_had).forEach(k=>{ const e=document.getElementById(k); if(e)e.value=_had[k]; });
  if(_foc){ const e=document.getElementById(_foc); if(e)e.focus(); }
}
""", 1),
    ('an edit does not save its prices as today\'s',
     r"""function saveRates(){
  clearTimeout(_rateSaveTimer);
  const newRates={
    msd:document.getElementById('msd_rate').value,
    hsd:document.getElementById('hsd_rate').value,
    pack:document.getElementById('pack_rate').value,
    oil:document.getElementById('oil_rate').value
  };
  // Detect change vs previous; if changed, log to history
  const prev=JSON.parse(localStorage.getItem('fuelRates')||'null');
""",
     r"""// MF_BUGFIX_V1: `only` ({msd:102}) changes just that rate. While a saved shift
// is open for editing the boxes hold that shift's prices, not today's.
function saveRates(only){
  clearTimeout(_rateSaveTimer);
  if(_editingShiftId&&!only)return;
  const prev=JSON.parse(localStorage.getItem('fuelRates')||'null');
  const newRates={};
  ['msd','hsd','pack','oil'].forEach(function(k){
    newRates[k]=(only&&only[k]!=null)?String(only[k])
      :(only&&prev&&prev[k]!=null)?prev[k]:document.getElementById(k+'_rate').value;
  });
  // Detect change vs previous; if changed, log to history
""", 1),
    ('a sync does not touch the prices of an open edit',
     r"""  // here while a sync lands would be reset mid-keystroke.
  const saved=""",
     r"""  // here while a sync lands would be reset mid-keystroke.
  if(_editingShiftId)return;   // MF_BUGFIX_V1: the boxes hold the edited shift's prices
  const saved=""", 1),
    ('put today\'s prices back',
     r"""// MF_SHIFT_ENTRY_V1 ──────────────────────────────────────────────────────
var MF_DRAFT_PREFIX='mf_shift_draft_';
""",
     r"""// MF_BUGFIX_V1 ── after an edit the boxes go back to today's prices ──
function _resetRateBoxes(){
  var s={}; try{ s=JSON.parse(localStorage.getItem('fuelRates')||'{}')||{}; }catch(e){}
  ['msd','hsd','pack','oil'].forEach(function(k){ var e=document.getElementById(k+'_rate'); if(e&&s[k])e.value=s[k]; });
  (packSizesConfig||[]).forEach(function(p){ var e=document.getElementById('pack'+p.size+'_rate'); if(e)e.value=p.rate; });
}
// Correcting the price on the latest shift corrects today's price too, but only
// where today's price is still the one that was corrected.
function _afterEditRates(rec,prev){
  if(prev&&_pcIsLatest(rec.date,rec.shift,rec.id)){
    var was=_draftFromRecord(prev).f, now=rec.meters.rates, cur={}, fix={}, any=false;
    try{ cur=JSON.parse(localStorage.getItem('fuelRates')||'{}')||{}; }catch(e){}
    ['msd','hsd','pack','oil'].forEach(function(k){
      var a=+was[k+'_rate']||0, b=+now[k]||0;
      if(a>0&&b>0&&Math.abs(a-b)>0.004&&Math.abs((+cur[k]||0)-a)<0.005){ fix[k]=b; any=true; }
    });
    if(any)saveRates(fix);
  }
  _resetRateBoxes();
}
// What is sold = what there was, less what is left. Nothing typed for what is
// left means it was not counted, not that everything was sold.
function _soldTo(avail,curId){ return _vn(curId)==null?0:Math.max(0,avail-v(curId)); }
function _blankCloseIssues(){
  var out=[], chk=function(label,open,curId,unit){
    if(open>0&&_vn(curId)==null)out.push({level:'error',machine:label,
      msg:'Closing is not entered, so this counts as nothing sold (opening '+open+' '+unit+'). Type the closing; type 0 if none is left.'}); };
  [['msd1','MSD Machine 1'],['msd2','MSD Machine 2'],['hsd1','HSD Machine 1'],['hsd2','HSD Machine 2']]
    .forEach(function(m){ chk(m[1],v(m[0]+'_prev'),m[0]+'_cur','L'); });
  chk('40 ml packs',v('pack_prev')+_pack40Added().packs,'pack_cur','packs');
  (packSizesConfig||[]).filter(function(p){return p.enabled;}).forEach(function(p){
    chk(p.size+' ml packs',v('pack'+p.size+'_prev'),'pack'+p.size+'_cur','packs'); });
  chk('Loose oil',_r2(v('oil_prev')+_looseAdded().litres),'oil_cur','L');
  return out;
}
// A credit or collection row must say whose money it is.
function _custRowProblems(){
  var out=[];
  [['#cred_list .cred-row','cred','Credit'],['#credback_list .cred-row-3','credback','Collection']].forEach(function(k){
    document.querySelectorAll(k[0]).forEach(function(r){
      var a=parseFloat((r.querySelector('.'+k[1]+'-amt')||{}).value)||0; if(!a)return;
      var s=r.querySelector('.'+k[1]+'-name-sel'), i=r.querySelector('.'+k[1]+'-new-name');
      var n=(s&&s.style.display!=='none'&&s.value!=='__new__')?s.value:(i?_clean(i.value.trim()):'');
      if(!n)out.push(k[2]+' of '+fmt(a)+' has no customer. Pick who it is.');
      else if(a<0)out.push(k[2]+' for '+n+' is below zero ('+fmt(a)+').');
    });
  });
  return out;
}
// MF_SHIFT_ENTRY_V1 ──────────────────────────────────────────────────────
var MF_DRAFT_PREFIX='mf_shift_draft_';
var _editSsRate={};   // MF_BUGFIX_V1: counter prices of the shift being edited
""", 1),
    ('keep pack and oil prices on the shift',
     r"""  return {msd:(ms&&ms.r2>0)?ms.r2:v('msd_rate'),hsd:(hs&&hs.r2>0)?hs.r2:v('hsd_rate'),msdSplit:ms,hsdSplit:hs};""",
     r"""  var pk={};   // MF_BUGFIX_V1: without these an edit re-priced the shift at today's rates
  (packSizesConfig||[]).filter(function(p){return p.enabled;}).forEach(function(p){ pk[p.size]=v('pack'+p.size+'_rate')||p.rate||0; });
  return {msd:(ms&&ms.r2>0)?ms.r2:v('msd_rate'),hsd:(hs&&hs.r2>0)?hs.r2:v('hsd_rate'),msdSplit:ms,hsdSplit:hs,
          pack:v('pack_rate'),oil:v('oil_rate'),packs:pk};""", 1),
    ('draft keeps the counter prices of an edit',
     r"""          ss:ss, split:{msd:_splitOn('msd'),hsd:_splitOn('hsd')},""",
     r"""          ss:ss, ssRate:_editingShiftId?_editSsRate:null, split:{msd:_splitOn('msd'),hsd:_splitOn('hsd')},""", 1),
    ('apply the counter prices of an edit',
     r"""    if(typeof shiftSales!=='undefined'){ shiftSales=""",
     r"""    _editSsRate=(d.editing&&d.ssRate)||{};   // MF_BUGFIX_V1
    if(typeof shiftSales!=='undefined'){ shiftSales=""", 1),
    ('edit banner',
     r"""change what is wrong and SAVE. The saved entry is undone first, then this one applied. '+""",
     r"""change what is wrong and SAVE. The saved entry is undone first, then this one applied. The prices shown are that shift\'s own. '+""", 1),
    ('cancel an edit',
     r"""split:{msd:false,hsd:false},date:null,shift:null});
  if(typeof mfJumpToDueShift""",
     r"""split:{msd:false,hsd:false},date:null,shift:null});
  _resetRateBoxes();   // MF_BUGFIX_V1
  if(typeof mfJumpToDueShift""", 1),
    ('load a shift with its own prices',
     r"""  ['msd','hsd'].forEach(function(t){ var s=R&&R[t+'Split']; if(s){ f[t+'_before_l']""",
     r"""  // MF_BUGFIX_V1: older shifts did not keep pack and oil prices; work them out
  // from the value and the count where only one size was sold.
  var _exN=Object.keys(r.extraPackSold||{}).some(function(k){return +r.extraPackSold[k]>0;});
  var _pr=(R&&R.pack>0)?R.pack:(_exN?'':ratio(r.pv,r.ps)), _or=(R&&R.oil>0)?R.oil:ratio(r.ov,r.os);
  if(_pr>0)f.pack_rate=_pr; if(_or>0)f.oil_rate=_or;
  Object.keys((R&&R.packs)||{}).forEach(function(s){ if(R.packs[s]>0)f['pack'+s+'_rate']=R.packs[s]; });
  ['msd','hsd'].forEach(function(t){ var s=R&&R[t+'Split']; if(s){ f[t+'_before_l']""", 1),
    ('load a shift with its counter prices',
     r"""  var ss={}; (r.stockSold||[]).forEach(function(s){ ss[s.id]=s.qty; });""",
     r"""  var ss={}, ssRate={}; (r.stockSold||[]).forEach(function(s){ ss[s.id]=s.qty; if(+s.rate>0)ssRate[s.id]=+s.rate; });""", 1),
    ('load a shift with its counter prices, end',
     r"""          ss:ss, split:{msd:!!(R&&R.msdSplit)""",
     r"""          ss:ss, ssRate:ssRate, split:{msd:!!(R&&R.msdSplit)""", 1),
    ('warn before an edit that would drop a sale',
     r"""They stay saved as an unsaved entry for that shift.\n\nLoad '+id+' to edit?'))return;
""",
     r"""They stay saved as an unsaved entry for that shift.\n\nLoad '+id+' to edit?'))return;
  // MF_BUGFIX_V1: something sold in it is no longer on the form
  var _gone=Object.keys(r.extraPackSold||{}).filter(function(s){ return +r.extraPackSold[s]>0&&+s!==40&&
      !packSizesConfig.some(function(p){return p.enabled&&String(p.size)===String(s);}); }).map(function(s){return s+' ml packs';})
    .concat((r.stockSold||[]).concat(Array.isArray(r.looseOpened)?r.looseOpened:[]).filter(function(s){
      return !stock.some(function(x){return String(x.id)===String(s.id);}); }).map(function(s){return s.name||'an item';}));
  if(_gone.length&&!confirm(id+' sold '+_gone.join(', ')+', which is no longer in your list. If you edit and save, that sale drops out of the shift.\n\nEdit anyway?'))return;
""", 1),
    ('an edit stays on its own shift',
     r"""function _onSlotChanged(){
""",
     r"""function _onSlotChanged(){
  // MF_BUGFIX_V1: moving the date here used to save the edit over another shift
  if(!_draftRestoring&&_editingShiftId&&_curSlotId()!==_editingShiftId){
    var _er=records.find(function(x){return x.id===_editingShiftId;});
    if(_er){ document.getElementById('shiftDate').value=_er.date; setShift(_er.shift); calc();
      showToast('This is an edit of '+_er.id+', so its date and shift stay. If they are wrong, delete it and enter it again.'); return; }
  }
""", 1),
    # ── cost of loose oil ──
    ('loose oil cost (profit)',
     r"""    const litres=r.looseOpened.reduce((s2,o)=>s2+(o.qty||0)*(o.size||0),0);""",
     r"""    // MF_BUGFIX_V1: a bottle with no purchase price is left out of both sides
    const litres=r.looseOpened.reduce((s2,o)=>s2+(uc[String(o.id)]>0?(o.qty||0)*(o.size||0):0),0);""", 1),
    ('loose oil cost (detail)',
     r"""      var li=r.looseOpened.reduce(function(s,o){return s+(o.qty||0)*(o.size||0);},0);""",
     r"""      var li=r.looseOpened.reduce(function(s,o){return s+(uc[String(o.id)]>0?(o.qty||0)*(o.size||0):0);},0);""", 1),
    ('recent shifts in order',
     r"""  const recent = records.slice(0,8);""",
     r"""  const recent = records.slice().sort((a,b)=>String(b.date).localeCompare(String(a.date))||_shiftRank(b.shift)-_shiftRank(a.shift)).slice(0,8);   // MF_BUGFIX_V1""", 1),
    # ── blank closings ──
    ('point out a blank closing',
     r"""  const issues=_extra.slice();
""",
     r"""  const issues=_extra.concat(_blankCloseIssues());   // MF_BUGFIX_V1
""", 1),
    ('packs sold', r"""  const ps=Math.max(0,v('pack_prev')+_pack40Added().packs-v('pack_cur'));   // MF_TANK_PACK_V1""",
     r"""  const ps=_soldTo(v('pack_prev')+_pack40Added().packs,'pack_cur');   // MF_TANK_PACK_V1, MF_BUGFIX_V1""", 2),
    ('loose oil sold, on screen', r"""  const os=Math.max(0,v('oil_prev')+_lAdd.litres-v('oil_cur'));""",
     r"""  const os=_soldTo(v('oil_prev')+_lAdd.litres,'oil_cur');""", 1),
    ('loose oil sold, saved', r"""  const os=Math.max(0,v('oil_prev')+looseAdded.litres-v('oil_cur'));""",
     r"""  const os=_soldTo(v('oil_prev')+looseAdded.litres,'oil_cur');""", 1),
    ('other packs sold', r"""      const sold=Math.max(0,v('pack'+p.size+'_prev')-v('pack'+p.size+'_cur'));""",
     r"""      const sold=_soldTo(v('pack'+p.size+'_prev'),'pack'+p.size+'_cur');""", 2),
    ('a blank jar is saved blank', r"""    meters:{oil_prev:v('oil_prev'),oil_cur:v('oil_cur'),""",
     r"""    meters:{oil_prev:_vn('oil_prev'),oil_cur:_vn('oil_cur'),   // MF_BUGFIX_V1: blank is not 0""", 1),
    ('counter table price',
     r"""  stock.forEach(function(item){
    const sc=item.qty<=0?'szero':item.qty<=3?'slow':'sok';
    const nm=""",
     r"""  stock.forEach(function(item){
    const _rt=(_editSsRate||{})[item.id]||item.rate;   // MF_BUGFIX_V1: an edit keeps the price it was sold at
    const sc=item.qty<=0?'szero':item.qty<=3?'slow':'sok';
    const nm=""", 1),
    ('counter table price, input', r"""data-id="'+item.id+'" data-rate="'+item.rate+'"'""",
     r"""data-id="'+item.id+'" data-rate="'+_rt+'"'""", 1),
    ('counter table price, shown', r"""      +'<td>\u20b9'+item.rate+'</td>'
      +'<td style="color:var(--purple);font-weight:600" id="ss_amt_'""",
     r"""      +'<td>\u20b9'+_rt+'</td>'
      +'<td style="color:var(--purple);font-weight:600" id="ss_amt_'""", 1),
    # ── customer rows ──
    ('no customer picked by default',
     r"""        ${opts}
        <option value="__new__">\u2795 New customer...</option>""",
     r"""        <option value="">\u2014 Pick customer \u2014</option>
        ${opts}
        <option value="__new__">\u2795 New customer...</option>""", 2),
    ('no customer picked by default, refresh',
     r"""    sel.innerHTML=opts+`<option value="__new__"${cur""",
     r"""    sel.innerHTML='<option value="">\u2014 Pick customer \u2014</option>'+opts+`<option value="__new__"${cur""", 2),
    ('a name stays picked when its only bill is undone',
     r"""    const cur=sel.value;
    const opts=names.map(""",
     r"""    const cur=sel.value;
    // MF_BUGFIX_V1: re-saving an edit first undoes the old entry. A customer whose
    // only bill was in it left the list, and the money moved to the first name.
    const opts=names.concat(cur&&cur!=='__new__'&&!names.includes(cur)?[cur]:[]).map(""", 2),
    # ── saving ──
    ('refuse money with no name',
     r"""function saveShift(){
  calc();
""",
     r"""function saveShift(){
  calc();
  // MF_BUGFIX_V1
  const _rp=_custRowProblems();
  if(_rp.length){ alert('Not saved yet:\n\n• '+_rp.join('\n• ')); return; }
  if(_editingShiftId&&_curSlotId()!==_editingShiftId&&records.some(r=>r.id===_editingShiftId)){
    alert('Not saved: you are editing '+_editingShiftId+' but the form is on '+_curSlotId()+'. Put the date and shift back, or cancel the edit.'); return; }
""", 1),
    ('collections pay the morning bill first',
     r"""        .sort((a,b)=>String(a.date||'').localeCompare(String(b.date||''))||((a.id||0)-(b.id||0)));
      const _shiftPayRows=[];""",
     r"""        .sort(_ledCmp);   // MF_BUGFIX_V1: same date, morning before night
      const _shiftPayRows=[];""", 1),
    ('counter prices end with the edit',
     r"""  shiftSales={};renderStockSales();renderMasterStock();
  // MF_SHIFT_ENTRY_V1: saved""",
     r"""  shiftSales={};_editSsRate={};renderStockSales();renderMasterStock();
  const _wasEdit=!!_editingShiftId;   // MF_BUGFIX_V1
  // MF_SHIFT_ENTRY_V1: saved""", 1),
    ('today\'s prices return after an edit',
     r"""_dropDraft(rec.id); _editingShiftId=null;
""",
     r"""_dropDraft(rec.id); _editingShiftId=null;
  if(_wasEdit)_afterEditRates(rec,_prevRec);
""", 1),
    ('undo: money paid in the same shift is undone with it',
     r"""  const _real=function(e){return (e.paidBack||0)-(typeof _advSettled==='function'?_advSettled(e):0);};""",
     r"""  // MF_BUGFIX_V1: nor does money this same shift collected, which is undone too.
  const _ownPaid=function(e){return pays.reduce(function(s,p){
    return s+((p.kind!=='advance'&&p.ledgerId!=null&&String(_intId(p.ledgerId))===String(_intId(e.id)))?(+p.amount||0):0);},0);};
  const _real=function(e){return _r2((e.paidBack||0)-(typeof _advSettled==='function'?_advSettled(e):0)-_ownPaid(e));};""", 1),
    # ── ledger ──
    ('ledger entry amount',
     r"""  if(!name||!amt){showToast('Fill in name and amount');return;}""",
     r"""  amt=_r2(amt);   // MF_BUGFIX_V1: a minus sign turned a credit into an advance
  if(!name||!(amt>0)){showToast('Fill in the name and an amount above zero');return;}""", 1),
    ('ledger entry amount, open account',
     r"""  if(!amt){showToast('Enter amount');return;}
  if(type==='advance')""",
     r"""  amt=_r2(amt);   // MF_BUGFIX_V1
  if(!(amt>0)){showToast('Enter an amount above zero');return;}
  if(type==='advance')""", 1),
    ('payment against a bill',
     r"""  const remaining=totalAbs-(entry.paidBack||0);
  const inp=document.getElementById('pay_inp_'+id);
  const inputAmt=inp?parseFloat(inp.value)||0:remaining;
  if(!inputAmt){""",
     r"""  const remaining=_r2(totalAbs-(entry.paidBack||0));   // MF_BUGFIX_V1: paise, and never below zero
  const inp=document.getElementById('pay_inp_'+id);
  const inputAmt=_r2(inp?parseFloat(inp.value)||0:remaining);
  if(!(inputAmt>0)){""", 1),
    ('payment against a bill, rounded',
     r"""  entry.paidBack=(entry.paidBack||0)+inputAmt;
""",
     r"""  entry.paidBack=_r2((entry.paidBack||0)+inputAmt);
""", 1),
    ('customer list balance',
     r"""    const creditOutstanding=c.creditGiven-c.paid;
    const advanceRemaining=c.advanceReceived-c.advanceUsed;
    const netBalance=creditOutstanding-advanceRemaining;
""",
     r"""    const creditOutstanding=c.creditGiven-c.paid;
    const advanceRemaining=c.advanceReceived-c.advanceUsed;
    const netBalance=_r2(creditOutstanding-advanceRemaining);   // MF_BUGFIX_V1
""", 1),
    ('customer page balance',
     r"""  const creditOutstanding=creditGiven-paid;
  const advanceRemaining=advanceReceived-advanceUsed;
  const netBalance=creditOutstanding-advanceRemaining;
""",
     r"""  const creditOutstanding=_r2(creditGiven-paid);   // MF_BUGFIX_V1
  const advanceRemaining=_r2(advanceReceived-advanceUsed);
  const netBalance=_r2(creditOutstanding-advanceRemaining);
""", 1),
    ('customer page rows',
     r"""    const remaining=totalAbs-(e.paidBack||0);
    const settled=""",
     r"""    const remaining=_r2(totalAbs-(e.paidBack||0));   // MF_BUGFIX_V1
    const settled=""", 1),
    ('editing an advance keeps its label',
     r"""      <option${e.fuel==='Other'?' selected':''}>Other</option>
""",
     r"""      <option${e.fuel==='Other'?' selected':''}>Other</option>
      ${['MSD','HSD','Oil','MSD/HSD','Other'].includes(e.fuel)?'':'<option selected>'+_esc(e.fuel||'')+'</option>'}
""", 1),
    # ── oil bills ──
    ('oil bill: nothing picked by default',
     r"""  const opts=
    '<optgroup label="Oil &amp; counter stock">'+""",
     r"""  const opts='<option value="">— Pick item —</option>'+   // MF_BUGFIX_V1
    '<optgroup label="Oil &amp; counter stock">'+""", 1),
    ('oil bill: new item asks its name',
     r"""<select id="or_stock_${id}" style=""",
     r"""<select id="or_stock_${id}" onchange="orPickNew(this)" style=""", 1),
    ('oil bill: new item',
     r"""function calcOrRow(id){
""",
     r"""// MF_BUGFIX_V1: "+ New item" asks for the name; the item is made when the bill is saved.
function orPickNew(sel){
  if(sel.value!=='__new__')return;
  const name=_clean(String(prompt('Name of the new item (as it should show in stock):','')||'').trim());
  sel.value=''; if(!name)return;
  const have=stock.find(s=>_normName(s.name)===_normName(name));
  if(have){ sel.value=String(have.id); showToast(have.name+' is already in stock, so it is picked'); return; }
  const o=document.createElement('option'); o.value='new:'+name; o.textContent=name+' (new)';
  sel.appendChild(o); sel.value=o.value;
}
function calcOrRow(id){
""", 1),
    ('oil bill: every line names its item',
     r"""  const _orEdit=_orEditId?oilReg.find(x=>x.id===_orEditId):null;
""",
     r"""  if([...document.querySelectorAll('[id^="or_item_"]')].some(function(row){   // MF_BUGFIX_V1
    const k=row.id.split('_')[2], s=document.getElementById('or_stock_'+k);
    return (parseFloat(document.getElementById('or_qty_'+k)?.value)||0)>0&&(!s||!s.value||s.value==='__new__');})){
    showToast('Pick the item on every line that has a quantity');return;}
  const _orEdit=_orEditId?oilReg.find(x=>x.id===_orEditId):null;
  // Correcting a bill moves today's price only if the price on that line was changed.
  const _oldSell={}; ((_orEdit&&_orEdit.items)||[]).forEach(it=>{ _oldSell[String(it.stockId)]=+it.sell||0; });
  const _sellFor=(sid,sell)=>(String(sid) in _oldSell&&Math.abs(_oldSell[String(sid)]-sell)<0.005)?0:sell;
""", 1),
    ('oil bill: make the new item',
     r"""    const stockId=document.getElementById('or_stock_'+rowId)?.value;
    const qty=""",
     r"""    let stockId=document.getElementById('or_stock_'+rowId)?.value;
    const qty=""", 1),
    ('oil bill: make the new item, on save',
     r"""    if(qty>0){
      if(String(stockId).indexOf('pack:')===0){
        // A pack line.""",
     r"""    if(qty>0){
      if(String(stockId).indexOf('new:')===0){   // MF_BUGFIX_V1
        const nm=String(stockId).slice(4);
        let ni=stock.find(s=>_normName(s.name)===_normName(nm));
        if(!ni){ ni={id:_newId(),name:nm,cat:'Oil',qty:0,rate:sell||0,unit:'Bottle'}; stock.push(ni); }
        stockId=String(ni.id);
      }
      if(String(stockId).indexOf('pack:')===0){
        // A pack line.""", 1),
    ('oil bill: pack price', r"""        const changed=_applySellRate(String(size),sell);""",
     r"""        const changed=_applySellRate(String(size),_sellFor(stockId,sell));""", 1),
    ('oil bill: name of a deleted item',
     r"""        const name=stockItem?stockItem.name:(stockId==='__new__'?'Unknown':stockId);""",
     r"""        const _was=((_orEdit&&_orEdit.items)||[]).find(x=>String(x.stockId)===String(stockId));   // MF_BUGFIX_V1
        const name=stockItem?stockItem.name:((_was&&_was.name)||stockId);""", 1),
    ('oil bill: item price', r"""          const changed=_applySellRate(stockItem,sell);""",
     r"""          const changed=_applySellRate(stockItem,_sellFor(stockId,sell));""", 1),
    ('oil bill: edit shows a deleted item',
     r"""    if(s&&[].some.call(s.options,function(o){return o.value===String(it.stockId);}))s.value=String(it.stockId);
""",
     r"""    // MF_BUGFIX_V1: an item no longer in stock is shown by name. The list used to
    // fall back to its first entry, and saving put the bottles on that item.
    if(s&&it.stockId!=='__new__'&&![].some.call(s.options,function(o){return o.value===String(it.stockId);})){
      var _o=document.createElement('option'); _o.value=String(it.stockId); _o.textContent=(it.name||'Item')+' (not in stock list)'; s.appendChild(_o); }
    if(s&&it.stockId!=='__new__')s.value=String(it.stockId);
""", 1),
    # ── tanks ──
    ('dip CSV total',
     r"""    cum[r.type]=(cum[r.type]||0)+(r.variation||0);
    lines.push(""",
     r"""    if(!r.unused)cum[r.type]=(cum[r.type]||0)+(r.variation||0);   // MF_BUGFIX_V1: as on the page
    lines.push(""", 1),
    ('fuel load needs a date',
     r"""  if(!inv||!supplier||!volKL||!basic){showToast('Fill Invoice, Supplier, Volume (KL) and Basic Price');return;}""",
     r"""  if(!date){showToast('Pick the date of the load');return;}   // MF_BUGFIX_V1: no date, no tank
  if(!inv||!supplier||!volKL||!basic){showToast('Fill Invoice, Supplier, Volume (KL) and Basic Price');return;}""", 1),
    ('fuel load: pump rate',
     r"""  if(updateRate&&sell>0&&(typeof _flRateOk!=='function'||_flRateOk(date,type,sell))){   // MF_FUELLOAD_V1
    if(type==='MSD'){document.getElementById('msd_rate').value=sell;saveRates();}
    if(type==='HSD'){document.getElementById('hsd_rate').value=sell;saveRates();}
  }
""",
     r"""  var _rateSet=false;   // MF_BUGFIX_V1: say it only when it was done
  if(updateRate&&sell>0&&(typeof _flRateOk!=='function'||_flRateOk(date,type,sell))){   // MF_FUELLOAD_V1
    var _rk=type==='MSD'?'msd':'hsd', _ro={}; _ro[_rk]=sell; _rateSet=true;
    if(!_editingShiftId)document.getElementById(_rk+'_rate').value=sell;
    saveRates(_ro);
  }
""", 1),
    ('fuel load: message', r"""  showToast('✓ Fuel load saved!'+(updateRate?' Selling rate updated.':''));""",
     r"""  showToast('✓ Fuel load saved!'+(_rateSet?' Selling rate updated.':''));""", 1),
    # ── business PDF ──
    ('PDF: credit outstanding',
     r"""    return s+ledger.filter(e=>e.customer===name).reduce((a,e)=>a+(e.amount-e.paidBack),0);
  },0);
  const totalCreditGiven=ledger.reduce((s,e)=>s+e.amount,0);
  const totalCreditPaid=ledger.reduce((s,e)=>s+e.paidBack,0);""",
     r"""    return s+Math.max(0,_custPosition(name).net);   // MF_BUGFIX_V1: as on the dashboard
  },0);
  const totalCreditGiven=ledger.reduce((s,e)=>s+Math.max(0,e.amount||0),0);
  const totalCreditPaid=ledger.reduce((s,e)=>s+((e.amount||0)>0?(e.paidBack||0):0),0);""", 1),
    ('PDF: customer table',
     r"""          const g=ent.reduce((s,e)=>s+e.amount,0);
          const p=ent.reduce((s,e)=>s+e.paidBack,0);
          const d=g-p;""",
     r"""          const g=ent.reduce((s,e)=>s+Math.max(0,e.amount||0),0);
          const p=ent.reduce((s,e)=>s+((e.amount||0)>0?(e.paidBack||0):0),0);
          const d=_custPosition(name).net;   // MF_BUGFIX_V1: below zero = advance held""", 1),
    ('PDF: customer heading',
     r"""      const given=entries.reduce((s,e)=>s+e.amount,0);
      const paid=entries.reduce((s,e)=>s+e.paidBack,0);
      const due=given-paid;""",
     r"""      const given=entries.reduce((s,e)=>s+Math.max(0,e.amount||0),0);
      const paid=entries.reduce((s,e)=>s+((e.amount||0)>0?(e.paidBack||0):0),0);
      const due=_custPosition(name).net;
      const _left=e=>_r2((e.amount||0)<0?(e.amount||0)+(e.paidBack||0):(e.amount||0)-(e.paidBack||0));""", 1),
    ('PDF: customer rows',
     r"""`<span style="color:${(e.amount-e.paidBack)>0?'#c62828':'#2e7d32'};font-weight:700">${fmtR(e.amount-e.paidBack)}</span>`""",
     r"""`<span style="color:${_left(e)>0?'#c62828':'#2e7d32'};font-weight:700">${fmtR(_left(e))}</span>`""", 1),
    # ── wages ──
    ('wages: where an open period starts',
     r"""  if(hi<lo)return out;
  var _hiAll=hi;   // MF_STAFF_V1
""",
     r"""  if(hi<lo)return out;
  if(!from){   // MF_BUGFIX_V1: "all time" begins with the first thing recorded
    lo=hi.slice(0,8)+'01';
    records.concat(typeof staffAttendance!=='undefined'?staffAttendance:[]).forEach(function(x){ if(x&&x.date&&x.date<lo)lo=x.date; });
  }
  var _hiAll=hi;   // MF_STAFF_V1
""", 1),
    ('wages: month by month',
     r"""    if(start>hi)return;
    out.staff++;
    var byDate={};
""",
     r"""    if(start>hi)return;
    out.staff++;
    // MF_BUGFIX_V1: a salary is per month. One pass over a quarter paid one month.
    var _last=hi, _seg=start, _onC=false;
    while(_seg<=_last){
    start=_seg;
    hi=_isoLocal(new Date(+_seg.slice(0,4),+_seg.slice(5,7),0)); if(hi>_last)hi=_last;
    _seg=_isoLocal(new Date(+hi.slice(0,4),+hi.slice(5,7)-1,+hi.slice(8,10)+1));
    var byDate={};
""", 1),
    ('wages: month by month, count',
     r"""      if(covered<0.5 && cfg.basis!=='deduct') out.onContract++;
""",
     r"""      if(covered<0.5 && cfg.basis!=='deduct' && !_onC){ out.onContract++; _onC=true; }
""", 1),
    ('wages: month by month, end',
     r"""    } else {
      out.earned+=perDay*days;
    }
  });
""",
     r"""    } else {
      out.earned+=perDay*days;
    }
    }
  });
""", 1),
]


def main():
    src = open(PATH, encoding="utf-8").read()
    if SENTINEL in src:
        print(f"Nothing to do — {SENTINEL} already applied."); return
    if NEEDS not in src:
        sys.exit(f"✗ {NEEDS} not found — run patch_topbar.py first. Nothing written.")
    out = src
    for name, old, new, times in HUNKS:
        n = out.count(old)
        if n != times:
            sys.exit(f"✗ {name}: anchor found {n} time(s), expected {times} — nothing written")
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
