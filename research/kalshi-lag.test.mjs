// Offline tests for research/kalshi-lag.mjs. No network.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import {spawnSync} from 'node:child_process'
import {report,format,bookHomeProb,kalshiHomeProb} from './kalshi-lag.mjs'

let checks=0
const eq=(a,b,msg)=>{assert.deepEqual(a,b,msg);checks++}
const ok=(c,msg)=>{assert.ok(c,msg);checks++}
const M=60000,t=Date.parse('2026-12-15T00:00:00Z')
const script=new URL('./kalshi-lag.mjs',import.meta.url).pathname
const run=file=>{const r=spawnSync(process.execPath,[script,...(file?[file]:[])],{encoding:'utf8'});assert.equal(r.status,0,r.stderr);return r.stdout}

// --- empty cases
eq(report({}).windows,[])
ok(/No window snapshots/.test(format(report({}))))
const real=JSON.parse(fs.readFileSync(new URL('../observations.json',import.meta.url),'utf8'))
const realOut=format(report(real))
ok(/No window snapshots|No Kalshi data logged yet/.test(realOut),'real archive has no Kalshi data yet')
ok(!/beat|profit|edge of/i.test(realOut),'no conclusions claimed')
const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'lag-'))
ok(/No window snapshots|No archive/.test(run(path.join(tmp,'missing.json'))),'missing file handled')
fs.writeFileSync(path.join(tmp,'real.json'),JSON.stringify(real))
ok(/No window snapshots|No Kalshi data logged yet/.test(run(path.join(tmp,'real.json'))))

// --- de-vig
const p=bookHomeProb([{book:'DraftKings',home:-150,away:130}])
const ih=150/250, ia=100/230
ok(Math.abs(p-ih/(ih+ia))<1e-12,'proportional de-vig')
eq(bookHomeProb([{book:'Other',home:-150,away:130}]),null,'only DraftKings counted')
eq(bookHomeProb([{book:'DraftKings',home:null,away:130}]),null)
const ps=bookHomeProb([{book:'DraftKings',home:310,away:-110,draw:250}])
ok(ps>0.2&&ps<0.3,'soccer de-vig includes draw')

// --- sample data
const books=[{book:'DraftKings',home:-150,away:130}]
const kq=(hp,ap,extra={})=>({status:'matched',fetched_at:t-50*M+2000,home:{mid_prob:hp},away:{mid_prob:ap},home_consensus_prob:(hp+1-ap)/2,...extra})
const win=(label,at,kalshi,b=books)=>({label,now:at,captured_at:at,minutes_to_start:(t-at)/M,books:b,kalshi})
const log={
 'NBA-1':{k:'NBA',t,windows:[win('T-60',t-50*M,kq(0.62,0.40)),win('T-15',t-12*M,{status:'unmatched',reason:'no Kalshi event for these teams on this date'}),win('T-5',t-3*M,null)]},
 'NBA-2':{k:'NBA',t,windows:[win('T-60',t-48*M,kq(0.58,0.43,{fetched_at:t-48*M+3000})),win('T-15',t-10*M,{status:'error',reason:'HTTP 500'})]},
 'NBA-3':{k:'NBA',t,windows:[win('legacy',t-100*M,null)]},
 'NBA-4':{k:'NBA',t,windows:[win('T-60',t+1*M,kq(0.5,0.5))]}, // captured after start: excluded
 'NBA-5':{k:'NBA',t,windows:[win('T-5',t-2*M,kq(0.5,0.5,{fetched_at:t+1000}))]}, // Kalshi after start: excluded
 'NBA-6':{k:'NBA',t,windows:[win('T-15',t-9*M,kq(0.55,0.46),[{book:'DraftKings',home:null,away:null}])]},
}
const rep=report(log)
const by=Object.fromEntries(rep.windows.map(w=>[w.label,w]))
eq([by['T-60'].snapshots,by['T-60'].matched,by['T-60'].compared,by['T-60'].postStart],[3,2,2,1])
eq([by['T-15'].unmatched,by['T-15'].error,by['T-15'].matched,by['T-15'].noBookPrice,by['T-15'].compared],[1,1,1,1,0])
eq([by['T-5'].notLogged,by['T-5'].postStart],[1,1])
eq(by['legacy'].notLogged,1)
const dk=ih/(ih+ia)
const g1=(0.62+1-0.40)/2-dk, g2=(0.58+1-0.43)/2-dk
ok(Math.abs(by['T-60'].gaps[0]-g1)<1e-12&&Math.abs(by['T-60'].gaps[1]-g2)<1e-12,'gap = Kalshi home consensus - de-vigged DK')
eq(by['T-60'].offsets,[2,3])
const text=format(rep)
ok(/## T-60/.test(text)&&/Compared 2/.test(text)&&/excluded at\/after start 1/.test(text))
ok(/HTTP 500 \(1\)/.test(text))
fs.writeFileSync(path.join(tmp,'sample.json'),JSON.stringify(log))
ok(/Compared 2/.test(run(path.join(tmp,'sample.json'))))
// windows with kalshi null only
ok(/No Kalshi data logged yet/.test(format(report({'NBA-3':log['NBA-3']}))))
// soccer fallback: normalize home mid by sum of three mids
ok(Math.abs(kalshiHomeProb({status:'matched',home:{mid_prob:0.5},away:{mid_prob:0.3},draw:{mid_prob:0.25}})-0.5/1.05)<1e-12)
fs.rmSync(tmp,{recursive:true,force:true})
console.log(checks+' Kalshi lag report checks passed')
