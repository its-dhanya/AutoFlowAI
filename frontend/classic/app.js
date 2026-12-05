const $ = s => document.querySelector(s);
const api = async (p, body) => {
  const r = await fetch('/api' + p, body === undefined ? {} : {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
  const j = await r.json(); if (!r.ok) throw new Error(j.detail || r.statusText); return j;
};
const t = m => m == null ? '—' : String(8 + Math.floor(m/60)).padStart(2,'0') + ':' + String(m%60).padStart(2,'0');
const inr = n => '₹' + Math.round(n).toLocaleString('en-IN');
const pill = (c, txt) => `<span class="pill ${c}">${txt}</span>`;
const SEV = {critical:'red', high:'amb', medium:'blu'};
const STAT = {blocked:['red','Blocked'], recovering:['amb','Awaiting parts'], ready:['grn','Ready']};
const NAME = {fastest:'Fastest recovery', cheapest:'Lowest cost', balanced:'Best trade-off'};
let S, view = 'tower', REC = null, SEL = 'balanced', DIS = null, busy = '';

function toast(msg, bad){ const e = $('#toast'); e.textContent = msg; e.className = 'show' + (bad ? ' err' : ''); clearTimeout(toast.t); toast.t = setTimeout(()=>e.className = '', 3200); }
async function load(){ S = await api('/state'); render(); }
function render(){
  const nb = Object.values(S.status).filter(x=>x=='blocked').length;
  const items = [['tower','▦','Control Tower'],['ros','☰','Repair Orders'],['parts','⚙','Parts Intelligence'],['rec','⟲','Recovery Center']];
  $('#nav').innerHTML = items.map(([k,ic,n])=>`<button class="${k==view?'on':''}" onclick="go('${k}')"><span class="ic">${ic}</span>${n}${k=='rec'&&nb?`<span class="badge">${nb}</span>`:''}</button>`).join('');
  $('#clock').textContent = 'Demo day · 08:00 – 18:00 · ' + S.dealers[S.home].name;
  $('#view').innerHTML = ({tower, ros, parts, rec})[view]();
  if (view == 'parts') ps();
}
function go(v){ view = v; render(); window.scrollTo(0,0); }
$('#reset').onclick = async()=>{ await api('/reset', {}); REC=null; DIS=null; SEL='balanced'; await load(); toast('Demo data reset'); };
async function act(label, fn){
  busy = label; render();
  try { await fn(); } catch(e){ toast(e.message, true); }
  busy = ''; await load();
}
const btnBusy = (l, txt) => busy==l ? `<span class="spin"></span>Working…` : txt;

/* ---------- shared pieces ---------- */
const head = (title, sub, actions='') => `<div class="page-head"><div><h1>${title}</h1><p>${sub}</p></div><div class="row">${actions}</div></div>`;
const sec = (txt, extra='') => `<h3 class="sec">${txt}${extra}<span class="line"></span></h3>`;
const kpi = (l,v,s='',cls='') => `<div class="card kpi ${cls}"><div class="l">${l}</div><div class="v">${v}</div><div class="s">${s}&nbsp;</div></div>`;

function shortTable(){
  const g = S.shortages.groups;
  if(!g.length) return `<div class="card empty">No shortages detected. All required parts are covered by local stock.</div>`;
  return `<div class="tbl-wrap"><table><thead><tr><th>Part</th><th class="num">Short</th><th>Severity</th><th>Affected repair orders</th><th>Risk factors</th></tr></thead><tbody>${g.map(x=>`<tr>
    <td><span class="id">${x.part}</span><span class="sub">${S.parts[x.part].name}</span></td>
    <td class="num"><b>${x.short_qty}</b><span class="sub">local avail ${x.local_available}</span></td>
    <td>${pill(SEV[x.severity], x.severity)}</td>
    <td>${x.ros.map(r=>`<span class="chip">${r.ro}</span>`).join('')}</td>
    <td class="small">${x.shared?pill('red','Shared by '+x.ros.length+' ROs')+' ':''}<span class="mut">urgency ${x.max_urgency} · slack ${x.min_slack} min</span></td></tr>`).join('')}</tbody></table></div>`;
}

/* ---------- control tower ---------- */
function tower(){
  const sh = S.shortages, k = S.kpis, st = S.status;
  const blocked = Object.values(st).filter(x=>x=='blocked').length, recov = Object.values(st).filter(x=>x=='recovering').length;
  const pending = S.approved ? 0 : sh.groups.length;
  return head('Operations Control Tower', 'Live health of the repair floor and the dealership parts network.',
      `<button class="btn" onclick="go('rec')">${S.approved?'Open Recovery Center':'Resolve shortages →'}</button>`) + `
  <div class="grid g4">
    ${kpi('Active repair orders', S.ros.length, 'today')}
    ${kpi('Blocked by parts', blocked, recov?recov+' awaiting transfers':'needs a recovery plan', blocked?'alert':'')}
    ${kpi('Critical shortages', sh.groups.filter(g=>g.severity=='critical').length, sh.groups.length+' shortage groups', sh.groups.some(g=>g.severity=='critical')&&!S.approved?'alert':'')}
    ${kpi('Pending sourcing decisions', pending, S.approved?'plan approved':'awaiting manager', pending?'alert':'good')}
    ${kpi('Technician utilization', k.tech_utilization_pct+'%', 'booked ÷ shift hours')}
    ${kpi('Bay utilization', k.bay_utilization_pct+'%', 'booked ÷ 10 h × 5 bays')}
    ${kpi('Avg parts wait', k.avg_parts_wait_min+' min', 'blocked ROs only')}
    ${kpi('On time / scheduled', k.on_time+' / '+k.scheduled, S.schedule_is_recovery?'after recovery':'before recovery')}
  </div>
  ${sec('Detected shortages')}${shortTable()}
  ${sec('Low stock at '+S.dealers[S.home].name)}
  <div class="card flat"><div>${sh.low_stock.map(l=>`<span class="chip ${l.available==0?'':'pri'}"><b>${l.part}</b> · ${l.available} available · reorder at ${l.reorder_level}</span>`).join('')||'<span class="mut">None</span>'}</div></div>
  ${sec('Activity')}
  <div class="card flat"><div class="log">${S.events.length?S.events.slice().reverse().map(e=>`<div><span class="tm ${e.startsWith('DISRUPTION')?'d':''}"></span><span>${e}</span></div>`).join(''):'<div class="empty" style="display:block;width:100%">No activity yet. Generate a recovery plan to begin.</div>'}</div></div>
  ${S.history.length?sec('Recovery history')+`<div class="tbl-wrap"><table><thead><tr><th>#</th><th>Trigger</th><th>Policy</th><th class="num">On time</th><th class="num">Weighted lateness</th><th class="num">Sourcing cost</th><th class="num">Solve time</th></tr></thead><tbody>${S.history.map(h=>`<tr><td>${h.n}</td><td>${h.trigger}</td><td>${NAME[h.policy]}</td><td class="num">${h.kpis.on_time}/${h.kpis.scheduled}</td><td class="num">${h.kpis.weighted_lateness}</td><td class="num">${inr(h.kpis.sourcing_cost)}</td><td class="num">${h.kpis.recovery_time_ms} ms</td></tr>`).join('')}</tbody></table></div>`:''}`;
}

/* ---------- repair orders ---------- */
function ros(){
  return head('Repair Orders', 'Every active job, its parts status and where it sits on the schedule.') + `<div class="tbl-wrap"><table><thead><tr><th>Repair order</th><th>Job</th><th>Parts needed</th><th>Skill · bay</th><th class="num">Duration</th><th class="num">Promised</th><th>Status</th><th>Scheduled slot</th></tr></thead><tbody>${S.ros.map(r=>{
    const s = S.schedule[r.id], st = STAT[S.status[r.id]];
    return `<tr><td><span class="id">${r.id}</span><span class="sub">${r.customer} · ${r.vehicle.make} ${r.vehicle.model} ${r.vehicle.year}</span></td>
    <td>${r.job}<span class="sub">${'●'.repeat(r.urgency)}${'○'.repeat(3-r.urgency)} urgency</span></td>
    <td>${r.parts.map(p=>`<span class="chip">${p.qty}× ${p.part}</span>`).join('')||'<span class="mut">—</span>'}</td>
    <td>${r.skill}<span class="sub">${r.bay_types.join(' / ')}</span></td><td class="num">${r.duration} min</td><td class="num">${t(r.promised)}</td>
    <td>${pill(st[0], st[1])}</td>
    <td>${s&&!s.deferred?`<b>${t(s.start)}–${t(s.end)}</b>${s.late?' '+pill('red','+'+s.late+' min late'):''}<span class="sub">${S.techs[s.tech].name} · ${S.bays[s.bay].name}</span>`:s&&s.reason=='carried_over'?pill('amb',s.label)+'<span class="sub">ready, but past closing time</span>':`<span class="mut">${s&&s.label||'Not schedulable yet'}</span>`}</td></tr>`;}).join('')}</tbody></table></div>`;
}

/* ---------- parts ---------- */
let PQ = 'BP-100', PR = 'RO-1006';
function parts(){
  return head('Parts Intelligence', 'Network-wide inventory with strict, table-based compatibility checks.') + `
  <div class="card"><div class="search-bar"><b>Network search</b>
    <select onchange="PQ=this.value;ps()">${Object.keys(S.parts).map(p=>`<option ${p==PQ?'selected':''} value="${p}">${p} · ${S.parts[p].name}</option>`).join('')}</select>
    <span class="mut">for vehicle</span>
    <select onchange="PR=this.value;ps()"><option value="">any vehicle</option>${S.ros.map(r=>`<option ${r.id==PR?'selected':''} value="${r.id}">${r.id} · ${r.vehicle.make} ${r.vehicle.model} ${r.vehicle.year}</option>`).join('')}</select></div>
    <div id="psr" style="margin-top:16px"></div></div>
  ${sec('Network inventory')}
  <div class="tbl-wrap"><table><thead><tr><th>Dealer</th><th>Part</th><th class="num">On hand</th><th class="num">Reserved</th><th class="num">Damaged</th><th class="num">Available</th></tr></thead><tbody>${S.inventory.map(i=>`<tr><td>${i.dealer} · ${i.dealer_name}</td><td><span class="id">${i.part}</span><span class="sub">${i.name}</span></td><td class="num">${i.on_hand}</td><td class="num">${i.reserved}</td><td class="num">${i.damaged}</td><td class="num">${i.available>0?`<b>${i.available}</b>`:`<span class="mut">0</span>`}</td></tr>`).join('')}</tbody></table></div>
  ${sec('Interchangeability table')}
  <div class="card flat">${S.interchange.map(i=>`<span class="chip">${i[0]} ↔ ${i[1]} ${i[2]?pill('grn','approved'):pill('red','not approved')}</span>`).join('')}</div>`;
}
async function ps(){
  const r = await api(`/parts/search?oem=${PQ}${PR?'&ro='+PR:''}`), el = $('#psr'); if(!el) return;
  el.innerHTML = `<div class="small mut" style="margin-bottom:8px">${r.offers.length} compatible source${r.offers.length==1?'':'s'} · ${r.rejected.length} excluded</div>
  ${r.offers.length?`<div class="tbl-wrap" style="box-shadow:none"><table><thead><tr><th>Source</th><th>Part</th><th class="num">Avail</th><th class="num">Unit price</th><th class="num">Transfer fee</th><th class="num">ETA</th><th class="num">Reliability</th></tr></thead><tbody>${r.offers.map(o=>`<tr><td>${o.dealer} · ${o.dealer_name}<span class="sub">${o.km} km</span></td><td><b>${o.part}</b> ${o.alt?pill('blu','approved alternative'):''}</td><td class="num">${o.avail}</td><td class="num">${inr(o.unit_price)}</td><td class="num">${inr(o.fee)}</td><td class="num">${o.eta} min${o.delay?` <span class="pill red">+${o.delay}</span>`:''}</td><td class="num">${Math.round(o.rel*100)}%</td></tr>`).join('')}</tbody></table></div>`:'<div class="empty">No compatible stock anywhere in the network.</div>'}
  ${r.rejected.length?`<div class="rej" style="margin-top:14px"><div class="small mut"><b>Excluded</b></div>${r.rejected.map(x=>`<div><span class="x">✕</span><span><b>${x.dealer} · ${x.part}</b> <span class="mut">${x.reason}</span></span></div>`).join('')}</div>`:''}`;
}

/* ---------- gantt ---------- */
function gantt(sched){
  const D = S.day_end, by = Object.fromEntries(S.ros.map(r=>[r.id,r]));
  const axis = Array.from({length:11},(_,h)=>`<span style="left:${h*60/D*100}%">${String(8+h).padStart(2,'0')}:00</span>`).join('');
  const rows = Object.entries(S.techs).map(([id,tc])=>{
    const end = Math.min(tc.end, tc.available_until ?? tc.end);
    const off = [];
    if (tc.start > 0) off.push([0, tc.start]);
    if (end < D) off.push([end, D]);
    const bars = Object.entries(sched).filter(([i,s])=>!s.deferred && s.tech==id).map(([i,s])=>
      `<div class="g-bar u${by[i].urgency} ${s.late?'late':''}" style="left:${s.start/D*100}%;width:${(s.end-s.start)/D*100}%" title="${i} · ${by[i].job}\n${t(s.start)}–${t(s.end)} · ${S.bays[s.bay].name}\nPromised ${t(by[i].promised)}${s.late?' · '+s.late+' min late':''}"><b>${i}</b><span>${by[i].job} · ${S.bays[s.bay].name}</span></div>`).join('');
    const absent = tc.available_until!=null ? `<div class="g-bar ghost" style="left:${tc.available_until/D*100}%;width:${(D-tc.available_until)/D*100}%"><b>Absent</b></div>` : '';
    return `<div class="g-row"><div class="g-lab">${tc.name}<small>${tc.skills.slice(0,2).join(', ')}</small></div><div class="g-track">${off.map(([a,b])=>`<div class="g-off" style="left:${a/D*100}%;width:${(b-a)/D*100}%"></div>`).join('')}${absent}${bars}</div></div>`;
  }).join('');
  // jobs not on today's plan, grouped by why: carry-overs are normal (amber), anything else is stuck (red)
  const groups = {};
  Object.entries(sched).filter(([i,s])=>s.deferred).forEach(([i,s])=>{ const k = s.label||'Not scheduled'; (groups[k] = groups[k]||{carry:s.reason=='carried_over', ids:[]}).ids.push(i); });
  const defLeg = Object.entries(groups).map(([l,g])=>`<span style="color:var(--${g.carry?'amb':'red'})">${l}: ${g.ids.join(', ')}</span>`).join('');
  return `<div class="gantt"><div class="g-in"><div class="g-head"><div></div><div class="g-axis">${axis}</div></div>${rows}</div>
  <div class="g-leg"><span><i style="background:#be123c"></i>Urgency 3</span><span><i style="background:#4338ca"></i>Urgency 2</span><span><i style="background:#475569"></i>Urgency 1</span><span><i style="background:#f59e0b"></i>Finishes after promised time</span><span><i style="background:#e8edf3"></i>Outside shift</span>${defLeg}</div></div>`;
}

/* ---------- recovery center ---------- */
function stepper(){
  const st = S.approved ? (DIS ? 4 : 4) : REC ? 2 : 0;
  const steps = [['Detect','shortages found'],['Source & schedule','compare options'],['Approve','manager decision'],['Monitor','handle disruptions']];
  const cur = DIS ? 3 : S.approved ? 3 : REC ? 1 : 0;
  const done = i => i < cur || (i==2 && S.approved) || (i==1 && S.approved) || i==0 && (REC||S.approved);
  return `<div class="stepper">${steps.map((s,i)=>`<div class="step ${done(i)&&i!=cur?'done':''} ${i==cur?'cur':''}"><div class="dot">${done(i)&&i!=cur?'✓':i+1}</div><div><b>${s[0]}</b><small>${s[1]}</small></div></div>`).join('')}</div>`;
}
const kvals = [['On-time completions','on_time',v=>v,1],['Late orders','late_orders',v=>v,-1],['Carried over (ready, past closing)','carried_over',v=>v??0,-1],['Weighted lateness (min)','weighted_lateness',v=>v,-1],['Avg repair turnaround (min)','avg_turnaround_min',v=>v,-1],['Avg parts wait (min)','avg_parts_wait_min',v=>v,-1],['Technician utilization','tech_utilization_pct',v=>v+'%',0],['Bay utilization','bay_utilization_pct',v=>v+'%',0],['Sourcing cost','sourcing_cost',inr,-1],['Plan generation time','recovery_time_ms',v=>v+' ms',0]];
function kpiTable(cols){
  return `<div class="tbl-wrap"><table class="cmp"><thead><tr><th>Metric</th>${cols.map(c=>`<th class="num">${c[0]}</th>`).join('')}</tr></thead><tbody>${kvals.map(([l,k,f,dir])=>{
    const vals = cols.map(c=>c[1][k]), best = dir ? (dir>0?Math.max(...vals):Math.min(...vals)) : null;
    return `<tr><td>${l}</td>${cols.map((c,i)=>`<td class="num ${dir&&c[1][k]===best&&cols.some(o=>o[1][k]!==best)?'best':''}">${f(c[1][k])}</td>`).join('')}</tr>`;}).join('')}</tbody></table></div>`;
}
function rec(){
  const gen = `<button class="btn" ${busy?'disabled':''} onclick="genPlan()">${btnBusy('gen', REC?'Re-generate plans':'Generate recovery plans')}</button>`;
  let h = head('Recovery Center', 'One workflow from shortage to approved schedule, and back again when things go wrong.', S.approved?'':gen) + stepper();
  h += sec('1 · Detected shortages') + shortTable();
  if (DIS) return h + disrupt();
  if (REC) h += options();
  if (S.approved) h += approved();
  return h;
}
function whyText(n, p){
  const sd = p.sourcing_decision;
  if (sd) {   // schedule-aware: sources picked by real total cost once scheduled
    const c = sd.chosen, row = (l, v) => `<div>${l}: <b>${inr(v.total_rs)}</b> <span class="mut">= ${inr(v.parts_rs)} parts${v.lateness_rs?' + '+inr(v.lateness_rs)+' lateness':''}</span></div>`;
    return `<div class="tiny mut" style="margin-bottom:4px">Schedule-aware · ${sd.options_evaluated} source mix${sd.options_evaluated==1?'':'es'} scheduled and costed${sd.search=='exhaustive'?' (all of them)':''}</div>`
      + row('This plan', c) + Object.entries(sd.versus).map(([k,v])=>row({fastest:'Fastest sources',cheapest:'Cheapest sources'}[k]||k, v)).join('')
      + `<div class="tiny mut" style="margin-top:4px">Lateness priced at ${inr(sd.rs_per_weighted_late_min)} per minute × urgency weight (1 / 3 / 6)</div>`;
  }
  const o = n=='cheapest' ? 'fastest' : 'cheapest', q = REC.plans[o], d = p.kpis.sourcing_cost - q.kpis.sourcing_cost, w = p.kpis.avg_parts_wait_min - q.kpis.avg_parts_wait_min, l = p.kpis.weighted_lateness - q.kpis.weighted_lateness;
  const f = (v,u,g,b) => v==0 ? '' : `<div><b style="color:var(--${v<0==g?'grn':'red'})">${v>0?'+':'−'}${u=='₹'?inr(Math.abs(v)):Math.abs(v)+u}</b> ${b}</div>`;
  return `<div class="tiny mut" style="margin-bottom:4px">Compared with ${NAME[o].toLowerCase()}</div>` + (f(d,'₹',true,'sourcing cost')+f(Math.round(w),' min',true,'average parts wait')+f(l,' pts',true,'weighted lateness') || '<div>Same outcome</div>');
}
function options(){
  const P = REC.plans[SEL], B = REC.baseline.kpis;
  let h = sec('2 · Sourcing options', `<span class="tiny" style="text-transform:none;letter-spacing:0;font-weight:500">click a card to preview its schedule</span>`);
  h += `<div class="grid g3">${Object.entries(REC.plans).map(([n,p])=>`<div class="card opt ${n==SEL?'sel':''}" onclick="SEL='${n}';render()">
    <div class="top"><h4>${NAME[n]}</h4>${n=='balanced'?pill('blu','Recommended'):''}</div>
    ${p.sourcing.map(r=>r.lines.map(l=>`<div class="src"><div class="dealer">${l.dealer}</div><div><b>${l.qty}× ${l.part}</b> <span class="mut">from ${l.dealer_name}</span><span class="sub">arrives in ${l.eta} min · ${inr(l.qty*l.unit_price+l.fee)} · ${Math.round(l.rel*100)}% reliable${l.alt?' · approved alternative':''}</span></div></div>`).join('')).join('')}
    <div class="metrics"><div class="m"><b>${p.kpis.on_time}/${p.kpis.scheduled}</b><span>on time</span></div><div class="m"><b>${inr(p.kpis.sourcing_cost)}</b><span>sourcing cost</span></div><div class="m"><b>${p.kpis.avg_parts_wait_min}m</b><span>avg parts wait</span></div></div>
    <div class="why">${whyText(n, p)}</div></div>`).join('')}</div>`;
  h += sec('3 · Schedule', `<span class="pill gry">${NAME[SEL]}</span><span class="tiny" style="text-transform:none;letter-spacing:0;font-weight:500">CP-SAT ${P.solver.status.toLowerCase()} in ${P.solver.solve_ms} ms · ${P.violations.length||!P.verification.verified?'<b style="color:var(--red)">'+(P.violations.length+P.verification.failed.length)+' violations</b>':'✓ '+P.verification.engine+' proved '+P.verification.rules_checked+' rules (0 violations)'}</span>`) + gantt(P.schedule);
  h += sec('Why other sources were not used') + `<div class="card flat"><div class="rej">${P.sourcing.map(r=>r.rejected.map(x=>`<div><span class="x">✕</span><span><b>${r.part} · ${x.dealer} ${x.part}</b> <span class="mut">${x.reason}</span></span></div>`).join('')).join('')}</div></div>`;
  h += sec('Baseline vs optimized', `<span class="pill amb">Simulated results · computed from this run</span>`) + kpiTable([['Baseline',REC.baseline.kpis],['Fastest',REC.plans.fastest.kpis],['Lowest cost',REC.plans.cheapest.kpis],['Best trade-off',REC.plans.balanced.kpis]]) +
    `<p class="small mut">Baseline = dealers called in directory order for exact OEM stock only; jobs placed first-come-first-served on the earliest-finishing technician and bay, with no priority or look-ahead. Green = best value in row.</p>`;
  if (!S.approved) h += `<div class="sticky-act"><div><b>${NAME[SEL]}</b><div class="tiny" style="color:#94a3b8">Approving reserves stock at the source dealers and commits this schedule.</div></div><span class="spacer"></span><button class="btn" ${busy?'disabled':''} onclick="approve()">${btnBusy('app','Approve this plan')}</button></div>`;
  return h;
}
function approved(){
  return sec('4 · Live schedule', pill('grn','Approved: '+NAME[S.approved.policy])) + gantt(S.schedule) +
  sec('Simulate a disruption') + `<div class="grid g3">
    ${[['transfer_delay','⏱','Transfer delayed','The selected dealer’s shipment slips by 4 hours.','{kind:\'transfer_delay\',minutes:240}'],
       ['part_unavailable','⚠','Part unavailable','Stock at the selected source turns out damaged or sold.','{kind:\'part_unavailable\'}'],
       ['technician_absent','☹','Technician absent','An assigned technician cannot work today.','{kind:\'technician_absent\'}']].map(([k,ic,tt,d,b])=>`<div class="card"><div style="font-size:22px">${ic}</div><b>${tt}</b><p class="small mut" style="margin:4px 0 12px">${d}</p><button class="btn warn sm" ${busy?'disabled':''} onclick="dis(${b})">${btnBusy('dis','Trigger &amp; replan')}</button></div>`).join('')}</div>`;
}
function disrupt(){
  const d = DIS, P = d.proposal;
  const f = l => l.map(x=>`<div>${x[2]}× <b>${x[1]}</b> from ${x[0]} <span class="mut">· ${x[3]} min</span></div>`).join('');
  const lab = {tech:'technician', bay:'bay', start:'start', parts_ready:'parts ready', deferred:'today'};
  const val = (k,v) => (k=='start'||k=='parts_ready') ? t(v) : k=='deferred' ? (v?'carried over':'scheduled') : v==null ? '—' : String(v);
  return `<div style="height:22px"></div><div class="banner"><div class="ico">⚠</div><div style="flex:1"><b>${d.description}</b>Replanned against the approved plan, keeping unaffected jobs where they were.
    <div class="ba"><div><small>Before</small>${f(d.previous_sourcing)||'—'}</div><div><small>After replanning</small>${f(d.new_sourcing)||'—'}</div></div></div></div>
  ${sec('What changed', `<span class="pill gry">${d.changes.length} repair order${d.changes.length==1?'':'s'}</span>`)}
  <div class="card flat" style="padding:0">${d.changes.map(c=>`<div class="diff"><span class="id">${c.ro}</span><div class="chg">${Object.entries(c.diff).map(([k,v])=>`<span class="chip">${lab[k]}: ${val(k,v[0])}<span class="arrow">→</span><b>${val(k,v[1])}</b></span>`).join('')}</div>
    <span>${c.late_after>c.late_before?pill('red',c.late_after+' min late'):c.late_after?pill('amb',c.late_after+' min late'):pill('grn','on time')}</span></div>`).join('')||'<div class="empty">No schedule changes were needed.</div>'}</div>
  ${sec('Proposed schedule', `<span class="tiny" style="text-transform:none;letter-spacing:0;font-weight:500">CP-SAT ${P.solver.status.toLowerCase()} in ${P.solver.solve_ms} ms · ${P.verification.verified?'✓ '+P.verification.engine+' proved '+P.verification.rules_checked+' rules':'<b style="color:var(--red)">'+P.verification.failed.length+' rules failed</b>'} · ${P.kpis.on_time}/${P.kpis.scheduled} on time · cost ${inr(P.kpis.sourcing_cost)}</span>`)}${gantt(P.schedule)}
  <div class="sticky-act"><div><b>Approve the replanned schedule?</b><div class="tiny" style="color:#94a3b8">Updates reservations and replaces the live schedule.</div></div><span class="spacer"></span><button class="btn" ${busy?'disabled':''} onclick="approveDis()">${btnBusy('ad','Approve replan')}</button></div>`;
}
const genPlan = () => act('gen', async()=>{ REC = await api('/recovery/plan', {}); toast('3 recovery plans generated'); });
const approve = () => act('app', async()=>{ await api('/recovery/approve', {policy:SEL}); toast('Plan approved: stock reserved, schedule committed'); });
const dis = body => act('dis', async()=>{ DIS = await api('/disruption', body); });
const approveDis = () => act('ad', async()=>{ await api('/disruption/approve', {}); DIS = null; toast('Replan approved'); });
load();
