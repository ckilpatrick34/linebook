import fs from 'node:fs'
const implied=v=>v>0?100/(100+v):-v/(100-v)
export default async function handler(req,res){
 let log=JSON.parse(fs.readFileSync(process.cwd()+'/observations.json','utf8'))
 // Bot commits may arrive before a hosting rebuild. Keep the bundled fallback.
 try{
  const response=await fetch('https://raw.githubusercontent.com/ckilpatrick34/linebook/main/observations.json',{signal:AbortSignal.timeout(4000)})
  if(response.ok){
   const next=await response.json()
   if(next&&typeof next==='object'&&!Array.isArray(next)&&Object.keys(log).every(k=>next[k]?.observed===log[k].observed&&(!log[k].final||next[k].final))&&Object.values(next).every(x=>x?.m&&Number.isFinite(x.t)&&Number.isFinite(x.observed))){
    log=next;res.setHeader('X-Linebook-Archive','repository')
   }
  }
 }catch{}
 const rows=[]
 for(const r of Object.values(log)){
  if(r.review||!(r.observed<r.t)||![r.m.x,r.m.y,r.m.p].every(Number.isFinite))continue
  const b=r.first?.now<r.t?r.first.books[0]:null
  const ml=b&&[b.home,b.away,...(r.m.draw>0?[b.draw]:[])].every(v=>Number.isFinite(v)&&Math.abs(v)>=100)
  const market=ml?implied(b.home)/(implied(b.home)+implied(b.away)+(r.m.draw>0?implied(b.draw):0)):null
  const samples=[r.first,...(r.snapshots||[]),r.latest].filter(s=>s?.now<r.t&&s.now>=r.observed)
  const screens=[60,15,5].map(min=>{
   const cutoff=r.t-min*60000
   const s=samples.filter(s=>s.now<=cutoff&&cutoff-s.now<=60000).sort((a,b)=>b.now-a.now)[0]
   const brands=new Map()
   for(const q of s?.books||[]){
    const prices=[q.home,q.away,...(r.m.draw>0?[q.draw]:[])]
    if(!q.book||q.book==='Unspecified'||!prices.every(v=>Number.isFinite(v)&&Math.abs(v)>=100))continue
    const key=q.book.toLowerCase().split(' (')[0].trim()
    brands.set(key,implied(q.home)/prices.map(implied).reduce((a,b)=>a+b,0))
   }
   const p=[...brands.values()].sort((a,b)=>a-b),n=p.length
   return {min,brands:n,received:s?.now??null,verified:false,median:n>=3&&!r.m.draw?(p[Math.floor((n-1)/2)]+p[Math.floor(n/2)])/2:null}
  })
  rows.push({screens,revision:r.revision?.slice(0,8),pending:r.pending,k:r.k,id:r.id,t:r.t,observed:r.observed,A:r.A,H:r.H,x:r.m.x,y:r.m.y,p:r.m.p,market,book:b?.book,spread:b?.spread,total:b?.total,final:r.final?.length===2&&r.final.every(Number.isFinite)?r.final:null})
 }
 res.setHeader('Cache-Control','public, s-maxage=180, stale-while-revalidate=30')
 res.json(rows.sort((a,b)=>b.t-a.t))
}
