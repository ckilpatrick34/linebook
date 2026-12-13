// Same season/week population as the live NCAAF adapter. No odds or live labels.
import {collegeSchedule} from '../college-schedule.mjs'
import {pathToFileURL} from 'node:url'

const central=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Chicago'})
export const footballDay=t=>central.format(new Date(t))
export const cacheFile=key=>key==='NCAAF'?'NCAAF-weekly-v1.json':key+'.json'

async function read(url){
 const response=await fetch(url,{signal:AbortSignal.timeout(20000)})
 if(!response.ok)throw Error('Football schedule HTTP '+response.status)
 return response.json()
}

export async function footballHistory(first,last,load=read){
 const events=await collegeSchedule(first,last,load)
 const games=[]
 for(const e of events){
  const c=e.competitions[0]
  if(!c.status?.type?.completed)continue
  const [a,h]=['away','home'].map(side=>c.competitors.find(x=>x.homeAway===side))
  if(![a,h].every(x=>/^\d+$/.test(String(x.score))))continue
  games.push({id:e.id,cid:c.id,t:Date.parse(c.date||e.date),a:a.id,h:h.id,
    x:Number(a.score),y:Number(h.score),neutral:!!c.neutralSite})
 }
 if(!games.length)throw Error('No completed football games')
 return games.sort((a,b)=>a.t-b.t)
}

if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
 const year=Number(process.argv[2])
 if(!Number.isInteger(year))throw Error('Expected season')
 console.log(JSON.stringify(await footballHistory(year+'0801',(year+1)+'0131')))
}
