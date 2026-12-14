// Board archive freshness: newest observation, age text, stale threshold and price source.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import fresh from '../freshness.js'
import results from '../api/results.mjs'
const {newestObservation:newest,formatAge:age,archiveFreshness:freshness,priceSource:source,STALE_MS}=fresh
const H=3600000,M=60000,now=Date.parse('2026-12-14T18:00:00Z')
let checks=0
const eq=(a,b)=>{assert.deepEqual(a,b);checks++}

eq(STALE_MS,6*H)
eq(age(0),'just now')
eq(age(59999),'just now')
eq(age(M),'1m ago')
eq(age(59*M+59999),'59m ago')
eq(age(H),'1h ago')
eq(age(3*H+30*M),'3h ago')
eq(age(47*H),'47h ago')
eq(age(48*H),'2d ago')
eq(age(NaN),null)
eq(age(-5*M),'just now')

eq(freshness(now-3*H,now),{age:3*H,stale:false,text:'Archive updated 3h ago'})
eq(freshness(now-6*H,now).stale,false)
eq(freshness(now-6*H-1,now).stale,true)
eq(freshness(now-30*H,now).text,'Archive updated 30h ago · stale, collection may be behind')
eq(freshness(now-2*H,now,H).stale,true)
eq(freshness(now+5*M,now),{age:0,stale:false,text:'Archive updated just now'})
eq(freshness(null,now),{age:null,stale:true,text:'Archive age unknown'})
eq(freshness(undefined,now).stale,true)

const row=(observed,first,latest,snapshots)=>({observed,first:first&&{now:first,books:[]},latest:latest&&{now:latest,books:[]},snapshots:snapshots?.map(n=>({now:n,books:[]}))})
eq(newest({}),null)
eq(newest(null),null)
eq(newest({a:row(10,10,40),b:row(20,20,30)}),40)
eq(newest({a:row(10,10,40,[55,50])}),55)
eq(newest({a:{observed:12,first:{now:'x'},latest:null,snapshots:'bad'}}),12)
// Settlements are score corrections, not price observations.
eq(newest({a:{...row(10,10,20),settlements:[{at:999}]}}),20)

eq(source(['DraftKings','DraftKings',null]),'Prices: DraftKings via ESPN')
eq(source(['FanDuel','DraftKings','Unspecified']),'Prices: DraftKings, FanDuel via ESPN')
eq(source([]),'Prices: no archived quotes')
eq(source(undefined),'Prices: no archived quotes')

// The results endpoint reports the newest observation time in a header without changing its array body.
const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'fresh-')),cwd=process.cwd(),realFetch=globalThis.fetch
const t=Date.parse('2026-12-14T20:00:00Z')
const log={'NBA-1':{k:'NBA',id:'1',t,observed:t-5*H,m:{x:100,y:104,p:.6,draw:0},first:{now:t-5*H,books:[{book:'DraftKings',home:-150,away:130}]},latest:{now:t-2*H,books:[{book:'DraftKings',home:-160,away:140}]}}}
fs.writeFileSync(path.join(tmp,'observations.json'),JSON.stringify(log))
process.chdir(tmp)
globalThis.fetch=async()=>{throw Error('offline')}
try{
 const headers={};let body
 await results({query:{}},{setHeader(k,v){headers[k]=v},json(x){body=x}})
 eq(headers['X-Linebook-Updated'],String(t-2*H))
 eq(Array.isArray(body),true)
 eq(body[0].book,'DraftKings')
 fs.writeFileSync('observations.json','{}')
 const empty={}
 await results({query:{}},{setHeader(k,v){empty[k]=v},json(){}})
 eq('X-Linebook-Updated' in empty,false)
}finally{process.chdir(cwd);globalThis.fetch=realFetch;fs.rmSync(tmp,{recursive:true,force:true})}

const html=fs.readFileSync(new URL('../index.html',import.meta.url),'utf8')
eq(html.includes('<script src="freshness.js"></script>'),true)
eq(JSON.parse(fs.readFileSync(new URL('../vercel.json',import.meta.url),'utf8')).buildCommand.includes('freshness.js'),true)
console.log(checks+' freshness checks passed')
