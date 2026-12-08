/* Equiva views: Engineer, Manager, Procurement + shared tabs. Every button calls the backend. */
const VIEWS = {};
const cands = () => (S.data && S.data.candidates) || [];
const candById = id => cands().find(c => c.id === id);
const eng = c => c && c.engineering;
const checksOf = c => (eng(c) && eng(c).checks) || [];
const opsOf = c => (eng(c) && eng(c).operating_points) || [];
const cleanCls = s => s ? String(s).replace('Classification.', '') : s;
const cleanSt = s => s ? String(s).replace('CheckStatus.', '') : s;
const cref = k => k.requirement_key + (k.scenario ? '@' + k.scenario : '');   // governance check reference

const PLAIN_CLASS = {
  DIRECT_EQUIVALENT: 'Works in the real system in every scenario checked',
  CONDITIONAL_EQUIVALENT: 'Can work — only with the listed modification, evidence and approvals',
  INCOMPATIBLE: 'Will not work in the real system',
  INSUFFICIENT_EVIDENCE: 'Cannot be judged yet — critical data missing',
};

/* A collapsible section that remembers whether the reader opened it. */
function sect(key, title, note, body, open) {
  const o = (S.ui.open || {})[key], isOpen = o === undefined ? open : o;
  return `<details class="sect card" ${isOpen ? 'open' : ''} ontoggle="(S.ui.open=S.ui.open||{})[${jsArg(key)}]=this.open"><summary><span class="s-t">${title}</span>${note ? `<span class="s-n">${note}</span>` : ''}</summary><div class="s-b">${body}</div></details>`;
}
/* The stage line moved into the guide above the tabs (app.js renderGuide); views keep calling this. */
function stepsBar() { return ''; }
function stepsBarOld() {
  const c = S.data, st = c.state;
  const has = {
    req: c.requirements.length > 0, disc: cands().length > 0, rfq: cands().some(x => x.quote),
    eng: cands().some(x => x.engineering), mod: cands().some(x => x.modification),
    tech: c.approvals.some(a => a.kind === 'TECHNICAL' && a.decision === 'APPROVED'),
    com: c.approvals.some(a => a.kind === 'COMMERCIAL' && a.decision === 'APPROVED'),
    po: c.purchase_orders.length > 0, rel: c.purchase_orders.some(p => p.status === 'RELEASED_SIMULATED'),
  };
  const steps = [['Case', true], ['Requirements', has.req], ['Discovery', has.disc], ['Quotes', has.rfq], ['Engineering', has.eng],
    ['Modification', has.mod], ['Technical approval', has.tech], ['Commercial approval', has.com], ['PO draft', has.po], ['Released (sim.)', has.rel]];
  return `<div class="steps">${steps.map(([l, d]) => `<span class="${d ? 'done' : ''}">${d ? '✓ ' : ''}${l}</span>`).join('')}</div>`;
}
const INSIGHT = `<div class="insight"><b>Matching specifications ≠ engineering compatibility.</b> Every candidate below meets the 100 m³/h at 35 m duty on paper; Equiva checks each one against the real system in every operating scenario. <b>Earlier delivery ≠ earlier commissioning.</b></div>`;

/* =========================================================== ENGINEER: requirements */
VIEWS.requirements = async el => {
  const c = S.data;
  const specs = (S.docs || []).filter(d => d.kind === 'spec');
  const plates = (S.docs || []).filter(d => d.kind === 'nameplate');
  const reqRows = c.requirements.map(r => {
    const flag = r.ambiguity || r.conflict;
    return `<tr><td>${esc(r.label)}<div class="small muted mono">${esc(r.key)}</div></td>
      <td class="num">${esc(r.value ?? '—')} ${esc(r.unit || '')}${r.original_text ? `<div class="small muted">as written: ${esc(r.original_text)}</div>` : ''}</td>
      <td>${r.mandatory ? 'Mandatory' : '<span class="muted">Preferred</span>'}</td>
      <td>${evLinks(r.evidence)}</td>
      <td>${flag ? `<div class="callout warn small">${esc(r.ambiguity || '')} ${esc(r.conflict || '')}</div>
          <div class="actions"><input type="text" id="cv_${esc(r.key)}" aria-label="confirmed value" placeholder="confirmed value" style="width:110px" value="${esc(r.value ?? '')}">
          <input type="text" id="cu_${esc(r.key)}" aria-label="unit" placeholder="unit" style="width:60px" value="${esc(r.unit || '')}">
          <input type="text" id="cn_${esc(r.key)}" aria-label="basis / note" placeholder="basis / note" style="width:160px">
          <button class="btn small" onclick="confirmReq(${jsArg(r.key)}, this)">Confirm</button></div>` : pill('PASS', 'clear')}</td></tr>`;
  }).join('');
  const oe = c.original_equipment;
  el.innerHTML = stepsBar() + `
  <div class="card"><h3>Specifications & documents</h3>
    <div class="actions">
      ${specs.map(d => `<button class="btn ${c.requirements.length ? '' : 'primary'}" data-guide="extract" onclick="act(this, () => api('/api/cases/${c.id}/extract', {method:'POST', body:{document_id:'${d.id}'}}), r => 'Extracted ' + r.requirements.length + ' requirements (' + r.mode + ')')">Extract requirements from ${esc(d.title)}</button>`).join('')}
      ${plates.map(d => `<button class="btn" onclick="act(this, () => api('/api/cases/${c.id}/nameplate', {method:'POST', body:{document_id:'${d.id}'}}), 'Nameplate read')">Read nameplate photo</button>`).join('')}
    </div>
    <details class="small" style="margin-bottom:10px"><summary>Upload another document</summary>
      <form id="upf" class="actions" style="margin:8px 0 0" onsubmit="return false"><input type="file" id="upfile" accept=".pdf,.png,.jpg,.jpeg">
        <select id="upkind"><option value="spec">Specification</option><option value="datasheet">Datasheet</option><option value="drawing">Drawing</option><option value="schedule">Schedule</option><option value="nameplate">Nameplate photo</option><option value="delivery_nameplate">Delivered-unit nameplate</option></select>
        <button class="btn" onclick="uploadDoc(this)">Upload</button></form></details>
    <div class="small muted">Extraction cites page and verbatim excerpt for every value (✓ = excerpt found in the PDF text). Ambiguous units and conflicting revisions are flagged and never resolved silently.</div>
  </div>
  <div class="card"><h3>Extracted requirements <small>revision ${c.requirements_revision}</small>${filterInput('req', 'Filter requirements')}</h3>
    ${c.requirements.length ? `<table><tr><th>Requirement</th><th>Value</th><th>Type</th><th>Source</th><th>Status</th></tr>${reqRows}</table>` : '<div class="empty">Not extracted yet.</div>'}
  </div>
  <div class="row">
    <div class="card"><h3>Operating scenarios</h3>
      ${c.scenarios.length ? `<table><tr><th>Scenario</th><th>System curve</th><th>Allowed flow</th><th>Source</th></tr>${c.scenarios.map(s =>
        `<tr><td>${esc(s.name)}</td><td class="num">H = ${s.h_static_m} + ${s.k_system}·Q²</td><td class="num">${s.q_min}–${s.q_max} m³/h</td><td>${evLinks(s.evidence)}</td></tr>`).join('')}</table>` : '<div class="empty">—</div>'}
      <div class="small muted" style="margin-top:6px">Closed, filled loop: net static head 0 m. K applies to Q in m³/h, H in m.</div>
    </div>
    <div class="card"><h3>Original equipment <small>nameplate (vision model)</small></h3>
      ${oe ? `<table><tr><th>Field</th><th>Read</th><th>Confidence</th><th></th></tr>${Object.entries(oe.fields).map(([k, v]) => {
        const conf = oe.field_confidence[k]; const rev = oe.needs_review.includes(k);
        return `<tr><td>${esc(k)}</td><td class="num">${v === null ? '<span class="muted">not legible</span>' : esc(v)}</td><td>${rev ? pill('UNKNOWN', num(conf, 2)) : pill('PASS', num(conf, 2))}</td>
        <td>${rev ? `<input type="text" id="np_${k}" style="width:90px" aria-label="confirm" placeholder="confirm"> <button class="btn small" onclick="confirmPlate('${k}', this)">Confirm</button>` : ''}</td></tr>`;
      }).join('')}</table>${oe.fields.tag && oe.fields.tag !== c.equipment_tag ? `<div class="small muted">Plate photographed on sister unit ${esc(oe.fields.tag)}.</div>` : ''}` : '<div class="empty">No nameplate read yet.</div>'}
    </div>
  </div>`;
};
async function confirmReq(key, btn) {
  const raw = $('cv_' + key).value, n = Number(raw);
  await act(btn, () => api(`/api/cases/${S.caseId}/requirements/${encodeURIComponent(key)}/confirm`, {method:'POST', body:{value: raw !== '' && !isNaN(n) ? n : raw, unit: $('cu_' + key).value || null, note: $('cn_' + key).value || 'confirmed by engineer'}}), 'Requirement confirmed and recorded in the audit trail');
}
async function confirmPlate(field, btn) {
  await act(btn, () => api(`/api/cases/${S.caseId}/nameplate/confirm`, {method:'POST', body:{field, value: $('np_' + field).value}}), 'Field confirmed (HUMAN_VERIFIED)');
}
async function uploadDoc(btn) {
  const f = $('upfile').files[0]; if (!f) return toast('Choose a file first', null, true);
  const fd = new FormData(); fd.append('file', f); fd.append('kind', $('upkind').value);
  await act(btn, () => api(`/api/cases/${S.caseId}/documents`, {method:'POST', body: fd}), 'Uploaded');
}

/* =========================================================== ENGINEER: candidates */
function opCell(c, name) {
  const op = opsOf(c).find(o => o.scenario === name);
  if (!op) return '<span class="muted">—</span>';
  return `<span class="pill ${cleanSt(op.status)}">${op.q_m3h === null ? 'no OP' : num(op.q_m3h, 2)}</span>`;
}
VIEWS.candidates = async el => {
  const c = S.data;
  const scen = c.scenarios.map(s => s.name);
  el.innerHTML = stepsBar() + INSIGHT + `
  <div class="card"><h3>Candidate configurations ${filterInput('cand', 'Filter candidates')}</h3>
    <div class="actions">
      <button class="btn ${cands().length ? '' : 'primary'}" data-guide="discover" onclick="act(this, () => api('/api/cases/${c.id}/discover', {method:'POST'}), r => r.candidates.length + ' configurations screened')">1 · Discover candidates</button>
      <button class="btn" data-guide="submittals" onclick="act(this, () => api('/api/cases/${c.id}/submittals', {method:'POST'}), 'Submittals reviewed')">2 · Review submittals</button>
      <button class="btn" data-guide="verify" onclick="act(this, () => api('/api/cases/${c.id}/verify', {method:'POST'}), 'All candidates verified')">3 · Verify engineering</button>
      <span class="small muted">Catalogue and suppliers are <span class="tag syn">synthetic</span></span>
    </div>
    ${cands().length ? `<table><tr><th>Candidate</th><th>Configuration</th><th>Discovery screen</th><th>Submittal</th>${scen.map(s => `<th>${esc(s)}<br><span class="muted">${(c.scenarios.find(x => x.name === s) || {}).q_min}–${(c.scenarios.find(x => x.name === s) || {}).q_max}</span></th>`).join('')}<th>Classification</th><th>Quote</th></tr>
    ${cands().map(x => `<tr class="${x.id === S.ui.cand ? 'sel' : ''}"><td><a onclick="S.ui.cand='${x.id}';S.tab.ENGINEER='analysis';renderTabs()" title="Open the engineering analysis"><b>${esc(x.label)}</b> ›</a></td>
      <td title="${esc(x.configuration.configuration_code)}">${esc(x.configuration.manufacturer)}<br>${esc(x.configuration.model)}<div class="small muted">revision ${x.configuration_revision}</div></td>
      <td class="small">${(() => { const ok = (x.discovery && x.discovery.match_reasons) || [], bad = (x.discovery && x.discovery.shortfalls) || [];
        return (bad.length ? bad.map(r => `<div class="t-fail">✗ ${esc(r)}</div>`).join('') : `<div class="t-pass">${ok.length} criteria met</div>`)
          + (ok.length ? `<details><summary>${bad.length ? ok.length + ' met' : 'Show'}</summary>${ok.map(r => '✓ ' + esc(r)).join('<br>')}</details>` : ''); })()}</td>
      <td>${x.submittal ? Object.entries(x.submittal.summary).map(([k, v]) => v ? pill(k, `${v} ${k.toLowerCase()}`) : '').join(' ') + (x.submittal.undeclared_deviations.length ? `<div class="small t-fail">${x.submittal.undeclared_deviations.length} undeclared deviation(s)</div>` : '') : '<span class="muted">—</span>'}</td>
      ${scen.map(s => `<td>${opCell(x, s)}</td>`).join('')}
      <td>${pill(cleanCls(x.classification))}${x.modification ? '<div class="small muted">with ' + esc(x.modification.type_id) + '</div>' : ''}${!x.engineering_valid && x.invalidated.length ? '<div class="small t-unk">results invalidated</div>' : ''}</td>
      <td class="small">${x.quote ? `${inr(x.quote.unit_price_inr)}<br>${x.quote.lead_time_days_min}–${x.quote.lead_time_days_max} d<br><span class="muted">${esc(x.quote.availability)}</span>` : '<span class="muted">—</span>'}</td></tr>`).join('')}</table>` : '<div class="empty">Run discovery after extracting requirements.</div>'}
  </div>`;
  if (cands().some(x => x.engineering)) await stressCard(el);
};

/* Stress test (what-if slider). Every flow comes from GET /stress-test, which re-solves each pump with the same solver
   as verification; this only picks the precomputed value for the slider position. It never changes a verdict. */
const STRESS_COLORS = ['#0F5C63', '#bf2b1d', '#9a5b00', '#1f4fb0', '#5b6b7a', '#7a3fa0'];
async function stressCard(el) {
  let x;
  try { x = await api(`/api/cases/${S.caseId}/stress-test`); } catch (e) { return; }
  if (!x || !x.available || !x.pumps.some(p => p.flows)) return;
  const sc = x.scenario, pumps = x.pumps.filter(p => p.flows), i0 = x.factors.indexOf(1);
  const short = p => esc(p.label.split(' ')[0]);
  const box = document.createElement('div');
  box.className = 'card'; box.id = 'stressCard';
  box.innerHTML = `<h3>Stress test: what if the system gets dirtier?</h3>
    <div class="small">The spec's worst day is <b>${esc(sc.name.toLowerCase())}</b> (fouled strainers), where every pump must still deliver
      <b>${sc.q_min}–${sc.q_max} m³/h</b>. Drag the slider to make the system more (or less) resistive than that and watch each pump's flow.</div>
    <div style="margin:14px 0 4px;font-size:15px">System resistance: <b id="stressVal">100 %</b> <span class="muted">of the spec's worst day</span></div>
    <input type="range" id="stressRange" min="0" max="${x.factors.length - 1}" value="${i0}" step="1" style="width:100%" aria-label="System resistance">
    <div class="small muted" style="display:flex;justify-content:space-between"><span>cleaner (80 %)</span><span>spec's worst day (100 %)</span><span>much dirtier (160 %)</span></div>
    <div id="stressChart" style="height:330px;margin-top:8px"></div>
    <table id="stressRows" style="margin-top:6px"></table>
    <div class="small muted" style="margin-top:6px">${esc(x.label)}</div>`;
  el.appendChild(box);
  const xs = x.factors.map(f => Math.round(f * 100));
  const ys = pumps.flatMap(p => p.flows.filter(v => v != null));
  const yr = [Math.min(sc.q_min, ...ys) - 3, Math.max(sc.q_max, ...ys) + 3];
  const vline = i => ({type: 'line', x0: xs[i], x1: xs[i], y0: yr[0], y1: yr[1], line: {color: '#101418', width: 2, dash: 'dot'}});
  const band = {type: 'rect', x0: xs[0], x1: xs[xs.length - 1], y0: sc.q_min, y1: sc.q_max, fillcolor: 'rgba(18,119,61,.08)', line: {width: 0}, layer: 'below'};
  const minLine = {type: 'line', x0: xs[0], x1: xs[xs.length - 1], y0: sc.q_min, y1: sc.q_min, line: {color: '#bf2b1d', width: 1.5, dash: 'dash'}};
  const ref = {type: 'line', x0: 100, x1: 100, y0: yr[0], y1: yr[1], line: {color: '#b8c0c8', width: 1.5}};
  const shapesAt = i => [band, minLine, ref, vline(i)];
  if (window.Plotly) {
    const traces = pumps.map((p, k) => ({x: xs, y: p.flows, mode: 'lines', name: short(p), line: {color: STRESS_COLORS[k % 6], width: 2.5}}));
    traces.push({x: pumps.map(() => xs[i0]), y: pumps.map(p => p.flows[i0]), mode: 'markers', showlegend: false, hoverinfo: 'skip',
                 marker: {size: 11, color: pumps.map((p, k) => STRESS_COLORS[k % 6]), line: {color: '#fff', width: 2}}});
    Plotly.newPlot('stressChart', traces, {margin: {l: 56, r: 20, t: 10, b: 48}, paper_bgcolor: '#fff', plot_bgcolor: '#fff',
      xaxis: {title: "System resistance (% of the spec's worst day)", ticksuffix: ' %', gridcolor: '#eef0f2'},
      yaxis: {title: 'Flow (m³/h)', range: yr, gridcolor: '#eef0f2'}, legend: {orientation: 'h', y: 1.08},
      shapes: shapesAt(i0),
      annotations: [{x: xs[xs.length - 1], y: sc.q_min, xanchor: 'right', yanchor: 'top', text: `minimum ${sc.q_min} m³/h`, showarrow: false, font: {color: '#bf2b1d', size: 12}},
        {x: 100, y: yr[1], xanchor: 'left', yanchor: 'top', text: " spec's worst day", showarrow: false, font: {color: '#66717d', size: 12}}]},
      {displayModeBar: false, responsive: true});
  } else { $('stressChart').innerHTML = '<div class="empty">Chart library not loaded (offline?). The table below still updates.</div>'; }
  const marginText = p => {
    if (p.margin_pct == null) return p.flows.every(v => v != null && v >= sc.q_min) ? 'stays above the minimum across the whole range' : '';
    if (p.margin_pct < 0) return `<span class="t-fail">already fails on the spec's worst day</span> (it needs ${Math.abs(p.margin_pct).toFixed(1)} % less resistance)`;
    return `keeps working up to <b>+${p.margin_pct.toFixed(1)} %</b> more resistance`;
  };
  const draw = i => {
    $('stressVal').textContent = xs[i] + ' %';
    $('stressRows').innerHTML = '<tr><th>Pump</th><th>Flow here</th><th></th><th>Margin on the spec\'s worst day</th></tr>' + pumps.map((p, k) => {
      const q = p.flows[i];
      const st = q == null ? '<span class="t-unk">no operating point inside the published curve</span>'
        : q < sc.q_min ? '<span class="t-fail">✗ too little flow</span>' : q > sc.q_max ? '<span class="t-unk">✗ too much flow</span>' : '<span class="t-pass">✓ in range</span>';
      const other = p.classification === 'INCOMPATIBLE' && p.flow_at_worst_day != null && p.flow_at_worst_day >= sc.q_min
        ? '<div class="small muted">Does not work anyway: it fails other checks (see Engineering analysis).</div>' : '';
      return `<tr><td><b style="color:${STRESS_COLORS[k % 6]}">${short(p)}</b>${p.modification ? `<div class="small muted">with ${esc(p.modification.replaceAll('_', ' '))}</div>` : ''}</td>
        <td class="num">${q == null ? '—' : num(q, 2) + ' m³/h'}</td><td>${st}</td><td>${marginText(p)}${other}</td></tr>`;
    }).join('');
    if (window.Plotly && $('stressChart').data) {
      Plotly.restyle('stressChart', {x: [pumps.map(() => xs[i])], y: [pumps.map(p => p.flows[i])]}, [pumps.length]);
      Plotly.relayout('stressChart', {shapes: shapesAt(i)});
    }
  };
  $('stressRange').addEventListener('input', e => draw(Number(e.target.value)));
  draw(i0);
}

/* =========================================================== ENGINEER: analysis */
VIEWS.analysis = async el => {
  const list = cands().filter(c => c.engineering || c.submittal);
  if (!list.length) { el.innerHTML = stepsBar() + '<div class="empty">Verify candidates first (Candidates tab).</div>'; return; }
  if (!S.ui.cand || !candById(S.ui.cand)) S.ui.cand = (list.find(c => c.label === 'C') || list[0]).id;
  const c = candById(S.ui.cand);
  const checks = checksOf(c);
  const isOpen = k => ['FAIL', 'UNKNOWN'].includes(cleanSt(k.status));
  const nOpen = checks.filter(isOpen).length;
  const filt = S.ui.filter || (nOpen ? 'OPEN' : 'ALL');
  const shown = checks.filter(k => filt === 'ALL' || (filt === 'OPEN' ? isOpen(k) : cleanSt(k.status) === filt));
  const nSt = st => checks.filter(k => cleanSt(k.status) === st).length;
  const clearances = S.data.approvals.filter(a => a.kind === 'ENGINEERING_CLEARANCE' && a.decision === 'APPROVED' && a.candidate_id === c.id);
  const cleared = new Set(clearances.map(a => a.check_id));
  el.innerHTML = stepsBar() + `
  <div class="actions"><span class="small muted">Candidate:</span>${list.map(x => `<button class="btn ${x.id === c.id ? 'primary' : ''}" onclick="S.ui.cand='${x.id}';renderTabs()">${esc(x.label)} ${pill(cleanCls(x.classification))}</button>`).join('')}</div>
  <div class="card"><h3>${esc(c.label)} — ${esc(c.configuration.manufacturer)} ${esc(c.configuration.model)} <small class="mono">${esc(c.configuration.configuration_code)} · config rev ${c.configuration_revision}</small></h3>
    <div class="callout ${({DIRECT_EQUIVALENT:'good', INCOMPATIBLE:'bad'})[cleanCls(c.classification)] || 'warn'}"><b>${esc(cleanCls(c.classification) || 'Not verified')}</b> — ${esc(PLAIN_CLASS[cleanCls(c.classification)] || '')}${c.modification ? ` (evaluated with ${esc(c.modification.type_id)}, ΔK = ${c.modification.delta_k})` : ''}</div>
    ${c.invalidated.length ? `<details class="small"><summary>${c.invalidated.length} earlier result(s) invalidated</summary>${c.invalidated.map(i => `<div>${esc(i.reason)}</div>`).join('')}</details>` : ''}
    <div id="chart" style="height:430px"></div>
    <div class="small muted">Operating point = intersection of the pump curve (verified range only, never extrapolated) with each scenario's system curve, solved with a bracketed root finder. Shaded band = allowed flow range of the selected scenario.</div>
    <div class="actions" style="margin-top:6px">Highlight scenario: ${S.data.scenarios.map(s => `<button class="btn small ${S.ui.scn === s.name ? 'primary' : ''}" onclick="S.ui.scn=${jsArg(s.name)};renderTabs()">${esc(s.name)}</button>`).join('')}</div>
    <table><tr><th>Scenario</th><th>Allowed flow</th><th>Operating flow</th><th>Head</th><th>Status</th><th>Note</th></tr>
    ${opsOf(c).map(op => { const sc = S.data.scenarios.find(s => s.name === op.scenario) || {}; return `<tr><td>${esc(op.scenario)}</td><td class="num">${sc.q_min}–${sc.q_max} m³/h</td><td class="num">${num(op.q_m3h)} m³/h</td><td class="num">${num(op.h_m)} m</td><td>${pill(cleanSt(op.status))}</td><td class="small muted">${esc(op.note || '')}</td></tr>`; }).join('')}</table>
  </div>
  ${sect('checks', 'Compliance matrix', `${checks.length} checks · <span class="t-fail">${nSt('FAIL')} fail</span> · <span class="t-unk">${nSt('UNKNOWN')} unknown</span> · <span class="t-pass">${nSt('PASS')} pass</span>`, `
    <div class="actions">${[['OPEN', 'Needs attention', nOpen], ['ALL', 'All', checks.length], ['FAIL', 'Fail', nSt('FAIL')], ['UNKNOWN', 'Unknown', nSt('UNKNOWN')], ['PASS', 'Pass', nSt('PASS')]].map(([f, l, n]) => `<button class="btn small ${filt === f ? 'primary' : ''}" onclick="S.ui.filter='${f}';renderTabs()">${l} (${n})</button>`).join('')}</div>
    <table><tr><th>Check</th><th>Scenario</th><th>Required</th><th>Observed</th><th>Margin</th><th>Status</th><th>Evidence (spec · submittal · calculation)</th><th></th></tr>
    ${shown.map(k => { const st = cleanSt(k.status); const needsClear = st === 'UNKNOWN' && (k.mandatory || k.category === 'unsupported');
      return `<tr><td><b>${esc(k.requirement_key)}</b><div class="small muted">${esc(k.category)}${k.mandatory ? '' : ' · non-mandatory'}</div></td><td>${esc(k.scenario || '')}</td><td class="small">${esc(k.required || '')}</td><td class="small">${esc(k.observed || '')}</td><td class="num">${k.margin === null || k.margin === undefined ? '' : num(k.margin)}</td>
      <td>${pill(st)}${k.resolvable_by_modification ? `<div class="small muted">fixable: ${esc(k.resolvable_by_modification)}</div>` : ''}</td>
      <td class="small">${esc(k.message)}<div>${k.spec_evidence.length ? 'Spec: ' + evLinks(k.spec_evidence) : ''}</div><div>${k.submittal_evidence.length ? 'Submittal: ' + evLinks(k.submittal_evidence) : ''}</div>${k.calc_evidence.length ? `<details><summary>calculation</summary>${k.calc_evidence.map(e => esc(e.excerpt)).join('<br>')}</details>` : ''}</td>
      <td>${needsClear ? (cleared.has(cref(k)) ? pill('APPROVED', 'cleared') : `<button class="btn small" onclick="clearance('${c.id}','${esc(cref(k))}', this)">Record clearance</button>`) : ''}</td></tr>`; }).join('')}</table>
    ${checks.some(k => cleanSt(k.status) === 'UNKNOWN' && !cleared.has(cref(k))) ? `<div class="actions" style="margin-top:8px"><input type="text" id="clrNote" style="flex:1" aria-label="Justification, evidence and authority for the clearance (required)" placeholder="Justification, evidence and authority for the clearance (required)" value="Reviewed by responsible engineer - synthetic demo clearance input">
      <button class="btn" data-guide="clearall" onclick="clearAll('${c.id}', this)">Record clearance for all open UNKNOWN items</button></div>` : ''}
    <div class="small muted" style="margin-top:6px">UNKNOWN is never treated as PASS. Unsupported analyses (nozzle loads, pipe stress, foundations, transients, protection coordination) must be cleared by a responsible engineer before release.</div>
  `, true)}
  ${c.submittal ? sect('submittal', 'Datasheet vs specification', `${c.submittal.undeclared_deviations.length ? `<span class="t-fail">${c.submittal.undeclared_deviations.length} undeclared deviation(s)</span> · ` : ''}${c.submittal.lines.length} items · ${esc(c.submittal.mode)}`, `
    <table><tr><th>Item</th><th>Specification</th><th>Submittal</th><th>Status</th><th>Declared by vendor?</th><th>Spec source</th><th>Submittal source</th></tr>
    ${c.submittal.lines.map(l => `<tr><td>${esc(l.requirement_key)}</td><td class="small">${esc(l.required)}</td><td class="small">${esc(l.observed || '—')}</td><td>${pill(l.compliance)}</td>
      <td>${l.deviation_declared_by_vendor === null || l.deviation_declared_by_vendor === undefined ? '' : (l.deviation_declared_by_vendor ? 'yes' : '<b class="t-fail">NO</b>')}</td><td>${evLinks(l.spec_evidence)}</td><td>${evLinks(l.submittal_evidence)}</td></tr>`).join('')}</table>`, false) : ''}
  ${sect('mod', 'Try a modification', c.modification ? `applied: ${esc(c.modification.type_id)}` : 'simulate a permitted change before applying it', `
      <div class="small muted">Bounded library — only implemented types can be evaluated; others are referred to a specialist.</div>
      <div class="actions" style="margin-top:8px"><select id="modType"><option value="discharge_spool">Revised discharge pipe spool</option><option value="adapter_reducer">Connection adapter / reducer</option><option value="mounting">Revised mounting</option><option value="alt_impeller">Manufacturer alternative impeller</option><option value="alt_motor">Manufacturer compatible motor</option></select>
        ΔK <input type="number" id="modDk" step="0.0001" value="${(S.data.inputs.modification_inputs && S.data.inputs.modification_inputs.discharge_spool || {}).delta_k ?? ''}" style="width:90px"> <span class="small muted">m/(m³/h)²</span>
        <button class="btn" onclick="simMod('${c.id}', this)">Simulate</button>
        <button class="btn primary" data-guide="modapply" onclick="applyMod('${c.id}', this)">Apply to candidate</button></div>
      <div id="modOut">${c.modification ? `<div class="callout">Applied: ${esc(c.modification.type_id)} rev ${c.modification.revision}, ΔK ${c.modification.delta_k}, cost ${inr(c.modification.cost_inr)}. Approvals required: ${(c.modification.required_approvals || []).map(esc).join('; ')}</div>` : ''}</div>
  `, false)}
  ${sect('clar', 'Ask the supplier', 'questions drafted from the open findings', `
      <div class="small muted">Questions are generated from this candidate's FAIL / UNKNOWN / MISSING findings; the reply is re-extracted and the candidate re-verified automatically.</div>
      <div class="actions" style="margin-top:8px"><button class="btn primary" data-guide="clarify" onclick="act(this, () => api('/api/cases/${S.caseId}/candidates/${c.id}/clarification', {method:'POST'}), r => 'Clarification ' + r.rfq_id + ' drafted - approve & send below')">Draft clarification request</button></div>
      <div id="clarList"></div>
  `, false)}
  ${sect('drafts', 'Draft documents', 'deviation notice and substitution request', `<div class="actions" style="margin:0"><a class="btn small" target="_blank" href="/api/cases/${encodeURIComponent(S.caseId)}/deviation-notice.html?candidate_id=${encodeURIComponent(c.id)}">Deviation notice (draft)</a>
      ${c.is_original ? '' : `<a class="btn small" target="_blank" href="/api/cases/${encodeURIComponent(S.caseId)}/substitution-request.html?candidate_id=${encodeURIComponent(c.id)}">Substitution request (draft)</a>`}</div>`, false)}`;
  drawChart(c);
  loadClarifications(c);
};

async function drawChart(c) {
  if (!window.Plotly) { $('chart').innerHTML = '<div class="empty">Plotly not loaded (offline?)</div>'; return; }
  let env;
  try { env = await api(`/api/cases/${S.caseId}/candidates/${c.id}/envelope`); } catch (e) { $('chart').innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  const r = env.envelope.result || {};
  const traces = [], shapes = [], notes = [];
  // Scenarios are ordered (low -> high resistance): one hue, light -> dark (validated ordinal ramp; light end
  // is under 3:1 on white, so every line is also labelled directly). Status colours stay for the points only.
  const colors = {'Low resistance': '#5b9be6', 'Nominal': '#2563c4', 'High resistance': '#123a73'};
  const ink = '#101418', slate = '#66717d', grid = '#eff1f3';
  const STC = {PASS: '#12773d', FAIL: '#bf2b1d'};
  if (env.baseline && env.baseline.result && env.baseline.result.system_curves) {
    for (const [name, sc] of Object.entries(env.baseline.result.system_curves))
      traces.push({x: sc.q, y: sc.h, mode: 'lines', name: 'Before modification', legendgroup: 'before', showlegend: name.startsWith('Nominal'),
        line: {color: colors[name] || slate, dash: 'dot', width: 1}, opacity: .45, hoverinfo: 'skip'});
  }
  if (r.curve_plot) traces.push({x: r.curve_plot.q, y: r.curve_plot.h, mode: 'lines', name: 'Pump curve (verified range)',
    line: {color: ink, width: 2.5}, hovertemplate: 'Pump: %{x:.1f} m³/h, %{y:.1f} m<extra></extra>'});
  for (const [name, sc] of Object.entries(r.system_curves || {})) {
    traces.push({x: sc.q, y: sc.h, mode: 'lines', name: name + (env.with_modification ? ' (with spool)' : ''),
      line: {color: colors[name] || slate, dash: 'dash', width: 2}, hovertemplate: name + ': %{x:.1f} m³/h, %{y:.1f} m<extra></extra>'});
    const i = sc.q.length - 1;
    if (i >= 0) notes.push({x: sc.q[i], y: sc.h[i], xanchor: 'left', yanchor: 'middle', xshift: 6, showarrow: false,
      text: name.replace(' resistance', ''), font: {color: '#3f4a55', size: 12}});
  }
  const ops = r.operating_points || [];
  traces.push({x: ops.map(o => o.q_m3h), y: ops.map(o => o.h_m), mode: 'markers+text', name: 'Operating points (dot = check status)',
    text: ops.map(o => o.q_m3h ? o.q_m3h.toFixed(2) : ''), textposition: 'top left', textfont: {color: ink, size: 12},
    hovertemplate: ops.map(o => `${o.scenario}: %{x:.2f} m³/h at %{y:.2f} m (${cleanSt(o.status)})<extra></extra>`),
    marker: {size: 10, color: ops.map(o => STC[cleanSt(o.status)] || '#9a5b00'), line: {color: '#fff', width: 2}}});
  const scn = S.data.scenarios.find(s => s.name === S.ui.scn) || S.data.scenarios.find(s => s.name.startsWith('High'));
  if (scn) {
    shapes.push({type: 'rect', xref: 'x', yref: 'paper', x0: scn.q_min, x1: scn.q_max, y0: 0, y1: 1, fillcolor: '#ffd84a', opacity: .22, line: {width: 0}, layer: 'below'});
    notes.push({x: (scn.q_min + scn.q_max) / 2, y: 1, yref: 'paper', yanchor: 'bottom', showarrow: false, text: `${scn.name}: allowed ${scn.q_min}–${scn.q_max} m³/h`, font: {color: '#3f4a55', size: 12}});
  }
  if (r.curve_plot) {
    shapes.push({type: 'rect', xref: 'x', yref: 'paper', x0: 0, x1: r.curve_plot.q_min_valid, y0: 0, y1: 1, fillcolor: slate, opacity: .07, line: {width: 0}, layer: 'below'});
    notes.push({x: 61, y: .97, yref: 'paper', xanchor: 'left', showarrow: false, text: 'outside the curve\'s verified range', font: {color: slate, size: 12}});
  }
  const ax = {gridcolor: grid, zeroline: false, linecolor: '#e2e5e9', tickfont: {color: '#3f4a55'}, titlefont: {color: '#3f4a55'}};
  Plotly.newPlot('chart', traces, {margin: {l: 56, r: 64, t: 28, b: 96}, paper_bgcolor: '#fff', plot_bgcolor: '#fff',
    xaxis: {...ax, title: 'Flow Q (m³/h)', range: [60, 125]}, yaxis: {...ax, title: 'Head H (m)', range: [0, 70]},
    shapes, annotations: notes, hovermode: 'closest',
    legend: {orientation: 'h', x: 0, y: -0.24, yanchor: 'top', font: {size: 12, color: '#3f4a55'}},
    font: {family: 'Manrope, "Segoe UI", system-ui, sans-serif', size: 13, color: '#3f4a55'}}, {displaylogo: false, responsive: true});
}

async function simMod(cid, btn) {
  const t = $('modType').value, dk = $('modDk').value;
  btn.disabled = true;
  try {
    const r = await api(`/api/cases/${S.caseId}/candidates/${cid}/modification/simulate`, {method: 'POST', body: {type_id: t, delta_k: dk === '' ? null : Number(dk)}});
    const ev = r.evaluation;
    if (ev.status === 'NEEDS_HUMAN' || ev.status === 'ERROR') { $('modOut').innerHTML = `<div class="callout warn">${esc((ev.errors || []).join('; ') || ev.findings.map(f => f.business_message).join('; '))}</div>`; return; }
    const d = ev.result.delta || {};
    $('modOut').innerHTML = `<table><tr><th>Scenario</th><th>Before</th><th>After</th><th>Δ</th></tr>${Object.entries(d).map(([k, v]) => `<tr><td>${esc(k)}</td><td class="num">${num(v.q_before)}</td><td class="num">${num(v.q_after)}</td><td class="num">${num(v.dq)}</td></tr>`).join('')}</table>
      <div class="callout ${ev.result.new_failures.length ? 'bad' : 'good'} small">After: <b>${esc(cleanCls(ev.result.after.classification))}</b>. ${ev.result.new_failures.length ? 'New failures: ' + ev.result.new_failures.map(esc).join('; ') : 'No new failures.'}</div>
      ${ev.result.derivation ? `<div class="small">Derivation: ${esc(typeof ev.result.derivation === 'string' ? ev.result.derivation : JSON.stringify(ev.result.derivation))}</div>` : `<div class="small">ΔK entered directly (${esc(ev.result.modification && ev.result.modification.delta_k)} m/(m³/h)²) — no geometry derivation.</div>`}
      <div class="small">Required approvals: ${(ev.result.required_approvals || []).map(esc).join('; ')}</div>
      <div class="small muted">Simulation only — nothing saved until “Apply”.</div>`;
  } catch (e) { toast(e.message, e.reasons, true); } finally { btn.disabled = false; }
}
function applyMod(cid, btn) {
  const dk = $('modDk').value;
  act(btn, () => api(`/api/cases/${S.caseId}/candidates/${cid}/modification/apply`, {method: 'POST', body: {type_id: $('modType').value, delta_k: dk === '' ? null : Number(dk)}}), 'Modification applied; candidate re-verified');
}
async function loadClarifications(c) {
  const rfqs = (await api(`/api/cases/${S.caseId}/rfqs`)).filter(r => r.candidate_id === c.id && r.kind === 'clarification');
  $('clarList').innerHTML = rfqs.map(r => `<div class="card" style="padding:8px 10px"><div class="actions" style="margin:0"><b style="flex:1">${esc(r.id)}</b>${pill(r.status)}
    ${r.status === 'DRAFT' ? `<button class="btn small primary" data-guide="clarsend" onclick="act(this, () => api('/api/rfqs/${r.id}/approve-send', {method:'POST'}), 'Approved and sent (simulated)')">Approve & send</button>` : ''}</div>
    <div class="small muted">${esc(r.payload.generated_by || '')}</div><ol class="small">${(r.payload.questions || []).map(q => `<li>${esc(q)}</li>`).join('')}</ol></div>`).join('') || '<div class="small muted">No clarification requests yet.</div>';
  markGuide();
}
async function clearAll(cid, btn) {
  const c = candById(cid), note = ($('clrNote') || {}).value || '';
  const done = new Set(S.data.approvals.filter(a => a.kind === 'ENGINEERING_CLEARANCE' && a.decision === 'APPROVED' && a.candidate_id === cid).map(a => a.check_id));
  const open = checksOf(c).filter(k => cleanSt(k.status) === 'UNKNOWN' && !done.has(cref(k)));
  await act(btn, async () => { for (const k of open) await api(`/api/cases/${S.caseId}/approvals`, {method: 'POST', body: {kind: 'ENGINEERING_CLEARANCE', decision: 'APPROVED', candidate_id: cid, check_id: cref(k), comments: note}}); return open.length; }, n => `${n} clearance(s) recorded`);
}
function clearance(cid, key, btn) {
  const note = ($('clrNote') || {}).value || 'Reviewed by responsible engineer (demo clearance input)';
  act(btn, () => api(`/api/cases/${S.caseId}/approvals`, {method: 'POST', body: {kind: 'ENGINEERING_CLEARANCE', decision: 'APPROVED', candidate_id: cid, check_id: key, comments: note}}), 'Clearance recorded');
}

/* =========================================================== ENGINEER: recommendation */
VIEWS.decision = async el => {
  const c = S.data;
  const viable = cands().filter(x => x.engineering);
  if (!S.ui.cand) S.ui.cand = (viable.find(x => x.label === 'C') || viable[0] || {}).id;
  const sel = candById(S.ui.cand);
  let gate = null;
  if (sel) try { gate = await api(`/api/cases/${c.id}/release-gate?candidate_id=${sel.id}`); } catch (e) {}
  el.innerHTML = stepsBar() + `
  <div class="card"><h3>Technical recommendation</h3>
    <div class="actions">${viable.map(x => `<button class="btn ${x.id === S.ui.cand ? 'primary' : ''}" onclick="S.ui.cand='${x.id}';renderTabs()">${esc(x.label)} ${pill(cleanCls(x.classification))}</button>`).join('')}</div>
    ${sel ? `<div class="callout">${esc(sel.label)}: <b>${esc(cleanCls(sel.classification))}</b> — ${esc(PLAIN_CLASS[cleanCls(sel.classification)] || '')}</div>
    <textarea id="engComment" aria-label="Engineer comments / conditions (recorded with the approval)" placeholder="Engineer comments / conditions (recorded with the approval)">${sel.modification ? 'Recommended subject to: approved discharge spool, pipe-support review and nozzle-load confirmation.' : ''}</textarea>
    <div class="actions" style="margin-top:8px">
      <button class="btn primary" data-guide="recommend" onclick="approval('TECHNICAL','APPROVED','${sel.id}', this)">Recommend (technical approval)</button>
      <button class="btn danger" onclick="approval('TECHNICAL','REJECTED','${sel.id}', this)">Reject candidate</button>
      ${sel.modification ? `<button class="btn" data-guide="modapprove" onclick="approval('MODIFICATION','APPROVED','${sel.id}', this)">Approve modification</button>` : ''}
    </div>` : '<div class="empty">No verified candidates.</div>'}
  </div>
  ${gate ? `<div class="card"><h3>Release readiness <small>backend gate — governance specialist</small></h3>${gate.status === 'STUB' ? '<div class="callout warn">Governance specialist not available yet — release is blocked by default.</div>' :
    `<div class="callout ${gate.result.allowed ? 'good' : 'bad'}">${gate.result.allowed ? 'All release conditions met.' : 'Release blocked:'}</div><ul>${(gate.result.blocking_reasons || []).map(r => `<li>${esc(r)}</li>`).join('')}</ul>`}</div>` : ''}
  ${approvalsTable()}`;
};
function approval(kind, decision, cid, btn) {
  const cm = ($('engComment') || $('mgrComment') || $('procComment') || {}).value || '';
  act(btn, () => api(`/api/cases/${S.caseId}/approvals`, {method: 'POST', body: {kind, decision, candidate_id: cid, comments: cm}}), `${kind} ${decision.toLowerCase()} recorded`);
}
function approvalsTable() {
  const a = S.data.approvals;
  return sect('approvals', 'Approval record', `${a.length} entr${a.length === 1 ? 'y' : 'ies'} · pinned to configuration, quote, requirements and modification revisions`, `
  ${a.length ? `<table><tr><th>Kind</th><th>Decision</th><th>By</th><th>Candidate</th><th>Revisions</th><th>Comments</th></tr>${a.map(x => `<tr><td>${esc(x.kind)}${x.check_id ? `<div class="small muted">${esc(x.check_id)}</div>` : ''}</td><td>${pill(x.decision)}${x.voided_reason ? `<div class="small muted">${esc(x.voided_reason)}</div>` : ''}</td>
  <td>${esc(x.actor)}<div class="small muted">${esc(x.role)} · ${new Date(x.created_at).toLocaleString()}</div></td><td>${esc((candById(x.candidate_id) || {}).label || x.candidate_id || '')}</td>
  <td class="small mono">cfg r${x.configuration_revision ?? '–'} · quote r${x.quote_revision ?? '–'} · req r${x.requirements_revision ?? '–'} · mod r${x.modification_revision ?? '–'}</td><td class="small">${esc(x.comments)}</td></tr>`).join('')}</table>` : '<div class="empty">No approvals yet.</div>'}`, false);
}

/* =========================================================== MANAGER */
function commercialOf(cid) { const cm = S.data.commercial; return cm && cm.candidates && cm.candidates[cid]; }
function res(r) { return r && r.status !== 'STUB' && r.result ? r.result : null; }
VIEWS.overview = async el => {
  const c = S.data, cm = c.commercial;
  const target = c.target_ready_day;
  const rows = cands().filter(x => x.quote || x.is_original);
  const tech = c.approvals.find(a => a.kind === 'TECHNICAL' && a.decision === 'APPROVED');
  const rec = tech ? candById(tech.candidate_id) : null;
  const risks = rec ? (eng(rec) && eng(rec)._tool ? eng(rec)._tool.findings || [] : []) : [];
  el.innerHTML = stepsBar() + `
  <div class="actions"><button class="btn ${cm ? '' : 'primary'}" data-guide="commercial" onclick="act(this, () => api('/api/cases/${c.id}/commercial', {method:'POST'}), r => r.pending.length ? 'Computed (pending: ' + r.pending.join(', ') + ')' : 'Cost, readiness and ranking updated')">Run cost & readiness analysis</button>
    ${cm && cm.pending && cm.pending.length ? `<span class="small t-unk">Commercial specialist pending: ${cm.pending.map(esc).join(', ')}</span>` : ''}</div>
  <div class="row">
    <div class="metric"><div class="lbl">Budget</div><div class="big">${inr(c.budget_inr)}</div></div>
    <div class="metric"><div class="lbl">Needed in service by</div><div class="big">Day ${target ?? '—'}</div></div>
    <div class="metric"><div class="lbl">Engineering recommendation</div><div class="big" style="font-size:16px">${rec ? esc(rec.label) + ' ' + pill(cleanCls(rec.classification)) : '<span class="muted">none yet</span>'}</div></div>
    <div class="metric"><div class="lbl">Case state</div><div class="big" style="font-size:15px">${esc(c.state.replaceAll('_', ' '))}</div></div>
  </div>
  <div class="card" style="margin-top:14px"><h3>Options: cost and when the equipment can actually run <small>earlier delivery ≠ earlier commissioning</small></h3>
    <table class="options"><tr><th>Option</th><th>Will it work?</th><th>Installed cost</th><th>Delivery</th><th>Ready for service <span class="muted">(red line: day ${target})</span></th><th>Chance by day ${target}</th></tr>
    ${(() => { const maxDay = Math.max(target || 0, ...rows.map(x => { const f = res((commercialOf(x.id) || {}).forecast) || {}; return f.p90_ready_day || 0; })) * 1.08 || 60;
      return rows.map(x => { const m = commercialOf(x.id) || {}; const ic = res(m.installed_cost) || {}; const rd = res(m.readiness) || {}; const fc = res(m.forecast) || {};
      const cls = cleanCls(x.classification); const viable = cls === 'DIRECT_EQUIVALENT' || cls === 'CONDITIONAL_EQUIVALENT';
      const tot = ic.installed_total_inr;
      const pct = d => Math.max(0, Math.min(100, d / maxDay * 100)).toFixed(1);
      const bar = viable && fc.p10_ready_day != null ? `<div class="rbar" title="P10 day ${num(fc.p10_ready_day, 0)}, P50 day ${num(fc.p50_ready_day, 0)}, P90 day ${num(fc.p90_ready_day, 0)}"><span class="rng" style="left:${pct(fc.p10_ready_day)}%;width:${(pct(fc.p90_ready_day) - pct(fc.p10_ready_day)).toFixed(1)}%"></span><span class="p50" style="left:${pct(fc.p50_ready_day)}%"></span>${target ? `<span class="tgt" style="left:${pct(target)}%"></span>` : ''}</div>` : '';
      return `<tr class="${rec && rec.id === x.id ? 'sel' : ''}"><td><b>${esc(x.label)}</b><div class="small muted">${esc(x.configuration.model)}</div></td>
      <td>${pill(cls)}<div class="small">${esc(PLAIN_CLASS[cls] || '')}</div></td>
      <td class="num">${viable ? `<b>${inr(tot)}</b>` : '<span class="muted">not viable</span>'}
        <div class="small muted">${x.quote ? 'quoted ' + inr(x.quote.unit_price_inr) : ''}</div>
        ${viable && tot != null && c.budget_inr ? `<div class="small">${tot <= c.budget_inr ? pill('PASS', 'within budget') : pill('FAIL', inr(tot - c.budget_inr) + ' over budget')}</div>` : ''}
        ${ic.unknown_components && ic.unknown_components.length ? `<div class="small t-unk">unknown: ${ic.unknown_components.map(esc).join(', ')}</div>` : ''}
        ${viable && ic.lifecycle_undiscounted_inr ? `<div class="small muted">10-year lifecycle ${inr(ic.lifecycle_undiscounted_inr)}</div>` : ''}</td>
      <td class="num">${x.quote ? `${x.quote.lead_time_days_min}–${x.quote.lead_time_days_max} days<div class="small muted">${esc(x.quote.lead_time_trigger || '')}</div>${x.quote.reservation && x.quote.reservation.status !== 'NONE' ? `<div class="small t-${x.quote.reservation.status === 'HOLD_CONFIRMED' && x.quote.reservation.hold_until_day >= c.project.sim_day ? 'pass' : 'unk'}">${esc(reservationText(x.quote.reservation, c.project.sim_day))}</div>` : ''}` : '—'}</td>
      <td>${viable ? `<div class="rday">${rd.ready_day != null ? 'Day ' + num(rd.ready_day, 0) + ' <span class="small muted">if quoted lead times hold</span>' : '—'}</div>${bar}${fc.p10_ready_day != null ? `<div class="small">Likely day ${num(fc.p10_ready_day, 0)}–${num(fc.p90_ready_day, 0)} <span class="muted">(P10–P90, middle ${num(fc.p50_ready_day, 0)})</span></div>` : ''}${slowDriver(fc)}` : '<span class="muted">never (not viable)</span>'}</td>
      <td class="num">${viable && fc.prob_ready_by_target != null ? `<span class="big">${Math.round(fc.prob_ready_by_target * 100)}%</span>` : '—'}</td></tr>`; }).join(''); })()}</table>
    ${cm && cm.release_day_assumed != null ? `<div class="small" style="margin-top:6px"><b>Counted from a PO release on day ${num(cm.release_day_assumed, 0)}</b> (${esc(cm.release_day_basis || '')}). Every day of delay before release moves these dates.</div>` : ''}
    <div class="small muted" style="margin-top:6px">Ready for service = max(PO release + delivery, site/modification readiness) + installation + testing. Ranges come from quoted lead times plus stated slip assumptions — a quoted lead time is a supplier assertion, not a guarantee. This is equipment readiness, not a whole-project schedule claim.</div>
  </div>
  ${rec ? `<div class="card"><h3>What the engineers found — ${esc(rec.label)}</h3>
    ${risks.length ? '<ul>' + risks.map(f => `<li>${esc(f.business_message || f.message)}</li>`).join('') + '</ul>' : '<div class="muted">No open findings.</div>'}
    ${tech.comments ? `<div class="callout small">Engineer: ${esc(tech.comments)}</div>` : ''}
    <details><summary>Inspect detailed evidence</summary><div class="small">Open the Engineer view or the <a href="/api/cases/${c.id}/dossier.html" target="_blank">substitution dossier</a>.</div></details>
  </div>
  <div class="card"><h3>Your decision</h3>
    <div class="small muted">You can approve or reject the expenditure. You cannot override a failed mandatory technical requirement — the backend refuses it.</div>
    <textarea id="mgrComment" aria-label="Comments" placeholder="Comments"></textarea>
    <div class="actions" style="margin-top:8px"><button class="btn primary" data-guide="spend" onclick="approval('COMMERCIAL','APPROVED','${rec.id}', this)">Approve expenditure for ${esc(rec.label)}</button>
    <button class="btn danger" onclick="approval('COMMERCIAL','REJECTED','${rec.id}', this)">Reject</button>
    <button class="btn" onclick="approval('COMMERCIAL','RETURNED_FOR_REVISION','${rec.id}', this)">Request engineering revision</button></div>
  </div>` : '<div class="card"><div class="empty">Waiting for the engineering recommendation.</div></div>'}
  ${cands().some(x => cleanCls(x.classification) === 'INCOMPATIBLE' && x.quote) ? sect('other', 'Approve a different option?', 'try the cheapest pump and see the backend refuse it', `
    <div class="small muted">Spend on an option engineering found incompatible is refused by the backend, whatever its price.</div>
    <div class="actions" style="margin-top:8px">${cands().filter(x => cleanCls(x.classification) === 'INCOMPATIBLE' && x.quote).map(x => `<button class="btn small" onclick="approval('COMMERCIAL','APPROVED',${jsArg(x.id)}, this)">Try approving ${esc(x.label)} (cheapest, incompatible)</button>`).join('')}</div>`, false) : ''}
  ${approvalsTable()}`;
};

/* =========================================================== PROCUREMENT */
VIEWS.rfqs = async el => {
  const rfqs = await api(`/api/cases/${S.caseId}/rfqs`);
  el.innerHTML = stepsBar() + `<div class="card"><h3>Requests for quotation <span class="tag sim">simulated supplier environment</span></h3>
    <div class="actions"><button class="btn ${rfqs.some(r => r.kind === 'rfq') ? '' : 'primary'}" data-guide="rfqdraft" onclick="act(this, () => api('/api/cases/${S.caseId}/rfqs/draft', {method:'POST'}), r => r.rfq_ids.length + ' RFQ draft(s)')">Draft RFQs for shortlisted candidates</button>
    <button class="btn" data-guide="sendall" onclick="sendAll(this)">Approve & send all drafts</button>
    <span class="small muted">Nothing is sent without approval. Replies arrive as the simulated clock advances (Demo controls, top right).</span></div>
    ${rfqs.length ? `<table><tr><th>RFQ</th><th>Kind</th><th>Supplier</th><th>Candidate</th><th>Status</th><th>Sent / deadline</th><th>Follow-ups</th><th></th></tr>${rfqs.map(r => `<tr><td class="mono">${esc(r.id)}</td><td>${esc(r.kind)}</td><td>${esc(r.vendor_id)}</td><td>${esc((candById(r.candidate_id) || {}).label || '')}</td><td>${pill(r.status)}</td>
      <td class="num">${r.payload.sent_day ?? '—'} / ${r.deadline_day ?? '—'}</td><td class="num">${r.followups_sent}/${r.max_followups}</td>
      <td>${r.status === 'DRAFT' ? `<button class="btn small primary" onclick="act(this, () => api('/api/rfqs/${r.id}/approve-send', {method:'POST'}), 'Sent (simulated)')">Approve & send</button>` : ''}
      <details><summary class="small">view</summary><pre>${esc(r.payload.subject)}\n\n${esc(r.payload.body)}</pre><div class="small muted">Generated by: ${esc(r.payload.generated_by || '')}${r.payload.approved_by ? ' · approved by ' + esc(r.payload.approved_by) : ''}</div></details></td></tr>`).join('')}</table>` : '<div class="empty">No RFQs yet.</div>'}
  </div>`;
};
async function sendAll(btn) {
  const rfqs = (await api(`/api/cases/${S.caseId}/rfqs`)).filter(r => r.status === 'DRAFT');
  await act(btn, async () => { for (const r of rfqs) await api(`/api/rfqs/${r.id}/approve-send`, {method: 'POST'}); return rfqs.length; }, n => `${n} message(s) approved and sent (simulated)`);
}

VIEWS.inbox = async el => {
  const msgs = await api(`/api/cases/${S.caseId}/messages`);
  if (!S.ui.msg && msgs.length) S.ui.msg = msgs[msgs.length - 1].id;
  const m = msgs.find(x => x.id === S.ui.msg);
  el.innerHTML = `<div class="split"><div class="card list" style="padding:0">${msgs.map(x => `<div class="item ${x.id === S.ui.msg ? 'on' : ''}" onclick="S.ui.msg='${x.id}';renderTabs()">
      <div><b>${x.direction === 'inbound' ? '← ' + esc(x.sender) : '→ ' + esc((x.recipients || []).join(', '))}</b></div><div class="small">${esc(x.subject)}</div>
      <div class="small muted">day ${x.sim_day ?? '—'} · ${x.simulated ? '<span class="tag sim">simulated</span>' : ''} ${x.duplicate_of ? '<span class="tag">duplicate</span>' : ''} ${(x.injection_flags || []).length ? '<span class="tag t-fail">injection flagged</span>' : ''} ${x.direction === 'inbound' && !x.processed ? '<span class="tag">unprocessed</span>' : ''}</div></div>`).join('') || '<div class="empty">No messages.</div>'}</div>
    <div>${m ? `<div class="card"><h3>${esc(m.subject)}</h3><div class="small muted">${esc(m.direction)} · ${esc(m.sender)} → ${esc((m.recipients || []).join(', '))} · day ${m.sim_day ?? '—'} · generated by ${esc(m.generated_by || '')}${m.extraction_mode ? ' · extraction ' + esc(m.extraction_mode) : ''}</div>
      ${(m.injection_flags || []).length ? `<div class="callout bad small">Text addressed to automated systems was found and ignored: “${esc(m.injection_flags.join(' '))}”</div>` : ''}
      ${m.duplicate_of ? `<div class="callout warn small">Duplicate of ${esc(m.duplicate_of)} — ignored (no new quote revision).</div>` : ''}
      <pre>${esc(m.body)}</pre>${(m.attachments || []).length ? '<div class="small">Attachments: ' + m.attachments.map(esc).join(', ') + '</div>' : ''}
      ${m.direction === 'inbound' && !m.processed ? `<button class="btn primary" onclick="act(this, () => api('/api/cases/${S.caseId}/messages/${m.id}/process', {method:'POST'}), 'Processed')">Process reply</button>` : ''}</div>` : ''}
    ${quotesCard()}</div></div>`;
};
function quotesCard() {
  const qs = cands().filter(x => x.quote);
  if (!qs.length) return '';
  return `<div class="card"><h3>Extracted quotations <small>current revisions</small></h3><table><tr><th>Candidate</th><th>Config code</th><th>Price</th><th>Tax</th><th>Freight</th><th>Availability</th><th>Reservation</th><th>Lead time</th><th>Valid to day</th><th>Warranty</th><th>Flags</th></tr>
  ${qs.map(x => { const q = x.quote; return `<tr><td>${esc(x.label)}<div class="small muted">rev ${q.revision}</div></td><td class="small mono">${esc(q.configuration_code || '')}</td><td class="num">${inr(q.unit_price_inr)}</td><td class="small">${esc(q.tax_basis || '—')}</td><td class="num">${q.freight_inr === 0 ? 'incl.' : inr(q.freight_inr)}</td>
  <td class="small">${esc(q.availability)}</td><td class="small">${reservationCell(x)}</td><td class="num">${q.lead_time_days_min ?? '—'}–${q.lead_time_days_max ?? '—'} d<div class="small muted">${esc(q.lead_time_trigger || '')}</div></td><td class="num">${q.validity_until_day ?? '—'}</td><td class="small">${esc(q.warranty || '—')}</td>
  <td class="small">${q.missing_fields.map(f => `<div class="t-unk">missing: ${esc(f)}</div>`).join('')}${q.contradictions.map(f => `<div class="t-fail">${esc(f)}</div>`).join('')}</td></tr>`; }).join('')}</table></div>`;
}

// L29: reported stock is not a reservation. Only a written hold with an expiry counts; anything else can be asked for.
const RESV_PILL = {HOLD_CONFIRMED: 'PASS', HOLD_DECLINED: 'FAIL', RELEASED: 'FAIL'};
function reservationText(r, today) {
  if (!r || r.status === 'NONE') return 'no stock or hold stated';
  if (r.status === 'HOLD_CONFIRMED') return `written hold to day ${r.hold_until_day}${r.reference ? ' · ' + r.reference : ''}`
    + (today != null && r.hold_until_day < today ? ' (EXPIRED)' : '');
  return r.note || r.status.replaceAll('_', ' ').toLowerCase();
}
function reservationCell(x) {
  const r = x.quote.reservation || {status: 'NONE'}, today = (S.data.project || {}).sim_day;
  const held = r.status === 'HOLD_CONFIRMED' && r.hold_until_day >= today;
  const ev = (r.evidence || [])[0];
  return `${pill(RESV_PILL[r.status] || 'UNKNOWN', r.status.replaceAll('_', ' ').toLowerCase())}
    <div class="small">${esc(reservationText(r, today))}</div>${ev ? `<div class="small muted" title="${esc(ev.file_or_url)}">“${esc(ev.excerpt)}”</div>` : ''}
    ${!held && r.status !== 'NONE' && S.role === 'PROCUREMENT' ? `<button class="btn small" style="margin-top:4px" onclick="act(this, () => api('/api/cases/${S.caseId}/candidates/${x.id}/hold', {method:'POST'}), r => 'Hold request ' + r.rfq_id + ' drafted - approve & send in RFQs')">Request written hold</button>` : ''}`;
}

VIEWS.leveling = async el => {
  const cm = S.data.commercial;
  const lv = cm && cm.leveling;
  const r = lv && lv.status !== 'STUB' ? lv.result : null;
  let body = '';
  if (!cm) body = '<div class="empty">Run the cost & readiness analysis (button above).</div>';
  else if (!r) body = '<div class="callout warn">Bid-leveling specialist not available yet (commercial service pending).</div>';
  else {
    const ids = Object.keys(Object.values(r.scope_matrix || {})[0] || {});
    body = `<table><tr><th>Scope item</th>${ids.map(i => `<th>${esc((candById(i) || {}).label || i)}</th>`).join('')}</tr>
      ${Object.entries(r.scope_matrix || {}).map(([item, row]) => `<tr><td>${esc(item)}</td>${ids.map(i => `<td>${pill(({INCLUDED:'PASS', EXCLUDED:'FAIL'})[row[i]] || 'UNKNOWN', String(row[i] || '').replaceAll('_', ' ').toLowerCase())}</td>`).join('')}</tr>`).join('')}</table>
      <h3 style="margin-top:14px">Leveled totals</h3><table><tr><th>Bid</th><th>Quoted</th><th>Plugs (assumptions)</th><th>Leveled total</th><th>Conditions flagged</th></tr>
      ${(r.leveled || []).map(l => `<tr><td>${esc((candById(l.candidate_id) || {}).label || l.candidate_id)}</td><td class="num">${inr(l.quoted_total)}</td><td class="small">${(l.plugs || []).map(p => esc(typeof p === 'string' ? p : `${p.item} ${String(p.inclusion || '').toLowerCase()}: ${inr(p.plug_inr)} (${p.basis || 'assumption'})`)).join('<br>')}</td><td class="num"><b>${inr(l.leveled_total)}</b></td><td class="small">${(l.condition_flags || []).map(f => `<div>⚑ ${esc(typeof f === 'string' ? f : f.message || JSON.stringify(f))}</div>`).join('')}</td></tr>`).join('')}</table>
      ${r.award ? `<div class="callout good" style="margin-top:10px"><b>Award recommendation: ${esc((candById(r.award.candidate_id) || {}).label || r.award.candidate_id || 'none')}</b><ul>${(r.award.reasons || []).map(x => `<li>${esc(x)}</li>`).join('')}</ul>${(r.award.excluded || []).map(x => `<div class="small">Excluded ${esc((candById(x.candidate_id) || {}).label || x.candidate_id)}: ${esc(x.reason)}</div>`).join('')}</div>` : ''}`;
  }
  el.innerHTML = `<div class="card"><h3>Bid leveling <small>common scope · hidden exclusions · conditions</small>${filterInput('lvl', 'Filter scope items or bids')}</h3>
    <div class="actions"><button class="btn primary" onclick="act(this, () => api('/api/cases/${S.caseId}/commercial', {method:'POST'}), 'Leveling updated')">Run cost & readiness analysis</button></div>${body}
    ${lv ? `<details><summary class="small">raw leveling output</summary><pre>${esc(JSON.stringify(lv, null, 1))}</pre></details>` : ''}</div>` + quotesCard();
};

VIEWS.po = async el => {
  const c = S.data;
  const sel = candById(c.selected_candidate_id);
  let gate = null; try { gate = await api(`/api/cases/${c.id}/release-gate`); } catch (e) {}
  const rfqs = await api(`/api/cases/${c.id}/rfqs`);
  const selRfq = sel && rfqs.find(r => r.candidate_id === sel.id && r.kind === 'rfq');
  let ho = null; try { ho = await api(`/api/cases/${c.id}/order-handoff`); } catch (e) {}
  el.innerHTML = stepsBar() + `<div class="card"><h3>Purchase order <span class="tag sim">simulated — never sent</span></h3>
    ${sel ? `<div class="kv"><div>Selected configuration</div><div>${esc(sel.label)} · <span class="mono">${esc(sel.configuration.configuration_code)}</span> (rev ${sel.configuration_revision})</div>
      <div>Quote</div><div>${sel.quote ? `${inr(sel.quote.unit_price_inr)} · rev ${sel.quote.revision} · valid to day ${sel.quote.validity_until_day ?? '—'} (today: day ${c.project.sim_day})` : '—'}</div>
      <div>Modification</div><div>${sel.modification ? esc(sel.modification.type_id) + ' rev ' + sel.modification.revision : 'none'}</div></div>` : '<div class="empty">No technically approved candidate yet.</div>'}
    <div class="actions" style="margin-top:10px">
      <button class="btn" data-guide="procok" onclick="approval('PROCUREMENT','APPROVED','${sel ? sel.id : ''}', this)" ${sel ? '' : 'disabled'}>Verify quote & terms (procurement approval)</button>
      <button class="btn" data-guide="podraft" onclick="act(this, () => api('/api/cases/${c.id}/po/draft', {method:'POST'}), 'PO drafted (simulated)')" ${sel ? '' : 'disabled'}>Draft PO</button>
      <button class="btn primary" data-guide="release" onclick="releasePO(this)">Authorise release</button></div>
    <textarea id="procComment" aria-label="Procurement comments" placeholder="Procurement comments"></textarea>
    <div id="relOut"></div>
    ${c.purchase_orders.some(p => ['RELEASED_SIMULATED', 'RECEIVED_SIMULATED', 'RECEIVED_NONCONFORMING'].includes(p.status))
      ? '<div class="callout">A purchase order has been released (simulated). The backend refuses a second release; any later supplier change is handled below as a change to this order.</div>'
      : gate ? (gate.status === 'STUB' ? '<div class="callout warn">Release gates not available yet — release blocked by default.</div>' :
      `<div class="callout ${gate.result.allowed ? 'good' : 'bad'}">${gate.result.allowed ? 'All release conditions met.' : '<b>Release blocked by backend gate:</b>'}<ul>${(gate.result.blocking_reasons || []).map(r => `<li>${esc(r)}</li>`).join('')}</ul></div>`) : ''}
    ${c.purchase_orders.map(p => `<div class="card" style="padding:8px 10px">${pill(p.status)} <b class="mono">${esc(p.id)}</b> · ${esc(p.configuration_code)} · ${inr(p.unit_price_inr)} × ${p.quantity} <div class="small muted">${esc(p.note || '')} ${p.voided_reason ? '· voided: ' + esc(p.voided_reason) : ''}</div></div>`).join('')}
  </div>
  ${ho ? handoffCard(ho) : ''}
  ${c.purchase_orders.some(p => ['RELEASED_SIMULATED', 'RECEIVED_SIMULATED', 'RECEIVED_NONCONFORMING'].includes(p.status)) ? receiptCard(c) : ''}
  ${sect('change', 'Supplier changes after approval', 'demo: make the supplier change the unit', `<div class="small muted">Demo control: make the simulated supplier of the selected candidate send an unsolicited change (e.g. a different motor). Equiva detects the material change, voids affected approvals and reopens the case.</div>
    <div class="actions" style="margin-top:8px">${selRfq ? `<button class="btn danger" onclick="act(this, () => api('/api/cases/${c.id}/supplier-event', {method:'POST', body:{rfq_id:'${selRfq.id}', trigger:'post_approval_change'}}), r => 'Supplier change processed: ' + ((r[0] && r[0].impact && r[0].impact.voided.length) || 0) + ' approval(s) voided')">Simulate supplier configuration change</button>` : '<span class="muted small">Needs a selected candidate with an RFQ.</span>'}</div>`, false)}
  ${approvalsTable()}`;
};
async function releasePO(btn) {
  btn.disabled = true;
  try {
    const r = await api(`/api/cases/${S.caseId}/po/release`, {method: 'POST'});
    if (r.released) toast('Simulated PO released'); else toast('Release blocked by backend gate', r.blocking_reasons, true);
    await refresh();
  } catch (e) { toast(e.message, e.reasons, true); } finally { if (btn.isConnected) btn.disabled = false; }
}

VIEWS.vendors = async el => {
  const vs = await api('/api/vendors');
  el.innerHTML = `<div class="card"><h3>Vendor directory <span class="tag syn">synthetic records</span></h3><table><tr><th>Name</th><th>Role</th><th>Contact</th><th>Area</th><th>Authorised for</th><th>Verification</th></tr>
  ${vs.map(v => `<tr><td>${esc(v.name)}<div class="small muted">${esc(v.website || '')}</div></td><td>${esc(v.role)}</td><td class="small mono">${esc(v.contact_email || '—')}</td><td class="small">${(v.service_area || []).map(esc).join(', ')}</td><td class="small">${(v.authorised_for || []).map(esc).join(', ')}</td><td>${pill(v.verification_status === 'UNVERIFIED' ? 'UNKNOWN' : 'PASS', v.verification_status)}</td></tr>`).join('')}</table>
  <div class="small muted">Contact details are never guessed. Synthetic suppliers use the reserved .demo.invalid domain; live e-mail is disabled.</div></div>`;
};

/* =========================================================== shared */
VIEWS.documents = async el => {
  const ds = S.docs || [];
  el.innerHTML = `<div class="card"><h3>Document library</h3><table><tr><th>Title</th><th>Kind</th><th>Revision</th><th>Candidate</th><th>Pages</th><th>Provenance</th><th>SHA-256</th></tr>
  ${ds.map(d => `<tr><td><a onclick="viewDoc('${d.id}', 1)">${esc(d.title)}</a></td><td>${esc(d.kind)}</td><td>${esc(d.revision)}</td><td>${esc((candById(d.candidate_id) || {}).label || '')}</td><td>${d.pages || ''}</td><td>${d.provenance === 'SYNTHETIC_DEMO' ? '<span class="tag syn">synthetic</span>' : esc(d.provenance)}</td><td class="small mono">${esc((d.sha256 || '').slice(0, 12))}</td></tr>`).join('')}</table></div>`;
};
VIEWS.activity = async el => {
  const [allLogs, aud] = await Promise.all([api(`/api/cases/${S.caseId}/activity`), api(`/api/cases/${S.caseId}/audit`)]);
  const N = S.ui.allLogs ? allLogs.length : 15, logs = allLogs.slice(-N).reverse();
  el.innerHTML = `<div class="card"><h3>Agent activity <small>which specialist ran, model, latency, cost · newest first</small></h3><table><tr><th>When</th><th>Agent · tool</th><th>Model</th><th>Latency</th><th>Tokens</th><th>Summary</th></tr>
    ${logs.map(l => `<tr><td class="small">${new Date(l.created_at).toLocaleTimeString()}</td><td><b>${esc(l.agent)}</b><div class="small mono">${esc(l.tool)}</div></td><td class="small">${l.model_used ? esc(l.model_used) : '<span class="muted">deterministic</span>'}<div class="small muted">${esc(l.cost_note || '')}</div></td>
      <td class="num">${l.latency_ms != null ? Math.round(l.latency_ms) + ' ms' : ''}</td><td class="num small">${l.input_tokens != null ? l.input_tokens + ' / ' + l.output_tokens : ''}</td><td class="small">${pill(l.status === 'OK' ? 'PASS' : l.status === 'ERROR' ? 'FAIL' : 'UNKNOWN', l.status)} ${esc(l.summary)}</td></tr>`).join('')}</table>
    ${allLogs.length > N ? `<div class="actions" style="margin:10px 0 0"><button class="btn small" onclick="S.ui.allLogs=true;renderTabs()">Show all ${allLogs.length} entries</button></div>` : ''}</div>
  ${sect('audit', 'Audit history', `${aud.length} entries · who did what, with full detail`, `<table><tr><th>When</th><th>Who</th><th>Action</th><th>Detail</th></tr>${aud.map(a => `<tr><td class="small">${new Date(a.created_at).toLocaleTimeString()}</td><td class="small">${esc(a.actor)}<div class="muted">${esc(a.role)}</div></td><td>${esc(a.action)}</td><td><details><summary class="small">detail</summary><pre>${esc(JSON.stringify(a.detail, null, 1))}</pre></details></td></tr>`).join('')}</table>`, false)}`;
};


/* L11: which stage makes the slow cases slow (from forecast_readiness.slow_case_drivers). */
function slowDriver(fc) {
  const d = ((fc && fc.slow_case_drivers) || []).filter(x => x.share_of_slow_runs >= 0.5 && x.mean_days_slow > x.mean_days_all)
    .sort((a, b) => (b.mean_days_slow - b.mean_days_all) - (a.mean_days_slow - a.mean_days_all))[0];
  return d ? `<div class="small" title="In the slowest 10% of simulated runs">late case driven by <b>${esc(d.name)}</b> (${num(d.mean_days_slow, 0)} d vs ${num(d.mean_days_all, 0)} d typical)</div>` : '';
}


/* L23: goods-receipt check - the delivered unit's nameplate against the approved configuration. */
const RC_FIELDS = [['manufacturer', 'Manufacturer'], ['model', 'Model'], ['motor_kw', 'Motor kW'], ['voltage_v', 'Voltage V'],
  ['frequency_hz', 'Frequency Hz'], ['phases', 'Phases'], ['speed_rpm', 'Speed rpm'], ['full_load_current_a', 'FLA A']];
function receiptCard(c) {
  const po = c.purchase_orders.find(p => ['RELEASED_SIMULATED', 'RECEIVED_SIMULATED', 'RECEIVED_NONCONFORMING'].includes(p.status));
  const last = (po.receipts || [])[po.receipts ? po.receipts.length - 1 : 0];
  const plates = (S.docs || []).filter(d => d.kind === 'delivery_nameplate' || d.kind === 'nameplate');
  return `<div class="card"><h3>Goods receipt check <small>delivered unit vs approved configuration ${esc(po.configuration_code || '')} (rev ${esc(po.configuration_revision)})</small></h3>
    <div class="small muted">Type what the delivered nameplate says (typed values win), and/or read a nameplate photo. A field not read stays UNKNOWN; a difference stops installation and reopens engineering review.</div>
    <div class="actions" style="margin-top:8px">${RC_FIELDS.map(([k, l]) => `<input type="text" id="rc_${k}" aria-label="${esc(l)}" placeholder="${esc(l)}" style="width:118px">`).join('')}</div>
    <div class="actions"><select id="rcDoc"><option value="">no photo</option>${plates.map(d => `<option value="${esc(d.id)}">${esc(d.title)}</option>`).join('')}</select>
      <button class="btn primary" onclick="checkReceipt(this)">Check delivered unit</button></div>
    ${last ? `<div class="callout ${last.result === 'CONFORMS' ? 'good' : last.result === 'NONCONFORMING' ? 'bad' : 'warn'}"><b>${esc(last.result)}</b> · checked by ${esc(last.by)} (${esc(last.mode)})</div>
      <table><tr><th>Field</th><th>Approved</th><th>Delivered</th><th>Status</th><th>Note</th></tr>${last.lines.map(l => `<tr><td>${esc(l.field)}${l.critical ? '' : ' <span class="muted small">(non-critical)</span>'}</td><td>${esc(l.approved ?? '—')}</td><td>${esc(l.delivered ?? '—')}</td><td>${pill(l.status)}</td><td class="small">${esc(l.note)}</td></tr>`).join('')}</table>` : ''}
  </div>`;
}
/* L35: what the buying agent (e.g. Amber) gets from Equiva: the exact order, or why nothing may be ordered yet. */
const HO_PILL = {READY: ['PASS', 'ready to order'], BLOCKED: ['FAIL', 'blocked'], ALREADY_ORDERED: ['PASS', 'already ordered'],
  CHANGED_AFTER_ORDER: ['FAIL', 'changed after order']};
function handoffCard(h) {
  const [cls, label] = HO_PILL[h.status] || ['UNKNOWN', h.status];
  const o = h.order, d = h.deadlines;
  const li = xs => `<ul class="small">${xs.map(x => `<li>${esc(x)}</li>`).join('')}</ul>`;
  let body = '';
  if (h.status === 'BLOCKED' || h.status === 'CHANGED_AFTER_ORDER') {
    body = (h.changes_since_order ? `<table><tr><th>Field</th><th>Ordered</th><th>Now offered</th></tr>${Object.entries(h.changes_since_order).map(([k, v]) =>
        `<tr><td>${esc(k)}</td><td>${esc(v.ordered)}</td><td>${pill('FAIL', esc(v.now_offered))}</td></tr>`).join('')}</table>` : '')
      + (h.status === 'BLOCKED' && d && d.decide_by_day != null ? `<div class="callout ${d.decide_by_day < d.today ? 'bad' : 'warn'} small"><b>Decide by day ${d.decide_by_day}</b> (${esc(d.decide_by_basis)}; today day ${d.today}). The open items below have until then.</div>` : '')
      + `<div class="small"><b>${h.status === 'BLOCKED' ? 'Nothing to order yet.' : 'The supplier changed the unit after the order.'}</b> The handoff carries no order lines until every gate passes. Who has to act:</div>`
      + (h.next_steps || []).map(s => `<div class="small" style="margin-top:6px"><b>${esc(s.role.toLowerCase())}</b>${li(s.must_resolve)}</div>`).join('');
  }
  if (o) {
    body += `${h.note ? `<div class="callout">${esc(h.note)}</div>` : ''}
      <div class="kv"><div>Supplier</div><div>${esc(o.supplier.name)} <span class="small mono">${esc(o.supplier.contact_email || '')}</span></div>
        <div>Quote</div><div class="small">${esc(o.quote.quote_id)} rev ${o.quote.revision} · valid to day ${o.quote.valid_until_day ?? '—'}</div>
        <div>Item</div><div class="small">${o.item.quantity} × <span class="mono">${esc(o.item.configuration_code)}</span> (rev ${o.item.configuration_revision})<br>${esc(o.item.description)}</div>
        <div>Price</div><div class="small">${inr(o.price.unit_price_inr)} ${esc(o.price.tax_basis || '')}</div>
        <div>Reservation</div><div class="small">${esc(reservationText(o.reservation, d.today))}</div>
        <div>Decide by</div><div>${d.decide_by_day != null ? `<b>day ${d.decide_by_day}</b> <span class="small muted">(${esc(d.decide_by_basis)}; today day ${d.today})</span>` : '—'}</div></div>
      ${d.warnings.length ? `<div class="callout warn small">${d.warnings.map(esc).join('<br>')}</div>` : ''}
      <h3 style="margin-top:10px">Clauses for the purchase order</h3>${li(h.po_clauses)}
      ${h.open_points_before_signing.length ? `<h3>Open points before signing</h3>${li(h.open_points_before_signing)}` : ''}
      ${h.internal_conditions.length ? `<details><summary class="small">Buyer-side conditions (${h.internal_conditions.length})</summary>${li(h.internal_conditions)}</details>` : ''}
      <details><summary class="small">Goods-receipt checklist</summary><div class="small muted">${esc(h.goods_receipt.how)}</div>
        <table>${Object.entries(h.goods_receipt.approved_configuration).map(([k, v]) => `<tr><td class="small">${esc(k)}</td><td class="small mono">${esc(v ?? '—')}</td></tr>`).join('')}</table></details>`;
  }
  return `<div class="card"><h3>Order handoff <small>what the buying agent (e.g. Amber) receives over MCP: prepare_order_handoff</small> ${pill(cls, label)}</h3>
    <div class="small muted">${esc(h.label)}</div>${body}
    <div class="actions" style="margin-top:8px"><a class="btn small" href="/api/cases/${esc(h.case_id)}/order-handoff" target="_blank" rel="noopener">Open handoff JSON</a></div></div>`;
}
async function checkReceipt(btn) {
  const fields = {};
  RC_FIELDS.forEach(([k]) => { const v = $('rc_' + k).value.trim(); if (v) fields[k] = v; });
  const doc = $('rcDoc').value || null;
  await act(btn, () => api(`/api/cases/${S.caseId}/delivery/verify`, {method: 'POST', body: {fields, document_id: doc}}),
    r => `Goods receipt: ${r.result}`);
}
