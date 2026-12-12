import fs from 'node:fs'
const implied=v=>v>0?100/(100+v):-v/(100-v)
export default function handler(req,res){
 const log=JSON.parse(fs.readFileSync(process.cwd()+'/observations.json','utf8'))
 const rows=[]
 for(const r of Object.values(log)){
  if(r.review||!(r.observed<r.t)||![r.m.x,r.m.y,r.m.p].every(Number.isFinite))continue
  const b=r.first?.now<r.t?r.first.books[0]:null
  const ml=b&&[b.home,b.away,...(r.m.draw>0?[b.draw]:[])].every(v=>Number.isFinite(v)&&Math.abs(v)>=100)
  const market=ml?implied(b.home)/(implied(b.home)+implied(b.away)+(r.m.draw>0?implied(b.draw):0)):null
  rows.push({k:r.k,id:r.id,t:r.t,observed:r.observed,A:r.A,H:r.H,x:r.m.x,y:r.m.y,p:r.m.p,market,book:b?.book,spread:b?.spread,total:b?.total,final:r.final?.length===2&&r.final.every(Number.isFinite)?r.final:null})
 }
 res.setHeader('Cache-Control','public, s-maxage=180, stale-while-revalidate=30')
 res.json(rows.sort((a,b)=>b.t-a.t))
}
