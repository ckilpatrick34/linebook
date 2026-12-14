// Live dry run: fetch today's Linebook slate (scope=windows) and Kalshi open events, match, print.
// Read-only. Does not read or write observations.json. Public endpoints only, no keys.
//   node research/kalshi-dry-run.mjs [--all]    (--all also tries games already started, marked)
import {SERIES,matchSlate,kalshiQuote,fetchLeagueEvents} from '../kalshi.mjs'
const base='https://linebook-nine.vercel.app/api/slate'
const all=process.argv.includes('--all')
const {catalog}=await (await fetch(base)).json()
const totals={games:0,matched:0,unmatched:0,error:0}
const reasons={}
for(const k of Object.keys(catalog)){
 const board=await (await fetch(base+'?league='+encodeURIComponent(k)+'&scope=windows')).json()
 const games=(board.games||[]).filter(g=>all||g.state==='pre')
 if(!games.length)continue
 if(!SERIES[k]){console.log(k+': '+games.length+' games, no Kalshi series mapped');totals.games+=games.length;totals.unmatched+=games.length;continue}
 const res=await fetchLeagueEvents(k)
 if(!res.ok){console.log(k+': Kalshi error '+res.error);totals.games+=games.length;totals.error+=games.length;continue}
 const matches=matchSlate(k,board.games||[],res.events)
 let ok=0
 const lines=[]
 for(const g of games){
  const m=matches.get(g)
  if(m.status==='matched'){ok++
   const q=kalshiQuote(k,m,res.timing,Infinity)
   lines.push('  MATCH '+g.A+' @ '+g.H+(g.state!=='pre'?' ['+g.state+']':'')+' -> '+m.event_ticker+' | home '+q.home.team+' '+q.home.yes_bid+'/'+q.home.yes_ask+' | away '+q.away.team+' '+q.away.yes_bid+'/'+q.away.yes_ask+(q.draw?' | draw '+q.draw.yes_bid+'/'+q.draw.yes_ask:''))
  }else{reasons[m.reason]=(reasons[m.reason]||0)+1;lines.push('  ----- '+g.A+' @ '+g.H+(g.state!=='pre'?' ['+g.state+']':'')+' : '+m.reason)}
 }
 totals.games+=games.length;totals.matched+=ok;totals.unmatched+=games.length-ok
 console.log(k+' ('+SERIES[k]+'): matched '+ok+' / '+games.length+', Kalshi open events '+res.events.length+', fetch '+(res.timing.fetched_at-res.timing.requested_at)+' ms')
 console.log(lines.join('\n'))
}
console.log('\nTOTAL games '+totals.games+', matched '+totals.matched+', unmatched '+totals.unmatched+', Kalshi errors '+totals.error)
console.log('Unmatched reasons: '+Object.entries(reasons).map(([r,n])=>r+' ('+n+')').join('; '))
