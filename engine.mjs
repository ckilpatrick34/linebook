import fs from 'node:fs'
import {pathToFileURL} from 'node:url'
export const day=t=>new Date(t).toLocaleDateString('sv-SE',{timeZone:'America/Chicago'})
const median=a=>{a.sort((x,y)=>x-y);return (a[Math.floor(a.length/2)]+a[Math.floor((a.length-1)/2)])/2}
export function scan(game,sport,now=Date.now()){
 const start=Date.parse(game.commence_time)
 if(!(start>now+300000)||day(start)!==day(now))return
 const groups=new Map()
 for(const book of game.bookmakers||[])for(const m of book.markets||[]){
  const age=now-Date.parse(m.last_update||book.last_update)
  if(!book.key||!(age>=0&&age<=900000)||!['h2h','totals','spreads','outrights'].includes(m.key))continue
  const a=[...m.outcomes].sort((x,y)=>x.name.localeCompare(y.name))
  if(a.length<2||new Set(a.map(x=>x.name)).size!==a.length||a.some(x=>!Number.isFinite(x.price)||x.price<=1))continue
  if(m.key==='h2h'&&(![2,3].includes(a.length)||![game.home_team,game.away_team].every(t=>a.some(x=>x.name===t))))continue
  if(['totals','spreads'].includes(m.key)&&(a.length!==2||a.some(x=>!Number.isFinite(x.point))||a[0].point!==(m.key==='totals'?1:-1)*a[1].point))continue
  const sum=a.reduce((s,x)=>s+1/x.price,0)
  if(sum<0.999||sum>(m.key==='outrights'?1.4:1.12))continue
  const key=JSON.stringify([m.key,a.map(x=>[x.name,x.point])])
  if(!groups.has(key))groups.set(key,new Map())
  groups.get(key).set(book.key,{book:book.title,kind:m.key,a,p:a.map(x=>1/x.price/sum)})
 }
 let best,covered=false
 for(const group of groups.values()){
  if(group.size<5)continue
  covered=true
  for(const b of group.values()){
   const others=[...group.values()].filter(o=>o!==b)
   const ps=b.a.map((_,i)=>median(others.map(o=>o.p[i])))
   const total=ps.reduce((a,b)=>a+b,0)
   b.a.forEach((x,i)=>{
    const p=ps[i]/total,ev=p*x.price-1
    const support=others.filter(o=>o.p[i]*x.price>1).length/others.length
    if(p<.1||ev<.03||ev>.20||support<.75||ev<=(best?.ev??0))return
    best={id:game.id,sport:sport.title,group:sport.group,start,event:game.home_team?game.away_team+' @ '+game.home_team:sport.title,market:b.kind,selection:x.name+' '+(x.point??''),price:x.price,book:b.book,p,ev,refs:others.length}
   })
  }
 }
 return {best,covered}
}
export async function build(get){
 const sports=await get('sports','')
 if(!sports.length)throw Error('Empty catalog')
 const rows=[],coverage=[]
 for(const s of sports.filter(s=>s.active)){
  const line={name:s.title,group:s.group,games:0,eligible:0,count:0,status:'OK'}
  coverage.push(line)
  try{
   const games=await get('sports/'+s.key+'/odds','&regions=us&oddsFormat=decimal&markets='+(s.has_outrights?'outrights':'h2h,spreads,totals'))
   for(const g of games){
    const r=scan(g,s)
    if(!r)continue
    line.games++
    if(r.covered)line.eligible++
    if(r.best){rows.push(r.best);line.count++}
   }
   line.status=!line.games?'No upcoming events':!line.eligible?'Insufficient quotes':line.count?'Matched':'Pass'
  }catch(e){line.status='Unavailable '+(e.status||'')}
 }
 return {time:Date.now(),coverage,rows:rows.sort((a,b)=>b.ev-a.ev)}
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
 const key=process.env.ODDS_API_KEY
 if(!key)throw Error('Set ODDS_API_KEY in Actions secrets')
 const card=await build(async(path,q)=>{
  await new Promise(r=>setTimeout(r,220))
  const res=await fetch('https://api.the-odds-api.com/v4/'+path+'/?apiKey='+encodeURIComponent(key)+q,{signal:AbortSignal.timeout(12000)})
  if(!res.ok)throw {status:res.status}
  return res.json()
 })
 fs.writeFileSync('card.js','window.card='+JSON.stringify(card))
 console.log(card.coverage.length,'leagues;',card.rows.length,'paper signals')
 if(card.coverage.some(x=>x.status.startsWith('Unavailable')))process.exitCode=2
}
