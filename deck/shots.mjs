import fs from 'fs'; import {spawn} from 'child_process';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const chrome=spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',['--headless=new','--remote-debugging-port=9334','--user-data-dir=/tmp/rec/prof2','--hide-scrollbars','about:blank'],{stdio:'ignore'});
let tabs; for(let i=0;i<40;i++){try{tabs=await(await fetch('http://127.0.0.1:9334/json')).json(); if(tabs.find(t=>t.type=='page'))break;}catch{} await sleep(250);}
const ws=new WebSocket(tabs.find(t=>t.type=='page').webSocketDebuggerUrl); await new Promise(r=>ws.onopen=r);
let id=0; const pend=new Map(); ws.onmessage=e=>{const m=JSON.parse(e.data); if(m.id&&pend.has(m.id)){pend.get(m.id)(m);pend.delete(m.id)}};
const send=(method,params={})=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method,params}))});
const js=async e=>(await send('Runtime.evaluate',{expression:e,awaitPromise:true,returnByValue:true})).result?.result?.value;
await send('Page.enable'); await send('Emulation.setDeviceMetricsOverride',{width:1360,height:900,deviceScaleFactor:2,mobile:false});
const waitFor=async s=>{for(let i=0;i<80;i++){if(await js(`!!document.querySelector('${s}')`))return;await sleep(150)}};
async function shot(name, expr){ await js(`document.querySelectorAll('.sticky-act').forEach(e=>e.remove());const t=document.getElementById('toast');if(t)t.style.display='none'`); const r=await js(expr); await sleep(300);
  const x=r; const res=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true,clip:{x:x.x,y:x.y,width:x.w,height:x.h,scale:1}});
  fs.writeFileSync(`deck/img/${name}.png`,Buffer.from(res.result.data,'base64')); console.log(name,x.w,x.h); }
const rect=sel=>`(()=>{const e=document.querySelector('${sel}').getBoundingClientRect();return{x:e.left+scrollX,y:e.top+scrollY,w:e.width,h:e.height}})()`;
await send('Page.navigate',{url:'http://localhost:8000/?s=1'}); await sleep(1000);
await js(`fetch('/api/reset',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'})`);
await send('Page.navigate',{url:'http://localhost:8000/?s=2'}); await waitFor('.kpi');
await shot('tower',`(()=>{const a=document.querySelector('.kpi').getBoundingClientRect(),b=document.querySelector('.tbl-wrap').getBoundingClientRect();return{x:a.left+scrollX,y:a.top+scrollY,w:b.right-a.left,h:b.bottom-a.top}})()`);
await js(`go('rec'); genPlan()`); await waitFor('.opt'); await sleep(2500);
await shot('options',rect('.grid.g3'));
await shot('gantt',rect('.gantt'));
await js(`document.querySelector('.sticky-act .btn').click()`); await waitFor('.g3 .btn.warn'); await sleep(500);
await js(`[...document.querySelectorAll('button')].find(b=>b.textContent.includes('Trigger')).click()`); await waitFor('.banner'); await sleep(2500);
await shot('disrupt',`(()=>{const a=document.querySelector('.banner').getBoundingClientRect(),d=[...document.querySelectorAll('.diff')].pop().getBoundingClientRect();return{x:a.left+scrollX,y:a.top+scrollY,w:a.width,h:d.bottom-a.top}})()`);
await js(`fetch('/api/reset',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'})`);
ws.close(); chrome.kill();
