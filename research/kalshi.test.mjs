// Offline tests for Kalshi quote logging. Fixtures are trimmed recordings of public Kalshi
// GET /events responses and the Linebook slate from Dec 14, 2026. No live calls.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import {SERIES,matchGame,matchSlate,parseMarket,kalshiQuote,fetchLeagueEvents,attachKalshi,parseEventTicker,teamMatches,easternParts} from '../kalshi.mjs'

let checks=0
const eq=(a,b,msg)=>{assert.deepEqual(a,b,msg);checks++}
const ok=(c,msg)=>{assert.ok(c,msg);checks++}
const fx=f=>JSON.parse(fs.readFileSync(new URL('./fixtures/kalshi/'+f,import.meta.url),'utf8'))
const rec=fx('events-2026-12-14.json').series
const slate=fx('slate-2026-12-14.json').leagues
const mlb=fx('mlb-doubleheader-2026-09.json').events
const pre=(k)=>slate[k].filter(g=>g.state==='pre')
const ev=(ticker,teams,extra={})=>({event_ticker:ticker,series_ticker:ticker.split('-')[0],markets:teams.map(([code,name,bid,ask])=>({ticker:ticker+'-'+code,yes_sub_title:name,yes_bid_dollars:bid,yes_ask_dollars:ask,status:'active',...extra}))})

// --- ticker / date parsing
eq(parseEventTicker('KXNBAGAME-26DEC14BKNDET'),{series:'KXNBAGAME',date:'2026-12-14',hhmm:null,rest:'BKNDET'})
eq(parseEventTicker('KXMLBGAME-26SEP221305TBNYYG1'),{series:'KXMLBGAME',date:'2026-09-22',hhmm:'1305',rest:'TBNYYG1'})
eq(parseEventTicker('garbage'),null)
// 00:00Z Dec 15 is 19:00 ET Dec 14.
eq(easternParts(Date.parse('2026-12-15T00:00:00Z')).date,'2026-12-14')

// --- exact matches on recorded data, every league on the recorded slate
const expect={NBA:11,NCAAM:10,NCAAW:10,NFL:1,NHL:5,EPL:1,LaLiga:1,SerieA:1,Portugal:1}
let totalMatched=0,totalGames=0
for(const [k,n] of Object.entries(expect)){
 const games=pre(k),m=matchSlate(k,games,rec[SERIES[k]]||[])
 const matched=games.filter(g=>m.get(g).status==='matched')
 eq(matched.length,n,k+' matched count on recorded slate')
 totalMatched+=matched.length;totalGames+=games.length
}
eq([totalMatched,totalGames],[41,49],'recorded slate: 41 of 49 pregame games matched')
{
 const g=slate.NBA.find(g=>g.A==='Brooklyn Nets'),m=matchGame('NBA',g,rec.KXNBAGAME)
 eq(m.status,'matched');eq(m.event_ticker,'KXNBAGAME-26DEC14BKNDET')
 eq(m.home.yes_sub_title,'Detroit');eq(m.away.yes_sub_title,'Brooklyn')
 // Soccer: home/away orientation from names, draw market kept.
 const s=slate.EPL.find(g=>g.state==='pre'),ms=matchGame('EPL',s,rec.KXEPLGAME)
 eq(ms.event_ticker,'KXEPLGAME-26DEC14HULTOT');eq(ms.home.yes_sub_title,'Hull City');eq(ms.away.yes_sub_title,'Tottenham');eq(ms.draw.yes_sub_title,'Tie')
 // Neutral site, home/away swapped in Kalshi title.
 const n=slate.NCAAM.find(g=>g.A==='Santa Clara Broncos'),mn=matchGame('NCAAM',n,rec.KXNCAAMBGAME)
 eq(mn.event_ticker,'KXNCAAMBGAME-26DEC14MCNSSCU');eq(mn.home.yes_sub_title,'McNeese')
}

// --- name rules
eq(teamMatches('NBA','Los Angeles L','Los Angeles Lakers'),true,'initial abbreviation')
eq(teamMatches('NBA','Los Angeles C','LA Clippers'),true,'alias')
eq(teamMatches('NBA','Los Angeles C','Los Angeles Lakers'),false,'alias does not leak to the other LA team')
eq(teamMatches('NCAAM','Northwestern St.','Northwestern State Demons'),true)
eq(teamMatches('NCAAW','Southeastern Louisiana','SE Louisiana Lady Lions'),true,'ESPN-side abbreviation')
eq(teamMatches('NCAAM','Tennessee-Martin','UT Martin Skyhawks'),true,'alias')
eq(teamMatches('NCAAM','Ohio','Ohio State Buckeyes'),true,'prefix alone is ambiguous globally; resolved per game')
eq(teamMatches('NHL','Buffalo','Ottawa Senators'),false)

// --- missing: teams not listed on Kalshi
{
 const g=slate.NCAAM.find(g=>g.A==='Cameron Aggies')
 eq(matchGame('NCAAM',g,rec.KXNCAAMBGAME),{status:'unmatched',reason:'no Kalshi event for these teams on this date'})
 eq(matchGame('NRL',{H:'A',A:'B',t:Date.now()} ,[]).status,'unmatched')
}

// --- wrong date: same teams on another day must not match
{
 const g={...slate.NBA.find(g=>g.A==='Brooklyn Nets'),t:Date.parse('2026-12-17T00:00:00Z')}
 eq(matchGame('NBA',g,rec.KXNBAGAME).status,'unmatched','Dec 16 ET game does not take the Dec 14 event')
 // Washington @ Boston exists on Dec 14 and Dec 16; each date picks its own event.
 const wb=slate.NBA.find(g=>g.A==='Washington Wizards')
 eq(matchGame('NBA',wb,rec.KXNBAGAME).event_ticker,'KXNBAGAME-26DEC14WASBOS')
 const later=[...rec.KXNBAGAME,ev('KXNBAGAME-26DEC16WASBOS',[['WAS','Washington','0.1900','0.2000'],['BOS','Boston','0.7900','0.8100']])]
 eq(matchGame('NBA',{...wb,t:Date.parse('2026-12-17T00:30:00Z')},later).event_ticker,'KXNBAGAME-26DEC16WASBOS')
 eq(matchGame('NBA',wb,later).event_ticker,'KXNBAGAME-26DEC14WASBOS')
}

// --- ambiguous team names: both sides fit both teams -> refuse
{
 const t=Date.parse('2026-12-15T00:00:00Z')
 // Florida vs Florida St. is resolved by the more specific label.
 const fla=[ev('KXNCAAMBGAME-26DEC14FLAFLST',[['FLA','Florida','0.4000','0.4100'],['FLST','Florida St.','0.6000','0.6100']])]
 const mf=matchGame('NCAAM',{H:'Florida State Seminoles',A:'Florida Gators',t},fla)
 eq(mf.status,'matched');eq(mf.home.yes_sub_title,'Florida St.');eq(mf.away.yes_sub_title,'Florida')
 // Both labels fit both teams: refuse.
 const events=[ev('KXNCAAMBGAME-26DEC14MIAMIA',[['MIA1','Miami','0.4000','0.4100'],['MIA2','Miami','0.6000','0.6100']])]
 const g={H:'Miami (OH) RedHawks',A:'Miami Hurricanes',t}
 const m=matchGame('NCAAM',g,events)
 eq(m.status,'unmatched');ok(/ambiguous/.test(m.reason),'ambiguous names refused')
 // Miami (FL) alias resolves to Miami Hurricanes only.
 const ev2=[ev('KXNCAAMBGAME-26DEC14MIAOHMIA',[['MOH','Miami (OH)','0.4000','0.4100'],['MIA','Miami (FL)','0.6000','0.6100']])]
 const m2=matchGame('NCAAM',{H:'Miami Hurricanes',A:'Miami (OH) RedHawks',t},ev2)
 eq(m2.status,'matched');eq(m2.home.yes_sub_title,'Miami (FL)');eq(m2.away.yes_sub_title,'Miami (OH)')
}

// --- doubleheader / same teams twice on one date (recorded MLB Sep 22, 2026)
{
 const g1={H:'New York Yankees',A:'Tampa Bay Rays',t:Date.parse('2026-09-22T17:05:00Z')} // 1:05 PM EDT
 const g2={H:'New York Yankees',A:'Tampa Bay Rays',t:Date.parse('2026-09-22T23:05:00Z')} // 7:05 PM EDT
 eq(matchGame('MLB',g1,mlb).event_ticker,'KXMLBGAME-26SEP221305TBNYYG1')
 eq(matchGame('MLB',g2,mlb).event_ticker,'KXMLBGAME-26SEP221905TBNYYG2')
 const gm={...g1,t:Date.parse('2026-09-22T20:30:00Z')} // between the two, >45 min from both
 const mm=matchGame('MLB',gm,mlb)
 eq(mm.status,'unmatched');ok(/start time/.test(mm.reason))
 // Two same-day events without a ticker start time: refuse.
 const a=ev('KXNHLGAME-26DEC14BUFOTT',[['BUF','Buffalo','0.41','0.42'],['OTT','Ottawa','0.58','0.59']])
 const b={...a,event_ticker:'KXNHLGAME-26DEC14OTTBUF'}
 const md=matchGame('NHL',{H:'Ottawa Senators',A:'Buffalo Sabres',t:Date.parse('2026-12-14T19:00:00Z')},[a,b])
 eq(md.status,'unmatched');ok(/multiple/.test(md.reason))
 // Swapped home/away listing of a series game on another date stays separate (Sep 25 vs Sep 26).
 const bal={H:'New York Yankees',A:'Baltimore Orioles',t:Date.parse('2026-09-26T00:05:00Z')}
 eq(matchGame('MLB',bal,mlb).event_ticker,'KXMLBGAME-26SEP251905BALNYY')
}

// --- one Kalshi event claimed by two Linebook games -> both unmatched
{
 const events=[ev('KXNHLGAME-26DEC14BUFOTT',[['BUF','Buffalo','0.41','0.42'],['OTT','Ottawa','0.58','0.59']])]
 const g1={id:'1',H:'Ottawa Senators',A:'Buffalo Sabres',t:Date.parse('2026-12-14T19:00:00Z')}
 const g2={id:'2',H:'Ottawa Senators',A:'Buffalo Sabres',t:Date.parse('2026-12-14T23:00:00Z')}
 const m=matchSlate('NHL',[g1,g2],events)
 eq(m.get(g1).status,'unmatched');eq(m.get(g2).status,'unmatched');ok(/more than one/.test(m.get(g1).reason))
}

// --- quote parsing
{
 const ott=rec.KXNHLGAME.find(e=>e.event_ticker==='KXNHLGAME-26DEC14BUFOTT').markets.find(m=>m.yes_sub_title==='Ottawa')
 const q=parseMarket(ott)
 eq(q.yes_bid,Math.round(Number(ott.yes_bid_dollars)*10000)/100);eq(q.yes_ask_prob,Number(ott.yes_ask_dollars))
 eq(q.mid_prob,Math.round((Number(ott.yes_bid_dollars)+Number(ott.yes_ask_dollars))/2*1e4)/1e4)
 ok(q.volume>0&&q.open_interest>0,'volume and open interest parsed from *_fp strings')
 // Legacy integer-cent fields still parse.
 eq(parseMarket({ticker:'X',yes_bid:41,yes_ask:42}).yes_bid_prob,0.41)
 // One-sided book (no bid): no mid.
 eq(parseMarket({ticker:'X',yes_bid_dollars:'0.0000',yes_ask_dollars:'0.0100'}).mid_prob,null)
 eq(parseMarket({ticker:'X'}).yes_bid,null)
 // Full quote shape
 const g=slate.NBA.find(g=>g.A==='Brooklyn Nets'),m=matchGame('NBA',g,rec.KXNBAGAME)
 const timing={requested_at:g.t-700000,fetched_at:g.t-699000,response_date:'Mon, 14 Dec 2026 18:51:39 GMT',cache:'Miss from cloudfront'}
 const full=kalshiQuote('NBA',m,timing,g.t)
 eq(full.status,'matched');eq(full.ticker,m.home.ticker);eq(full.fetched_at,timing.fetched_at)
 ok(Number.isFinite(full.home_consensus_prob),'two-way consensus present')
 eq(full.draw,undefined)
 const s=slate.EPL.find(g=>g.state==='pre'),qs=kalshiQuote('EPL',matchGame('EPL',s,rec.KXEPLGAME),{...timing,requested_at:s.t-700000,fetched_at:s.t-699000},s.t)
 eq(qs.draw.team,'Tie');eq(qs.home_consensus_prob,undefined,'soccer has no two-way consensus')
 // Lookahead: response at/after start is not stored as a pregame quote.
 const late=kalshiQuote('NBA',m,{...timing,fetched_at:g.t},g.t)
 eq(late.status,'late');eq(late.home,undefined)
}

// --- fetch: batching, pagination, errors (mock fetch only)
{
 const calls=[]
 const mock=async url=>{calls.push(url);return new Response(JSON.stringify({events:rec.KXNHLGAME,cursor:''}),{status:200,headers:{date:'Mon, 14 Dec 2026 18:51:39 GMT'}})}
 const r=await fetchLeagueEvents('NHL',{fetchImpl:mock})
 eq(r.ok,true);eq(r.events.length,rec.KXNHLGAME.length);eq(calls.length,1)
 ok(/series_ticker=KXNHLGAME/.test(calls[0])&&/with_nested_markets=true/.test(calls[0])&&calls[0].startsWith('https://api.elections.kalshi.com/trade-api/v2/events'))
 eq(r.timing.response_date,'Mon, 14 Dec 2026 18:51:39 GMT')
 const bad=await fetchLeagueEvents('NHL',{fetchImpl:async()=>new Response('nope',{status:503})})
 eq(bad.ok,false);eq(bad.error,'HTTP 503')
 const thr=await fetchLeagueEvents('NHL',{fetchImpl:async()=>{throw Error('ECONNRESET')}})
 eq(thr.ok,false)
 const weird=await fetchLeagueEvents('NHL',{fetchImpl:async()=>Response.json({hello:1})})
 eq(weird.ok,false)
 let pages=0
 const paged=await fetchLeagueEvents('NHL',{fetchImpl:async()=>{pages++;return Response.json({events:[rec.KXNHLGAME[0]],cursor:pages<3?'c'+pages:''})}})
 eq([paged.events.length,pages],[3,3],'follows cursor')
}

// --- attachKalshi: statuses, error isolation, idempotency
{
 const g=slate.NBA.find(g=>g.A==='Brooklyn Nets')
 const mk=()=>{const entry={label:'T-60',now:g.t-1800000,captured_at:g.t-1800000,books:g.books,kalshi:null};return {entry,row:{t:g.t},game:{...g,k:'NBA'}}}
 const good=async()=>Response.json({events:rec.KXNBAGAME,cursor:''})
 let x=mk();let c=await attachKalshi('NBA',[x],slate.NBA,{fetchImpl:good})
 eq(x.entry.kalshi.status,'matched');eq(c.matched,1)
 // idempotent: an entry that already has a Kalshi field is never rewritten, and no fetch happens.
 const before=JSON.stringify(x.entry)
 let fetched=0
 c=await attachKalshi('NBA',[x],slate.NBA,{fetchImpl:async()=>{fetched++;return good()}})
 eq(JSON.stringify(x.entry),before);eq(fetched,0);eq(c.skipped,1)
 // error isolation
 x=mk();c=await attachKalshi('NBA',[x],slate.NBA,{fetchImpl:async()=>{throw Error('down')}})
 eq(x.entry.kalshi.status,'error');eq(c.error,1);eq(x.entry.books,g.books,'book snapshot untouched')
 x=mk();c=await attachKalshi('NBA',[x],slate.NBA,{fetchImpl:async()=>new Response('',{status:429})})
 eq(x.entry.kalshi.status,'error');eq(x.entry.kalshi.reason,'HTTP 429')
 // unmatched
 const cam=slate.NCAAM.find(g=>g.A==='Cameron Aggies')
 const y={entry:{label:'T-15',captured_at:cam.t-600000,books:[],kalshi:null},row:{t:cam.t},game:cam}
 c=await attachKalshi('NCAAM',[y],slate.NCAAM,{fetchImpl:async()=>Response.json({events:rec.KXNCAAMBGAME})})
 eq(y.entry.kalshi.status,'unmatched');ok(y.entry.kalshi.reason)
 // unmapped league: no fetch
 let n=0
 const z={entry:{label:'T-5',captured_at:1,books:[],kalshi:null},row:{t:10},game:{H:'A',A:'B',t:10}}
 await attachKalshi('NRL',[z],[],{fetchImpl:async()=>{n++;return good()}})
 eq(z.entry.kalshi.status,'unmatched');eq(n,0)
 // lookahead: Kalshi arriving after start is marked late, no prices stored
 x=mk()
 await attachKalshi('NBA',[x],slate.NBA,{prefetched:{ok:true,events:rec.KXNBAGAME,timing:{requested_at:g.t-1000,fetched_at:g.t+5}}})
 eq(x.entry.kalshi.status,'late');eq(x.entry.kalshi.home,undefined)
 // lookahead: snapshot itself not pregame
 x=mk();x.entry.captured_at=g.t
 await attachKalshi('NBA',[x],slate.NBA,{fetchImpl:good})
 eq(x.entry.kalshi.status,'late')
 // nothing to do: no fetch
 n=0;await attachKalshi('NBA',[],slate.NBA,{fetchImpl:async()=>{n++;return good()}});eq(n,0)
}

console.log(checks+' Kalshi unit checks passed')
