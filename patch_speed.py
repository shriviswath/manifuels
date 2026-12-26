#!/usr/bin/env python3
"""
MF_SPEED_V1 — faster open, smaller syncs, and no missed updates.

Measured on a made-up nine-month station (see CHANGELOG). No database change is
needed. db/022_realtime_notes.sql is optional: it lets notes sync instantly.

Speed
  S1  Each table is read in one request when it fits, not "until an empty page",
      and all tables are read together instead of one after another.
  S2  A change on another phone re-reads the tables that changed, not all of them.
  S3  Book stock for a list of dips is worked out from sorted lists instead of
      re-reading every shift and dip for every row. Same figures, same order
      of addition.
  S4  After a sync only the open page is redrawn; the others draw when opened.
  S5  The dashboard draws from this phone's data at once, before the sync.
  S6  The deleted-rows list is parsed once, not once per row.

Correctness (found while measuring)
  C1  A change that arrived while a sync was running was dropped and stayed
      missing until something else changed. It is now queued.
  C2  An entry parked in the outbox while the outbox was being sent was
      overwritten and lost. Only jobs that were dealt with are removed now.
  C3  "Live" meant only that the channel was joined. It now waits for the server
      to confirm the tables are being watched; otherwise the 5-minute poll runs.
  C4  Times were compared as text. The phone writes "…816Z", the server returns
      "…816+00:00", and "Z" sorts after "+", so a row just saved always looked
      newer than itself and was sent again on every sync. With C1 each send
      came back as a change and was sent again without end.

Usage:  python3 patch_speed.py [path/to/index.html]   (idempotent)
sw.js is changed separately: on a weak signal the saved app opens after 3 s.
"""
import os, re, shutil, subprocess, sys, tempfile

PATH = sys.argv[1] if len(sys.argv) > 1 else "index.html"
SENTINEL = "MF_SPEED_V1"

HUNKS = [
# ── S5 ────────────────────────────────────────────────────────────────────
("showApp: draw first, then sync",
r"""  setTimeout(function(){
    if(typeof loadAllFromSupabase==='function') loadAllFromSupabase().then(function(){ if(typeof initMultiDeviceSync==='function') initMultiDeviceSync(); if(typeof renderDashboard==='function'&&document.getElementById('page-dashboard')&&document.getElementById('page-dashboard').classList.contains('active')) renderDashboard(); });
    setTimeout(function(){
      if(typeof renderDashboard==='function')renderDashboard();
      if(typeof renderGlobalAlertBell==='function')renderGlobalAlertBell();
    },1200);
  },800);
""",
r"""  // MF_SPEED_V1: draw from this phone's data at once; the sync redraws it.
  setTimeout(function(){
    var draw=function(){
      try{
        var pd=document.getElementById('page-dashboard');
        if(typeof renderDashboard==='function'&&pd&&pd.classList.contains('active'))renderDashboard();
        if(typeof renderGlobalAlertBell==='function')renderGlobalAlertBell();
      }catch(e){ console.warn('First draw:',e); }   // never let a drawing fault stop the sync
    };
    draw();
    setTimeout(function(){
      // Listen before reading, so a change made during the first read is not missed.
      if(typeof initMultiDeviceSync==='function') initMultiDeviceSync();
      if(typeof loadAllFromSupabase==='function') loadAllFromSupabase().then(function(){ if(typeof initMultiDeviceSync==='function') initMultiDeviceSync(); draw(); });
    },50);
  },0);
"""),

# ── S4 ────────────────────────────────────────────────────────────────────
("showPage: fuel-load totals drawn on open",
r"""  if(p==='fuelload'){if(typeof flShowTab==='function')flShowTab('new');}
""",
r"""  if(p==='fuelload'){if(typeof flShowTab==='function')flShowTab('new');if(typeof renderFuelLoads==='function')renderFuelLoads();}   // MF_SPEED_V1: no longer drawn while hidden
"""),
("_rerenderAll: only the open page",
r"""function _rerenderAll(){
  if(typeof renderMasterStock==='function')renderMasterStock();
  if(typeof renderStockSales==='function') renderStockSales();
  if(typeof renderHistory==='function')    renderHistory();
  if(typeof renderLedger==='function')     renderLedger();
  if(typeof renderOilReg==='function')     renderOilReg();
  if(typeof renderFuelLoads==='function')  renderFuelLoads();
  if(typeof renderPackReg==='function')    renderPackReg();
}
""",
r"""// MF_SPEED_V1: the open page only. showPage() draws every other page from the
// same data when it is opened. The sales list on the entry page is the one
// exception: nothing redraws it on opening.
function _rerenderAll(){
  if(typeof renderStockSales==='function') renderStockSales();
  const a=document.querySelector('.page.active'), pid=a&&a.id?a.id.replace('page-',''):'';
  if(pid==='stock'   &&typeof renderMasterStock==='function')renderMasterStock();
  if(pid==='history' &&typeof renderHistory==='function')    renderHistory();
  if(pid==='ledger'  &&typeof renderLedger==='function')     renderLedger();
  if(pid==='oilreg'  &&typeof renderOilReg==='function')     renderOilReg();
  if(pid==='oilreg'  &&typeof renderPackReg==='function')    renderPackReg();
  if(pid==='fuelload'&&typeof renderFuelLoads==='function')  renderFuelLoads();
}
"""),
("silentSync: do not draw the open page twice",
r"""      if(pid==='history' && typeof renderHistory==='function')    renderHistory();
      if(pid==='ledger'  && typeof renderLedger==='function')     renderLedger();
      if(pid==='stock'   && typeof renderMasterStock==='function')renderMasterStock();
      if(pid==='oilreg'  && typeof renderOilReg==='function')     renderOilReg();
      if(pid==='fuelload'&& typeof renderFuelLoads==='function')  renderFuelLoads();
      if(pid==='notes' """,
r"""      // history, ledger, stock, oilreg and fuelload were just drawn by _rerenderAll (MF_SPEED_V1)
      if(pid==='notes' """),
("sync: dip page only when open",
r"""      if(typeof renderDip==='function')renderDip();
    }

    if (setRes.data && _settingsUnsent()) {""",
r"""      if(typeof renderDip==='function'&&document.querySelector('#page-dip.active'))renderDip();   // MF_SPEED_V1: showPage draws it on open
    }

    if (setRes.data && _settingsUnsent()) {"""),

# ── S3 ────────────────────────────────────────────────────────────────────
("_anchorDip: use the index when given",
r"""function _anchorDip(type,date,rank){
  var best=null;
""",
r"""// MF_SPEED_V1 — a list of dips asks for the book at every one of them, and each
// answer used to read every dip, load and shift again: dips × shifts, growing
// with the square of the months on record. This sorts them once, for ONE list,
// and is thrown away with it — nothing is remembered between calls, so there is
// nothing to go stale. Returns null (use the full scan) if any date is not
// YYYY-MM-DD, because the order below relies on it.
function _tankIndex(){
  var ok=true, iso=/^\d{4}-\d{2}-\d{2}$/;
  var key=function(d,r){ if(!iso.test(String(d||'')))ok=false; return d+'|'+r; };
  var ix={MSD:{dips:[],loads:[],shifts:null},HSD:{dips:[],loads:[],shifts:null}};
  var by=function(a,b){ return a.k<b.k?-1:(a.k>b.k?1:a.i-b.i); };
  (typeof dipReadings!=='undefined'?dipReadings:[]).forEach(function(d,i){
    if(ix[d.type])ix[d.type].dips.push({k:key(d.date,_slotRank(d.slot)),i:i,s:String(d.savedAt||''),row:d}); });
  (typeof fuelLoads!=='undefined'?fuelLoads:[]).forEach(function(l,i){
    if(ix[l.type])ix[l.type].loads.push({k:key(l.date,1.5),i:i,row:l}); });
  var sh=records.map(function(r,i){ return {k:key(r.date,_shiftRank(r.shift)),i:i,row:r}; }).sort(by);
  if(!ok)return null;
  ['MSD','HSD'].forEach(function(t){
    // same point: recorded last wins; recorded together: first in the list wins
    ix[t].dips.sort(function(a,b){ return a.k<b.k?-1:(a.k>b.k?1:(a.s<b.s?-1:(a.s>b.s?1:b.i-a.i))); });
    ix[t].loads.sort(by); ix[t].shifts=sh;
  });
  return ix;
}
// First position in a sorted list whose key is >= k (or > k when after).
function _ixPos(list,k,after){
  var lo=0,hi=list.length;
  while(lo<hi){ var m=(lo+hi)>>1; if(after?list[m].k<=k:list[m].k<k)lo=m+1; else hi=m; }
  return lo;
}
// Rows strictly after `from`, up to and including `to`, in their original
// order, so the litres add up in the same order and to the same last digit.
function _ixRange(list,from,to){
  var a=from?_ixPos(list,from.date+'|'+from.rank,true):0, b=_ixPos(list,to.date+'|'+to.rank,true);
  return a>=b?[]:list.slice(a,b).sort(function(x,y){return x.i-y.i;}).map(function(x){return x.row;});
}
function _anchorDip(type,date,rank,ix){
  if(ix&&ix[type]){ var _p=_ixPos(ix[type].dips,date+'|'+rank,false); return _p?ix[type].dips[_p-1].row:null; }
  var best=null;
"""),
("_tankMovement: use the index when given",
r"""function _tankMovement(type,from,to){
  var loaded=0,sold=0,tested=0;
  (typeof fuelLoads!=='undefined'?fuelLoads:[]).forEach(function(l){""",
r"""function _tankMovement(type,from,to,ix){
  var loaded=0,sold=0,tested=0;
  var _x=ix&&ix[type];   // MF_SPEED_V1: only the rows in range; the checks below still run
  (_x?_ixRange(_x.loads,from,to):(typeof fuelLoads!=='undefined'?fuelLoads:[])).forEach(function(l){"""),
("_tankMovement: shifts",
r"""  records.forEach(function(r){
    var rr=_shiftRank(r.shift);
    if(from&&_posCmp(""",
r"""  (_x?_ixRange(_x.shifts,from,to):records).forEach(function(r){
    var rr=_shiftRank(r.shift);
    if(from&&_posCmp("""),
("bookStock: takes an index",
r"""function bookStock(type,date,slot){
  var rank=_slotRank(slot);
  var anchor=_anchorDip(type,date,rank);
""",
r"""function bookStock(type,date,slot,ix){   // ix: optional, from _tankIndex()
  var rank=_slotRank(slot);
  var anchor=_anchorDip(type,date,rank,ix);
"""),
("bookStock: opening, forwards",
"      var _mo=_tankMovement(type,_opP,{date:date,rank:rank});\n",
"      var _mo=_tankMovement(type,_opP,{date:date,rank:rank},ix);\n"),
("bookStock: opening, backwards",
"      var _mb=_tankMovement(type,{date:date,rank:rank},_opP);\n",
"      var _mb=_tankMovement(type,{date:date,rank:rank},_opP,ix);\n"),
("bookStock: since the last dip",
"  var mv=_tankMovement(type,from,{date:date,rank:rank});\n",
"  var mv=_tankMovement(type,from,{date:date,rank:rank},ix);\n"),
("_dipLive: takes an index",
"function _dipLive(r){\n  var b=bookStock(r.type,r.date,r.slot);\n",
"function _dipLive(r,ix){\n  var b=bookStock(r.type,r.date,r.slot,ix);\n"),
("_dipSortedLive: one index for the list",
"function _dipSortedLive(){ return _dipSorted().map(_dipLive); }\n",
"function _dipSortedLive(){ var ix=_tankIndex(); return _dipSorted().map(function(r){ return _dipLive(r,ix); }); }   // MF_SPEED_V1\n"),

# ── S6 ────────────────────────────────────────────────────────────────────
("tombstones: parse once",
r"""function _tombRead(){
  try{ return JSON.parse(localStorage.getItem(MF_TOMB_KEY)||'{}'); }catch(e){ return {}; }
}
function _tombWrite(t){
  try{ localStorage.setItem(MF_TOMB_KEY, JSON.stringify(t)); }catch(e){}
}""",
r"""// MF_SPEED_V1: the merge asks once per row. Parsed again only when the stored
// text differs, so a delete made in another tab is still seen.
var _tombMemo={raw:null,obj:null};
function _tombRead(){
  try{
    var raw=localStorage.getItem(MF_TOMB_KEY)||'{}';
    if(_tombMemo.raw!==raw)_tombMemo={raw:raw,obj:JSON.parse(raw)};
    return _tombMemo.obj;
  }catch(e){ return {}; }
}
function _tombWrite(t){
  try{ var raw=JSON.stringify(t); localStorage.setItem(MF_TOMB_KEY, raw); _tombMemo={raw:raw,obj:t}; }
  catch(e){ _tombMemo={raw:null,obj:null}; }
}"""),

# ── C2 ────────────────────────────────────────────────────────────────────
("outbox: one send at a time",
r"""async function _outboxFlush(){
  if(!_currentUser||!_supa)return 0;
  if(typeof navigator!=='undefined' && navigator.onLine===false)return 0;
  let q=_outboxRead();
  if(!q.length)return 0;
""",
r"""var _outboxFlushP=null;   // MF_SPEED_V1: "back online" and a sync can both ask at once
function _outboxFlush(){
  if(!_outboxFlushP)_outboxFlushP=_outboxFlushRun().finally(function(){ _outboxFlushP=null; });
  return _outboxFlushP;
}
async function _outboxFlushRun(){
  if(!_currentUser||!_supa)return 0;
  if(typeof navigator!=='undefined' && navigator.onLine===false)return 0;
  let q=_outboxRead();
  if(!q.length)return 0;
  if(q.some(function(j){return j.qid==null;})){ q.forEach(function(j){ if(j.qid==null)j.qid=_newId(); }); _outboxWrite(q); }
  const _taken=new Set(q.map(function(j){return String(j.qid);}));
"""),
("outbox: keep what was queued meanwhile",
r"""  const sent=q.length-kept.length;
  _outboxWrite(kept);
  return sent;
""",
r"""  const sent=q.length-kept.length;
  // MF_SPEED_V1: sending takes seconds and entries can be parked meanwhile.
  // Writing back `kept` alone erased them. Remove only the jobs taken above.
  const _late=_outboxRead().filter(function(j){return !_taken.has(String(j.qid));});
  _outboxWrite(_late.length?_outboxCompact(kept.concat(_late)):kept);
  return sent;
"""),

# ── S1 ────────────────────────────────────────────────────────────────────
("_sbSelectAll: ask for the count, fetch the rest together",
r"""  let from=0, all=[];
  for(let guard=0; guard<500; guard++){
    const r=await build(_supa.from(table).select('*')).range(from, from+999);
""",
r"""  // MF_SPEED_V1: the first page also returns the total. A table that fits is one
  // request (it was always two), and further pages are fetched side by side.
  // The page size is whatever the server really gave. If the total is missing
  // or the pages fall short of it, the page-by-page loop below still finishes.
  let from=0, all=[], total=null;
  const r0=await build(_supa.from(table).select('*',{count:'exact'})).range(0, 999);
  if(r0.error) return {data:null, error:r0.error};
  all=r0.data||[]; from=all.length;
  if(typeof r0.count==='number') total=r0.count;
  if(total!=null && from && from<total){
    const step=from, more=[];
    for(let o=step; o<total; o+=step) more.push(build(_supa.from(table).select('*')).range(o, o+step-1));
    const pages=await Promise.all(more);
    for(const p of pages){ if(p.error) return {data:null, error:p.error}; all=all.concat(p.data||[]); }
    from=all.length;
  }
  for(let guard=0; guard<500 && !(total!=null && from>=total) && from; guard++){
    const r=await build(_supa.from(table).select('*')).range(from, from+999);
"""),

# ── C4 ────────────────────────────────────────────────────────────────────
("times are compared as times",
r"""function _mergeById(local, remote, tsField, table){
  const out={}, localOnly=[];
""",
r"""// MF_SPEED_V1: the same moment is "…816Z" on the phone and "…816+00:00" from the
// server; as text the phone's copy always won. Text only if one is not a time.
function _tsCmp(a,b){
  const x=Date.parse(a), y=Date.parse(b);
  if(!isNaN(x)&&!isNaN(y)) return x-y;
  return a<b?-1:(a>b?1:0);
}
// A row the server already has is not sent again for the same edit within five
// minutes. If the first send failed it is in the outbox. Without this, a server
// that cannot store the time would make every sync cause the next one.
var _mfPushed={};
function _pushedLately(table,id,ts){
  const k=table+'|'+id, p=_mfPushed[k];
  if(p&&p.ts===ts&&Date.now()-p.at<300000) return true;
  _mfPushed[k]={ts:ts,at:Date.now()};
  return false;
}
function _mergeById(local, remote, tsField, table){
  const out={}, localOnly=[];
"""),
("_mergeById: compare as times",
"      else out[k]= (b>=a) ? {row:r,fromLocal:false} : {row:cur.row,fromLocal:true};\n",
"      else out[k]= (_tsCmp(b,a)>=0) ? {row:r,fromLocal:false} : {row:cur.row,fromLocal:true};\n"
"      if(out[k].fromLocal&&table&&_pushedLately(table,k,a)) out[k].fromLocal=false;   // MF_SPEED_V1: keep ours, already sent\n"),
("sbLoadCustProfiles: compare as times",
"        if (loc && loc.updatedAt && String(loc.updatedAt) > String(srv.updatedAt)) {\n",
"        if (loc && loc.updatedAt && _tsCmp(String(loc.updatedAt), String(srv.updatedAt)) > 0) {   // MF_SPEED_V1\n"),

# ── S1 + S2 ───────────────────────────────────────────────────────────────
("loadAllFromSupabase: may be given the tables to read",
r"""async function loadAllFromSupabase(silent) {
  if (!_currentUser) return;
""",
r"""// MF_SPEED_V1: `only` ({table:true}) reads just those tables. Without it, all.
var _lastFullSync=0, _syncLoading=0;
async function loadAllFromSupabase(silent, only) {
  if (!_currentUser) return;
  const want = t => !only || !!only[t];
  const _no = {data:null, skip:true};      // not asked for: not an error, not an empty table
"""),
("loadAllFromSupabase: read together",
r"""    const recRes   = await _sbSelectAll('shift_records',  _byDate);
    const stockRes = await _sbSelectAll('stock_items',    q => q.eq('user_id', uid).order('id'));
    const ledRes   = await _sbSelectAll('ledger_entries', _byDate);
    const oilRes   = await _sbSelectAll('oil_invoices',   _byDate);
    const flRes    = await _sbSelectAll('fuel_loads',     _byDate);
    const setRes   = await _supa.from('app_settings').select('*').eq('user_id', uid).maybeSingle();
    let dipRes = {data:null};
    try{ dipRes = await _sbSelectAll('dip_readings', _byDate); }
    catch(e){ console.warn('Dip readings table not present yet'); }
""",
r"""    const _read = (t, b) => want(t) ? _sbSelectAll(t, b) : _no;
    // These merge into their own lists and depend on nothing below.
    const _others = Promise.all([
      want('customer_profiles') ? sbLoadCustProfiles() : null,
      want('pack_register')     ? sbLoadPackReg()      : null,
      (want('staff')||want('staff_attendance')||want('staff_payments')) ? sbLoadStaffAll(only) : null,
      want('owner_drawings')    ? sbLoadDrawings()     : null,
      want('notes')             ? sbLoadNotes()        : null
    ].map(p => Promise.resolve(p).catch(e => { console.warn('Not loaded:', e); })));
    const _payP = Promise.resolve(_read('ledger_payments', _byDate)).catch(e => ({data:null, error:e}));
    const _dipP = Promise.resolve(_read('dip_readings', _byDate))
      .catch(e => { console.warn('Dip readings table not present yet'); return {data:null}; });
    const [recRes, stockRes, ledRes, oilRes, flRes, setRes, dipRes] = await Promise.all([
      _read('shift_records',  _byDate),
      _read('stock_items',    q => q.eq('user_id', uid).order('id')),
      _read('ledger_entries', _byDate),
      _read('oil_invoices',   _byDate),
      _read('fuel_loads',     _byDate),
      want('app_settings') ? _supa.from('app_settings').select('*').eq('user_id', uid).maybeSingle() : _no,
      _dipP
    ]);
"""),
("loadAllFromSupabase: payments",
"      payRes = await _sbSelectAll('ledger_payments', _byDate);\n",
"      payRes = await _payP;\n"),
("loadAllFromSupabase: empty-server warning only for a full read",
"    if(!_readErrs.length && !(recRes.data||[]).length",
"    if(!only && !_readErrs.length && !(recRes.data||[]).length"),
("loadAllFromSupabase: unread settings are not missing settings",
"    } else if (!setRes.error) {\n",
"    } else if (!setRes.error && !setRes.skip) {\n"),
("loadAllFromSupabase: the other tables",
r"""    try { await sbLoadCustProfiles(); } catch(e){ console.warn('Customer profiles not loaded:',e); }
    try { await sbLoadPackReg(); } catch(e){ console.warn('Pack register not loaded:',e); }
    try { await sbLoadStaffAll(); } catch(e){ console.warn('Staff not loaded:',e); }
    try { await sbLoadDrawings(); } catch(e){ console.warn('Drawings not loaded:',e); }
    try { await sbLoadNotes(); } catch(e){ console.warn('Notes not loaded:',e); }
""",
r"""    await _others;                         // MF_SPEED_V1: started with the reads above
    if(_readErrs.length) _lastFullSync=0;  // the next poll reads everything again
    else if(!only) _lastFullSync=Date.now();
"""),
("loadAllFromSupabase: mark it running",
r"""  const uid = _currentUser.id;
  try {
    // Send anything parked""",
r"""  const uid = _currentUser.id;
  _syncLoading++;
  try {
    // Send anything parked"""),
("loadAllFromSupabase: mark it finished",
r"""    console.error('Sync error:', e);
    showToast('⚠ Sync error — check console');
  }
""",
r"""    console.error('Sync error:', e);
    showToast('⚠ Sync error — check console');
  } finally { _syncLoading--; }
"""),
("sbLoadStaffAll: three reads together",
r"""async function sbLoadStaffAll(){
  if(!_currentUser||!_supa)return;
  try{
    const sR=await _supa.from('staff').select('*').eq('user_id',_currentUser.id);
""",
r"""async function sbLoadStaffAll(only){   // MF_SPEED_V1: `only` as in loadAllFromSupabase
  if(!_currentUser||!_supa)return;
  try{
    const want=t=>!only||!!only[t], _no={data:null};
    const _payOk=!(typeof _staffPayOk==='function'&&!_staffPayOk());
    const [sR,aR,pR]=await Promise.all([
      want('staff')?_supa.from('staff').select('*').eq('user_id',_currentUser.id):_no,
      want('staff_attendance')?_sbSelectAll('staff_attendance',q=>q.eq('user_id',_currentUser.id)
        .order('date',{ascending:false}).order('staff_id',{ascending:true}).order('shift',{ascending:true})):_no,
      want('staff_payments')&&_payOk?_sbSelectAll('staff_payments',q=>q.eq('user_id',_currentUser.id)
        .order('date',{ascending:false}).order('id',{ascending:true})):_no]);
"""),
("sbLoadStaffAll: attendance already read",
r"""    const aR=await _sbSelectAll('staff_attendance',q=>q.eq('user_id',_currentUser.id)
      .order('date',{ascending:false}).order('staff_id',{ascending:true}).order('shift',{ascending:true}));
""", ""),
("sbLoadStaffAll: payments already read",
r"""    const pR=await _sbSelectAll('staff_payments',q=>q.eq('user_id',_currentUser.id)
      .order('date',{ascending:false}).order('id',{ascending:true}));
""", ""),

# ── S2 + C1 + C3 ──────────────────────────────────────────────────────────
("poll: a full read every 30 minutes even when live",
r"""    if(_realtimeLive && !_outboxDepth()) return;
""",
r"""    // MF_SPEED_V1: but not for ever — a live channel can still miss a message.
    if(_realtimeLive && !_outboxDepth() && Date.now()-_lastFullSync < 1800000) return;
"""),
("realtime: read what changed, and only call it live when it is",
r"""var _realtimeLive = false;
function startRealtimeSync(){
  if(!_supa || !_currentUser || _realtimeChannel) return;
  try {
    _realtimeChannel = _supa
      .channel('manifuels-changes')
      .on('postgres_changes', { event: '*', schema: 'public', table: 'shift_records' },    function(){ silentSync(); })
      .on('postgres_changes', { event: '*', schema: 'public', table: 'ledger_entries' },   function(){ silentSync(); })
      .on('postgres_changes', { event: '*', schema: 'public', table: 'fuel_loads' },       function(){ silentSync(); })
      .on('postgres_changes', { event: '*', schema: 'public', table: 'stock_items' },      function(){ silentSync(); })
      .on('postgres_changes', { event: '*', schema: 'public', table: 'oil_invoices' },     function(){ silentSync(); })
      .on('postgres_changes', { event: '*', schema: 'public', table: 'app_settings' },     function(){ silentSync(); })
      .on('postgres_changes', { event: '*', schema: 'public', table: 'owner_drawings' },   function(){ silentSync(); })
      .on('postgres_changes', { event: '*', schema: 'public', table: 'notes' },            function(){ silentSync(); })
      .subscribe(function(status){
        _realtimeLive = (status === 'SUBSCRIBED');
        if(!_realtimeLive){
          // Most often this means the tables are not in the supabase_realtime
          // publication — db/003_realtime.sql, or Database → Replication.
          console.warn('Realtime not delivering ('+status+') — polling every 5 min instead.');
        }
      });
  } catch(e){
    _realtimeLive = false;
    console.warn('Realtime not available:', e.message);
  }
}

function stopRealtimeSync(){
  _realtimeLive = false;
  if(_realtimeChannel && _supa){
    try { _supa.removeChannel(_realtimeChannel); } catch(e){}
    _realtimeChannel = null;
  }
}
""",
r"""var _realtimeLive = false;      // the `main` group below is being delivered
// MF_SPEED_V1 — one channel per group. The server refuses a WHOLE channel if any
// table in it is not published for realtime, so a table that may not be is kept
// away from the ones that matter. A group that is not live is simply re-read
// along with whatever did change, which is what every change used to do.
var MF_RT_GROUPS = {
  main:  ['shift_records','ledger_entries','fuel_loads','stock_items','oil_invoices','app_settings','owner_drawings'],
  more:  ['dip_readings','customer_profiles','pack_register','staff','staff_attendance','staff_payments'],
  pays:  ['ledger_payments'],   // published by db/014
  notes: ['notes']              // published by db/022
};
var _rtLive = {}, _rtChannels = [];
function _rtSetLive(g, on, why){
  const was=_rtLive[g];
  _rtLive[g]=on;
  if(g==='main')_realtimeLive=on;
  // Live again after a break: whatever changed in between was never announced.
  // Not when everything was read just now — opening the app from the background
  // does that itself, and it would be the same download twice.
  if(on && was===false && Date.now()-_lastFullSync>10000) MF_RT_GROUPS[g].forEach(_syncTable);
  if(!on && was!==false) console.warn('Realtime ('+g+') not delivering ('+why+')'+(g==='main'?' — polling every 5 min instead.':''));
}
function startRealtimeSync(){
  if(!_supa || !_currentUser || _realtimeChannel) return;
  try {
    Object.keys(MF_RT_GROUPS).forEach(function(g){
      let ch=_supa.channel('manifuels-changes'+(g==='main'?'':'-'+g));
      MF_RT_GROUPS[g].forEach(function(t){
        ch=ch.on('postgres_changes', { event:'*', schema:'public', table:t }, function(){ _rtSetLive(g,true); _syncTable(t); });
      });
      // Joining is not proof: the server confirms (or refuses) the tables in a
      // separate message a moment later. Until then the group counts as not live.
      ch=ch.on('system', {}, function(m){
        if(m && m.extension==='postgres_changes') _rtSetLive(g, m.status==='ok', m.message);
      }).subscribe(function(status){
        if(status!=='SUBSCRIBED') _rtSetLive(g, false, status);
      });
      _rtChannels.push(ch);
      if(g==='main')_realtimeChannel=ch;
    });
  } catch(e){
    _realtimeLive = false;
    console.warn('Realtime not available:', e.message);
  }
}

function stopRealtimeSync(){
  const chs=_rtChannels;
  _rtChannels=[]; _realtimeChannel=null;
  clearTimeout(_syncTimer); _syncTimer=null; _syncDirty={};
  chs.forEach(function(c){ try { _supa.removeChannel(c); } catch(e){} });
  _rtLive={}; _realtimeLive=false;
}

// Changes come in bursts (one saved shift writes several tables). They are
// collected for a moment and read together. One that arrives while a sync is
// running waits for the next round — it used to be dropped.
var _syncDirty={}, _syncTimer=null;
function _syncTable(t){
  _syncDirty[t]=true;
  if(!_syncTimer)_syncTimer=setTimeout(_syncDirtyNow, 400);
}
function _syncDirtyNow(){
  _syncTimer=null;
  if(!_currentUser||!Object.keys(_syncDirty).length)return;
  if(_syncInProgress||_syncLoading){ _syncTimer=setTimeout(_syncDirtyNow, 300); return; }
  const only=_syncDirty; _syncDirty={};
  Object.keys(MF_RT_GROUPS).forEach(function(g){
    if(!_rtLive[g]) MF_RT_GROUPS[g].forEach(function(t){ only[t]=true; });
  });
  silentSync(only);
}
"""),
("silentSync: may be given the tables to read",
r"""async function silentSync(){
""",
r"""async function silentSync(only){
"""),
("silentSync: pass them on",
"    await loadAllFromSupabase(true);\n",
"    await loadAllFromSupabase(true, only);\n"),
]


def main():
    if not os.path.exists(PATH):
        sys.exit(f"✗ {PATH} not found")
    src = open(PATH, encoding="utf-8").read()
    if SENTINEL in src:
        print("Nothing to do — patch already applied.")
        return
    out = src
    for name, old, new in HUNKS:
        n = out.count(old)
        if n != 1:
            sys.exit(f"✗ {name}: anchor found {n} times (expected 1) — file differs from the traced version. Nothing written.")
        out = out.replace(old, new, 1)
        print(f"  ✓ {name}")
    scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", out, flags=re.S | re.I)
    with tempfile.TemporaryDirectory() as td:
        for i, js in enumerate(scripts):
            p = os.path.join(td, f"s{i}.js")
            open(p, "w", encoding="utf-8").write(js)
            r = subprocess.run(["node", "--check", p], capture_output=True, text=True)
            if r.returncode != 0:
                sys.exit(f"✗ node --check failed on inline script #{i}:\n{r.stderr}\nNothing written.")
    print(f"  ✓ node --check passed on {len(scripts)} inline script(s)")
    shutil.copyfile(PATH, PATH + ".bak")
    open(PATH, "w", encoding="utf-8").write(out)
    print(f"✓ {len(HUNKS)} hunk(s) applied to {PATH} (backup: {PATH}.bak) — sentinel {SENTINEL}")


if __name__ == "__main__":
    main()
