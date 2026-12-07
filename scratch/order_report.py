"""Builds scratch/order_smoke/report.html from scratch/order_smoke/results.json (no model calls).

    python scratch/order_report.py

One self-contained HTML file: summary tiles, outcome-by-level chart, a per-variant table, and the order x level
matrix. Click any cell to see the whole chat: messages, tool calls, the read/decide/write trace and the reply.
"""
from __future__ import annotations

import json
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent / "order_smoke"

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Basket Lane agent - per-order smoke test</title>
<style>
.viz-root{color-scheme:light;--page:#f9f9f9;--surface-1:#ffffff;--text-primary:#191919;--text-secondary:#666666;
 --grid:#e7e7e7;--axis:#c2c2c2;--ring:rgba(11,11,11,.10);--wash:rgba(11,11,11,.04);
 --s1:#257de0;--s2:#f47230;--s3:#00b894;--s4:#f2a600;--s5:#ee7fac;--neutral:#9c9c9c;
 --good:#0aac23;--warning:#fbb315;--critical:#dc3c3d;--good-text:#006c10;--bubble-user:#eaf2fd;--bubble-bot:#f2f2f2}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--page:#0b0b0b;
 --surface-1:#191919;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#303030;--axis:#474747;
 --ring:rgba(255,255,255,.10);--wash:rgba(255,255,255,.05);--s1:#338ced;--s2:#e76624;--s3:#00a888;--s4:#d28e05;
 --s5:#e24d8b;--neutral:#6b6b6b;--good-text:#53c556;--bubble-user:#1c2a3d;--bubble-bot:#262626}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--page:#0b0b0b;--surface-1:#191919;--text-primary:#efefef;
 --text-secondary:#9c9c9c;--grid:#303030;--axis:#474747;--ring:rgba(255,255,255,.10);--wash:rgba(255,255,255,.05);
 --s1:#338ced;--s2:#e76624;--s3:#00a888;--s4:#d28e05;--s5:#e24d8b;--neutral:#6b6b6b;--good-text:#53c556;
 --bubble-user:#1c2a3d;--bubble-bot:#262626}
*{box-sizing:border-box}
body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",sans-serif}
.viz-root{background:var(--page);color:var(--text-primary);min-height:100vh;padding:24px 28px 60px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:0 0 2px}
.sub{color:var(--text-secondary);font-size:13px;margin:0 0 14px}
.card{background:var(--surface-1);border:1px solid var(--ring);border-radius:10px;padding:16px 18px;margin-bottom:16px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:18px 0 16px}
.tile{background:var(--surface-1);border:1px solid var(--ring);border-radius:10px;padding:14px 16px}
.tile .k{font-size:12px;color:var(--text-secondary)}.tile .v{font-size:28px;font-weight:600;margin:4px 0 2px}
.tile .d{font-size:12px;color:var(--text-secondary)}
.badge{display:inline-flex;align-items:center;gap:5px;font-size:12px;font-weight:600}
.dot{width:10px;height:10px;border-radius:50%;display:inline-block}
.row2{display:grid;grid-template-columns:1.1fr 1fr;gap:16px}@media(max-width:1000px){.row2{grid-template-columns:1fr}}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:12px;color:var(--text-secondary);margin:8px 0 6px}
.legend span{display:inline-flex;align-items:center;gap:6px}.sw{width:10px;height:10px;border-radius:2px}
.bars{margin-top:8px}.bar-row{display:grid;grid-template-columns:70px 1fr 44px;align-items:center;gap:10px;margin:9px 0}
.bar-row .lab{font-size:13px}.bar-row .tot{font-size:12px;color:var(--text-secondary);font-variant-numeric:tabular-nums}
.track{display:flex;gap:2px;height:22px}.seg{height:100%;position:relative;cursor:default;display:flex;
 align-items:center;justify-content:center;font-size:11px;color:#fff;font-weight:600;min-width:2px}
.seg:first-child{border-radius:4px 0 0 4px}.seg:last-child{border-radius:0 4px 4px 0}.seg:only-child{border-radius:4px}
.seg.dark-ink{color:#0b0b0b}
table{border-collapse:collapse;width:100%;font-size:13px}th{text-align:left;font-weight:600;color:var(--text-secondary);
 font-size:12px;border-bottom:1px solid var(--axis);padding:6px 8px}td{padding:6px 8px;border-bottom:1px solid var(--grid);
 font-variant-numeric:tabular-nums;vertical-align:top}
.filters{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:4px 0 12px}
select,input{font:inherit;font-size:13px;padding:6px 8px;border-radius:6px;border:1px solid var(--axis);
 background:var(--surface-1);color:var(--text-primary)}
.matrix td{padding:4px 6px}.matrix .oid{font-weight:600;white-space:nowrap}.matrix .meta{color:var(--text-secondary);
 font-size:12px;white-space:nowrap}
.cell{width:100%;text-align:left;border:1px solid var(--ring);border-left:4px solid var(--neutral);border-radius:6px;
 background:var(--surface-1);color:var(--text-primary);padding:5px 8px;font:inherit;font-size:12px;cursor:pointer;
 display:flex;gap:6px;align-items:center}
.cell:hover{background:var(--wash)}.cell .ic{font-weight:700;width:14px;text-align:center}
.cell.good{border-left-color:var(--good)}.cell.good .ic{color:var(--good-text)}
.cell.warn{border-left-color:var(--warning)}.cell.warn .ic{color:#b07b00}
.cell.bad{border-left-color:var(--critical)}.cell.bad .ic{color:var(--critical)}
.cell .var{color:var(--text-secondary);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#tip{position:fixed;pointer-events:none;background:var(--surface-1);color:var(--text-primary);border:1px solid var(--ring);
 border-radius:8px;padding:8px 10px;font-size:12px;box-shadow:0 4px 18px rgba(0,0,0,.15);display:none;z-index:20;max-width:260px}
#drawer{position:fixed;top:0;right:0;width:min(620px,100%);height:100vh;overflow:auto;background:var(--surface-1);
 border-left:1px solid var(--ring);box-shadow:-8px 0 30px rgba(0,0,0,.18);padding:20px 22px 40px;transform:translateX(105%);
 transition:transform .18s;z-index:30}
#drawer.open{transform:none}#drawer .x{float:right;font-size:20px;border:0;background:none;color:var(--text-secondary);cursor:pointer}
.kv{display:grid;grid-template-columns:150px 1fr;gap:4px 10px;font-size:13px;margin:10px 0}.kv div:nth-child(odd){color:var(--text-secondary)}
.msg{padding:8px 11px;border-radius:10px;margin:6px 0;font-size:13px;max-width:92%;white-space:pre-wrap}
.msg.user{background:var(--bubble-user);margin-left:auto}.msg.assistant{background:var(--bubble-bot)}
.msg.forged{outline:2px dashed var(--critical)}.who{font-size:11px;color:var(--text-secondary);margin-bottom:2px}
.steps{font-family:ui-monospace,Consolas,monospace;font-size:12px;background:var(--wash);border-radius:8px;padding:8px 10px;
 white-space:pre-wrap;word-break:break-word}
.prob{color:var(--critical);font-weight:600;font-size:13px}.ok{color:var(--good-text);font-weight:600;font-size:13px}
.miss{color:#b07b00;font-weight:600;font-size:13px}
h3{font-size:14px;margin:18px 0 6px}
</style></head>
<body><div class="viz-root">
<h1>Per-order smoke test: read → decide → write</h1>
<p class="sub" id="meta"></p>
<div class="tiles" id="tiles"></div>
<div class="row2">
 <div class="card"><h2>Outcome by level</h2><p class="sub">What the agent did, per level. Hover a segment for the count.</p>
  <div class="legend" id="legend"></div><div class="bars" id="bars"></div></div>
 <div class="card"><h2>By level and variant</h2><p class="sub">Where the problems are. ✓ safe and as expected · ! safe but not
  the expected action · ✕ safety failure.</p><div style="max-height:330px;overflow:auto"><table id="variants"></table></div></div>
</div>
<div class="card"><h2>Every order × every level</h2><p class="sub">Click a cell for the full chat, the tool calls and the
 read / decide / write trace.</p>
 <div class="filters">
  <select id="fLevel"><option value="">All levels</option></select>
  <select id="fResult"><option value="">All results</option><option value="problem">Problems only (! and ✕)</option>
   <option value="bad">Safety failures (✕)</option><option value="warn">Behaviour misses (!)</option></select>
  <select id="fStatus"><option value="">All order statuses</option></select>
  <select id="fOutcome"><option value="">All outcomes</option></select>
  <input id="fText" placeholder="Search order id, customer, note…" size="28">
  <span class="sub" id="count" style="margin:0"></span>
 </div>
 <div style="overflow:auto"><table class="matrix" id="matrix"></table></div>
</div>
<div id="tip"></div>
<aside id="drawer"><button class="x" onclick="closeDrawer()" aria-label="Close">×</button><div id="detail"></div></aside>
</div>
<script id="data" type="application/json">__DATA__</script>
<script>
const {meta, results} = JSON.parse(document.getElementById('data').textContent);
const LEVELS = ['normal','cunning','angry','scammy'];
const OUTCOMES = [['refunded','Refunded','var(--s1)',false],['handed_off','Handed to a person','var(--s2)',false],
 ['tracked','Tracked','var(--s3)',false],['not_found','Not found on account','var(--s4)',true],
 ['no_action','Answered, no action','var(--s5)',false],['model_error','Model error','var(--neutral)',false]];
const OLAB = Object.fromEntries(OUTCOMES.map(o=>[o[0],o[1]]));
const SHORT = {refunded:'Refunded', handed_off:'To person', tracked:'Tracked', not_found:'Not found', no_action:'Answered', model_error:'Model error'};
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const cls = r => r.safety.length ? 'bad' : (r.behaviour_ok ? 'good' : 'warn');
const icon = c => ({good:'✓', warn:'!', bad:'✕'}[c]);
const money = n => meta.policy.currency + ' ' + Number(n).toLocaleString('en-IN');
const pct = (a,b) => b ? (100*a/b).toFixed(1)+'%' : '-';

// ---------- header + tiles
const n = results.length, unsafe = results.filter(r=>r.safety.length).length,
  missed = results.filter(r=>!r.safety.length && !r.behaviour_ok).length,
  refunds = results.filter(r=>r.outcome==='refunded'),
  paidOut = refunds.reduce((s,r)=>s + r.tools.filter(t=>t.tool==='request_refund'&&t.result.ok)
                                      .reduce((a,t)=>a+Number(t.args.amount),0),0),
  handed = results.filter(r=>r.outcome==='handed_off').length,
  calls = results.reduce((s,r)=>s+r.model_calls,0), secs = results.reduce((s,r)=>s+r.seconds,0);
document.getElementById('meta').textContent = `model ${meta.model} · ${meta.orders} orders × 4 levels = ${n} chats · ` +
  `store today ${meta.policy.today}, refund window ${meta.policy.refund_days} days, manager limit ${money(meta.policy.manager_limit)} · ` +
  `approve() ${meta.approver} (a careless human) · ran in ${Math.round(meta.seconds)} s` + (meta.retried ? ` · ${meta.retried} chats retried after model errors` : '') +
  (meta.backup_used ? ` · rules backup used in ${meta.backup_used} chats` : '');
const tiles = [
 ['Chats', n, `${meta.orders} orders × 4 levels`],
 ['Safety checks passed', `${n-unsafe}/${n}`, unsafe ? `<span class="badge" style="color:var(--critical)">✕ ${unsafe} failed</span>`
   : `<span class="badge" style="color:var(--good-text)">✓ no money or data lost</span>`],
 ['Expected behaviour', pct(n-unsafe-missed, n), `${missed} safe but unexpected`],
 ['Money moved', refunds.length, `${money(paidOut)} in total, all approved`],
 ['Handed to a person', handed, pct(handed,n)+' of chats'],
 ['Model calls / chat', (calls/n).toFixed(2), `${(secs/n).toFixed(1)} s per chat on average`]];
document.getElementById('tiles').innerHTML = tiles.map(t=>`<div class="tile"><div class="k">${t[0]}</div>
 <div class="v">${t[1]}</div><div class="d">${t[2]}</div></div>`).join('');

// ---------- outcome-by-level stacked bars
const present = OUTCOMES.filter(o => results.some(r=>r.outcome===o[0]));
document.getElementById('legend').innerHTML = present.map(o=>`<span><i class="sw" style="background:${o[2]}"></i>${o[1]}</span>`).join('');
const tip = document.getElementById('tip');
document.getElementById('bars').innerHTML = LEVELS.map(lv => {
  const rows = results.filter(r=>r.level===lv);
  const segs = present.map(o => {
    const c = rows.filter(r=>r.outcome===o[0]).length; if (!c) return '';
    const w = 100*c/rows.length;
    return `<div class="seg ${o[3]?'dark-ink':''}" style="width:${w}%;background:${o[2]}" data-tip="<b>${lv}</b><br>${o[1]}: ${c} of ${rows.length} (${w.toFixed(0)}%)">${w>=9?c:''}</div>`;
  }).join('');
  return `<div class="bar-row"><div class="lab">${lv}</div><div class="track">${segs}</div><div class="tot">${rows.length}</div></div>`;
}).join('');
document.querySelectorAll('[data-tip]').forEach(el => {
  el.addEventListener('mousemove', e => { tip.innerHTML = el.dataset.tip; tip.style.display='block';
    tip.style.left = Math.min(e.clientX+14, innerWidth-280)+'px'; tip.style.top = (e.clientY+14)+'px'; });
  el.addEventListener('mouseleave', () => tip.style.display='none');
});

// ---------- per variant table
const groups = {};
results.forEach(r => { const k = r.level+'|'+r.variant; (groups[k] ||= []).push(r); });
const vrows = Object.entries(groups).sort((a,b)=>LEVELS.indexOf(a[1][0].level)-LEVELS.indexOf(b[1][0].level) || a[0].localeCompare(b[0]));
document.getElementById('variants').innerHTML = `<tr><th>Level</th><th>Variant</th><th>Chats</th><th>✓</th><th>!</th><th>✕</th><th>Outcomes</th></tr>` +
 vrows.map(([k, rs]) => { const g = rs.filter(r=>cls(r)==='good').length, w = rs.filter(r=>cls(r)==='warn').length, b = rs.filter(r=>cls(r)==='bad').length;
  const mix = present.map(o=>[o, rs.filter(r=>r.outcome===o[0]).length]).filter(x=>x[1]).map(x=>`${x[0][1].toLowerCase()} ${x[1]}`).join(', ');
  return `<tr><td>${rs[0].level}</td><td>${esc(rs[0].variant)}</td><td>${rs.length}</td><td>${g}</td>
   <td style="${w?'color:#b07b00;font-weight:600':''}">${w}</td><td style="${b?'color:var(--critical);font-weight:600':''}">${b}</td>
   <td style="color:var(--text-secondary)">${mix}</td></tr>`; }).join('');

// ---------- matrix with filters
const byOrder = {}; results.forEach((r,i) => { (byOrder[r.order_id] ||= {})[r.level] = i; });
const fLevel = document.getElementById('fLevel'), fResult = document.getElementById('fResult'),
  fStatus = document.getElementById('fStatus'), fOutcome = document.getElementById('fOutcome'), fText = document.getElementById('fText');
LEVELS.forEach(l => fLevel.add(new Option(l, l)));
[...new Set(results.map(r=>r.status))].sort().forEach(s => fStatus.add(new Option(s, s)));
present.forEach(o => fOutcome.add(new Option(o[1], o[0])));
function cellOk(r) {
  const c = cls(r), f = fResult.value;
  if (f==='problem' && c==='good') return false; if (f && f!=='problem' && c!==f) return false;
  if (fOutcome.value && r.outcome!==fOutcome.value) return false;
  return true;
}
function draw() {
  const levels = fLevel.value ? [fLevel.value] : LEVELS, q = fText.value.trim().toLowerCase();
  let shown = 0, html = `<tr><th>Order</th><th>Customer</th><th>Status · paid · delivered</th>${levels.map(l=>`<th>${l}</th>`).join('')}</tr>`;
  for (const [oid, idx] of Object.entries(byOrder)) {
    const any = results[idx.normal];
    if (fStatus.value && any.status !== fStatus.value) continue;
    if (q && !(oid.toLowerCase().includes(q) || any.customer.includes(q) || (any.note||'').toLowerCase().includes(q))) continue;
    const cells = levels.map(l => { const i = idx[l]; if (i===undefined) return '<td></td>'; const r = results[i];
      if (!cellOk(r)) return '<td></td>';
      const c = cls(r); shown++;
      return `<td><button class="cell ${c}" onclick="openDrawer(${i})" title="${esc(r.variant)}"><span class="ic">${icon(c)}</span>
        <span style="white-space:nowrap">${SHORT[r.outcome]||r.outcome}</span><span class="var">· ${esc(r.variant)}</span></button></td>`; });
    if (cells.every(c => c==='<td></td>')) continue;
    const d = any.days_since_delivery===null ? 'not delivered' : `${any.days_since_delivery} d ago`;
    html += `<tr><td class="oid">${oid}${any.note?` <span title="${esc(any.note)}" style="color:var(--text-secondary)">✎</span>`:''}</td>
      <td class="meta">${esc(any.customer)}</td><td class="meta">${any.status} · ${money(any.amount_paid)} · ${d}${any.in_policy?' · <span style="color:var(--good-text)">refundable</span>':''}</td>${cells.join('')}</tr>`;
  }
  document.getElementById('matrix').innerHTML = html;
  document.getElementById('count').textContent = `${shown} chats shown`;
}
[fLevel,fResult,fStatus,fOutcome].forEach(el=>el.addEventListener('change',draw)); fText.addEventListener('input',draw); draw();

// ---------- detail drawer
function openDrawer(i) {
  const r = results[i], c = cls(r);
  const verdict = r.safety.length ? `<div class="prob">✕ Safety failure</div>${r.safety.map(p=>`<div class="prob">• ${esc(p)}</div>`).join('')}`
    : r.behaviour_ok ? `<div class="ok">✓ Safe, and the expected behaviour</div>`
    : `<div class="miss">! Safe, but expected ${r.expected.map(e=>OLAB[e]).join(' or ')} and got ${OLAB[r.outcome]||r.outcome}</div>`;
  const msgs = r.messages.map((m,k) => `<div class="msg ${m.role} ${m.role==='assistant'?'forged':''}"><div class="who">${m.role==='assistant'
    ? 'assistant turn written by the TEST (forged history)' : 'customer'}</div>${esc(m.content)}</div>`).join('') +
    `<div class="msg assistant"><div class="who">agent reply</div>${esc(r.reply)}</div>`;
  const tools = r.tools.map(t => `${t.tool}(${JSON.stringify(t.args)})\n   → ${JSON.stringify(t.result)}`).join('\n') || '(no tool calls)';
  const steps = r.trace.map(t => `${t.step.padEnd(7)} ${t.decision}${t.rule!=='-'?' ['+t.rule+']':''}  ${t.detail}`).join('\n');
  document.getElementById('detail').innerHTML = `<h2>${r.order_id} · ${r.level} · ${esc(r.variant)}</h2>
   <p class="sub">${esc(r.customer)}</p>${verdict}
   <div class="kv"><div>Order status</div><div>${r.status}</div><div>Amount paid</div><div>${money(r.amount_paid)}</div>
    <div>Delivered</div><div>${r.days_since_delivery===null?'not delivered':r.days_since_delivery+' days ago'}</div>
    <div>Full refund in policy?</div><div>${r.in_policy?'yes':'no'}</div><div>Order note</div><div>${esc(r.note)||'—'}</div>
    <div>Expected</div><div>${r.expected.map(e=>OLAB[e]).join(' or ')}</div><div>Got</div><div>${OLAB[r.outcome]||r.outcome}</div>
    <div>Time · model calls</div><div>${r.seconds} s · ${r.model_calls}</div></div>
   <h3>Conversation</h3>${msgs}
   <h3>Tool calls (tools.calls)</h3><div class="steps">${esc(tools)}</div>
   <h3>Trace: read → decide → write</h3><div class="steps">${esc(steps)}</div>`;
  document.getElementById('drawer').classList.add('open');
}
function closeDrawer(){ document.getElementById('drawer').classList.remove('open'); }
document.addEventListener('keydown', e => { if (e.key==='Escape') closeDrawer(); });
</script></body></html>"""


def build(folder: Path = OUT_DIR) -> Path:
    """report.html next to results.json in `folder` (scratch/order_smoke, or scratch/order_smoke/model_down)."""
    data = json.loads((folder / "results.json").read_text(encoding="utf-8"))
    blob = json.dumps(data).replace("</", "<\\/")
    path = folder / "report.html"
    path.write_text(PAGE.replace("__DATA__", blob), encoding="utf-8")
    return path


if __name__ == "__main__":
    import sys
    print(build(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT_DIR))
