import { useState } from 'react'
import { ChevronDown, ChevronRight } from 'lucide-react'
import type { Brief, BriefCandidate } from '@/lib/api'
import type { Tone } from '@/lib/format'
import { ChecksList, Pre } from '@/components/console/ResponseView'

/* The agent's final message: what Equiva's tools returned in this run, written as plain sentences for a buyer.
   Kept deliberately simple (Mahak: no dark header, pills or tiles; easy to read). Every value shown comes from a tool
   output (console.brief); nothing is added up or estimated here, so a missing value says "not known". */

const VERDICT: Record<string, { tone: Tone; word: string; plain: string }> = {
  DIRECT_EQUIVALENT: { tone: 'pass', word: 'Works', plain: 'works in the real system as offered' },
  CONDITIONAL_EQUIVALENT: { tone: 'unk', word: 'Works, with conditions', plain: 'works, but only with conditions' },
  INSUFFICIENT_EVIDENCE: { tone: 'unk', word: "Can't tell yet", plain: 'cannot be judged yet: data is missing' },
  INCOMPATIBLE: { tone: 'fail', word: 'Does not work', plain: 'does not work in the real system' },
}
const verdict = (c?: string | null) =>
  VERDICT[c ?? ''] ?? { tone: 'neutral' as Tone, word: c ? c.replaceAll('_', ' ').toLowerCase() : 'Not checked', plain: 'was not checked' }
const TONE: Record<string, string> = { pass: 'text-pass', unk: 'text-unk', fail: 'text-fail', neutral: 'text-slate' }
const letter = (id?: string | null) => (id ?? '').replace(/^cfg_/, '')
const cleanName = (n?: string | null) => (n ?? '').replace(/\s*\[SYNTHETIC\]/i, '')
const inr = (v?: number | null) => (v == null ? null : '₹' + v.toLocaleString('en-IN'))
const day = (v?: number | null) => (v == null ? '—' : String(Math.round(v)))
const pct = (p?: number | null) => (p == null ? '—' : `${Math.round(p * 100)}%`)
const worst = (s?: string | null) => (s === 'High resistance' ? 'on the worst day' : s ? `at ${s.toLowerCase()}` : '')

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

function why(c: BriefCandidate, isTop: boolean): string {
  if (c.fails.length) {
    const f = c.fails[0]
    const more = c.fails.length > 1 ? ` (and ${c.fails.length - 1} more)` : ''
    return cap(`${f.what.trim()} ${worst(f.scenario)}: ${f.observed ?? '?'}, needs ${f.required ?? '?'}${more}`.replace(/\s+:/g, ':'))
  }
  if (isTop && c.modification) return `Fits only with a ${c.modification.type}. Clearances and approvals still open.`
  if (c.classification === 'DIRECT_EQUIVALENT') return 'Passes every check in every scenario.'
  return cap(c.finding ?? '')
}

function Fact({ q, children }: { q: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-1 py-2.5 sm:grid-cols-[220px_1fr] sm:gap-4">
      <dt className="text-[14px] text-slate">{q}</dt>
      <dd className="text-[15px] leading-relaxed text-ink">{children}</dd>
    </div>
  )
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
  const p = fc?.prob_ready_by_target

  return (
    <div className="rounded-xl border border-line bg-white px-5 py-5 sm:px-6">
      {/* the answer, in one or two sentences */}
      {top ? (
        <>
          <p className="text-[13px] text-slate">Equiva’s answer, from {calls} tool calls</p>
          <h3 className="mt-1 text-[1.25rem] leading-snug font-bold text-ink">
            Recommended: Pump {letter(top.candidate_id)} <span className="font-normal text-ink2">({cleanName(top.name)})</span>
          </h3>
          <p className="mt-2 text-[15px] leading-relaxed text-ink">
            It <b className={TONE[v.tone]}>{v.plain}</b>
            {top.modification ? <>: it needs a {top.modification.type}</> : null}
            {top.revision != null && top.revision > 1 ? <>. Checked against the supplier’s revised data (revision {top.revision})</> : null}.
            {' '}An engineer still has to review it before anything is ordered.
          </p>
        </>
      ) : (
        <h3 className="text-[1.2rem] font-bold">No pump was recommended in this run.</h3>
      )}

      {/* the three questions a buyer asks first, answered plainly */}
      {top && (
        <dl className="mt-4 divide-y divide-line2 border-y border-line2">
          <Fact q="When can it be running?">
            {fc?.p50_ready_day != null ? (
              <>Around <b>day {day(fc.p50_ready_day)}</b>, most likely between day {day(fc.p10_ready_day)} and day {day(fc.p90_ready_day)}.
                {fc.point_estimate_ready_day != null && <> If every quoted lead time holds: day {day(fc.point_estimate_ready_day)}.</>}</>
            ) : 'Not forecast in this run.'}
          </Fact>
          <Fact q={`Will it be running by day ${target}?`}>
            {p != null ? (
              <><b>{pct(p)} chance.</b> {p < 0.5 ? 'Unlikely to meet the target.' : 'Likely to meet the target.'}</>
            ) : 'Not known.'}
          </Fact>
          <Fact q="What does it cost?">
            {cost?.installed_total_inr != null ? <><b>{inr(cost.installed_total_inr)}</b> installed. </> : null}
            {cost ? (
              <>
                {[cost.equipment_inr != null && `Pump ${inr(cost.equipment_inr)}`, cost.modification_inr != null && `${top.modification?.type ?? 'modification'} ${inr(cost.modification_inr)}`].filter(Boolean).join(', ')}
                {cost.installed_total_inr == null && cost.unknown.length ? <>. Total not known yet: missing {cost.unknown.join(', ')}.</> : '.'}
              </>
            ) : 'Not priced in this run.'}
          </Fact>
        </dl>
      )}

      {/* comparison */}
      <h4 className="mt-6 text-[15px] font-bold text-ink">How the pumps compare</h4>
      <div className="mt-2 overflow-x-auto">
        <table className="w-full min-w-[640px] border-collapse text-left text-[14px]">
          <thead>
            <tr className="border-b border-line text-[13px] text-slate">
              <th className="py-2 pr-3 font-medium">Pump</th>
              <th className="py-2 pr-3 font-medium">Does it work?</th>
              <th className="py-2 pr-3 font-medium">Flow on the worst day</th>
              <th className="py-2 pr-3 font-medium">Running by</th>
              <th className="py-2 font-medium">Why</th>
            </tr>
          </thead>
          <tbody>
            {brief.candidates.map((c) => {
              const cv = verdict(c.classification)
              const hi = c.flows['High resistance']
              const hiFail = c.fails.some((f) => f.scenario === 'High resistance')
              const isTop = c.candidate_id === top?.candidate_id
              return (
                <tr key={c.candidate_id} className="border-b border-line2 align-top last:border-0">
                  <td className="py-2.5 pr-3 font-bold whitespace-nowrap">{letter(c.candidate_id)}{isTop && <div className="text-[12.5px] font-normal text-slate">recommended</div>}</td>
                  <td className={`py-2.5 pr-3 ${TONE[cv.tone]}`}>{cv.word}</td>
                  <td className={`py-2.5 pr-3 tabular-nums whitespace-nowrap ${hiFail ? 'text-fail' : ''}`}>{hi != null ? `${hi.toFixed(2)} m³/h` : '—'}{hiFail && ' (too low)'}</td>
                  <td className="py-2.5 pr-3 tabular-nums">{c.forecast?.p50_ready_day != null ? <><span className="whitespace-nowrap">about day {day(c.forecast.p50_ready_day)}</span><div className="text-[12.5px] whitespace-nowrap text-slate">{pct(c.forecast.prob_ready_by_target)} chance by day {target}</div></> : <span className="text-slate">{c.excluded_reason ? 'never' : '—'}</span>}</td>
                  <td className="min-w-[240px] py-2.5 leading-snug text-ink2">{why(c, isTop)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      {/* what blocks the order */}
      {brief.release && (
        <div className="mt-6">
          <h4 className="text-[15px] font-bold text-ink">
            {brief.release.allowed ? 'Nothing blocks the order' : `Before anyone can order: ${brief.release.items.length} things to close`}
          </h4>
          <div className="mt-2 grid gap-x-8 gap-y-4 sm:grid-cols-2">
            {([['An engineer must sign off', 'Checks Equiva cannot do itself.', clear], ['Approvals needed', 'In this order, then the purchase order.', signoffs]] as const).map(([title, note, items]) =>
              items.length ? (
                <div key={title}>
                  <div className="text-[14px] font-semibold text-ink">{title}</div>
                  <div className="text-[13px] text-slate">{note}</div>
                  <ul className="mt-1.5 list-disc space-y-0.5 pl-5 text-[14px] leading-snug text-ink">
                    {items.map((i, k) => (
                      <li key={k} title={i.text}>{i.label.charAt(0).toUpperCase() + i.label.slice(1)}</li>
                    ))}
                  </ul>
                </div>
              ) : null)}
          </div>
        </div>
      )}

      <p className="mt-6 border-t border-line2 pt-3 text-[13px] leading-relaxed text-slate">
        Every number here comes from Equiva’s calculations, not from the AI model. Synthetic demo data.
        This is a screening result, not an approval: <span className="text-ink">nothing was approved, sent or ordered.</span>
      </p>
      {(footer || summary) && (
        <button onClick={() => setMore(!more)} className="mt-1 inline-flex items-center gap-1 text-[13px] font-semibold text-teal hover:underline">
          {more ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}Show the full check
        </button>
      )}
      {more && <div className="mt-2 rounded-lg border border-line bg-white px-3 py-1">{footer ? <ChecksList footer={footer} /> : <Pre value={summary} />}</div>}
    </div>
  )
}
