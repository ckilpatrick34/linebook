// Offline end-to-end replay of observe.mjs with Kalshi quote logging. Mocked fetch only.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

const cwd=process.cwd(),tmp=fs.mkdtempSync(path.join(os.tmpdir(),'kalshi-'))
const original={fetch:global.fetch,now:Date.now,log:console.log,code:process.exitCode}
delete process.env.GITHUB_STEP_SUMMARY
process.chdir(tmp)
let checks=0,run=0
const eq=(a,b,msg)=>{assert.deepEqual(a,b,msg);checks++}
const ok=(c,msg)=>{assert.ok(c,msg);checks++}
const M=60000
const ctDay=t=>new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Chicago'}).format(new Date(t)).replaceAll('-','')
const books=[{book:'DraftKings',home:-150,away:130,spread:-3,total:44.5}]
const model={x:1,y:2,p:.6,draw:0}
const rec=JSON.parse(fs.readFileSync(path.join(cwd,'research/fixtures/kalshi/events-2026-12-14.json'),'utf8')).series

// Two NBA games from the recorded slate, renamed ids kept.
const bkn={id:'401910105',state:'pre',t:Date.parse('2026-12-15T00:00:00Z'),h:'8',a:'17',H:'Detroit Pistons',A:'Brooklyn Nets',books}
const tor={id:'401910104',state:'pre',t:Date.parse('2026-12-15T00:00:00Z'),h:'30',a:'28',H:'Charlotte Hornets',A:'Toronto Raptors',books}

// kalshi: 'ok' | 'http500' | 'throw'
async function collector(clock,games,kalshi='ok',league='NBA'){
 Date.now=()=>clock
 console.log=()=>{}
 const urls=[]
 global.fetch=async url=>{
  const s=String(url);urls.push(s)
  if(s.startsWith('https://api.elections.kalshi.com/')){
   if(kalshi==='throw')throw Error('kalshi down')
   if(kalshi==='http500')return new Response('err',{status:500})
   const series=new URL(s).searchParams.get('series_ticker')
   return Response.json({events:rec[series]||[],cursor:''},{headers:{date:'Mon, 14 Dec 2026 23:05:00 GMT'}})
  }
  const u=new URL(s)
  if(!u.searchParams.has('league'))return Response.json({date:ctDay(clock),catalog:{[league]:'basketball/nba'}})
  if(u.searchParams.get('history')==='1')return Response.json({date:ctDay(clock),models:Object.fromEntries(games(clock).map(g=>[g.id,model]))})
  return Response.json({date:ctDay(clock),now:clock,games:games(clock)})
 }
 await import('../observe.mjs?kalshi='+run++)
 process.exitCode=original.code
 Date.now=()=>clock
 return {archive:JSON.parse(fs.readFileSync('observations.json','utf8')),urls}
}
const kalshiCalls=urls=>urls.filter(u=>u.includes('kalshi.com'))

try{
 const t=bkn.t
 const pre=clock=>clock<t?[bkn,tor].map(g=>({...g})): [bkn,tor].map(g=>({...g,state:'in'}))

 // 1. Nothing due (T-90): no Kalshi request at all.
 let {archive,urls}=await collector(t-90*M,pre)
 eq(kalshiCalls(urls).length,0,'no Kalshi fetch when no window is due')
 eq(Object.values(archive).every(r=>!(r.windows||[]).some(w=>w.label!=='legacy')),true,'no window snapshot at T-90')

 // 2. T-60 due: one batched Kalshi request for the league, quotes attached to both games.
 ;({archive,urls}=await collector(t-50*M,pre))
 eq(kalshiCalls(urls).length,1,'one Kalshi request per league per run')
 ok(/series_ticker=KXNBAGAME/.test(kalshiCalls(urls)[0])&&/with_nested_markets=true/.test(kalshiCalls(urls)[0]))
 let w=archive['NBA-'+bkn.id].windows.find(x=>x.label==='T-60')
 eq(w.kalshi.status,'matched');eq(w.kalshi.event_ticker,'KXNBAGAME-26DEC14BKNDET')
 eq(w.kalshi.home.team,'Detroit');eq(w.kalshi.away.team,'Brooklyn')
 eq(w.kalshi.home.yes_bid,75);eq(w.kalshi.home.yes_ask,76)
 eq(w.kalshi.fetched_at,t-50*M);eq(w.captured_at,t-50*M)
 eq(w.kalshi.response_date,'Mon, 14 Dec 2026 23:05:00 GMT')
 ok(w.kalshi.fetched_at<t&&w.captured_at<t,'both timestamps pregame')
 eq(w.books,books,'book snapshot unchanged by Kalshi logging')
 eq(archive['NBA-'+tor.id].windows.find(x=>x.label==='T-60').kalshi.event_ticker,'KXNBAGAME-26DEC14TORCHA')

 // 3. Idempotent rerun in the same window: no write, no Kalshi request.
 const snap=JSON.stringify(archive)
 ;({archive,urls}=await collector(t-45*M,pre))
 eq(JSON.stringify(archive),snap,'rerun inside T-60 changes nothing')
 eq(kalshiCalls(urls).length,0,'rerun inside a recorded window does not call Kalshi')

 // 4. T-15 with Kalshi HTTP 500: book snapshot saved, kalshi error recorded.
 ;({archive}=await collector(t-12*M,pre,'http500'))
 w=archive['NBA-'+bkn.id].windows.find(x=>x.label==='T-15')
 eq(w.books,books);eq(w.kalshi.status,'error');eq(w.kalshi.reason,'HTTP 500')
 eq(archive['NBA-'+bkn.id].windows.find(x=>x.label==='T-60').kalshi.status,'matched','earlier window untouched')

 // 5. T-5 with Kalshi throwing: book snapshot saved, kalshi error recorded.
 ;({archive}=await collector(t-3*M,pre,'throw'))
 w=archive['NBA-'+bkn.id].windows.find(x=>x.label==='T-5')
 eq(w.books,books);eq(w.kalshi.status,'error')
 eq(archive['NBA-'+bkn.id].windows.map(x=>x.label),['T-60','T-15','T-5'])

 // 6. After start nothing is captured.
 const before=JSON.stringify(Object.values(archive).map(r=>r.windows))
 ;({archive,urls}=await collector(t+2*M,pre))
 eq(JSON.stringify(Object.values(archive).map(r=>r.windows)),before)
 eq(kalshiCalls(urls).length,0)

 // 8. Existing window with kalshi null (recorded before this change) is not backfilled later.
 fs.writeFileSync('observations.json',JSON.stringify({['NBA-'+bkn.id]:{date:'20261214',k:'NBA',id:bkn.id,h:bkn.h,a:bkn.a,H:bkn.H,A:bkn.A,t,observed:t-55*M,m:model,
  windows:[{label:'T-60',now:t-55*M,captured_at:t-55*M,minutes_to_start:55,books,boardReceived:null,source:'ESPN/DraftKings',sourceTimeVerified:false,kalshi:null}]}}))
 ;({archive,urls}=await collector(t-40*M,()=>[{...bkn}]))
 eq(archive['NBA-'+bkn.id].windows[0].kalshi,null,'old window left as logged')
 eq(kalshiCalls(urls).length,0)

 // 9. League without a Kalshi series: unmatched, no fetch.
 fs.writeFileSync('observations.json','{}')
 ;({archive,urls}=await collector(t-40*M,()=>[{...bkn}],'ok','NRL'))
 eq(archive['NRL-'+bkn.id].windows[0].kalshi.status,'unmatched')
 eq(kalshiCalls(urls).length,0)

 original.log(checks+' Kalshi collector checks passed')
}finally{
 process.chdir(cwd)
 fs.rmSync(tmp,{recursive:true,force:true})
 global.fetch=original.fetch
 Date.now=original.now
 console.log=original.log
 process.exitCode=original.code
}
