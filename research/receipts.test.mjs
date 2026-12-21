// Run in an isolated directory. Optional arguments are archived public slate responses.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import results from '../api/results.mjs'
import plan from '../deadlines.js'
const boards=process.argv.slice(2).map(p=>JSON.parse(fs.readFileSync(p)))
const cwd=process.cwd(),tmp=fs.mkdtempSync(path.join(os.tmpdir(),'receipt-'))
const original={fetch,now:Date.now,log:console.log,code:process.exitCode}
delete process.env.GITHUB_STEP_SUMMARY
process.chdir(tmp)
let run=0
async function replay(board,delay,outage=false,league="TEST",forecastKey,missing=false){
 const dispositions=[],receipts=[],date=board.date
 let clock=board.now
 Date.now=()=>clock
 console.log=line=>{if(line.startsWith('LB_DISPOSITION '))dispositions.push(JSON.parse(line.slice(15)));if(line.startsWith('LB_RECEIPT '))receipts.push(JSON.parse(line.slice(11)))}
 global.fetch=async url=>{
  if(url.includes('history')){
   assert.equal(receipts.length,board.games.filter(g=>g.state==='pre'&&g.t>clock+300000).length)
   clock+=delay
   if(outage)throw Error('offline')
   return Response.json({date,models:missing?{}:{1:{forecastKey,x:1,y:2,p:.6,draw:0}}})
  }
  return Response.json(url.includes('?')?board:{date,catalog:{[league]:'test'}})
 }
 fs.writeFileSync('observations.json','{}')
 await import('../observe.mjs?test='+run++)
 assert.equal(process.exitCode,outage&&receipts.length?1:original.code)
 process.exitCode=original.code
 assert.equal(dispositions.length,receipts.length)
 dispositions.forEach((d,i)=>{
  assert.equal(d.index,i)
  assert.equal(d.receiptHash,receipts[i].hash)
  assert.equal(d.boardReceived,receipts[i].boardReceived)
  if(outage)assert.equal(d.status,'historyUnavailable')
 })
 return {receipts,dispositions,archive:JSON.parse(fs.readFileSync('observations.json'))}
}
try{
 const t=1800000000000,cut=t-900000
 const game={id:'1',state:'pre',t,h:'a',a:'b',books:[{book:'Example',home:110,away:-120}]}
 const b={date:'20270115',now:cut-60000,games:[game]}
 async function screen(archive,next=archive){
  global.fetch=async()=>Response.json(next)
  let rows,accepted=false
  await results({query:{audit:'collection'}},{setHeader(k){if(k==='X-Linebook-Archive')accepted=true},json(x){rows=x}})
  assert.equal(accepted,archive===next)
  return rows[0]
 }
 const tagged=await replay({...b,quotePolicy:'exclude-close-v1.1'},50000)
 const stamp=tagged.receipts[0],row=tagged.archive['TEST-1']
 assert.equal(tagged.dispositions[0].status,'pricedReceipt')
 assert.deepEqual(row.first.books,game.books)
 assert.equal(row.historyReceived,b.now+50000)
 assert.equal(row.historyHash,tagged.dispositions[0].historyHash)
 assert.match(row.historyHash,/^[a-f0-9]{64}$/)
 assert.equal((await replay(b,1,false,'TEST',undefined,true)).dispositions[0].status,'missingModel')
 assert.equal((await replay(b,-1)).dispositions[0].status,'clockRegression')
 assert.equal((await replay(b,700000)).dispositions[0].status,'expired')
 assert.deepEqual((await replay({...b,games:[game,game]},1)).dispositions.map(x=>x.status),['duplicate','duplicate'])
 assert.equal(stamp.hashVersion,2)
 for(const sample of [row.first,row.latest,...row.snapshots]){
  assert.equal(sample.quotePolicy,'exclude-close-v1.1')
  assert.equal(sample.receiptHash,stamp.hash)
  assert.equal(sample.sourceTimeVerified,false)
 }
 assert.equal((await screen(tagged.archive)).screens[1].verified,false)
 const {archive,receipts}=await replay(b,50000)
 assert.equal(receipts[0].status,'unknown')
 assert.equal(receipts[0].quotePolicy,null)
 assert.notEqual(stamp.hash,receipts[0].hash)
 assert.deepEqual(archive['TEST-1'].receipts,receipts)
 const r=await screen(archive)
 assert.equal(r.observed,cut-10000)
 assert.equal(r.screens[1].received,b.now)
 assert.equal(r.screens[1].verified,false)
 assert.equal(plan.planDeadlines([r],cut).events[0].snapshot,'few')
 const changed=structuredClone(archive)
 changed['TEST-1'].receipts=[]
 await screen(archive,changed)
 const recovered=structuredClone(archive)
 recovered['TEST-1'].recovery=[{status:'empty'}]
 fs.writeFileSync('observations.json',JSON.stringify(recovered))
 await screen(recovered,archive)
 for(const [now,delay] of [[b.now-1,50000],[b.now,60001]]){
  const a=await replay({...b,now},delay)
  assert.equal((await screen(a.archive)).screens[1].received,null)
 }
 assert.deepEqual((await replay({...b,games:[game,game]},1)).archive,{})
 assert.equal((await replay(b,1,true)).receipts.length,1)
 const empty=await replay({...b,games:[{...game,books:[],oddsRequest:{status:'capped'}}]},1)
 assert.equal(empty.archive['TEST-1'].receipts[0].status,'capped')
 for(const k of ['NCAAM','NCAAW','NCAAF']){
  const tagged={...b,now:t-10800000,games:[{...game,forecastKey:'new'}]}
  for(const key of [undefined,'old','new']){
   const result=await replay(tagged,1,false,k,key)
   assert.equal(Object.keys(result.archive).length,key==='new'?1:0)
   assert.equal(result.receipts.length,1)
   assert.equal(result.dispositions[0].status,key==='new'?'pricedReceipt':'modelMismatch')
  }
 }
 let count=0
 for(const board of boards){
  const a=await replay(board,1,true)
  assert.deepEqual(a.archive,{})
  assert.equal(a.receipts.length,board.games.filter(g=>g.state==='pre'&&g.t>board.now+300000).length)
  count+=a.receipts.length
 }
 original.log('Receipt checks passed. Additional outage replay events:',count)
}finally{
 process.chdir(cwd)
 fs.rmSync(tmp,{recursive:true,force:true})
 global.fetch=original.fetch
 Date.now=original.now
 console.log=original.log
 process.exitCode=original.code
}
