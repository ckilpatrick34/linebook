import assert from 'node:assert/strict'
import {footballDay,footballHistory,cacheFile} from './football-history.mjs'

assert.equal(footballDay(Date.parse('2025-01-01T01:00Z')),'2024-12-31')
assert.notEqual(cacheFile('NCAAF'),'NCAAF.json')
assert.equal(cacheFile('NCAAM'),'NCAAM.json')
const calendar=[{value:'2',entries:[{value:'1',startDate:'2024-08-20T07:00Z',endDate:'2024-09-04T07:00Z'}]}]
const game=(id,score,completed=true)=>({id,competitions:[{id,date:'2024-08-31T20:00Z',status:{type:{completed}},
 competitors:[{homeAway:'home',id:'h',score},{homeAway:'away',id:'a',score:'7'}]}]})
const run=events=>footballHistory('20240801','20250131',async()=>({
 season:{year:2024,type:2},week:{number:1},leagues:[{calendar}],events
}))
const valid=game('1','10')
const games=await run([valid,valid,game('2',''),game('3','14',false)])
assert.equal(games.length,1)
assert.equal(games[0].y,10)
await assert.rejects(run([valid,game('1','17')]),/Conflicting/)
await assert.rejects(run([]),/No completed/)
await assert.rejects(footballHistory('20240801','20250131',async()=>null),/Invalid college week/)
