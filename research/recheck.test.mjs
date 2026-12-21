import assert from 'node:assert/strict'
import {inspect,recheck} from '../recheck.mjs'
const r={k:'NHL',id:'1',h:'2',a:'3',t:1900000,date:'20261220',m:{p:.5}}
const book={book:'Test',home:-290,away:235}
const q={status:'entries',requested:990001,received:990002,complete:1}
const g={...r,cid:r.id,state:'pre',done:false,books:[book],oddsRequest:q}
const b={games:[g],date:r.date,quoteStart:r.t,limited:false,quotePolicy:'exclude-close-v1.1',now:990000}
const check=(patch={},game={},end=990003)=>inspect(r,{...b,games:[{...g,...game}],...patch},990000,end,'initial').status
assert.equal(check(),'quoted')
for(const patch of [{now:989999},{now:990004},{games:[g,g]},{games:[]},{date:'20261221'},{quoteStart:1},{limited:true}])assert.notEqual(check(patch),'quoted')
for(const patch of [{h:null},{a:'4'},{cid:'2'},{done:true},{state:'post'},{books:[book,{...book,book:'Test (US)'}]},
 {books:[{...book,home:null}]},{books:[{...book,draw:120}]},{oddsRequest:{...q,received:990004}}])assert.notEqual(check({},patch),'quoted')
assert.equal(check({},{},1000001),'late')
for(const league of ['NFL','NHL','NCAAF'])for(const fault of ['ok','outage','delayed']){
 let clock=990000
 const x={...r,k:league,m:{...r.m,forecastKey:JSON.stringify([league,r.id,r.id,r.t,r.h,r.a,false])}},later={...x,t:r.t+60000},skip=['review','corrected','void','final'].map(k=>({...x,[k]:true}))
 const snapshot=structuredClone(x)
 await recheck([x,later,...skip],async()=>{
  if(fault==='outage')throw Error()
  const now=clock
  clock+=3
  return {...b,now,games:[{...g,neutral:false,forecastKey:x.m.forecastKey,oddsRequest:{...q,requested:now+1,received:now+2}}]}
 },{now:()=>clock,sleep:async ms=>{clock+=ms+(fault==='delayed'?1100:0)}})
 const {quoteChecks,...rest}=x
 assert.deepEqual(rest,snapshot)
 assert([later,...skip].every(y=>!y.quoteChecks))
 const [a,z]=quoteChecks
 assert.equal(z.initialHash,a.hash)
 assert.equal(z.status,{ok:'quoted',outage:'outage',delayed:'delayed'}[fault])
 assert.equal(z.verified,false)
 if(fault==='ok')assert.equal(z.start-a.end,30000)
}

import {inspect as recoverQuote} from '../recovery.mjs'
for(const k of ['NCAAM','NCAAW','NCAAF']){
 const key=neutral=>JSON.stringify([k,r.id,r.id,r.t,r.h,r.a,neutral])
 const row={...r,k,m:{forecastKey:key(false)}}
 const game={...g,neutral:false,forecastKey:key(false)}
 const verify=(snapshot,quote,expected)=>{
  const board={...b,games:[quote]}
  for(const phase of ['initial','recheck'])
   assert.equal(inspect(snapshot,board,b.now,b.now+3,phase).status,expected?'quoted':'forecast-identity')
  if(k!=='NCAAF')
   assert.equal(recoverQuote(board,snapshot,b.now,b.now+3).status,expected?'paired':'forecast-identity')
 }
 verify(row,game,true)
 verify({...row,m:{}},game,false)
 for(const patch of [{neutral:true},{neutral:undefined},{forecastKey:null},
  {neutral:true,forecastKey:key(true)},{H:'TBD'}])verify(row,{...game,...patch},false)
}
