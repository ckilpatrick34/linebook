import assert from 'node:assert/strict'
import fs from 'node:fs'
import vm from 'node:vm'
import slate,{collegeIdentity} from '../api/slate.mjs'

const html=fs.readFileSync(new URL('../index.html',import.meta.url),'utf8')
const script=html.split('<script>')[1].split('</script>')[0]
new vm.Script(script)
const render=script.slice(script.indexOf(" const college=['NCAAM'"),script.indexOf(' try{localStorage.lbForecast='))
const k='NCAAW',t=Date.parse('2026-12-21T04:00Z'),now=t-3600000
const g={id:'10',cid:'10',t,h:'11',a:'12',state:'pre'}
const key=collegeIdentity(k,g)
assert.ok(key)
for(const patch of [{h:'-1'},{a:'0'},{a:'11'},{H:'TBD'},{cid:'2'},{a:null},{t:NaN}])
 assert.equal(collegeIdentity(k,{...g,...patch}),null)
for(const forecastKey of [key,undefined,null,collegeIdentity('NCAAM',g),...[
 {h:g.a,a:g.h},{t:t+1},{neutral:true},{id:'11',cid:'11'}
].map(p=>collegeIdentity(k,{...g,...p}))]){
 const game={...g,forecastKey:key},m={p:.55,forecastKey}
 vm.runInNewContext(render,{k,hist:{models:{10:m}},d:{games:[game]},historyLog:{},Date:{now:()=>now}})
 assert.equal(game.f,forecastKey===key?m:undefined)
}
const clock=Date.now,fetcher=global.fetch
try{
 Date.now=()=>now
 const event=(id,h,date=t)=>({id,competitions:[{id,date:new Date(date).toISOString(),
  status:{type:{state:date===t?'pre':'post',completed:date!==t}},
  competitors:[{id:h,homeAway:'home',team:{},score:'75'},{id:'12',homeAway:'away',team:{},score:'70'}]}]})
 const today=[event('10','11'),event('20','-1')]
 global.fetch=async url=>{
  if(url.includes('/odds?')){
   assert.ok(url.includes('/events/10/'))
   return Response.json({items:[]})
  }
  const day=new URL(url).searchParams.get('dates')
  return Response.json({events:day==='20261220'?today:day==='20261219'?
   Array.from({length:24},(_,i)=>event(String(i+100),'11',t-86400000)):[]})
 }
 async function get(history){
  let result
  await slate({query:{league:k,history}},{setHeader(){},json(b){result=b}})
  return result
 }
 const board=await get(),hist=await get('1')
 assert.equal(board.games[1].oddsRequest.status,'unresolvedTeams')
 assert.equal(hist.models['20'],undefined)
 assert.equal(board.games[0].forecastKey,key)
 assert.equal(hist.models['10'].forecastKey,key)
}finally{Date.now=clock;global.fetch=fetcher}
