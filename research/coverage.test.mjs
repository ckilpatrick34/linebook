// Offline regression. Synthetic records only, independent of archive growth.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import handler from '../api/results.mjs'
import planner from '../deadlines.js'
const read=fs.readFileSync,fetcher=global.fetch
const row={k:'NCAAM',id:'1',t:2000000,observed:10000,m:{x:1,y:2,p:.6},A:'a',H:'b'}
const archive={'NCAAM-1':row,'NCAAM-2':{...row,id:'2',review:true,final:[1,2]}}
async function call(query){
 let rows
 await handler({query},{setHeader(){},json(r){rows=r}})
 return rows
}
try{
 fs.readFileSync=(file,...args)=>String(file).endsWith('/observations.json')?JSON.stringify(archive):read(file,...args)
 global.fetch=async()=>{throw Error('offline')}
 const standard=await call({})
 assert.deepEqual(standard.map(x=>x.id),['1'])
 assert.deepEqual(await call({audit:'other'}),standard)
 const rows=await call({audit:'collection'})
 assert.equal(rows.length,2)
 assert(rows.every(x=>!('final' in x)&&!('p' in x)))
 const plan=planner.planDeadlines(rows,3000000)
 assert.deepEqual(plan.events.map(e=>e.reason),['ready','review'])
 assert(plan.batches.every(b=>b.ids.length===1&&b.ids[0]===plan.events[0].id))
 global.fetch=async()=>({ok:true,json:async()=>archive})
 assert.deepEqual(await call({audit:'collection'}),rows)
}finally{fs.readFileSync=read;global.fetch=fetcher}
