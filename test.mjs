import assert from 'node:assert/strict'
import {scan,build,day} from './engine.mjs'
const now=Date.parse('2026-12-11T17:00Z')
const fixture=(n=5)=>({home_team:'A',away_team:'B',commence_time:new Date(now+3600000).toISOString(),bookmakers:Array.from({length:n},(_,key)=>({key:'b'+key,last_update:new Date(now).toISOString(),markets:[{key:'h2h',outcomes:[{name:'A',price:key?1.91:2.1},{name:'B',price:key?1.91:1.8}]}]}))})
const check=g=>scan(g,{},now)
assert.equal(check(fixture()).best.p,.5)
assert.equal(check(fixture(4)).covered,false)
let g=fixture()
g.bookmakers[0].last_update='2026-12-11T16:30Z'
assert.equal(check(g).covered,false)
g=fixture()
g.bookmakers[1].key='b0'
assert.equal(check(g).covered,false)
assert.equal(scan(fixture(),{},now+3600000),undefined)
assert.equal(day('2026-12-12T02:00Z'),'2026-12-11')
g=fixture()
for(const b of g.bookmakers){const m=b.markets[0];m.key='totals';m.outcomes.forEach(x=>x.point=2.5)}
g.bookmakers[0].markets[0].outcomes.forEach(x=>x.point=3.5)
assert.equal(check(g).covered,false)
g=fixture()
for(const b of g.bookmakers)b.markets[0].outcomes=['A','B','Draw'].map(name=>({name,price:2.9}))
assert.equal(check(g).covered,true)
assert.equal(check(g).best,undefined)
const c=await build(async path=>path==='sports'?[{active:true,key:'a'},{active:true,key:'b'}]:path.includes('/a/')?[]:Promise.reject({status:429}))
assert.equal(c.coverage[1].status,'Unavailable 429')
console.log('10 checks passed')
