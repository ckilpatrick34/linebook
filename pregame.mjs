// A distinct display name is only a diagnostic proxy for independence.
// Reject unsuitable feeds before removing regional suffixes or punctuation.
export function brand(name){
 if(typeof name!=='string')return null
 const label=name.normalize('NFKC').toLowerCase().trim()
 if(/\b(?:live|in[\s-]*play|suspended|closed|consensus|average|opening|open|predictor|unknown|unspecified|aggregate)\b|liveodds/.test(label))return null
 const key=label.split('(')[0].replace(/[^a-z0-9]/g,'')
 return key||null
}

// Never manufacture paired sides across rows or choose a favorable duplicate.
export function pregame(books,fields=['home','away','draw','total','spread','over','under']){
 const unique=new Map()
 for(const q of books){
  const key=brand(q?.book)
  if(!key)continue
  if(!unique.has(key))unique.set(key,q)
  else{
   const old=unique.get(key)
   if(old&&fields.some(k=>(old[k]??null)!==(q[k]??null)))unique.set(key,null)
  }
 }
 return [...unique.values()].filter(Boolean)
}
