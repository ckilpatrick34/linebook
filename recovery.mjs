import {matchesForecast} from './forecast-match.mjs'
import {createHash} from 'node:crypto'
import {setTimeout as wait} from 'node:timers/promises'

const digest=x=>createHash('sha256').update(JSON.stringify(x)).digest('hex')
export function inspect(board,r,start,end){
 const fail=status=>({status,pairs:[]})
 if(end<start||end>r.t-900000)return fail('late')
 if(board?.date!==r.date||board.quoteStart!==r.t||board.quotePolicy!=='exclude-close-v1.1'||
    !Number.isSafeInteger(board.now)||board.now<start-5000||board.now>end||!Array.isArray(board.games))return fail('invalid-board')
 const matches=board.games.filter(g=>String(g?.id)===String(r.id))
 if(matches.length!==1)return fail(matches.length?'duplicate':'missing')
 const g=matches[0],q=g.oddsRequest
 if(!g.h||!g.a||g.h===g.a||g.h!==r.h||g.a!==r.a||g.t!==r.t||g.cid!==r.id||g.state!=='pre'||g.done!==false)return fail('identity-or-state')
 if(!matchesForecast(r,g))return fail('forecast-identity')
 if(!['entries','empty'].includes(q?.status))return fail('feed-'+(q?.status??'unknown'))
 if(![q.requested,q.received].every(Number.isSafeInteger)||q.requested<board.now||q.received<q.requested||q.received>end)return fail('clock')
 if(q.status==='empty')return fail('empty')
 const pairs=[],seen=new Set()
 for(const b of g.books){
  const brand=b.book?.trim().toLowerCase()
  if(!brand||brand==='unspecified'||seen.has(brand))return fail('ambiguous-brand')
  seen.add(brand)
  if([b.home,b.away].every(x=>Number.isFinite(x)&&Math.abs(x)>=100)&&b.draw==null)
   pairs.push({brand,home:b.home,away:b.away})
 }
 return {status:pairs.length?'paired':'incomplete',pairs}
}

// Keep diagnostics separate from forecast snapshots and all settlement inputs.
export async function recover(rows,read,{now=Date.now,sleep=wait}={}){
 const deadline=now()+90000,groups=new Map(),pending=[]
 for(const r of rows){
  const key=r.k+'-'+r.t
  if(!groups.has(key))groups.set(key,[])
  groups.get(key).push(r)
 }
 function save(r,phase,start,end,board,result){
  const x={k:r.k,id:r.id,t:r.t,phase,start,end,sourceTime:null,revision:process.env.GITHUB_SHA??null,
   input:board?digest(board):null,...result}
  x.hash=digest(x)
  ;(r.recovery??=[]).push(x)
  console.log('LB_RECOVERY '+JSON.stringify(x))
 }
 async function capture(batch,phase){
  const {k,t}=batch[0],start=now(),budget=Math.min(8000,deadline-start,t-900000-start)
  let board,error
  if(budget<=0)error=start>=deadline?'budget':'late'
  else try{board=await read(k,t,budget)}catch{error='outage'}
  const end=now(),priced=[]
  for(const r of batch){
   let result
   try{result=error?{status:error,pairs:[]}:inspect(board,r,start,end)}
   catch{result={status:'malformed',pairs:[]}}
   save(r,phase,start,end,board,result)
   if(result.pairs.length)priced.push(r)
  }
  if(phase==='initial'&&priced.length){
   pending.push((async()=>{
    await sleep(Math.max(0,end+30000-now()))
    await capture(priced,'recheck')
   })())
  }
 }
 const slots=[...groups.values()].sort((a,b)=>a[0].t-b[0].t)
 let used=0
 for(const batch of slots){
  if(batch[0].t-900000<=now()||used>=6){
   const stamp=now()
   for(const r of batch)save(r,'initial',stamp,stamp,null,{status:r.t-900000<=stamp?'late':'slot-limit',pairs:[]})
  }else{
   used++
   await capture(batch,'initial')
  }
 }
 await Promise.all(pending)
}
