// Archive freshness for the board. Epoch milliseconds. No network.
const STALE_MS=6*3600000
// Newest price observation time. Settlements are score corrections and do not count.
function newestObservation(log){
 let newest=null
 for(const r of Object.values(log&&typeof log==='object'?log:{})){
  const times=[r?.observed,r?.first?.now,r?.latest?.now,...(Array.isArray(r?.snapshots)?r.snapshots.map(s=>s?.now):[])]
  for(const t of times)if(Number.isFinite(t)&&(newest===null||t>newest))newest=t
 }
 return newest
}
function formatAge(ms){
 if(!Number.isFinite(ms))return null
 if(ms<60000)return 'just now'
 const m=Math.floor(ms/60000)
 if(m<60)return m+'m ago'
 const h=Math.floor(m/60)
 return h<48?h+'h ago':Math.floor(h/24)+'d ago'
}
function archiveFreshness(newest,now,staleMs=STALE_MS){
 if(!Number.isFinite(newest)||!Number.isFinite(now))return {age:null,stale:true,text:'Archive age unknown'}
 const age=Math.max(0,now-newest),stale=age>staleMs
 return {age,stale,text:'Archive updated '+formatAge(age)+(stale?' · stale, collection may be behind':'')}
}
function priceSource(books){
 const names=[...new Set((Array.isArray(books)?books:[]).filter(b=>typeof b==='string'&&b&&b!=='Unspecified'))].sort()
 return names.length?'Prices: '+names.join(', ')+' via ESPN':'Prices: no archived quotes'
}
if(typeof module!=='undefined')module.exports={STALE_MS,newestObservation,formatAge,archiveFreshness,priceSource}
