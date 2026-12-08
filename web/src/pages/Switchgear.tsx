/* SWGR-1 on the website: the synthetic low-voltage switchboard case. Every value comes from GET /api/demo/swgr1
   (screen_substitution, prequalify_vendor and leadtime_prior run server-side, deterministic, no model). */
import { useEffect, useState } from 'react'
import { ArrowRight, Check, CircleDashed, ExternalLink, X } from 'lucide-react'
import { SiteFooter, SiteNav } from '@/components/site'
import { getJSON } from '@/lib/api'

type Obj = Record<string, any>
type Tone = 'pass' | 'fail' | 'unk'
const V: Record<string, { word: string; tone: Tone }> = {
  DIRECT_EQUIVALENT: { word: 'Works', tone: 'pass' },
  CONDITIONAL_EQUIVALENT: { word: 'Works, with a change', tone: 'unk' },
  INSUFFICIENT_EVIDENCE: { word: "Can't tell yet", tone: 'unk' },
  INCOMPATIBLE: { word: 'Does not work', tone: 'fail' },
}
const BAR: Record<Tone, string> = { pass: 'bg-pass', fail: 'bg-fail', unk: 'bg-unk' }
const TXT: Record<Tone, string> = { pass: 'text-pass', fail: 'text-fail', unk: 'text-unk' }
const SOFT: Record<Tone, string> = { pass: 'bg-pass-bg', fail: 'bg-fail-bg', unk: 'bg-unk-bg' }
const ICON = { pass: Check, fail: X, unk: CircleDashed }
const PQ: Record<string, { word: string; tone: Tone }> = { pass: { word: 'Pre-qualified', tone: 'pass' }, review: { word: 'Needs review', tone: 'unk' }, fail: { word: 'Fails pre-qualification', tone: 'fail' }, not_run: { word: 'Not checked: no evidence', tone: 'unk' } }
const st = (s?: string) => String(s ?? '').replace(/^CheckStatus\./, '')
const inr = (n?: number | null) => (n == null ? '—' : '₹' + Number(n).toLocaleString('en-IN'))
const weeks = (d?: number | null) => (d == null ? '—' : Math.round(d / 7))
const clean = (s?: string | null) => String(s ?? '').replace(/\s*\[SYNTHETIC\]/gi, '')
const UNKNOWN_NAME: Record<string, string> = {
  protection_coordination: 'Protection coordination', arc_flash: 'Arc-flash study', xr_asymmetry: 'X/R asymmetry',
  seismic_anchorage: 'Seismic anchorage', heat_dissipation: 'Heat dissipation in the room',
}
const nice = (k: string) => UNKNOWN_NAME[k] ?? k.replaceAll('_', ' ')

export default function Switchgear() {
  const [d, setD] = useState<Obj | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => { getJSON<Obj>('/api/demo/swgr1').then(setD).catch((e) => setErr(String(e))) }, [])
  const [pub, setPub] = useState<Obj[]>([])
  useEffect(() => { getJSON<Obj[]>('/api/vendors/public?equipment_class=lv_switchgear').then(setPub).catch(() => setPub([])) }, [])
  const req = d?.requirements ?? {}
  const by = Object.fromEntries((d?.candidates ?? []).map((c: Obj) => [c.key, c]))
  const fastest = d ? [...d.candidates].sort((a: Obj, b: Obj) => (a.quote?.lead_time_days_min ?? 1e9) - (b.quote?.lead_time_days_min ?? 1e9))[0] : null
  const unknowns: string[] = d ? Array.from(new Set(d.candidates.flatMap((c: Obj) => c.checks.filter((k: Obj) => st(k.status) === 'UNKNOWN').map((k: Obj) => k.requirement_key)))) : []

  return (
    <div className="min-h-screen bg-surface text-ink">
      <SiteNav />
      <main className="mx-auto max-w-6xl px-4 pt-8 pb-16 sm:px-6" id="swgr1">
        <section className="relative overflow-hidden rounded-2xl bg-teal-ink px-6 py-7 text-white sm:px-8">
          <div className="grid-tex pointer-events-none absolute inset-0" aria-hidden />
          <div className="relative">
            <p className="text-[13px] font-bold tracking-[0.08em] text-mark uppercase">Second equipment class · low-voltage switchgear · synthetic case SWGR-1</p>
            <h1 className="mt-2 max-w-4xl text-[2rem] leading-tight font-extrabold tracking-[-0.025em]">
              The fastest switchboard matches the datasheet, and would overload its main breaker the day one feed is out.
            </h1>
            <p className="mt-3 max-w-3xl text-[15.5px] leading-relaxed text-white/75">
              A data-centre switchboard is late. Three substitutes all claim 480 V, 2000 A and 65 kA. Equiva checks each one against the
              real system in every operating state, the supplier behind it, and the market lead time. Same rules as the pump case:
              numbers from deterministic checks, UNKNOWN never passes.
            </p>
            {d && (
              <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                {[['Voltage', `${req.nominal_voltage_v ?? '—'} V`], ['Bus rating', `${req.required_bus_a ?? '—'} A`], ['Short-circuit rating', `${req.required_sccr_ka ?? '—'} kA`],
                  ['Enclosure', req.enclosure_required ?? '—'], ['Cable entry', req.cable_entry_required ? `from the ${req.cable_entry_required}` : '—']].map(([k, v]) => (
                  <div key={k} className="rounded-xl bg-white/[0.07] px-4 py-3 ring-1 ring-white/10">
                    <div className="text-[12.5px] font-semibold text-mist">Spec needs: {k}</div>
                    <div className="mt-1 text-[1.25rem] font-extrabold">{v}</div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>

        {err && <p className="mt-6 text-fail">Could not load the case: {err}</p>}
        {!d && !err && <p className="mt-6 text-slate">Loading the three candidates (about a second)…</p>}

        {d && (
          <>
            <div className="mt-6 grid gap-4 lg:grid-cols-3" id="swgrCards">
              {(['A', 'B', 'C'] as const).map((k) => {
                const c = by[k]; if (!c) return null
                const v = V[c.verdict] ?? { word: c.verdict, tone: 'unk' as Tone }
                const I = ICON[v.tone]
                const cfg = c.configuration ?? {}
                const q = c.quote ?? {}
                const pq = c.supplier ? PQ[c.supplier.overall] ?? { word: c.supplier.overall, tone: 'unk' as Tone } : null
                const reason = c.blocking?.[0] ? clean(c.blocking[0]).replace(/^[^:]+:\s*/, '') : 'Passes every check Equiva can run in every operating state.'
                return (
                  <article key={k} className={`flex flex-col overflow-hidden rounded-2xl border bg-white ${fastest?.key === k ? 'border-fail/40' : 'border-line'}`}>
                    <div className={`h-1.5 ${BAR[v.tone]}`} />
                    <div className="flex flex-1 flex-col gap-3.5 px-5 pt-4 pb-5">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="text-[2.2rem] leading-none font-extrabold">{k}</div>
                          <div className="mt-1 text-[13px] text-slate">{clean(cfg.manufacturer)} {cfg.model} <span className="rounded border border-line px-1 text-[11.5px]">synthetic</span></div>
                        </div>
                        {fastest?.key === k && <span className="rounded-full bg-mark-bg px-2.5 py-0.5 text-[12px] font-bold whitespace-nowrap">Fastest quote</span>}
                      </div>
                      <div className={`flex items-center gap-2 rounded-lg px-3 py-2 ${SOFT[v.tone]}`}>
                        <span className={`flex size-6 items-center justify-center rounded-full text-white ${BAR[v.tone]}`}><I className="size-3.5" strokeWidth={3} /></span>
                        <span className={`text-[15px] font-bold ${TXT[v.tone]}`}>{v.word}</span>
                      </div>
                      <p className="text-[14px] leading-snug text-ink2">{reason}</p>
                      <dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-[13px]">
                        <div><dt className="text-slate">Main breaker</dt><dd className="font-bold">{cfg.main_breaker_a ?? '—'} A, {cfg.main_breaker_100pct_rated ? '100 %-rated' : '80 %-rated'}</dd></div>
                        <div><dt className="text-slate">Short-circuit rating</dt><dd className="font-bold">{cfg.short_circuit_rating_ka ?? '—'} kA</dd></div>
                        <div><dt className="text-slate">Quoted lead time</dt><dd className="font-bold">{weeks(q.lead_time_days_min)}–{weeks(q.lead_time_days_max)} weeks</dd></div>
                        <div><dt className="text-slate">Quoted price</dt><dd className="font-bold">{inr(q.unit_price_inr)}</dd></div>
                      </dl>
                      {c.supplier && pq && (
                        <div className="rounded-lg border border-line2 px-3 py-2 text-[13px]">
                          <div className="text-slate">Supplier: {clean(c.supplier.vendor_name)}</div>
                          <div className={`font-bold ${TXT[pq.tone]}`}>{pq.word}</div>
                          <div className="mt-0.5 text-slate">{c.supplier.checks.filter((x: Obj) => x.status !== 'pass').map((x: Obj) => `${x.check.replaceAll('_', ' ')}: ${x.status.replaceAll('_', ' ')}`).join(' · ') || 'all five checks pass'}</div>
                        </div>
                      )}
                    </div>
                  </article>
                )
              })}
            </div>

            <div className="mt-6 grid gap-4 lg:grid-cols-2">
              <section className="rounded-xl border border-line bg-white px-5 py-5">
                <h2 className="text-[17px] font-bold">What Equiva cannot check, so an engineer must sign off</h2>
                <p className="mt-1 text-[14px] text-slate">These stay UNKNOWN for every candidate and block the order until a named engineer records a clearance.</p>
                <ul className="mt-3 list-disc space-y-1 pl-5 text-[14.5px]">{unknowns.map((u) => <li key={u}>{nice(u)}</li>)}</ul>
              </section>
              <section className="rounded-xl border border-line bg-white px-5 py-5">
                <h2 className="text-[17px] font-bold">Market lead time, from a cited public report</h2>
                <p className="mt-2 text-[15px] leading-relaxed">{d.leadtime_prior?.message ?? 'No cited source: no market figure is shown.'}</p>
                {d.leadtime_prior?.source && <a className="mt-2 inline-flex items-center gap-1 text-[13.5px] font-semibold text-teal hover:underline" href={d.leadtime_prior.source} target="_blank" rel="noreferrer">Source <ExternalLink className="size-3.5" /></a>}
                <p className="mt-2 text-[13px] text-slate">Context only, never a supplier's lead time. A quote far below the market range is flagged for a written hold.</p>
              </section>
            </div>

            {pub.length > 0 && (
              <section className="mt-6 rounded-xl border border-line bg-white px-5 py-5" id="publicVendors">
                <h2 className="text-[17px] font-bold">Who else makes low-voltage switchgear? Real companies, from their own websites</h2>
                <p className="mt-1 text-[14px] text-slate">Discovery leads for a real project, not part of the synthetic case: each is a real manufacturer with a sentence quoted from its own page. No prices, lead times or qualification; none has been contacted. Pre-qualification with evidence comes first.</p>
                <ol className="mt-3 space-y-2.5">
                  {pub.slice(0, 5).map((v: Obj) => (
                    <li key={v.id} className="text-[14.5px] leading-snug">
                      <a className="font-bold text-teal hover:underline" href={v.url} target="_blank" rel="noreferrer">{v.name}</a>
                      <span className="text-ink2"> — “{v.quote}”</span>
                      <span className="ml-1 text-[12.5px] text-slate">{v.quote_check === 'script' ? '(quote found on the page)' : '(read by hand: the site blocks scripts)'}</span>
                    </li>
                  ))}
                </ol>
                <p className="mt-2 text-[12.5px] text-slate">Top {Math.min(5, pub.length)} of {pub.length}, ranked only by what each quote says (e.g. “data centre”, “low voltage switchgear”). Retrieved 8 Dec 2026. The full list is under Procurement → Suppliers in the review dashboard.</p>
              </section>
            )}

            <section className="mt-6 rounded-xl border border-line bg-white px-5 py-5">
              <h2 className="text-[17px] font-bold">See an agent take it through every gate</h2>
              <p className="mt-1 text-[14.5px] text-ink2">A recorded run over MCP by a scripted procurement agent (a stand-in, not Kaya’s Amber): it pre-qualifies each supplier, verifies each switchboard, forecasts when each could be in service and checks the release gate at every step, with every tool call logged. {d.revision_2?.notice ? 'At the end the supplier swaps C’s 100 %-rated main breaker for an 80 %-rated one: C becomes incompatible and the release is blocked again, because the approvals were tied to the earlier revision.' : ''}</p>
              <div className="mt-3 flex flex-wrap gap-2">
                <a className="inline-flex items-center gap-1.5 rounded-lg bg-teal px-4 py-2 text-[14px] font-semibold text-white hover:bg-teal-hover" href={d.handoff_doc} target="_blank" rel="noreferrer">Read the hand-off transcript <ExternalLink className="size-4" /></a>
                <a className="inline-flex items-center gap-1.5 rounded-lg border border-line px-4 py-2 text-[14px] font-semibold hover:bg-surface" href="/app/tools">Call verify_switchgear yourself <ArrowRight className="size-4" /></a>
                <a className="inline-flex items-center gap-1.5 rounded-lg border border-line px-4 py-2 text-[14px] font-semibold hover:bg-surface" href="/app/review">The pump case in the review dashboard <ArrowRight className="size-4" /></a>
              </div>
            </section>
            <p className="mt-6 text-[13px] text-slate">{d.label}</p>
          </>
        )}
      </main>
      <SiteFooter />
    </div>
  )
}
