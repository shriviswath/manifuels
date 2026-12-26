#!/usr/bin/env python3
"""
MF_UPKEEP_V1 — faults found in the December 2026 review.

  1 SIGN-OUT   Business records stayed on the phone after sign-out. Sign-out now
               sends what is waiting, confirms a full clean sync, then removes
               the records. If anything is unsent or on its way, or the server
               lacks a column, everything is KEPT and it says so. When the server
               ends a session, or a member is removed, records are cleared only
               if they still match a fingerprint taken at the last clean sync.
               Unsaved shift drafts are kept.
  2 UNDO       Selling 5 with 3 on the shelf stopped at 0, but undoing the
               shift put 5 back. The shift now stores what really came off the
               shelf, and undo returns exactly that. Older shifts undo as before.
  3 TEXT       Angle brackets are stripped from every row as it is read, so a
               name from the server cannot act as page markup.
  4 RE-SAVE    Replacing a saved shift undoes it and applies it again at once.
               The second stock (and bill) write was skipped as "unchanged".
               Rows are marked when sent, and writes to one table go in order.
  5 WEAK LINE  If the first of two writes failed and the second got through, the
               older copy waited in the outbox and overwrote the newer one later.
               A write that succeeds now removes older waiting copies of its row.
  6 REFUSED    A save the server refused because the session had just ended was
               dropped. It now waits in the outbox for the next sign-in. A failed
               shift save also no longer leaves out the items sold.

Needs patch_speed.py (MF_SPEED_V1) first. No database change.
Usage:  python3 patch_upkeep_fixes.py [path/to/index.html]   (idempotent)
"""
import os, re, shutil, subprocess, sys, tempfile

PATH = sys.argv[1] if len(sys.argv) > 1 else "index.html"
SENTINEL = "MF_UPKEEP_V1"

HUNKS = [
("top, near line 367",
r"""
// SHA-256 password hashing (matches the hash format in users table)
""",
r"""
// ── MF_UPKEEP_V1 ─────────────────────────────────────────────────────────
// Every table read passes here. A name saved by another phone must never be
// able to act as page markup on this one, whichever page draws it.
async function _mfFetch(url,opt){
  var m=String((opt&&opt.method)||'GET').toUpperCase(), u=String(url&&url.url||url);
  if(m!=='GET'&&u.indexOf('/rest/v1/')>=0)return _mfWrite(u,url,opt);
  var r=await fetch(url,opt);
  if(m!=='GET'||u.indexOf('/rest/v1/')<0||!r.ok||r.status===204)return r;
  var t=await r.text();
  try{ t=JSON.stringify(JSON.parse(t,function(k,v){ return typeof v==='string'?v.replace(/[<>]/g,''):v; })); }catch(e){}
  var h=new Headers(r.headers); h.delete('content-length'); h.delete('content-encoding');
  return new Response(t,{status:r.status,statusText:r.statusText,headers:h});
}
// Every write passes here. Writes to one table leave in the order they were
// made. One that hangs is given up after 30 s, so it does not hold up the rest:
// the caller parks it in the outbox.
var _mfTail={}, _mfInflight=0;
function _mfWrite(u,url,opt){
  var table=u.split('/rest/v1/')[1].split('?')[0];
  if(table.indexOf('rpc/')===0||table==='activity_log')return fetch(url,opt);
  _mfInflight++;
  var p=(_mfTail[table]||Promise.resolve()).then(async function(){
    var at=Date.now(), ctl=new AbortController(), tm=setTimeout(function(){ ctl.abort(); },30000);
    try{
      var r=await fetch(url,Object.assign({},opt,{signal:ctl.signal}));
      if(r.ok&&/[?&]on_conflict=/.test(u))_mfDropParked(table,opt.body,at);
      return r;
    }finally{ clearTimeout(tm); _mfInflight--; }
  });
  _mfTail[table]=p.catch(function(){});
  return p;
}
// A newer copy of a row is on the server: an older one still waiting in the
// outbox would overwrite it later. That put an undone stock figure back.
function _mfDropParked(table,body,before){
  try{
    var q=_outboxRead(); if(!q.some(function(j){ return j.table===table; }))return;
    var rows=JSON.parse(body), done={};
    (Array.isArray(rows)?rows:[rows]).forEach(function(r){
      var k=_outboxRowKey({op:'upsert',table:table,rows:[r]}); if(k)done[k]=1; });
    var out=[], hit=false;
    q.forEach(function(j){
      if(j.table!==table||j.op!=='upsert'||!Array.isArray(j.rows)||Date.parse(j.ts)>before){ out.push(j); return; }
      var left=j.rows.filter(function(r){ return !done[_outboxRowKey({op:'upsert',table:table,rows:[r]})]; });
      if(left.length===j.rows.length){ out.push(j); return; }
      hit=true; if(left.length)out.push(Object.assign({},j,{rows:left}));
    });
    if(hit)_outboxWrite(out);
  }catch(e){ console.warn('Outbox tidy:',e&&e.message); }
}
// Sign-out clears the business records — but only once the server is known to
// have all of them. _mfPullBad: some table could not be read, or the server
// lacks a column, so part of the data may exist only on this phone.
// mf_clean_sig is a fingerprint of the records at the last full clean sync. Any
// later change on this phone, however it was made, no longer matches it.
var _mfPullBad=false, _mfBootClean=false, _mfBootAt=Date.now();
var MF_BIZ_KEYS=['fuelRecords','fuelStock','fuelLedger','fuelLedgerPayments','oilReg','fuelLoads','dipReadings','packReg',
  'staffList','staffAttendance','staffPayments','ownerDrawings','mfNotes','custProfiles'];
function _mfDataSig(){
  return MF_BIZ_KEYS.map(function(k){
    var s=localStorage.getItem(k)||'', h=5381;
    for(var i=0;i<s.length;i++)h=((h<<5)+h+s.charCodeAt(i))|0;
    return s.length.toString(36)+'.'+(h>>>0).toString(36);
  }).join('|');
}
// Nothing waiting to be sent and nothing on its way.
function _mfIdle(){ return !_mfInflight&&!_outboxDepth()&&!Object.keys(_stockPushTimers).length&&!_settingsUnsent(); }
// Anything entered since the app opened (used when the server refuses this person).
function _mfNewSinceBoot(){
  return MF_BIZ_KEYS.some(function(k){
    var a; try{ a=JSON.parse(localStorage.getItem(k)||'[]'); }catch(e){ return true; }
    return (Array.isArray(a)?a:Object.values(a||{})).some(function(r){
      return r&&['savedAt','updatedAt','createdAt'].some(function(f){ return Date.parse(r[f])>_mfBootAt; }); });
  });
}
var MF_NEED_COLS={stock_items:['adjustments'],oil_invoices:['payments'],fuel_loads:['payments','receipt'],
  staff:['left_date','meta'],staff_payments:['for_month','mode','ref'],customer_profiles:['billing']};
function _mfNeed(table,row){
  if(row&&(MF_NEED_COLS[table]||[]).some(function(c){ return !(c in row); }))_mfPullBad=true;
}
function _mfSyncedOk(){ var g=localStorage.getItem('mf_clean_sig'); return !!g&&_mfIdle()&&g===_mfDataSig(); }
async function _mfFinalSync(){
  if(!_supa||!_currentUser||navigator.onLine===false)return false;
  var stop=Date.now()+25000, wait=function(ms){ return new Promise(function(r){ setTimeout(r,ms); }); };
  await wait(900);                                   // a stock edit waits 0.8 s before it is sent
  while((_syncInProgress||_syncLoading)&&Date.now()<stop)await wait(200);
  if(_syncInProgress||_syncLoading)return false;
  _syncInProgress=true;
  try{
    await Promise.race([_writesDone(),wait(15000)]);
    if(_settingsUnsent())await sbSaveSettings();
    var ok=await Promise.race([loadAllFromSupabase(true),wait(Math.max(0,stop-Date.now())).then(function(){ return false; })]);
    return ok===true&&_mfIdle();
  }catch(e){ return false; }
  finally{ _syncInProgress=false; }
}
function _mfClearDevice(note){
  MF_BIZ_KEYS.concat('activityLogLocal')
    .forEach(function(k){ localStorage.setItem(k,'[]'); });   // '[]', not removed: a missing fuelStock loads the sample list
  localStorage.setItem('custProfiles','{}');
  ['mf_led_sig','mf_stk_sig','mf_profile','mf_clean_sig'].forEach(function(k){ localStorage.removeItem(k); });
  try{ sessionStorage.setItem('mf_login_note',note||''); }catch(e){}
  location.reload();                                 // drops the copy in memory and on the hidden pages
}

// SHA-256 password hashing (matches the hash format in users table)
"""),
("showApp, near line 391",
r"""    if(!_supa)_supa=supabase.createClient(SUPABASE_URL,SUPABASE_ANON_KEY);
""",
r"""    if(!_supa)_supa=supabase.createClient(SUPABASE_URL,SUPABASE_ANON_KEY,{global:{fetch:_mfFetch}});
"""),
("_mfClient, near line 428",
r"""    _supa=supabase.createClient(SUPABASE_URL,SUPABASE_ANON_KEY);
""",
r"""    _supa=supabase.createClient(SUPABASE_URL,SUPABASE_ANON_KEY,{global:{fetch:_mfFetch}});
"""),
("mfAuthBoot, near line 507",
r"""        _mfLoginMsg('You have been signed out — please sign in again.');
""",
r"""        _mfLoginMsg('You have been signed out — please sign in again.');
        setTimeout(function(){   // MF_UPKEEP_V1: a write still in flight gets time to land in the outbox,
          // and anything the server does not have keeps the records here
          if(!_currentUser&&_mfSyncedOk())_mfClearDevice('You have been signed out — please sign in again.');
        },6000);
"""),
("mfAuthBoot, near line 517",
r"""    showLoginScreen(); return;
""",
r"""    // MF_UPKEEP_V1: the server ended this phone's session while the app was closed
    if(!uid&&localStorage.getItem('mf_profile')&&navigator.onLine!==false&&_mfSyncedOk()){
      _mfClearDevice('You have been signed out — please sign in again.'); return; }
    showLoginScreen();
    try{ var note=sessionStorage.getItem('mf_login_note'); sessionStorage.removeItem('mf_login_note'); if(note)_mfLoginMsg(note,true); }catch(e){}
    return;
"""),
("mfAuthBoot, near line 525",
r"""      if(p.none){ signOut(); _mfLoginMsg('This account is no longer a member of the station.'); return; }
""",
r"""      if(p.none){ signOut({removed:true}); _mfLoginMsg('This account is no longer a member of the station.'); return; }
"""),
("signOut, near line 581",
r"""function signOut(){
""",
r"""function signOut(opt){
  var removed=!!(opt&&opt.removed);
  if(window._mfLeaving)return; window._mfLeaving=true;
"""),
("signOut, near line 585",
r"""  window._mfSignOutP=(async function(){
""",
r"""  window._mfSignOutP=(async function(){
    // MF_UPKEEP_V1: send what is left and check the server has everything
    // before the records leave this phone. A removed person can no longer
    // sync: clear only if the server had everything when the app opened and
    // nothing has been entered since.
    var clear=removed?(_mfBootClean&&!_mfNewSinceBoot()):await _mfFinalSync();
    _currentUser=null;_isOwner=false;
"""),
("signOut, near line 587",
r"""    await _mfSignOutQuiet();
""",
r"""    await _mfSignOutQuiet();
    window._mfLeaving=false;
    try{ localStorage.removeItem('mf_profile'); sessionStorage.removeItem('mf_user'); }catch(e){}
    if(clear){
      if(removed)localStorage.removeItem('mf_outbox');   // only refused re-uploads can be in it
      _mfClearDevice(removed?'This account is no longer a member of the station.':'Signed out. The business records were removed from this device.');
    } else if(!removed)_mfLoginMsg('Signed out. Some records may not have reached the server, so they are kept on this device. Sign in again with internet to send them.');
"""),
("signOut, near line 589",
r"""  try{ localStorage.removeItem('mf_profile'); sessionStorage.removeItem('mf_user'); }catch(e){}
  _currentUser=null;_isOwner=false;
""",
r""""""),
("signOut, near line 592",
r"""  showLoginScreen();
}
""",
r"""  showLoginScreen();
  if(!removed)_mfLoginMsg('Signing out — sending what is left…',true);
}
"""),
("mfMemberRemove, near line 765",
r"""  showLoginScreen();
  mfAuthBoot();
""",
r"""  showLoginScreen();
  _mfBootClean=_mfSyncedOk();
  mfAuthBoot();
"""),
("renderStockSales, near line 6460",
r"""    tr.innerHTML='<td>'+item.name+autoTag+'<br><span style="font-size:10px;color:var(--muted)">'+item.cat+'</span></td>'
      +'<td><span class="spill '+sc+'">'+item.qty+' '+item.unit+'</span></td>'
""",
r"""    tr.innerHTML='<td>'+_esc(item.name)+autoTag+'<br><span style="font-size:10px;color:var(--muted)">'+_esc(item.cat)+'</span></td>'
      +'<td><span class="spill '+sc+'">'+item.qty+' '+_esc(item.unit)+'</span></td>'
"""),
("_pushStockItem, near line 6563",
r"""    _upsertStockRows([_stockRow(item)]).catch(console.error);
""",
r"""    const _row=[_stockRow(item)]; _inOrder('stock',()=>_upsertStockRows(_row)).catch(console.error);
"""),
("_doSaveShift, near line 6987",
r"""  const _stockSold=[];
""",
r"""  const _stockSold=[]; let _psTaken=null;
"""),
("_doSaveShift, near line 7002",
r"""      if(item)item.qty=Math.round(Math.max(0,item.qty-qty)*1000)/1000;
""",
r"""      if(item){   // MF_UPKEEP_V1: remember what really came off, for the undo
        const was=item.qty; item.qty=Math.round(Math.max(0,was-qty)*1000)/1000;
        const line=_stockSold.find(x=>String(x.id)===String(item.id));
        if(line)line.taken=Math.round((was-item.qty)*1000)/1000;
      }
"""),
("_doSaveShift, near line 7006",
r"""  // ── Auto-deduct 40ml Pack Oil from stock ──
""",
r"""  // ── Auto-deduct 40ml Pack Oil from stock ──
  _psTaken=0;
"""),
("_doSaveShift, near line 7015",
r"""      pouch40.qty = Math.round(Math.max(0, pouch40.qty - c.ps) * 1000) / 1000;
""",
r"""      const was=pouch40.qty;
      pouch40.qty = Math.round(Math.max(0, was - c.ps) * 1000) / 1000;
      _psTaken=Math.round((was-pouch40.qty)*1000)/1000;
"""),
("_doSaveShift, near line 7031",
r"""    if(_src)_src.qty=Math.max(0,Math.round(_src.qty)-Math.round(o.qty||0));
""",
r"""    if(_src){ const was=Math.round(_src.qty); _src.qty=Math.max(0,was-Math.round(o.qty||0)); o.taken=was-_src.qty; }
"""),
("_doSaveShift, near line 7132",
r"""            ps:c.ps||0, os:c.os||0, handover:_r2(c.handover||0), looseOpened:c.looseOpened||[],
""",
r"""            ps:c.ps||0, ps_taken:_psTaken, os:c.os||0, handover:_r2(c.handover||0), looseOpened:c.looseOpened||[],
"""),
("_applyShiftUndo, near line 7349",
r"""    if(item)item.qty=Math.round((item.qty+(parseFloat(it.qty)||0))*1000)/1000;
""",
r"""    if(item)item.qty=Math.round((item.qty+(parseFloat(it.taken!=null?it.taken:it.qty)||0))*1000)/1000;
"""),
("_applyShiftUndo, near line 7355",
r"""    if(pouch40)pouch40.qty=Math.round((pouch40.qty+rec.ps)*1000)/1000;
""",
r"""    const back=(rec.meters&&rec.meters.ps_taken!=null)?+rec.meters.ps_taken:rec.ps;
    if(pouch40)pouch40.qty=Math.round((pouch40.qty+back)*1000)/1000;
"""),
("_applyShiftUndo, near line 7361",
r"""      if(src)src.qty=Math.max(0,Math.round(src.qty)+Math.round(o.qty||0));
""",
r"""      if(src)src.qty=Math.max(0,Math.round(src.qty)+Math.round((o.taken!=null?o.taken:o.qty)||0));
"""),
("sbSaveDrawing, near line 16355",
r"""      delete base.updated_at;
      await _sbUpsert('owner_drawings', base);
""",
r"""      const _m=String(e2&&e2.message||e2);   // MF_UPKEEP_V1: the owner's name is dropped only if there is no column for it
      if(_isMissingCol(_m)||/owner|updated_at/.test(_m)&&!/row-level|permission/i.test(_m)){ delete base.updated_at; await _sbUpsert('owner_drawings', base); }
      else await _sbUpsert('owner_drawings', Object.assign({owner:d.owner||''},base));
"""),
("sbLoadStaffAll, near line 16371",
r"""    if(sR.error){console.warn('staff read rejected:',sR.error.message);return;}
""",
r"""    _mfNeed('staff',sR.data&&sR.data[0]);
    if(sR.error){_mfPullBad=true;console.warn('staff read rejected:',sR.error.message);return;}
"""),
("sbLoadStaffAll, near line 16393",
r"""    if(aR.error){console.warn('staff_attendance read rejected:',aR.error.message);}
""",
r"""    if(aR.error){_mfPullBad=true;console.warn('staff_attendance read rejected:',aR.error.message);}
"""),
("sbLoadStaffAll, near line 16404",
r"""    if(pR.error){console.warn('staff_payments read rejected:',pR.error.message);}
""",
r"""    if(pR.error){_mfPullBad=true;console.warn('staff_payments read rejected:',pR.error.message);}
"""),
("sbLoadStaffAll, near line 16420",
r"""  }catch(e){console.warn('Staff sync failed (tables may not exist yet):',e.message);}
""",
r"""  }catch(e){_mfPullBad=true;console.warn('Staff sync failed (tables may not exist yet):',e.message);}
"""),
("sbLoadDrawings, near line 16428",
r"""    if(r.error){console.warn('owner_drawings read rejected:',r.error.message);return;}
""",
r"""    if(r.error){_mfPullBad=true;console.warn('owner_drawings read rejected:',r.error.message);return;}
"""),
("sbLoadDrawings, near line 16440",
r"""  }catch(e){console.warn('Drawings sync failed (table may not exist yet):',e.message);}
""",
r"""  }catch(e){_mfPullBad=true;console.warn('Drawings sync failed (table may not exist yet):',e.message);}
"""),
("sbLoadNotes, near line 16586",
r"""  if(r.error){console.warn('notes read rejected:',r.error.message);return;}
""",
r"""  if(r.error){_mfPullBad=true;console.warn('notes read rejected:',r.error.message);return;}
"""),
("_outboxFlushRun, near line 17396",
r"""  for(const job of q){
""",
r"""  for(const job of q){
    // MF_UPKEEP_V1: let a write already on its way finish; if it carried a newer
    // copy of this row, the job is gone from the outbox and must not be sent.
    if(_mfTail[job.table])await _mfTail[job.table];
    if(!_outboxRead().some(function(j){return String(j.qid)===String(job.qid);}))continue;
"""),
("_outboxFlushRun, near line 17439",
r"""  const _late=_outboxRead().filter(function(j){return !_taken.has(String(j.qid));});
  _outboxWrite(_late.length?_outboxCompact(kept.concat(_late)):kept);
""",
r"""  const _now=_outboxRead();
  const _left=kept.filter(function(k){return _now.some(function(j){return String(j.qid)===String(k.qid);});});   // MF_UPKEEP_V1: replaced meanwhile
  const _late=_now.filter(function(j){return !_taken.has(String(j.qid));});
  _outboxWrite(_late.length?_outboxCompact(_left.concat(_late)):_left);
"""),
("_sbUpsert, near line 17457",
r"""async function _sbUpsert(table, rows){
  if(!_currentUser) return;
""",
r"""// MF_UPKEEP_V1: writes to one table leave in the order they were made.
var _writeQ={}, _stkPending=0;
function _inOrder(key, fn){
  var p=(_writeQ[key]||Promise.resolve()).then(fn);
  _writeQ[key]=p.catch(function(){});
  return p;
}
function _writesDone(){ return Promise.all(Object.keys(_writeQ).map(function(k){ return _writeQ[k]; })); }
function _sbUpsert(table, rows){
  // The session can end while a save is on its way. The row is kept for the next sign-in.
  if(!_currentUser){ const a=Array.isArray(rows)?rows:[rows]; if(a.length)_outboxQueue(table,'upsert',a,null,'signed out'); return Promise.resolve(); }
  return _inOrder(table, function(){ return _sbUpsertNow(table, rows); });
}
async function _sbUpsertNow(table, rows){
"""),
("_mergeById, near line 17543",
r"""      if(out[k].fromLocal&&table&&_pushedLately(table,k,a)) out[k].fromLocal=false;   // MF_SPEED_V1: keep ours, already sent
""",
r"""      if(out[k].fromLocal&&table&&_pushedLately(table,k,a)){ out[k].fromLocal=false; _mfPullBad=true; }   // MF_SPEED_V1: keep ours, already sent. MF_UPKEEP_V1: but the server has not shown it back
"""),
("sbSaveRecord, near line 17685",
r"""    try { await _sbUpsert('shift_records', base); }
""",
r"""    // MF_UPKEEP_V1: only a missing column is a reason to leave the sold items out.
    // A weak signal or an ended session is not: they would be lost for good.
    const _m = String(e && e.message || e), _noCol = _isMissingCol(_m) || /stock_sold/.test(_m);
    try { await _sbUpsert('shift_records', _noCol ? base : full); }
"""),
("sbSaveAllStock, near line 17699",
r"""  await _upsertStockRows(rows);
""",
r"""  // MF_UPKEEP_V1: mark at the moment of sending, or an undo + re-save made while
  // this is on its way looks unchanged. Saved to the phone only once all arrive.
"""),
("sbSaveAllStock, near line 17701",
r"""  _stkSigSave();
""",
r"""  _stkPending++;
  try { await _inOrder('stock', () => _upsertStockRows(rows)); }
  finally { if (!--_stkPending) _stkSigSave(); }
"""),
("_sbSelectAll, near line 17737",
r"""  }
  // Soft-deleted rows. Every caller maps rows to camelCase WITHOUT deleted_at
""",
r"""  }
  _mfNeed(table, all[0]);   // MF_UPKEEP_V1
  // Soft-deleted rows. Every caller maps rows to camelCase WITHOUT deleted_at
"""),
("_ledMarkSynced, near line 17788",
r"""function _ledMarkSynced(rows){
""",
r"""var _ledPending=0;
function _ledMarkSynced(rows, noSave){
"""),
("_ledMarkSynced, near line 17790",
r"""  (rows||[]).forEach(function(e){ if(e&&e.id!=null) m[String(_intId(e.id))]=_ledRowSig(e); });
  _ledSigSave();
""",
r"""  (rows||[]).forEach(function(e){ if(e&&e.id!=null) m[String(_intId(e.id))]=_ledRowSig(e); });
  if(!noSave)_ledSigSave();
"""),
("sbSaveLedgerEntry, near line 17803",
r"""    await _sbUpsert('ledger_entries', {
""",
r"""    _ledMarkSynced([entry], true); _ledPending++;   // MF_UPKEEP_V1
    try { await _sbUpsert('ledger_entries', {
"""),
("sbSaveLedgerEntry, near line 17810",
r"""      created_by: _currentUser.username, updated_by: _currentUser.username
    });
""",
r"""      created_by: _currentUser.username, updated_by: _currentUser.username
    }); }
"""),
("sbSaveLedgerEntry, near line 17813",
r"""    _ledMarkSynced([entry]);
""",
r"""    finally { if (!--_ledPending) _ledSigSave(); }
"""),
("sbSaveAllLedger, near line 17870",
r"""  if (rows.length) await _sbUpsert('ledger_entries', rows);
  _ledMarkSynced(_dirty);
""",
r"""  _ledMarkSynced(_dirty, true);   // MF_UPKEEP_V1: when sent, not when answered
  _ledPending++;
  try { await _sbUpsert('ledger_entries', rows); }
  finally { if (!--_ledPending) _ledSigSave(); }
"""),
("sbLoadCustProfiles, near line 18022",
r"""    if (r.error) { console.warn('customer_profiles read rejected:', r.error.message); return; }
""",
r"""    _mfNeed('customer_profiles', r.data && r.data[0]);
    if (r.error) { _mfPullBad=true; console.warn('customer_profiles read rejected:', r.error.message); return; }
"""),
("sbLoadCustProfiles, near line 18052",
r"""  } catch(e){ console.error('Load customer profiles failed:', e.message); }
""",
r"""  } catch(e){ _mfPullBad=true; console.error('Load customer profiles failed:', e.message); }
"""),
("sbLoadPackReg, near line 18080",
r"""    if (r.error) { console.warn('pack_register read rejected:', r.error.message); return; }
""",
r"""    if (r.error) { _mfPullBad=true; console.warn('pack_register read rejected:', r.error.message); return; }
    if (r.data && !r.data.length && packReg.length) _mfPullBad=true;   // MF_UPKEEP_V1: held only here
"""),
("sbLoadPackReg, near line 18089",
r"""  } catch(e){ console.error('Load pack register failed:', e.message); }
""",
r"""  } catch(e){ _mfPullBad=true; console.error('Load pack register failed:', e.message); }
"""),
("loadAllFromSupabase, near line 18146",
r"""  if (!_supa) _supa = supabase.createClient(SUPABASE_URL, SUPABASE_ANON_KEY);
""",
r"""  if (!_supa) _supa = supabase.createClient(SUPABASE_URL, SUPABASE_ANON_KEY, {global:{fetch:_mfFetch}});
"""),
("loadAllFromSupabase, near line 18150",
r"""  _syncLoading++;
""",
r"""  _syncLoading++;
  // MF_UPKEEP_V1: two syncs can overlap; one must not clear the other's warning.
  if(_syncLoading===1)_mfPullBad=false;
  const _wasSynced=!!only&&_mfSyncedOk();
"""),
("loadAllFromSupabase, near line 18170",
r"""    ].map(p => Promise.resolve(p).catch(e => { console.warn('Not loaded:', e); })));
""",
r"""    ].map(p => Promise.resolve(p).catch(e => { _mfPullBad=true; console.warn('Not loaded:', e); })));
"""),
("loadAllFromSupabase, near line 18206",
r"""     .map(function(p){ return p[0]+': '+(p[1].error.message||'read rejected'); });
""",
r"""     .map(function(p){ return p[0]+': '+(p[1].error.message||'read rejected'); });
    if(_readErrs.length||!MF_PAYTBL_OK||(!dipRes.data&&!dipRes.skip))_mfPullBad=true;
"""),
("loadAllFromSupabase, near line 18257",
r"""        stock.forEach(function(s){ if(!_lo.has(String(s.id)))_stkSig[String(s.id)]=_stkRowSig(s); }); _stkSigSave(); }
""",
r"""        stock.forEach(function(s){ if(!_lo.has(String(s.id)))_stkSig[String(s.id)]=_stkRowSig(s); });
        if(!_stkPending)_lo.forEach(function(id){ delete _stkSig[id]; });   // MF_UPKEEP_V1: the server's copy is older, whatever was marked
        _stkSigSave(); }
"""),
("loadAllFromSupabase, near line 18345",
r"""      mrgD.localOnly.forEach(function(d){ sbSaveDip(d).catch(function(){}); });
""",
r"""      for(const d of mrgD.localOnly){ try{ await sbSaveDip(d); }catch(e){ _mfPullBad=true; } }
"""),
("loadAllFromSupabase, near line 18374",
r"""    _lastSyncTime = Date.now();
    updateSyncLabel();

  } catch(e) {
""",
r"""    _lastSyncTime = Date.now();
    updateSyncLabel();
    // MF_UPKEEP_V1: remember what this phone held when the server had all of it.
    // A sync of some tables proves nothing about the rest, so it only carries
    // the mark forward. The short wait lets a save made just now be counted.
    await new Promise(function(r){ setTimeout(r,50); });
    if(_mfPullBad||MF_BILLING_COL===false||!_currentUser||!_mfIdle())localStorage.removeItem('mf_clean_sig');
    else if(!only||_wasSynced){ localStorage.setItem('mf_clean_sig',_mfDataSig()); return !only; }

  } catch(e) {
"""),
("renderLiveStock, near line 18569",
r"""        '<div style="background:var(--s3);border-radius:4px;padding:8px"><div style="font-size:9px;color:var(--muted);margin-bottom:3px">SUPPLIER</div><div style="font-weight:700;color:var(--text)">'+lastLoad.supplier+'</div></div>'+
""",
r"""        '<div style="background:var(--s3);border-radius:4px;padding:8px"><div style="font-size:9px;color:var(--muted);margin-bottom:3px">SUPPLIER</div><div style="font-weight:700;color:var(--text)">'+_esc(lastLoad.supplier)+'</div></div>'+
"""),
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
