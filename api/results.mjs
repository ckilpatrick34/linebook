import {brand,pregame} from '../pregame.mjs'
import fs from 'node:fs'
import {isDeepStrictEqual as equal} from 'node:util'
import fresh from '../freshness.js'

// A refreshed archive may add observations and append score corrections.
// Original event identity, forecast, revision and first observed price stay fixed.
function validArchive(old,next){
 if(!next||typeof next!=='object'||Array.isArray(next))return false
 const validScore=s=>Array.isArray(s)&&s.length===2&&s.every(n=>Number.isInteger(n)&&n>=0)
 for(const [key,r] of Object.entries(next)){
  if(!r?.m||key!==r.k+'-'+r.id||![r.t,r.observed,r.m.x,r.m.y,r.m.p].every(Number.isFinite)||r.observed>=r.t||r.m.p<0||r.m.p>1)return false
  if(r.final!=null&&!validScore(r.final))return false
  if(r.settlements!=null&&!Array.isArray(r.settlements))return false
  if(r.teamReports!=null&&(!Array.isArray(r.teamReports)||!r.teamReports.every(x=>Number.isFinite(x?.received)&&x.received>=r.observed&&x.received<=r.t-900000&&[x.away,x.home].every(side=>side===null||Number.isFinite(side?.lastReport)&&side.lastReport<=x.received&&[side.out,side.uncertain,side.other].every(n=>Number.isInteger(n)&&n>=0)))))return false
  if(r.receipts!=null&&(!Array.isArray(r.receipts)||!r.receipts.every(x=>x?.k===r.k&&x.id===r.id&&x.t===r.t&&Number.isSafeInteger(x.boardReceived)&&x.boardReceived>0&&x.boardReceived<r.t&&x.sourceTime===null&&/^[a-f0-9]{64}$/.test(x.hash))))return false
  if(r.snapshots!=null&&!Array.isArray(r.snapshots))return false
  for(const s of [r.first,r.latest,...(r.snapshots||[])]){
   if(s==null)continue
   if('boardReceived' in Object(s)&&(!Number.isSafeInteger(s.boardReceived)||s.boardReceived<=0||s.boardReceived>s.now))return false
   if(!Number.isFinite(s.now)||s.now<r.observed||s.now>=r.t||!Array.isArray(s.books)||!s.books.every(b=>b&&typeof b.book==='string'))return false
  }
 }
 return Object.entries(old).every(([key,a])=>{
  const b=next[key]
  if(!b||!['k','id','t','h','a','date','observed','revision','m'].every(k=>equal(a[k],b[k])))return false
  if(a.first&&!equal(a.first,b.first))return false
  for(const field of ['settlements','snapshots','teamReports','receipts']){
   if(!(a[field]||[]).every((v,i)=>equal(v,b[field]?.[i])))return false
  }
  let score=a.final??null
  for(const entry of (b.settlements||[]).slice(a.settlements?.length||0)){
   if(!entry||!equal(entry.prior,score)||!validScore(entry.final)||!Number.isFinite(entry.at)||entry.at<b.t||!entry.source)return false
   score=entry.final
  }
  return equal(score,b.final??null)
 })
}
const implied=v=>v>0?100/(100+v):-v/(100-v)
export default async function handler(req,res){
 let log=JSON.parse(fs.readFileSync(process.cwd()+'/observations.json','utf8'))
 // Bot commits may arrive before a hosting rebuild. Keep the bundled fallback.
 try{
  const response=await fetch('https://raw.githubusercontent.com/ckilpatrick34/linebook/main/observations.json',{signal:AbortSignal.timeout(4000)})
  if(response.ok){
   const next=await response.json()
   if(validArchive(log,next)){
    log=next;res.setHeader('X-Linebook-Archive','repository')
   }
  }
 }catch{}
 const updated=fresh.newestObservation(log)
 if(updated!==null)res.setHeader('X-Linebook-Updated',String(updated))
 const audit=req?.query?.audit==='collection'
 const rows=[]
 for(const r of Object.values(log)){
  if(audit&&r.review){
   const {k,id,t,observed}=r
   rows.push({k,id,t,observed,review:true,screens:[]})
   continue
  }
  if(r.review||!(r.observed<r.t)||![r.m.x,r.m.y,r.m.p].every(Number.isFinite))continue
  const b=r.first?.now<r.t?r.first.books[0]:null
  const ml=b&&[b.home,b.away,...(r.m.draw>0?[b.draw]:[])].every(v=>Number.isFinite(v)&&Math.abs(v)>=100)
  const market=ml?implied(b.home)/(implied(b.home)+implied(b.away)+(r.m.draw>0?implied(b.draw):0)):null
  const received=s=>s.boardReceived===undefined?s.now:s.boardReceived
  const samples=[r.first,...(r.snapshots||[]),r.latest].filter(s=>s?.now<r.t&&s.now>=r.observed)
  const screens=[60,15,5].map(min=>{
   const cutoff=r.t-min*60000
   const s=samples.filter(s=>s.now<=cutoff&&Number.isSafeInteger(received(s))&&received(s)<=s.now&&cutoff-received(s)<=60000).sort((a,b)=>b.now-a.now)[0]
   const brands=new Map()
   for(const q of pregame(s?.books||[],r.m.draw>0?['home','away','draw']:['home','away'])){
    const prices=[q.home,q.away,...(r.m.draw>0?[q.draw]:[])]
    if(!q.book||q.book==='Unspecified'||!prices.every(v=>Number.isFinite(v)&&Math.abs(v)>=100))continue
    const key=brand(q.book)
    brands.set(key,implied(q.home)/prices.map(implied).reduce((a,b)=>a+b,0))
   }
   const p=[...brands.values()].sort((a,b)=>a-b),n=p.length
   return {min,brands:n,received:s?received(s):null,verified:false,median:n>=3&&!r.m.draw?(p[Math.floor((n-1)/2)]+p[Math.floor(n/2)])/2:null}
  })
  const reportSeen=(r.teamReports||[]).some(x=>x.received>=r.observed&&x.received<=r.t-900000&&(x.away||x.home))
  const reports=(r.teamReports||[]).filter(x=>x.received>=r.observed&&x.received<=r.t-900000&&x.away&&x.home).sort((a,b)=>b.received-a.received)
  const availability=reports[0]||null
  if(audit)rows.push({k:r.k,id:r.id,t:r.t,observed:r.observed,screens})
  else rows.push({reportSeen,availability,screens,revision:r.revision?.slice(0,8),pending:r.pending,k:r.k,id:r.id,t:r.t,observed:r.observed,A:r.A,H:r.H,x:r.m.x,y:r.m.y,p:r.m.p,market,book:b?.book,spread:b?.spread,total:b?.total,final:r.final?.length===2&&r.final.every(Number.isFinite)?r.final:null})
 }
 res.setHeader('Cache-Control','public, s-maxage=180, stale-while-revalidate=30')
 res.json(rows.sort((a,b)=>b.t-a.t))
}
