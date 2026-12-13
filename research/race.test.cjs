// node research/race.test.cjs on Linux. Synthetic events only.
const {fork}=require('node:child_process')
const {once}=require('node:events')
const fs=require('node:fs'),os=require('node:os'),path=require('node:path')
const assert=require('node:assert/strict')
const open=require('./ledger.cjs')
function fixture(k){
 const rows=[{k,id:'1',A:'A',H:'H',revision:'test',t:2000000,observed:1}]
 const [a,b]=require('../deadlines').planDeadlines(rows,2000000).batches
 return {rows,a,b,id:a.ids[0]}
}
if(process.send){
 const {rows,a,id}=fixture(process.argv[3]),db=open(process.argv[2])
 process.on('message',cmd=>{
  if(cmd==='claim')process.send(db.claim(a,id,a.target,rows))
  else{
   try{db.finish(id,'initial',a.target+1,'syntheticPair');process.send('saved')}
   catch(e){process.send(e.message)}
  }
 })
 process.send('ready')
}else main().catch(e=>{console.error(e);process.exitCode=1})
async function main(){
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'qg11-'))
 const receive=async w=>(await once(w,'message',{signal:AbortSignal.timeout(10000)}))[0]
 const request=(w,cmd)=>{const p=receive(w);w.send(cmd);return p}
 try{
 for(const k of ['NBA','NCAAF','NCAAM','NCAAW']){
  const file=path.join(dir,k),{rows,a,b,id}=fixture(k)
  const complete=k==='NBA'||k==='NCAAM'
  const workers=Array.from({length:4},()=>fork(__filename,[file,k]))
  try{
   await Promise.all(workers.map(receive))
   const results=await Promise.all(workers.map(w=>request(w,'claim')))
   assert.deepEqual(results.slice().sort(),['alreadyLogged','alreadyLogged','alreadyLogged','reserved'])
   const winner=workers[results.indexOf('reserved')]
   for(const w of workers)if(w!==winner)assert.equal(await request(w,'finish'),'not claim owner')
   if(complete)assert.equal(await request(winner,'finish'),'saved')
   const exit=once(winner,'exit')
   winner.kill('SIGKILL')
   assert.equal((await exit)[1],'SIGKILL')
   const db=open(file)
   assert.equal(db.history().length,complete?2:1)
   assert.equal(db.claim(a,id,a.target,rows),'alreadyLogged')
   assert.throws(()=>db.finish(id,'initial',a.target+2,'missing'),/not claim owner/)
   assert.equal(db.claim(b,id,b.target,rows),complete?'reserved':'noEligibleInitial')
   db.close()
   console.log(k,complete?'result retained':'unknown blocked')
  }finally{for(const w of workers)if(!w.killed)w.kill()}
 }
 }finally{fs.rmSync(dir,{recursive:true,force:true})}
}
