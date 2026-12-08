/* Review dashboard data layer: API client with the demo role headers, the case store, plain-language vocabulary and
   the "next step" guide. Gates and verdicts live in the backend; this file only reads and displays them. */
import { createContext, useContext } from 'react'

export type Obj = Record<string, any>
export type Role = 'ENGINEER' | 'MANAGER' | 'PROCUREMENT'

export class ApiError extends Error {
  reasons?: string[]
  constructor(msg: string, reasons?: string[]) { super(msg); this.reasons = reasons }
}

export async function api<T = any>(path: string, role: Role, opts: { method?: string; body?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { 'X-Demo-Role': role, 'X-Demo-User': `demo-${role.toLowerCase()}` }
  let body: BodyInit | undefined
  if (opts.body !== undefined) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(opts.body) }
  const r = await fetch(path, { method: opts.method ?? (body ? 'POST' : 'GET'), headers, body })
  let data: any = null
  try { data = await r.json() } catch { /* empty body */ }
  if (!r.ok) throw new ApiError((data && (data.error || data.detail)) || `HTTP ${r.status}`, data && data.reasons)
  return data as T
}

/* ------------------------------------------------------------------ plain words */
export const ROLE_NAME: Record<Role, string> = { ENGINEER: 'Engineer', MANAGER: 'Manager', PROCUREMENT: 'Procurement' }
export type Tone = 'pass' | 'fail' | 'unk' | 'info' | 'neutral'

export const clean = (s?: string | null) => (s ? String(s).replace(/^(Classification|CheckStatus|WorkflowState)\./, '') : '')

export const VERDICT: Record<string, { word: string; tone: Tone; long: string }> = {
  DIRECT_EQUIVALENT: { word: 'Works', tone: 'pass', long: 'Works in the real system in every scenario checked.' },
  CONDITIONAL_EQUIVALENT: { word: 'Works, with conditions', tone: 'unk', long: 'Can work, but only with the listed change, evidence and approvals.' },
  INSUFFICIENT_EVIDENCE: { word: "Can't tell yet", tone: 'unk', long: 'Cannot be judged yet: critical data is missing.' },
  INCOMPATIBLE: { word: 'Does not work', tone: 'fail', long: 'Will not work in the real system.' },
}
export const verdict = (c?: string | null) =>
  VERDICT[clean(c)] ?? { word: c ? clean(c).replaceAll('_', ' ').toLowerCase() : 'Not checked yet', tone: 'neutral' as Tone, long: '' }

export const STATUS: Record<string, { word: string; tone: Tone }> = {
  PASS: { word: 'OK', tone: 'pass' }, FAIL: { word: 'Fails', tone: 'fail' }, UNKNOWN: { word: 'Unknown', tone: 'unk' },
  NOT_APPLICABLE: { word: 'Not applicable', tone: 'neutral' }, COMPLIES: { word: 'Matches', tone: 'pass' },
  DEVIATES: { word: 'Differs', tone: 'fail' }, MISSING: { word: 'Missing', tone: 'unk' }, AMBIGUOUS: { word: 'Unclear', tone: 'unk' },
}
export const status = (s?: string | null) => STATUS[clean(s)] ?? { word: clean(s).replaceAll('_', ' ').toLowerCase() || '—', tone: 'neutral' as Tone }

/** Scenario names in plain words; the original name stays visible as a hint. */
export const SCENARIO: Record<string, string> = {
  'Low resistance': 'Clean strainers', Nominal: 'Normal day', 'High resistance': 'Worst day (fouled strainers)',
}
export const scenarioName = (n?: string | null) => (n ? SCENARIO[n] ?? n : '')

export const STATE: Record<string, string> = {
  DRAFT: 'Just started', REQUIREMENTS_EXTRACTED: 'Specification read', SOURCING: 'Asking suppliers',
  QUOTATIONS_RECEIVED: 'Quotes received', ENGINEERING_REVIEW: 'Engineering review',
  TECHNICAL_CLARIFICATION_REQUIRED: 'Waiting for supplier answers', TECHNICALLY_RECOMMENDED: 'Pump recommended',
  COMMERCIALLY_APPROVED: 'Spend approved', PO_DRAFTED: 'Order drafted', RELEASED_SIMULATED: 'Order released (simulated)',
  RECEIVED_SIMULATED: 'Delivered (simulated)', RETURNED_FOR_REVISION: 'Sent back for changes', CLOSED: 'Closed',
}
export const stateName = (s?: string | null) => STATE[clean(s)] ?? clean(s).replaceAll('_', ' ').toLowerCase()

export const inr = (n?: number | null) => (n == null ? '—' : '₹' + Number(n).toLocaleString('en-IN'))
export const num = (n?: number | null, d = 2) => (n == null || Number.isNaN(n) ? '—' : Number(n).toFixed(d))
export const letter = (label?: string | null) => (label ?? '').split(' ')[0]

/* ------------------------------------------------------------------ case helpers (mirror frontend/views.js) */
export const cands = (c?: Obj | null): Obj[] => (c && c.candidates) || []
export const candById = (c: Obj | null, id?: string | null) => cands(c).find((x) => x.id === id)
export const checksOf = (x?: Obj | null): Obj[] => (x && x.engineering && x.engineering.checks) || []
export const opsOf = (x?: Obj | null): Obj[] => (x && x.engineering && x.engineering.operating_points) || []
export const cref = (k: Obj) => k.requirement_key + (k.scenario ? '@' + k.scenario : '')
export const approved = (c: Obj, kind: string, cid?: string) =>
  c.approvals.some((a: Obj) => a.kind === kind && a.decision === 'APPROVED' && !a.voided_reason && (!cid || a.candidate_id === cid))
export const RELEASED = ['RELEASED_SIMULATED', 'RECEIVED_SIMULATED', 'RECEIVED_NONCONFORMING']

/* ------------------------------------------------------------------ the guide (same steps as the old dashboard) */
export interface Step { key: string; role: Role; tab: string; cand?: string; done: boolean; title: string; why: string; target: string }

export function guideSteps(c: Obj, rfqs: Obj[]): Step[] {
  const cs = cands(c)
  const fixable = cs.find((x) => x.modification) || cs.find((x) => checksOf(x).some((k) => k.resolvable_by_modification))
  const recId = (c.approvals.find((a: Obj) => a.kind === 'TECHNICAL' && a.decision === 'APPROVED' && !a.voided_reason) || {}).candidate_id
  const rec = candById(c, recId)
  const cleared = new Set(c.approvals.filter((a: Obj) => a.kind === 'ENGINEERING_CLEARANCE' && a.decision === 'APPROVED' && !a.voided_reason).map((a: Obj) => a.candidate_id + '|' + a.check_id))
  const openUnknown = rec ? checksOf(rec).filter((k) => clean(k.status) === 'UNKNOWN' && (k.mandatory || k.category === 'unsupported') && !cleared.has(rec.id + '|' + cref(k))) : []
  const quoteRfqs = rfqs.filter((r) => r.kind === 'rfq')
  const clar = fixable ? rfqs.filter((r) => r.kind === 'clarification' && r.candidate_id === fixable.id) : []
  const released = c.purchase_orders.some((p: Obj) => RELEASED.includes(p.status))
  const fl = fixable ? letter(fixable.label) : 'the near-miss'
  const checked = cs.some((x) => x.engineering)   // before any pump is checked, "no near-miss" is not yet a result
  return [
    { key: 'extract', role: 'ENGINEER', tab: 'requirements', done: c.requirements.length > 0, title: 'Read the specification',
      why: 'Pull the requirements out of the spec PDF. Every value is shown with the page it came from.', target: 'extract' },
    { key: 'screen', role: 'ENGINEER', tab: 'candidates', done: cs.some((x) => x.engineering), title: 'Find substitute pumps and check them',
      why: 'Use the three numbered buttons in order: find candidates, read their datasheets, then check each pump against the real system.',
      target: !cs.length ? 'discover' : !cs.some((x) => x.submittal) ? 'submittals' : 'verify' },
    { key: 'rfq', role: 'PROCUREMENT', tab: 'rfqs', done: cs.some((x) => x.quote), title: 'Ask the suppliers for quotes',
      why: !quoteRfqs.length ? 'Draft a quote request for each shortlisted pump. Nothing is sent until you approve it.'
        : quoteRfqs.some((r) => r.status === 'DRAFT') ? 'Approve and send the requests. Supplier e-mail is simulated.'
        : 'The requests are out. Use Demo controls → Advance one day so the simulated suppliers reply.',
      target: !quoteRfqs.length ? 'rfqdraft' : quoteRfqs.some((r) => r.status === 'DRAFT') ? 'sendall' : 'advance' },
    { key: 'modify', role: 'ENGINEER', tab: 'analysis', cand: fixable?.id, done: checked && (!fixable || !!fixable.modification),
      title: `Make pump ${fl} work with a permitted change`,
      why: `${fl} misses only on things a new discharge spool can fix. Under "Try a change", simulate the spool, then apply it.`, target: 'modapply' },
    { key: 'clarify', role: 'ENGINEER', tab: 'analysis', cand: fixable?.id, done: checked && (!fixable || fixable.configuration_revision > 1),
      title: `Ask pump ${fl}'s supplier for the missing data`,
      why: !clar.length ? `${fl}'s datasheet leaves required data out. Draft a question to the supplier; the questions come from the open findings.`
        : clar.some((r) => r.status === 'DRAFT') ? 'Approve and send the question (simulated e-mail).'
        : `Use Demo controls → Advance one day. The reply is read and ${fl} is checked again automatically.`,
      target: !clar.length ? 'clarify' : clar.some((r) => r.status === 'DRAFT') ? 'clarsend' : 'advance' },
    { key: 'commercial', role: 'MANAGER', tab: 'overview', done: !!(c.commercial && c.commercial.candidates && Object.keys(c.commercial.candidates).length),
      title: 'Compare cost and when each pump can actually run', why: 'Run the cost and readiness analysis. Earlier delivery is not the same as earlier running.', target: 'commercial' },
    { key: 'recommend', role: 'ENGINEER', tab: 'decision', done: approved(c, 'TECHNICAL'), title: 'Recommend a pump',
      why: 'Pick the pump to recommend and record the technical approval, with any conditions.', target: 'recommend' },
    { key: 'spend', role: 'MANAGER', tab: 'overview', done: approved(c, 'COMMERCIAL'), title: 'Approve the spend',
      why: 'Read the options, then approve the spend for the recommended pump. A manager cannot overrule a failed engineering check.', target: 'spend' },
    { key: 'clear', role: 'ENGINEER', tab: openUnknown.length ? 'analysis' : 'decision', cand: rec?.id,
      done: !!rec && !openUnknown.length && (!rec.modification || approved(c, 'MODIFICATION', rec.id)),
      title: 'Sign off what the software cannot check',
      why: openUnknown.length ? `${openUnknown.length} checks, such as nozzle loads, are unknown. An engineer records a sign-off for each; until then the order is blocked.`
        : 'Approve the spool change so the order can include it.',
      target: openUnknown.length ? 'clearall' : 'modapprove' },
    { key: 'release', role: 'PROCUREMENT', tab: 'po', done: released, title: 'Release the order (simulated)',
      why: 'Verify the quote and terms, draft the order, then release it. The backend checks every gate first.',
      target: !approved(c, 'PROCUREMENT') ? 'procok' : !c.purchase_orders.length ? 'podraft' : 'release' },
  ]
}

/* ------------------------------------------------------------------ shared context for the views */
export interface ReviewCtx {
  c: Obj
  docs: Obj[]
  rfqs: Obj[]
  role: Role
  tab: string
  cand: string | null
  setCand: (id: string | null) => void
  go: (role: Role, tab: string, cand?: string | null) => void
  refresh: () => Promise<void>
  /** Run a backend action: busy state, toast on success or error (with the backend's reasons), then refresh. */
  run: <T>(fn: () => Promise<T>, ok?: string | ((r: T) => string)) => Promise<T | undefined>
  call: <T = any>(path: string, opts?: { method?: string; body?: unknown }) => Promise<T>
  toast: (msg: string, reasons?: string[], err?: boolean) => void
  viewDoc: (docId: string, page: number, excerpt?: string) => void
  nextStep: Step | null
}
export const Ctx = createContext<ReviewCtx | null>(null)
export function useReview(): ReviewCtx {
  const v = useContext(Ctx)
  if (!v) throw new Error('useReview outside the review page')
  return v
}
