#!/usr/bin/env python3
"""
MF_PUMPNOTES_V1 — fuel given without cash, noted at the pump.

  - PUMP NOTE (dashboard, menu, shift form): who took fuel, which fuel, how much,
    who filled it. Two kinds: on credit, and paid to an owner's own UPI.
  - The shift form counts the notes of its shift. Saving the shift makes the
    customers' bills from the credit notes.
  - Noting is for the staff and manager logins. An owner's login has no note
    button; it shows an alert when there is a payment to confirm.
  - Money paid to an owner counts only after an owner confirms it.
  - A note that comes in after its shift was saved is shown, and is added to
    that shift with one tap.

Needs patch_bug_fixes.py, and db/023_pump_notes.sql run once in Supabase. Until
the script is run the app works as before and the notes stay switched off.
Usage:  python3 patch_pump_notes.py [path/to/index.html]   (idempotent)
"""
import os, re, shutil, subprocess, sys, tempfile

PATH = sys.argv[1] if len(sys.argv) > 1 else "index.html"
SENTINEL = "MF_PUMPNOTES_V1"

HUNKS = [
    ('device data list',
     r"""'staffList','staffAttendance','staffPayments','ownerDrawings','mfNotes','custProfiles'];""",
     r"""'staffList','staffAttendance','staffPayments','ownerDrawings','mfNotes','custProfiles','pumpNotes'];"""),
    ('forget the switch on sign-out',
     r"""['mf_led_sig','mf_stk_sig','mf_profile','mf_clean_sig']""",
     r"""['mf_led_sig','mf_stk_sig','mf_profile','mf_clean_sig','mf_pump_ok']"""),
    ('menu',
     r"""    <button class="nav-tab" onclick="showPage('entry');closeMenu()"><span class="tab-icon">📋</span>Shift Entry</button>
""",
     r"""    <button class="nav-tab pn-only" style="display:none" onclick="showPage('pump');closeMenu()"><span class="tab-icon">💳</span>Pump Notes</button><!-- MF_PUMPNOTES_V1 -->
    <button class="nav-tab" onclick="showPage('entry');closeMenu()"><span class="tab-icon">📋</span>Shift Entry</button>
"""),
    ('dashboard button',
     r"""          <button class="dash-quick-btn primary" onclick="showPage('entry')">➕ NEW SHIFT</button>
""",
     r"""          <button class="dash-quick-btn primary" onclick="showPage('entry')">➕ NEW SHIFT</button>
          <button class="dash-quick-btn primary pn-only" style="display:none" onclick="pnOpen()">💳 PUMP NOTE</button><!-- MF_PUMPNOTES_V1 -->
"""),
    ('notes in the shift form',
     r"""      <div class="sec"><span class="dot dd"></span>CREDIT CUSTOMERS</div>
""",
     r"""      <div class="sec"><span class="dot dd"></span>CREDIT CUSTOMERS</div>
      <div class="card" id="pn_form" style="display:none"></div><!-- MF_PUMPNOTES_V1 -->
"""),
    ('tally row',
     r"""      <div class="trow"><span class="tlbl">Credit Customers</span><span class="tval" style="color:var(--diesel)" id="t_credit">₹0</span></div>
""",
     r"""      <div class="trow"><span class="tlbl">Paid to Owner's UPI</span><span class="tval" id="t_ownerupi">₹0</span></div><!-- MF_PUMPNOTES_V1 -->
      <div class="trow"><span class="tlbl">Credit Customers</span><span class="tval" style="color:var(--diesel)" id="t_credit">₹0</span></div>
"""),
    ('page',
     r"""<!-- ════ TALLY ════ -->
""",
     r"""<!-- ════ PUMP NOTES — MF_PUMPNOTES_V1 ════ -->
<div class="page" id="page-pump" style="padding:16px"><div style="max-width:640px;margin:0 auto" id="pn_page"></div></div>

<!-- ════ TALLY ════ -->
"""),
    ('page name',
     r"""  entry:'📋 SHIFT ENTRY',""",
     r"""  pump:'💳 PUMP NOTES',   // MF_PUMPNOTES_V1
  entry:'📋 SHIFT ENTRY',"""),
    ('open the page',
     r"""  if(p==='tally')updateTally();
""",
     r"""  if(p==='tally')updateTally();
  if(p==='pump')renderPump();   // MF_PUMPNOTES_V1
"""),
    ('editing: noted credit is not a typed row',
     r"""  var credits=ledger.filter(function(e){return e.shiftId===r.id&&(e.amount||0)>0;})
""",
     r"""  var _noted={};   // MF_PUMPNOTES_V1
  _pnPump(r).forEach(function(x){ if(x.l!=null)_noted[String(x.l)]=1; });
  var credits=ledger.filter(function(e){return e.shiftId===r.id&&(e.amount||0)>0&&!_noted[String(e.id)];})
"""),
    ('editing: follow the ledger',
     r"""  _saveDraftNow();
  var d=_draftFromRecord(r);
""",
     r"""  _saveDraftNow();
  _pnFollowLedger(r);   // MF_PUMPNOTES_V1
  var d=_draftFromRecord(r);
"""),
    ('form totals: credit',
     r"""  document.getElementById('total_credit').textContent=fmt(credit);
""",
     r"""  const _pn=_pnTotals(_curSlotId()); _pnDrawForm(_pn);   // MF_PUMPNOTES_V1
  document.getElementById('total_credit').textContent=fmt(credit+_pn.credit);
"""),
    ('form totals: collected',
     r"""textContent=fmt(gpay+paytm+cash);""",
     r"""textContent=fmt(gpay+paytm+cash+_pn.upi);"""),
    ('confirm box',
     r"""<span class="sc-sum-lbl">Collections (GPay+Paytm+Cash)</span><span class="sc-sum-val">${fmt(c.gpay+c.paytm+c.cash)}</span></div>
""",
     r"""<span class="sc-sum-lbl">Collections (GPay+Paytm+Cash)</span><span class="sc-sum-val">${fmt(c.gpay+c.paytm+c.cash)}</span></div>
    ${c.ownerUpi?`<div class="sc-sum-row"><span class="sc-sum-lbl">Paid to owner's UPI</span><span class="sc-sum-val">${fmt(c.ownerUpi)}</span></div>`:''}
    ${c.upiWaiting?`<div class="sc-sum-row"><span class="sc-sum-lbl">Waiting for the owner, not counted</span><span class="sc-sum-val">${fmt(c.upiWaiting)}</span></div>`:''}
"""),
    ('sums',
     r"""  const leftTotal=gpay+paytm+cash+credit+exp+handover;
""",
     r"""  const _pn=_pnTotals(_curSlotId()), ownerUpi=_pn.upi;   // MF_PUMPNOTES_V1
  credit+=_pn.credit;
  const leftTotal=gpay+paytm+cash+ownerUpi+credit+exp+handover;
"""),
    ('sums out',
     r"""ps,os,pv,ov,stRev,gpay,paytm,cash,exp,handover,credit,credBack,""",
     r"""ps,os,pv,ov,stRev,gpay,paytm,cash,ownerUpi,upiWaiting:_pn.waiting,exp,handover,credit,credBack,"""),
    ('tally value',
     r"""td('t_cash',fmt(c.cash));
""",
     r"""td('t_cash',fmt(c.cash));td('t_ownerupi',fmt(c.ownerUpi));
"""),
    ('noted and typed',
     r"""  if(_rp.length){ alert('Not saved yet:\n\n• '+_rp.join('\n• ')); return; }
""",
     r"""  if(_rp.length){ alert('Not saved yet:\n\n• '+_rp.join('\n• ')); return; }
  const _tw=_pnTwice();   // MF_PUMPNOTES_V1
  if(_tw.length&&!confirm('Noted at the pump AND typed in the form:\n\n• '+_tw.join('\n• ')+'\n\nIf it is the same fill, press Cancel and clear the typed row.\nOK = they are separate fills, bill both.'))return;
"""),
    ('save: start',
     r"""function _doSaveShift(){
  calc();const c=getCalcVals();
""",
     r"""function _doSaveShift(){
  _pnFollowLedger(records.find(r=>r.id===_curSlotId()));   // MF_PUMPNOTES_V1
  calc();const c=getCalcVals();
"""),
    ('save: holder',
     r"""  const _stockSold=[]; let _psTaken=null;
""",
     r"""  const _stockSold=[]; let _psTaken=null, _pump=[];
"""),
    ('save: bills from notes',
     r"""  // Auto-apply credit payments back to ledger
""",
     r"""  _pump=_pnIntoShift(_shiftIdStr,shiftDate,shift);   // MF_PUMPNOTES_V1
  // Auto-apply credit payments back to ledger
"""),
    ('save: on the shift',
     r"""    exp:_r2(c.exp),handover:_r2(c.handover||0),
""",
     r"""    exp:_r2(c.exp),handover:_r2(c.handover||0),ownerUpi:_r2(c.ownerUpi||0),
"""),
    ('save: in meters',
     r"""handover:_r2(c.handover||0), looseOpened:c.looseOpened||[],
""",
     r"""handover:_r2(c.handover||0), looseOpened:c.looseOpened||[],
            ownerUpi:_r2(c.ownerUpi||0), pump:_pump,   // MF_PUMPNOTES_V1
"""),
    ('read back',
     r"""['ps','os','handover','looseOpened'].forEach(""",
     r"""['ps','os','handover','looseOpened','ownerUpi'].forEach("""),
    ('workings',
     r"""      tr(['+ credit given',fmt(S('credit'))]),
""",
     r"""      S('ownerUpi')?tr(['+ paid to the owner\'s UPI',fmt(S('ownerUpi'))]):'',   // MF_PUMPNOTES_V1
      tr(['+ credit given',fmt(S('credit'))]),
"""),
    ('statement',
     r"""    if((r.handover||0)>0) push({dr:r.handover,desc:'Cash handed over',sub:'taken out of the drawer during the shift'});
""",
     r"""    if((r.handover||0)>0) push({dr:r.handover,desc:'Cash handed over',sub:'taken out of the drawer during the shift'});
    if((r.ownerUpi||0)>0) push({dr:r.ownerUpi,desc:'Paid to the owner\'s UPI',sub:'customers paid the owner directly, so it is not in the station\'s collections'});   // MF_PUMPNOTES_V1
"""),
    ('shift register',
     r"""      var sales=_recRevenue(r), coll=(r.cash||0)+(r.gpay||0)+(r.paytm||0);
""",
     r"""      var sales=_recRevenue(r), coll=(r.cash||0)+(r.gpay||0)+(r.paytm||0)+(r.ownerUpi||0);
"""),
    ('review report',
     r"""dig=_rvSum(rs,function(r){return (r.gpay||0)+(r.paytm||0);});""",
     r"""dig=_rvSum(rs,function(r){return (r.gpay||0)+(r.paytm||0)+(r.ownerUpi||0);});"""),
    ('review report heading',
     r"""{h:'GPay + Paytm',t:'m'}""",
     r"""{h:'GPay + Paytm + owner’s UPI',t:'m'}"""),
    ('shift detail',
     r"""    ['Cash','₹'+Math.round(r.cash||0).toLocaleString('en-IN')],
""",
     r"""    ['Cash','₹'+Math.round(r.cash||0).toLocaleString('en-IN')],
    ...(r.ownerUpi?[['Paid to owner\'s UPI','₹'+Math.round(r.ownerUpi).toLocaleString('en-IN')]]:[]),   // MF_PUMPNOTES_V1
"""),
    ('printed shift',
     r"""<td style="text-align:right;font-weight:600">${fmtR(r.cash||0)}</td></tr>
""",
     r"""<td style="text-align:right;font-weight:600">${fmtR(r.cash||0)}</td></tr>
              ${r.ownerUpi?`<tr><td style="color:#666;padding:2px 0">Paid to owner's UPI</td><td style="text-align:right;font-weight:600">${fmtR(r.ownerUpi)}</td></tr>`:''}
"""),
    ('assistant figures',
     r"""paytm:_aiM(S('paytm'))},
""",
     r"""paytm:_aiM(S('paytm')),owner_upi:_aiM(S('ownerUpi'))},
"""),
    ('assistant card',
     r"""['Paytm',_aiMx(S('paytm'))],""",
     r"""['Paytm',_aiMx(S('paytm'))],['Owner’s UPI',_aiMx(S('ownerUpi'))],"""),
    ('backup out',
     r"""        notes:JSON.parse(localStorage.getItem('mfNotes')||'[]'),
""",
     r"""        notes:JSON.parse(localStorage.getItem('mfNotes')||'[]'),
        pumpNotes:JSON.parse(localStorage.getItem('pumpNotes')||'[]'),
"""),
    ('backup in',
     r"""        if(data.notes) localStorage.setItem('mfNotes',JSON.stringify(data.notes));
""",
     r"""        if(data.notes) localStorage.setItem('mfNotes',JSON.stringify(data.notes));
        if(data.pumpNotes) localStorage.setItem('pumpNotes',JSON.stringify(data.pumpNotes));
"""),
    ('the notes',
     r"""// ══════════════════════════════════════════════════════════════════
// LEDGER ADJUSTMENTS — move money between customer accounts
""",
     r"""// ═══════════════════════════════════════════════════════════════════
// MF_PUMPNOTES_V1 — fuel given without cash, noted when it happens
//
// Two kinds: 'credit', and 'owner_upi' (the customer paid an owner's own UPI).
// A note belongs to a shift. The shift form counts the notes of its shift, and
// saving the shift turns each credit note into the customer's bill.
//   - A payment to an owner counts only once an owner confirms it. The server
//     decides that too (db/023_pump_notes.sql).
//   - The saved shift keeps a copy of the notes it counted in meters.pump
//     (n = note id, l = ledger id), so it can always be opened and re-saved.
//   - A note that comes in after its shift was saved is put into that shift by
//     a person's tap, never by a sync: two phones could both do it.
// ═══════════════════════════════════════════════════════════════════
var pumpNotes=[];
try{ pumpNotes=JSON.parse(localStorage.getItem('pumpNotes')||'[]')||[]; }catch(e){}
// Until the server is known to have the table nothing can be noted: a row it
// cannot store would wait in the outbox and in the end be given up on.
var MF_PUMP_OK=localStorage.getItem('mf_pump_ok')==='1';
var MF_PUMP_DAYS=21;      // how far back phones re-read notes (saved shifts keep their own copy)
var _pnDraft=null, _pnFormSig=null;

// Notes are written from the staff logins. An owner only confirms payments made to them.
function _pnCanNote(){ return MF_PUMP_OK&&!!_currentUser&&!_isOwner; }

function _pnSaveLS(){ localStorage.setItem('pumpNotes',JSON.stringify(pumpNotes)); }
function _pnSlot(n){ return mfSlotId({date:n.date,shift:n.shift}); }
function _pnRec(n){ var id=_pnSlot(n); return records.find(function(r){return r.id===id;})||null; }
function _pnCounts(n){ return n.kind==='credit'||n.status==='confirmed'; }
function _pnPump(rec){ return (rec&&rec.meters&&Array.isArray(rec.meters.pump))?rec.meters.pump:[]; }
function _pnInShift(n){ return _pnPump(_pnRec(n)).some(function(x){return String(x.n)===String(n.id);}); }
function _pnLate(n){ return _pnCounts(n)&&!!_pnRec(n)&&!_pnInShift(n); }
function _pnWho(n){ return n.customer||'Walk-in customer'; }
function _pnFuel(f){ return f==='MSD'?'Petrol':(f==='HSD'?'Diesel':'Oil / other'); }
function _pnTime(iso){ var d=new Date(iso); return isNaN(d)?'':d.toLocaleTimeString('en-IN',{hour:'numeric',minute:'2-digit'}); }
// Later than any copy already out there, even if this phone's clock runs behind.
function _pnTouch(n){ n.updatedAt=new Date(Math.max(Date.now(),(Date.parse(n.updatedAt)||0)+1)).toISOString(); return n; }
// The notes of a shift: those on this phone, and those only the saved shift remembers.
function _pnOf(slot){
  var have={}, out=(pumpNotes||[]).filter(function(n){ if(_pnSlot(n)!==slot)return false; have[String(n.id)]=1; return true; });
  var rec=records.find(function(r){return r.id===slot;});
  _pnPump(rec).forEach(function(x){
    if(have[String(x.n)]||_tombHas('pump_notes',x.n))return;
    out.push({id:x.n,date:rec.date,shift:rec.shift,at:x.at,kind:x.k,customer:x.c||'',fuel:x.f||'Other',amount:+x.a||0,
              staffName:x.s||'',status:x.k==='owner_upi'?'confirmed':'',old:true});
  });
  return out.sort(function(a,b){return String(a.at||'').localeCompare(String(b.at||''));});
}
function _pnTotals(slot){
  var t={credit:0,upi:0,waiting:0,list:[]};
  if(typeof records==='undefined'||!slot)return t;
  t.list=_pnOf(slot);
  t.list.forEach(function(n){
    if(n.kind==='credit')t.credit+=+n.amount||0;
    else if(n.status==='confirmed')t.upi+=+n.amount||0;
    else if(n.status==='waiting')t.waiting+=+n.amount||0;
  });
  t.credit=_r2(t.credit); t.upi=_r2(t.upi); t.waiting=_r2(t.waiting);
  return t;
}

// ── saving a shift ──
// A bill may have been corrected or renamed in the ledger since. The ledger
// is right, so the note follows it before the shift is worked out again.
function _pnFollowLedger(rec){
  if(!rec)return;
  _pnPump(rec).slice().forEach(function(x){
    if(x.l==null)return;
    var e=ledger.find(function(y){return String(y.id)===String(x.l);}), n=pumpNotes.find(function(y){return String(y.id)===String(x.n);});
    if(!e)return;      // the note still says fuel was given; only REMOVE on the note undoes it
    if(e.customer!==x.c||Math.abs((+e.amount||0)-(+x.a||0))>0.004){
      x.c=e.customer; x.a=e.amount;
      if(n){ n.customer=e.customer; n.amount=e.amount; _pnTouch(n); _pnSaveLS(); sbSavePumpNote(n); }
    }
  });
}
function _pnBill(n,date,sh,slot){
  var e={id:_newId(),date:date,customer:n.customer,shift:sh,fuel:n.fuel,amount:_r2(+n.amount||0),paidBack:0,shiftId:slot,
         notes:'Noted at the pump'+(n.at?' '+_pnTime(n.at):'')+(n.staffName?' by '+n.staffName:'')};
  ledger.push(e);
  return e;
}
function _pnCopy(n,ledgerId){ return {n:n.id,l:ledgerId==null?null:ledgerId,k:n.kind,c:n.customer||'',f:n.fuel,a:_r2(+n.amount||0),at:n.at,s:n.staffName||''}; }
function _pnIntoShift(slot,date,sh){
  return _pnOf(slot).filter(_pnCounts).map(function(n){ return _pnCopy(n,n.kind==='credit'?_pnBill(n,date,sh,slot).id:null); });
}
// The same fill typed by hand as well as noted would be billed twice.
function _pnTwice(){
  var by=_shiftCreditByCustomer(), out=[];
  _pnTotals(_curSlotId()).list.forEach(function(n){
    if(n.kind!=='credit'||!by[n.customer])return;
    by[n.customer].rows.forEach(function(r){
      if(Math.abs((parseFloat((r.querySelector('.cred-amt')||{}).value)||0)-n.amount)<0.01)out.push(n.customer+' '+fmt(n.amount)); });
  });
  return out;
}

// ── a shift that is already saved ──
function _pnRecChanged(rec,by){
  rec.leftTotal=_r2((rec.leftTotal||0)+by); rec.bal=_r2((rec.bal||0)+by);
  rec.savedAt=new Date(Math.max(Date.now(),(Date.parse(rec.savedAt)||0)+1)).toISOString();
  localStorage.setItem('fuelRecords',JSON.stringify(records));
  if(_currentUser)sbSaveRecord(rec).catch(console.error);
}
function _pnPutIn(n){
  var rec=_pnRec(n); if(!rec||!_pnLate(n))return false;
  if(_isLocked(rec)){ showToast('🔒 '+rec.id+' is locked. An owner must unlock it first.'); return false; }
  if(n.kind==='credit'&&ledger.some(function(e){return e.shiftId===rec.id&&e.customer===n.customer&&Math.abs((e.amount||0)-n.amount)<0.01;})&&
     !confirm(rec.id+' already has '+fmt(n.amount)+' for '+n.customer+'.\n\nIs this a second fill? OK adds it as well.'))return false;
  if(!rec.meters)rec.meters={};
  if(!Array.isArray(rec.meters.pump))rec.meters.pump=[];
  if(n.kind==='credit'){
    var e=_pnBill(n,rec.date,rec.shift,rec.id);
    rec.meters.pump.push(_pnCopy(n,e.id)); rec.credit=_r2((rec.credit||0)+n.amount);
    _settleWithAdvance(n.customer); saveLedger(); refreshCreditSelects(); refreshCredBackSelects();
  } else {
    rec.meters.pump.push(_pnCopy(n,null)); rec.ownerUpi=rec.meters.ownerUpi=_r2((rec.ownerUpi||0)+n.amount);
  }
  _pnRecChanged(rec,n.amount);
  logActivity('pump_note_in','shift',rec.id,_pnWho(n)+' '+fmt(n.amount)+' added to the saved shift');
  return true;
}
function _pnTakeOut(n){      // true when the shift no longer counts it
  var rec=_pnRec(n); if(!rec||!_pnInShift(n))return true;
  if(_isLocked(rec)){ showToast('🔒 '+rec.id+' is locked. An owner must unlock it first.'); return false; }
  var x=_pnPump(rec).find(function(y){return String(y.n)===String(n.id);}), amt=_r2(+x.a||0);
  if(x.k==='credit'){
    var e=ledger.find(function(y){return String(y.id)===String(x.l);});
    if(e){
      if(_r2((e.paidBack||0)-_advSettled(e))>0.005){ alert(e.customer+' has already paid '+fmt(e.paidBack)+' on this bill, so it stays. Correct it in the Credit Ledger.'); return false; }
      amt=_r2(+e.amount||0);
      _undoAdvanceOn(e);
      ledger=ledger.filter(function(y){return y!==e;});
      if(_currentUser)sbDeleteLedgerEntry(e.id).catch(console.error);
      saveLedger(); refreshCreditSelects(); refreshCredBackSelects();
    }
    rec.credit=_r2((rec.credit||0)-amt);
  } else rec.ownerUpi=rec.meters.ownerUpi=_r2((rec.ownerUpi||0)-amt);
  rec.meters.pump.splice(rec.meters.pump.indexOf(x),1);
  _pnRecChanged(rec,-amt);
  logActivity('pump_note_out','shift',rec.id,_pnWho(n)+' '+fmt(amt)+' taken out of the saved shift');
  return true;
}

// ── what people tap ──
function _pnFind(id){ return pumpNotes.find(function(n){return String(n.id)===String(id);}); }
function _pnRemove(id){
  pumpNotes=pumpNotes.filter(function(n){return String(n.id)!==String(id);}); _pnSaveLS();
  if(_currentUser)sbDelete('pump_notes',id).catch(console.error);
}
function pnConfirm(id,yes){
  var n=_pnFind(id); if(!n)return;
  if(!_isOwner){ showToast('🔒 Only an owner can confirm this'); return; }
  var rec=_pnRec(n);
  if(rec&&_isLocked(rec)){ showToast('🔒 '+rec.id+' is locked. Unlock it in History first.'); return; }
  if(!yes&&!_pnTakeOut(n))return;
  n.status=yes?'confirmed':'refused'; n.confirmedBy=_currentUser.username; n.confirmedAt=new Date().toISOString();
  _pnTouch(n); _pnSaveLS(); sbSavePumpNote(n);
  logActivity(yes?'pump_note_ok':'pump_note_no','pump_note',n.id,_pnWho(n)+' '+fmt(n.amount)+(yes?' received by the owner':' not received by the owner'));
  var put=yes&&_pnPutIn(n);
  showToast(yes?('✓ '+fmt(n.amount)+' confirmed'+(put?' and added to the saved shift':'')):fmt(n.amount)+' marked as not received');
  _pnRedraw();
}
function pnAdd(id){
  var n=_pnFind(id); if(!n)return;
  if(n.kind==='owner_upi'&&!_isOwner&&n.status!=='confirmed')return;
  if(_pnPutIn(n))showToast('✓ Added to '+_pnSlot(n));
  _pnRedraw();
}
function pnDelete(id){
  var n=_pnFind(id); if(!n)return;
  if(n.status==='confirmed'&&!_isOwner){ showToast('🔒 The owner has confirmed this. Only an owner can remove it.'); return; }
  var inS=_pnInShift(n);
  if(inS&&!_ledgerCanEdit()){ showToast('🔒 The shift is saved. Only an owner or manager can remove this.'); return; }
  if(!confirm('Remove '+_pnWho(n)+' '+fmt(n.amount)+'?'+(inS?'\n\nIt is also taken out of the saved shift '+_pnSlot(n)+'.':'')))return;
  if(!_pnTakeOut(n))return;
  logActivity('pump_note_del','pump_note',n.id,_pnWho(n)+' '+fmt(n.amount)+' '+(n.kind==='credit'?'credit':'owner UPI')+' note removed');
  _pnRemove(id); showToast('Note removed'); _pnRedraw();
}

// ── the note itself ──
function _pnRegulars(){
  var cut=_slotShiftDays(_isoLocal(),-60), by={};
  ledger.forEach(function(e){ if((e.amount||0)>0&&e.date>=cut&&e.kind!=='adjust'&&e.fuel!=='ADJUST')by[e.customer]=(by[e.customer]||0)+1; });
  pumpNotes.forEach(function(n){ if(n.kind==='credit'&&n.customer&&!_pnInShift(n))by[n.customer]=(by[n.customer]||0)+1; });
  return Object.keys(by).sort(function(a,b){return by[b]-by[a]||_nameCmp(a,b);}).slice(0,8);
}
function pnOpen(kind){
  if(!_pnCanNote())return;
  var cur=mfSlotAt(), prev=mfPrevSlot(cur);
  _pnDraft={kind:kind||'credit',customer:'',other:false,fuel:'',amount:'',staff:null,slot:cur,at:new Date().toISOString(),
    // Around the change of shift, or while the last one is still open, a fill can belong to it.
    slots:(!mfSlotSaved(prev)||new Date()-mfSlotEnd(prev)<3*3600*1000)?[cur,prev]:[cur], regs:_pnRegulars()};
  var o=document.getElementById('pn_sheet');
  if(!o){ o=document.createElement('div'); o.id='pn_sheet';
    o.addEventListener('click',function(e){ if(e.target===o){ pnClose(); return; }
      var b=e.target.closest('[data-k]'); if(b)_pnPick(b.dataset.k,b.dataset.v); });
    o.addEventListener('input',function(e){ if(e.target.id==='pn_amt')_pnDraft.amount=e.target.value; if(e.target.id==='pn_name')_pnDraft.customer=e.target.value; _pnWarn(); });
    document.body.appendChild(o); }
  o.style.display='flex'; _pnDrawSheet();
}
function pnClose(){ var o=document.getElementById('pn_sheet'); if(o){ o.style.display='none'; o.innerHTML=''; } _pnDraft=null; }
function _pnPick(k,val){
  var d=_pnDraft; if(!d)return;
  if(k==='close')return pnClose();
  if(k==='save')return pnSave();
  if(k==='kind'){ d.kind=val; if(val==='credit'&&!d.other&&d.regs.indexOf(d.customer)<0)d.customer=''; }
  if(k==='cust'){ d.other=false; d.customer=(d.customer===val&&d.kind==='owner_upi')?'':val; }
  if(k==='other'){ d.other=true; d.customer=''; }
  if(k==='fuel')d.fuel=val;
  if(k==='staff')d.staff=val;
  if(k==='slot')d.slot=d.slots[+val];
  _pnDrawSheet();
  if(k==='other'){ var i=document.getElementById('pn_name'); if(i)i.focus(); }
}
function _pnDrawSheet(){
  var d=_pnDraft, o=document.getElementById('pn_sheet'); if(!d||!o)return;
  var b=function(k,val,label,on){ return '<button type="button" class="pn-b'+(on?' on':'')+'" data-k="'+k+'" data-v="'+_esc(val)+'" aria-pressed="'+(on?'true':'false')+'">'+_esc(label)+'</button>'; };
  var staff=_saActiveStaff()||[], box=o.querySelector('.pn-sh'), top=box?box.scrollTop:0;
  o.innerHTML='<div class="pn-sh" role="dialog" aria-label="Fuel given, no cash taken"><div class="pn-top"><div><div class="pn-h">Fuel given, no cash taken</div>'+
    '<div class="pn-m">Note it before the vehicle leaves</div></div><button type="button" class="pn-x" data-k="close" aria-label="Close">✕</button></div>'+
    '<div class="pn-2">'+b('kind','credit','On credit',d.kind==='credit')+b('kind','owner_upi','Paid to owner\'s UPI',d.kind==='owner_upi')+'</div>'+
    '<div class="pn-l">Who took it'+(d.kind==='owner_upi'?' (leave empty for a walk-in)':'')+'</div><div class="pn-c">'+
      d.regs.map(function(n){return b('cust',n,n,!d.other&&d.customer===n);}).join('')+b('other','','Someone else',d.other)+'</div>'+
    (d.other?'<input type="text" id="pn_name" list="pn_names" autocomplete="off" placeholder="Type the name" value="'+_esc(d.customer)+'"><datalist id="pn_names">'+
      _allCustomerNames().map(function(n){return '<option value="'+_esc(n)+'">';}).join('')+'</datalist>':'')+
    '<div class="pn-l">Fuel</div><div class="pn-c">'+b('fuel','MSD','Petrol',d.fuel==='MSD')+b('fuel','HSD','Diesel',d.fuel==='HSD')+b('fuel','Other','Oil / other',d.fuel==='Other')+'</div>'+
    '<label class="pn-l" for="pn_amt">Amount (₹)</label><input type="number" id="pn_amt" inputmode="decimal" min="0" step="0.01" placeholder="0" value="'+_esc(String(d.amount))+'">'+
    (staff.length?'<div class="pn-l">Who filled it</div><div class="pn-c">'+staff.map(function(s){return b('staff',String(s.id),s.name,String(d.staff)===String(s.id));}).join('')+'</div>':'')+
    (d.slots.length>1?'<div class="pn-l">Which shift</div><div class="pn-c">'+d.slots.map(function(s,i){
      return b('slot',String(i),(i?'Last shift':'This shift')+' · '+mfSlotLabel(s),d.slot===s);}).join('')+'</div>':'')+
    '<div id="pn_warn" class="pn-w"></div><button type="button" class="save-btn pn-save" data-k="save">SAVE NOTE</button></div>';
  o.querySelector('.pn-sh').scrollTop=top; _pnWarn();
}
function _pnWarn(){
  var d=_pnDraft, el=document.getElementById('pn_warn'); if(!d||!el)return;
  el.textContent='';
  if(d.kind!=='credit'||!d.customer)return;
  var open=pumpNotes.reduce(function(s,n){return s+((n.kind==='credit'&&n.customer===d.customer&&!_pnInShift(n))?n.amount:0);},0);
  var st=_custLimitState(d.customer,_r2(open+(parseFloat(d.amount)||0)));
  if(st&&(st.over||st.late))el.textContent='⚠ '+d.customer+': '+_custLimitMsg(d.customer,st);
}
function pnSave(){
  var d=_pnDraft; if(!d)return;
  var amt=_r2(parseFloat(d.amount)||0), name=_clean(String(d.customer||'').trim().replace(/\s+/g,' '));
  if(d.kind==='credit'&&!name){ showToast('Pick who took the fuel'); return; }
  if(!d.fuel){ showToast('Pick petrol, diesel or oil'); return; }
  if(!(amt>0)){ showToast('Type the amount'); return; }
  if(!d.staff&&(_saActiveStaff()||[]).length){ showToast('Pick who filled it'); return; }
  if(d.other&&name){
    var same=_allCustomerNames().find(function(x){return x.toLowerCase()===name.toLowerCase();});
    if(same)name=same;
    else { var s=_similarCustomer(name);
      if(s&&confirm('"'+name+'" looks like existing customer "'+s+'".\n\nOK = it is '+s+'\nCancel = a new customer "'+name+'"'))name=s; }
  }
  var st=staffList.find(function(x){return String(x.id)===String(d.staff);});
  var n=_pnTouch({id:_newId(),at:d.at,date:d.slot.date,shift:d.slot.shift,kind:d.kind,customer:name,fuel:d.fuel,amount:amt,
    staffId:st?st.id:null,staffName:st?st.name:'',status:d.kind==='owner_upi'?'waiting':'',
    createdBy:_currentUser?_currentUser.username:'',createdAt:new Date().toISOString()});
  pumpNotes.push(n); _pnSaveLS(); sbSavePumpNote(n);
  logActivity('pump_note','pump_note',n.id,_pnWho(n)+' '+fmt(amt)+' '+_pnFuel(n.fuel)+(n.kind==='credit'?' on credit':' to the owner\'s UPI')+(n.staffName?' by '+n.staffName:''));
  pnClose();
  var saved=_pnRec(n), put=_pnLate(n)&&_pnPutIn(n);
  showToast('✓ Noted: '+_pnWho(n)+' '+fmt(amt)+(put?', added to the saved shift':(n.status==='waiting'?', waiting for the owner':(saved?', not in the saved shift yet':''))));
  _pnRedraw();
}

// ── drawing ──
function _pnRow(n,acts){
  var st=n.kind==='credit'?'on credit':'owner\'s UPI';
  var tag=n.kind!=='owner_upi'?'':(n.status==='confirmed'?' · <span class="pn-ok">owner confirmed</span>':(n.status==='refused'?' · <span class="pn-no">owner did not receive it</span>':' · <span class="pn-wt">waiting for owner</span>'));
  var a='';
  if(acts&&!n.old){
    var id=_esc(String(n.id));
    if(n.kind==='owner_upi'&&_isOwner&&n.status!=='confirmed')a+='<button type="button" class="pn-a on" onclick="pnConfirm(\''+id+'\',true)">RECEIVED</button>';
    if(n.kind==='owner_upi'&&_isOwner&&n.status!=='refused')a+='<button type="button" class="pn-a" onclick="pnConfirm(\''+id+'\',false)">NOT RECEIVED</button>';
    if(_pnLate(n))a+='<button type="button" class="pn-a on" onclick="pnAdd(\''+id+'\')">ADD TO SHIFT</button>';
    if((n.status!=='confirmed'||_isOwner)&&(!_pnInShift(n)||_ledgerCanEdit()))a+='<button type="button" class="pn-a" onclick="pnDelete(\''+id+'\')">REMOVE</button>';
  }
  return '<div class="pn-r"><div class="pn-r1"><div>'+_esc(_pnWho(n))+'<div class="pn-t">'+_pnFuel(n.fuel)+' · '+st+(n.at?' · '+_pnTime(n.at):'')+(n.staffName?' · '+_esc(n.staffName):'')+tag+
    (_pnLate(n)?' · <span class="pn-no">not in the saved shift</span>':'')+'</div></div><b'+(n.status==='refused'?' class="pn-off"':'')+'>'+fmt(n.amount)+'</b></div>'+(a?'<div class="pn-as">'+a+'</div>':'')+'</div>';
}
function _pnDrawForm(t){
  var box=document.getElementById('pn_form'); if(!box)return;
  var sig=JSON.stringify([_curSlotId(),_pnCanNote(),_isOwner,t.list.map(function(n){return [n.id,n.kind,n.customer,n.fuel,n.amount,n.staffName,n.status,_pnLate(n),_pnInShift(n)];})]);
  if(sig===_pnFormSig)return; _pnFormSig=sig;
  if(!_pnCanNote()&&!t.list.length){ box.style.display='none'; box.innerHTML=''; return; }
  box.style.display='';
  box.innerHTML='<div class="card-head">NOTED DURING THIS SHIFT</div>'+
    (t.list.length?'<div class="pn-m">Counted in the tally. Do not type these again below.</div>'+t.list.map(function(n){return _pnRow(n,true);}).join('')+
      (t.credit?'<div class="total-row"><span class="total-lbl">CREDIT NOTED</span><span class="total-val" style="color:var(--diesel)">'+fmt(t.credit)+'</span></div>':'')+
      (t.upi?'<div class="total-row"><span class="total-lbl">PAID TO OWNER\'S UPI</span><span class="total-val" style="color:var(--blue)">'+fmt(t.upi)+'</span></div>':'')+
      (t.waiting?'<div class="pn-m" style="margin-top:8px">'+fmt(t.waiting)+' is waiting and is not counted until the owner confirms it.</div>':'')
     :'<div class="pn-m">Nothing noted at the pump for this shift.</div>')+
    (_pnCanNote()?'<button type="button" class="add-btn" style="margin-top:8px" onclick="pnOpen()">＋ Pump note</button>':'');
}
function renderPump(){
  var el=document.getElementById('pn_page'); if(!el)return;
  if(!MF_PUMP_OK){ el.innerHTML='<div class="card"><div class="card-head">NOT SWITCHED ON YET</div><div class="pn-m">The owner has to run <b>db/023_pump_notes.sql</b> once in Supabase. After that, connect this phone to the internet and press Sync.</div></div>'; return; }
  var cur=mfSlotId(mfSlotAt()), cut=_slotShiftDays(_isoLocal(),-7), H=[], seen={};
  var by=function(a,b){return String(b.at||'').localeCompare(String(a.at||''));};
  var sec=function(t,l){ if(!l.length)return; l.forEach(function(n){seen[n.id]=1;}); H.push('<div class="card"><div class="card-head">'+t+' <span class="pn-m">'+l.length+' · '+fmt(l.reduce(function(s,n){return s+n.amount;},0))+'</span></div>'+l.map(function(n){return _pnRow(n,true);}).join('')+'</div>'); };
  if(_pnCanNote())H.push('<button type="button" class="save-btn pn-new" onclick="pnOpen()">➕ NEW PUMP NOTE</button>');
  sec('WAITING FOR THE OWNER',pumpNotes.filter(function(n){return n.status==='waiting';}).sort(by));
  sec('NOT IN THE SAVED SHIFT',pumpNotes.filter(function(n){return !seen[n.id]&&_pnLate(n);}).sort(by));
  sec('THIS SHIFT',pumpNotes.filter(function(n){return !seen[n.id]&&_pnSlot(n)===cur;}).sort(by));
  var G={}; pumpNotes.filter(function(n){return !seen[n.id]&&n.date>=cut;}).forEach(function(n){ (G[_pnSlot(n)]=G[_pnSlot(n)]||[]).push(n); });
  Object.keys(G).sort(function(a,b){return mfSlotEnd(G[b][0])-mfSlotEnd(G[a][0]);}).forEach(function(k){ sec((G[k][0].shift==='night'?'NIGHT':'MORNING')+' · '+_dm(_slotDateObj(G[k][0].date)),G[k].sort(by)); });
  if(!Object.keys(seen).length)H.push('<div class="pn-m" style="text-align:center;padding:24px 0">Nothing noted yet.</div>');
  el.innerHTML=H.join('');
}
function _pumpAlerts(){
  var out=[], w=pumpNotes.filter(function(n){return n.status==='waiting';}), l=pumpNotes.filter(_pnLate);
  var sum=function(a){return fmt(a.reduce(function(s,n){return s+n.amount;},0));};
  if(w.length)out.push({type:'warn',icon:'💳',title:sum(w)+' said to be paid to the owner',desc:w.length+' payment'+(w.length>1?'s':'')+' waiting for an owner to confirm',action:_isOwner?'CONFIRM':'SEE',page:'pump'});
  if(l.length)out.push({type:'warn',icon:'💳',title:l.length+' pump note'+(l.length>1?'s':'')+' not in the saved shift',desc:sum(l)+' came in after the shift was saved',action:'ADD',page:'pump'});
  return out;
}
function _pnRedraw(){
  document.querySelectorAll('.pn-only').forEach(function(e){ e.style.display=_pnCanNote()?'':'none'; });
  var a=document.querySelector('.page.active'), id=a?a.id:'';
  calc();
  if(id==='page-pump')renderPump();
  if(id==='page-tally')updateTally();
  if(id==='page-history')renderHistory();
  if(id==='page-dashboard'&&typeof renderDashAlerts==='function')renderDashAlerts();
  if(typeof renderGlobalAlertBell==='function')renderGlobalAlertBell();
}

// ── server ──
function sbSavePumpNote(n){
  if(!_currentUser)return Promise.resolve();
  return _sbUpsert('pump_notes',{id:n.id,user_id:_currentUser.id,at:n.at,date:n.date,shift:n.shift,kind:n.kind,customer:n.customer||'',
    fuel:n.fuel||'Other',amount:n.amount,staff_id:n.staffId==null?null:n.staffId,staff_name:n.staffName||'',status:n.status||'',
    confirmed_by:n.confirmedBy||null,confirmed_at:n.confirmedAt||null,created_by:n.createdBy||_currentUser.username,
    created_at:n.createdAt||n.at,updated_at:n.updatedAt}).catch(console.error);
}
async function sbLoadPumpNotes(){
  if(!_currentUser||!_supa)return;
  var cut=_slotShiftDays(_isoLocal(),-MF_PUMP_DAYS);
  var r=await _sbSelectAll('pump_notes',function(q){ return q.eq('user_id',_currentUser.id).or('date.gte.'+cut+',status.eq.waiting').order('date',{ascending:false}).order('id',{ascending:true}); });
  if(r.error){
    var missing=/PGRST205|42P01/.test(String(r.error.code||''))||/schema cache|does not exist/i.test(String(r.error.message||''));
    if(missing&&!pumpNotes.length){ MF_PUMP_OK=false; localStorage.removeItem('mf_pump_ok'); }
    else { _mfPullBad=true; console.warn('pump_notes read rejected:',r.error.message); }
    return;
  }
  if(!MF_PUMP_OK){ MF_PUMP_OK=true; localStorage.setItem('mf_pump_ok','1'); }
  var remote=(r.data||[]).map(function(x){return {id:Number(x.id),at:x.at,date:x.date,shift:x.shift,kind:x.kind,customer:x.customer||'',fuel:x.fuel,
    amount:+x.amount||0,staffId:x.staff_id,staffName:x.staff_name||'',status:x.status||'',confirmedBy:x.confirmed_by,confirmedAt:x.confirmed_at,
    createdBy:x.created_by,createdAt:x.created_at,updatedAt:x.updated_at};});
  // Older notes are not read back, so they must not look like "only on this phone".
  var inWin=function(n){return n.date>=cut||n.status==='waiting';}, got={};
  remote.forEach(function(n){got[String(n.id)]=1;});
  var m=_mergeById(pumpNotes.filter(function(n){return inWin(n)||got[String(n.id)];}),_dropDeleted('pump_notes',remote),'updatedAt','pump_notes');
  pumpNotes=m.merged; _pnSaveLS();
  for(var i=0;i<m.localOnly.length;i++)await sbSavePumpNote(m.localOnly[i]);
}

// ══════════════════════════════════════════════════════════════════
// LEDGER ADJUSTMENTS — move money between customer accounts
"""),
    ('sync: read',
     r"""      want('notes')             ? sbLoadNotes()        : null
""",
     r"""      want('notes')             ? sbLoadNotes()        : null,
      want('pump_notes')        ? sbLoadPumpNotes()    : null   // MF_PUMPNOTES_V1
"""),
    ('sync: live',
     r"""  notes: ['notes']              // published by db/022
""",
     r"""  notes: ['notes'],             // published by db/022
  pump:  ['pump_notes']         // published by db/023
"""),
    ('sync: draw',
     r"""function _rerenderAll(){
""",
     r"""function _rerenderAll(){
  _pnRedraw();   // MF_PUMPNOTES_V1
"""),
    ('sync: draw while typing',
     r"""  if(_uiEditing()){ _pendingRerender=true; return; }
""",
     r"""  if(_uiEditing()){ _pendingRerender=true; calc(); return; }   // MF_PUMPNOTES_V1: the notes card has no boxes to disturb
"""),
    ('alerts',
     r"""  // Fuel load dues
  try{
    const loads = JSON.parse(""",
     r"""  alerts.push(..._pumpAlerts());   // MF_PUMPNOTES_V1
  // Fuel load dues
  try{
    const loads = JSON.parse("""),
    ('first draw',
     r"""        if(typeof renderDashboard==='function'&&pd&&pd.classList.contains('active'))renderDashboard();
""",
     r"""        _pnRedraw();   // MF_PUMPNOTES_V1
        if(typeof renderDashboard==='function'&&pd&&pd.classList.contains('active'))renderDashboard();
"""),
    ('look',
     r"""@media(max-width:640px){.kpi-value{font-size:19px}.kpi-label{font-size:11px}}
""",
     r"""@media(max-width:640px){.kpi-value{font-size:19px}.kpi-label{font-size:11px}}
/* MF_PUMPNOTES_V1 */
#sidebar .nav-tab[onclick*="'pump'"] .tab-icon{--t:#DB7500}
#pn_sheet{position:fixed;inset:0;background:rgba(0,0,0,.65);z-index:870;display:none;align-items:flex-end;justify-content:center}
.pn-sh{background:var(--s1);border-top:1px solid var(--border2);border-radius:20px 20px 0 0;padding:18px 16px calc(18px + env(safe-area-inset-bottom));width:100%;max-width:560px;max-height:94%;overflow-y:auto;box-sizing:border-box}
@media(min-width:700px){#pn_sheet{align-items:center}.pn-sh{border-radius:20px;border:1px solid var(--border2)}}
.pn-top{display:flex;justify-content:space-between;align-items:flex-start;gap:10px}
.pn-x{width:44px;height:44px;margin:-8px -8px 0 0;border:0;background:transparent;color:var(--muted);font-size:18px;cursor:pointer}
.pn-h{font-weight:700;font-size:18px;color:var(--text)}
.pn-m{font-size:12px;color:var(--muted);line-height:1.5;font-weight:400;letter-spacing:0;text-transform:none}
.pn-2{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:12px 0}
.pn-c{display:flex;flex-wrap:wrap;gap:8px;margin:6px 0 12px}
.pn-l{display:block;font-size:12px;color:var(--muted);font-weight:600}
.pn-b{min-height:44px;padding:8px 14px;border:0;border-radius:12px;background:var(--s3);color:var(--text);font:600 14px 'Syne',sans-serif;cursor:pointer}
.pn-b.on,.pn-a.on{background:var(--accent);color:#fff}
#pn_sheet input{width:100%;box-sizing:border-box;margin:0 0 12px;padding:10px 14px;border-radius:12px;border:1px solid var(--border2);background:var(--bg);color:var(--text);font-size:16px}
#pn_sheet #pn_amt{font-size:26px;font-weight:700;margin-top:6px}
.pn-w{color:var(--red);font-size:12px;line-height:1.5}
.pn-w:not(:empty){margin-bottom:10px}
.pn-save,.pn-new{width:100%;padding:14px;font-size:15px}
.pn-new{margin-bottom:12px}
.pn-r{padding:10px 0;border-bottom:1px solid var(--border)}
.pn-r1{display:flex;align-items:center;gap:10px;font-size:13px;color:var(--text)}
.pn-r1>div{min-width:0;overflow-wrap:anywhere}
.pn-r1 b{margin-left:auto;font-size:14px;white-space:nowrap}
.pn-t{font-size:11px;color:var(--muted);margin-top:2px;line-height:1.5}
.pn-as{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px}
.pn-a{min-height:36px;padding:6px 12px;border:0;border-radius:10px;background:var(--s3);color:var(--text);font:600 11px 'Syne',sans-serif;cursor:pointer}
.pn-ok{color:var(--green)}.pn-wt{color:var(--diesel)}.pn-no{color:var(--red)}.pn-off{text-decoration:line-through;color:var(--muted)}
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
