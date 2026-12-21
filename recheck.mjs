import {matchesForecast} from './forecast-match.mjs'
import {createHash} from 'node:crypto'
import {setTimeout as wait} from 'node:timers/promises'
import {brand} from './pregame.mjs'

const hash=x=>createHash('sha256').update(JSON.stringify(x)).digest('hex')
const supported=['NFL','NBA','NHL','LaLiga','NCAAM','NCAAW','NCAAF']
export function inspect(r,b,start,end,phase){
 const fail=status=>({status,books:[]})
 if(![start,end,r.t].every(Number.isSafeInteger)||end<start||end>=r.t||
    (phase==='initial'&&end>r.t-900000))return fail('late')
 if(r.review||r.final||r.corrected||r.void||r.cancelled)return fail('review')
 const soccer=r.k==='LaLiga'
 if(!supported.includes(r.k)||b?.quoteStart!==r.t||b.date!==r.date||b.limited!==false||
    b.quotePolicy!==(soccer?'exclude-close-v1.3':'exclude-close-v1.1')||!Array.isArray(b.games))return fail('board')
 if(!Number.isSafeInteger(b.now)||b.now<start||b.now>end)return fail('clock')
 const matches=b.games.filter(g=>g?.id===r.id)
 if(matches.length!==1)return fail(matches.length?'duplicate':'missing')
 const [g]=matches,q=g.oddsRequest
 if(!r.id||!r.h||!r.a||r.h===r.a||g.cid!==r.id||g.h!==r.h||g.a!==r.a||
    g.t!==r.t||g.state!=='pre'||g.done!==false)return fail('identity')
 if(!matchesForecast(r,g))return fail('forecast-identity')
 if(q?.status!=='entries')return fail('feed-'+(q?.status??'unknown'))
 if(![q.requested,q.received].every(Number.isSafeInteger)||q.requested<b.now||
    q.received<q.requested||q.received>end)return fail('request-clock')
 if(!Array.isArray(g.books))return fail('malformed')
 const seen=new Set(),books=[]
 for(const x of g.books){
  const key=brand(x?.book)
  if(!key||seen.has(key))return fail('ambiguous-brand')
  seen.add(key)
  const sides=soccer?[x.home,x.draw,x.away]:[x.home,x.away]
  if(!soccer&&x.draw!=null)return fail('terms')
  if(sides.every(v=>Number.isFinite(v)&&Math.abs(v)>=100))books.push({brand:key,sides})
 }
 if(q.complete!==books.length)return fail('count')
 return {books,status:books.length?'quoted':'incomplete',reason:q.winnerReason??null}
}

// Independent of model snapshots and settlement. Never assert source freshness.
export async function recheck(rows,read,{now=Date.now,sleep=wait}={}){
 const at=now()
 await Promise.all(supported.map(async k=>{
  const eligible=rows.filter(r=>r.k===k&&!r.review&&!r.final&&!r.corrected&&!r.void&&!r.cancelled&&
   r.t>at+900000&&r.t<=at+150*60000)
  if(!eligible.length)return
  const t=Math.min(...eligible.map(r=>r.t)),batch=eligible.filter(r=>r.t===t)
  let initial
  for(const phase of ['initial','recheck']){
   if(initial)while(now()<initial.end+30000)await sleep(initial.end+30000-now())
   const start=now()
   let board,error
   if(initial&&start>initial.end+31000)error='delayed'
   else if(start>=(initial?t:t-900000))error='late'
   else try{board=await read(k,t,8000)}catch{error='outage'}
   const end=now(),input=board?hash(board):null
   for(const r of batch){
    const result=error?{status:error,books:[]}:inspect(r,board,start,end,phase)
    const row={k,id:r.id,t,phase,start,end,input,generated:board?.now??null,
     revision:process.env.GITHUB_SHA??null,sourceTime:null,verified:false,
     inWindow:!initial&&end>=t-960000&&end<=t-900000,
     initialHash:initial?.hashes.get(r.id)??null,...result}
    row.hash=hash(row)
    ;(r.quoteChecks??=[]).push(row)
    console.log('LB_CHECK '+JSON.stringify(row))
   }
   if(!initial)initial={end,hashes:new Map(batch.map(r=>[r.id,r.quoteChecks.at(-1).hash]))}
  }
 }))
}
