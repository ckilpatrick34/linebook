import assert from 'node:assert/strict'
import slate from '../api/slate.mjs'
const clock=Date.now,original=global.fetch
try{
 const now=Date.parse('2026-12-19T08:00Z'),start=Date.parse('2026-12-20T02:00Z')
 Date.now=()=>now
 const events=Array.from({length:42},(_,i)=>({id:String(i),competitions:[{id:String(i),
  date:new Date(i<40?start-3600000:start).toISOString(),status:{type:{state:'pre'}},
  competitors:['home','away'].map(homeAway=>({id:homeAway==='home'?'1':'2',homeAway,team:{}}))}]}))
 let calls=[],fault=''
 global.fetch=async url=>{
  if(url.includes('/scoreboard')){
   const rows=structuredClone(events)
   if(fault==='fallback')rows[40].competitions[0].odds=[{provider:{name:'Other'},homeTeamOdds:{moneyLine:150},awayTeamOdds:{moneyLine:-170}}]
   return {ok:true,json:async()=>({events:rows})}
  }
  const id=url.split('/').at(-2)
  calls.push(id)
  if(id==='41')throw new DOMException('timeout','TimeoutError')
  const root=url.split('/events/')[0]+'/'
  const team=side=>({$ref:root+'seasons/2027/teams/'+side})
  const item={$ref:root+'events/'+id+'/competitions/'+id+'/odds/100',
   provider:{name:'DraftKings'},homeTeamOdds:{moneyLine:120,team:team('1')},
   awayTeamOdds:{moneyLine:-140,team:team('2')}}
  if(url.includes('/soccer/')&&fault!=='noDraw')item.drawOdds={moneyLine:250}
  const items=[item]
  if(fault==='conflict')items.push({...item,spread:-3})
  if(fault==='repeat')items.push({...item})
  if(fault==='partial'||fault==='none')delete item.homeTeamOdds.moneyLine
  if(fault==='partial')item.spread=-3
  if(fault==='fallback'){
   item.homeTeamOdds.team=team('2')
  }
  if(fault==='missing')delete item.awayTeamOdds.team
  if(fault==='swap')item.homeTeamOdds.team=team('2')
  if(fault==='league')item.$ref=item.$ref.replace('/leagues/','/leagues/wrong/')
  if(fault==='mixed')items.push({...item,$ref:item.$ref.replace('/events/'+id,'/events/9')})
  if(fault==='competition')item.$ref=item.$ref.replace('/competitions/'+id,'/competitions/9')
  return {ok:true,json:async()=>({items})}
 }
 async function read(query){
  calls=[]
  let code=200,cache,data
  await slate({query},{setHeader(k,v){if(k==='Cache-Control')cache=v},status(c){code=c;return this},json(x){data=x}})
  return {code,cache,data}
 }
 for(const league of ['NCAAM','NCAAW','NBA','NFL','NHL','LaLiga']){
  const all=await read({league})
  assert.equal(all.data.games.length,42)
  assert.equal(all.data.games[40].oddsRequest.status,'capped')
  assert.equal(calls.length,40)
  const q=await read({league,quoteStart:String(start)})
  assert.equal(q.cache,'private, no-store')
  assert.equal(q.data.quoteStart,start)
  assert.deepEqual(calls,['40','41'])
  assert.deepEqual(q.data.games.map(g=>g.oddsRequest.status),['entries','timeout'])
  assert.equal(q.data.games[0].oddsRequest.complete,1)
  assert.equal(q.data.games[0].oddsRequest.sourceTime,null)
  // An independent invocation must request the same event again.
  Date.now=()=>now+30000
  const retry=await read({league,quoteStart:String(start)})
  assert.deepEqual(calls,['40','41'])
  assert.equal(retry.cache,'private, no-store')
  assert.equal(retry.data.now,now+30000)
  assert.equal(retry.data.games[0].oddsRequest.sourceTime,null)
  Date.now=()=>now
  assert.deepEqual((await read({league,quoteStart:String(start+1)})).data.games,[])
  if(league==='LaLiga'){
   assert.equal(q.data.games[0].books[0].draw,250)
   assert.equal(q.data.quotePolicy,'exclude-close-v1.3')
   fault='noDraw'
   assert.equal((await read({league,quoteStart:String(start)})).data.games[0].oddsRequest.complete,0)
   fault='swap'
   assert.equal((await read({league,quoteStart:String(start)})).data.games[0].oddsRequest.status,'identityMismatch')
   fault=''
  }
  if(['NBA','NFL','NHL','NCAAM','NCAAW'].includes(league)){
   fault='fallback'
   const [fallback]=(await read({league,quoteStart:String(start)})).data.games
   assert.equal(fallback.oddsRequest.status,'identityMismatch')
   assert.deepEqual(fallback.books.map(b=>[b.book,b.home,b.away]),[['Other',150,-170]])
   for(fault of ['missing','swap','league','mixed','competition']){
    const [g]=(await read({league,quoteStart:String(start)})).data.games
    assert.equal(g.oddsRequest.status,fault==='missing'?'identityMissing':'identityMismatch')
    assert.deepEqual(g.books,[])
   }
   for(const [scenario,reason] of Object.entries({conflict:'conflictingBrand',repeat:'complete',
    partial:'incompleteSides',none:'noNormalizedRows',swap:'identityMismatch'})){
    fault=scenario
    const [g,outage]=(await read({league,quoteStart:String(start)})).data.games
    assert.equal(g.oddsRequest.winnerReason,reason)
    assert.equal(g.oddsRequest.complete,scenario==='repeat'?1:0)
    assert.equal(outage.oddsRequest.winnerReason,'timeout')
    if(scenario==='conflict')assert.deepEqual(g.books,[])
   }
   fault=''
  }
  for(const bad of [{league:'MLB'},{history:'1'},...['',String(now),String(start+14400000),[String(start)]].map(quoteStart=>({quoteStart}))]){
   assert.equal((await read({league,quoteStart:String(start),...bad})).code,400)
   assert.equal(calls.length,0)
  }
 }
}finally{Date.now=clock;global.fetch=original}
