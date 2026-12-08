/* Manager view: what each option costs and when it can actually be running, then the spend decision.
   Every money and day value comes from the commercial specialist (c.commercial); the page only rounds for display. */
import { useState } from 'react'
import { Actions, Btn, Callout, Card, Empty, Fold, Lead, Table, Verdict, Word } from '@/components/review/kit'
import { type Obj, approved, candById, cands, clean, inr, letter, num, useReview, verdict } from '@/lib/review'

const res = (r?: Obj | null) => (r && r.status !== 'STUB' && r.result ? r.result : null)
const viableCls = (cls?: string | null) => ['DIRECT_EQUIVALENT', 'CONDITIONAL_EQUIVALENT'].includes(clean(cls))
const day0 = (d?: number | null) => (d == null ? '—' : String(Math.round(d)))
const pct = (p?: number | null) => (p == null ? '—' : `${Math.round(p * 100)}%`)

/** Quoted lead time as words: "10 days" when min and max agree. */
export const days = (a?: number | null, b?: number | null) => (a == null && b == null ? '—' : a === b || b == null ? `${a} days` : a == null ? `${b} days` : `${a}–${b} days`)

/** Display-only clean-up of backend sentences: candidate ids become "pump X", enum codes become plain words. Numbers are untouched. */
export function humanize(t: string): string {
  return String(t)
    .replace(/\b[a-z0-9_]+_cfg_([A-Z])\b/g, 'pump $1')
    .replace(/\bTechnically DIRECT(_EQUIVALENT)?\b/g, 'Works')
    .replace(/\bTechnically CONDITIONAL(_EQUIVALENT)?\b/g, 'Works only with conditions')
    .replace(/\bTechnically INCOMPATIBLE\b/g, 'Does not work in the real system')
    .replace(/\bDIRECT_EQUIVALENT\b/g, 'works')
    .replace(/\bCONDITIONAL(_EQUIVALENT)?\b/g, 'works with conditions')
    .replace(/\bINCOMPATIBLE\b/g, 'does not work')
    .replace(/\bINSUFFICIENT_EVIDENCE\b/g, "can't tell yet")
    .replace(/\bINR ([0-9,]+)/g, '₹$1')
}

export function reservationText(r: Obj | null | undefined, today?: number): string {
  if (!r || r.status === 'NONE') return 'no stock or hold stated'
  if (r.status === 'HOLD_CONFIRMED') return `written hold to day ${r.hold_until_day}${r.reference ? ' · ' + r.reference : ''}` + (today != null && r.hold_until_day < today ? ' (expired)' : '')
  return r.note || String(r.status).replaceAll('_', ' ').toLowerCase()
}

interface Opt { x: Obj; m: Obj; ic: Obj; rd: Obj; fc: Obj; viable: boolean }

function options(c: Obj): Opt[] {
  const cm = c.commercial
  return cands(c).filter((x) => x.quote || x.is_original).map((x) => {
    const m = (cm && cm.candidates && cm.candidates[x.id]) || {}
    return { x, m, ic: res(m.installed_cost) || {}, rd: res(m.readiness) || {}, fc: res(m.forecast) || {}, viable: viableCls(x.classification) }
  })
}

/** One sentence with the current answer, built only from the API values. */
function leadSentence(c: Obj, opts: Opt[]): string | null {
  const target = c.target_ready_day
  const runs = opts.filter((o) => o.viable && o.rd.ready_day != null).sort((a, b) => a.rd.ready_day - b.rd.ready_day)
  if (!runs.length) return null
  const [first, ...rest] = runs
  const parts: string[] = []
  let s = `Pump ${letter(first.x.label)} can be running around day ${day0(first.rd.ready_day)}`
  if (first.fc.prob_ready_by_target != null && target != null) s += ` (about a ${pct(first.fc.prob_ready_by_target)} chance of day ${target})`
  const other = rest[0]
  if (other && first.ic.installed_total_inr != null && other.ic.installed_total_inr != null) {
    const d = first.ic.installed_total_inr - other.ic.installed_total_inr
    s += d === 0 ? ` for the same installed cost as ${letter(other.x.label)}` : ` for ${inr(Math.abs(d))} ${d > 0 ? 'more' : 'less'} than ${letter(other.x.label)}`
  }
  const budget = c.budget_inr as number | null
  parts.push(s)
  if (budget != null && first.ic.installed_total_inr != null && first.ic.installed_total_inr > budget)
    parts.push(`at ${inr(first.ic.installed_total_inr)} installed, ${letter(first.x.label)} is ${inr(first.ic.installed_total_inr - budget)} over budget`)
  for (const o of rest) parts.push(`${letter(o.x.label)} runs around day ${day0(o.rd.ready_day)}`)
  const never = opts.filter((o) => !o.viable && o.x.quote)
  if (never.length) {
    const quick = Math.min(...opts.filter((o) => o.x.quote).map((o) => o.x.quote.lead_time_days_min ?? Infinity))
    for (const o of never) {
      const fastest = o.x.quote.lead_time_days_min === quick
      parts.push(`${letter(o.x.label)} ${fastest ? 'arrives first but ' : ''}never runs`)
    }
  }
  return parts.join('; ') + '.'
}

/* ------------------------------------------------------------------ timeline: delivery is not the same as running */
const SEG: Record<string, { label: string; color: string }> = {
  delivery: { label: 'Delivery', color: '#A9E2D9' },
  infrastructure: { label: 'Spool / site work', color: '#ffd84a' },
  install: { label: 'Installation', color: '#3F9EA8' },
  test: { label: 'Testing', color: '#0F5C63' },
}
function Timeline({ c, opts }: { c: Obj; opts: Opt[] }) {
  const target = c.target_ready_day as number | null
  const today = c.project.sim_day as number
  const maxDay = Math.max(target ?? 0, ...opts.map((o) => o.fc.p90_ready_day ?? o.rd.ready_day ?? 0)) * 1.08 || 60
  const pos = (d: number) => `${Math.max(0, Math.min(100, (d / maxDay) * 100))}%`
  const ticks = Array.from({ length: Math.floor(maxDay / 10) + 1 }, (_, i) => i * 10).filter((t) => t <= maxDay * 0.95)
  return (
    <div>
      <div className="relative ml-[150px] h-5 text-[12px] text-slate">
        {ticks.map((t) => <span key={t} className="absolute -translate-x-1/2" style={{ left: pos(t) }}>day {t}</span>)}
      </div>
      <div className="space-y-4">
        {opts.map((o) => {
          const es = o.rd.early_start || {}, ef = o.rd.early_finish || {}
          return (
            <div key={o.x.id} className="flex items-center gap-0">
              <div className="w-[150px] shrink-0 pr-3">
                <div className="text-[15px] font-bold">Pump {letter(o.x.label)}</div>
                <div className="text-[13px]"><Verdict cls={o.x.classification} /></div>
              </div>
              <div className="relative h-[54px] flex-1 rounded-md bg-surface">
                {ticks.map((t) => <span key={t} className="absolute top-0 h-full w-px bg-line2" style={{ left: pos(t) }} />)}
                {o.viable && o.rd.ready_day != null ? (
                  <>
                    {(['infrastructure', 'delivery', 'install', 'test'] as const).filter((k) => es[k] != null && ef[k] != null && ef[k] > es[k]).map((k) => (
                      <span key={k} title={`${SEG[k].label}: day ${day0(es[k])} to ${day0(ef[k])}`}
                        className={`absolute rounded-sm ${k === 'infrastructure' ? 'top-[30px] h-[8px]' : 'top-[10px] h-[16px]'}`}
                        style={{ left: pos(es[k]), width: `calc(${pos(ef[k])} - ${pos(es[k])})`, background: SEG[k].color }} />
                    ))}
                    {o.fc.p10_ready_day != null && (
                      <span className="absolute top-[42px] h-[6px] rounded-full bg-ink/25" title={`Likely range: day ${day0(o.fc.p10_ready_day)} to ${day0(o.fc.p90_ready_day)}`}
                        style={{ left: pos(o.fc.p10_ready_day), width: `calc(${pos(o.fc.p90_ready_day)} - ${pos(o.fc.p10_ready_day)})` }} />
                    )}
                    <span className="absolute top-[6px] -translate-x-1/2 text-[18px] leading-none" style={{ left: pos(o.rd.ready_day) }} aria-hidden>●</span>
                    <span className="absolute top-[2px] ml-2 text-[13px] font-semibold whitespace-nowrap" style={{ left: pos(o.rd.ready_day) }}>running day {day0(o.rd.ready_day)} <span className="font-normal text-slate">if on time</span></span>
                  </>
                ) : o.x.quote ? (
                  <span className="absolute top-[15px] z-10 rounded bg-white/90 px-2 py-0.5 text-[13.5px] text-fail" style={{ left: `calc(${pos(today)} + 8px)` }}>
                    Never runs: it does not work in the real system (delivery quoted at {days(o.x.quote.lead_time_days_min, o.x.quote.lead_time_days_max)}{o.x.quote.lead_time_trigger ? `, ${o.x.quote.lead_time_trigger}` : ''}).
                  </span>
                ) : <span className="absolute top-[17px] left-2 text-[13.5px] text-slate">No quote yet.</span>}
                <span className="absolute top-0 h-full w-0.5 bg-ink/50" style={{ left: pos(today) }} title={`Today, day ${today}`} />
                {target != null && <span className="absolute top-0 h-full w-0.5 bg-fail" style={{ left: pos(target) }} title={`Needed by day ${target}`} />}
              </div>
            </div>
          )
        })}
      </div>
      <div className="mt-3 ml-[150px] flex flex-wrap gap-x-4 gap-y-1 text-[13px] text-ink2">
        {Object.values(SEG).map((s) => <span key={s.label} className="inline-flex items-center gap-1.5"><span className="inline-block h-2.5 w-4 rounded-sm" style={{ background: s.color }} />{s.label}</span>)}
        <span className="inline-flex items-center gap-1.5"><span className="inline-block h-1.5 w-5 rounded-full bg-ink/25" />likely range (P10–P90)</span>
        <span className="inline-flex items-center gap-1.5"><span className="inline-block h-3 w-0.5 bg-ink/50" />today (day {today})</span>
        {target != null && <span className="inline-flex items-center gap-1.5"><span className="inline-block h-3 w-0.5 bg-fail" />needed by day {target}</span>}
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ approval record (shared with procurement) */
export function ApprovalRecord() {
  const { c } = useReview()
  const a: Obj[] = c.approvals
  const KIND: Record<string, string> = { TECHNICAL: 'Engineering recommendation', COMMERCIAL: 'Spend approval', PROCUREMENT: 'Quote and terms check',
    MODIFICATION: 'Approval of the change', ENGINEERING_CLEARANCE: 'Engineer sign-off' }
  const DEC: Record<string, [string, 'pass' | 'fail' | 'unk']> = { APPROVED: ['Approved', 'pass'], REJECTED: ['Rejected', 'fail'], RETURNED_FOR_REVISION: ['Sent back', 'unk'] }
  return (
    <Fold title="Approval record" note={`${a.length} ${a.length === 1 ? 'entry' : 'entries'}, each tied to the exact revision it approved`}>
      {a.length ? (
        <Table head={['What', 'Decision', 'By', 'Pump', 'Comments']} rows={a.map((x) => {
          const d = DEC[x.decision] ?? [String(x.decision).toLowerCase(), 'unk']
          return [
            <>{KIND[x.kind] ?? x.kind}{x.check_id && <div className="text-[12.5px] text-slate">{x.check_id}</div>}</>,
            <>{x.voided_reason ? <Word tone="neutral">Voided</Word> : <Word tone={d[1]}>{d[0]}</Word>}{x.voided_reason && <div className="text-[12.5px] text-slate">{x.voided_reason}</div>}</>,
            <>{x.actor}<div className="text-[12.5px] text-slate">{String(x.role).toLowerCase()}</div></>,
            letter(candById(c, x.candidate_id)?.label) || '—',
            <span className="text-[13.5px] text-ink2">{x.comments}</span>,
          ]
        })} />
      ) : <Empty>No approvals yet.</Empty>}
    </Fold>
  )
}

/* ------------------------------------------------------------------ the view */
export function Overview() {
  const { c, run, call } = useReview()
  const [comment, setComment] = useState('')
  const cm = c.commercial
  const target = c.target_ready_day
  const opts = options(c)
  const tech = c.approvals.find((a: Obj) => a.kind === 'TECHNICAL' && a.decision === 'APPROVED' && !a.voided_reason)
  const rec = tech ? candById(c, tech.candidate_id) : null
  const recOpt = rec ? opts.find((o) => o.x.id === rec.id) : null
  const findings: Obj[] = (rec && rec.engineering && rec.engineering._tool && rec.engineering._tool.findings) || []
  const costed = !!(cm && cm.candidates && Object.keys(cm.candidates).length)
  const incompatible = cands(c).filter((x) => clean(x.classification) === 'INCOMPATIBLE' && x.quote)
  const lead = costed ? leadSentence(c, opts) : null
  const spendDone = rec && approved(c, 'COMMERCIAL', rec.id)
  const runCommercial = () => run(() => call<Obj>(`/api/cases/${c.id}/commercial`, { method: 'POST' }),
    (r: Obj) => (r.pending && r.pending.length ? `Worked out (still pending: ${r.pending.join(', ')})` : 'Cost, timing and ranking updated'))
  const approval = (kind: string, decision: string, cid: string, msg: string) =>
    run(() => call(`/api/cases/${c.id}/approvals`, { method: 'POST', body: { kind, decision, candidate_id: cid, comments: comment } }), msg)

  return (
    <>
      <Card>
        {lead ? <Lead>{lead}</Lead> : <Lead>Cost and timing have not been worked out yet. Run the analysis to compare what each pump costs installed and when it can actually be running.</Lead>}
        <Actions>
          <Btn guide="commercial" primary={!costed} onRun={runCommercial}>{costed ? 'Update cost and timing' : 'Work out cost and timing'}</Btn>
          {cm && cm.pending && cm.pending.length > 0 && <span className="text-[13.5px] text-unk">Still pending: {cm.pending.join(', ')}</span>}
        </Actions>
        <div className="mt-4 grid gap-3 sm:grid-cols-4">
          {[['Budget', inr(c.budget_inr)], ['Needed running by', target != null ? `Day ${target}` : '—'], ['Today', `Day ${c.project.sim_day}`],
            ['Engineers recommend', rec ? `Pump ${letter(rec.label)}` : 'Nobody yet']].map(([k, v]) => (
            <div key={k} className="rounded-lg border border-line2 bg-surface px-4 py-3">
              <div className="text-[13px] text-slate">{k}</div><div className="mt-0.5 text-[18px] font-bold">{v}</div>
            </div>
          ))}
        </div>
      </Card>

      {costed && (
        <Card title="When can each pump actually be running?" note="Arriving first is not the same as running first. Each bar shows delivery, any site work and installation, ending on the day the pump can be in service.">
          <Timeline c={c} opts={opts} />
          {cm.release_day_assumed != null && (
            <p className="mt-4 text-[14px] text-ink2"><b>Counted from an order placed on day {day0(cm.release_day_assumed)}</b> ({cm.release_day_basis}). Every day the order waits moves these dates.</p>
          )}
        </Card>
      )}

      {costed && (
        <Card title="Cost and timing, side by side" note="The likely range is a range, not a promise: quoted lead times are the supplier's word, and the range adds typical slips.">
          <Table head={['Pump', 'Does it work?', 'Installed cost', 'Delivery quoted', 'Running by', `Chance by day ${target ?? '—'}`]} rows={opts.map((o) => {
            const q = o.x.quote, tot = o.ic.installed_total_inr
            return [
              <><b>{letter(o.x.label)}</b>{o.x.is_original && <div className="text-[12.5px] text-slate">originally specified</div>}</>,
              <Verdict cls={o.x.classification} />,
              o.viable ? (
                <>{tot != null ? <b>{inr(tot)}</b> : <span className="text-unk">not known yet</span>}
                  {tot != null && c.budget_inr != null && <div className={`text-[13px] ${tot <= c.budget_inr ? 'text-pass' : 'text-fail'}`}>{tot <= c.budget_inr ? 'within budget' : `${inr(tot - c.budget_inr)} over budget`}</div>}
                  {o.ic.unknown_components && o.ic.unknown_components.length > 0 && <div className="text-[13px] text-unk">missing: {o.ic.unknown_components.join(', ')}</div>}</>
              ) : <span className="text-slate">not worth pricing: it does not work{q ? ` (quoted ${inr(q.unit_price_inr)})` : ''}</span>,
              q ? <div className="max-w-[230px]">{days(q.lead_time_days_min, q.lead_time_days_max)}<div className="text-[12.5px] text-slate">{q.lead_time_trigger}</div>
                {q.reservation && q.reservation.status !== 'NONE' && (
                  <div className={`text-[12.5px] ${q.reservation.status === 'HOLD_CONFIRMED' && q.reservation.hold_until_day >= c.project.sim_day ? 'text-pass' : 'text-unk'}`}>{reservationText(q.reservation, c.project.sim_day)}</div>
                )}</div> : '—',
              o.viable && o.rd.ready_day != null ? (
                <><span className="whitespace-nowrap"><b>day {day0(o.rd.ready_day)}</b> <span className="text-[13px] text-slate">if on time</span></span>
                  {o.fc.p10_ready_day != null && <div className="text-[13px] text-ink2">likely day {day0(o.fc.p10_ready_day)}–{day0(o.fc.p90_ready_day)}</div>}</>
              ) : <span className="text-slate">never</span>,
              o.viable && o.fc.prob_ready_by_target != null ? <span className="text-[18px] font-bold">{pct(o.fc.prob_ready_by_target)}</span> : '—',
            ]
          })} />
          <Fold title="How these dates are worked out">
            <p className="text-[14px] leading-relaxed text-ink2">Running day = the later of (order placed + delivery) and (spool or site work ready), then installation and testing.
              The likely range comes from {opts.find((o) => o.fc.n_samples)?.fc.n_samples ?? 'many'} simulated runs with typical slips added to each step. It covers the pump being ready to run, not the whole project.</p>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-[13.5px] text-ink2">
              {opts.filter((o) => o.viable && o.fc.slow_case_drivers).map((o) => {
                const d = (o.fc.slow_case_drivers as Obj[]).filter((x) => x.share_of_slow_runs >= 0.5 && x.mean_days_slow > x.mean_days_all)
                  .sort((a, b) => (b.mean_days_slow - b.mean_days_all) - (a.mean_days_slow - a.mean_days_all))[0]
                return d ? <li key={o.x.id}>Pump {letter(o.x.label)}: when it runs late, it is usually because of <b>{String(d.name).replace(/\s*\(.*\)$/, '').toLowerCase()}</b> ({num(d.mean_days_slow, 0)} days instead of {num(d.mean_days_all, 0)}).</li> : null
              })}
            </ul>
          </Fold>
        </Card>
      )}

      {rec ? (
        <Card title={spendDone ? `Spend approved for pump ${letter(rec.label)}` : `Your decision: approve the spend for pump ${letter(rec.label)}?`}
          note="You can approve or reject the spend. You cannot overrule a failed engineering check: the backend refuses it.">
          <p className="text-[15px] leading-relaxed">
            The engineers recommend <b>pump {letter(rec.label)}</b>: <Verdict cls={rec.classification} long />
            {recOpt && recOpt.ic.installed_total_inr != null && <> Installed cost <b>{inr(recOpt.ic.installed_total_inr)}</b>{recOpt.rd.ready_day != null && <>, running around <b>day {day0(recOpt.rd.ready_day)}</b></>}.</>}
          </p>
          {tech.comments && <div className="mt-3"><Callout tone="info" title="The engineer's conditions">{tech.comments}</Callout></div>}
          {findings.length > 0 && (
            <Fold title="What the engineers found" note={`${findings.length} open points`}>
              <ul className="list-disc space-y-1 pl-5 text-[14px] text-ink2">{findings.map((f, i) => <li key={i}>{humanize(f.business_message || f.message)}</li>)}</ul>
              <p className="mt-2 text-[13.5px] text-slate">Full evidence: the Engineer view, or the <a className="font-semibold text-teal hover:underline" href={`/api/cases/${c.id}/dossier.html`} target="_blank" rel="noreferrer">substitution dossier</a>.</p>
            </Fold>
          )}
          <textarea value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Comments (recorded with your decision)" aria-label="Comments"
            className="mt-4 w-full rounded-lg border border-line px-3 py-2 text-[14.5px]" rows={2} />
          <Actions>
            <Btn guide="spend" primary onRun={() => approval('COMMERCIAL', 'APPROVED', rec.id, 'Spend approved')}>Approve the spend for pump {letter(rec.label)}</Btn>
            <Btn danger onRun={() => approval('COMMERCIAL', 'REJECTED', rec.id, 'Spend rejected')}>Reject</Btn>
            <Btn onRun={() => approval('COMMERCIAL', 'RETURNED_FOR_REVISION', rec.id, 'Sent back to engineering')}>Send back to engineering</Btn>
          </Actions>
        </Card>
      ) : (
        <Card><Empty>Waiting for the engineers to recommend a pump. Once they do, you approve or reject the spend here.</Empty></Card>
      )}

      {incompatible.length > 0 && (
        <Fold title="Approve a different pump instead?" note="try the cheapest one and see the backend refuse it">
          <p className="text-[14px] text-ink2">Spending on a pump the engineers found does not work is refused by the backend, whatever its price.</p>
          <Actions>
            {incompatible.map((x) => (
              <Btn key={x.id} small onRun={() => approval('COMMERCIAL', 'APPROVED', x.id, `Spend approved for ${letter(x.label)}`)}>
                Try approving pump {letter(x.label)} ({verdict(x.classification).word.toLowerCase()}{x.quote ? `, quoted ${inr(x.quote.unit_price_inr)}` : ''})
              </Btn>
            ))}
          </Actions>
        </Fold>
      )}

      <ApprovalRecord />
    </>
  )
}
