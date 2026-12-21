import {recover} from './recovery.mjs'
import {recheck} from './recheck.mjs'
const capped=[],checks=[]
let winners=0
import {collegeSchedule} from './college-schedule.mjs'
// Immutable first-observed pregame projections, latest pregame line and later finals.
import {createHash} from 'node:crypto'
import fs from 'node:fs'
import assert from 'node:assert/strict'
const file='observations.json',log=fs.existsSync(file)?JSON.parse(fs.readFileSync(file,'utf8')):{},base='https://linebook-nine.vercel.app/api/slate'
async function read(url){const r=await fetch(url,{signal:AbortSignal.timeout(35000)});if(!r.ok)throw Error('HTTP '+r.status);return r.json()}
const {catalog,date}=await read(base),queue=Object.keys(catalog),errors=[]
let games=0,priced=0,projected=0
// Keep the first conflicting observation separate from prices and grades.
function flagChange(row,phase,{a,h,t,forecastKey},received){
 if(row.review)return
 row.review=true
 const teams=!a||!h||a===h?'invalid':
  a===row.a&&h===row.h?'same':a===row.h&&h===row.a?'reversed':'changed'
 const deltaMs=Number.isSafeInteger(t)&&Number.isSafeInteger(row.t)?t-row.t:null
 const event={k:row.k,id:row.id,phase,received,teams,deltaMs,sourceTime:null,
  forecastKeyChanged:phase==='board'&&row.m?.forecastKey?row.m.forecastKey!==forecastKey:null,
  previous:[row.a,row.h,row.t],current:[a,h,t],revision:process.env.GITHUB_SHA??null}
 event.hash=createHash('sha256').update(JSON.stringify(event)).digest('hex')
 ;(row.identityChanges??=[]).push(event)
 console.log('LB_IDENTITY_CHANGE '+JSON.stringify(event))
}
async function worker(){while(queue.length){const k=queue.shift();try{
 const url=base+'?league='+encodeURIComponent(k),board=await read(url),boardReceived=Date.now();assert.equal(board.date,date)
 const active=board.games.filter(g=>g.state==='pre'&&g.t>boardReceived+300000)
 games+=board.games.length
 const ids=new Set(),duplicates=new Set(),receipts=new Map()
 for(const g of active){
  const id=String(g.id)
  if(ids.has(id))duplicates.add(id)
  ids.add(id)
 }
 for(const g of active){
  const q=g.oddsRequest||{}
  // Use the returned policy even when a cached board predates this collector.
  const quotePolicy=typeof board.quotePolicy==='string'&&board.quotePolicy.trim()?board.quotePolicy:null
  const receipt={quotePolicy,hashVersion:2,k,id:g.id,t:g.t,boardReceived,generated:board.now??null,
   revision:process.env.GITHUB_SHA??null,duplicate:duplicates.has(String(g.id)),
   winnerReason:q.winnerReason??null,
   status:q.status??'unknown',requested:q.requested??null,received:q.received??null,
   finished:q.finished??null,http:q.http??null,complete:q.complete??null,sourceTime:null,
   hash:createHash('sha256').update(JSON.stringify([k,board.date,board.now,quotePolicy,g])).digest('hex')}
  console.log('LB_RECEIPT '+JSON.stringify(receipt))
  receipts.set(g,receipt)
 }
 if(active.length){
 const outcomes=new Map()
 let historyReceived=null,historyHash=null,failure='historyUnavailable'
 try{
 const hist=await read(url+'&history=1')
 historyReceived=Date.now()
 historyHash=createHash('sha256').update(JSON.stringify(hist)).digest('hex')
 failure='historyDateMismatch'
 assert.equal(hist.date,date)
 failure='processingInterrupted'
 for(const g of active){const receipt=receipts.get(g),m=hist.models[g.id],now=Date.now();
 const skip=receipt.duplicate?'duplicate':!m?'missingModel':now<boardReceived?'clockRegression':g.t<=now+300000?'expired':null
 if(skip){outcomes.set(g,skip);continue}
 if(['NCAAM','NCAAW','NCAAF'].includes(k)&&(!g.forecastKey||m.forecastKey!==g.forecastKey)){
  outcomes.set(g,'modelMismatch')
  console.log('LB_MODEL_MISMATCH '+JSON.stringify({k,id:g.id,t:g.t}))
  continue
 }
 assert.ok(m.x>=0&&m.y>=0&&m.p>=0&&m.p+m.draw<=1.00001)
 const id=k+'-'+g.id,books=g.books.filter(b=>b.total!=null||b.spread!=null||Math.abs(b.home)>=100)
 projected++;if(books.length)priced++;if(receipt.complete>0)winners++
 log[id]??={date,k,id:g.id,h:g.h,a:g.a,H:g.H,A:g.A,t:g.t,observed:now,m,historyReceived,historyHash,revision:process.env.GITHUB_SHA}
 const row=log[id];if(row.t!==g.t||row.h!==g.h||row.a!==g.a||(row.m?.forecastKey&&row.m.forecastKey!==g.forecastKey)){flagChange(row,'board',g,boardReceived);outcomes.set(g,'archiveMismatch');continue}
 const attempts=row.receipts??=[]
 attempts.push(receipt)
 checks.push(row)
 if(['NCAAM','NCAAW'].includes(k)&&receipt.status==='capped'&&receipt.complete===0&&!row.review&&!row.final)capped.push(row)
 if(books.length){
 const snapshots=row.snapshots??=[]
 const sample={now,boardReceived,books,sourceTimeVerified:false,
  quotePolicy:receipt.quotePolicy,receiptHash:receipt.hash}
 if(!snapshots.some(s=>s.now===now))snapshots.push(sample)
 row.first??=sample;row.latest=sample}
 outcomes.set(g,books.length?'pricedReceipt':'unpricedReceipt')
 }
 }finally{
  // Emit even if history failed before any projection could be stored.
  for(const [index,g] of active.entries()){
   const receipt=receipts.get(g)
   console.log('LB_DISPOSITION '+JSON.stringify({k,id:g.id,index,boardReceived,
    receiptHash:receipt.hash,historyReceived,historyHash,status:outcomes.get(g)??failure}))
  }
 }
 }
 }catch(e){errors.push(k+' collection '+e.message)}
 // Prior dates must settle even when today's projections fail.
 const due=Object.values(log).filter(r=>r.k===k&&!r.review&&r.t<Date.now()&&(!r.final||Date.now()-r.t<4*86400000))
 const dates=[...new Set(due.map(r=>r.date))].sort().reverse().slice(0,10)
 for(const d of dates){
 const batch=due.filter(r=>r.date===d)
 try{
 const extra={NCAAM:50,NCAAW:50,NCAABaseball:50}[k]
 const events=new Map(),conflicts=new Set()
 // Overlapping date feeds may repeat a game. Never let arrival order choose its grade.
 function remember(event,received){
  const id=String(event.id),c=event.competitions?.[0]
  const sides=c?.competitors
  if(event.competitions?.length!==1||String(c?.id)!==id||
     !Array.isArray(sides)||sides.length!==2||
     !['away','home'].every(side=>sides.some(team=>team?.homeAway===side))){
   conflicts.add(id)
   return
  }
  const signature=JSON.stringify([Date.parse(c.date),c.status?.type?.completed,c.status?.type?.name,
   ...['away','home'].map(side=>{
    const team=sides.find(team=>team.homeAway===side)
    return [team.id,team.score]
   })])
  if(events.has(id)&&events.get(id).signature!==signature)conflicts.add(id)
  events.set(id,{c,signature,received:events.get(id)?.received??received})
 }
 const utcDates=new Set([d,...batch.map(r=>new Date(r.t).toISOString().slice(0,10).replaceAll('-',''))])
 if(k==='NCAAF'){
 const schedule=await collegeSchedule(d,d,read),assembled=Date.now()
 for(const event of schedule)remember(event,assembled)
 }else for(const dt of utcDates){
 const result=await read('https://site.api.espn.com/apis/site/v2/sports/'+catalog[k]+'/scoreboard?limit=400&dates='+dt+(extra?'&groups='+extra:''))
 const received=Date.now()
 for(const event of result.events||[])remember(event,received)
 }
 for(const row of batch){
 if(conflicts.has(String(row.id))){row.review=true;row.pending='ambiguous settlement event';continue}
 const c=events.get(String(row.id))?.c
 if(!c){if(!row.final)row.pending='event missing';continue}
 const pair=['away','home'].map(side=>c.competitors?.find(t=>t.homeAway===side))
 if(String(pair[0]?.id)!==String(row.a)||String(pair[1]?.id)!==String(row.h)||Date.parse(c.date)!==row.t){flagChange(row,'settlement',{a:pair[0]?.id,h:pair[1]?.id,t:Date.parse(c.date)},events.get(String(row.id)).received);row.pending='identity or time changed';continue}
 if(/cancel|void|postpon|abandon|suspend|no.contest/i.test(c.status?.type?.name)){
  if(row.final||c.status.type.completed===true)row.review=true
  row.pending='settlement status requires review';continue
 }
 if(c.status?.type?.completed!==true){if(!row.final)row.pending=c.status?.type?.name||'not final';continue}
 const values=pair.map(t=>t.score)
 if(!values.every(v=>(typeof v==='number'||(typeof v==='string'&&/^\d+$/.test(v)))&&Number.isSafeInteger(+v)&&+v>=0)){if(row.final)row.review=true;row.pending='invalid score';continue}
 const final=values.map(Number)
 if(!row.final||String(row.final)!==String(final)){
 const audit=row.settlements??=[]
 audit.push({at:Date.now(),source:'ESPN',prior:row.final??null,final});row.final=final
 }
 delete row.pending
 }
 }catch(e){errors.push(k+' settlement '+d+' '+e.message);for(const r of batch)if(!r.final)r.pending='feed error'}
 }
}}
await Promise.all(Array.from({length:3},worker))
// Research only. Retain team counts, never names or medical details.
function summarize(team,received){
 const latest=new Map()
 for(const item of team?.injuries||[]){
  // Use a team-local identity for deduplication only. Never persist it.
  const athlete=item.athlete
  const id=athlete?.id||athlete?.uid||athlete?.displayName||athlete?.fullName||athlete?.links?.[0]?.href||(item.id?'report-'+item.id:null),t=Date.parse(item.date)
  if(!id||!Number.isFinite(t)||t>received||latest.get(id)?.t>=t)continue
  const flag=String(item.status||'').trim().toLowerCase()
  const group=['out','injured reserve','ir','suspended'].includes(flag)?'out':['day-to-day','questionable','doubtful','probable','day to day'].includes(flag)?'uncertain':'other'
  latest.set(id,{t,group})
 }
 if(!latest.size)return null
 const result={out:0,uncertain:0,other:0,lastReport:0}
 for(const {t,group} of latest.values()){result[group]++;result.lastReport=Math.max(t,result.lastReport)}
 return result
}
function capture(row,map,received){
 if(row.review||row.final||received<row.observed||received>row.t-900000)return false
 const a=map.get(String(row.a)),h=map.get(String(row.h))
 if(!a&&!h)return false
 const history=row.teamReports??=[]
 if(history.some(x=>x.received===received))return false
 history.push({source:'ESPN',received,away:a||null,home:h||null})
 return true
}
const example=summarize({injuries:[{athlete:{id:1},date:'2020-01-01',status:'Out'},{athlete:{id:1},date:'2020-01-02',status:'Questionable'},{athlete:{id:2},date:'2021-01-01',status:'Out'}]},Date.parse('2020-01-03'))
assert.equal(example.out,0);assert.equal(example.uncertain,1);assert.equal(summarize({},1),null)
assert.equal(summarize({injuries:[{athlete:{displayName:'fixture'},date:'2020-01-01',status:'Out'},{athlete:{displayName:'fixture'},date:'2020-01-01',status:'Out'}]},Date.parse('2020-01-02')).out,1)
const demo={t:1000000,observed:1,a:'1',h:'2'},mock=new Map([['1',example]])
assert.equal(capture(demo,mock,100001),false);assert.equal(capture(demo,mock,100000),true);assert.equal(capture(demo,mock,100000),false);assert.equal(demo.teamReports[0].home,null)
const availability=[]
await Promise.all(['NBA','WNBA','NFL','NHL','MLB'].map(async k=>{
 try{
 const batch=Object.values(log).filter(r=>r.k===k&&r.t>Date.now()+900000&&!r.final&&!r.review)
 if(!batch.length)return
 const feed=await read('https://site.api.espn.com/apis/site/v2/sports/'+catalog[k]+'/injuries?limit=1000')
 const received=Date.now(),map=new Map()
 for(const team of feed.injuries||[]){
 const id=team.id??team.team?.id,info=summarize(team,received)
 if(id!=null&&info)map.set(String(id),info)
 }
 if(!map.size||!batch.some(r=>map.has(String(r.a))||map.has(String(r.h)))){
 const first=feed.injuries?.[0],item=first?.injuries?.[0]
 availability.push(k+' schema '+JSON.stringify([Object.keys(feed),feed.injuries?.length,Object.keys(first||{}),Object.keys(item||{}),Object.keys(item?.athlete||{}),Boolean(item?.athlete?.id),Boolean(first?.id),Number.isFinite(Date.parse(item?.date))]))
 }
 const saved=batch.filter(r=>capture(r,map,received))
 availability.push(k+' availability: '+map.size+' team summaries, '+saved.length+' / '+batch.length+' events, '+saved.filter(r=>map.has(String(r.h))&&map.has(String(r.a))).length+' paired')
 }catch{availability.push(k+' availability unavailable')}
}))
async function exact(k,t,ms){
 const res=await fetch(base+'?league='+k+'&quoteStart='+t,{signal:AbortSignal.timeout(ms)})
 if(!res.ok)throw Error('HTTP '+res.status)
 return res.json()
}
await Promise.all([recover(capped,exact),recheck(checks,exact)])
fs.writeFileSync(file,JSON.stringify(log,null,1)+'\n')
const rows=Object.values(log).filter(r=>r.final&&!r.review&&r.first?.now<r.t),metrics=[]
for(const r of rows){const [x,y]=r.final,b=r.first.books.find(o=>Number.isFinite(o.spread)&&Number.isFinite(o.total)&&o.total>0);if(!b)continue
 metrics.push([Math.abs(y-x-r.m.y+r.m.x),Math.abs(y-x+b.spread),Math.abs(x+y-r.m.x-r.m.y),Math.abs(x+y-b.total)])}
const text=['# Forward test · '+date,games+' events / '+projected+' pregame models / '+priced+' priced (any market) / '+winners+' complete winners',metrics.length+' final games with paired market lines',...(metrics.length?['Margin MAE, market MAE, total MAE, market total MAE',metrics[0].map((_,i)=>(metrics.reduce((s,v)=>s+v[i],0)/metrics.length).toFixed(3)).join(' / ')]:['Awaiting paired finals']),'Saved finals '+Object.values(log).filter(r=>r.final&&!r.review).length+' / '+Object.keys(log).length,'Overdue '+Object.values(log).filter(r=>!r.final&&Date.now()-r.t>72*3600000).length,...availability,...errors].join('\n\n')
console.log(text);if(process.env.GITHUB_STEP_SUMMARY)fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY,text)
if(errors.length)process.exitCode=1
