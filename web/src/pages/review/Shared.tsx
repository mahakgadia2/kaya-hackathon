/* Shared tabs: documents, agent activity (with the audit history), and the supplier directory.
   Same endpoints as frontend/views.js (S.docs, /activity, /audit, /api/vendors). */
import { useEffect, useMemo, useState } from 'react'
import { Card, Empty, Fold, Lead, Synthetic, Table, Word } from '@/components/review/kit'
import { type Obj, type Tone, ROLE_NAME, type Role, candById, letter, useReview, verdict } from '@/lib/review'

const DOC_KIND: Record<string, string> = {
  spec: 'Specification', datasheet: 'Datasheet', drawing: 'Drawing', nameplate: 'Nameplate photo', delivery_nameplate: 'Delivered nameplate',
  npshr: 'Suction (NPSH) curve', hold_request: 'Written hold request', curve: 'Pump curve',
}

/* ------------------------------------------------------------------ documents */
export function Documents() {
  const { c, docs, viewDoc } = useReview()
  return (
    <>
      <Lead>Every document Equiva has read for this case. Open one to see its pages; every requirement and finding links back to a page here.</Lead>
      <Card title="Documents" note={`${docs.length} document${docs.length === 1 ? '' : 's'}`}>
        {docs.length ? (
          <Table head={['Document', 'Type', 'Revision', 'Pump', 'Pages', '']} rows={docs.map((d) => [
            <button type="button" className="text-left font-semibold text-teal hover:underline" onClick={() => viewDoc(d.id, 1)}>{d.title}</button>,
            DOC_KIND[d.kind] ?? String(d.kind ?? '').replaceAll('_', ' '),
            d.revision ?? '—',
            letter(candById(c, d.candidate_id)?.label) || <span className="text-slate">—</span>,
            d.pages || <span className="text-slate">image</span>,
            d.provenance === 'SYNTHETIC_DEMO' ? <Synthetic /> : <span className="text-[13px] text-slate">{d.provenance}</span>,
          ])} />
        ) : <Empty>No documents yet.</Empty>}
      </Card>
      {docs.length > 0 && (
        <Fold title="File fingerprints" note="SHA-256 of each file, so a changed document is detected">
          <Table head={['Document', 'File', 'SHA-256']} rows={docs.map((d) => [d.title, <span className="font-mono text-[12.5px]">{d.path}</span>, <span className="font-mono text-[12.5px] break-all">{d.sha256}</span>])} />
        </Fold>
      )}
    </>
  )
}

/* ------------------------------------------------------------------ agent activity */
const AGENT: Record<string, string> = {
  spec_intel: 'Document reader', submittal_review: 'Document reader (datasheets)', nameplate: 'Document reader (nameplate)',
  discovery: 'Discovery', engineering: 'Engineering verifier', modification: 'Repair planner', sourcing: 'Supplier agent',
  commercial: 'Commercial and schedule', governance: 'Governance', handoff: 'Handoff', receipt: 'Goods receipt', curve_digitizer: 'Document reader (curve)',
}
const agentName = (a: string) => AGENT[a] ?? a.replaceAll('_', ' ')
const STATUS_WORD: Record<string, [string, Tone]> = { OK: ['done', 'pass'], PARTIAL: ['partial', 'unk'], NEEDS_HUMAN: ['needs a person', 'unk'], ERROR: ['error', 'fail'], STUB: ['not available', 'neutral'] }

function howLabel(l: Obj): string {
  const s = `${l.summary ?? ''} ${l.cost_note ?? ''} ${JSON.stringify(l.detail ?? {})}`
  if (/cache/i.test(s)) return 'recorded AI answer (cached)'
  if (/FIXTURE/.test(s)) return 'fixture (no AI key)'
  if (l.model_used) return `AI: ${l.model_used}`
  return 'code, no AI'
}
const TRIGGER: Record<string, string> = {
  rfq: 'quote reply', clarification: 'answer to the clarification', hold_request: 'reply to the written-hold request',
  post_approval_change: 'change sent after approval', followup: 'reply to a reminder',
}
/** The backend's one-line summary in plain words: verdict codes, submittal counts, trigger names and ids. */
function plainSummary(s?: string | null): string {
  let t = String(s ?? '')
  if (/^cache hit$/i.test(t.trim())) return 'AI reading replayed from the recording'
  t = t.replace(/\b(DIRECT_EQUIVALENT|CONDITIONAL_EQUIVALENT|INSUFFICIENT_EVIDENCE|INCOMPATIBLE)\b/g, (m) => verdict(m).word.toLowerCase())
  t = t.replace(/\{'COMPLIES': (\d+), 'DEVIATES': (\d+), 'MISSING': (\d+)\}/, '$1 match the spec, $2 differ, $3 missing')
  t = t.replace(/\s*\((CACHED|FIXTURE|DETERMINISTIC|LIVE)\)\s*$/, '')
  t = t.replace(/^([A-Z]): (\w+)$/, (m, p, trig) => (TRIGGER[trig] ? `pump ${p}: read the ${TRIGGER[trig]}` : m))
  t = t.replace(/\bcase_\w+?_cfg_([A-Z])\b/g, 'pump $1').replace(/\bdischarge_spool\b/g, 'discharge spool')
  t = t.replace(/^([A-Z]): /, 'Pump $1: ')
  return t.charAt(0).toUpperCase() + t.slice(1)
}
const when = (t: string) => new Date(t).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })

export function Activity() {
  const { c, call } = useReview()
  const [logs, setLogs] = useState<Obj[] | null>(null)
  const [audit, setAudit] = useState<Obj[]>([])
  const [agent, setAgent] = useState<string>('')
  const [all, setAll] = useState(false)
  useEffect(() => {
    let live = true
    Promise.all([call<Obj[]>(`/api/cases/${c.id}/activity`), call<Obj[]>(`/api/cases/${c.id}/audit`).catch(() => [])])
      .then(([a, b]) => { if (live) { setLogs(a); setAudit(b) } }).catch(() => live && setLogs([]))
    return () => { live = false }
  }, [c]) // eslint-disable-line react-hooks/exhaustive-deps -- ctx.call is recreated every render; refetch when the case changes
  const sorted = useMemo(() => [...(logs ?? [])].sort((a, b) => String(b.created_at).localeCompare(String(a.created_at))), [logs])
  const agents = useMemo(() => [...new Set(sorted.map((l) => l.agent))], [sorted])
  const shown = sorted.filter((l) => !agent || l.agent === agent)
  const N = all ? shown.length : 20
  if (!logs) return <Card><p className="text-slate">Loading…</p></Card>
  return (
    <>
      <Lead>Which specialist ran, what it did and how: by plain code, or by an AI model reading language. Newest first.</Lead>
      <Card title="Agent activity" note={`${sorted.length} steps`}
        right={agents.length > 1 ? (
          <select value={agent} onChange={(e) => setAgent(e.target.value)} aria-label="Show one specialist" className="rounded-lg border border-line px-2.5 py-1.5 text-[14px]">
            <option value="">All specialists</option>
            {agents.map((a) => <option key={a} value={a}>{agentName(a)}</option>)}
          </select>
        ) : undefined}>
        {shown.length ? (
          <ol className="divide-y divide-line2">
            {shown.slice(0, N).map((l) => {
              const [sw, st] = STATUS_WORD[l.status] ?? [String(l.status).toLowerCase(), 'neutral' as Tone]
              const inj = (l.detail?.injection ?? []) as string[]
              return (
                <li key={l.id} className="grid gap-1 py-3 sm:grid-cols-[90px_1fr] sm:gap-4">
                  <span className="text-[13px] text-slate tabular-nums">{when(l.created_at)}</span>
                  <div>
                    <p className="text-[14.5px]"><b>{agentName(l.agent)}</b> <span className="font-mono text-[12.5px] text-slate">{l.tool}</span></p>
                    <p className="text-[14.5px] leading-snug text-ink" title={l.summary}>{plainSummary(l.summary)}</p>
                    {inj.length > 0 && <p className="mt-1 text-[13.5px] text-fail">Text addressed to automated systems was found and ignored.</p>}
                    <p className="mt-0.5 flex flex-wrap gap-x-3 text-[13px] text-slate">
                      {st !== 'pass' && <Word tone={st}>{sw}</Word>}
                      <span>{howLabel(l)}</span>
                      {l.latency_ms != null && <span>{Math.round(l.latency_ms)} ms</span>}
                      {l.input_tokens != null && <span>{l.input_tokens} / {l.output_tokens} tokens</span>}
                    </p>
                  </div>
                </li>
              )
            })}
          </ol>
        ) : <Empty>Nothing has run yet.</Empty>}
        {shown.length > N && <button type="button" onClick={() => setAll(true)} className="mt-2 text-[14px] font-semibold text-teal hover:underline">Show all {shown.length} steps</button>}
      </Card>
      <Fold title="Audit history" note={`${audit.length} entries: who did what, with the full detail`}>
        {audit.length ? (
          <Table head={['When', 'Who', 'Action', 'Detail']} rows={audit.map((a) => [
            <span className="text-[13px] tabular-nums">{when(a.created_at)}</span>,
            <>{a.actor}<div className="text-[13px] text-slate">{ROLE_NAME[a.role as Role] ?? a.role}</div></>,
            String(a.action ?? '').replaceAll('_', ' '),
            <details><summary className="cursor-pointer text-[13px] text-teal">show</summary><pre className="mt-1 max-w-[560px] overflow-x-auto text-[12px] whitespace-pre-wrap">{JSON.stringify(a.detail, null, 1)}</pre></details>,
          ])} />
        ) : <Empty>No audit entries yet.</Empty>}
      </Fold>
    </>
  )
}

/* ------------------------------------------------------------------ supplier directory */
export function Vendors() {
  const { call } = useReview()
  const [vs, setVs] = useState<Obj[] | null>(null)
  useEffect(() => { call<Obj[]>('/api/vendors').then(setVs).catch(() => setVs([])) }, []) // eslint-disable-line react-hooks/exhaustive-deps
  if (!vs) return <Card><p className="text-slate">Loading…</p></Card>
  return (
    <>
      <Lead>The suppliers Equiva may contact. Contact details are never guessed; the synthetic suppliers use the reserved .demo.invalid domain and live e-mail is switched off.</Lead>
      <Card title={<span className="flex items-center gap-2">Suppliers <Synthetic /></span>}>
        {vs.length ? (
          <Table head={['Supplier', 'Role', 'Contact', 'Area', 'Authorised for', 'Checked?']} rows={vs.map((v) => [
            <><b>{v.name}</b>{v.website && <div className="text-[13px] text-slate">{v.website}</div>}</>,
            String(v.role ?? '').replaceAll('_', ' '),
            <span className="font-mono text-[13px]">{v.contact_email || '—'}</span>,
            <span className="text-[13.5px]">{(v.service_area ?? []).join(', ')}</span>,
            <span className="text-[13.5px]">{(v.authorised_for ?? []).join(', ')}</span>,
            v.verification_status === 'UNVERIFIED' ? <Word tone="unk">Not verified</Word> : <Word tone="pass">{String(v.verification_status ?? '').replaceAll('_', ' ').toLowerCase()}</Word>,
          ])} />
        ) : <Empty>No suppliers on file.</Empty>}
      </Card>
      <PublicVendors />
    </>
  )
}

/* T4: real manufacturers from cited public pages (GET /api/vendors/public). Discovery leads only. */
export function PublicVendors({ equipmentClass, limit }: { equipmentClass?: string; limit?: number }) {
  const { call } = useReview()
  const [cls, setCls] = useState(equipmentClass ?? 'centrifugal_pump')
  const [vs, setVs] = useState<Obj[] | null>(null)
  useEffect(() => { call<Obj[]>(`/api/vendors/public?equipment_class=${cls}`).then(setVs).catch(() => setVs([])) }, [cls]) // eslint-disable-line react-hooks/exhaustive-deps
  const rows = (vs ?? []).slice(0, limit ?? 99)
  return (
    <Card title="Real manufacturers, from their own websites"
      note="Discovery leads, not suppliers: each company is real, with a page on its own site and a sentence quoted from it. Nothing here is a price, a lead time or a qualification, and none of them has been contacted. Pre-qualification with evidence comes before any quote request."
      right={!equipmentClass && (
        <div className="flex rounded-lg border border-line p-0.5 text-[13.5px]">
          {[['centrifugal_pump', 'Pumps'], ['lv_switchgear', 'Switchgear']].map(([k, l]) => (
            <button key={k} type="button" onClick={() => setCls(k)} className={`rounded-md px-3 py-1 font-semibold ${cls === k ? 'bg-teal text-white' : 'text-ink2'}`}>{l}</button>
          ))}
        </div>
      )}>
      {!vs ? <p className="text-slate">Loading…</p> : rows.length ? (
        <Table head={['#', 'Company', 'What its own page says', 'Checked']} rows={rows.map((v) => [
          v.rank,
          <><a className="font-bold text-teal hover:underline" href={v.url} target="_blank" rel="noreferrer">{v.name}</a>
            <div className="text-[12.5px] text-slate">{String(v.role).replaceAll('_', ' ')}</div></>,
          <span className="text-[14px] text-ink2">“{v.quote}”{v.note && <div className="mt-0.5 text-[12.5px] text-slate">{v.note}</div>}</span>,
          v.quote_check === 'script' ? <Word tone="pass">Quote found on the page</Word> : <Word tone="unk">Read by hand (site blocks scripts)</Word>,
        ])} />
      ) : <Empty>No public companies recorded for this equipment class.</Empty>}
      <p className="mt-2 text-[12.5px] text-slate">Retrieved 8 Dec 2026. Ranked only by the words in each quote (e.g. “chilled water”, “data centre”, “low voltage switchgear”). Being listed is not an endorsement.</p>
    </Card>
  )
}
