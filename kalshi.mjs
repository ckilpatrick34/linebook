
// Kalshi pregame quotes for Linebook snapshots. Research only: public, unauthenticated
// market-data reads (GET /events). No API keys, no order or portfolio endpoints.
// Kalshi docs (docs.kalshi.com, Quick Start: Market Data) list both
// https://external-api.kalshi.com/trade-api/v2 and https://api.elections.kalshi.com/trade-api/v2;
// external-api returned HTTP 403 from the build box on Dec 14, 2026, so the elections host is used.
export const KALSHI_BASE='https://api.elections.kalshi.com/trade-api/v2'

// Linebook league key (api/slate.mjs catalog) -> Kalshi game-winner series, verified against
// GET /series?category=Sports on Dec 14, 2026. NRL has no Kalshi game series.
export const SERIES={NBA:'KXNBAGAME',WNBA:'KXWNBAGAME',NCAAM:'KXNCAAMBGAME',NCAAW:'KXNCAAWBGAME',NFL:'KXNFLGAME',
 NCAAF:'KXNCAAFGAME',NHL:'KXNHLGAME',MLB:'KXMLBGAME',NCAABaseball:'KXNCAABBGAME',MLS:'KXMLSGAME',EPL:'KXEPLGAME',
 LaLiga:'KXLALIGAGAME',SerieA:'KXSERIEAGAME',Bundesliga:'KXBUNDESLIGAGAME',Ligue1:'KXLIGUE1GAME',Champions:'KXUCLGAME',
 Europa:'KXUELGAME',LigaMX:'KXLIGAMXGAME',NWSL:'KXNWSLGAME',Championship:'KXEFLCHAMPIONSHIPGAME',Portugal:'KXLIGAPORTUGALGAME',
 Netherlands:'KXEREDIVISIEGAME',Scotland:'KXSCOTTISHPREMGAME',Brazil:'KXBRASILEIROGAME',Argentina:'KXARGPREMDIVGAME',
 CFL:'KXCFLGAME',UFL:'KXUFLGAME',AFL:'KXAFLGAME'}
const SOCCER=new Set(['MLS','EPL','LaLiga','SerieA','Bundesliga','Ligue1','Champions','Europa','LigaMX','NWSL','Championship','Portugal','Netherlands','Scotland','Brazil','Argentina'])
export const isSoccer=k=>SOCCER.has(k)

// Kalshi team label (normalized) -> ESPN displayName, only where Kalshi's label is not a
// prefix/abbreviation of any ESPN name. An alias resolves only if that exact ESPN team is
// one of the two teams in the game, so a wrong alias cannot attach another game's market.
const ALIASES={
 NBA:{'los angeles c':'LA Clippers'},
 MLB:{'chicago ws':'Chicago White Sox'},
 NCAAM:{'appalachian st':'App State Mountaineers','grambling st':'Grambling Tigers','nicholls st':'Nicholls Colonels',
  'central connecticut st':'Central Connecticut Blue Devils','university at albany':'UAlbany Great Danes',
  'tennessee martin':'UT Martin Skyhawks','southern university':'Southern Jaguars','usc upstate':'South Carolina Upstate Spartans',
  'miami fl':'Miami Hurricanes','new orleans':'LSU New Orleans Privateers'},
 NCAAW:{'appalachian st':'App State Mountaineers','grambling st':'Grambling Tigers','nicholls st':'Nicholls Colonels',
  'central connecticut st':'Central Connecticut Blue Devils','university at albany':'UAlbany Great Danes',
  'tennessee martin':'UT Martin Skyhawks','southern university':'Southern Jaguars','usc upstate':'South Carolina Upstate Spartans',
  'miami fl':'Miami Hurricanes','new orleans':'LSU New Orleans Privateers'},
 NCAAF:{'appalachian st':'App State Mountaineers','grambling st':'Grambling Tigers','nicholls st':'Nicholls Colonels',
  'central connecticut st':'Central Connecticut Blue Devils','university at albany':'UAlbany Great Danes',
  'tennessee martin':'UT Martin Skyhawks','southern university':'Southern Jaguars','usc upstate':'South Carolina Upstate Spartans',
  'miami fl':'Miami Hurricanes'},
 LaLiga:{bilbao:'Athletic Club','deportivo de la coruna':'Deportivo'},
 SerieA:{roma:'AS Roma'},
 Bundesliga:{'fc koln':'FC Cologne'},
 Ligue1:{'stade brest 29':'Brest'},
 Portugal:{'sl benfica':'Benfica','santa clara azores':'Santa Clara','vicente barcelos':'Gil Vicente'},
 MLS:{'saint louis':'St. Louis CITY SC','new york rb':'Red Bull New York'},
 Brazil:{'atletico mineiro':'Atlético-MG',paranaense:'Athletico-PR'},
}

export function normalize(s){
 return String(s??'').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase()
  .replace(/&/g,' and ').replace(/[.'\u2019]/g,'').replace(/[^a-z0-9]+/g,' ').trim()
}
const ABBR={se:'southeastern',so:'southern'}
// Kalshi labels abbreviate: "Northwestern St.", "SE Louisiana", "Los Angeles L", "New York Y".
function tokenOk(k,e,first){
 if(k===e)return true
 if(k==='st')return first?e==='saint':(e==='state'||e==='saint')
 if(k in ABBR&&ABBR[k]===e)return true
 if(e in ABBR&&ABBR[e]===k)return true // ESPN abbreviates too: "SE Louisiana Lady Lions"
 if(k.length===1&&e.length>1&&e.startsWith(k))return true
 return false
}
function prefixOf(label,name){
 const k=normalize(label).split(' ').filter(Boolean),e=normalize(name).split(' ').filter(Boolean)
 if(!k.length||!e.length||k.length>e.length)return false
 return k.every((tok,i)=>tokenOk(tok,e[i],i===0))
}
// Does a Kalshi team label refer to this Linebook team? teams carry display names only
// (observations rows store H/A display names, not abbreviations).
export function teamMatches(league,label,teamName){
 if(!label||!teamName)return false
 const alias=ALIASES[league]?.[normalize(label)]
 if(alias&&normalize(alias)===normalize(teamName))return true
 return prefixOf(label,teamName)
}

const MONTHS={JAN:1,FEB:2,MAR:3,APR:4,MAY:5,JUN:6,JUL:7,AUG:8,SEP:9,OCT:10,NOV:11,DEC:12}
// Ticker: SERIES-YYMONDD[HHMM]TEAMS[Gn]. MLB tickers carry the scheduled start as HHMM Eastern
// (verified on Sep 2026 doubleheaders, e.g. KXMLBGAME-26SEP221305TBNYYG1 = 1:05 PM EDT).
export function parseEventTicker(ticker){
 const m=/^([A-Z0-9]+)-(\d{2})([A-Z]{3})(\d{2})(\d{4})?(.*)$/.exec(String(ticker||''))
 if(!m||!MONTHS[m[3]])return null
 const hhmm=m[5]&&+m[5].slice(0,2)<24&&+m[5].slice(2)<60?m[5]:null
 return {series:m[1],date:'20'+m[2]+'-'+String(MONTHS[m[3]]).padStart(2,'0')+'-'+m[4],hhmm,rest:hhmm?m[6]:(m[5]||'')+m[6]}
}
const etFmt=new Intl.DateTimeFormat('en-CA',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
export function easternParts(t){
 const p=Object.fromEntries(etFmt.formatToParts(new Date(t)).map(x=>[x.type,x.value]))
 return {date:p.year+'-'+p.month+'-'+p.day,minutes:+p.hour*60+ +p.minute}
}

const isTie=m=>/^tie$/i.test(String(m?.yes_sub_title||'').trim())||/-TIE$/.test(String(m?.ticker||''))
const isRegTime=m=>/^reg(ulation)?\.?\s*time\s*:/i.test(String(m?.yes_sub_title||''))
// Team markets of an event, or null if the event is not a plain game-winner event
// (e.g. "Reg Time:" markets from older listings, missing markets).
export function eventTeams(event){
 const ms=Array.isArray(event?.markets)?event.markets:[]
 if(!ms.length||ms.some(isRegTime))return null
 const teams=ms.filter(m=>!isTie(m)),tie=ms.find(isTie)||null
 if(teams.length!==2||!teams.every(m=>m.yes_sub_title))return null
 return {teams,tie}
}

// Match one Linebook game ({k,H,A,t}) against Kalshi events for its league.
// Returns {status:'matched',event,home,away,draw} or {status:'unmatched',reason}.
export function matchGame(league,game,events){
 const series=SERIES[league]
 if(!series)return {status:'unmatched',reason:'no Kalshi series mapped for league'}
 if(!game?.H||!game?.A||!Number.isFinite(game?.t))return {status:'unmatched',reason:'game missing team names or start'}
 const day=easternParts(game.t)
 const sameDay=[]
 for(const e of events||[]){
  const p=parseEventTicker(e?.event_ticker)
  if(!p||p.series!==series||p.date!==day.date)continue
  const et=eventTeams(e);if(!et)continue
  sameDay.push({e,p,et})
 }
 const pairHits=x=>{
  const [m1,m2]=x.et.teams
  const f=(m,name)=>teamMatches(league,m.yes_sub_title,name)
  // Each Kalshi market may fit the home team, the away team, both or neither.
  const h1=f(m1,game.H),a1=f(m1,game.A),h2=f(m2,game.H),a2=f(m2,game.A)
  const straight=h1&&a2,crossed=a1&&h2
  // "Florida" fits both Florida and Florida St.; use the assignment where each market fits
  // exactly one side when that singles out one orientation. If both markets fit both sides,
  // or both orientations stay possible, the event is ambiguous.
  let orient=null
  if(straight&&!crossed)orient='straight'
  else if(crossed&&!straight)orient='crossed'
  else if(straight&&crossed){
   const sUniq=(h1&&!a1)+(a2&&!h2),cUniq=(a1&&!h1)+(h2&&!a2)
   if(sUniq>cUniq)orient='straight'
   else if(cUniq>sUniq)orient='crossed'
  }
  return {straight,crossed,orient,fits:h1||a1||h2||a2}
 }
 const scored=sameDay.map(x=>({...x,...pairHits(x)}))
 const teamHits=scored.filter(x=>x.straight||x.crossed)
 if(!teamHits.length){
  // One team found on the date but not the other: name mismatch rather than no listing.
  const one=scored.some(x=>x.fits)
  return {status:'unmatched',reason:one?'only one team matched a Kalshi event on this date':'no Kalshi event for these teams on this date'}
 }
 if(teamHits.some(x=>!x.orient))return {status:'unmatched',reason:'team names ambiguous (both sides match both teams)'}
 let chosen=teamHits
 if(teamHits.length>1){
  // Same teams more than once on one date (doubleheader, or a series). Use the scheduled
  // Eastern start time in the ticker; without it, refuse to guess.
  const timed=teamHits.filter(x=>x.p.hhmm)
  if(timed.length!==teamHits.length)return {status:'unmatched',reason:'multiple Kalshi events for these teams on this date'}
  const near=timed.filter(x=>{const mm=+x.p.hhmm.slice(0,2)*60+ +x.p.hhmm.slice(2);return Math.abs(mm-day.minutes)<=45})
  if(near.length!==1)return {status:'unmatched',reason:near.length?'multiple Kalshi events near this start time':'no Kalshi event at this start time'}
  chosen=near
 }
 const hit=chosen[0]
 // Reverse check: the chosen event must not also fit another Linebook game on the slate.
 const [m1,m2]=hit.et.teams
 const home=hit.orient==='straight'?m1:m2
 const away=home===m1?m2:m1
 return {status:'matched',event:hit.e,event_ticker:hit.e.event_ticker,home,away,draw:hit.et.tie,orientation:hit.orient==='straight'?'as listed':'swapped'}
}

// Second pass: if two different Linebook games both match the same Kalshi event, neither is safe.
export function matchSlate(league,games,events){
 const out=new Map()
 for(const g of games)out.set(g,matchGame(league,g,events))
 const byEvent=new Map()
 for(const [g,m] of out)if(m.status==='matched')byEvent.set(m.event_ticker,[...(byEvent.get(m.event_ticker)||[]),g])
 for(const [ticker,gs] of byEvent)if(gs.length>1)for(const g of gs)out.set(g,{status:'unmatched',reason:'Kalshi event '+ticker+' matches more than one Linebook game'})
 return out
}

const num=x=>{if(x==null||x==='')return null;const n=Number(x);return Number.isFinite(n)?n:null}
const round=(x,d=4)=>x==null?null:Math.round(x*10**d)/10**d
// Price: prefer fixed-point dollar strings (current API), fall back to legacy integer cents.
function price(m,dollarsKey,centsKey){
 const d=num(m?.[dollarsKey])
 if(d!=null)return {cents:round(d*100,2),prob:round(d,4)}
 const c=num(m?.[centsKey])
 if(c!=null)return {cents:c,prob:round(c/100,4)}
 return {cents:null,prob:null}
}
export function parseMarket(m){
 if(!m)return null
 const bid=price(m,'yes_bid_dollars','yes_bid'),ask=price(m,'yes_ask_dollars','yes_ask'),last=price(m,'last_price_dollars','last_price')
 const twoSided=bid.prob!=null&&ask.prob!=null&&bid.prob>0&&ask.prob>0&&ask.prob<1&&bid.prob<=ask.prob
 return {ticker:m.ticker??null,team:m.yes_sub_title??null,market_status:m.status??null,
  yes_bid:bid.cents,yes_ask:ask.cents,yes_bid_prob:bid.prob,yes_ask_prob:ask.prob,
  mid_prob:twoSided?round((bid.prob+ask.prob)/2,4):null,
  last_price:last.cents,last_price_prob:last.prob,
  volume:num(m.volume_fp??m.volume),open_interest:num(m.open_interest_fp??m.open_interest)}
}

// Build the kalshi field for a snapshot. fetchedAt = local time the Kalshi response arrived.
export function kalshiQuote(league,match,timing,start){
 const base={source:'kalshi-public',requested_at:timing?.requested_at??null,fetched_at:timing?.fetched_at??null,
  response_date:timing?.response_date??null,cache:timing?.cache??null}
 if(!match||match.status!=='matched')return {...base,status:'unmatched',reason:match?.reason||'unmatched'}
 if(Number.isFinite(start)&&Number.isFinite(timing?.fetched_at)&&timing.fetched_at>=start)
  return {...base,status:'late',reason:'Kalshi response arrived at or after start; not a pregame quote',event_ticker:match.event_ticker}
 const q={...base,status:'matched',series:SERIES[league]??null,event_ticker:match.event_ticker,
  ticker:match.home.ticker,home:parseMarket(match.home),away:parseMarket(match.away)}
 if(isSoccer(league)||match.draw)q.draw=parseMarket(match.draw)
 // Home win implied by both books of a two-way market: average of home mid and 1 - away mid.
 if(!q.draw&&q.home?.mid_prob!=null&&q.away?.mid_prob!=null)q.home_consensus_prob=round((q.home.mid_prob+1-q.away.mid_prob)/2,4)
 return q
}
export const kalshiError=(reason,timing={})=>({source:'kalshi-public',status:'error',reason:String(reason||'error').slice(0,120),
 requested_at:timing.requested_at??null,fetched_at:timing.fetched_at??null})

// One batched read per league: open events with nested markets (best bid/ask per market).
export async function fetchLeagueEvents(league,{fetchImpl=fetch,timeoutMs=8000,maxPages=5}={}){
 const series=SERIES[league]
 const timing={requested_at:Date.now(),fetched_at:null,response_date:null,cache:null}
 if(!series)return {ok:false,error:'no Kalshi series mapped for league',events:[],timing}
 const events=[]
 let cursor=''
 try{
  for(let page=0;page<maxPages;page++){
   const url=KALSHI_BASE+'/events?series_ticker='+series+'&status=open&with_nested_markets=true&limit=200'+(cursor?'&cursor='+encodeURIComponent(cursor):'')
   const r=await fetchImpl(url,{signal:AbortSignal.timeout(timeoutMs),headers:{accept:'application/json'}})
   if(!r.ok)throw Error('HTTP '+r.status)
   const body=await r.json()
   if(!Array.isArray(body?.events))throw Error('unexpected Kalshi response')
   events.push(...body.events)
   timing.response_date=r.headers?.get?.('date')??timing.response_date
   timing.cache=r.headers?.get?.('x-cache')??timing.cache
   cursor=body.cursor||''
   if(!cursor)break
  }
  timing.fetched_at=Date.now()
  return {ok:true,events,timing,series}
 }catch(e){
  timing.fetched_at=Date.now()
  return {ok:false,error:e?.name==='TimeoutError'?'timeout':(e?.message||'fetch failed'),events:[],timing,series}
 }
}

// Attach Kalshi quotes to the window entries saved in this run. entries: [{entry,row,game}].
// Never throws; a failure marks those entries kalshi:{status:'error'} and leaves books intact.
// prefetched: an already completed fetchLeagueEvents result (started earlier in the same run).
export async function attachKalshi(league,entries,slateGames,{fetchImpl=fetch,prefetched=null}={}){
 const counts={matched:0,unmatched:0,error:0,late:0,skipped:0}
 const todo=entries.filter(x=>x?.entry&&x.entry.kalshi==null)
 counts.skipped=entries.length-todo.length
 if(!todo.length)return counts
 if(!SERIES[league]){for(const x of todo){x.entry.kalshi={status:'unmatched',reason:'no Kalshi series mapped for league'};counts.unmatched++}return counts}
 let res
 try{res=prefetched||await fetchLeagueEvents(league,{fetchImpl})}catch(e){res={ok:false,error:e?.message,timing:{}}}
 if(!res.ok){for(const x of todo){x.entry.kalshi=kalshiError(res.error,res.timing);counts.error++}return counts}
 let matches,byId=new Map()
 const key=g=>g?.id!=null?String(g.id):g
 try{
  // Slate games identify the same game by id; a saved game must not count as a second claimant.
  const pool=[...(slateGames||[])],seen=new Set(pool.map(key))
  for(const x of todo)if(!pool.includes(x.game)&&!seen.has(key(x.game))){pool.push(x.game);seen.add(key(x.game))}
  matches=matchSlate(league,pool,res.events)
  byId=new Map(pool.map(g=>[key(g),g]))
 }catch(e){for(const x of todo){x.entry.kalshi=kalshiError('match failed: '+e?.message,res.timing);counts.error++}return counts}
 for(const x of todo){
  try{
   // Lookahead guard: the snapshot itself must be pregame and the quote must arrive before start.
   if(!(x.entry.captured_at<x.row.t)){x.entry.kalshi={status:'late',reason:'snapshot not pregame'};counts.late++;continue}
   const q=kalshiQuote(league,matches.get(x.game)??matches.get(byId.get(key(x.game))),res.timing,x.row.t)
   x.entry.kalshi=q;counts[q.status]=(counts[q.status]||0)+1
  }catch(e){x.entry.kalshi=kalshiError('quote failed: '+e?.message,res.timing);counts.error++}
 }
 return counts
}
