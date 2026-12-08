/* The answer panel at the top of every review screen, and the pump cards. Both only show API values:
   the engineer's recommendation (or Equiva's ranking, or the best engineering verdict so far), its running day, chance,
   installed cost and the order handoff's decide-by day. Nothing here decides anything. */
import { useEffect, useState } from 'react'
import { ArrowRight, Check, CircleDashed, HelpCircle, Star, X } from 'lucide-react'
import { type Obj, ROLE_NAME, type Step, type Tone, candById, cands, clean, inr, letter, num, opsOf, stateName, useReview, verdict } from '@/lib/review'
import { inRange, mainReason, modName, pumpName, worstScenario } from '@/pages/review/Engineer'

/** The pump to headline, and why it is the headline. */
export function bestPump(c: Obj): { id: string; basis: string } | null {
  const tech = c.approvals.find((a: Obj) => a.kind === 'TECHNICAL' && a.decision === 'APPROVED' && !a.voided_reason)
  if (tech) return { id: tech.candidate_id, basis: 'Recommended by the engineer' }
  const ranked = c.commercial?.ranking?.result?.ranked
  if (ranked?.length) return { id: ranked[0].candidate_id, basis: 'Best option so far (Equiva’s ranking)' }
  for (const cls of ['DIRECT_EQUIVALENT', 'CONDITIONAL_EQUIVALENT', 'INSUFFICIENT_EVIDENCE']) {
    const x = cands(c).find((k) => clean(k.classification) === cls)
    if (x) return { id: x.id, basis: 'Best engineering result so far' }
  }
  return null
}

/** Cost and timing for one pump, straight from the commercial run (null when not worked out yet). */
export function commercialOf(c: Obj, id: string) {
  const v = c.commercial?.candidates?.[id]
  if (!v) return null
  const fc = v.forecast?.result
  return {
    ready: v.readiness?.result?.ready_day as number | undefined,
    p50: fc?.p50_ready_day as number | undefined, p10: fc?.p10_ready_day as number | undefined, p90: fc?.p90_ready_day as number | undefined,
    prob: fc?.prob_ready_by_target as number | undefined,
    installed: v.installed_cost?.result?.installed_total_inr as number | undefined,
  }
}

const ICON: Record<Tone, typeof Check> = { pass: Check, fail: X, unk: CircleDashed, info: HelpCircle, neutral: HelpCircle }
const BAR: Record<Tone, string> = { pass: 'bg-pass', fail: 'bg-fail', unk: 'bg-unk', info: 'bg-info', neutral: 'bg-slate' }
const TXT: Record<Tone, string> = { pass: 'text-pass', fail: 'text-fail', unk: 'text-unk', info: 'text-info', neutral: 'text-slate' }
const SOFT: Record<Tone, string> = { pass: 'bg-pass-bg', fail: 'bg-fail-bg', unk: 'bg-unk-bg', info: 'bg-info-bg', neutral: 'bg-surface' }

function Tile({ label, value, sub, dim }: { label: string; value: string; sub?: string; dim?: boolean }) {
  return (
    <div className="rounded-xl bg-white/[0.07] px-4 py-3 ring-1 ring-white/10">
      <div className="text-[12.5px] font-semibold text-mist">{label}</div>
      <div className={`mt-1 text-[1.6rem] leading-tight font-extrabold tracking-[-0.02em] tabular-nums ${dim ? 'text-white/45' : 'text-white'}`}>{value}</div>
      {sub && <div className="mt-1 text-[13px] leading-snug text-white/70">{sub}</div>}
    </div>
  )
}

export function Hero({ steps, iNext, onGo, goLabel }: { steps: Step[]; iNext: number; onGo: () => void; goLabel: string | null }) {
  const { c, call } = useReview()
  const [ho, setHo] = useState<Obj | null>(null)
  useEffect(() => { call<Obj>(`/api/cases/${c.id}/order-handoff`).then(setHo).catch(() => setHo(null)) }, [c, call])
  const best = bestPump(c)
  const x = best ? candById(c, best.id) : undefined
  const v = verdict(x?.classification)
  const cm = x ? commercialOf(c, x.id) : null
  const next = iNext < 0 ? null : steps[iNext]
  const target = c.target_ready_day
  const decide = ho?.deadlines?.decide_by_day
  const VIcon = ICON[v.tone]
  return (
    <section className="relative overflow-hidden rounded-2xl bg-teal-ink text-white" id="hero">
      <div className="grid-tex pointer-events-none absolute inset-0" aria-hidden />
      <div className="relative px-5 pt-5 pb-5 sm:px-7 sm:pt-6">
        <p className="text-[13px] text-mist">
          {c.project.name.replace(/\s*\[SYNTHETIC[^\]]*\]/i, '')} · synthetic demo data · today is <b className="text-white">day <span id="simday">{c.project.sim_day}</span></b> · stage: <b className="text-white" id="caseState">{stateName(c.state)}</b>
        </p>
        <h1 className="mt-1 text-[1.35rem] leading-snug font-bold text-white/90">Replace the late pump {c.equipment_tag}, needed running by day {target ?? '—'}</h1>

        <div className="mt-5 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
          {x ? (
            <div>
              <div className="inline-flex items-center gap-1.5 text-[12.5px] font-bold tracking-[0.08em] text-mark uppercase"><Star className="size-3.5" />{best!.basis}</div>
              <div className="mt-1 text-[2.4rem] leading-none font-extrabold tracking-[-0.03em]">Pump {letter(x.label)}</div>
              <div className="mt-1.5 text-[14.5px] text-white/75">{pumpName(x)}{x.modification ? ` · with a ${modName(x.modification.type_id)}` : ''}</div>
            </div>
          ) : (
            <div>
              <div className="text-[12.5px] font-bold tracking-[0.08em] text-mark uppercase">No answer yet</div>
              <div className="mt-1 text-[1.8rem] leading-tight font-extrabold">No pump has been checked yet</div>
            </div>
          )}
          {x && (
            <span className={`inline-flex items-center gap-2 rounded-full bg-white px-3.5 py-1.5 text-[15px] font-bold ${TXT[v.tone]}`}>
              <VIcon className="size-4" strokeWidth={3} />{v.word}
            </span>
          )}
        </div>

        <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Tile label="Running by" dim={!cm?.ready}
            value={cm?.ready != null ? `Day ${num(cm.ready, 0)}` : x && clean(x.classification) === 'INCOMPATIBLE' ? 'Never' : 'Not worked out'}
            sub={cm?.ready != null ? `if quoted lead times hold${cm.p50 != null ? `; likely day ${num(cm.p50, 0)}` : ''}` : 'the manager runs cost and timing'} />
          <Tile label={`Chance of running by day ${target ?? '—'}`} dim={cm?.prob == null}
            value={cm?.prob != null ? `${Math.round(cm.prob * 100)}%` : '—'}
            sub={cm?.prob != null ? (cm.prob < 0.5 ? 'unlikely: a range, not a promise' : 'likely') : undefined} />
          <Tile label="Installed cost" dim={cm?.installed == null}
            value={cm?.installed != null ? inr(cm.installed) : x?.quote ? inr(x.quote.unit_price_inr) : '—'}
            sub={cm?.installed != null ? (c.budget_inr ? (cm.installed > c.budget_inr ? `${inr(cm.installed - c.budget_inr)} over the ${inr(c.budget_inr)} budget` : `within the ${inr(c.budget_inr)} budget`) : undefined)
              : x?.quote ? 'quoted pump price only' : 'no quote yet'} />
          <Tile label="Decide by" dim={decide == null}
            value={decide != null ? `Day ${decide}` : '—'}
            sub={decide != null ? String(ho!.deadlines.decide_by_basis || '') : 'set by the quote and the supplier’s hold'} />
        </div>
      </div>

      {/* next step, slim */}
      <div className="relative border-t border-white/12 bg-black/15 px-5 py-3.5 sm:px-7" id="guide">
        {next ? (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <div className="min-w-0 flex-1">
              <span className="text-[12.5px] font-bold tracking-[0.06em] text-mark uppercase">Next · step {iNext + 1} of {steps.length} · {ROLE_NAME[next.role]}’s turn</span>
              <div className="text-[15.5px] font-semibold text-white">{next.title} <span className="font-normal text-white/65">— {next.why}</span></div>
            </div>
            {goLabel && (
              <button type="button" onClick={onGo} className="inline-flex items-center gap-1.5 rounded-lg bg-mark px-4 py-2 text-[14px] font-bold text-ink hover:brightness-95">
                {goLabel}<ArrowRight className="size-4" />
              </button>
            )}
          </div>
        ) : (
          <div className="text-[15px] font-semibold">All {steps.length} steps done: the simulated order is released. <span className="font-normal text-white/70">Optional: in Purchase order, simulate a supplier change and watch the approvals get voided.</span></div>
        )}
        <div className="mt-3 flex gap-1" aria-hidden>{steps.map((s, i) => <span key={s.key} title={s.title} className={`h-1.5 flex-1 rounded-full ${s.done ? 'bg-mist' : i === iNext ? 'bg-mark' : 'bg-white/15'}`} />)}</div>
      </div>
    </section>
  )
}

/* ------------------------------------------------------------------ pump cards */
function Gauge({ q, sc, tone }: { q: number | null | undefined; sc?: Obj; tone: Tone }) {
  if (!sc) return null
  if (q == null) return <div className="text-[13.5px] text-unk">No operating point inside the published curve</div>
  const lo = Math.min(sc.q_min - 6, q - 2), hi = Math.max(sc.q_max + 4, q + 2)
  const pos = (v: number) => `${((v - lo) / (hi - lo)) * 100}%`
  const ok = q >= sc.q_min && q <= sc.q_max
  return (
    <div>
      <div className="flex items-baseline justify-between text-[13px]">
        <span className="text-slate">Flow on the worst day</span>
        <span className={`font-bold tabular-nums ${ok ? 'text-ink' : 'text-fail'}`}>{num(q)} m³/h</span>
      </div>
      <div className="relative mt-1.5 h-2.5 rounded-full bg-line2">
        <div className="absolute inset-y-0 rounded-full bg-pass/25" style={{ left: pos(sc.q_min), width: `calc(${pos(sc.q_max)} - ${pos(sc.q_min)})` }} />
        <div className={`absolute top-1/2 size-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-white ${ok ? BAR.pass : BAR.fail}`} style={{ left: pos(q) }} />
      </div>
      <div className="mt-1 text-[12px] text-slate">needs {sc.q_min}–{sc.q_max} m³/h{ok ? '' : ` · ${num(sc.q_min - q)} too little`}{tone === 'neutral' ? '' : ''}</div>
    </div>
  )
}

export function PumpCards() {
  const { c, go } = useReview()
  const w = worstScenario(c)
  const best = bestPump(c)
  const target = c.target_ready_day
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4" id="pumpCards">
      {cands(c).map((x) => {
        const v = verdict(x.classification)
        const tone: Tone = x.engineering ? v.tone : 'neutral'
        const I = ICON[tone]
        const op = opsOf(x).find((o) => o.scenario === w?.name)
        const cm = commercialOf(c, x.id)
        const isBest = best?.id === x.id
        const never = clean(x.classification) === 'INCOMPATIBLE'
        return (
          <article key={x.id} className={`flex flex-col overflow-hidden rounded-2xl border bg-white ${isBest ? 'border-teal shadow-[0_10px_30px_-18px_rgba(11,47,54,.55)]' : 'border-line'}`}>
            <div className={`h-1.5 ${x.engineering ? BAR[tone] : 'bg-line'}`} />
            <div className="flex flex-1 flex-col gap-3.5 px-4 pt-3.5 pb-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-[2rem] leading-none font-extrabold tracking-[-0.03em]">{letter(x.label)}</div>
                  <div className="mt-1 text-[12.5px] leading-snug text-slate">{pumpName(x)}{x.label.includes('(') ? <><br />{x.label.slice(x.label.indexOf('(') + 1, -1)}</> : null}</div>
                </div>
                {isBest && <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-mark-bg px-2 py-0.5 text-[12px] font-bold whitespace-nowrap text-ink"><Star className="size-3" />{best!.basis.startsWith('Recommended') ? 'Recommended' : 'Best so far'}</span>}
              </div>
              <div className={`flex items-center gap-2 rounded-lg px-2.5 py-2 ${SOFT[tone]}`}>
                <span className={`flex size-6 shrink-0 items-center justify-center rounded-full ${x.engineering ? BAR[tone] : 'bg-slate'} text-white`}><I className="size-3.5" strokeWidth={3} /></span>
                <span className={`text-[14.5px] font-bold ${TXT[tone]}`}>{x.engineering ? v.word : 'Not checked yet'}</span>
              </div>
              {x.modification && <div className="-mt-2 text-[12.5px] text-ink2">with a {modName(x.modification.type_id)}</div>}
              {x.engineering && <Gauge q={op?.q_m3h} sc={w} tone={tone} />}
              <div className="grid grid-cols-2 gap-2 text-[13px]">
                <div><div className="text-slate">Running by</div><div className="font-bold text-ink">{never ? 'never' : cm?.ready != null ? `day ${num(cm.ready, 0)}` : '—'}</div>
                  {cm?.prob != null && !never && <div className="text-slate">{Math.round(cm.prob * 100)}% by day {target}</div>}</div>
                <div><div className="text-slate">Cost</div><div className="font-bold text-ink">{cm?.installed != null ? inr(cm.installed) : x.quote ? inr(x.quote.unit_price_inr) : '—'}</div>
                  <div className="text-slate">{cm?.installed != null ? 'installed' : x.quote ? 'quoted pump' : 'no quote yet'}</div></div>
              </div>
              <p className="text-[13.5px] leading-snug text-ink2">{mainReason(x, c) || (inRange(op?.q_m3h, w) ? 'Passes every check Equiva can run.' : '')}</p>
              <button type="button" onClick={() => go('ENGINEER', 'analysis', x.id)} className="mt-auto inline-flex items-center gap-1 self-start text-[13.5px] font-semibold text-teal hover:underline">
                Open the engineering check <ArrowRight className="size-3.5" />
              </button>
            </div>
          </article>
        )
      })}
    </div>
  )
}
