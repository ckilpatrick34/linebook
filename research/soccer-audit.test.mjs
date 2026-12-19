import assert from 'node:assert/strict'
import {fullTimeAudit} from '../soccer-audit.mjs'
const odds={summary:'4/7',value:1.571,handicap:0}
const home={$ref:'home'},away={$ref:'away'}
const teamOdds=Object.fromEntries(['Home','Draw','Away'].map((s,i)=>['preMatchFullTimeResult'+s,{value:'4/7',oddId:String(i+1)}]))
const row={$ref:'x/odds/2000',provider:{name:'Bet 365',id:'2000'},homeTeamOdds:{team:home,odds},awayTeamOdds:{team:away,odds},drawOdds:odds,bettingOdds:{homeTeam:home,awayTeam:away,teamOdds}}
assert.equal(fullTimeAudit([]).status,'absent')
assert.equal(fullTimeAudit([row,row]).status,'duplicate')
assert.equal(fullTimeAudit([row]).status,'corroborated')
for(const edit of [
 r=>r.bettingOdds.awayTeam=r.bettingOdds.homeTeam,
 r=>r.provider.id='100',
 r=>delete r.drawOdds,
 r=>r.drawOdds.value=1.57,
 r=>r.drawOdds.handicap=1,
 r=>r.bettingOdds.teamOdds.preMatchFullTimeResultHome.oddId='2',
 r=>r.bettingOdds.teamOdds.preMatchFullTimeResultDraw.value='1/0',
 r=>r.bettingOdds.teamOdds.preMatchFullTimeResultAway.value='1/2'
]){
 const x=structuredClone(row)
 edit(x)
 assert.notEqual(fullTimeAudit([x]).status,'corroborated')
}
