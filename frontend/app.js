/* Equiva shell: state, API client, layout, shared widgets. Views live in views.js. */
const S = {
  role: localGet('equiva.role') || 'ENGINEER',
  caseId: localGet('equiva.case') || null,
  tab: {},
  data: null,          // /api/cases/{id}
  ui: {},              // per-view UI state (selected candidate, etc.)
};
function localGet(k){ try { return localStorage.getItem(k); } catch(e){ return null; } }
function localSet(k,v){ try { localStorage.setItem(k,v); } catch(e){} }

const esc = s => (s === null || s === undefined) ? '' : String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
// A value used as a JS argument inside an HTML attribute (onclick="f(${jsArg(v)})"): JSON-encode, then HTML-escape.
const jsArg = v => esc(JSON.stringify(v ?? ''));
const inr = n => (n === null || n === undefined) ? '—' : '₹' + Number(n).toLocaleString('en-IN');
const num = (n, d=2) => (n === null || n === undefined || isNaN(n)) ? '—' : Number(n).toFixed(d);
const pill = (s, label) => s ? `<span class="pill ${esc(String(s).replace('Classification.','').replace('CheckStatus.',''))}">${esc(label || String(s).replace('Classification.','').replace('CheckStatus.','').replaceAll('_',' '))}</span>` : '<span class="muted">—</span>';
const $ = id => document.getElementById(id);

async function api(path, opts = {}) {
  const headers = {'X-Demo-Role': S.role, 'X-Demo-User': `demo-${S.role.toLowerCase()}`};
  if (opts.body && !(opts.body instanceof FormData)) { headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(opts.body); }
  const r = await fetch(path, {...opts, headers: {...headers, ...(opts.headers || {})}});
  let body = null; try { body = await r.json(); } catch(e) {}
  if (!r.ok) {
    const err = new Error((body && (body.error || body.detail)) || `HTTP ${r.status}`);
    err.reasons = body && body.reasons; throw err;
  }
  return body;
}

function toast(msg, reasons, isErr) {
  const t = document.createElement('div');
  t.className = 'toast' + (isErr ? ' err' : '');
  t.innerHTML = esc(msg) + (reasons && reasons.length ? '<ul>' + reasons.map(r => `<li>${esc(r)}</li>`).join('') + '</ul>' : '');
  document.body.appendChild(t);
  setTimeout(() => t.remove(), isErr ? 9000 : 4500);
}

/* Run a backend action with busy state, error reporting and refresh. */
async function act(btn, fn, okMsg) {
  const old = btn ? btn.textContent : null;
  if (btn) { btn.disabled = true; btn.textContent = 'Working…'; }
  try {
    const r = await fn();
    if (okMsg) toast(typeof okMsg === 'function' ? okMsg(r) : okMsg);
    await refresh();
    return r;
  } catch (e) {
    toast(e.message, e.reasons, true);
  } finally {
    if (btn && btn.isConnected) { btn.disabled = false; btn.textContent = old; }
  }
}

/* evidence → clickable page links into the document viewer */
function evLinks(evs) {
  if (!evs || !evs.length) return '<span class="muted">—</span>';
  const docs = (S.docs || []);
  return evs.map(e => {
    const d = docs.find(x => x.path && e.file_or_url && x.path.replace(/\\/g,'/').endsWith(e.file_or_url.replace(/\\/g,'/').replace(/^.*data\/demo\//,'data/demo/')))
           || docs.find(x => x.path === e.file_or_url);
    const ver = e.verification_status === 'CROSS_CHECKED' ? ' ✓' : (e.verification_status === 'HUMAN_VERIFIED' ? ' ✓✓' : '');
    const label = `${esc(e.document_title || e.source_type)}${e.page ? ' p.' + e.page : ''}${ver}`;
    const title = esc((e.excerpt || '') + ` [${e.extraction_method}, ${e.verification_status}, ${e.provenance}]`);
    if (d && e.page) return `<a class="ev" title="${title}" onclick="viewDoc(${jsArg(d.id)}, ${Number(e.page)}, ${jsArg(e.excerpt || '')})">${label}</a>`;
    return `<span class="ev" title="${title}">${label}</span>`;
  }).join('<br>');
}

async function viewDoc(docId, page, excerpt) {
  const d = (S.docs || []).find(x => x.id === docId);
  const pages = d && d.pages ? d.pages : 1;
  const box = $('modalBox');
  box.innerHTML = `<div class="actions"><b style="flex:1">${esc(d ? d.title : docId)} — page ${page} of ${pages}</b>
     ${page > 1 ? `<button class="btn small" onclick="viewDoc('${docId}', ${page-1})">‹ Prev</button>` : ''}
     ${page < pages ? `<button class="btn small" onclick="viewDoc('${docId}', ${page+1})">Next ›</button>` : ''}
     <button class="btn small" onclick="closeModal()">Close</button></div>
     ${excerpt ? `<div class="callout small">Cited excerpt: “${esc(excerpt)}”</div>` : ''}
     <img src="/api/documents/${docId}/pages/${page}.png" alt="page ${page}">`;
  $('modal').hidden = false;
}
function closeModal(){ $('modal').hidden = true; }
$('modal').addEventListener('click', e => { if (e.target.id === 'modal') closeModal(); });

/* ---------------- shell ---------------- */
async function loadProjects() {
  const ps = await api('/api/projects');
  if (!S.caseId && ps.length && ps[0].cases.length) S.caseId = ps[0].cases[0].id;
  $('projects').innerHTML = ps.map(p => `<span class="proj">${esc(p.name.replace(/\s*\[SYNTHETIC[^\]]*\]/i, ''))}${p.synthetic ? ' <span class="tag syn">synthetic</span>' : ''}</span>` +
    p.cases.map(c => `<a class="case-link ${c.id === S.caseId ? 'active' : ''}" href="#" onclick="selectCase('${c.id}');return false" title="${esc(c.state.replaceAll('_',' '))}">${esc(c.tag)}</a>`).join('')).join('')
    || '<span class="proj">No projects. Use “Reset demo”.</span>';
}

function selectCase(id){ S.caseId = id; localSet('equiva.case', id); S.ui = {}; refresh(); }

async function refresh() {
  await loadProjects();
  if (!S.caseId) { $('content').innerHTML = '<div class="empty">No case. Click “Reset demo data” to load the synthetic Data Centre Alpha case.</div>'; return; }
  try {
    const [c, docs, rfqs] = await Promise.all([api(`/api/cases/${S.caseId}`), api(`/api/cases/${S.caseId}/documents`),
      api(`/api/cases/${S.caseId}/rfqs`).catch(() => [])]);
    S.data = c; S.docs = docs; S.rfqs = rfqs || [];
  } catch (e) { S.caseId = null; localSet('equiva.case',''); return refresh(); }
  const c = S.data;
  $('caseTitle').textContent = c.title.includes(c.equipment_tag) ? c.title : `${c.equipment_tag} — ${c.title}`;
  $('caseSub').textContent = `${c.project.name} · budget ${inr(c.budget_inr)} · equipment needed in service by day ${c.target_ready_day ?? '—'} · requirements rev ${c.requirements_revision}`;
  $('caseState').innerHTML = pill('state', c.state.replaceAll('_',' '));
  $('simday').textContent = c.project.sim_day;
  $('dossierLink').href = `/api/cases/${encodeURIComponent(c.id)}/dossier.html`;
  $('memoLink').href = `/api/cases/${encodeURIComponent(c.id)}/memo.html`;
  $('xlsxLink').href = `/api/cases/${encodeURIComponent(c.id)}/export.xlsx`;
  document.querySelectorAll('#roles button').forEach(b => b.classList.toggle('on', b.dataset.role === S.role));
  loadBell();
  renderTabs();
}

async function loadBell() {
  try {
    const ns = await api(`/api/notifications?role=${S.role}&case_id=${S.caseId}`);
    const unread = ns.filter(n => !n.read).length;
    $('bellCount').hidden = !unread; $('bellCount').textContent = unread;
    S.notifications = ns;
  } catch(e) {}
}
$('bell').onclick = () => {
  const d = $('drawer');
  if (!d.hidden) { d.hidden = true; return; }
  d.innerHTML = `<div class="actions"><b style="flex:1">Notifications — ${S.role.toLowerCase()}</b><button class="btn small" onclick="$('drawer').hidden=true">Close</button></div>` +
    ((S.notifications || []).map(n => `<div class="card" style="padding:8px 10px;${n.read ? 'opacity:.6' : ''}"><div>${esc(n.message)}</div><div class="small muted">${new Date(n.created_at).toLocaleTimeString()} ${n.read ? '' : `· <a onclick="readN('${n.id}')">mark read</a>`}</div></div>`).join('') || '<div class="empty">Nothing new.</div>');
  d.hidden = false;
};
async function readN(id){ await api(`/api/notifications/${id}/read`, {method:'POST'}); await loadBell(); $('bell').onclick(); $('bell').onclick(); }

document.querySelectorAll('#roles button').forEach(b => b.onclick = () => { S.role = b.dataset.role; localSet('equiva.role', S.role); refresh(); });
$('btnReset').onclick = e => act(e.target, async () => { const r = await api('/api/demo/reset', {method:'POST'}); S.caseId = r.case_id; localSet('equiva.case', r.case_id); S.ui = {}; return r; }, 'Demo reset: synthetic case CHWP-001 created.');
$('btnAdvance').onclick = e => act(e.target, () => api(`/api/cases/${S.caseId}/sim/advance`, {method:'POST', body:{days:1}}),
  r => `Day ${r.sim_day}: ${r.delivered.length} supplier message(s) delivered${r.followups.length ? `, ${r.followups.length} follow-up(s) sent` : ''}${r.escalated.length ? `, ${r.escalated.length} escalated` : ''}.`);

// Third element 'more': reference tabs, shown smaller after the work tabs.
const TABS = {
  ENGINEER: [['requirements','Requirements'], ['candidates','Candidates'], ['analysis','Engineering analysis'], ['decision','Recommendation'], ['documents','Documents','more'], ['activity','Agent activity','more']],
  MANAGER: [['overview','Decision overview'], ['documents','Documents','more'], ['activity','Agent activity','more']],
  PROCUREMENT: [['rfqs','RFQs & follow-ups'], ['inbox','Inbox'], ['leveling','Bid leveling'], ['po','Purchase order'], ['vendors','Vendors','more'], ['activity','Agent activity','more']],
};
const ROLE_NAME = {ENGINEER: 'Engineer', MANAGER: 'Manager', PROCUREMENT: 'Procurement'};
const tabName = (role, tab) => ((TABS[role] || []).find(t => t[0] === tab) || [tab, tab])[1];
function renderTabs() {
  const tabs = TABS[S.role];
  const cur = S.tab[S.role] || tabs[0][0];
  renderGuide();
  const g = S.guide && S.guide.cur;
  const btn = ([k, l, more]) => `<button class="${k === cur ? 'on' : ''}${more ? ' sec' : ''}" onclick="S.tab[S.role]='${k}';renderTabs()">${l}${g && g.role === S.role && g.tab === k ? '<i class="tdot" title="The next step is here"></i>' : ''}</button>`;
  $('tabs').innerHTML = tabs.filter(t => !t[2]).map(btn).join('') + '<span class="tabs-sep"></span>' + tabs.filter(t => t[2]).map(btn).join('');
  const fn = VIEWS[cur];
  $('content').innerHTML = '<div class="empty">Loading…</div>';
  Promise.resolve(fn ? fn($('content')) : null).then(() => { wireFilters($('content')); markGuide(); }).catch(e => { $('content').innerHTML = `<div class="callout bad">${esc(e.message)}</div>`; });
}

/* ---------------- guide: the one next thing to do, whose turn it is, and where ----------------
   Derived only from the case record the backend returns; it never decides anything (gates stay in the backend). */
function guideSteps() {
  const c = S.data, cs = cands(), rfqs = S.rfqs || [];
  const ok = (kind, cid) => c.approvals.some(a => a.kind === kind && a.decision === 'APPROVED' && (!cid || a.candidate_id === cid));
  const fixable = cs.find(x => x.modification) || cs.find(x => checksOf(x).some(k => k.resolvable_by_modification));
  const rec = candById((c.approvals.find(a => a.kind === 'TECHNICAL' && a.decision === 'APPROVED') || {}).candidate_id);
  const cleared = new Set(c.approvals.filter(a => a.kind === 'ENGINEERING_CLEARANCE' && a.decision === 'APPROVED').map(a => a.candidate_id + '|' + a.check_id));
  const openUnknown = rec ? checksOf(rec).filter(k => cleanSt(k.status) === 'UNKNOWN' && (k.mandatory || k.category === 'unsupported') && !cleared.has(rec.id + '|' + cref(k))) : [];
  const quoteRfqs = rfqs.filter(r => r.kind === 'rfq');
  const clar = fixable && rfqs.filter(r => r.kind === 'clarification' && r.candidate_id === fixable.id);
  const released = c.purchase_orders.some(p => ['RELEASED_SIMULATED', 'RECEIVED_SIMULATED', 'RECEIVED_NONCONFORMING'].includes(p.status));
  const fl = fixable ? fixable.label : 'the near-miss';
  return [
    {key: 'extract', role: 'ENGINEER', tab: 'requirements', done: c.requirements.length > 0,
     title: 'Read the specification',
     why: 'Extract the requirements from the spec PDF. Every value is shown with the page it came from.', target: 'extract'},
    {key: 'screen', role: 'ENGINEER', tab: 'candidates', done: cs.some(x => x.engineering),
     title: 'Find substitute pumps and check them',
     why: 'Use the three numbered buttons in order: discover candidates, review their datasheets, then verify each pump against the real system.',
     target: !cs.length ? 'discover' : !cs.some(x => x.submittal) ? 'submittals' : 'verify'},
    {key: 'rfq', role: 'PROCUREMENT', tab: 'rfqs', done: cs.some(x => x.quote),
     title: 'Ask the suppliers for quotes',
     why: !quoteRfqs.length ? 'Draft a request for quotation for each shortlisted pump. Nothing is sent until you approve it.'
        : quoteRfqs.some(r => r.status === 'DRAFT') ? 'Approve and send the drafts. Supplier e-mail is simulated.'
        : 'The requests are out. Open Demo controls and advance the clock one day so the simulated suppliers reply.',
     target: !quoteRfqs.length ? 'rfqdraft' : quoteRfqs.some(r => r.status === 'DRAFT') ? 'sendall' : 'advance'},
    {key: 'modify', role: 'ENGINEER', tab: 'analysis', cand: fixable && fixable.id, done: !fixable || !!fixable.modification,
     title: `Make candidate ${fl} work with a permitted change`,
     why: `${fl} misses only on items a new discharge spool can fix. Under “Try a modification”, simulate the spool, then apply it.`, target: 'modapply'},
    {key: 'clarify', role: 'ENGINEER', tab: 'analysis', cand: fixable && fixable.id, done: !fixable || fixable.configuration_revision > 1,
     title: `Ask ${fl}'s supplier for the missing data`,
     why: !(clar && clar.length) ? `${fl}'s datasheet leaves required data out. Draft a clarification request; the questions come from the open findings.`
        : clar.some(r => r.status === 'DRAFT') ? 'Approve and send the clarification request (simulated e-mail).'
        : `Open Demo controls and advance the clock one day. The reply is read and ${fl} is re-verified automatically.`,
     target: !(clar && clar.length) ? 'clarify' : clar.some(r => r.status === 'DRAFT') ? 'clarsend' : 'advance'},
    {key: 'commercial', role: 'MANAGER', tab: 'overview', done: !!(c.commercial && c.commercial.candidates && Object.keys(c.commercial.candidates).length),
     title: 'Compare cost and when each option can actually run',
     why: 'Run the cost and readiness analysis. Earlier delivery is not the same as earlier commissioning.', target: 'commercial'},
    {key: 'recommend', role: 'ENGINEER', tab: 'decision', done: ok('TECHNICAL'),
     title: 'Recommend a pump',
     why: 'Pick the candidate to recommend and record the technical approval, with any conditions.', target: 'recommend'},
    {key: 'spend', role: 'MANAGER', tab: 'overview', done: ok('COMMERCIAL'),
     title: 'Approve the spend',
     why: 'Read the options table, then approve the expenditure for the recommended pump. A manager cannot override a failed technical check.', target: 'spend'},
    {key: 'clear', role: 'ENGINEER', tab: openUnknown.length ? 'analysis' : 'decision', cand: rec && rec.id,
     done: !!rec && !openUnknown.length && (!rec.modification || ok('MODIFICATION', rec.id)),
     title: 'Sign off what the software cannot check',
     why: openUnknown.length ? `${openUnknown.length} check(s), such as nozzle loads, stay UNKNOWN. A responsible engineer records a clearance for each; until then release is blocked.`
        : 'Approve the modification so the order can include it.',
     target: openUnknown.length ? 'clearall' : 'modapprove'},
    {key: 'release', role: 'PROCUREMENT', tab: 'po', done: released,
     title: 'Release the order (simulated)',
     why: 'Verify the quote and terms, draft the PO, then authorise release. The backend checks every gate first.',
     target: !ok('PROCUREMENT') ? 'procok' : !c.purchase_orders.length ? 'podraft' : 'release'},
  ];
}
function renderGuide() {
  const g = $('guide');
  if (!S.data) { g.innerHTML = ''; return; }
  const steps = guideSteps();
  const i = steps.findIndex(x => !x.done);
  const cur = i < 0 ? null : steps[i];
  S.guide = {cur, steps};
  const here = cur && cur.role === S.role && (S.tab[S.role] || TABS[S.role][0][0]) === cur.tab;
  const intro = localGet('equiva.intro') === 'seen' ? '' : `<div class="intro"><div><b>New here?</b> This page follows one purchase. The pump in the specification is late, so the team must prove a substitute works before buying it.
    Three people act in turn: the <b>engineer</b> proves a pump works in the real system, the <b>manager</b> approves the spend, and <b>procurement</b> releases a simulated order.
    This box always shows the next step and whose turn it is. All data is synthetic.</div><button class="btn small" onclick="localSet('equiva.intro','seen');renderGuide()">Got it</button></div>`;
  const bar = `<div class="gbar2" aria-hidden="true">${steps.map((x, j) => `<span class="${x.done ? 'done' : j === i ? 'cur' : ''}" title="${j + 1}. ${esc(x.title)} (${ROLE_NAME[x.role]})"></span>`).join('')}</div>`;
  const list = `<details class="gall"><summary>All ${steps.length} steps</summary><ol>${steps.map((x, j) => `<li class="${x.done ? 'done' : j === i ? 'cur' : ''}"><a onclick="goStep(${j})">${esc(x.title)}</a> <span class="muted">· ${ROLE_NAME[x.role]}</span>${x.done ? ' <span class="t-pass">✓</span>' : ''}</li>`).join('')}</ol></details>`;
  let main;
  if (!cur) {
    main = `<div class="g-l"><div class="g-k">All ${steps.length} steps done</div><div class="g-t">The simulated order is released</div>
      <div class="g-d">Optional next: in Procurement › Purchase order, check the delivered unit against its nameplate, or simulate a supplier change and watch the approvals get voided.</div></div>
      <div class="g-r">${S.role === 'PROCUREMENT' && S.tab.PROCUREMENT === 'po' ? '' : '<button class="btn primary" onclick="goTo(\'PROCUREMENT\',\'po\')">Open the purchase order</button>'}</div>`;
  } else {
    main = `<div class="g-l"><div class="g-k">Next step ${i + 1} of ${steps.length} · <span class="who">${ROLE_NAME[cur.role]}'s turn</span></div>
      <div class="g-t">${esc(cur.title)}</div><div class="g-d">${esc(cur.why)}</div></div>
      <div class="g-r">${here ? `<button class="btn" onclick="showTarget()">Show me the button</button>`
        : `<button class="btn primary" onclick="goStep(${i})">${cur.role === S.role ? '' : `Switch to ${ROLE_NAME[cur.role]} › `}${esc(tabName(cur.role, cur.tab))}</button>`}</div>`;
  }
  g.innerHTML = intro + `<div class="g-main">${main}</div>${bar}${list}`;
}
function goTo(role, tab, cand) {
  if (cand) S.ui.cand = cand;
  if (S.role !== role) { S.role = role; localSet('equiva.role', role); S.tab[role] = tab; refresh(); return; }
  S.tab[role] = tab; renderTabs();
}
function goStep(j) { const x = S.guide.steps[j]; goTo(x.role, x.tab, x.cand); }
function guideTarget() {
  const cur = S.guide && S.guide.cur;
  if (!cur || cur.role !== S.role) return null;
  let el = document.querySelector(`[data-guide="${cur.target}"]`);
  if (cur.target === 'advance') el = $('demoMenu').querySelector('summary');
  return el;
}
function markGuide() {
  document.querySelectorAll('.nudge').forEach(e => e.classList.remove('nudge'));
  const el = guideTarget();
  if (!el) return;
  el.classList.add('nudge');
  const d = el.closest('details.sect'); if (d) d.open = true;
}
function showTarget() {
  markGuide();
  const el = guideTarget();
  if (el) el.scrollIntoView({behavior: 'smooth', block: 'center'});
  else toast('The button appears once this tab has loaded.');
}
// Drop-down menus (Demo controls, Reports) close on an outside click or after a choice.
document.addEventListener('click', e => document.querySelectorAll('details.menu[open]').forEach(m => {
  if (!m.contains(e.target) || e.target.closest('.menu-box .btn')) m.open = false;
}));

(async () => {
  try { const h = await api('/api/health'); $('llmMode').innerHTML = h.llm_mode === 'LIVE' ? `<span class="tag live">LIVE · ${esc(h.model)}</span>` : '<span class="tag fix">FIXTURE mode (no LLM key)</span>' + (h.model ? ' <span class="small">· recorded '+esc(h.model)+' outputs replayed where cached (shown as CACHED)</span>' : ''); } catch(e) {}
  refresh();
})();


/* Client-side text filter for the tables in a card (board L2). The typed text is only ever compared, never
   inserted into HTML or code; it is kept per table in S.ui.filters so it survives re-renders. */
function filterInput(key, placeholder) {
  const v = ((S.ui.filters || {})[key]) || '';
  return `<input type="search" class="tfilter" data-key="${esc(key)}" aria-label="${esc(placeholder || 'Filter rows')}" placeholder="${esc(placeholder || 'Filter rows')}" value="${esc(v)}" style="width:210px;margin-left:10px;font-size:12px">`;
}
function wireFilters(root) {
  root.querySelectorAll('input.tfilter').forEach(inp => {
    const card = inp.closest('.card');
    const apply = () => {
      const q = inp.value.trim().toLowerCase();
      (S.ui.filters = S.ui.filters || {})[inp.dataset.key] = inp.value;
      card.querySelectorAll('table').forEach(t => [...t.rows].slice(1).forEach(tr => {
        tr.style.display = !q || tr.innerText.toLowerCase().includes(q) ? '' : 'none';
      }));
    };
    inp.addEventListener('input', apply);
    apply();
  });
}
