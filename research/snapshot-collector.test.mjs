// Offline end-to-end replay of observe.mjs against synthetic boards. No network.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import results from '../api/results.mjs'
import slate from '../api/slate.mjs'

const cwd=process.cwd(),tmp=fs.mkdtempSync(path.join(os.tmpdir(),'windows-'))
const original={fetch:global.fetch,now:Date.now,log:console.log,code:process.exitCode}
delete process.env.GITHUB_STEP_SUMMARY
process.chdir(tmp)
let checks=0,run=0
const eq=(a,b,msg)=>{assert.deepEqual(a,b,msg);checks++}
const M=60000
const ctDay=t=>new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Chicago'}).format(new Date(t)).replaceAll('-','')
const books=[{book:'DraftKings',home:-150,away:130,spread:-3,total:44.5}]
const model={x:1,y:2,p:.6,draw:0}

// boards: () => list of games visible to scope=windows at the current clock.
async function collector(clock,games,{league='TEST'}={}){
 Date.now=()=>clock
 console.log=()=>{}
 const urls=[]
 global.fetch=async url=>{
  urls.push(String(url))
  const u=new URL(url)
  if(!u.searchParams.has('league'))return Response.json({date:ctDay(clock),catalog:{[league]:'x'}})
  if(u.searchParams.get('history')==='1')return Response.json({date:ctDay(clock),models:Object.fromEntries(games(clock).map(g=>[g.id,model]))})
  return Response.json({date:ctDay(clock),now:clock,games:games(clock)})
 }
 await import('../observe.mjs?windows='+run++)
 process.exitCode=original.code
 return {archive:JSON.parse(fs.readFileSync('observations.json','utf8')),urls}
}
const game=(id,t,extra={})=>({id,state:'pre',t,h:'h'+id,a:'a'+id,H:'H',A:'A',books,...extra})

try{
 // 1. Game at 00:30 CT Dec 16; T-60 is 23:30 CT Dec 15 (previous CT day). Jittered runs.
 const t=Date.parse('2026-12-16T06:30:00Z')
 const pre=clock=>clock<t?[game('1',t)]:[game('1',t,{state:'in'})]
 let {archive,urls}=await collector(t-52*M,pre)
 eq(urls.some(u=>u.includes('scope=windows')),true,'collector asks slate for the next CT day')
 let row=archive['TEST-1']
 eq(row.windows.filter(w=>w.label!=='legacy').map(w=>w.label),['T-60'])
 eq(Math.round(row.windows.at(-1).minutes_to_start),52)
 eq(ctDay(row.windows.at(-1).captured_at),'20261215')
 eq(ctDay(row.t),'20261216')

 // Idempotent rerun inside the same window: archive unchanged.
 const snapshot=JSON.stringify(archive)
 ;({archive}=await collector(t-49*M,pre))
 eq(JSON.stringify(archive),snapshot,'rerun within T-60 window changes nothing')

 // Not due yet for T-15: no write.
 ;({archive}=await collector(t-20*M,pre))
 eq(JSON.stringify(archive),snapshot)

 // Late T-15 run at T-8, then T-5 at T-2.
 ;({archive}=await collector(t-8*M,pre))
 ;({archive}=await collector(t-2*M,pre))
 row=archive['TEST-1']
 eq(row.windows.map(w=>w.label),['T-60','T-15','T-5'])
 eq(row.windows.map(w=>Math.round(w.minutes_to_start)),[52,8,2])
 eq(row.latest.now,t-2*M)

 // After start: never captured, nothing changes.
 const beforeStart=JSON.stringify(archive)
 ;({archive}=await collector(t+1*M,pre))
 ;({archive}=await collector(t+30*M,pre))
 const windowsOnly=a=>JSON.stringify(Object.values(a).map(r=>[r.windows,r.snapshots,r.first,r.latest]))
 eq(windowsOnly(archive),windowsOnly(JSON.parse(beforeStart)),'no capture at or after start')
 eq(archive['TEST-1'].pending,'event missing','only settlement bookkeeping may change after start (mock has no ESPN events)')
 eq(row.windows.every(w=>w.captured_at<row.t),true)

 // 2. Migration: an existing legacy row keeps first/latest/snapshots and gains legacy windows.
 const t2=Date.parse('2026-12-17T01:00:00Z')
 const legacy={date:'20261216',k:'TEST',id:'2',h:'h2',a:'a2',H:'H',A:'A',t:t2,observed:t2-200*M,m:model,
  first:{now:t2-200*M,books},latest:{now:t2-100*M,books},snapshots:[{now:t2-200*M,books,sourceTimeVerified:false},{now:t2-100*M,books,sourceTimeVerified:false}]}
 fs.writeFileSync('observations.json',JSON.stringify({'TEST-2':legacy}))
 ;({archive}=await collector(t2-14*M,()=>[game('2',t2)]))
 row=archive['TEST-2']
 eq(row.first,legacy.first);eq(row.snapshots.slice(0,2),legacy.snapshots)
 eq(row.windows.map(w=>w.label),['legacy','legacy','T-15'])
 eq(row.latest.now,t2-14*M)

 // The migrated archive must still satisfy the append-only check in api/results.mjs.
 let accepted=false
 global.fetch=async()=>Response.json(archive)
 fs.writeFileSync('observations.json',JSON.stringify({'TEST-2':legacy}))
 await results({query:{}},{setHeader(k){if(k==='X-Linebook-Archive')accepted=true},json(){}})
 eq(accepted,true,'results API accepts migrated + labeled archive')

 // 3. Postponed game: schedule moved after the row was saved -> review, no window snapshot.
 const moved={...legacy,id:'3',h:'h3',a:'a3'}
 fs.writeFileSync('observations.json',JSON.stringify({'TEST-3':moved}))
 ;({archive}=await collector(t2-14*M,()=>[game('3',t2+86400000)]))
 eq(archive['TEST-3'].review,true)
 eq((archive['TEST-3'].windows||[]).some(w=>w.label!=='legacy'),false)
 fs.writeFileSync('observations.json','{}')
 ;({archive}=await collector(t2-14*M,()=>[game('4',t2,{label:'Postponed'})]))
 eq(archive['TEST-4']?.windows?.some(w=>w.label!=='legacy')??false,false,'postponed listing not snapshotted')

 // 4. Real archive migration keeps every legacy field and results API accepts it.
 const real=JSON.parse(fs.readFileSync(path.join(cwd,'observations.json'),'utf8'))
 fs.writeFileSync('observations.json',JSON.stringify(real))
 ;({archive}=await collector(Date.parse('2026-12-14T18:00:00Z'),()=>[]))
 eq(Object.keys(archive).length,Object.keys(real).length)
 eq(Object.values(archive).every(r=>Array.isArray(r.windows)),true)
 accepted=false
 fs.writeFileSync('observations.json',JSON.stringify(real))
 global.fetch=async()=>Response.json(archive)
 await results({query:{}},{setHeader(k){if(k==='X-Linebook-Archive')accepted=true},json(){}})
 eq(accepted,true,'results API accepts migrated real archive')

 // 5. Slate scope=windows exposes the next CT day; default board stays today only.
 const now=Date.parse('2026-12-16T05:40:00Z') // 23:40 CT Dec 15
 Date.now=()=>now
 const ev=(id,iso)=>({id,competitions:[{id,date:iso,status:{type:{state:'pre'}},competitors:['home','away'].map(homeAway=>({id:homeAway+id,homeAway,team:{}}))}]})
 global.fetch=async url=>{
  if(String(url).includes('/scoreboard')){
   const d=new URL(url).searchParams.get('dates')
   return {ok:true,json:async()=>({events:d==='20261215'?[ev('10','2026-12-16T02:00:00Z')]:d==='20261216'?[ev('11','2026-12-16T06:30:00Z'),ev('12','2026-12-16T20:00:00Z')]:[]})}
  }
  return {ok:true,json:async()=>({items:[]})}
 }
 let out
 await slate({query:{league:'NBA'}},{setHeader(){},json(x){out=x}})
 eq(out.games.map(g=>g.id),['10'],'default board unchanged: today CT only')
 await slate({query:{league:'NBA',scope:'windows'}},{setHeader(){},json(x){out=x}})
 eq(out.games.map(g=>g.id).sort(),['10','11','12'],'windows scope adds next CT day')
 original.log(checks+' collector window checks passed')
}finally{
 process.chdir(cwd)
 fs.rmSync(tmp,{recursive:true,force:true})
 global.fetch=original.fetch
 Date.now=original.now
 console.log=original.log
 process.exitCode=original.code
}
