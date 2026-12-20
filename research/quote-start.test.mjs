import assert from 'node:assert/strict'
import slate from '../api/slate.mjs'
const clock=Date.now,original=global.fetch
try{
 const now=Date.parse('2026-12-19T08:00Z'),start=Date.parse('2026-12-20T02:00Z')
 Date.now=()=>now
 const events=Array.from({length:42},(_,i)=>({id:String(i),competitions:[{id:String(i),
  date:new Date(i<40?start-3600000:start).toISOString(),status:{type:{state:'pre'}},
  competitors:['home','away'].map(homeAway=>({id:homeAway,homeAway,team:{}}))}]}))
 let calls=[]
 global.fetch=async url=>{
  if(url.includes('/scoreboard'))return {ok:true,json:async()=>({events})}
  const id=url.split('/').at(-2)
  calls.push(id)
  if(id==='41')throw new DOMException('timeout','TimeoutError')
  return {ok:true,json:async()=>({items:[{provider:{name:'DraftKings'},homeTeamOdds:{moneyLine:120},awayTeamOdds:{moneyLine:-140}}]})}
 }
 async function read(query){
  calls=[]
  let code=200,cache,data
  await slate({query},{setHeader(k,v){if(k==='Cache-Control')cache=v},status(c){code=c;return this},json(x){data=x}})
  return {code,cache,data}
 }
 for(const league of ['NCAAM','NCAAW','NBA','NHL']){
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
  for(const bad of [{league:'NFL'},{history:'1'},...['',String(now),String(start+14400000),[String(start)]].map(quoteStart=>({quoteStart}))]){
   assert.equal((await read({league,quoteStart:String(start),...bad})).code,400)
   assert.equal(calls.length,0)
  }
 }
}finally{Date.now=clock;global.fetch=original}
