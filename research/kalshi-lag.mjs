// Kalshi vs DraftKings gap report from observations.json window snapshots. Research only.
//   node research/kalshi-lag.mjs [observations.json]
// Per window label: counts of snapshots, Kalshi matched/unmatched/error/late/not logged, and the
// gap = Kalshi home-win probability (mid of best bid/ask) minus the de-vigged DraftKings home-win
// probability, plus the capture-time offset (Kalshi fetched_at - book captured_at).
// Descriptive only: a gap is not evidence of lag or profit. With no Kalshi data it says so.
import fs from 'node:fs'

const file=process.argv[2]||'observations.json'
const LABELS=['T-60','T-15','T-5','legacy']
const implied=v=>v>0?100/(100+v):-v/(100-v)
const validML=v=>Number.isFinite(v)&&Math.abs(v)>=100

// DraftKings moneyline from the snapshot, de-vigged proportionally. Soccer includes the draw.
export function bookHomeProb(books){
 const b=(books||[]).find(x=>/draftkings/i.test(x?.book||''))
 if(!b||!validML(b.home)||!validML(b.away))return null
 const h=implied(b.home),a=implied(b.away),d=validML(b.draw)?implied(b.draw):0
 return h/(h+a+d)
}
export function kalshiHomeProb(k){
 if(!k||k.status!=='matched')return null
 if(Number.isFinite(k.home_consensus_prob))return k.home_consensus_prob
 // Soccer three-way: normalize the home mid by the sum of home/away/draw mids.
 const m=[k.home?.mid_prob,k.away?.mid_prob,k.draw?.mid_prob]
 if(k.draw){if(!m.every(Number.isFinite))return null;const s=m[0]+m[1]+m[2];return s>0?m[0]/s:null}
 return Number.isFinite(k.home?.mid_prob)?k.home.mid_prob:null
}
const stats=xs=>{
 if(!xs.length)return null
 const s=[...xs].sort((a,b)=>a-b),mean=xs.reduce((t,x)=>t+x,0)/xs.length
 return {n:xs.length,mean,median:s.length%2?s[(s.length-1)/2]:(s[s.length/2-1]+s[s.length/2])/2,meanAbs:xs.reduce((t,x)=>t+Math.abs(x),0)/xs.length,min:s[0],max:s.at(-1)}
}

export function report(log){
 const rows=Object.values(log||{}).filter(r=>r&&typeof r==='object')
 const by=new Map()
 const bucket=l=>{if(!by.has(l))by.set(l,{label:l,snapshots:0,matched:0,unmatched:0,error:0,late:0,notLogged:0,compared:0,noBookPrice:0,noKalshiMid:0,postStart:0,gaps:[],offsets:[],reasons:{}});return by.get(l)}
 let rowsWithWindows=0
 for(const r of rows){
  const ws=Array.isArray(r.windows)?r.windows:[]
  if(ws.length)rowsWithWindows++
  for(const w of ws){
   const b=bucket(w.label||'legacy');b.snapshots++
   // Lookahead audit: a snapshot or Kalshi quote at/after start is not pregame.
   if(!(w.captured_at<r.t)){b.postStart++;continue}
   const k=w.kalshi
   if(k==null){b.notLogged++;continue}
   if(k.status==='matched'&&Number.isFinite(k.fetched_at)&&!(k.fetched_at<r.t)){b.postStart++;continue}
   if(k.status!=='matched'){const s=['unmatched','error','late'].includes(k.status)?k.status:'error';b[s]++;if(k.reason)b.reasons[k.reason]=(b.reasons[k.reason]||0)+1;continue}
   b.matched++
   if(Number.isFinite(k.fetched_at)&&Number.isFinite(w.captured_at))b.offsets.push((k.fetched_at-w.captured_at)/1000)
   const kp=kalshiHomeProb(k),bp=bookHomeProb(w.books)
   if(kp==null){b.noKalshiMid++;continue}
   if(bp==null){b.noBookPrice++;continue}
   b.compared++;b.gaps.push(kp-bp)
  }
 }
 return {rows:rows.length,rowsWithWindows,windows:[...by.values()].sort((a,b)=>LABELS.indexOf(a.label)-LABELS.indexOf(b.label))}
}

export function format(rep){
 const out=['# Kalshi vs DraftKings gap by window (research only, descriptive)','Archive rows: '+rep.rows+', rows with window lists: '+rep.rowsWithWindows]
 const total=rep.windows.reduce((s,w)=>s+w.snapshots,0)
 if(!total){out.push('No window snapshots in this archive yet. Nothing to compare.');return out.join('\n')}
 const logged=rep.windows.reduce((s,w)=>s+w.matched+w.unmatched+w.error+w.late,0)
 if(!logged)out.push('No Kalshi data logged yet ('+total+' snapshots have kalshi: null). Nothing to compare.')
 const pp=x=>(x*100).toFixed(2)+' pp'
 for(const w of rep.windows){
  out.push('','## '+w.label,'Snapshots '+w.snapshots+' | Kalshi matched '+w.matched+', unmatched '+w.unmatched+', error '+w.error+', late '+w.late+', not logged '+w.notLogged+(w.postStart?' | excluded at/after start '+w.postStart:''))
  const g=stats(w.gaps)
  if(!g)out.push('Compared 0: no paired Kalshi mid and DraftKings price'+(w.noKalshiMid?' (no two-sided Kalshi quote '+w.noKalshiMid+')':'')+(w.noBookPrice?' (no DraftKings moneyline '+w.noBookPrice+')':''))
  else out.push('Compared '+g.n+' | gap Kalshi - DK home prob: mean '+pp(g.mean)+', median '+pp(g.median)+', mean abs '+pp(g.meanAbs)+', min '+pp(g.min)+', max '+pp(g.max)+(w.noKalshiMid?' | no two-sided Kalshi quote '+w.noKalshiMid:'')+(w.noBookPrice?' | no DraftKings moneyline '+w.noBookPrice:''))
  const o=stats(w.offsets)
  if(o)out.push('Kalshi fetched_at minus book captured_at: median '+o.median.toFixed(1)+' s, min '+o.min.toFixed(1)+' s, max '+o.max.toFixed(1)+' s')
  const reasons=Object.entries(w.reasons).sort((a,b)=>b[1]-a[1])
  if(reasons.length)out.push('Unmatched/error reasons: '+reasons.map(([r,n])=>r+' ('+n+')').join('; '))
 }
 return out.join('\n')
}

if(process.argv[1]&&import.meta.url===new URL('file://'+fs.realpathSync(process.argv[1])).href){
 let log={}
 if(fs.existsSync(file))log=JSON.parse(fs.readFileSync(file,'utf8'))
 else console.error('No archive at '+file+'; reporting empty.')
 console.log(format(report(log)))
}
