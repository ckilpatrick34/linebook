// QG-09: dry run only. Epoch milliseconds. No network, grading or order path.
function planDeadlines(rows,now){
 if(!Array.isArray(rows)||!Number.isSafeInteger(now))throw Error('Unavailable schedule')
 const seen=new Map(),batches=new Map(),events=[]
 const key=r=>JSON.stringify([r?.k,r?.id])
 for(const r of rows)seen.set(key(r),(seen.get(key(r))||0)+1)
 for(const r of rows){
  const id=key(r),k=r?.k
  const e={id,k,reason:'invalid',snapshot:'unknown'}
  events.push(e)
  if(!/^[A-Za-z0-9]+$/.test(k||'')||typeof r.id!=='string'||!r.id.trim()||
   ![r.t,r.observed].every(t=>Number.isSafeInteger(t)&&t>0&&t<8640000000000000))continue
  if(seen.get(id)>1){e.reason='duplicate';continue}
  if(r.review||r.corrected||r.void||r.cancelled){e.reason='review';continue}
  const cutoff=r.t-900000,at=cutoff-30000
  e.at=at
  const s=r.screens?.find?.(x=>x?.min===15)
  if(s&&Number.isSafeInteger(s.received)&&r.observed<=Math.min(now,cutoff)&&s.received>=cutoff-60000&&s.received<=Math.min(now,cutoff)){
   e.snapshot=s.brands>=3?'threePlus':s.brands>0?'few':'incomplete'
  }else if(now<cutoff)e.snapshot='pending'
  else if(s&&s.received===null)e.snapshot='noRecord'
  if(r.observed>now){e.reason='notYetKnown';continue}
  if(r.observed>at){e.reason='late';continue}
  e.reason='ready'
  for(const [phase,target] of [['initial',at],['recheck',cutoff+30000]]){
   const bucket=JSON.stringify([target,k,phase])
   if(!batches.has(bucket))batches.set(bucket,{target,k,phase,ids:[]})
   batches.get(bucket).ids.push(id)
  }
 }
 return {events,batches:[...batches.values()].sort((a,b)=>a.target-b.target||a.k.localeCompare(b.k))}
}
// A recheck needs evidence of an initial attempt. Never backfill missed tasks.
function dispatchState(batch,id,now,attempts){
 if(!batch.ids.includes(id)||!Number.isSafeInteger(now))return 'invalid'
 const token=JSON.stringify([id,batch.phase,batch.target])
 if(attempts.has(token))return 'alreadyLogged'
 if(now<batch.target)return 'pending'
 if(now>batch.target)return 'missed'
 if(batch.phase==='recheck'&&!attempts.has(JSON.stringify([id,'initial',batch.target-60000])))return 'noInitial'
 return 'due'
}
if(typeof module!=='undefined')module.exports={planDeadlines,dispatchState}
