import assert from 'node:assert/strict'
import {collegeSchedule} from '../college-schedule.mjs'
import slate from '../api/slate.mjs'

const entry=(value,startDate,endDate)=>({value,startDate,endDate})
const calendar=[
 {value:'2',entries:[entry('1','2025-08-23T07:00Z','2025-09-02T06:59Z')]},
 {value:'3',entries:['1','999'].map(n=>entry(n,'2025-12-18T08:00Z','2026-01-21T07:59Z'))}]
function event(id,date){
 const competitors=['away','home'].map((homeAway,i)=>({id:String(i+1),homeAway,score:String(i+1),team:{}}))
 return {id,competitions:[{date,id,competitors,status:{type:{completed:true}}}]}
}
const bowl=event('b','2026-01-02T01:00Z')
const prior=Array.from({length:20},(_,i)=>event(String(i),'2025-08-30T20:00Z'))
async function read(url){
 const q=new URL(url).searchParams,type=+q.get('seasontype'),week=+q.get('week')
 if(q.get('dates')==='2024')return {season:{year:2024,type},week:{number:week},leagues:[{calendar:[{value:'2',entries:[entry('1','2024-08-20T00:00Z','2024-09-01T00:00Z')]}]}],events:[]}
 assert.equal(q.get('dates'),'2025')
 assert.equal(q.get('groups'),'80')
 return {season:{year:2025,type},week:{number:week},leagues:[{calendar}],
  events:type===2?prior:[bowl,event('later','2026-01-02T12:00Z')]}
}
const day=fn=>collegeSchedule('20260101','20260101',fn)
assert.deepEqual(await day(read),[bowl])
await assert.rejects(day(async u=>({...await read(u),week:{number:8}})),/week/)
await assert.rejects(day(async u=>({...await read(u),leagues:[]})),/calendar/)
await assert.rejects(day(async u=>{
 if(u.includes('week=999'))throw Error('offline')
 return read(u)
}),/offline/)
await assert.rejects(day(async u=>{
 const data=await read(u)
 if(u.includes('week=999'))data.events=[event('b','2026-01-02T01:05Z')]
 return data
}),/Conflicting/)
const now=Date.now,fetcher=global.fetch
try{
 Date.now=()=>Date.parse('2026-01-01T16:00Z')
 global.fetch=async url=>({ok:true,json:()=>read(url)})
 let result
 await slate({query:{league:'NCAAF',history:'1'}},{setHeader(){},json(x){result=x}})
 assert.equal(result.n,20)
 assert.deepEqual(Object.keys(result.models),['b'])
 const t=Date.parse(bowl.competitions[0].date)
 const root='https://sports.core.api.espn.com/v2/sports/football/leagues/college-football/'
 const team=id=>({team:{$ref:root+'teams/'+id},moneyLine:-110})
 const item={$ref:root+'events/b/competitions/b/odds/1',provider:{name:'Example'},homeTeamOdds:team('2'),awayTeamOdds:team('1')}
 bowl.competitions[0].status.type={state:'pre',completed:false}
 for(const bad of [null,{$ref:root+'events/b/competitions/c/odds/1'},{homeTeamOdds:team('1')},{awayTeamOdds:{moneyLine:120}}]){
  let calls=0,cache
  global.fetch=async url=>{
   if(url.includes('/scoreboard'))return Response.json(await read(url))
   calls++
   assert.equal(url,root+'events/b/competitions/b/odds?limit=100')
   return Response.json({items:bad?[item,{...item,...bad}]:[item]})
  }
  const query={league:'NCAAF',quoteStart:String(t)}
  await slate({query},{setHeader(k,v){cache=v},json(x){result=x}})
  assert.equal(cache,'private, no-store')
  assert.equal(result.quoteStart,t)
  assert.equal(result.games.length,1)
  assert.equal(result.games[0].oddsRequest.complete,bad?0:1)
  if(bad)assert.match(result.games[0].oddsRequest.status,/^identity/)
  await slate({query:{...query,quoteStart:String(t+60000)}},{setHeader(){},json(x){result=x}})
  assert.deepEqual(result.games,[])
  assert.equal(calls,1)
 }
}finally{Date.now=now;global.fetch=fetcher}
