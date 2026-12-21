import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import assert from 'node:assert/strict'
const root=process.cwd(),dir=fs.mkdtempSync(path.join(os.tmpdir(),'settle-'))
const date='20261220',t=Date.parse('2026-12-20T11:00:00-06:00'),k='NCAAW'
const base={k,id:'1',a:'10',h:'20',date,t,observed:t-3600000}
function event(r){
 return {id:r.id,competitions:[{id:r.id,date:new Date(r.t).toISOString(),status:{type:{name:'STATUS_FINAL',completed:true}},competitors:[{homeAway:'home',id:r.h,score:'71'},{homeAway:'away',id:r.a,score:'62'}]}]}
}
const valid=event(base),swap=event({...base,h:'10',a:'20'})
let run=0
async function replay(rows,events){
 fs.writeFileSync('observations.json',JSON.stringify(rows))
 global.fetch=async url=>({ok:events!==null||!url.includes('scoreboard'),status:503,json:async()=>url.includes('scoreboard')?{events}:url.includes('?')?{date,games:[]}:{date,catalog:{NCAAW:'basketball/womens-college-basketball',NCAAM:'basketball/mens-college-basketball'}}})
 await import('../observe.mjs?settle='+run++)
 return JSON.parse(fs.readFileSync('observations.json'))
}
const one=async(events,row=base)=>(await replay({r:row},events)).r
const now=Date.now,fetch0=global.fetch
try{
 process.chdir(dir)
 Date.now=()=>t+7200000
 if(process.env.QG85_INPUT){
  const read=f=>JSON.parse(fs.readFileSync(path.join(process.env.QG85_INPUT,f)))
  const rows=read('college.json'),events=['NCAAM','NCAAW'].flatMap(l=>read('15-'+l+'-slot-a.raw').games.map(event))
  const result=Object.values(await replay(rows,events))
  assert.equal(result.filter(x=>x.final).length,13)
  assert.deepEqual(result.filter(x=>x.review&&!x.final).map(x=>x.id).sort(),['401927051','401929639'])
 }
 const clean=await one([valid,valid])
 assert.deepEqual(clean.final,[62,71])
 const changed=structuredClone(valid)
 changed.competitions[0].competitors[0].score='72'
 const corrected=await one([changed],clean)
 assert.deepEqual(corrected.settlements.map(s=>s.prior),[null,[62,71]])
 assert.deepEqual(corrected.final,[62,72])
 assert.equal((await one([changed],corrected)).settlements.length,2)
 const previous=process.exitCode
 assert.equal((await one(null)).pending,'feed error')
 assert.equal(process.exitCode,1)
 process.exitCode=previous
 assert.equal((await one([])).pending,'event missing')
 for(const [a,h,shift,teams] of [['20','10',0,'reversed'],['10','20',60000,'same'],['20','10',60000,'reversed'],['10','30',0,'changed'],['10','10',0,'invalid']]){
  const changedEvent=event({...base,a,h,t:t+shift})
  const row=await one([changedEvent,changedEvent],clean)
  assert.ok(row.review)
  assert.deepEqual(row.final,clean.final)
  assert.deepEqual(row.settlements,clean.settlements)
  const [change]=row.identityChanges
  assert.deepEqual([change.teams,change.phase,change.deltaMs,change.received],[teams,'settlement',shift,Date.now()])
  assert.match(change.hash,/^[a-f0-9]{64}$/)
  assert.deepEqual((await one([valid],row)).identityChanges,row.identityChanges)
 }
 assert.equal((await one([swap])).review,true)
 const reversed=structuredClone(valid)
 reversed.competitions[0].competitors.reverse()
 reversed.competitions[0].date='2026-12-20T11:00:00-06:00'
 assert.deepEqual((await one([valid,reversed])).final,clean.final)
 const disputed=await one([changed,valid],clean)
 assert.ok(disputed.review)
 assert.deepEqual(disputed.settlements,clean.settlements)
 for(const batch of [[swap,valid],[valid,swap],[changed,valid]]){
  const row=await one(batch)
  assert.ok(row.review&&!row.final,'conflicting duplicate settled')
 }
 for(const alter of [c=>c.id='2',c=>c.competitors.push(c.competitors[0]),c=>c.date='2026-12-20T17:01Z',c=>c.status.type.name='STATUS_CANCELED',c=>c.competitors[0].score=false,c=>c.competitors[1].score=null]){
  const bad=structuredClone(valid)
  alter(bad.competitions[0])
  assert.ok(!(await one([bad])).final)
 }
}finally{
 process.chdir(root)
 Date.now=now
 global.fetch=fetch0
 fs.rmSync(dir,{recursive:true,force:true})
}
