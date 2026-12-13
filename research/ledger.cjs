// QG-10. Dry-run claims only, Node 22.13+. No network or grading.
// Claims survive crashes. A missing receipt means unknown, never a retry.
const {DatabaseSync}=require('node:sqlite')
const {createHash}=require('node:crypto')
const {planDeadlines}=require('../deadlines.js')
function open(path){
 const db=new DatabaseSync(path)
 db.exec(`PRAGMA busy_timeout=5000; PRAGMA synchronous=FULL;
 CREATE TABLE IF NOT EXISTS history(
 id TEXT, phase TEXT, kind TEXT, target INTEGER, at INTEGER,
 fingerprint TEXT, reason TEXT, PRIMARY KEY(id,phase,kind)) STRICT;
 CREATE TRIGGER IF NOT EXISTS immutable BEFORE UPDATE ON history BEGIN SELECT RAISE(ABORT,'immutable'); END;
 CREATE TRIGGER IF NOT EXISTS permanent BEFORE DELETE ON history BEGIN SELECT RAISE(ABORT,'immutable'); END;`)
 const get=db.prepare('SELECT * FROM history WHERE id=? AND phase=? AND kind=?')
 const put=db.prepare('INSERT INTO history VALUES (?,?,?,?,?,?,?)')
 function transaction(fn){
  db.exec('BEGIN IMMEDIATE')
  try{const result=fn();db.exec('COMMIT');return result}
  catch(e){db.exec('ROLLBACK');throw e}
 }
 // Only the connection that committed a reservation may finish it.
 // A crashed worker leaves an unknown receipt, never a synthetic success.
 const owned=new Set()
 function claim(batch,id,now,current){
  const status=transaction(()=>{
   const {phase,target}=batch
   if(!['initial','recheck'].includes(phase)||!batch.ids.includes(id)||!Number.isSafeInteger(target)||!Number.isSafeInteger(now))throw Error('bad task')
   if(get.get(id,phase,'claim'))return 'alreadyLogged'
   if(now<target)return 'pending'
   const matches=current.filter(r=>JSON.stringify([r.k,r.id])===id)
   const r=matches[0]
   const hash=createHash('sha256').update(JSON.stringify([id,r?.t,r?.observed,r?.revision,r?.A,r?.H])).digest('hex')
   let reason='reserved'
   if(matches.length!==1||!r.revision||!r.A||!r.H||!planDeadlines(matches,now).batches.some(b=>b.k===batch.k&&b.target===target&&b.phase===phase))reason='review'
   else if(now>target)reason='missed'
   else if(phase==='recheck'){
    const prior=get.get(id,'initial','result')
    if(!prior||prior.fingerprint!==hash||prior.reason!=='syntheticPair'||prior.target!==target-60000||prior.at>target-30000)reason='noEligibleInitial'
   }
   put.run(id,phase,'claim',target,now,hash,reason)
   return reason
  })
  if(status==='reserved')owned.add(JSON.stringify([id,batch.phase]))
  return status
 }
 function finish(id,phase,at,reason){
  const key=JSON.stringify([id,phase])
  if(!owned.has(key))throw Error('not claim owner')
  transaction(()=>{
   const row=get.get(id,phase,'claim')
   if(row?.reason!=='reserved'||!Number.isSafeInteger(at)||at<row.at||
     !['syntheticPair','feedFailure','missing','incomplete','suspended','unknown'].includes(reason))throw Error('bad result')
   put.run(id,phase,'result',row.target,at,row.fingerprint,reason)
  })
  owned.delete(key)
 }
 return {claim,finish,history:()=>db.prepare('SELECT * FROM history ORDER BY rowid').all(),close:()=>db.close()}
}
module.exports=open
