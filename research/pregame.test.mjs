import assert from 'node:assert/strict'
import fs from 'node:fs'
import {brand,pregame} from '../pregame.mjs'
import results from '../api/results.mjs'
import slate from '../api/slate.mjs'

const line=book=>({book,home:110,away:-115})
const books=['ESPN BET','ESPN Bet - Live Odds','DraftKings'].map(line)
assert.equal(pregame(books).length,2)
for(const label of [null,'','Unspecified','Consensus','Average','(NY)','A (Live)','A - In-Play','A suspended'])assert.equal(brand(label),null)
assert.equal(pregame([line('Draft Kings'),line('DraftKings (NJ)')]).length,1)
const conflict=[line('ESPN Bet'),{...line('espn-bet'),away:-120},line('ESPN BET')]
assert.deepEqual(pregame(conflict),[])
assert.deepEqual(pregame(conflict.reverse()),[])
const read=fs.readFileSync,fetcher=global.fetch,clock=Date.now
try{
 const t=Date.parse('2025-01-18T21:00Z'),now=t-900000
 Date.now=()=>now
 const quote=b=>({provider:{name:b.book},homeTeamOdds:{moneyLine:b.home},awayTeamOdds:{moneyLine:b.away}})
 const event={id:'1',competitions:[{id:'1',date:new Date(t).toISOString(),status:{type:{state:'pre'}},
  competitors:['home','away'].map(homeAway=>({homeAway,id:homeAway==='home'?'1':'2',team:{}})),odds:books.map(quote)}]}
 global.fetch=async url=>({ok:true,json:async()=>url.includes('/scoreboard')?{events:[event]}:{items:books.map(quote)}})
 let data
 const res={setHeader(){},json(x){data=x}}
 await slate({query:{league:'NCAAM'}},res)
 assert.equal(data.games[0].books.length,2)
 global.fetch=async()=>{throw Error('offline')}
 const row={id:'1',k:'NCAAM',observed:now,t,m:{x:70,y:72,p:.52},first:{now,books}}
 fs.readFileSync=(path,...args)=>String(path).endsWith('/observations.json')?JSON.stringify({row}):read(path,...args)
 async function screen(n){
  await results({query:{audit:'collection'}},res)
  const s=data[0].screens.find(s=>s.min===15)
  assert.equal(s.brands,n)
  assert.equal(s.verified,false)
  assert.equal(s.median===null,n<3)
 }
 await screen(2)
 books.push(line('FanDuel'))
 await screen(3)
 books.push({...line('fan duel'),home:120})
 await screen(2)
 row.first.now++
 await screen(0)
}finally{fs.readFileSync=read;global.fetch=fetcher;Date.now=clock}
