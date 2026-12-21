import assert from 'node:assert/strict'
import slate from '../api/slate.mjs'
const fetcher=global.fetch,clock=Date.now
try{
 const now=Date.parse('2026-12-13T11:00Z')
 Date.now=()=>now
 const events=Array.from({length:42},(_,n)=>({id:String(n),competitions:[{id:String(n),date:new Date(now+3600000+n*1000).toISOString(),status:{type:{state:'pre'}},competitors:['home','away'].map(homeAway=>({id:homeAway==='home'?'1':'2',homeAway,team:{}}))}]}))
 const pair={provider:{name:'test'},homeTeamOdds:{moneyLine:110},awayTeamOdds:{moneyLine:-120}}
 let calls=0
 global.fetch=async url=>{
  if(url.includes('/scoreboard'))return {ok:true,json:async()=>({events})}
  calls++
  const id=Number(url.split('/').at(-2))
  if(id===0)throw new DOMException('timeout','TimeoutError')
  if(id===1)return {ok:false,status:503}
  if(id===2)throw Error('network')
  if(id===3)return {ok:true,json:async()=>({items:null})}
  return {ok:true,json:async()=>({items:id===4?[pair,pair]:id===5?[{...pair,awayTeamOdds:null,spread:3}]:[]})}
 }
 for(const league of ['MLB','NCAAW','EPL','NFL','NHL','NCAAM']){
  calls=0
  let games
  await slate({query:{league}},{setHeader(){},json(x){games=x.games}})
  assert.equal(calls,40)
  const a=games.map(g=>g.oddsRequest)
  const status=league!=='MLB'?'identityMissing':'entries'
  assert.deepEqual(a.slice(0,7).map(x=>x.status),['timeout','httpError','failed','malformed',status,status,'empty'])
  assert.equal(a[4].complete,league!=='MLB'?0:1)
  assert.equal(a[5].complete,0)
  assert.equal(a[1].http,503)
  assert.equal(a[6].received,now)
  assert(a.every(x=>x.sourceTime===null))
  assert(a.slice(40).every(x=>x.status==='capped'&&x.requested===null&&x.received===null))
 }
}finally{global.fetch=fetcher;Date.now=clock}
