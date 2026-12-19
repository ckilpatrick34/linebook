import assert from 'node:assert/strict'
import slate from '../api/slate.mjs'

const clock=Date.now,fetcher=global.fetch
try{
 const now=Date.parse('2026-12-17T23:00Z')
 Date.now=()=>now
 const side={close:{line:'99',odds:555}}
 const close={moneyline:{home:side,away:side,draw:side},pointSpread:{home:side},
  total:{over:{close:{line:'o99',odds:555}},under:side}}
 const team=n=>({moneyLine:n,current:{moneyLine:{american:String(n)}}})
 const current={homeTeamOdds:team(-140),awayTeamOdds:team(120),drawOdds:team(300),
  spread:-2.5,overUnder:100,overOdds:-110,underOdds:-115}
 for(const board of [true,false]){
  const root='http://sports.core.api.espn.com/v2/sports/soccer/leagues/eng.1/'
  const ref=root+'events/1/competitions/1/odds/100?lang=en'
  async function read(fields,summary=[],mutate=()=>{}){
   const items=[{provider:{name:'test'},...fields}]
   if(!board){
    items[0].$ref=ref
    for(const side of ['home','away']){
     const key=side+'TeamOdds'
     items[0][key]={...items[0][key],team:{$ref:root+'seasons/2026/teams/'+side}}
    }
    mutate(items)
   }
   const events=[{id:'1',competitions:[{id:'1',date:new Date(now+900000).toISOString(),
    status:{type:{state:'pre'}},odds:board?items:summary,
    competitors:['home','away'].map(homeAway=>({homeAway,id:homeAway,team:{}}))}]}]
   global.fetch=async url=>({ok:true,json:async()=>url.includes('/scoreboard')?{events}:{items:board?[]:items}})
   let result
   await slate({query:{league:'EPL'}},{setHeader(){},json(x){result=x}})
   assert.equal(result.quotePolicy,'exclude-close-v1.3')
   return result.games[0]
  }
  const base=await read(current)
  assert.equal(base.oddsRequest.complete,1)
  const feed=board?'scoreboard':'eventOdds'
  assert.deepEqual(base.books[0].winnerSource,{feed,home:'both',away:'both',draw:'both'})
  const mix=await read({...current,homeTeamOdds:{moneyLine:-140},awayTeamOdds:{current:team(120).current}})
  assert.deepEqual(mix.books[0].winnerSource,{feed,home:'flat',away:'current',draw:'both'})
  if(!board){
   for(const bad of [ref.replace('eng.1','esp.1'),ref.replace('events/1','events/10'),
    ref.replace('competitions/1','competitions/2'),ref.replace('espn.com','espn.com.invalid')]){
    const result=await read(current,[],items=>items.push({...items[0],$ref:bad}))
    assert.equal(result.oddsRequest.status,'identityMismatch')
    assert.deepEqual(result.books,[])
   }
   const swapped=await read(current,[],([o])=>{o.homeTeamOdds.team=o.awayTeamOdds.team})
   assert.equal(swapped.oddsRequest.status,'identityMismatch')
   for(const mutate of [([o])=>delete o.$ref,([o])=>delete o.awayTeamOdds.team]){
    const missing=await read(current,[],mutate)
    assert.equal(missing.oddsRequest.status,'identityMissing')
    assert.deepEqual(missing.books,[])
   }
   const summary={provider:{name:'Test'},spread:-2.5,overUnder:100,...close}
   const drawOnly={...summary,drawOdds:team(300)}
   assert.deepEqual((await read(current,[drawOnly])).books,base.books)
   for(const bad of [{drawOdds:team(310)},{spread:1},{overUnder:99},{homeTeamOdds:team(130)},{overOdds:120},{homeTeamOdds:{...team(135),moneyLine:145}}]){
    assert.deepEqual((await read(current,[{...drawOnly,...bad}])).books,[])
   }
   assert.deepEqual((await read({...current,awayTeamOdds:null},[drawOnly])).books,[])
   assert.deepEqual((await read(current,[drawOnly,{...drawOnly,drawOdds:team(320)}])).books,[])
   assert.deepEqual((await read(current,[summary])).books,base.books)
   assert.deepEqual((await read(current,[{...summary,spread:3}])).books,[])
   assert.deepEqual((await read(current,[{...summary,homeTeamOdds:team(115)}])).books,[])
  }
  assert.deepEqual((await read({...current,...close})).books,base.books)
  assert.deepEqual((await read(close)).books,[])
  const conflict=await read({...current,...close,homeTeamOdds:{...team(115),moneyLine:110},
   current:{total:{american:'101'}}})
  assert.equal(conflict.oddsRequest.complete,0)
  assert.equal(conflict.books[0].winnerSource.home,null)
  for(const key of ['home','total','over','under'])assert.equal(conflict.books[0][key],null)
  const partial=await read({...current,...close,awayTeamOdds:null})
  assert.equal(partial.books[0].away,null)
  assert.equal(partial.oddsRequest.complete,0)
 }
}finally{Date.now=clock;global.fetch=fetcher}
