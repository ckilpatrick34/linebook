// Immutable first-observed pregame projections, latest pregame line and later finals.
import fs from 'node:fs'
import assert from 'node:assert/strict'
const file='observations.json',log=fs.existsSync(file)?JSON.parse(fs.readFileSync(file,'utf8')):{},base='https://linebook-nine.vercel.app/api/slate'
async function read(url){const r=await fetch(url,{signal:AbortSignal.timeout(35000)});if(!r.ok)throw Error('HTTP '+r.status);return r.json()}
const {catalog,date}=await read(base),queue=Object.keys(catalog),errors=[]
let games=0,priced=0,projected=0
async function worker(){while(queue.length){const k=queue.shift();try{
 const url=base+'?league='+encodeURIComponent(k),board=await read(url);assert.equal(board.date,date)
 const active=board.games.filter(g=>g.state==='pre'&&g.t>Date.now()+300000)
 games+=board.games.length
 if(active.length){const hist=await read(url+'&history=1');assert.equal(hist.date,date)
 for(const g of active){const m=hist.models[g.id],now=Date.now();if(!m||g.t<=now+300000)continue
 assert.ok(m.x>=0&&m.y>=0&&m.p>=0&&m.p+m.draw<=1.00001)
 const id=k+'-'+g.id,books=g.books.filter(b=>b.total!=null||b.spread!=null||Math.abs(b.home)>=100)
 projected++;if(books.length)priced++
 log[id]??={date,k,id:g.id,h:g.h,a:g.a,H:g.H,A:g.A,t:g.t,observed:now,m,revision:process.env.GITHUB_SHA}
 const row=log[id];if(row.t!==g.t||row.h!==g.h||row.a!==g.a){row.review=true;continue}
 if(books.length){row.first??={now,books};row.latest={now,books}}
 }}
 const pending=[...new Set(Object.values(log).filter(x=>x.k===k&&!x.final&&!x.review&&x.t<Date.now()&&Date.now()-x.t<7*86400000).map(x=>x.date))]
 for(const d of pending){const [sport,league]=catalog[k].split('/');const extra={NCAAM:50,NCAAW:50,NCAAF:80,NCAABaseball:50}[k];const result=await read('https://site.api.espn.com/apis/site/v2/sports/'+sport+'/'+league+'/scoreboard?limit=400&dates='+d+(extra?'&groups='+extra:''))
 for(const e of result.events||[]){const row=log[k+'-'+e.id],c=e.competitions?.[0];if(!row||row.final||row.review||!c?.status?.type?.completed)continue
 const scores=[row.a,row.h].map(id=>c.competitors.find(t=>t.id===id)?.score);if(scores.every(v=>v!=null&&v!==''&&Number.isFinite(+v)))row.final=scores.map(Number)
 }}
 }catch(e){errors.push(k+' '+e.message)}}}
await Promise.all(Array.from({length:3},worker))
fs.writeFileSync(file,JSON.stringify(log,null,1)+'\n')
const rows=Object.values(log).filter(r=>r.final&&!r.review&&r.first?.now<r.t),metrics=[]
for(const r of rows){const [x,y]=r.final,b=r.first.books.find(o=>Number.isFinite(o.spread)&&Number.isFinite(o.total)&&o.total>0);if(!b)continue
 metrics.push([Math.abs(y-x-r.m.y+r.m.x),Math.abs(y-x+b.spread),Math.abs(x+y-r.m.x-r.m.y),Math.abs(x+y-b.total)])}
const text=['# Forward test · '+date,games+' events / '+projected+' pregame models / '+priced+' priced',metrics.length+' final games with paired market lines',...(metrics.length?['Margin MAE, market MAE, total MAE, market total MAE',metrics[0].map((_,i)=>(metrics.reduce((s,v)=>s+v[i],0)/metrics.length).toFixed(3)).join(' / ')]:['Awaiting paired finals']),...errors].join('\n\n')
console.log(text);if(process.env.GITHUB_STEP_SUMMARY)fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY,text)
if(errors.length)process.exitCode=1
