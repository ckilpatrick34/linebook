// Only after soccerIdentity has validated every event and both team references.
// Keep these observations outside books. Neither freshness nor fills are known.
export function fullTimeAudit(items){
 const rows=items.filter(o=>o.provider?.id==='2000'||o.provider?.name==='Bet 365')
 const fail=status=>({status,sourceTime:null})
 if(!rows.length)return fail('absent')
 if(rows.length!==1)return fail('duplicate')
 const [o]=rows,b=o.bettingOdds
 if(o.provider?.id!=='2000'||o.provider.name!=='Bet 365'||!o.$ref?.split('?')[0].endsWith('/odds/2000'))return fail('providerMismatch')
 for(const side of ['home','away']){
  const ref=b?.[side+'Team']?.$ref
  if(typeof ref!=='string'||ref.split('?')[0]!==o[side+'TeamOdds'].team.$ref.split('?')[0])return fail('teamMismatch')
 }
 const fractions={},ids=new Set()
 for(const [key,side] of [['Home',o.homeTeamOdds.odds],['Draw',o.drawOdds],['Away',o.awayTeamOdds.odds]]){
  const entry=b.teamOdds?.['preMatchFullTimeResult'+key],f=entry?.value
  if(typeof f!=='string'||!/^([1-9]\d{0,7})\/([1-9]\d{0,7})$/.test(f)||
     typeof entry.oddId!=='string'||!/^\d+$/.test(entry.oddId)||ids.has(entry.oddId))return fail('invalidSide')
  ids.add(entry.oddId)
  const [n,d]=f.split('/').map(Number)
  if(side?.handicap!==0||side.summary!==f||!Number.isFinite(side.value)||side.value<=1||
     Math.abs(side.value-(1+n/d))>0.00050001)return fail('conflict')
  fractions[key]=f
 }
 return {status:'corroborated',fractions,sourceTime:null}
}
