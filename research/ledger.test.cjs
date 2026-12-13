const open=require('./ledger.cjs'),assert=require('node:assert/strict'),fs=require('node:fs')
const {planDeadlines,dispatchState}=require('../deadlines.js')
const dir=fs.mkdtempSync(require('node:path').join(require('node:os').tmpdir(),'qg10-'))
const file=dir+'/audit.db',now=Date.parse('2026-12-13T04:01:00Z')
let db=open(file),other=open(file)
for(const mode of ['crash','void','corrected','feedFailure','unknown','late','missed','duplicate','changed','normal']){
 const a={id:mode,k:'NBA',A:'away',H:'home',revision:'test',t:now,observed:now-1000000}
 const [b,c]=planDeadlines([a],now).batches,id=b.ids[0]
 if(mode==='missed'){assert.equal(db.claim(b,id,b.target+1,[a]),'missed');continue}
 assert.equal(db.claim(b,id,b.target,[a]),'reserved')
 assert.equal(other.claim(b,id,b.target,[a]),'alreadyLogged')
 if(mode!=='crash'){
  db.finish(id,'initial',b.target+(mode==='late'?30001:1),['feedFailure','unknown'].includes(mode)?mode:'syntheticPair')
  assert.throws(()=>db.finish(id,'initial',b.target+30002,'missing'))
 }
 db.close();db=open(file)
 const current=mode==='duplicate'?[a,a]:[{...a,void:mode==='void',corrected:mode==='corrected',H:mode==='changed'?'replacement':'home'}]
 assert.equal(db.claim(c,id,c.target,current),mode==='normal'?'reserved':['duplicate','void','corrected'].includes(mode)?'review':'noEligibleInitial')
}
other.close();db.close()
if(process.argv[2]){
 const rows=JSON.parse(fs.readFileSync(process.argv[2]))
 const {batches}=planDeadlines(rows,now)
 const replay=dir+'/replay.db'
 let volatile=0,repeat=0,n=0
 db=open(replay)
 for(const b of batches){
  for(const id of b.ids){
   assert.equal(db.claim(b,id,b.target,rows),'reserved')
   db.finish(id,b.phase,b.target+1,'syntheticPair')
   n++
  }
  db.close();db=open(replay)
  for(const id of b.ids){
   if(b.phase==='initial'&&dispatchState(b,id,b.target,new Set())==='due')volatile++
   if(db.claim(b,id,b.target,rows)==='reserved')repeat++
  }
 }
 assert.equal(repeat,0);assert.equal(db.history().length,n*2)
 console.log({volatile,repeat,n,batches:batches.length})
 db.close()
}
fs.rmSync(dir,{recursive:true})
