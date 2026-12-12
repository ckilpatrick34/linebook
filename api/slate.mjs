// Public scoreboard adapter. All training rows end before the requested Central day.
const catalog={NBA:'basketball/nba',WNBA:'basketball/wnba',NCAAM:'basketball/mens-college-basketball',NCAAW:'basketball/womens-college-basketball',NFL:'football/nfl',NCAAF:'football/college-football',NHL:'hockey/nhl',MLB:'baseball/mlb',NCAABaseball:'baseball/college-baseball',MLS:'soccer/usa.1',EPL:'soccer/eng.1',LaLiga:'soccer/esp.1',SerieA:'soccer/ita.1',Bundesliga:'soccer/ger.1',Ligue1:'soccer/fra.1',Champions:'soccer/uefa.champions',Europa:'soccer/uefa.europa',LigaMX:'soccer/mex.1',NWSL:'soccer/usa.nwsl',Championship:'soccer/eng.2',Portugal:'soccer/por.1',Netherlands:'soccer/ned.1',Scotland:'soccer/sco.1',Brazil:'soccer/bra.1',Argentina:'soccer/arg.1',CFL:'football/cfl',UFL:'football/ufl',NRL:'rugby-league/3',AFL:'australian-football/afl'}
const day=t=>new Date(t).toLocaleDateString('sv-SE',{timeZone:'America/Chicago'}).replaceAll('-','')
const D=86400000
async function feed(key,dates){
 const extra={NCAAM:50,NCAAW:50,NCAAF:80,NCAABaseball:50}[key]
 const url='https://site.api.espn.com/apis/site/v2/sports/'+catalog[key]+'/scoreboard?limit=400&dates='+dates+(extra?'&groups='+extra:'')
 const r=await fetch(url,{signal:AbortSignal.timeout(9500)})
 if(!r.ok)throw Error('Feed '+r.status)
 const json=await r.json()
 if(!Array.isArray(json.events))throw Error('Missing schedule')
 return json.events
}
const number=x=>x==null||x===''||!Number.isFinite(+x)?null:+x
function quote(o){
 const read=(a,b)=>number(a??b)
 return {book:o.provider?.name||'Unspecified',line:o.details||null,spread:read(o.pointSpread?.home?.close?.line,o.spread),total:read(o.overUnder,o.total?.over?.close?.line?.replace?.(/^o/i,'')),home:read(o.moneyline?.home?.close?.odds,o.homeTeamOdds?.moneyLine),away:read(o.moneyline?.away?.close?.odds,o.awayTeamOdds?.moneyLine),draw:read(o.moneyline?.draw?.close?.odds,o.drawOdds?.moneyLine),over:read(o.total?.over?.close?.odds,o.overOdds),under:read(o.total?.under?.close?.odds,o.underOdds)}
}
function parse(e){
 const c=e.competitions?.[0],a=c?.competitors?.find(x=>x.homeAway==='away'),h=c?.competitors?.find(x=>x.homeAway==='home')
 if(!a?.team||!h?.team||!a.id||!h.id)return null
 const status=c.status?.type||e.status?.type||{}
 return {id:e.id,t:Date.parse(c.date||e.date),a:a.id,h:h.id,A:a.team.displayName,H:h.team.displayName,x:number(a.score),y:number(h.score),neutral:!!c.neutralSite,state:status.state,done:!!status.completed,label:status.shortDetail||status.description,books:(c.odds||[]).map(quote)}
}
const sum=a=>a.reduce((s,x)=>s+x,0)
function train(games,at,soccer){
 const w=games.map(g=>2**(-(at-g.t)/(D*45))),weight=sum(w),avg=f=>sum(games.map((g,i)=>w[i]*f(g)))/weight
 const base=avg(g=>(g.x+g.y)/2),home=sum(games.map((g,i)=>g.neutral?0:w[i]*(g.y-g.x)))/(12+sum(games.map((g,i)=>g.neutral?0:w[i])))
 let teams=new Map()
 const team=id=>teams.get(id)||{o:0,d:0,n:0}
 for(let pass=0;pass<9;pass++){
  const next=new Map()
  function update(id,opp,scored,allowed,adv,wt){
   const r=next.get(id)||{o:0,d:0,n:0},other=team(opp)
   r.o+=wt*(scored-base-adv-other.d);r.d+=wt*(allowed-base+adv-other.o);r.n+=wt;next.set(id,r)
  }
  games.forEach((g,i)=>{const v=g.neutral?0:home/2;update(g.h,g.a,g.y,g.x,v,w[i]);update(g.a,g.h,g.x,g.y,-v,w[i])})
  for(const r of next.values()){r.o/=r.n+6;r.d/=r.n+6}teams=next
 }
 const predict=g=>{const h=team(g.h),a=team(g.a),v=g.neutral?0:home/2;return [Math.max(.1,base+a.o+h.d-v),Math.max(.1,base+h.o+a.d+v),Math.min(a.n,h.n)]}
 const sd=Math.max(.5,Math.sqrt(avg(g=>{const [x,y]=predict(g);return ((g.y-g.x)-(y-x))**2}))*1.12)
 const dist=m=>{let p=[Math.exp(-m)];for(let i=1;i<22;i++)p.push(p[i-1]*m/i);return p}
 return g=>{
  const [x,y,n]=predict(g),margin=y-x
  let p=1/(1+Math.exp(-1.65*margin/sd)),draw=0
  if(soccer){p=0;const A=dist(x),H=dist(y);H.forEach((v,i)=>{draw+=v*A[i];p+=v*sum(A.slice(0,i))})}
  return {x,y,n,p,draw,sd,baseMargin:g.neutral?0:home,baseTotal:base*2}
 }
}
export default async function handler(req,res){
 const key=req.query.league,now=Date.now(),date=day(now)
 const cache=s=>res.setHeader('Cache-Control','public, s-maxage='+s+', stale-while-revalidate=60')
 if(!key){cache(60);return res.json({catalog,date})}
 if(!Object.hasOwn(catalog,key))return res.status(400).json({error:'Unsupported league'})
 try{
 const anchor=Date.parse(date.slice(0,4)+'-'+date.slice(4,6)+'-'+date.slice(6)+'T18:00Z')
 async function slate(){const today=await feed(key,date),next=await feed(key,day(anchor+D)).catch(()=>[]);return [...new Map([...today,...next].map(e=>[e.id,e])).values()]}
 if(req.query.history!=='1'){
 const events=await slate(),games=events.map(parse).filter(g=>g&&day(g.t)===date)
 cache(120);return res.json({date,now,games,limited:events.length>=400})
 }
 const soccer=catalog[key].startsWith('soccer'),span=key.startsWith('NCAA')?35:120
 const ids=Array.from({length:key.startsWith('NCAA')?14:28},(_,i)=>i+1),pool=new Map();let missed=0
 async function batch(){while(ids.length){const i=ids.shift();try{for(const e of await feed(key,day(anchor-i*D)))pool.set(e.id,e)}catch{missed++}}}
 await Promise.all(Array.from({length:4},batch));const events=[...pool.values()];if(!events.length&&missed)throw Error('History feed unavailable')
 const games=events.map(parse).filter(g=>g&&g.done&&g.x!==null&&g.y!==null&&day(g.t)<date).sort((a,b)=>a.t-b.t)
 const today=(await slate()).map(parse).filter(g=>g&&day(g.t)===date)
 cache(14400)
 if(games.length<20)return res.json({date,n:games.length,models:{}})
 const model=train(games,anchor,soccer),models={}
 for(const g of today)models[g.id]=model(g)
 const cutoff=games[Math.floor(games.length*.8)].t,prior=games.filter(g=>day(g.t)<day(cutoff)),test=games.filter(g=>day(g.t)>=day(cutoff))
 let audit=null
 if(prior.length>=20&&test.length){
 const fit=train(prior,cutoff,soccer),errors=test.map(g=>{const f=fit(g),m=g.y-g.x,t=g.y+g.x;return [Math.abs(m-f.y+f.x),Math.abs(m-f.baseMargin),Math.abs(t-f.x-f.y),Math.abs(t-f.baseTotal),(f.p-Number(m>0))**2]})
 audit={n:test.length,metrics:errors[0].map((_,i)=>sum(errors.map(e=>e[i]))/test.length)}
 }
 return res.json({date,n:games.length,models,audit,limited:missed>0})
 }catch(e){return res.status(502).json({error:e.message.slice(0,80)})}
}
