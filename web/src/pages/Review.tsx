/* The review dashboard (React rebuild of /index.html): one purchase, three people taking turns.
   Same backend and gates as the old console; this page only shows the case and calls the API. */
import { type ReactElement, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Bell, ChevronDown, X } from 'lucide-react'
import { Wordmark } from '@/components/site'
import { ApiError, Ctx, type Obj, ROLE_NAME, type ReviewCtx, type Role, api, guideSteps, stateName } from '@/lib/review'
import { Activity, Documents, Vendors } from './review/Shared'
import { Analysis, Candidates, Recommendation, Requirements } from './review/Engineer'
import { Overview } from './review/Manager'
import { Inbox, Leveling, Rfqs } from './review/Procurement'
import { PurchaseOrder } from './review/Order'

type ViewDef = [key: string, label: string, View: () => ReactElement, secondary?: boolean]
const TABS: Record<Role, ViewDef[]> = {
  ENGINEER: [['requirements', 'Specification', Requirements], ['candidates', 'Candidate pumps', Candidates], ['analysis', 'Engineering check', Analysis],
    ['decision', 'Recommendation', Recommendation], ['documents', 'Documents', Documents, true], ['activity', 'Agent activity', Activity, true]],
  MANAGER: [['overview', 'Decision', Overview], ['documents', 'Documents', Documents, true], ['activity', 'Agent activity', Activity, true]],
  PROCUREMENT: [['rfqs', 'Quote requests', Rfqs], ['inbox', 'Supplier inbox', Inbox], ['leveling', 'Compare bids', Leveling], ['po', 'Purchase order', PurchaseOrder],
    ['vendors', 'Suppliers', Vendors, true], ['activity', 'Agent activity', Activity, true]],
}
const ROLES: Role[] = ['ENGINEER', 'MANAGER', 'PROCUREMENT']
const lget = (k: string) => { try { return localStorage.getItem(k) } catch { return null } }
const lset = (k: string, v: string) => { try { localStorage.setItem(k, v) } catch { /* private mode */ } }

interface Toast { id: number; msg: string; reasons?: string[]; err?: boolean }

export default function Review() {
  const [sp, setSp] = useSearchParams()
  const role = (ROLES.includes(sp.get('role') as Role) ? sp.get('role') : lget('equiva.role') || 'ENGINEER') as Role
  const tab = sp.get('tab') && TABS[role].some((t) => t[0] === sp.get('tab')) ? sp.get('tab')! : TABS[role][0][0]
  const cand = sp.get('cand')
  const [caseId, setCaseId] = useState<string | null>(lget('equiva.case'))
  const [data, setData] = useState<{ c: Obj; docs: Obj[]; rfqs: Obj[] } | null>(null)
  const [loadErr, setLoadErr] = useState<string | null>(null)
  const [toasts, setToasts] = useState<Toast[]>([])
  const [doc, setDoc] = useState<{ id: string; page: number; excerpt?: string } | null>(null)
  const [bell, setBell] = useState<Obj[]>([])
  const [bellOpen, setBellOpen] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const [health, setHealth] = useState<Obj | null>(null)
  const tid = useRef(0)

  const toast = useCallback((msg: string, reasons?: string[], err?: boolean) => {
    const id = ++tid.current
    setToasts((t) => [...t, { id, msg, reasons, err }])
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), err ? 10000 : 5000)
  }, [])

  const go = useCallback((r: Role, t: string, c?: string | null) => {
    lset('equiva.role', r)
    const next: Record<string, string> = { role: r, tab: t }
    const keep = c === undefined ? sp.get('cand') : c
    if (keep) next.cand = keep
    setSp(next)
    window.scrollTo({ top: 0 })
  }, [sp, setSp])
  const setCand = useCallback((id: string | null) => { const n = new URLSearchParams(sp); if (id) n.set('cand', id); else n.delete('cand'); setSp(n, { replace: true }) }, [sp, setSp])

  const refresh = useCallback(async () => {
    try {
      let id = caseId
      if (!id) {
        const ps = await api<Obj[]>('/api/projects', role)
        id = ps.find((p) => p.cases.length)?.cases[0]?.id ?? null
        if (!id) { setData(null); setLoadErr(null); return }
        setCaseId(id); lset('equiva.case', id)
      }
      const [c, docs, rfqs] = await Promise.all([api<Obj>(`/api/cases/${id}`, role), api<Obj[]>(`/api/cases/${id}/documents`, role),
        api<Obj[]>(`/api/cases/${id}/rfqs`, role).catch(() => [])])
      setData({ c, docs, rfqs }); setLoadErr(null)
      api<Obj[]>(`/api/notifications?role=${role}&case_id=${id}`, role).then(setBell).catch(() => {})
    } catch (e) {
      if (caseId) { setCaseId(null); lset('equiva.case', ''); return }
      setLoadErr((e as Error).message)
    }
  }, [caseId, role])
  useEffect(() => { refresh() }, [refresh])
  useEffect(() => { api<Obj>('/api/health', role).then(setHealth).catch(() => {}) }, [role])

  const run = useCallback(async <T,>(fn: () => Promise<T>, ok?: string | ((r: T) => string)) => {
    try {
      const r = await fn()
      if (ok) toast(typeof ok === 'function' ? ok(r) : ok)
      await refresh()
      return r
    } catch (e) {
      toast((e as Error).message, e instanceof ApiError ? e.reasons : undefined, true)
      await refresh()
      return undefined
    }
  }, [refresh, toast])

  const call = useCallback(<T,>(path: string, opts?: { method?: string; body?: unknown }) => api<T>(path, role, opts), [role])
  const viewDoc = useCallback((id: string, page: number, excerpt?: string) => setDoc({ id, page, excerpt }), [])
  const steps = useMemo(() => (data ? guideSteps(data.c, data.rfqs) : []), [data])
  const iNext = steps.findIndex((s) => !s.done)
  const nextStep = iNext < 0 ? null : steps[iNext]

  const reset = () => run(async () => {
    const r = await api<Obj>('/api/demo/reset', role, { method: 'POST' })
    setCaseId(r.case_id); lset('equiva.case', r.case_id)
    return r
  }, 'Demo reset: a fresh synthetic case CHWP-001.').then(() => go('ENGINEER', 'requirements', null))
  const advance = () => data && run(() => api<Obj>(`/api/cases/${data.c.id}/sim/advance`, role, { body: { days: 1 } }),
    (r: Obj) => `Day ${r.sim_day}: ${r.delivered.length} supplier message(s) arrived${r.followups.length ? `, ${r.followups.length} reminder(s) sent` : ''}.`)

  const ctx: ReviewCtx | null = useMemo(() => data && {
    c: data.c, docs: data.docs, rfqs: data.rfqs, role, tab, cand, setCand, go, refresh, run, toast, nextStep, call, viewDoc,
  }, [data, role, tab, cand, setCand, go, refresh, run, toast, nextStep, call, viewDoc])
  const View = TABS[role].find((t) => t[0] === tab)![2]
  const c = data?.c
  const unread = bell.filter((n) => !n.read).length

  return (
    <div className="min-h-screen overflow-x-clip bg-surface text-ink">
      {/* top bar */}
      <header className="sticky top-0 z-30 border-b border-line bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-5 gap-y-2 px-4 py-3 sm:px-6">
          <Link to="/" aria-label="Equiva home"><Wordmark /></Link>
          <span className="text-[14px] text-slate">Review dashboard</span>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <span className="text-[13px] text-slate">Acting as</span>
            <div className="flex rounded-lg border border-line p-0.5" role="group" aria-label="Acting as">
              {ROLES.map((r) => (
                <button key={r} type="button" onClick={() => go(r, TABS[r][0][0])} data-role={r}
                  className={`rounded-md px-3 py-1.5 text-[14px] font-semibold ${r === role ? 'bg-teal text-white' : 'text-ink2 hover:bg-surface'}`}>{ROLE_NAME[r]}</button>
              ))}
            </div>
            <div className="relative">
              <button type="button" onClick={() => setBellOpen(!bellOpen)} className="relative rounded-lg border border-line p-2 hover:bg-surface" aria-label="Notifications" id="bell">
                <Bell className="size-4" />{unread > 0 && <span className="absolute -top-1.5 -right-1.5 rounded-full bg-fail px-1.5 text-[11px] font-bold text-white">{unread}</span>}
              </button>
              {bellOpen && (
                <div className="absolute right-0 z-40 mt-2 w-[360px] rounded-xl border border-line bg-white p-3 shadow-lg" id="drawer">
                  <div className="mb-2 flex items-center justify-between"><b className="text-[14px]">Notifications for the {ROLE_NAME[role].toLowerCase()}</b>
                    <button type="button" onClick={() => setBellOpen(false)} aria-label="Close"><X className="size-4" /></button></div>
                  {bell.length ? bell.map((n) => (
                    <div key={n.id} className={`border-t border-line2 py-2 text-[14px] leading-snug ${n.read ? 'opacity-60' : ''}`}>
                      {n.message}
                      {!n.read && <button type="button" className="ml-2 text-[13px] font-semibold text-teal hover:underline"
                        onClick={async () => { await api(`/api/notifications/${n.id}/read`, role, { method: 'POST' }); refresh() }}>mark read</button>}
                    </div>
                  )) : <div className="py-3 text-[14px] text-slate">Nothing new.</div>}
                </div>
              )}
            </div>
            <div className="relative">
              <button type="button" onClick={() => setMenuOpen(!menuOpen)} id="demoMenu" className="inline-flex items-center gap-1 rounded-lg border border-line px-3 py-1.5 text-[14px] font-semibold hover:bg-surface">
                Demo controls <ChevronDown className="size-4" />
              </button>
              {menuOpen && (
                <div className="absolute right-0 z-40 mt-2 w-[270px] rounded-xl border border-line bg-white p-3 shadow-lg">
                  <p className="text-[13px] text-slate">The demo runs on a simulated clock. Suppliers reply when you move it forward.</p>
                  <div className="mt-2 flex flex-col gap-2">
                    <button type="button" id="btnAdvance" data-guide="advance" onClick={() => { setMenuOpen(false); advance() }} className="rounded-lg border border-line px-3 py-2 text-left text-[14px] font-semibold hover:bg-surface">Advance one day →</button>
                    <button type="button" id="btnReset" onClick={() => { setMenuOpen(false); reset() }} className="rounded-lg border border-line px-3 py-2 text-left text-[14px] font-semibold hover:bg-surface">Reset the demo case</button>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 pt-6 pb-16 sm:px-6">
        {!data ? (
          <div className="rounded-xl border border-line bg-white px-6 py-10 text-center">
            {loadErr ? <p className="text-fail">Could not load the case: {loadErr}</p> : caseId === null ? (
              <><p className="text-[16px]">No case yet.</p><button type="button" onClick={reset} className="mt-3 rounded-lg bg-teal px-4 py-2 font-semibold text-white">Load the synthetic demo case</button></>
            ) : <p className="text-slate">Loading…</p>}
          </div>
        ) : (
          <Ctx.Provider value={ctx}>
            {/* the case, in one line */}
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div>
                <p className="text-[13px] text-slate">{c!.project.name.replace(/\s*\[SYNTHETIC[^\]]*\]/i, '')} · synthetic demo data</p>
                <h1 className="mt-1 text-[1.6rem] leading-tight font-extrabold tracking-[-0.02em]">Replace the late pump {c!.equipment_tag}</h1>
                <p className="mt-1 text-[14.5px] text-ink2">Needed running by <b>day {c!.target_ready_day ?? '—'}</b> · budget {c!.budget_inr ? '₹' + Number(c!.budget_inr).toLocaleString('en-IN') : '—'} · today is <b>day <span id="simday">{c!.project.sim_day}</span></b> · stage: <b id="caseState">{stateName(c!.state)}</b></p>
              </div>
            </div>

            {/* next step */}
            <div id="guide" className="mt-4 rounded-xl border border-mark/60 bg-mark-bg px-5 py-4">
              {nextStep ? (
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="max-w-3xl">
                    <p className="text-[13px] font-semibold text-ink2">Next step {iNext + 1} of {steps.length} · {ROLE_NAME[nextStep.role]}’s turn</p>
                    <p className="mt-0.5 text-[16px] font-bold">{nextStep.title}</p>
                    <p className="mt-0.5 text-[14.5px] text-ink2">{nextStep.why}</p>
                  </div>
                  {(nextStep.role !== role || nextStep.tab !== tab) && (
                    <button type="button" onClick={() => go(nextStep.role, nextStep.tab, nextStep.cand ?? null)} className="rounded-lg bg-teal px-4 py-2 text-[14px] font-semibold text-white hover:bg-teal-hover">
                      {nextStep.role !== role ? `Switch to ${ROLE_NAME[nextStep.role]} → ` : 'Go to '}{TABS[nextStep.role].find((t) => t[0] === nextStep.tab)?.[1]}
                    </button>
                  )}
                </div>
              ) : (
                <p className="text-[15px]"><b>All {steps.length} steps done: the simulated order is released.</b> Optional next: in Purchase order, simulate a supplier change and watch the approvals get voided.</p>
              )}
              <div className="mt-3 flex gap-1" aria-hidden>{steps.map((s, i) => <span key={s.key} className={`h-1.5 flex-1 rounded-full ${s.done ? 'bg-teal' : i === iNext ? 'bg-ink' : 'bg-line'}`} />)}</div>
            </div>


            {/* tabs */}
            <nav className="mt-6 flex flex-wrap items-center gap-1 border-b border-line" id="tabs">
              {TABS[role].map(([k, label, , sec]) => (
                <button key={k} type="button" onClick={() => go(role, k)}
                  className={`-mb-px border-b-2 px-3 py-2 ${sec ? 'text-[13.5px]' : 'text-[15px]'} font-semibold ${k === tab ? 'border-teal text-ink' : 'border-transparent text-slate hover:text-ink'} ${sec && k === TABS[role].find((t) => t[3])?.[0] ? 'ml-auto' : ''}`}>
                  {label}{nextStep && nextStep.role === role && nextStep.tab === k && <span className="ml-1.5 inline-block size-2 rounded-full bg-mark align-middle" title="The next step is here" />}
                </button>
              ))}
            </nav>
            <div className="mt-5 space-y-5" id="content"><View /></div>
          </Ctx.Provider>
        )}
        <p className="mt-10 text-[13px] text-slate">
          Demo role switcher, not authentication. All data is synthetic; supplier e-mail is simulated; nothing is ever ordered.
          {health && <> AI mode: {health.llm_mode === 'LIVE' ? `live (${health.model})` : `no key, recorded ${health.model ?? ''} answers replayed where available`}.</>}
          {' '}<a className="font-semibold text-teal hover:underline" href="/index.html">Open the classic dashboard</a>
          {' · '}<a className="font-semibold text-teal hover:underline" href="/app/switchgear">Second case: switchgear SWGR-1</a>
        </p>
      </main>

      {/* document viewer */}
      {doc && data && (
        <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-ink/40 p-4" onClick={(e) => { if (e.target === e.currentTarget) setDoc(null) }} id="modal">
          <div className="mt-8 w-full max-w-3xl rounded-xl bg-white p-4">
            {(() => {
              const d = data.docs.find((x) => x.id === doc.id); const pages = d?.pages ?? 1
              return (
                <>
                  <div className="flex flex-wrap items-center gap-2">
                    <b className="flex-1 text-[15px]">{d?.title ?? doc.id}, page {doc.page} of {pages}</b>
                    {doc.page > 1 && <button type="button" className="rounded-lg border border-line px-3 py-1 text-[13px]" onClick={() => setDoc({ id: doc.id, page: doc.page - 1 })}>‹ Previous</button>}
                    {doc.page < pages && <button type="button" className="rounded-lg border border-line px-3 py-1 text-[13px]" onClick={() => setDoc({ id: doc.id, page: doc.page + 1 })}>Next ›</button>}
                    <button type="button" className="rounded-lg border border-line px-3 py-1 text-[13px]" onClick={() => setDoc(null)}>Close</button>
                  </div>
                  {doc.excerpt && <p className="mt-3 rounded-lg bg-mark-bg px-3 py-2 text-[14px]">Quoted text: “{doc.excerpt}”</p>}
                  <img className="mt-3 w-full rounded border border-line" src={`/api/documents/${doc.id}/pages/${doc.page}.png`} alt={`page ${doc.page}`} />
                </>
              )
            })()}
          </div>
        </div>
      )}

      {/* toasts */}
      <div className="fixed right-4 bottom-4 z-50 flex w-[min(440px,calc(100vw-2rem))] flex-col gap-2">
        {toasts.map((t) => (
          <div key={t.id} className={`toast rounded-xl px-4 py-3 text-[14.5px] leading-snug shadow-lg ${t.err ? 'err bg-fail text-white' : 'bg-ink text-white'}`}>
            {t.msg}
            {t.reasons && t.reasons.length > 0 && <ul className="mt-1.5 list-disc space-y-0.5 pl-5 text-[13.5px]">{t.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>}
          </div>
        ))}
      </div>
    </div>
  )
}
