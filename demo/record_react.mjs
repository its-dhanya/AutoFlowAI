// Records the AutoFlow AI demo of the React app: drives headless Chrome over CDP, narrates with the macOS voice, stitches with ffmpeg.
// Usage: start the app (./run.sh or ./demo.sh), then: node demo/record_react.mjs
// Output: demo/AutoFlowAI_react_demo.mp4 (+ .srt). Resets today's in-memory day first; never writes to the database.
import fs from 'fs'; import {spawn, execSync} from 'child_process';
const OUT='/tmp/autoflow_react_frames', AUD='/tmp/autoflow_react_audio', MP4=new URL('./AutoFlowAI_react_demo.mp4', import.meta.url).pathname;
const BASE='http://localhost:5173'; const VOICE=process.env.VOICE||'Samantha', RATE=process.env.RATE||'150';
fs.rmSync(OUT,{recursive:true,force:true}); fs.mkdirSync(OUT,{recursive:true}); fs.rmSync(AUD,{recursive:true,force:true}); fs.mkdirSync(AUD,{recursive:true});

const NARR=[
 "Imagine you run a busy car service workshop. A customer's car is on the lift, the technician is ready, and the part isn't there. That is the problem AutoFlow AI solves. Let me show you one day, start to finish.",
 "This is the Control Tower. Today's floor has one hundred and fifty five repair orders, and twenty three of them are stuck, waiting on parts. Without a plan, someone would be phoning other dealers to chase them. So let's fix that.",
 "First, the Recovery Center. The Shortages tab lists exactly which parts we are missing, how urgent each one is, and which jobs it is blocking. The jobs with the least slack come first.",
 "Now, one click. AutoFlow builds three recovery plans: the fastest, the cheapest, and a balanced one that weighs the cost of a late car against the cost of the parts. And every plan is checked against more than a thousand rules before anyone can approve it.",
 "Here is the honest comparison. If we simply phone dealers in order and schedule first come, first served, thirty five jobs get done today. With the recovery plan, around sixty. Late jobs and weighted lateness both fall as well. This is a simulation on our dataset, so it is a fair comparison, not a forecast.",
 "Every sourcing decision comes with a reason. For each part you can see where it comes from, what it costs, and when it arrives. And the reasons are spelled out, like a faster source that would have cost more. The manager sees the trade-off, not just an answer.",
 "The price of a late minute is adjustable. Drag it, and the total cost of every source mix updates, with the planner's pick highlighted. Past a certain price, it switches to a faster, dearer source. That is a business decision, and the business gets to make it.",
 "This map shows which dealers lend to ours, and how much. Most of it comes from the central warehouse, with a few parts from dealer D3.",
 "Happy with the plan? Approve it. The stock is reserved at the source dealers, and the schedule is committed. Technicians and bays are laid out across the day, and any job that is still late is flagged. A person stays in control.",
 "But real days never go to plan. So let's say a transfer turns up two hours late. One click.",
 "AutoFlow finds new sources, replans, and shows exactly what changed: which source it switched to, and which jobs moved. Only the affected jobs change, the new plan is verified again, and every step is logged, so there is an audit trail. Approve it, and we are back on track.",
 "Analytics turns all of this into impact. About thirty more cars finish on time, each car leaves nearly two hours sooner, and the plan avoids thousands of rupees of lateness cost. Again, this is simulated, and it is labelled that way.",
 "Parts Intelligence shows stock across all five dealers. This heatmap shows who is short in which category, with red meaning the most short. Click any cell, and you get exactly those parts.",
 "The Dealer Network is the bigger picture. Dealers are nodes, and arrows show where spare stock could fill a shortage. Orange arrows mean dealers are competing for the same stock. Click a dealer to see who it can help, and switch to the approved plan to see the real transfers, and when they arrive.",
 "Repair Orders lets a manager filter by plan status: scheduled, late, waiting on parts, or carried to tomorrow. Open any job, and you can see where every part for it is coming from.",
 "And there is an assistant, one click away in the corner of every page. It answers from backend tools, not from memory. Ask what happens if a transfer is delayed, and it simulates that on a copy. Nothing changes until you confirm, and a manager still approves the result.",
 "So, why trust it? We stress tested the replanner with one hundred and fifty random disruptions, across all five dealers, and every replan came back valid and verified. The backend has one hundred and thirty four tests.",
 "And to be upfront about the limits: approvals are held in memory today, it plans one dealer at a time, and the results come from simulation. Saving to the database, and planning the whole network at once, are next.",
 "That is AutoFlow AI. From a parts shortage, to a recovered, verified schedule, in minutes. Thanks for watching.",
];
const CAPS=NARR.map(()=>'');
const DUR=[];
NARR.forEach((t,i)=>{const w=`${AUD}/n${i}.wav`;execSync(`/tmp/piper/v/bin/python -m piper -m /tmp/piper/lessac.onnx --length-scale 1.05 --sentence-silence 0.25 -f ${w}`,{input:t});DUR.push(parseFloat(execSync(`ffprobe -v error -show_entries format=duration -of csv=p=0 ${w}`).toString()))});
console.log('narration seconds',DUR.reduce((a,b)=>a+b,0).toFixed(0));

const MARKS=[],SUBS=[],CUTS=[];
const adj=t=>{let r=t;for(const [a,b] of CUTS){if(t>=b)r-=b-a;else if(t>a)r-=t-a}return r};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const chrome=spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',['--headless=new','--remote-debugging-port=9337','--user-data-dir=/tmp/autoflow_react_prof','--hide-scrollbars','about:blank'],{stdio:'ignore'});
let tabs; for(let i=0;i<40;i++){try{tabs=await(await fetch('http://127.0.0.1:9337/json')).json(); if(tabs.find(t=>t.type=='page'))break;}catch{} await sleep(250);}
const ws=new WebSocket(tabs.find(t=>t.type=='page').webSocketDebuggerUrl); await new Promise(r=>ws.onopen=r);
let id=0; const pend=new Map(); ws.onmessage=e=>{const m=JSON.parse(e.data); if(m.id&&pend.has(m.id)){pend.get(m.id)(m);pend.delete(m.id)}};
const send=(method,params={})=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method,params}))});
const js=async e=>{const r=await send('Runtime.evaluate',{expression:e,awaitPromise:true,returnByValue:true}); if(r.result?.exceptionDetails) console.error('JSERR',e.slice(0,80)); return r.result?.result?.value};
await send('Page.enable'); await send('Emulation.setDeviceMetricsOverride',{width:1280,height:720,deviceScaleFactor:1.5,mobile:false});
let frames=[],running=true,n=0,loop;
const startLoop=()=>{loop=(async()=>{while(running){const t=Date.now();const r=await Promise.race([send('Page.captureScreenshot',{format:'jpeg',quality:82}),sleep(6000).then(()=>null)]); if(r&&r.result?.data){const f=`${OUT}/f${String(n++).padStart(5,'0')}.jpg`;fs.writeFileSync(f,Buffer.from(r.result.data,'base64'));frames.push({f,t})} else await sleep(100)}})()};
const CAP=`(()=>{if(!document.getElementById('cap')){const d=document.createElement('div');d.id='cap';d.style.cssText='position:fixed;left:50%;bottom:22px;transform:translateX(-50%);max-width:1000px;background:rgba(18,16,40,.88);color:#fff;padding:12px 22px;border-radius:12px;font:600 18px/1.45 system-ui,sans-serif;z-index:99999;text-align:center;box-shadow:0 8px 30px rgba(0,0,0,.3)';document.body.appendChild(d);const b=document.createElement('div');b.textContent='AutoFlow AI · Ctrl + Her';b.style.cssText='position:fixed;top:12px;right:16px;background:#5b4ce6;color:#fff;font:700 11px system-ui;letter-spacing:.06em;padding:6px 12px;border-radius:99px;z-index:99998;box-shadow:0 2px 8px rgba(0,0,0,.2)';document.body.appendChild(b)}
if(!document.getElementById('cur')){const c=document.createElement('div');c.id='cur';c.style.cssText='position:fixed;left:'+(window.__cx||640)+'px;top:'+(window.__cy||360)+'px;width:28px;height:28px;z-index:100000;pointer-events:none;transition:left .8s cubic-bezier(.45,.05,.25,1),top .8s cubic-bezier(.45,.05,.25,1);filter:drop-shadow(0 2px 3px rgba(0,0,0,.45))';c.innerHTML='<svg width="28" height="28" viewBox="0 0 24 24"><path d="M3 2 L3 19 L8 14.5 L11.5 22 L14.5 20.6 L11 13.3 L17.5 13.3 Z" fill="#fff" stroke="#111" stroke-width="1.4" stroke-linejoin="round"/></svg>';document.body.appendChild(c)}})()`;
let CX=640,CY=360;
const cursorTo=async(x,y,ms=850)=>{await js(CAP);CX=x;CY=y;await js(`(()=>{const c=document.getElementById('cur');window.__cx=${x};window.__cy=${y};c.style.left='${x}px';c.style.top='${y}px'})()`);await sleep(ms)};
const ripple=()=>js(`(()=>{const r=document.createElement('div');r.style.cssText='position:fixed;left:${CX-18}px;top:${CY-18}px;width:36px;height:36px;border-radius:50%;border:3px solid #5b4ce6;background:rgba(91,76,230,.25);z-index:99999;pointer-events:none;transition:transform .5s ease-out,opacity .5s ease-out';document.body.appendChild(r);requestAnimationFrame(()=>{r.style.transform='scale(1.9)';r.style.opacity='0'});setTimeout(()=>r.remove(),700)})()`);
const find=(sel,text,scope)=>text?`[...document.querySelectorAll(${JSON.stringify(scope||sel)})].find(b=>b.textContent.includes(${JSON.stringify(text)}))`:`document.querySelector(${JSON.stringify(sel)})`;
// Move the cursor to an element, then click it. Returns false if the element is missing.
const tap=async(sel,{text,scope,scroll=true,click=true,dx=0.5,dy=0.5}={})=>{const ex=find(sel,text,scope||sel);
  if(scroll)await js(`(()=>{const e=${ex};if(e)e.scrollIntoView({block:'center',behavior:'smooth'})})()`);await sleep(scroll?900:100);
  const r=await js(`(()=>{const e=${ex};if(!e)return null;const b=e.getBoundingClientRect();return [b.left+b.width*${dx},b.top+b.height*${dy}]})()`);
  if(!r){console.error('notap',sel,text||'');return false}
  await cursorTo(r[0],r[1]);if(click){await ripple();await js(`(()=>{const e=${ex};if(e)e.click()})()`)}await sleep(450);return true};
const cap=async(i)=>{await js(CAP);const hold=(DUR[i]+0.5)*1000;const sents=NARR[i].split(/(?<=[.!?])\s+/);const tot=sents.reduce((a,x)=>a+x.length,0);MARKS.push({i,t:Date.now()});for(const sn of sents){const d=hold*sn.length/tot;await js(`document.getElementById('cap').textContent=${JSON.stringify(sn)}`);const st=Date.now();SUBS.push({s:st,e:st+d,text:sn});await sleep(d)}};
const scrollTo=async(y,s=1.2)=>{await js(`(async()=>{const el=document.scrollingElement;const a=el.scrollTop,b=${y},n=16;for(let i=1;i<=n;i++){el.scrollTo(0,a+(b-a)*(i/n)*(2-i/n));await new Promise(r=>setTimeout(r,40))}})()`);await sleep(Math.max(100,s*1000-640))};
const scrollSel=async(sel,off=-90,s=1.2)=>{const y=await js(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});return e?e.getBoundingClientRect().top+document.scrollingElement.scrollTop+${off}:null})()`);if(y!==null&&y!==undefined)await scrollTo(Math.max(0,y),s);else console.error('noscroll',sel)};
const waitFor=async(sel,tries=400)=>{for(let i=0;i<tries;i++){if(await js(`!!document.querySelector(${JSON.stringify(sel)})`))return true;await sleep(150)}console.error('timeout',sel);return false};
const click=sel=>js(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});if(e)e.click();return !!e})()`);
const clickText=(t,scope='button')=>js(`(()=>{const e=[...document.querySelectorAll(${JSON.stringify(scope)})].find(b=>b.textContent.includes(${JSON.stringify(t)}));if(e)e.click();return !!e})()`);
const go=async(path)=>{await click(`a[href="${path}"]`);await sleep(500)};

// Fresh, calm day: no live orders arriving, plans pre-computed so the click is quick.
await send('Page.navigate',{url:BASE+'/'}); await sleep(1500);
await js(`fetch('/api/simulator/pause',{method:'POST'}).catch(()=>0)`);
await js(`fetch('/api/reset',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'})`); await sleep(1500);
await js(`fetch('/api/recovery/plan',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'})`);
await js(`Promise.all(['D1','D2','D3','D4','D5'].flatMap(d=>[fetch('/api/inventory?dealer_id='+d),fetch('/api/analytics/trends?dealer_id='+d+'&days=14'),fetch('/api/dashboard?dealer_id='+d)]).concat([fetch('/api/network')]))`); await sleep(40000);
await send('Page.navigate',{url:BASE+'/?r=2'}); await waitFor('.rc-kpi'); await sleep(2500); startLoop();

const top=()=>scrollTo(0,0.8);
const nav=h=>tap(`a[href="${h}"]`,{scroll:false});
const tabc=t=>tap('[role=tab]',{text:t,scope:'[role=tab]'});
const later=(ms,fn)=>sleep(ms).then(fn);
// 0 intro
{ const p=cap(0); await cursorTo(700,300,1200); await later(9000,()=>cursorTo(480,260,900)); await p; }
// 1 control tower
{ const p=cap(1); await later(2500,()=>tap('.rc-kpi:nth-child(2)',{scroll:false,click:false})); await later(5000,()=>tap('.rc-kpi:nth-child(2)',{scroll:false,click:false})); await p; }
// 2 shortages
await nav('/recovery-center'); await waitFor('.rc-tabs');
{ const p=cap(2); await sleep(2500); await tap('.rc-table tbody tr',{scroll:false,click:false}); await sleep(3000); await tap('.rc-table tbody tr:nth-child(3)',{scroll:false,click:false}); await p; }
// 3 generate
await tabc('Compare');
{ const p=cap(3); await sleep(2500); await tap('button',{text:'Generate recovery plans',scope:'button'}); await waitFor('.rc-plan-grid',400); await sleep(500); await tap('.rc-plan-grid > *',{scroll:false,click:false}); await p; }
// 4 before / after
{ const p=cap(4); await sleep(1500); await scrollSel('.rc-baseline',-100,1.4); await sleep(2500); await tap('.rc-baseline',{scroll:false,click:false,dx:0.5,dy:0.7}); await p; }
// 5 why
{ const p=cap(5); await sleep(1000); await scrollSel('.why',-100,1.4); await sleep(4500); await tap('.why-reasons',{scroll:false,click:false}); await p; }
// 6 slider
{ const p=cap(6); await sleep(1500); await scrollSel('.ps',-110,1.2);
  const g=await js(`(()=>{const r=document.querySelector('.ps input');if(!r)return null;const b=r.getBoundingClientRect();return {l:b.left,w:b.width,y:b.top+b.height/2,min:+r.min||0,max:+r.max||7}})()`);
  if(g){await cursorTo(g.l+g.w*0.15,g.y); for(const f of [0.9,0.5,0.9,0.2]){await cursorTo(g.l+g.w*f,g.y,900);const v=Math.round(g.min+(g.max-g.min)*f);await js(`(()=>{const r=document.querySelector('.ps input');const set=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;set.call(r,'${v}');r.dispatchEvent(new Event('input',{bubbles:true}));r.dispatchEvent(new Event('change',{bubbles:true}))})()`);await sleep(1200)}}
  await p; }
// 7 parts network
{ const p=cap(7); await sleep(800); await scrollSel('.pn',-100,1.4); await sleep(1500); await tap('.pn-node',{scroll:false,click:false}); await sleep(3000); await tap('.pn-home',{scroll:false,click:false}); await p; }
// 8 approve
{ const p=cap(8); await sleep(1500); await tap('button',{text:'Approve Best trade-off',scope:'button'}); await sleep(2500); await tabc('Schedule'); await waitFor('.gantt',100); await sleep(500); await scrollSel('.gantt',-170,1.4); await tap('.gantt',{scroll:false,click:false,dx:0.5,dy:0.3}); await p; }
// 9 what-if click
{ const p=cap(9); await scrollSel('.rc-whatif',-160,1.2); await sleep(500); await tap('button',{text:'Delay a transfer by 2 h',scope:'button'}); await waitFor('.rc-replan',300); await p; }
// 10 replan
{ const p=cap(10); await scrollSel('.rc-replan',-100,1.2); await sleep(5000); await tap('.rc-replan table tbody tr',{scroll:false,click:false}); await later(9000,()=>tap('button',{text:'Approve replan',scope:'button'})); await p; }
// 11 analytics
{ await nav('/analytics'); {const a=Date.now()+1500; await waitFor('.imp-plain',400); CUTS.push([a,Date.now()])} await sleep(800); const p=cap(11); await top(); await tap('.imp-plain',{scroll:false,click:false,dx:0.2,dy:0.5}); await sleep(5000); await scrollSel('.imp-chart',-120,1.4); await tap('.imp-chart',{scroll:false,click:false}); await p; }
// 12 heatmap
{ js(`fetch('/api/network')`); await nav('/parts-intelligence'); const p=cap(12); await waitFor('.px-viewbar',300); await sleep(600); await tap('button',{text:'Heatmap by dealer',scope:'button'}); await waitFor('.hg',300); await sleep(1200); await tap('.hg-cell:not(:disabled)',{scroll:false,click:false}); await sleep(2500); await tap('.hg-cell:not(:disabled)',{scroll:false}); await p; }
// 13 network
{ await nav('/network'); const p=cap(13); await waitFor('.ng-node',300); await sleep(1500); await scrollSel('.ng-bar',-100,1.0); await sleep(2500);
  const nd=await js(`(()=>{const g=[...document.querySelectorAll('.ng-node')].find(x=>x.textContent.startsWith('D3'));if(!g)return null;const b=g.getBoundingClientRect();return [b.left+b.width/2,b.top+b.height/2]})()`);
  if(nd){await cursorTo(nd[0],nd[1]);await ripple();await js(`(()=>{const g=[...document.querySelectorAll('.ng-node')].find(x=>x.textContent.startsWith('D3'));g.dispatchEvent(new MouseEvent('click',{bubbles:true}))})()`)}
  await sleep(6000); await tap('button',{text:'Approved plan',scope:'button',scroll:false}); await p; }
// 14 repair orders
{ await nav('/repair-orders'); const p=cap(14); await waitFor('.ro-status',300); await sleep(800); await tabc('Needs attention'); await sleep(2500); await tabc('Late'); await sleep(2000); await tap('tbody tr',{scroll:false}); await p; }
// 15 assistant: the corner chat, opened from any page
{ await tap('.dock-fab',{scroll:false}); await sleep(900); await tap('.dock-chat .chat-suggestions button',{text:'transfer is delayed',scope:'.dock-chat .chat-suggestions button',scroll:false});
  {const a=Date.now()+2500; await waitFor('.dock-chat .chat-action',500); CUTS.push([a,Date.now()])} await sleep(800); const p=cap(15); await sleep(5000); await tap('.dock-chat .chat-action button',{click:false,scroll:false}); await p; }

// Closing slides
const slide=(h,items)=>js(`(()=>{let s=document.getElementById('slide');if(!s){s=document.createElement('div');s.id='slide';s.style.cssText='position:fixed;inset:0;z-index:99997;background:linear-gradient(135deg,#1a1744,#3b2fb8);color:#fff;display:flex;flex-direction:column;justify-content:center;padding:0 120px;gap:24px;font-family:system-ui,sans-serif';document.body.appendChild(s)}s.innerHTML=${JSON.stringify(`<div style="font-size:44px;font-weight:800">${h}</div>`+items.map(x=>`<div style="font-size:26px;line-height:1.4;opacity:.95">${x}</div>`).join(''))}})()`);
await slide('Trust: verified, stress tested',['150 / 150 random disruptions replanned into a valid, Z3-verified plan (all five dealers)','Every plan is checked against 1,000+ rules before it can be approved','Backend test suite: 134 tests passing']); await sleep(400); await cap(16);
await slide('Honest limits, and what is next',['Approvals are held in memory today: saving them to Postgres is next','Plans one dealer at a time: a network-wide plan is on the roadmap','Results are simulated comparisons on our dataset, not field results']); await sleep(400); await cap(17);
await slide('AutoFlow AI',['From parts shortage to a recovered, verified schedule, in minutes','Team Ctrl + Her · Dhanya · Bhasvati · Arulmozhi']); await sleep(400); await cap(18);
running=false; await loop; await js(`fetch('/api/reset',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'})`); ws.close(); chrome.kill();

frames=frames.filter(f=>!CUTS.some(([a,b])=>f.t>a&&f.t<b));
let txt=''; for(let i=0;i<frames.length;i++){const d=i<frames.length-1?(adj(frames[i+1].t)-adj(frames[i].t))/1000:0.8; txt+=`file '${frames[i].f}'\nduration ${Math.max(d,0.02).toFixed(3)}\n`} txt+=`file '${frames.at(-1).f}'\n`;
fs.writeFileSync('/tmp/autoflow_react_list.txt',txt); console.log('frames',frames.length);
execSync(`ffmpeg -y -loglevel error -f concat -safe 0 -i /tmp/autoflow_react_list.txt -vf "fps=30,scale=1920:1080,format=yuv420p" -c:v libx264 -crf 21 -preset medium -movflags +faststart "${MP4}"`);
const t0=frames[0].t; let inputs='',filt='',lab='';
MARKS.forEach((m,k)=>{const ms=Math.max(0,Math.round(adj(m.t)-t0));inputs+=` -i ${AUD}/n${m.i}.wav`;filt+=`[${k+1}:a]adelay=${ms}|${ms}[a${k}];`;lab+=`[a${k}]`});
filt+=`${lab}amix=inputs=${MARKS.length}:normalize=0,volume=1.5[aout]`;
const FINAL=MP4.replace('.mp4','_voiceover.mp4');
execSync(`ffmpeg -y -loglevel error -i "${MP4}"${inputs} -filter_complex "${filt}" -map 0:v -map "[aout]" -c:v copy -c:a aac -b:a 160k -shortest -movflags +faststart "${FINAL}"`);
const fmt=ms=>{const h=Math.floor(ms/3600000),m=Math.floor(ms%3600000/60000),sec=Math.floor(ms%60000/1000),x=Math.floor(ms%1000);return `${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}:${String(sec).padStart(2,'0')},${String(x).padStart(3,'0')}`};
fs.writeFileSync(MP4.replace('.mp4','.srt'),SUBS.map((u,k)=>`${k+1}\n${fmt(Math.max(0,adj(u.s)-t0))} --> ${fmt(Math.max(0,adj(u.e)-t0))}\n${u.text}\n`).join('\n'));
console.log('duration',execSync(`ffprobe -v error -show_entries format=duration -of csv=p=0 "${FINAL}"`).toString().trim(),'->',FINAL);
