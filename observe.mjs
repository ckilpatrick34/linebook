import {collegeSchedule} from './college-schedule.mjs'
import {LABELS,dueLabel,recordWindow,migrateRow} from './snapshots.mjs'
import {attachKalshi,fetchLeagueEvents,SERIES as KALSHI_SERIES} from './kalshi.mjs'
// Immutable first-observed pregame projections, latest pregame line and later finals.
import {createHash} from 'node:crypto'
import fs from 'node:fs'
import assert from 'node:assert/strict'
// Prefetch Kalshi events once per league; attachKalshi consumes the completed result.
async function fetchLeagueEventsSafe(k){try{const r=await fetchLeagueEvents(k);return r}catch(e){return {ok:false,error:e?.message||'fetch failed',events:[],timing:{fetched_at:Date.now()}}}}
const file='observations.json',log=fs.existsSync(file)?JSON.parse(fs.readFileSync(file,'utf8')):{},base='https://linebook-nine.vercel.app/api/slate'
// One frequent runner replaces the two fixed crons. Each run only writes a game when a
// T-60/T-15/T-5 window is due, so runs that find nothing due leave the archive unchanged.
for(const row of Object.values(log))migrateRow(row)
const captured={},kalshiCounts={matched:0,unmatched:0,error:0,late:0},kalshiJobs=[]
const ctDay=t=>new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Chicago'}).format(new Date(t)).replaceAll('-','')
async function read(url){const r=await fetch(url,{signal:AbortSignal.timeout(35000)});if(!r.ok)throw Error('HTTP '+r.status);return r.json()}
const {catalog,date}=await read(base),queue=Object.keys(catalog),errors=[]
let games=0,priced=0,projected=0
async function worker(){while(queue.length){const k=queue.shift()
 let kalshiJob=null,kalshiSaved=[],boardGames=[]
 try{
 const url=base+'?league='+encodeURIComponent(k)+'&scope=windows',board=await read(url),boardReceived=Date.now();assert.equal(board.date,date)
 // Receipts keep the original rule (more than 5 minutes before start) for audit continuity.
 const active=board.games.filter(g=>g.state==='pre'&&g.t>boardReceived+300000)
 // Snapshot candidates: pregame, not under review, inside a window not yet recorded for this game.
 const candidates=board.games.filter(g=>{
  const label=dueLabel(g,boardReceived);if(!label)return false
  const row=log[k+'-'+g.id]
  return !row||(!row.review&&!row.final&&row.t===g.t&&!(row.windows||[]).some(w=>w.label===label))
 })
 const watch=[...new Set([...active,...candidates])]
 // Kalshi: one batched public read per league, started only when a window is due, in parallel
 // with the history read so the Kalshi and book timestamps stay close. Never throws.
 boardGames=board.games
 kalshiJob=candidates.length&&KALSHI_SERIES[k]?fetchLeagueEventsSafe(k):null
 games+=board.games.length
 const ids=new Set(),duplicates=new Set(),receipts=new Map()
 for(const g of active){
  const id=String(g.id)
  if(ids.has(id))duplicates.add(id)
  ids.add(id)
 }
 for(const g of active){
  const q=g.oddsRequest||{}
  const receipt={k,id:g.id,t:g.t,boardReceived,generated:board.now??null,
   revision:process.env.GITHUB_SHA??null,duplicate:duplicates.has(String(g.id)),
   status:q.status??'unknown',requested:q.requested??null,received:q.received??null,
   finished:q.finished??null,http:q.http??null,complete:q.complete??null,sourceTime:null,
   hash:createHash('sha256').update(JSON.stringify([k,board.date,board.now,g])).digest('hex')}
  console.log('LB_RECEIPT '+JSON.stringify(receipt))
  receipts.set(g,receipt)
 }
 if(watch.length){const hist=await read(url+'&history=1');assert.equal(hist.date,date)
 for(const g of watch){const receipt=receipts.get(g),m=hist.models[g.id],now=Date.now();if(duplicates.has(String(g.id))||!m||now<boardReceived)continue
 assert.ok(m.x>=0&&m.y>=0&&m.p>=0&&m.p+m.draw<=1.00001)
 const id=k+'-'+g.id,books=g.books.filter(b=>b.total!=null||b.spread!=null||Math.abs(b.home)>=100)
 const legacyActive=!!receipt&&g.t>now+300000
 if(legacyActive){projected++;if(books.length)priced++}
 if(!log[id]&&!legacyActive&&!dueLabel(g,now))continue
 const created=!log[id]
 // Next-CT-day games are stored under their own Central date so settlement looks them up there.
 log[id]??={date:ctDay(g.t),k,id:g.id,h:g.h,a:g.a,H:g.H,A:g.A,t:g.t,observed:now,m,revision:process.env.GITHUB_SHA}
 const row=log[id];if(row.t!==g.t||row.h!==g.h||row.a!==g.a){row.review=true;continue}
 const saved=recordWindow(row,g,{books,boardReceived},now)
 // Frequent runs must not rewrite the archive when nothing is due: keep a receipt only
 // when the row is first saved or a window snapshot is written.
 if(receipt&&(created||saved))(row.receipts??=[]).push(receipt)
 if(saved){captured[saved.label]=(captured[saved.label]||0)+1;kalshiSaved.push({entry:saved,row,game:g})}
 }}
 }catch(e){errors.push(k+' collection '+e.message)}
 // Attach Kalshi quotes to the windows saved above, even if a later step of collection failed.
 // A Kalshi failure never blocks the book capture.
 if(kalshiSaved.length)kalshiJobs.push((async()=>{try{
  const pre=kalshiJob?await kalshiJob:null
  const c=await attachKalshi(k,kalshiSaved,boardGames,{prefetched:pre})
  for(const key of Object.keys(kalshiCounts))kalshiCounts[key]+=c[key]||0
 }catch(e){for(const x of kalshiSaved)if(x.entry.kalshi==null)x.entry.kalshi={status:'error',reason:String(e?.message||'kalshi failed').slice(0,120)};kalshiCounts.error+=kalshiSaved.length}})())
 // Prior dates must settle even when today's projections fail.
 const due=Object.values(log).filter(r=>r.k===k&&!r.review&&r.t<Date.now()&&(!r.final||Date.now()-r.t<4*86400000))
 const dates=[...new Set(due.map(r=>r.date))].sort().reverse().slice(0,10)
 for(const d of dates){
 const batch=due.filter(r=>r.date===d)
 try{
 const extra={NCAAM:50,NCAAW:50,NCAABaseball:50}[k]
 const events=new Map()
 const utcDates=new Set([d,...batch.map(r=>new Date(r.t).toISOString().slice(0,10).replaceAll('-',''))])
 if(k==='NCAAF'){
 for(const event of await collegeSchedule(d,d,read))events.set(String(event.id),event)
 }else for(const dt of utcDates){
 const result=await read('https://site.api.espn.com/apis/site/v2/sports/'+catalog[k]+'/scoreboard?limit=400&dates='+dt+(extra?'&groups='+extra:''))
 for(const event of result.events||[])events.set(String(event.id),event)
 }
 for(const row of batch){
 const c=events.get(String(row.id))?.competitions?.[0]
 if(!c){if(!row.final)row.pending='event missing';continue}
 const pair=['away','home'].map(side=>c.competitors?.find(t=>t.homeAway===side))
 if(String(pair[0]?.id)!==String(row.a)||String(pair[1]?.id)!==String(row.h)||Date.parse(c.date)!==row.t){row.review=true;row.pending='identity or time changed';continue}
 if(!c.status?.type?.completed){if(!row.final)row.pending=c.status?.type?.name||'not final';continue}
 const values=pair.map(t=>t.score)
 if(!values.every(v=>v!=null&&String(v).trim()!==''&&Number.isInteger(+v)&&+v>=0)){row.pending='invalid score';continue}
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
await Promise.all(kalshiJobs)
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
fs.writeFileSync(file,JSON.stringify(log,null,1)+'\n')
const rows=Object.values(log).filter(r=>r.final&&!r.review&&r.first?.now<r.t),metrics=[]
for(const r of rows){const [x,y]=r.final,b=r.first.books.find(o=>Number.isFinite(o.spread)&&Number.isFinite(o.total)&&o.total>0);if(!b)continue
 metrics.push([Math.abs(y-x-r.m.y+r.m.x),Math.abs(y-x+b.spread),Math.abs(x+y-r.m.x-r.m.y),Math.abs(x+y-b.total)])}
const text=['# Forward test · '+date,'Window snapshots this run: '+LABELS.map(l=>l+' '+(captured[l]||0)).join(', '),
 'Kalshi quotes this run: '+Object.entries(kalshiCounts).map(([s,n])=>s+' '+n).join(', '),games+' events / '+projected+' pregame models / '+priced+' priced',metrics.length+' final games with paired market lines',...(metrics.length?['Margin MAE, market MAE, total MAE, market total MAE',metrics[0].map((_,i)=>(metrics.reduce((s,v)=>s+v[i],0)/metrics.length).toFixed(3)).join(' / ')]:['Awaiting paired finals']),'Saved finals '+Object.values(log).filter(r=>r.final&&!r.review).length+' / '+Object.keys(log).length,'Overdue '+Object.values(log).filter(r=>!r.final&&Date.now()-r.t>72*3600000).length,...availability,...errors].join('\n\n')
console.log(text);if(process.env.GITHUB_STEP_SUMMARY)fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY,text)
if(errors.length)process.exitCode=1
