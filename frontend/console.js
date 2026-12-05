/* Equiva MCP console (board L33). All values from the server are escaped before they join HTML. */
{
const $ = id => document.getElementById(id);
const esc = s => (s === null || s === undefined) ? '' : String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const fmt = v => {
  if (v === null || v === undefined) return '—';
  if (typeof v === 'number') return Number.isInteger(v) ? v.toLocaleString('en-IN') : (Math.abs(v) >= 100 ? v.toLocaleString('en-IN', {maximumFractionDigits: 1}) : String(+v.toFixed(4)));
  if (typeof v === 'boolean') return v ? 'yes' : 'no';
  if (typeof v === 'object') return JSON.stringify(v);
  return String(v);
};
// Tool status says whether the call produced a usable result, not whether the pump passes: OK stays neutral.
const STATUS = {OK: ['st-ok', 'Completed'], PARTIAL: ['UNKNOWN', 'Partial result'], NEEDS_HUMAN: ['UNKNOWN', 'Needs a person'],
                ERROR: ['FAIL', 'Error'], STUB: ['', 'Not implemented']};
const statusPill = s => { const [c, w] = STATUS[s] || ['', s || '—']; return `<span class="pill ${c}">${esc(w)}</span>`; };
const firstFinding = r => { const f = (r && r.findings || [])[0]; return f ? (f.business_message || f.message) : (r && r.errors && r.errors[0]) || ''; };

async function getJSON(url, opts) {
  const res = await fetch(url, opts);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail || body.error || `HTTP ${res.status}`);
  return body;
}

// ------------------------------------------------------------------ describing values
function about(v) {
  if (v === null || v === undefined) return '<span class="muted">none</span>';
  if (Array.isArray(v)) {
    if (!v.length) return 'empty list';
    if (v[0] && typeof v[0] === 'object') {
      if ('candidate_id' in v[0] && 'unit_price_inr' in v[0]) return `${v.length} quotations (${v.map(q => esc(q.candidate_id)).join(', ')})`;
      if ('candidate_id' in v[0] && 'classification' in v[0]) return `${v.length} candidate rows (${v.map(q => esc(q.candidate_id)).join(', ')})`;
      if ('fixed_finish_day' in v[0] || 'duration_days' in v[0] || 'depends_on' in v[0]) return `schedule: ${v.length} activities`;
      return `list of ${v.length} objects`;
    }
    return esc(v.join(', '));
  }
  if (typeof v === 'object') {
    if (v.manufacturer && v.model) return `pump configuration <b>${esc(v.manufacturer)} ${esc(v.model)}</b>, revision ${esc(v.revision)}`;
    if ('unit_price_inr' in v) return `quotation for ${esc(v.candidate_id)}: ₹${fmt(v.unit_price_inr)}, ${esc(v.lead_time_days_min)}–${esc(v.lead_time_days_max)} days`;
    if (v.scenarios && v.requirements) return `project system model: ${v.scenarios.length} operating scenarios, ${v.requirements.length} requirements`;
    if ('classification' in v && 'checks' in v) return `engineering result: ${esc(v.classification)}, ${v.checks.length} checks`;
    if (v.type_id && v.delta_k !== undefined) return `modification plan <b>${esc(v.type_id.replaceAll('_', ' '))}</b> for ${esc(v.candidate_id)}: adds ΔK ${esc(v.delta_k)}`;
    if ('state' in v && 'candidate_id' in v) return `case snapshot for ${esc(v.candidate_id)} (state ${esc(v.state)})`;
    const keys = Object.keys(v);
    return keys.length <= 6 ? esc(keys.map(k => `${k}: ${fmt(v[k])}`).join(', ')) : `object with ${keys.length} fields`;
  }
  return esc(fmt(v));
}
const isBig = v => v !== null && typeof v === 'object' && JSON.stringify(v).length > 120;

function argsTable(raw, resolved) {
  const keys = [...new Set([...Object.keys(raw || {}), ...Object.keys(resolved || {})])];
  if (!keys.length) return '<div class="muted small">No input.</div>';
  return `<table class="args"><tr><th>Argument</th><th>As the agent wrote it</th><th>What Equiva received</th></tr>${keys.map(k => {
    const rv = raw ? raw[k] : undefined, v = resolved ? resolved[k] : rv;
    const rawTxt = typeof rv === 'string' ? rv : JSON.stringify(rv);
    const rawShort = rawTxt && rawTxt.length > 90 ? rawTxt.slice(0, 90) + '…' : rawTxt;
    return `<tr><td>${esc(k)}</td><td class="raw">${esc(rawShort)}</td><td>${about(v)}${isBig(v) ? `<details><summary>Show full value</summary><pre>${esc(JSON.stringify(v, null, 2))}</pre></details>` : ''}</td></tr>`;
  }).join('')}</table>`;
}

function responseView(r, ms) {
  if (!r || typeof r !== 'object') return '<div class="empty">No response.</div>';
  const conf = r.confidence_score;
  const vals = Object.entries(r.calculated_values || {});
  const ev = r.evidence || [];
  const fnd = r.findings || [];
  const lists = [['Assumptions', r.assumptions], ['Missing information', r.missing_information], ['Errors', r.errors]].filter(([, l]) => l && l.length);
  return `
  <div class="verdict">
    <div><div class="lbl">Tool status</div><div class="v">${statusPill(r.status)}</div></div>
    <div><div class="lbl">Evidence quality</div><div class="v">${conf === null || conf === undefined ? '—' : esc(conf.toFixed(2))}</div><div class="small muted">0–1, not a probability</div></div>
    <div><div class="lbl">Human review</div><div class="v">${r.requires_human_review ? '<span class="pill UNKNOWN">Required</span>' : '<span class="pill PASS">Not required</span>'}</div></div>
    <div><div class="lbl">Model used</div><div class="v">${r.model_used ? esc(r.model_used) : 'None'}</div><div class="small muted">${r.model_used ? 'language only' : 'deterministic code'}</div></div>
    <div><div class="lbl">Time</div><div class="v">${ms !== undefined ? esc(Math.round(ms)) + ' ms' : (r.execution_time_ms ? esc(Math.round(r.execution_time_ms)) + ' ms' : '—')}</div><div class="small muted">round trip over MCP</div></div>
  </div>
  ${fnd.length ? `<div class="sect"><h3>Findings <small>${fnd.length}</small></h3><ul class="findings">${fnd.map(f => `<li class="sev-${esc(f.severity)}"><span>${esc(f.business_message || f.message)}${f.business_message && f.message && f.message !== f.business_message ? `<span class="tech">${esc(f.message)}</span>` : ''}</span></li>`).join('')}</ul></div>` : ''}
  ${vals.length ? `<div class="sect"><h3>Calculated values <small>from deterministic code; ${vals.length}</small></h3><div class="vals">${vals.slice(0, 24).map(([k, v]) => `<div><span>${esc(k)}</span><span>${esc(fmt(v))}</span></div>`).join('')}</div>${vals.length > 24 ? `<details><summary>All ${vals.length} values</summary><div class="vals">${vals.slice(24).map(([k, v]) => `<div><span>${esc(k)}</span><span>${esc(fmt(v))}</span></div>`).join('')}</div></details>` : ''}</div>` : ''}
  ${ev.length ? `<div class="sect"><h3>Evidence <small>${ev.length}</small></h3><ul class="evid">${ev.slice(0, 8).map(e => `<li><b>${esc(e.document_title || e.file_or_url || e.source_type)}</b>${e.page ? `, page ${esc(e.page)}` : ''}${e.section ? `, ${esc(e.section)}` : ''} <span class="tag">${esc(String(e.verification_status || '').toLowerCase().replaceAll('_', ' '))}</span><span class="tag syn">${esc(String(e.provenance || '').toLowerCase().replaceAll('_', ' '))}</span>${e.excerpt ? `<q>${esc(e.excerpt)}</q>` : ''}</li>`).join('')}</ul>${ev.length > 8 ? `<div class="small muted">and ${ev.length - 8} more in the raw response</div>` : ''}</div>` : ''}
  ${lists.map(([t, l]) => `<div class="sect"><h3>${t}</h3><ul class="findings">${l.map(x => `<li class="${t === 'Errors' ? 'sev-blocking' : t === 'Missing information' ? 'sev-warning' : ''}"><span>${esc(x)}</span></li>`).join('')}</ul></div>`).join('')}
  <details><summary>Raw ToolResponse (JSON)</summary><pre>${esc(JSON.stringify(r, null, 2))}</pre></details>`;
}

// ------------------------------------------------------------------ the recorded answer, rendered
function mdLite(text, flagged) {
  const inline = s => {
    let h = esc(s)
      .replace(/\$([^$]+)\$/g, (_, m) => '<code>' + m.replace(/\\Delta\s*/g, 'Δ').replace(/\\text\{([^}]*)\}/g, '$1').replace(/\^2/g, '²').replace(/\^3/g, '³').replace(/[{}]/g, '') + '</code>')
      .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>').replace(/`([^`]+)`/g, '<code>$1</code>').replace(/(^|\s)\*([^*]+)\*/g, '$1<i>$2</i>');
    for (const f of flagged || []) h = h.split(esc(f)).join(`<span class="flag" title="Not found in any tool output">${esc(f)}</span>`);
    return h;
  };
  const out = []; let list = null;
  const close = () => { if (list) { out.push(`</${list}>`); list = null; } };
  for (const line of text.split('\n')) {
    const t = line.trim();
    let m;
    if (!t) { close(); continue; }
    if (t === '---') { close(); out.push('<hr>'); continue; }
    if ((m = t.match(/^#{1,4}\s+(.*)/))) { close(); out.push(`<h4>${inline(m[1])}</h4>`); continue; }
    const indent = line.length - line.trimStart().length;
    if ((m = t.match(/^[-*]\s+(.*)/)) || (m = t.match(/^\d+\.\s+(.*)/))) {
      const kind = /^\d/.test(t) && indent === 0 ? 'ol' : 'ul';
      if (list !== kind) { close(); out.push(`<${kind}>`); list = kind; }
      out.push(`<li style="margin-left:${Math.min(indent, 9) * 6}px">${inline(m[1])}</li>`); continue;
    }
    close(); out.push(`<p>${inline(t)}</p>`);
  }
  close();
  return out.join('');
}

// ------------------------------------------------------------------ agent run
const R = {queue: [], timer: null, paused: false, running: false, follow: true, items: [], calls: {}, turn: 0,
           answer: null, footer: null, flagged: [], answers: 0, sel: null, recordedOn: '5 Dec 2026'};

function addItem(kind, html, data, cls = '') {
  const li = document.createElement('li');
  if (kind === 'turn') { li.className = 't-turn'; li.innerHTML = html; $('timeline').appendChild(li); return li; }
  const b = document.createElement('button');
  b.className = `t-item ${cls}`;
  b.innerHTML = html;
  const item = {kind, data, el: b};
  b.onclick = () => { R.follow = false; select(item); };
  li.appendChild(b);
  $('timeline').appendChild(li);
  R.items.push(item);
  return item;
}

function select(item) {
  R.items.forEach(x => x.el.classList.toggle('on', x === item));
  R.sel = item;
  renderDetail(item);
  if (R.follow) item.el.scrollIntoView({block: 'nearest'});
}

function renderDetail(item) {
  const d = item.data, el = $('detail');
  if (item.kind === 'call') {
    const c = d;
    const by = c.start.by === 'stand-in'
      ? 'Run by the stand-in itself after the answer, not chosen by the model: what blocks ordering right now?'
      : `Chosen by Gemini in turn ${esc(c.turn)} of the recorded run.`;
    const rebuilt = c.start.reconstructed ? Object.entries(c.start.reconstructed).map(([k, why]) => `<div class="mark warn small"><b>Input "${esc(k)}" was rebuilt.</b> ${esc(why)}</div>`).join('') : '';
    el.innerHTML = `<h2>Step ${esc(c.step)}: <span class="mono">${esc(c.tool)}</span></h2><p class="sub">${by}</p>${rebuilt}
      <div class="sect"><h3>What the agent sent</h3>${argsTable(c.start.raw_args, c.start.args)}</div>
      <div class="sect"><h3>What Equiva returned</h3>${c.end ? (c.end.is_error ? '<div class="mark warn">The MCP call itself reported an error.</div>' : '') + responseView(c.end.response, c.end.ms) : '<div class="muted">Running…</div>'}</div>
      ${c.saw ? `<div class="sect"><h3>What Gemini saw back</h3><p class="small muted">The model gets this short summary, not the full response above. Any number it quotes must match a value a tool returned.</p><pre>${esc(JSON.stringify(c.saw, null, 2))}</pre></div>` : ''}`;
  } else if (item.kind === 'mailbox') {
    el.innerHTML = `<h2>Simulated supplier reply</h2><p class="sub">Delivered by the stand-in's demo mailbox after the clarification request in the step before.</p>
      <div class="mark info">${esc(d.text)}</div>
      <p>The reply is demo e-mail from the synthetic supplier scenario. Equiva treats it as untrusted until the new revision is verified, so the agent has to run the checks again on <span class="mono">cfg_C_rev2</span> before it can rank C.</p>`;
  } else if (item.kind === 'sendback') {
    el.innerHTML = `<h2>The stand-in sent the answer back</h2><p class="sub">This check is code, not a model. It compares the answer with the tool outputs above.</p>
      <div class="mark warn">${esc(d.text)}</div>
      <p class="small muted">The live run on ${esc(R.recordedOn)} was checked by an earlier version of this rule, which did not catch the model's own arithmetic, so the recording has no reply to this message. The replay submits the same recorded answer again. Since then, numbers in an answer must match a value a tool returned, not a sum the model worked out.</p>`;
  } else if (item.kind === 'answer') {
    el.innerHTML = `<h2>Gemini's answer</h2><p class="sub">Written by the model in the live run on ${esc(R.recordedOn)}, shown word for word.${d.repeat ? ' Submitted again because the recording has no reply to the send-back.' : ''}</p>
      ${R.flagged.length ? `<div class="mark warn small">Highlighted: numbers the stand-in's check could not find in any tool output (${R.flagged.map(esc).join(', ')}). They come from the model's own arithmetic.</div>` : ''}
      <div class="answer">${mdLite(R.answer || d.text, R.flagged)}</div>`;
  } else if (item.kind === 'done') {
    el.innerHTML = `<h2>The stand-in's own check</h2><p class="sub">Computed now from the tool outputs above, not from the model's words.</p>${checksList(d.footer)}`;
  }
}

function checksList(footer) {
  const lines = (footer || '').split('\n').filter(l => l.trim() && !/^-{5,}$/.test(l.trim()) && !/^Checked by the stand-in/.test(l.trim()));
  return `<ul class="checks">${lines.map(l => {
    const sub = /^\s+\*/.test(l);
    const t = l.replace(/^\s*[-*]\s*/, '');
    const bad = /NOT matched|did not complete|blocking condition/.test(t);
    return `<li class="${sub ? 'sub' : ''}">${bad && !sub ? `<span class="pill UNKNOWN">Check</span> ` : ''}${esc(t)}</li>`;
  }).join('')}</ul>`;
}

const status = html => { $('runStatus').innerHTML = html; };

function apply(ev) {
  switch (ev.type) {
    case 'start':
      $('prompt').textContent = ev.prompt;
      status('Starting the Equiva MCP server…');
      break;
    case 'connected':
      status(`Connected over MCP (stdio): <b>${esc(ev.tools)} tools</b> discovered.`);
      break;
    case 'model_turn':
      R.turn = ev.turn;
      addItem('turn', `<b>Gemini, turn ${esc(ev.turn)}</b>: chose ${ev.calls.length} tool call${ev.calls.length > 1 ? 's' : ''}. Recorded model time ${esc((ev.model_ms / 1000).toFixed(1))} s${ev.note ? ` (${esc(ev.note)})` : ''}.`);
      break;
    case 'call_start': {
      const c = {step: ev.step, tool: ev.tool, turn: R.turn, start: ev, end: null, saw: null};
      if (ev.by === 'stand-in') addItem('turn', '<b>The stand-in</b>: its own release check on the top-ranked option.');
      c.item = addItem('call', `<span class="t-n">${esc(ev.step)}</span><span class="t-tool">${esc(ev.tool)}</span><span class="t-line"></span><span class="t-meta">${ev.reconstructed ? '<span class="tag rebuilt">input rebuilt</span>' : ''}</span>`, c, 'call running');
      R.calls[ev.step] = c;
      break;
    }
    case 'call_end': {
      const c = R.calls[ev.step];
      if (!c) break;
      c.end = ev;
      c.item.el.classList.remove('running');
      c.item.el.querySelector('.t-line').textContent = firstFinding(ev.response) || '(no findings)';
      c.item.el.querySelector('.t-meta').insertAdjacentHTML('afterbegin', statusPill(ev.response && ev.response.status));
      if (R.follow) select(c.item); else if (R.sel === c.item) renderDetail(c.item);
      break;
    }
    case 'model_saw':
      (ev.steps || []).forEach((s, i) => { if (R.calls[s]) R.calls[s].saw = ev.items[i] && ev.items[i].brief; });
      if (R.sel && R.sel.kind === 'call' && ev.steps.includes(R.sel.data.step)) renderDetail(R.sel);
      break;
    case 'mailbox': {
      const it = addItem('mailbox', '<span class="t-n">✓</span><span class="t-tool">Simulated supplier reply</span><span class="t-line"></span>', ev, 'ev');
      it.el.querySelector('.t-line').textContent = 'Configuration revision 2 of cfg_C, with the missing data.';
      if (R.follow) select(it);
      break;
    }
    case 'sendback': {
      const it = addItem('sendback', '<span class="t-n">!</span><span class="t-tool">Answer sent back by the stand-in</span><span class="t-line">Numbers or steps the tools do not support.</span>', ev, 'warn');
      if (R.follow) select(it);
      break;
    }
    case 'model_answer': {
      R.answer = ev.text; R.answers += 1;
      addItem('turn', `<b>Gemini, turn ${esc(ev.turn)}</b>: final answer${ev.repeat ? ' (the same recorded answer, resubmitted)' : ''}.`);
      const it = addItem('answer', `<span class="t-n">A</span><span class="t-tool">Gemini's answer</span><span class="t-line">${ev.repeat ? 'Resubmitted unchanged: the recording has no reply to the send-back.' : 'Recommends cfg_C with the discharge spool and lists what must happen before ordering.'}</span>`, ev, 'final');
      if (R.follow) select(it);
      break;
    }
    case 'done': {
      R.footer = ev.footer;
      const m = (ev.footer || '').match(/NOT matched by any tool output: (.*)/);
      R.flagged = m ? m[1].split(/,\s*/).map(s => s.trim()).filter(Boolean) : [];
      addItem('turn', '<b>Result</b>');
      const it = addItem('done', `<span class="t-n">✓</span><span class="t-tool">The stand-in's own check</span><span class="t-line">Verdicts, supplier loop, number check, release blockers. Nothing was approved, sent or ordered.</span>`, ev, 'final');
      if (R.follow) select(it);
      status(`Finished: <b>${esc(ev.calls)} MCP tool calls</b>, all executed just now. Select any step to inspect it.`);
      break;
    }
    case 'error':
      status(`<span class="pill FAIL">Error</span> ${esc(ev.message)}`);
      break;
    case 'end':
      R.running = false;
      $('btnRun').disabled = false; $('btnRun').textContent = 'Run again';
      $('btnPause').disabled = true; $('btnStep').disabled = true;
      break;
  }
}

const WEIGHT = {call_start: 1, model_turn: .6, mailbox: 1.2, sendback: 1.4, model_answer: 1.4, done: 1};
function pump() {
  clearTimeout(R.timer);
  if (R.paused || !R.queue.length) return;
  const ev = R.queue.shift();
  apply(ev);
  const pace = +$('pace').value;
  const wait = pace * (WEIGHT[(R.queue[0] || {}).type] || 0);
  R.timer = wait ? setTimeout(pump, wait) : (R.queue.length ? setTimeout(pump, 0) : null);
}

async function run() {
  Object.assign(R, {queue: [], paused: false, running: true, follow: true, items: [], calls: {}, turn: 0, answer: null,
                    footer: null, flagged: [], answers: 0, sel: null});
  $('timeline').innerHTML = '';
  $('detail').innerHTML = '<div class="empty">Waiting for the first step…</div>';
  $('btnRun').disabled = true; $('btnPause').disabled = false; $('btnPause').textContent = 'Pause'; $('btnStep').disabled = false;
  status('Starting…');
  try {
    const res = await fetch('/api/console/run2/stream');
    if (!res.ok) { const b = await res.json().catch(() => ({})); throw new Error(b.detail || `HTTP ${res.status}`); }
    const reader = res.body.getReader(), dec = new TextDecoder();
    let buf = '';
    for (;;) {
      const {value, done} = await reader.read();
      if (done) break;
      buf += dec.decode(value, {stream: true});
      let i;
      while ((i = buf.indexOf('\n\n')) >= 0) {
        const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
        const line = chunk.split('\n').find(l => l.startsWith('data: '));
        if (line) { R.queue.push(JSON.parse(line.slice(6))); if (!R.timer && !R.paused) pump(); }
      }
    }
  } catch (e) {
    R.queue.push({type: 'error', message: e.message}, {type: 'end'});
    if (!R.timer && !R.paused) pump();
  }
}

$('btnRun').onclick = run;
$('btnPause').onclick = () => {
  R.paused = !R.paused;
  $('btnPause').textContent = R.paused ? 'Resume' : 'Pause';
  if (!R.paused) { R.timer = null; pump(); } else clearTimeout(R.timer), R.timer = null;
};
$('btnStep').onclick = () => {
  R.paused = true; $('btnPause').textContent = 'Resume'; clearTimeout(R.timer); R.timer = null;
  // reveal through the next event that adds a visible step
  while (R.queue.length) { const ev = R.queue.shift(); apply(ev); if (WEIGHT[ev.type] && ev.type !== 'model_turn') break; }
  while (R.queue.length && R.queue[0].type === 'call_end') apply(R.queue.shift());
};

// ------------------------------------------------------------------ playground
const P = {tools: [], refs: null, cur: null};

async function loadTools() {
  if (P.tools.length) return;
  $('toolCount').textContent = 'Starting the Equiva MCP server…';
  try {
    P.tools = await getJSON('/api/console/tools');
    $('toolCount').textContent = `${P.tools.length} tools, listed by the MCP server (list_tools).`;
    drawTools();
  } catch (e) { $('toolCount').textContent = 'Could not list tools: ' + e.message; }
}

function drawTools() {
  const q = $('toolSearch').value.trim().toLowerCase();
  const list = P.tools.filter(t => !q || t.name.includes(q) || t.description.toLowerCase().includes(q));
  $('toolList').innerHTML = list.map(t => `<li><button data-tool="${esc(t.name)}" class="${P.cur && P.cur.name === t.name ? 'on' : ''}"><span class="nm">${esc(t.name)}</span><span class="ds">${esc(t.description.split('\n')[0])}</span></button></li>`).join('') || '<li class="small muted" style="padding:10px 12px">No tool matches.</li>';
}

async function pickTool(name) {
  P.cur = P.tools.find(t => t.name === name);
  drawTools();
  $('toolHead').innerHTML = `<h2>${esc(P.cur.name)}</h2>${P.cur.uses_case_db ? '<span class="tag">needs a procurement case</span>' : ''}<div class="desc">${esc(P.cur.description)}</div>`;
  $('toolForm').hidden = false; $('playOut').innerHTML = ''; $('callStatus').textContent = '';
  if (!P.refs) {
    P.refs = await getJSON('/api/console/refs').catch(() => []);
    $('refs').innerHTML = P.refs.map(r => `<button data-ref="${esc(r.name)}" title="${esc(r.about)}">${esc(r.name)}</button>`).join(' ');
  }
  await loadExample();
}

async function loadExample() {
  try {
    const ex = await getJSON('/api/console/examples/' + encodeURIComponent(P.cur.name));
    $('args').value = JSON.stringify(ex.args, null, 2);
    $('callStatus').textContent = ex.source === 'schema' ? 'Input skeleton from the tool schema: fill in the values.' : 'Example input for the demo case.';
  } catch (e) { $('args').value = '{}'; $('callStatus').textContent = e.message; }
}

async function callTool() {
  let args;
  try { args = JSON.parse($('args').value || '{}'); } catch (e) { $('callStatus').textContent = 'The input is not valid JSON: ' + e.message; return; }
  $('btnCall').disabled = true; $('callStatus').textContent = 'Calling over MCP…';
  try {
    const r = await getJSON('/api/console/call', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({tool: P.cur.name, args})});
    $('callStatus').textContent = `Done in ${Math.round(r.ms)} ms. The result is saved as $ref:${r.tool}_result for later calls.`;
    $('playOut').innerHTML = `<div class="sect"><h3>What Equiva received</h3>${argsTable(r.raw_args, r.args)}</div><div class="sect"><h3>What Equiva returned</h3>${r.is_error ? '<div class="mark warn">The MCP call itself reported an error.</div>' : ''}${responseView(r.response, r.ms)}</div>`;
    P.refs = null;
  } catch (e) {
    $('callStatus').textContent = 'Call failed: ' + e.message;
  } finally { $('btnCall').disabled = false; }
}

$('toolSearch').oninput = drawTools;
$('toolList').onclick = e => { const b = e.target.closest('button[data-tool]'); if (b) pickTool(b.dataset.tool); };
$('refs').onclick = e => {
  const b = e.target.closest('button[data-ref]'); if (!b) return;
  const ta = $('args'), ins = `"$ref:${b.dataset.ref}"`;
  ta.setRangeText(ins, ta.selectionStart, ta.selectionEnd, 'end'); ta.focus();
};
$('btnCall').onclick = callTool;
$('btnExample').onclick = loadExample;

// ------------------------------------------------------------------ tabs
document.querySelectorAll('#ctabs button').forEach(b => b.onclick = () => {
  document.querySelectorAll('#ctabs button').forEach(x => x.classList.toggle('on', x === b));
  $('tab-run').hidden = b.dataset.tab !== 'run';
  $('tab-play').hidden = b.dataset.tab !== 'play';
  if (b.dataset.tab === 'play') loadTools();
});
}
