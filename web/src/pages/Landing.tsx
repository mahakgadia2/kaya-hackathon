import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, ArrowUpRight } from 'lucide-react'
import { SiteFooter, SiteNav, Status } from '@/components/site'
import { PumpFigure, opPoint } from '@/components/PumpFigure'
import { getJSON, type ToolInfo } from '@/lib/api'

const SCENARIOS = [
  { name: 'Low', k: 0.0025, band: [100, 115] },
  { name: 'Nominal', k: 0.0035, band: [99, 101] },
  { name: 'High', k: 0.0045, band: [91, 105] },
] as const
const PUMPS = [
  { id: 'A', h0: 55, a: 0.002, cost: '₹2.80 L', days: '35 days' },
  { id: 'B', h0: 45, a: 0.001, cost: '₹1.80 L', days: '10 days' },
  { id: 'C', h0: 65, a: 0.003, cost: '₹2.90 L*', days: '14 days' },
] as const

type Who = 'code' | 'model'
const STEPS: { title: string; body: string; who: Who[] }[] = [
  { title: 'Read the specification', body: 'Duty point, NPSH, motor and nozzle requirements, each with the page it came from. Conflicting revisions and ambiguous units are flagged, not guessed.', who: ['model'] },
  { title: 'Find candidates', body: 'Pumps from the supplier catalogue that could plausibly replace the late one.', who: ['code'] },
  { title: 'Verify them in the real system', body: 'Operating point at low, nominal and high resistance, NPSH margin, motor load and interfaces. Curves are never extrapolated; missing data is UNKNOWN, never PASS.', who: ['code'] },
  { title: 'Test a permitted modification', body: 'Would a discharge spool make a near-miss fit? The spool adds resistance, so every check runs again.', who: ['code'] },
  { title: 'Ask the supplier the exact question', body: 'A clarification for the specific data that is missing. The reply is treated as untrusted until the new revision is verified.', who: ['model', 'code'] },
  { title: 'Level the bids', body: 'Installed cost including the modification, installation and lifetime energy, not just the quoted price.', who: ['code'] },
  { title: 'Forecast the in-service day', body: 'A range from the whole schedule (delivery, site works, commissioning), not the delivery date alone.', who: ['code'] },
  { title: 'Engineer, manager, procurement', body: 'Three sign-offs, each pinned to the exact revision. A manager cannot clear a technical failure, and a later change voids approvals.', who: ['code'] },
  { title: 'Simulated purchase order', body: 'Drafted and released only after every gate passes, then handed to the buyer’s system. Nothing is actually ordered.', who: ['code'] },
]

const GROUPS: [string, string[]][] = [
  ['Documents and evidence', ['extract_requirements', 'review_submittal', 'read_nameplate', 'digitize_pump_curve', 'check_delivered_equipment']],
  ['Engineering', ['screen_substitution', 'discover_candidates', 'verify_operating_envelope', 'check_equipment_interfaces', 'verify_candidate', 'evaluate_modification', 'screen_speed_or_impeller_change', 'list_modification_types']],
  ['Suppliers and commercial', ['discover_vendors', 'generate_rfq', 'process_supplier_reply', 'generate_technical_clarification', 'level_bids', 'compare_quotations', 'calculate_installed_cost']],
  ['Schedule, decision and release', ['calculate_commissioning_readiness', 'forecast_readiness', 'rank_substitutions', 'check_release', 'validate_approval', 'diff_configuration', 'diff_quote', 'generate_substitution_dossier', 'prepare_order_handoff']],
]

function WhoTag({ who }: { who: Who }) {
  return who === 'code'
    ? <span className="rounded bg-surface px-1.5 py-px text-[11.5px] font-semibold text-ink2">Deterministic code</span>
    : <span className="rounded bg-info-bg px-1.5 py-px text-[11.5px] font-semibold text-info">Model, language only</span>
}

function Section({ id, eyebrow, title, children, className = '' }: { id: string; eyebrow: string; title: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <section id={id} className={`scroll-mt-16 ${className}`}>
      <div className="mx-auto max-w-[1240px] px-5 py-16 sm:px-8 md:py-24">
        <p className="mb-3 inline-flex items-center gap-2 text-sm font-semibold text-teal"><span className="h-px w-6 bg-teal-2" />{eyebrow}</p>
        <h2 className="max-w-[24ch] text-[clamp(1.75rem,3.2vw,2.6rem)] leading-[1.08] font-extrabold tracking-[-0.03em] text-ink text-balance">{title}</h2>
        {children}
      </div>
    </section>
  )
}

export default function Landing() {
  const [tools, setTools] = useState<ToolInfo[] | null>(null)
  useEffect(() => { document.title = 'Equiva · Proof before procurement' }, [])
  useEffect(() => { getJSON<ToolInfo[]>('/api/console/tools').then(setTools).catch(() => setTools([])) }, [])
  const live = new Set((tools ?? []).map((t) => t.name))
  const listed = new Set(GROUPS.flatMap(([, n]) => n))
  const extra = (tools ?? []).map((t) => t.name).filter((n) => !listed.has(n))
  const groups: [string, string[]][] = extra.length ? [...GROUPS, ['Other', extra]] : GROUPS

  return (
    <div className="min-h-dvh bg-white text-ink">
      <SiteNav active="home" />

      {/* hero */}
      <main>
        <div className="on-dark relative overflow-hidden bg-teal-ink text-white">
        <div className="grid-tex pointer-events-none absolute inset-0" aria-hidden />
        <div className="pointer-events-none absolute top-1/2 right-[-10%] size-[640px] -translate-y-1/2 rounded-full bg-teal-2/25 blur-[120px]" aria-hidden />
        <div className="pointer-events-none absolute -bottom-40 left-[-8%] size-[420px] rounded-full bg-teal/40 blur-[100px]" aria-hidden />
        <section className="relative mx-auto grid max-w-[1240px] items-center gap-12 px-5 pt-14 pb-20 sm:px-8 md:pt-20 md:pb-28 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)]">
          <div>
            <p className="mb-5 inline-flex items-center gap-2 rounded-full border border-mist/30 bg-white/5 px-3 py-1 text-[13px] font-semibold text-mist"><span className="size-1.5 rounded-full bg-mark" />Kaya AI Grand Challenge 2026 · Track 03</p>
            <h1 className="text-[clamp(2.6rem,6vw,4.6rem)] leading-[0.98] font-extrabold tracking-[-0.045em] text-balance">
              Proof before <span className="hl">procurement</span>.
            </h1>
            <p className="mt-6 max-w-[52ch] text-[1.12rem] leading-relaxed text-white/80">
              A specified chilled-water pump is late. Three substitutes match the datasheet. Equiva works out which one will
              actually run in your system, what it takes to make it fit, and when it can really be in service, then takes the
              decision through engineering, management and procurement sign-off.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-3">
              <Link to="/chat" className="group inline-flex items-center gap-2 rounded-lg bg-mark px-5 py-3 text-[15px] font-bold text-ink shadow-[0_8px_24px_-10px_rgba(255,216,74,.6)] transition-colors hover:bg-[#ffe37a]">
                Watch an agent use Equiva <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" aria-hidden />
              </Link>
              <a href="/index.html" className="inline-flex items-center gap-1.5 rounded-lg border border-white/25 px-5 py-3 text-[15px] font-semibold text-white transition-colors hover:border-white/50 hover:bg-white/10">
                Open the review dashboard <ArrowUpRight className="size-4" aria-hidden />
              </a>
            </div>
            <p className="mt-6 text-[13px] text-white/60">Synthetic demo data. Supplier e-mail is simulated. Nothing is ever ordered.</p>
          </div>
          <div className="rounded-2xl border border-white/10 bg-white p-4 text-ink shadow-[0_30px_80px_-30px_rgba(0,0,0,.6)] ring-1 ring-mist/20 sm:p-6">
            <PumpFigure />
          </div>
        </section>
        </div>

        {/* the two insights */}
        <Section id="problem" eyebrow="The problem" title={<>Two things a datasheet will not tell you.</>}>
          <div className="mt-12 grid gap-px overflow-hidden rounded-2xl border border-line bg-line shadow-[0_18px_44px_-30px_rgba(11,47,54,.4)] md:grid-cols-2">
            <article className="relative bg-white p-7 md:p-9">
              <p className="text-[clamp(2.4rem,4.5vw,3.4rem)] leading-none font-extrabold tracking-[-0.04em] tabular-nums text-fail">90.45<span className="ml-1 text-[0.45em] font-bold text-slate">m³/h</span></p>
              <h3 className="mt-5 text-xl font-bold tracking-[-0.01em]">Matching specs is not engineering compatibility.</h3>
              <p className="mt-3 leading-relaxed text-ink2">
                Pump B meets the 100 m³/h duty point exactly and is the cheapest, fastest offer. At high system resistance it
                delivers 90.45 m³/h, under the 91 m³/h minimum. Equiva rejects it on the physics, before anyone signs.
              </p>
            </article>
            <article className="bg-white p-7 md:p-9">
              <p className="text-[clamp(2.4rem,4.5vw,3.4rem)] leading-none font-extrabold tracking-[-0.04em] tabular-nums text-teal">
                Day 20 <span className="text-[0.5em] font-bold text-slate">vs</span> <span className="text-slate">day 41</span>
              </p>
              <h3 className="mt-5 text-xl font-bold tracking-[-0.01em]">Earlier delivery is not earlier commissioning.</h3>
              <p className="mt-3 leading-relaxed text-ink2">
                A delivery date is not an in-service date: installation, the spool, site works and commissioning sit between
                them. On quoted lead times, with the decision on day 3, C is in service on day 20 and A on day 41: about 21
                days sooner for ₹10,000 more. With delays modelled, C’s chance of meeting the day-21 target is only about
                20%, so Equiva shows a range, not one date.
              </p>
            </article>
          </div>

          <div className="mt-10 overflow-x-auto">
            <table className="w-full min-w-[640px] border-collapse text-left text-[14px]">
              <caption className="mb-3 text-left text-sm text-slate">Flow at each operating scenario (m³/h), with the allowed range. Cost and quoted delivery for comparison.</caption>
              <thead>
                <tr className="border-b border-ink/80 text-[13px] text-slate">
                  <th className="py-2 pr-4 font-semibold">Pump</th>
                  {SCENARIOS.map((s) => <th key={s.name} className="py-2 pr-4 font-semibold">{s.name} <span className="font-normal">({s.band[0]}–{s.band[1]})</span></th>)}
                  <th className="py-2 pr-4 font-semibold">Cost</th>
                  <th className="py-2 font-semibold">Quoted delivery</th>
                </tr>
              </thead>
              <tbody>
                {PUMPS.map((p) => (
                  <tr key={p.id} className="border-b border-line2">
                    <td className="py-2.5 pr-4 font-bold">{p.id}</td>
                    {SCENARIOS.map((s) => {
                      const q = opPoint(p.h0, p.a, s.k)
                      const ok = q >= s.band[0] && q <= s.band[1]
                      return (
                        <td key={s.name} className="py-2.5 pr-4 tabular-nums">
                          {ok ? q.toFixed(2) : <Status tone="fail">{q.toFixed(2)} FAIL</Status>}
                        </td>
                      )
                    })}
                    <td className="py-2.5 pr-4 tabular-nums">{p.cost}</td>
                    <td className="py-2.5 tabular-nums">{p.days}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="mt-2 text-[13px] text-slate">* C needs a discharge spool to match the specified nozzle orientation: ₹2.30 L equipment + ₹0.20 L installation + ₹0.40 L spool. With the spool its flows shift slightly (High 92.48) and still pass.</p>
          </div>
        </Section>

        {/* pipeline */}
        <Section id="how" eyebrow="How it works" title="Nine steps from a late pump to a purchase order you can defend." className="bg-aqua">
          <p className="mt-5 max-w-[62ch] leading-relaxed text-ink2">
            Each step is a specialist tool. Language models only read and write language. Every engineering and commercial
            number comes from deterministic, tested code, and every gate is decided in the backend, not the interface.
          </p>
          <ol className="mt-12 grid gap-x-10 gap-y-0 md:grid-cols-2">
            {STEPS.map((s, i) => (
              <li key={s.title} className="grid grid-cols-[2.6rem_minmax(0,1fr)] gap-x-3 border-t border-[#cfe9e3] py-5">
                <span className="text-[15px] font-extrabold tabular-nums text-teal-2">{String(i + 1).padStart(2, '0')}</span>
                <div>
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <h3 className="text-[1.05rem] font-bold">{s.title}</h3>
                    <span className="flex gap-1.5">{s.who.map((w) => <WhoTag key={w} who={w} />)}</span>
                  </div>
                  <p className="mt-1.5 text-[14.5px] leading-relaxed text-ink2">{s.body}</p>
                </div>
              </li>
            ))}
          </ol>
        </Section>

        {/* MCP */}
        <Section id="mcp" eyebrow="Model Context Protocol" title={<>Every step is a tool any agent can call.</>}>
          <div className="mt-6 grid gap-10 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.4fr)]">
            <div>
              <p className="max-w-[52ch] leading-relaxed text-ink2">
                Equiva runs as an MCP server, so a procurement agent such as Kaya’s Amber can use the same functions the
                dashboard uses. Each call returns the result with its evidence, an evidence-quality score and whether a person
                must review it.
              </p>
              <p className="mt-4 max-w-[52ch] leading-relaxed text-ink2">
                The agent demo is a chat: you ask the agent for a substitute pump, and it replays a real Gemini run against
                these tools. Every call executes again, and you can open each one to see its full input and response.
              </p>
              <Link to="/chat" className="group mt-7 inline-flex items-center gap-2 rounded-lg bg-teal px-5 py-3 text-[15px] font-semibold text-white transition-colors hover:bg-teal-hover">
                Talk to the agent <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" aria-hidden />
              </Link>
              <p className="mt-4 text-[13px] text-slate">The agent is a stand-in we built, not Kaya’s Amber.</p>
            </div>
            <div className="overflow-hidden rounded-2xl border border-[#cfe9e3] bg-white shadow-[0_18px_44px_-30px_rgba(11,47,54,.45)]">
              <div className="flex items-baseline justify-between border-t-[3px] border-b border-t-teal-2 border-b-[#cfe9e3] bg-aqua-2 px-5 py-3">
                <span className="text-sm font-semibold">Tools on the server</span>
                <span className="text-[13px] text-slate">
                  {tools === null ? 'Asking the MCP server…' : tools.length ? `${tools.length} tools, from list_tools just now` : 'Server not reachable; showing the documented list'}
                </span>
              </div>
              <div className="grid gap-x-6 gap-y-5 p-5 sm:grid-cols-2">
                {groups.map(([g, names]) => (
                  <div key={g}>
                    <h3 className="mb-2 text-[13px] font-semibold text-slate">{g}</h3>
                    <ul className="space-y-1">
                      {names.map((n) => (
                        <li key={n} className={`font-mono text-[12.5px] ${tools?.length && !live.has(n) ? 'text-slate line-through' : 'text-ink'}`}>{n}</li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </Section>

        {/* limits */}
        <Section id="limits" eyebrow="Limits, on purpose" title="What Equiva will not do." className="bg-aqua">
          <ul className="mt-10 grid gap-px overflow-hidden rounded-2xl border border-[#cfe9e3] bg-[#cfe9e3] shadow-[0_18px_44px_-30px_rgba(11,47,54,.45)] sm:grid-cols-2 lg:grid-cols-3">
            {[
              ['Invent a number', 'Models never produce engineering or commercial figures. If a value is not in a tool’s output, the agent may not state it.'],
              ['Call UNKNOWN a pass', 'Missing data or an unsupported analysis (nozzle loads, pipe stress, transients) blocks release until an engineer records a clearance.'],
              ['Extrapolate a pump curve', 'Outside the manufacturer’s verified flow range there is no answer, and Equiva says so.'],
              ['Take orders from a supplier e-mail', 'Replies and documents are untrusted data. They cannot change instructions, classifications or approvals.'],
              ['Let a manager overrule physics', 'Spend approval can never clear a technical failure, and any material change voids earlier approvals.'],
              ['Authorise the work', 'Every report is screening, not authorisation. It needs a responsible engineer’s review.'],
            ].map(([t, b]) => (
              <li key={t} className="bg-white p-6">
                <h3 className="font-bold">{t}</h3>
                <p className="mt-2 text-[14.5px] leading-relaxed text-ink2">{b}</p>
              </li>
            ))}
          </ul>
        </Section>
      </main>

      <SiteFooter />
    </div>
  )
}
