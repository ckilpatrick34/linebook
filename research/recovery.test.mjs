import assert from 'node:assert/strict'
import {inspect,recover} from '../recovery.mjs'
const r={id:'1',h:'2',a:'3',date:'20261219',k:'NCAAM',t:Date.parse('2026-12-19T18:00:00-06:00')}
r.m={forecastKey:JSON.stringify([r.k,r.id,r.id,r.t,r.h,r.a,false])}
const now=r.t-1000000
const g={...r,neutral:false,forecastKey:r.m.forecastKey,cid:'1',state:'pre',done:false,books:[{book:'Test',home:120,away:-140}],oddsRequest:{status:'entries',requested:now,received:now}}
const b={games:[g],date:r.date,quoteStart:r.t,quotePolicy:'exclude-close-v1.1',now}
const check=(patch,game={},end=now)=>inspect({...b,games:[{...g,...game}],...patch},r,now,end).status
assert.equal(check({}),'paired')
assert.equal(check({games:[g,g]}),'duplicate')
assert.equal(check({games:[]}),'missing')
assert.equal(check({now:now+1}),'invalid-board')
assert.equal(check({}, {},r.t-899999),'late')
for(const patch of [{h:'4'},{a:null},{t:r.t+1},{done:true},{state:'post'},{cid:'5'}])
 assert.equal(check({},patch),'identity-or-state')
assert.equal(check({},{books:[...g.books,{book:' TEST '}]}),'ambiguous-brand')
assert.equal(check({},{books:[{book:'Test',home:null,away:100}]}),'incomplete')
assert.equal(check({},{oddsRequest:{...g.oddsRequest,received:now+1}}),'clock')
const rows=Array.from({length:7},(_,i)=>({...r,t:r.t+i*60000}))
let calls=0,clock=now
await recover(rows,async(k,t,budget)=>{
 assert.ok(budget<=8000)
 if(++calls===1)return b
 throw Error('offline')
},{now:()=>clock,sleep:async n=>{clock+=n}})
assert.equal(rows[0].recovery[1].start-now,30000)
assert.equal(rows[0].recovery[1].status,'outage')
assert.equal(rows[6].recovery[0].status,'slot-limit')
assert.equal(calls,7)
assert.equal(rows[0].first,undefined)
