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
    const [c, docs] = await Promise.all([api(`/api/cases/${S.caseId}`), api(`/api/cases/${S.caseId}/documents`)]);
    S.data = c; S.docs = docs;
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

const TABS = {
  ENGINEER: [['requirements','Requirements'], ['candidates','Candidates'], ['analysis','Engineering analysis'], ['decision','Recommendation'], ['documents','Documents'], ['activity','Agent activity']],
  MANAGER: [['overview','Decision overview'], ['documents','Documents'], ['activity','Agent activity']],
  PROCUREMENT: [['rfqs','RFQs & follow-ups'], ['inbox','Inbox'], ['leveling','Bid leveling'], ['po','Purchase order'], ['vendors','Vendors'], ['activity','Agent activity']],
};
function renderTabs() {
  const tabs = TABS[S.role];
  const cur = S.tab[S.role] || tabs[0][0];
  $('tabs').innerHTML = tabs.map(([k, l]) => `<button class="${k === cur ? 'on' : ''}" onclick="S.tab[S.role]='${k}';renderTabs()">${l}</button>`).join('');
  const fn = VIEWS[cur];
  $('content').innerHTML = '<div class="empty">Loading…</div>';
  Promise.resolve(fn ? fn($('content')) : null).then(() => wireFilters($('content'))).catch(e => { $('content').innerHTML = `<div class="callout bad">${esc(e.message)}</div>`; });
}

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
