// ESPN college football can ignore YYYYMMDD and return the current week.
// Use the provider's season calendar, including bowl weeks crossing New Year.
const fmt=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Chicago'})
const date=t=>fmt.format(new Date(t)).replaceAll('-','')
const season=d=>Number(d.slice(0,4))-(d.slice(4,6)<'07'?1:0)
const endpoint='https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard?limit=400&dates='

export async function collegeSchedule(first,last,read){
 if(![first,last].every(d=>/^\d{8}$/.test(d))||first>last)throw Error('Invalid college range')
 const events=new Map(),tasks=[]
 async function load(year,type,week){
  const data=await read(endpoint+year+'&seasontype='+type+'&week='+week+'&groups=80')
  if(data?.season?.year!==year||data.season.type!==type||data.week?.number!==week||
     !Array.isArray(data.events)||data.events.length>=400)throw Error('Invalid college week')
  return data
 }
 for(let year=season(first);year<=season(last);year++){
  const opener=await load(year,2,1)
  const calendar=opener.leagues?.[0]?.calendar
  if(!Array.isArray(calendar)||!calendar.some(s=>s.value==='2'&&s.entries?.length))throw Error('Missing college calendar')
  for(const s of calendar){
   const type=Number(s.value)
   if(![2,3].includes(type))continue
   for(const entry of s.entries){
    const week=Number(entry.value)
    if(!Number.isInteger(week)||week<1||Date.parse(entry.startDate)>Date.parse(entry.endDate))throw Error('Invalid college calendar')
    if(date(entry.endDate)<first||date(entry.startDate)>last)continue
    tasks.push(async()=>{
     const data=type===2&&week===1?opener:await load(year,type,week)
     for(const e of data.events){
      const c=e.competitions?.[0],t=Date.parse(c?.date||e.date)
      if(!e.id||!c||!Number.isFinite(t))throw Error('Invalid college event')
      if(date(t)<first||date(t)>last)continue
      const sides=['home','away'].map(side=>c.competitors?.find(x=>x.homeAway===side))
      if(!sides.every(x=>x?.id)||sides[0].id===sides[1].id)throw Error('Invalid college teams')
      const signature=JSON.stringify([t,c.id,c.status?.type?.completed,c.neutralSite,...sides.map(x=>[x.id,x.score])])
      const prior=events.get(String(e.id))
      if(prior&&prior.signature!==signature)throw Error('Conflicting college event')
      events.set(String(e.id),{signature,e})
     }
    })
   }
  }
 }
 async function worker(){while(tasks.length)await tasks.shift()()}
 await Promise.all(Array.from({length:5},worker))
 return [...events.values()].map(x=>x.e).sort((a,b)=>String(a.id).localeCompare(String(b.id)))
}
