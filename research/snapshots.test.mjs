// Offline tests for pregame snapshot windows. Synthetic games only.
import assert from 'node:assert/strict'
import {LABELS,windowLabel,dueLabel,capturable,recordWindow,migrateRow,closingSnapshot,minutesToStart} from '../snapshots.mjs'

let checks=0
const eq=(a,b,msg)=>{assert.deepEqual(a,b,msg);checks++}
const M=60000
const books=[{book:'DraftKings',home:-150,away:130,spread:-3,total:44.5}]
const ct=s=>Date.parse(s)

// Window selection, including late/jittered runs.
const t=ct('2026-12-15T01:00:00Z')
eq(windowLabel(t,t-61*M),null,'more than 60 min out is not due')
eq(windowLabel(t,t-60*M),'T-60','exactly T-60')
eq(windowLabel(t,t-47*M),'T-60','late run inside T-60 window')
eq(windowLabel(t,t-15*M-1),'T-60')
eq(windowLabel(t,t-15*M),'T-15','exactly T-15')
eq(windowLabel(t,t-9*M),'T-15','jittered T-15 run')
eq(windowLabel(t,t-5*M),'T-5')
eq(windowLabel(t,t-0.5*M),'T-5','jittered T-5 run')
eq(windowLabel(t,t),null,'at start')
eq(windowLabel(t,t+M),null,'after start')
eq(windowLabel(NaN,t),null)

// Games across midnight CT: 00:30 CT start, T-60 falls on the previous CT day.
const late=ct('2026-12-16T06:30:00Z') // 00:30 CST Dec 16
eq(windowLabel(late,ct('2026-12-16T05:30:00Z')),'T-60')
const ctDay=x=>new Date(x).toLocaleDateString('en-US',{timeZone:'America/Chicago'})
eq([ctDay(ct('2026-12-16T05:30:00Z')),ctDay(late)],['12/15/2026','12/16/2026'],'T-60 capture is on the prior CT day')
eq(windowLabel(late,ct('2026-12-16T06:20:00Z')),'T-15')
eq(windowLabel(late,ct('2026-12-16T06:27:00Z')),'T-5')

// Postponed / non-pregame states are never capturable.
const g={id:'1',t,h:'h',a:'a',state:'pre'}
eq(capturable(g,t-30*M),true)
eq(dueLabel({...g,state:'post',label:'Postponed'},t-30*M),null)
eq(dueLabel({...g,label:'Postponed'},t-30*M),null,'postponed but still listed pre')
eq(dueLabel({...g,statusName:'STATUS_CANCELED'},t-30*M),null)
eq(dueLabel({...g,state:'in'},t-30*M),null)
eq(dueLabel(g,t),null)
eq(dueLabel(g,t+5*M),null)

function row(extra={}){return {k:'NFL',id:'1',h:'h',a:'a',t,observed:t-50*M,...extra}}
const sample=(at,b=books)=>({books:b,boardReceived:at-1000})

// Full sequence with jitter, idempotent reruns.
let r=row()
eq(recordWindow(r,g,sample(t-58*M),t-58*M)?.label,'T-60')
eq(recordWindow(r,g,sample(t-52*M),t-52*M),null,'rerun in T-60 window does not duplicate')
eq(recordWindow(r,g,sample(t-12*M),t-12*M)?.label,'T-15')
eq(recordWindow(r,g,sample(t-12*M),t-12*M),null)
eq(recordWindow(r,g,sample(t-3*M),t-3*M)?.label,'T-5')
eq(r.windows.map(w=>w.label),LABELS)
eq(r.windows.map(w=>Math.round(w.minutes_to_start)),[58,12,3])
eq(r.windows.every(w=>w.captured_at<r.t&&w.kalshi===null&&Array.isArray(w.books)),true)
eq(r.latest.now,t-3*M,'latest stays backward compatible and tracks newest pregame capture')
eq(r.first.now,t-58*M)
eq(r.snapshots.length,3)
eq(closingSnapshot(r).label,'T-5')

// Very late runner: a run at T-4 records only T-5, never backfills T-60/T-15 with later prices.
r=row()
eq(recordWindow(r,g,sample(t-4*M),t-4*M)?.label,'T-5')
eq(r.windows.map(w=>w.label),['T-5'])

// No capture at or after start.
r=row()
eq(recordWindow(r,g,sample(t),t),null)
eq(recordWindow(r,g,sample(t+M),t+M),null)
eq(recordWindow(r,{...g,state:'in'},sample(t-2*M),t-2*M),null)
eq(r.windows,undefined)

// Unpriced boards are not stored, so a later priced run in the same window can still capture.
r=row()
eq(recordWindow(r,g,sample(t-40*M,[]),t-40*M),null)
eq(recordWindow(r,g,sample(t-38*M),t-38*M)?.label,'T-60')

// Postponed: start time moved -> review, no snapshot on stale schedule.
r=row()
eq(recordWindow(r,{...g,t:t+86400000},sample(t-30*M),t-30*M),null)
eq(recordWindow({...row(),review:true},g,sample(t-30*M),t-30*M),null)

// Migration of existing rows: legacy first/snapshots/latest become 'legacy' windows, originals untouched.
const legacy={k:'NBA',id:'9',h:'h',a:'a',t,observed:t-300*M,
 first:{now:t-300*M,books},
 snapshots:[{now:t-300*M,books,sourceTimeVerified:false},{now:t-120*M,boardReceived:t-120*M-500,books,sourceTimeVerified:false}],
 latest:{now:t-20*M,boardReceived:t-20*M-500,books}}
const before=JSON.stringify({first:legacy.first,snapshots:legacy.snapshots,latest:legacy.latest})
migrateRow(legacy)
eq(legacy.windows.map(w=>w.label),['legacy','legacy','legacy'])
eq(legacy.windows.map(w=>Math.round(w.minutes_to_start)),[300,120,20])
eq(JSON.stringify({first:legacy.first,snapshots:legacy.snapshots,latest:legacy.latest}),before)
const once=JSON.stringify(legacy);migrateRow(legacy);eq(JSON.stringify(legacy),once,'migration is idempotent')
eq(closingSnapshot(legacy).now,t-20*M,'legacy-only row closes at last pregame legacy snapshot')
eq(recordWindow(legacy,{...g,id:'9'},sample(t-14*M),t-14*M)?.label,'T-15')
eq(legacy.windows.map(w=>w.label),['legacy','legacy','legacy','T-15'])
eq(legacy.snapshots.length,3,'labeled capture also appended to legacy snapshots list')
eq(closingSnapshot(legacy).label,'T-15')
const empty={t,observed:t-10*M}
migrateRow(empty);eq(empty.windows,[])
eq(closingSnapshot(empty),null)
eq(minutesToStart(t,t-15*M),15)
console.log(checks+' snapshot window checks passed')
