import {fullTimeAudit} from '../soccer-audit.mjs'
import {collegeSchedule} from '../college-schedule.mjs'
import {brand,pregame} from '../pregame.mjs'
// Public scoreboard adapter. All training rows end before the requested Central day.
const catalog={NBA:'basketball/nba',WNBA:'basketball/wnba',NCAAM:'basketball/mens-college-basketball',NCAAW:'basketball/womens-college-basketball',NFL:'football/nfl',NCAAF:'football/college-football',NHL:'hockey/nhl',MLB:'baseball/mlb',NCAABaseball:'baseball/college-baseball',MLS:'soccer/usa.1',EPL:'soccer/eng.1',LaLiga:'soccer/esp.1',SerieA:'soccer/ita.1',Bundesliga:'soccer/ger.1',Ligue1:'soccer/fra.1',Champions:'soccer/uefa.champions',Europa:'soccer/uefa.europa',LigaMX:'soccer/mex.1',NWSL:'soccer/usa.nwsl',Championship:'soccer/eng.2',Portugal:'soccer/por.1',Netherlands:'soccer/ned.1',Scotland:'soccer/sco.1',Brazil:'soccer/bra.1',Argentina:'soccer/arg.1',CFL:'football/cfl',UFL:'football/ufl',NRL:'rugby-league/3',AFL:'australian-football/afl'}
const fmt=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Chicago'})
const day=t=>fmt.format(new Date(t)).replaceAll('-','')
const D=86400000
async function readScoreboard(url){
 const r=await fetch(url,{signal:AbortSignal.timeout(9500)})
 if(!r.ok)throw Error('Feed '+r.status)
 return r.json()
}
async function feed(key,dates){
 const extra={NCAAM:50,NCAAW:50,NCAABaseball:50}[key]
 const url='https://site.api.espn.com/apis/site/v2/sports/'+catalog[key]+'/scoreboard?limit=400&dates='+dates+(extra?'&groups='+extra:'')
 const json=await readScoreboard(url)
 if(!Array.isArray(json.events))throw Error('Missing schedule')
 return json.events
}
const number=x=>x==null||x===''||!Number.isFinite(+x)?null:+x
// Snapshot diagnostics only. Never substitute a closing field for a missing
// price. Explicit current and flat values must agree when both are present.
const drawSummaries=new WeakSet()
function quote(o,feed){
 const read=(current,flat)=>{
  const values=[current,flat].filter(v=>v!=null)
  if(!values.length||values.some(v=>typeof v!=='number'&&(typeof v!=='string'||!v.trim())))return null
  const n=number(values[0])
  return n!=null&&values.every(v=>number(v)===n)?n:null
 }
 const price=(current,flat)=>{
  const n=read(current,flat)
  return Math.abs(n)>=100?n:null
 }
 const winner=side=>price(side?.current?.moneyLine?.american,side?.moneyLine)
 // Field attribution describes the parsed row, never price freshness.
 const origin=side=>{
  if(winner(side)==null)return null
  if(side.current?.moneyLine?.american==null)return 'flat'
  return side.moneyLine==null?'current':'both'
 }
 const winnerSource={feed,home:origin(o.homeTeamOdds),away:origin(o.awayTeamOdds),draw:origin(o.drawOdds)}
 const total=read(o.current?.total?.american,o.overUnder)
 const row={winnerSource,book:o.provider?.name||'Unspecified',line:o.details||null,
  spread:read(o.homeTeamOdds?.current?.pointSpread?.american,o.spread),
  total:total>0?total:null,
  home:winner(o.homeTeamOdds),away:winner(o.awayTeamOdds),draw:winner(o.drawOdds),
  over:total>0?price(o.current?.over?.american,o.overOdds):null,
  under:total>0?price(o.current?.under?.american,o.underOdds):null}
 if(feed==='scoreboard'&&row.draw!=null&&o.homeTeamOdds==null&&o.awayTeamOdds==null&&
  o.overOdds==null&&o.underOdds==null&&row.over==null&&row.under==null)drawSummaries.add(row)
 return row
}
function hasMarket(q){
 return q.spread!=null||q.total!=null||q.home!=null||q.away!=null||q.draw!=null
}
// A cached history response can predate a schedule correction.
export function collegeIdentity(k,g){
 if(!['NCAAM','NCAAW','NCAAF'].includes(k))return undefined
 if(!g.id||g.cid!==g.id||!Number.isSafeInteger(g.t)||g.h===g.a||
    ![g.h,g.a].every(id=>typeof id==='string'&&/^[1-9]\d*$/.test(id))||
    [g.H,g.A].some(name=>/^TBD$/i.test(name?.trim())))return null
 return JSON.stringify([k,g.id,g.cid,g.t,g.h,g.a,!!g.neutral])
}
function parse(e){
 const c=e.competitions?.[0],a=c?.competitors?.find(x=>x.homeAway==='away'),h=c?.competitors?.find(x=>x.homeAway==='home')
 if(!a?.team||!h?.team||!a.id||!h.id)return null
 const status=c.status?.type||e.status?.type||{}
 return {id:e.id,cid:c.id,t:Date.parse(c.date||e.date),aa:a.team.abbreviation,hh:h.team.abbreviation,a:a.id,h:h.id,A:a.team.displayName,H:h.team.displayName,x:number(a.score),y:number(h.score),neutral:!!c.neutralSite,state:status.state,done:!!status.completed,label:status.shortDetail||status.description,books:(c.odds||[]).filter(Boolean).map(o=>quote(o,'scoreboard')).filter(hasMarket)}
}
const sum=a=>a.reduce((s,x)=>s+x,0)
function train(games,at,soccer,ridge=6,k=2.13){
 const seen=new Map();for(const g of games)for(const id of [g.h,g.a])seen.set(id,(seen.get(id)||0)+1)
 const kept=games.filter(g=>seen.get(g.h)>2&&seen.get(g.a)>2);if(kept.length>=20)games=kept
 const w=games.map(g=>2**(-(at-g.t)/(D*(soccer?365:90)))),weight=sum(w),avg=f=>sum(games.map((g,i)=>w[i]*f(g)))/weight
 const base=avg(g=>(g.x+g.y)/2),raw=sum(games.map((g,i)=>g.neutral?0:w[i]*(g.y-g.x)))/(60+sum(games.map((g,i)=>g.neutral?0:w[i])))
 const cap=2*Math.sqrt(avg(g=>(g.y-g.x-(g.neutral?0:raw))**2))
 let teams=new Map(),home=raw
 const team=id=>teams.get(id)||{o:0,d:0,n:0}
 for(let pass=0;pass<9;pass++){
  const next=new Map()
  function update(id,opp,scored,allowed,adv,wt){
   const r=next.get(id)||{o:0,d:0,n:0},other=team(opp)
   r.o+=wt*(scored-base-adv-other.d);r.d+=wt*(allowed-base+adv-other.o);r.n+=wt;next.set(id,r)
  }
  games.forEach((g,i)=>{const v=g.neutral?0:home/2,m=g.y-g.x,c=(m-Math.sign(m)*Math.min(Math.abs(m),cap))/2,x=g.x+c,y=g.y-c;update(g.h,g.a,y,x,v,w[i]);update(g.a,g.h,x,y,-v,w[i])})
  for(const r of next.values()){r.o/=r.n+ridge;r.d/=r.n+ridge}teams=next
  home=sum(games.map((g,i)=>{const h=team(g.h),a=team(g.a);return g.neutral?0:w[i]*(g.y-g.x-h.o-a.d+a.o+h.d)}))/(60+sum(games.map((g,i)=>g.neutral?0:w[i])))
 }
 const predict=g=>{const h=team(g.h),a=team(g.a),v=g.neutral?0:home/2;return [Math.max(.1,base+a.o+h.d-v),Math.max(.1,base+h.o+a.d+v),Math.min(a.n,h.n)]}
 const sd=Math.max(.5,Math.sqrt(avg(g=>{const [x,y]=predict(g);return ((g.y-g.x)-(y-x))**2}))*1.12)
 const dist=m=>{let p=[Math.exp(-m)];for(let i=1;i<22;i++)p.push(p[i-1]*m/i);return p}
 return g=>{
  const [x,y,n]=predict(g),margin=y-x
  let p=1/(1+Math.exp(-k*margin/sd)),draw=0
  if(soccer){p=0;const A=dist(x),H=dist(y);H.forEach((v,i)=>{draw+=v*A[i];p+=v*sum(A.slice(0,i))})}
  return {x,y,n,p,draw,sd,baseMargin:g.neutral?0:home,baseTotal:base*2}
 }
}
// A successful request does not establish that its payload belongs to this fixture.
function eventIdentity(item,sport,league,g){
 const refs=[item?.$ref,item?.homeTeamOdds?.team?.$ref,item?.awayTeamOdds?.team?.$ref]
 if(refs.some(ref=>typeof ref!=='string'||!ref.trim())||
    [g.id,g.cid,g.h,g.a].some(id=>typeof id!=='string'||!id))return 'identityMissing'
 const root='/v2/sports/'+sport+'/leagues/'+league+'/'
 const paths=refs.map(ref=>{
  const match=ref.match(/^https?:\/\/sports\.core\.api\.espn\.com(\/[^?#]*)(?:\?[^#]*)?$/)
  return match?.[1].startsWith(root)?match[1].slice(root.length):''
 })
 const event='events/'+g.id+'/competitions/'+g.cid+'/odds/'
 const team=path=>path.match(/^(?:seasons\/\d+\/)?teams\/([^/]+)$/)?.[1]
 if(!paths[0].startsWith(event)||!/^\d+$/.test(paths[0].slice(event.length))||
    g.h===g.a||team(paths[1])!==g.h||team(paths[2])!==g.a)return 'identityMismatch'
}

async function supplement(key,date,games){
 const [sport,league]=catalog[key].split('/')
 const queue=games.filter(g=>g.state==='pre'&&g.t>Date.now()).sort((a,b)=>a.t-b.t)
 if(!queue.length)return null
 const requested=queue.length
 for(const g of queue.splice(40))g.oddsRequest={status:'capped',requested:null,received:null,sourceTime:null}
 let ok=0
 async function fetchBooks(){while(queue.length){const g=queue.shift()
 const audit=g.oddsRequest={status:'failed',requested:Date.now(),received:null,sourceTime:null}
 try{
 const url='https://sports.core.api.espn.com/v2/sports/'+sport+'/leagues/'+league+'/events/'+g.id+'/competitions/'+g.cid+'/odds?limit=100'
 const r=await fetch(url,{signal:AbortSignal.timeout(2200)})
 if(!r.ok){audit.status='httpError';audit.http=r.status;continue}
 const body=await r.json().catch(error=>{if(error instanceof SyntaxError)audit.status="malformed";throw error})
 audit.received=Date.now()
 audit.status='malformed'
 const json=body
 if(!Array.isArray(json?.items))continue
 audit.items=json.items.length
 // Reject the entire supplement on mixed identities. Keep scoreboard data separate.
 if(sport==='soccer'||['NFL','NBA','NHL','NCAAM','NCAAW','NCAAF'].includes(key)){
  const reason=json.items.map(item=>eventIdentity(item,sport,league,g)).find(Boolean)
  if(reason){audit.status=reason;continue}
  if(sport==='soccer')audit.bet365FullTime=fullTimeAudit(json.items)
 }
 audit.status=audit.items?'entries':'empty'
 ok++
 for(const item of json.items){if(!item?.provider?.name)continue
 const q=quote(item,'eventOdds')
 if(!brand(q.book))continue
 if(!q.spread&&!q.total&&!(Math.abs(q.home)>=100&&Math.abs(q.away)>=100))continue
 if(q.spread===0&&!q.line)q.spread=null
 if(q.total<=0)q.total=null
 g.books.push(q)
 }
 }catch(error){
  if(error?.name==='TimeoutError'||error?.name==='AbortError')audit.status='timeout'
 }finally{audit.finished=Date.now()}
 }}
 await Promise.all(Array.from({length:5},fetchBooks));return ok+'/'+requested+' checked'
}
export default async function handler(req,res){
 const key=req.query.league,now=Date.now(),date=day(now)
 const cache=s=>res.setHeader('Cache-Control','public, s-maxage='+s+', stale-while-revalidate=60')
 if(!key){cache(60);return res.json({catalog,date})}
 if(!Object.hasOwn(catalog,key))return res.status(400).json({error:'Unsupported league'})
 try{
 const anchor=Date.parse(date.slice(0,4)+'-'+date.slice(4,6)+'-'+date.slice(6)+'T18:00Z')
 // Research requests select one exact start from the current Central slate.
 const slot=req.query.quoteStart
 if(slot!==undefined){
  res.setHeader('Cache-Control','private, no-store')
  if(!['NCAAM','NCAAW','NCAAF','NFL','NBA','NHL','LaLiga'].includes(key)||req.query.history!==undefined||
     typeof slot!=='string'||!/^\d{13}$/.test(slot)||day(Number(slot))!==date||
     Number(slot)<=now)return res.status(400).json({error:'Invalid quote start'})
 }
 const football=key==='NCAAF'
 const history=req.query.history==='1'
 const college=football?await collegeSchedule(history?day(anchor-365*D):date,date,readScoreboard):null
 async function slate(){if(football)return college;const today=await feed(key,date),next=await feed(key,day(anchor+D)).catch(()=>[]);return [...new Map([...today,...next].map(e=>[e.id,e])).values()]}
 if(req.query.history!=='1'){
 const events=await slate(),games=events.map(parse).filter(g=>g&&day(g.t)===date&&(slot===undefined||g.t===Number(slot)))
 for(const g of games){
  g.forecastKey=collegeIdentity(key,g)
  if(g.forecastKey===null){
   g.books=[]
   g.oddsRequest={status:'unresolvedTeams',requested:null,received:null,sourceTime:null}
  }
 }
 const source=await supplement(key,date,games.filter(g=>g.forecastKey!==null))
 const soccer=catalog[key].startsWith('soccer/')
 for(const g of games){
  // A line-only scoreboard summary is redundant when one priced row
  // independently carries every line it reports. Never combine sides.
  const priced=q=>[q.home,q.away,q.draw,q.over,q.under].some(v=>v!=null)
  // A soccer summary can also repeat just the draw price. Drop it only
  // when one event row independently supplies the entire matching market.
  const redundant=q=>{
   const drawOnly=soccer&&drawSummaries.has(q)
   if(priced(q)&&!drawOnly)return false
   return g.books.some(other=>priced(other)&&brand(q.book)===brand(other.book)&&
    (!drawOnly||(other.winnerSource.feed==='eventOdds'&&other.draw===q.draw&&
     other.home!=null&&other.away!=null))&&
    ['spread','total'].every(k=>q[k]==null||q[k]===other[k]))
  }
  const candidates=g.books.filter(q=>!redundant(q))
  g.books=pregame(candidates)
  if(!g.oddsRequest)continue
  // Combined board and supplement coverage, never proof of execution.
  const sides=soccer?['home','away','draw']:['home','away']
  const complete=q=>sides.every(k=>Number.isFinite(q[k])&&Math.abs(q[k])>=100)
  const audit=g.oddsRequest
  audit.complete=g.books.filter(complete).length
  // Describe the combined normalized board. The supplement status is independent.
  // A valid complete brand can disappear in pregame only on a conflicting duplicate.
  audit.winnerReason=audit.complete?'complete':
   candidates.some(q=>complete(q)&&brand(q.book))?'conflictingBrand':
   candidates.some(complete)?'excludedBrand':
   audit.status!=='entries'?audit.status:
   candidates.length?'incompleteSides':'noNormalizedRows'
 }
 if(slot===undefined)cache(180)
 return res.json({date,now,games,source,...(slot===undefined?{}:{quoteStart:Number(slot)}),quotePolicy:soccer?'exclude-close-v1.3':'exclude-close-v1.1',limited:events.length>=400})
 }
 const soccer=catalog[key].startsWith('soccer')
 const ids=Array.from({length:365},(_,i)=>i+1),pool=new Map();let missed=0
 async function batch(){while(ids.length){const i=ids.shift();try{for(const e of await feed(key,day(anchor-i*D)))pool.set(e.id,e)}catch{missed++}}}
 if(football){
  for(const e of college)pool.set(e.id,e)
 }else await Promise.all(Array.from({length:12},batch))
 const events=[...pool.values()];if(!events.length&&missed)throw Error('History feed unavailable')
 const games=events.map(parse).filter(g=>g&&collegeIdentity(key,g)!==null&&g.done&&g.x!==null&&g.y!==null&&day(g.t)<date).sort((a,b)=>a.t-b.t)
 const today=(await slate()).map(parse).filter(g=>g&&day(g.t)===date)
 cache(14400)
 if(games.length<20)return res.json({date,n:games.length,models:{}})
 const models={}
 const cutoff=games[Math.floor(games.length*.8)].t,prior=games.filter(g=>day(g.t)<day(cutoff)),test=games.filter(g=>day(g.t)>=day(cutoff))
 // Tune on an earlier validation period. The outer test never selects a parameter.
 let audit=null,ridge=6,curve=2.13,validation=0
 if(prior.length>=45){
  const split=day(prior[Math.floor(prior.length*.7)].t),early=prior.filter(g=>day(g.t)<split),valid=prior.filter(g=>day(g.t)>=split)
  if(early.length>=20&&valid.length>=100){
   validation=valid.length
   const scores=[.5,2,6,16].map(k=>{const m=train(early,valid[0].t,soccer,k);return [sum(valid.map(g=>{const f=m(g);return Math.abs(g.y-g.x-f.y+f.x)+.5*Math.abs(g.x+g.y-f.x-f.y)})),k]})
   ridge=scores.sort((a,b)=>a[0]-b[0])[0][1]
   // Win-curve steepness differs by sport: hockey and baseball margins say less about the winner than basketball's.
   const m=train(early,valid[0].t,soccer,ridge),decided=valid.filter(g=>g.y!==g.x)
   curve=[1.2,1.6,1.85,2.13,2.4,2.8].map(k=>[sum(decided.map(g=>{const f=m(g);return (1/(1+Math.exp(-k*(f.y-f.x)/f.sd))-(g.y>g.x))**2})),k]).sort((a,b)=>a[0]-b[0])[0][1]
  }
 }
 const model=train(games,anchor,soccer,ridge,curve)
 for(const g of today){
  const forecastKey=collegeIdentity(key,g)
  if(forecastKey!==null)models[g.id]={...model(g),forecastKey}
 }
 if(prior.length>=20&&test.length){
 const fit=train(prior,cutoff,soccer,ridge,curve),errors=test.map(g=>{const f=fit(g),m=g.y-g.x,t=g.y+g.x;return [Math.abs(m-f.y+f.x),Math.abs(m-f.baseMargin),Math.abs(t-f.x-f.y),Math.abs(t-f.baseTotal),(f.p-Number(m>0))**2]})
 audit={ridge,curve,validation,n:test.length,metrics:errors[0].map((_,i)=>sum(errors.map(e=>e[i]))/test.length)}
 }
 return res.json({date,n:games.length,models,audit,limited:missed>0})
 }catch(e){return res.status(502).json({error:e.message.slice(0,80)})}
}
