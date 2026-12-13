const assert=require('node:assert/strict')
const {planDeadlines:plan,dispatchState:state}=require('../deadlines.js')
const now=Date.parse('2026-12-13T04:00:00Z')
const t=Date.parse('2026-12-12T22:00:00-06:00')
assert.equal(t,now)
const a={id:'1',k:'NBA',t,observed:t-930000,screens:[{min:15,received:null}]}
const reason=x=>plan([{...a,...x}],now).events[0].reason
assert.equal(reason({observed:a.observed+1}),'late')
assert.equal(reason({review:true}),'review')
assert.equal(reason({void:true}),'review')
assert.equal(reason({corrected:true}),'review')
assert.equal(reason({observed:now+1}),'notYetKnown')
assert.equal(reason({t:null}),'invalid')
assert.throws(()=>plan(null,now))
assert.equal(plan([a,{...a,t:t+1}],now).batches.length,0)
const p=plan([a,{...a,id:'2'},{...a,k:'NCAAM'}],now)
assert.equal(p.batches.length,4)
const [first,second]=p.batches.filter(b=>b.k==='NBA')
assert.equal(first.ids.length,2)
const id=first.ids[0],log=new Set()
assert.equal(state(first,id,first.target+1,log),'missed')
assert.equal(state(first,id,first.target-1,log),'pending')
assert.equal(state(second,id,second.target,log),'noInitial')
log.add(JSON.stringify([id,'initial',first.target]))
assert.equal(state(first,id,first.target,log),'alreadyLogged')
assert.equal(state(second,id,second.target,log),'due')
assert.equal(plan([a],now).events[0].snapshot,'noRecord')
assert.equal(plan([{...a,screens:[{min:15,received:t-899999}]}],now).events[0].snapshot,'unknown')
if(process.argv[2]){
 const rows=require(require('path').resolve(process.argv[2])),archive=require('../observations.json')
 assert.equal(rows.length,Object.keys(archive).length)
 for(const r of rows){
  const original=archive[r.k+'-'+r.id]
  assert.equal(r.t,original.t);assert.equal(r.observed,original.observed)
 }
 const {events,batches}=plan(rows,now)
 const ready=events.filter(e=>e.reason==='ready')
 for(const phase of ['initial','recheck']){
  const ids=batches.filter(b=>b.phase===phase).flatMap(b=>b.ids)
  assert.deepEqual(ids.sort(),ready.map(e=>e.id).sort())
 }
 console.log(events.length,ready.length,batches.length,new Set(ready.map(e=>e.at)).size,
 Object.fromEntries([...new Set(events.map(e=>e.k))].map(k=>[k,ready.filter(e=>e.k===k).length])),
 events.filter(e=>e.snapshot==='noRecord').length)
}
