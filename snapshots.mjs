// Pregame snapshot windows: T-60, T-15, T-5. Pure functions, no network, no clock.
// Research only. Window labels are nominal; minutes_to_start records the actual timing.
export const LABELS=['T-60','T-15','T-5']
// Nominal lower edge (minutes before start) of each label's window. A run that lands
// late still records the label whose window it is in, with the real minutes_to_start.
const EDGES={'T-60':15,'T-15':5,'T-5':0}
const RANK={'legacy':0,'T-60':1,'T-15':2,'T-5':3}

export function minutesToStart(start,at){return (start-at)/60000}

// Label whose window contains the capture instant, or null if more than 60 minutes
// out, at/after start, or if inputs are not finite.
export function windowLabel(start,at){
 if(!Number.isFinite(start)||!Number.isFinite(at)||at>=start)return null
 const m=minutesToStart(start,at)
 if(m>60)return null
 if(m>EDGES['T-60'])return 'T-60'
 if(m>EDGES['T-15'])return 'T-15'
 return 'T-5'
}

const postponed=g=>/POSTPONED|CANCELED|CANCELLED|SUSPEND|DELAY|FORFEIT/i.test(String(g?.statusName||'')+' '+String(g?.label||''))
// Pregame guard: only games ESPN still lists as pre, not flagged postponed, strictly before start.
export function capturable(g,at){
 return !!g&&g.state==='pre'&&!postponed(g)&&Number.isFinite(g.t)&&Number.isFinite(at)&&at<g.t
}
export function dueLabel(g,at){return capturable(g,at)?windowLabel(g.t,at):null}

const priced=books=>Array.isArray(books)&&books.some(b=>b&&(b.total!=null||b.spread!=null||Math.abs(b.home)>=100))

// Legacy first/latest/snapshots predate labels. Present them as 'legacy' without rewriting them.
export function migrateRow(row){
 if(!row||typeof row!=='object')return row
 if(Array.isArray(row.windows))return row
 const seen=new Map()
 for(const s of [row.first,...(Array.isArray(row.snapshots)?row.snapshots:[]),row.latest]){
  if(!s||!Number.isFinite(s.now)||seen.has(s.now))continue
  seen.set(s.now,{label:'legacy',now:s.now,captured_at:s.now,minutes_to_start:minutesToStart(row.t,s.now),
   books:s.books??[],boardReceived:s.boardReceived??null,sourceTimeVerified:false,kalshi:null})
 }
 row.windows=[...seen.values()].sort((a,b)=>a.now-b.now)
 return row
}

// Append the due window once. Never after start, never twice for one label, never unpriced.
export function recordWindow(row,g,sample,at){
 if(!row||row.review||row.final)return null
 if(row.t!==g.t||String(row.h)!==String(g.h)||String(row.a)!==String(g.a))return null
 const label=dueLabel(g,at)
 if(!label||!priced(sample?.books))return null
 migrateRow(row)
 if(row.windows.some(w=>w.label===label))return null
 const entry={label,now:at,captured_at:at,minutes_to_start:minutesToStart(row.t,at),books:sample.books,
  boardReceived:sample.boardReceived??null,source:'ESPN/DraftKings',sourceTimeVerified:false,
  // Reserved for roadmap step 2: {yes_bid,yes_ask,no_bid,no_ask,received_at}. Not fetched here.
  kalshi:null}
 row.windows.push(entry)
 const legacy=row.snapshots??=[]
 if(!legacy.some(s=>s.now===at))legacy.push({now:at,boardReceived:sample.boardReceived??null,books:sample.books,sourceTimeVerified:false})
 row.first??={now:at,boardReceived:sample.boardReceived??null,books:sample.books}
 row.latest={now:at,boardReceived:sample.boardReceived??null,books:sample.books}
 return entry
}

// Closing line candidate: last pregame window snapshot, preferring labeled windows.
// Legacy entries count only if captured before start.
export function closingSnapshot(row){
 const list=Array.isArray(row?.windows)?row.windows:migrateRow({...row,snapshots:row?.snapshots,windows:undefined}).windows
 const pre=list.filter(w=>Number.isFinite(w.now)&&w.now<row.t)
 const labeled=pre.filter(w=>w.label!=='legacy')
 const pool=labeled.length?labeled:pre
 return pool.sort((a,b)=>(RANK[a.label]-RANK[b.label])||(a.now-b.now)).at(-1)??null
}
