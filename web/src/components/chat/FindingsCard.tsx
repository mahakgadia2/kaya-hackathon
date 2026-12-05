import { useState } from 'react'
import { ChevronDown, ChevronRight, Square } from 'lucide-react'
import type { Brief, BriefCandidate } from '@/lib/api'
import type { Tone } from '@/lib/format'
import { Status, Tag } from '@/components/site'
import { ChecksList, Pre } from '@/components/console/ResponseView'

/* The agent's final message: what Equiva's tools returned in this run, laid out for a buyer. Every value shown comes
   from a tool output (console.brief); nothing is added up or estimated here, so a missing value says "not known". */

const VERDICT: Record<string, { tone: Tone; word: string }> = {
  DIRECT_EQUIVALENT: { tone: 'pass', word: 'Direct equivalent' },
  CONDITIONAL_EQUIVALENT: { tone: 'unk', word: 'Conditional equivalent' },
  INSUFFICIENT_EVIDENCE: { tone: 'unk', word: 'Not enough evidence' },
  INCOMPATIBLE: { tone: 'fail', word: 'Incompatible' },
}
const verdict = (c?: string | null) => VERDICT[c ?? ''] ?? { tone: 'neutral' as Tone, word: c ? c.replaceAll('_', ' ').toLowerCase() : 'not verified' }
const letter = (id?: string | null) => (id ?? '').replace(/^cfg_/, '')
const cleanName = (n?: string | null) => (n ?? '').replace(/\s*\[SYNTHETIC\]/i, '')
const inr = (v?: number | null) => (v == null ? null : '₹' + v.toLocaleString('en-IN'))
const day = (v?: number | null) => (v == null ? '—' : Number.isInteger(v) ? String(v) : v.toFixed(1))
const pct = (p?: number | null) => (p == null ? '—' : `${Math.round(p * 100)}%`)

function Tile({ label, value, sub, muted }: { label: string; value: string; sub?: React.ReactNode; muted?: boolean }) {
  return (
    <div className="bg-white px-5 py-4">
      <div className="text-[12.5px] font-semibold text-slate">{label}</div>
      <div className={`mt-1 text-[1.7rem] leading-none font-extrabold tracking-[-0.035em] tabular-nums ${muted ? 'text-slate' : 'text-ink'}`}>{value}</div>
      {sub && <div className="mt-2 text-[12.5px] leading-snug text-ink2">{sub}</div>}
    </div>
  )
}

function why(c: BriefCandidate, isTop: boolean): string {
  if (c.fails.length) {
    const f = c.fails[0]
    const more = c.fails.length > 1 ? ` (+${c.fails.length - 1} more)` : ''
    return `${f.what}${f.scenario ? ` at ${f.scenario.toLowerCase()}` : ''}: ${f.observed ?? '?'}, needs ${f.required ?? '?'}${more}`
  }
  if (isTop && c.modification) return `Fits only with a ${c.modification.type}; clearances and approvals still open`
  return c.finding ?? ''
}

export function FindingsCard({ brief, footer, summary, calls }: { brief: Brief; footer: string | null; summary?: string; calls: number }) {
  const [more, setMore] = useState(false)
  const top = brief.candidates.find((c) => c.candidate_id === brief.top?.candidate_id)
  const v = verdict(top?.classification)
  const target = brief.target_day
  const fc = top?.forecast
  const cost = top?.cost
  const clear = (brief.release?.items ?? []).filter((i) => i.kind === 'clearance')
  const signoffs = (brief.release?.items ?? []).filter((i) => i.kind !== 'clearance')

  return (
    <div className="overflow-hidden rounded-2xl border border-[#cfe9e3] bg-white shadow-[0_1px_0_#e3f1ed,0_18px_44px_-26px_rgba(11,47,54,.45)]">
      {/* headline */}
      <div className="relative overflow-hidden bg-teal-ink px-5 pt-4 pb-5 text-white sm:px-6">
        <div className="grid-tex pointer-events-none absolute inset-0" aria-hidden />
        <div className="relative">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12.5px] font-semibold text-mist">
            <span>Equiva’s findings</span><span className="text-white/40">·</span><span className="font-medium text-white/70">from {calls} MCP tool calls in this run</span>
          </div>
          {top ? (
            <>
              <p className="mt-3 text-[13px] font-medium text-white/70">Recommended for engineering review</p>
              <h3 className="mt-0.5 text-[1.45rem] leading-tight font-extrabold tracking-[-0.025em]">
                Pump {letter(top.candidate_id)} <span className="font-semibold text-white/80">· {cleanName(top.name)}</span>
              </h3>
              <div className="mt-2.5 flex flex-wrap items-center gap-2 text-[13px]">
                <span className={`inline-flex items-center gap-1.5 rounded-full bg-white px-2.5 py-0.5 font-bold ${v.tone === 'unk' ? 'text-unk' : v.tone === 'pass' ? 'text-pass' : 'text-fail'}`}>
                  <span className="size-2 rounded-full bg-current" />{v.word}
                </span>
                {top.revision != null && <span className="rounded-full border border-white/25 px-2.5 py-0.5 text-white/85">supplier revision {top.revision}</span>}
                {top.modification && <span className="rounded-full border border-mist/50 bg-teal/40 px-2.5 py-0.5 text-white">with a {top.modification.type}</span>}
                <span className="rounded-full border border-white/25 px-2.5 py-0.5 text-white/70">synthetic demo data</span>
              </div>
            </>
          ) : (
            <h3 className="mt-2 text-[1.3rem] font-extrabold">No candidate was ranked in this run.</h3>
          )}
        </div>
      </div>

      {/* the three numbers a buyer asks first */}
      {top && (
        <div className="grid gap-px bg-[#dcefe9] sm:grid-cols-3">
          <Tile label="In service (middle estimate)" value={fc?.p50_ready_day != null ? `Day ${day(fc.p50_ready_day)}` : 'Not forecast'} muted={fc?.p50_ready_day == null}
            sub={fc ? <>Likely between day {day(fc.p10_ready_day)} and {day(fc.p90_ready_day)}. On quoted lead times: day {day(fc.point_estimate_ready_day)}.</> : undefined} />
          <Tile label={`Chance of being ready by day ${target}`} value={pct(fc?.prob_ready_by_target)} muted={fc?.prob_ready_by_target == null}
            sub={fc?.prob_ready_by_target != null ? (fc.prob_ready_by_target < 0.5 ? 'Unlikely to meet the target: a range, not a promise.' : 'Likely to meet the target.') : undefined} />
          <Tile label="Installed cost" value={inr(cost?.installed_total_inr) ?? 'Not priced yet'} muted={cost?.installed_total_inr == null}
            sub={cost ? <>{[cost.equipment_inr != null && `pump ${inr(cost.equipment_inr)}`, cost.modification_inr != null && `${top.modification?.type ?? 'modification'} ${inr(cost.modification_inr)}`].filter(Boolean).join(' · ')}{cost.unknown.length ? <><br /><span className="text-unk">Unknown: {cost.unknown.join(', ')}</span></> : null}</> : 'No cost calculated in this run.'} />
        </div>
      )}

      <div className="px-5 py-5 sm:px-6">
        {/* comparison */}
        <h4 className="text-[14px] font-bold">All candidates</h4>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full min-w-[620px] border-collapse text-left text-[13.5px]">
            <thead>
              <tr className="border-b border-ink/70 text-[12px] text-slate">
                <th className="py-1.5 pr-3 font-semibold">Pump</th>
                <th className="py-1.5 pr-3 font-semibold">Verdict</th>
                <th className="py-1.5 pr-3 font-semibold">Flow, high resistance</th>
                <th className="py-1.5 pr-3 font-semibold">In service</th>
                <th className="py-1.5 font-semibold">Why</th>
              </tr>
            </thead>
            <tbody>
              {brief.candidates.map((c) => {
                const cv = verdict(c.classification)
                const hi = c.flows['High resistance']
                const hiFail = c.fails.some((f) => f.scenario === 'High resistance')
                const isTop = c.candidate_id === top?.candidate_id
                return (
                  <tr key={c.candidate_id} className={`border-b border-line2 align-top last:border-0 ${isTop ? 'bg-aqua/70' : ''}`}>
                    <td className="py-2.5 pr-3 font-extrabold whitespace-nowrap">{letter(c.candidate_id)}{isTop && <span className="ml-1.5 rounded bg-teal px-1.5 py-px text-[11px] font-bold text-white">pick</span>}</td>
                    <td className="py-2.5 pr-3"><Status tone={cv.tone}>{cv.word}</Status></td>
                    <td className={`py-2.5 pr-3 tabular-nums whitespace-nowrap ${hiFail ? 'font-bold text-fail' : ''}`}>{hi != null ? `${hi.toFixed(2)} m³/h` : '—'}{hiFail && ' · fail'}</td>
                    <td className="py-2.5 pr-3 tabular-nums whitespace-nowrap">{c.forecast?.p50_ready_day != null ? <>day {day(c.forecast.p50_ready_day)} <span className="text-slate">· {pct(c.forecast.prob_ready_by_target)} by {target}</span></> : <span className="text-slate">{c.excluded_reason ? 'not ranked' : '—'}</span>}</td>
                    <td className="py-2.5 text-[13px] leading-snug text-ink2">{why(c, isTop)}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>

        {/* what blocks the order */}
        {brief.release && (
          <div className="mt-6">
            <h4 className="flex flex-wrap items-baseline gap-2 text-[14px] font-bold">
              Before you can order
              <span className="text-[12.5px] font-medium text-slate">{brief.release.allowed ? 'nothing blocks release' : `${brief.release.items.length} open items, from check_release`}</span>
            </h4>
            <div className="mt-2.5 grid gap-x-8 gap-y-4 sm:grid-cols-2">
              {[['Specialist clearances', 'Analyses Equiva does not do: an engineer must record a clearance.', clear], ['Sign-offs', 'Approvals, in order, then the purchase order.', signoffs]].map(([title, note, items]) =>
                (items as typeof clear).length ? (
                  <div key={title as string}>
                    <div className="text-[12.5px] font-semibold text-teal">{title as string}</div>
                    <div className="mb-1.5 text-[12px] text-slate">{note as string}</div>
                    <ul className="space-y-1">
                      {(items as typeof clear).map((i, k) => (
                        <li key={k} title={i.text} className="flex items-start gap-2 text-[13.5px] leading-snug">
                          <Square className="mt-[3px] size-3.5 shrink-0 text-teal-2" aria-hidden />
                          <span>{i.label.charAt(0).toUpperCase() + i.label.slice(1)}{i.spool && <Tag>spool</Tag>}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null)}
            </div>
          </div>
        )}
      </div>

      <div className="border-t border-[#dcefe9] bg-aqua-2 px-5 py-3 sm:px-6">
        <p className="text-[12.5px] leading-relaxed text-ink2">
          Every number on this card comes from Equiva’s tools (deterministic code), not from the model. Screening, not authorisation:
          it needs a responsible engineer’s review. <b className="text-ink">Nothing was approved, sent or ordered.</b>
        </p>
        {(footer || summary) && (
          <button onClick={() => setMore(!more)} className="mt-1.5 inline-flex items-center gap-1 text-[12.5px] font-semibold text-teal hover:underline">
            {more ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}The stand-in’s full check
          </button>
        )}
        {more && <div className="mt-2 rounded-lg border border-line bg-white px-3 py-1">{footer ? <ChecksList footer={footer} /> : <Pre value={summary} />}</div>}
      </div>
    </div>
  )
}
