/* Review dashboard: the engineer's screens (specification, candidate pumps, engineering check, recommendation).
   Port of frontend/views.js (requirements / candidates + stress card / analysis / decision). Every button calls the same
   endpoint with the same body as the classic dashboard; every number shown comes from the API. */
import { PumpCards } from '@/components/review/Hero'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Actions, Btn, Callout, Card, Empty, Fold, Lead, LineChart, PUMP_COLORS, Sources, Status, Synthetic, Table, Verdict, Word } from '@/components/review/kit'
import { type Obj, type Tone, candById, cands, checksOf, clean, cref, inr, letter, num, opsOf, scenarioName, status, useReview, verdict } from '@/lib/review'

/* ------------------------------------------------------------------ plain names */
const CHECK_NAME: Record<string, string> = {
  operating_flow: 'Flow in the real system', npsh_margin: 'Enough suction pressure (NPSH)', motor_loading: 'Motor not overloaded',
  voltage: 'Supply voltage', frequency: 'Supply frequency', phases: 'Phases', motor_max_kw: 'Motor size',
  discharge_size_dn: 'Outlet pipe size', discharge_orientation: 'Outlet direction', suction_size_dn: 'Inlet pipe size',
  flange_standard: 'Flange standard', flange_pressure_class: 'Flange pressure rating', casing_material: 'Casing material',
  fluid_temp: 'Water temperature range', casing_pressure: 'Casing pressure rating', max_footprint: 'Fits the plinth',
  spool_velocity: 'Water speed in the new spool', nozzle_loads: 'Pump nozzle loads', pipe_stress: 'Pipe stress',
  foundation_structural: 'Foundation / structure', hydraulic_transients: 'Water hammer (transients)',
  protection_coordination: 'Electrical protection settings', efficiency_curve: 'Efficiency curve', npshr_curve: 'NPSH curve', head_curve: 'Pump curve',
}
const checkName = (k: Obj) => {
  const key = String(k.requirement_key || '')
  if (CHECK_NAME[key]) return CHECK_NAME[key]
  if (key.startsWith('spool:')) { const m = String(k.message || key.slice(6)).split(':')[0]; return /spool/i.test(m) ? m : m + ' (for the spool)' }
  const m = String(k.message || '').split(':')[0]
  return m && m.length < 50 ? m : key.replaceAll('_', ' ')
}
const APPROVAL_NAME: Record<string, string> = {
  TECHNICAL: 'Engineering recommendation', COMMERCIAL: 'Spend approval', PROCUREMENT: 'Quote and terms verified',
  MODIFICATION: 'Change approved', ENGINEERING_CLEARANCE: 'Engineer sign-off',
}
const APPROVED_MSG: Record<string, string> = {
  TECHNICAL: 'Pump recommended: technical approval recorded', MODIFICATION: 'Spool change approved',
}
const MOD_TYPES: [string, string][] = [['discharge_spool', 'New discharge pipe spool'], ['adapter_reducer', 'Connection adapter / reducer'], ['mounting', 'Revised mounting'],
  ['alt_impeller', "Manufacturer's alternative impeller"], ['alt_motor', "Manufacturer's compatible motor"]]
export const modName = (t?: string | null) => (MOD_TYPES.find((m) => m[0] === t)?.[1] ?? (t || '').replaceAll('_', ' ')).toLowerCase()
const st = (k: Obj) => clean(k.status)
/** Strip internal codes out of values shown to people. */
const tidy = (s?: string | null) => (s == null ? '' : String(s).replace(/ENGINEERING_ASSUMPTION/g, 'engineering assumption').replace(/SYNTHETIC_DEMO/g, 'synthetic demo'))
const condName = (k: Obj) => (k.scenario === 'envelope' ? 'All conditions' : k.scenario ? scenarioName(k.scenario) : '—')
const REASON: [RegExp, string][] = [[/quotation/i, 'new quotes arrived'], [/modification/i, 'the change was applied'], [/supplier evidence|clarification|reply/i, 'the supplier answered'], [/requirement/i, 'the requirements changed']]
const reasonWord = (r: string) => (REASON.find(([re]) => re.test(r))?.[1] ?? r.replace(/^superseded by new /, ''))
/** Show "as written" only when the document's wording really differs from the value shown. */
const differs = (r: Obj) => !!r.original_text && (r.value == null || Number.parseFloat(String(r.original_text)) !== Number(r.value) || /;/.test(String(r.original_text)))
export const worstScenario = (c: Obj): Obj | undefined => [...(c.scenarios || [])].sort((a: Obj, b: Obj) => b.k_system - a.k_system)[0]
export const inRange = (q: number | null | undefined, sc?: Obj) => q != null && sc != null && q >= sc.q_min && q <= sc.q_max
export const pumpName = (x: Obj) => `${x.configuration?.manufacturer ?? ''} ${x.configuration?.model ?? ''}`.replace(/\s*\[SYNTHETIC\]/i, '').trim()
/** "Works" / "Does not work" for one pump, "work" / "do not work" for several. */
const plural = (word: string, n: number) => {
  const w = word.toLowerCase()
  if (n < 2) return w
  return w.replace(/^works/, 'work').replace(/^does not work/, 'do not work').replace(/^can't tell yet/, "can't be judged yet")
}
const listWords = (xs: string[]) => (xs.length <= 1 ? xs.join('') : xs.slice(0, -1).join(', ') + ' and ' + xs[xs.length - 1])

/** The first thing wrong with a pump, in one plain sentence (from its checks; nothing computed). */
export function mainReason(x: Obj, c: Obj): string {
  const checks = checksOf(x)
  const fails = checks.filter((k) => st(k) === 'FAIL' && k.mandatory)
  const flow = fails.find((k) => k.requirement_key === 'operating_flow')
  if (flow) return `${scenarioName(flow.scenario)}: delivers ${flow.observed}, needs ${flow.required}.`
  if (fails.length) return `${checkName(fails[0])}: ${fails[0].observed ?? '?'}, needs ${fails[0].required ?? '?'}${fails.length > 1 ? ` (and ${fails.length - 1} more)` : ''}.`
  const unk = checks.filter((k) => st(k) === 'UNKNOWN' && k.mandatory && k.category !== 'unsupported')
  if (unk.length) return `${checkName(unk[0])} cannot be checked yet: data is missing.`
  if (x.modification) return `Works only with a ${modName(x.modification.type_id)}.`
  if (!x.engineering && x.discovery?.shortfalls?.length) return x.discovery.shortfalls[0]
  const w = worstScenario(c), op = opsOf(x).find((o) => o.scenario === w?.name)
  return op && op.q_m3h != null ? `${num(op.q_m3h)} m³/h on the worst day; passes every check Equiva can run.` : ''
}

function Picker({ list, sel, onPick }: { list: Obj[]; sel?: string; onPick: (id: string) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Pump">
      <span className="text-[14px] text-slate">Pump:</span>
      {list.map((x) => {
        const v = verdict(x.classification)
        return (
          <button key={x.id} type="button" onClick={() => onPick(x.id)}
            className={`rounded-lg border px-3 py-1.5 text-[14px] ${x.id === sel ? 'border-teal bg-aqua font-bold text-ink' : 'border-line bg-white text-ink2 hover:bg-surface'}`}>
            <b>{letter(x.label)}</b> <span className={v.tone === 'pass' ? 'text-pass' : v.tone === 'fail' ? 'text-fail' : v.tone === 'unk' ? 'text-unk' : 'text-slate'}>· {v.word}</span>
          </button>
        )
      })}
    </div>
  )
}

function useGet<T = Obj>(path: string | null, deps: unknown[]): { data: T | null; err: string | null } {
  const { call } = useReview()
  const [state, setState] = useState<{ data: T | null; err: string | null }>({ data: null, err: null })
  useEffect(() => {
    let live = true
    if (!path) { setState({ data: null, err: null }); return }
    call<T>(path).then((d) => live && setState({ data: d, err: null })).catch((e) => live && setState({ data: null, err: (e as Error).message }))
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps])
  return state
}

/* ================================================================== SPECIFICATION */
export function Requirements() {
  const { c, docs, run, call, role } = useReview()
  const specs = docs.filter((d) => d.kind === 'spec')
  const plates = docs.filter((d) => d.kind === 'nameplate')
  const reqs: Obj[] = c.requirements
  const flagged = reqs.filter((r) => r.ambiguity || r.conflict)
  const oe = c.original_equipment
  const [file, setFile] = useState<File | null>(null)
  const [kind, setKind] = useState('spec')

  const upload = () => run(async () => {
    if (!file) throw new Error('Choose a file first')
    const fd = new FormData(); fd.append('file', file); fd.append('kind', kind)
    const r = await fetch(`/api/cases/${c.id}/documents`, { method: 'POST', body: fd, headers: { 'X-Demo-Role': role, 'X-Demo-User': `demo-${role.toLowerCase()}` } })
    if (!r.ok) throw new Error(`Upload failed (HTTP ${r.status})`)
    return r.json()
  }, 'Uploaded')

  return (
    <>
      <Lead>
        {reqs.length
          ? <>Equiva read <b>{reqs.length} requirements</b> from the specification, each with the page it came from.{' '}
            {flagged.length ? <>{flagged.length === 1 ? 'One needs' : `${flagged.length} need`} an engineer’s decision: <b>{listWords(flagged.map((r) => r.label))}</b>.</> : 'None of them is ambiguous.'}</>
          : 'Equiva reads the specification and lists every requirement with the page it came from. Nothing has been read yet.'}
      </Lead>

      <Card title="Specification and documents" note="Equiva quotes the page and the exact words for every value, and flags unclear units or conflicting revisions instead of guessing.">
        <Actions>
          {specs.map((d) => (
            <Btn key={d.id} guide="extract" primary={!reqs.length}
              onRun={() => run(() => call<Obj>(`/api/cases/${c.id}/extract`, { body: { document_id: d.id } }), (r: Obj) => `Read ${r.requirements.length} requirements (${String(r.mode).toLowerCase()})`)}>
              Read requirements from {d.title}
            </Btn>
          ))}
          {plates.map((d) => (
            <Btn key={d.id} onRun={() => run(() => call(`/api/cases/${c.id}/nameplate`, { body: { document_id: d.id } }), 'Nameplate read')}>Read the old pump’s nameplate photo</Btn>
          ))}
        </Actions>
        <div className="mt-3">
          <Fold title="Upload another document">
            <div className="flex flex-wrap items-center gap-2 text-[14px]">
              <input type="file" accept=".pdf,.png,.jpg,.jpeg" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
              <select value={kind} onChange={(e) => setKind(e.target.value)} className="rounded-lg border border-line px-2 py-1.5" aria-label="Document type">
                <option value="spec">Specification</option><option value="datasheet">Datasheet</option><option value="drawing">Drawing</option>
                <option value="schedule">Schedule</option><option value="nameplate">Nameplate photo</option><option value="delivery_nameplate">Delivered-unit nameplate</option>
              </select>
              <Btn small onRun={upload}>Upload</Btn>
            </div>
          </Fold>
        </div>
      </Card>

      {flagged.length > 0 && (
        <Card title="Needs your decision" note="Equiva will not pick a value when the documents disagree or a unit is unclear. Confirm what applies; it is recorded in the audit trail.">
          <div className="space-y-4">{flagged.map((r) => <ConfirmReq key={r.key} r={r} />)}</div>
        </Card>
      )}

      {c.scenarios.length > 0 && (
        <Card title="When the pump must work" note="The specification describes three operating conditions. A substitute has to deliver the allowed flow in every one of them, not only on a normal day.">
          <Table head={['Condition', 'Allowed flow', 'System resistance', 'Source']} rows={c.scenarios.map((s: Obj) => [
            <><b>{scenarioName(s.name)}</b><div className="text-[13px] text-slate">{s.name}</div></>,
            <span className="whitespace-nowrap">{s.q_min}–{s.q_max} m³/h</span>,
            <span className="text-[13.5px] text-ink2">K = {s.k_system}</span>,
            <Sources ev={s.evidence} label="Source" />,
          ])} />
          <p className="mt-2 text-[13px] text-slate">Closed, filled loop: head needed = K × flow² (flow in m³/h, head in m).</p>
        </Card>
      )}

      <Card title="Requirements" note={reqs.length ? `Revision ${c.requirements_revision} of the requirements. "As written" shows the wording in the document when it differs.` : undefined}>
        {reqs.length ? (
          <Table head={['Requirement', 'Value', 'Type', 'Status', 'Source']} rows={reqs.map((r) => [
            <b className="font-semibold">{r.label}</b>,
            <>{r.value ?? '—'} {r.unit || ''}{differs(r) && <div className="text-[13px] text-slate">as written: {r.original_text}</div>}</>,
            r.mandatory ? 'Must have' : <span className="text-slate">Preferred</span>,
            r.ambiguity || r.conflict ? <Word tone="unk">Needs a decision</Word> : <Word tone="pass">Clear</Word>,
            <Sources ev={r.evidence} label="Source" />,
          ])} />
        ) : <Empty>Not read yet. Use “Read requirements” above.</Empty>}
      </Card>

      <Fold title="The old pump’s nameplate" note={oe ? 'read from a photo by the vision model' : 'not read yet'}>
        {oe ? (
          <>
            <Table head={['Field', 'Read as', 'Confidence', '']} rows={Object.entries(oe.fields as Obj).map(([k, v]) => {
              const rev = (oe.needs_review || []).includes(k)
              return [k.replaceAll('_', ' '), v === null ? <span className="text-slate">not legible</span> : String(v),
                <Word tone={rev ? 'unk' : 'pass'}>{num(oe.field_confidence?.[k], 2)}</Word>, rev ? <ConfirmPlate field={k} /> : null]
            })} />
            {oe.fields.tag && oe.fields.tag !== c.equipment_tag && <p className="mt-2 text-[13px] text-slate">Photo taken of the sister unit {oe.fields.tag}.</p>}
          </>
        ) : <Empty>No nameplate read yet.</Empty>}
      </Fold>
    </>
  )
}

function ConfirmReq({ r }: { r: Obj }) {
  const { c, run, call } = useReview()
  const [v, setV] = useState(String(r.value ?? '')), [u, setU] = useState(r.unit || ''), [n, setN] = useState('')
  return (
    <div className="rounded-lg border border-unk/25 bg-unk-bg px-4 py-3">
      <div className="font-semibold text-ink">{r.label}</div>
      <p className="mt-0.5 text-[14px] text-ink2">{r.conflict || r.ambiguity}</p>
      <div className="mt-2 flex flex-wrap items-center gap-2 text-[14px]">
        <input value={v} onChange={(e) => setV(e.target.value)} aria-label="Confirmed value" placeholder="value" className="w-28 rounded-lg border border-line bg-white px-2 py-1.5" />
        <input value={u} onChange={(e) => setU(e.target.value)} aria-label="Unit" placeholder="unit" className="w-20 rounded-lg border border-line bg-white px-2 py-1.5" />
        <input value={n} onChange={(e) => setN(e.target.value)} aria-label="Basis / note" placeholder="why (basis / note)" className="min-w-48 flex-1 rounded-lg border border-line bg-white px-2 py-1.5" />
        <Btn small onRun={() => {
          const num_ = Number(v)
          return run(() => call(`/api/cases/${c.id}/requirements/${encodeURIComponent(r.key)}/confirm`, { body: { value: v !== '' && !Number.isNaN(num_) ? num_ : v, unit: u || null, note: n || 'confirmed by engineer' } }),
            'Confirmed and recorded in the audit trail')
        }}>Confirm</Btn>
        <Sources ev={r.evidence} />
      </div>
    </div>
  )
}

function ConfirmPlate({ field }: { field: string }) {
  const { c, run, call } = useReview()
  const [v, setV] = useState('')
  return (
    <span className="inline-flex items-center gap-2">
      <input value={v} onChange={(e) => setV(e.target.value)} aria-label={`Confirm ${field}`} placeholder="confirm" className="w-24 rounded-lg border border-line px-2 py-1" />
      <Btn small onRun={() => run(() => call(`/api/cases/${c.id}/nameplate/confirm`, { body: { field, value: v } }), 'Field confirmed by an engineer')}>Confirm</Btn>
    </span>
  )
}

/* ================================================================== CANDIDATE PUMPS */
export function Candidates() {
  const { c, run, call, go } = useReview()
  const cs = cands(c)
  const checked = cs.filter((x) => x.engineering)
  const w = worstScenario(c)
  const groups = useMemo(() => {
    const g: Record<string, string[]> = {}
    for (const x of checked) (g[verdict(x.classification).word] ??= []).push(letter(x.label))
    return g
  }, [checked])

  return (
    <>
      <Lead>
        {!cs.length ? 'Find pumps that could replace the late one, read their datasheets, then check each one against the real system.'
          : !checked.length ? <>{cs.length} possible pumps found. Read their datasheets and check them against the real system (buttons 2 and 3).</>
          : <><b>Matching the datasheet is not the same as working in the system.</b> All {cs.length} pumps match the duty on paper; checked against the real system:{' '}
            {Object.entries(groups).map(([word, ls], i) => <span key={word}>{i ? '; ' : ''}<b>{listWords(ls)}</b> {plural(word, ls.length)}</span>)}.</>}
      </Lead>

      <Card title="Candidate pumps" right={<span className="text-[13px] text-slate">Catalogue and suppliers are <Synthetic /></span>}>
        <Actions>
          <Btn guide="discover" primary={!cs.length} onRun={() => run(() => call<Obj>(`/api/cases/${c.id}/discover`, { method: 'POST' }), (r: Obj) => `${r.candidates.length} pumps found`)}>1 · Find candidate pumps</Btn>
          <Btn guide="submittals" onRun={() => run(() => call(`/api/cases/${c.id}/submittals`, { method: 'POST' }), 'Datasheets read and compared with the spec')}>2 · Read their datasheets</Btn>
          <Btn guide="verify" onRun={() => run(() => call(`/api/cases/${c.id}/verify`, { method: 'POST' }), 'Every pump checked against the real system')}>3 · Check against the real system</Btn>
        </Actions>
        <div className="mt-4">
          {cs.length ? (<>
            <PumpCards />
            <div className="mt-4"><Fold title="All pumps in one table" note="the same results, side by side">
            <Table head={['Pump', 'Does it work?', `Flow on the worst day${w ? ` (needs ${w.q_min}–${w.q_max})` : ''}`, 'Datasheet vs spec', 'Quote', 'Why']} rows={cs.map((x) => {
              const op = opsOf(x).find((o) => o.scenario === w?.name)
              const sub = x.submittal
              const diffs = sub ? (sub.lines || []).filter((l: Obj) => ['DEVIATES', 'MISSING'].includes(clean(l.compliance))).length : 0
              return [
                <button type="button" className="text-left" onClick={() => go('ENGINEER', 'analysis', x.id)} title="Open the engineering check">
                  <b className="text-[16px] text-teal hover:underline">{letter(x.label)} ›</b>{x.label.includes('(') && <span className="ml-1 text-[13px] text-slate">{x.label.slice(x.label.indexOf('('))}</span>}
                  <div className="text-[13px] text-slate">{pumpName(x)}</div>
                  {x.configuration_revision > 1 && <div className="text-[12.5px] text-slate">supplier revision {x.configuration_revision}</div>}
                </button>,
                x.engineering ? <><Verdict cls={x.classification} />{x.modification && <div className="text-[13px] text-slate">with {modName(x.modification.type_id)}</div>}</> : <span className="text-slate">not checked yet</span>,
                op ? (op.q_m3h == null ? <Word tone="unk">no point on the curve</Word>
                  : <Word tone={inRange(op.q_m3h, w) ? 'pass' : 'fail'} dot={false}>{num(op.q_m3h)} m³/h{inRange(op.q_m3h, w) ? '' : ' ✗'}</Word>) : <span className="text-slate">—</span>,
                sub ? (diffs ? <><Word tone="unk">{diffs} difference{diffs > 1 ? 's' : ''}</Word>{sub.undeclared_deviations?.length ? <div className="text-[13px] text-fail">{sub.undeclared_deviations.length} not declared by the supplier</div> : null}</> : <Word tone="pass">matches</Word>) : <span className="text-slate">—</span>,
                x.quote ? <span className="whitespace-nowrap">{inr(x.quote.unit_price_inr)}<div className="text-[13px] text-slate">{x.quote.lead_time_days_min}–{x.quote.lead_time_days_max} days</div></span> : <span className="text-slate">no quote yet</span>,
                <span className="text-[14px] text-ink2">{mainReason(x, c)}</span>,
              ]
            })} />
            </Fold></div>
          </>) : <Empty>No pumps yet. Start with “1 · Find candidate pumps” (after the specification has been read).</Empty>}
        </div>
      </Card>

      {checked.length > 0 && <StressTest />}
    </>
  )
}

/* Stress test: what-if slider over the worst-day resistance; every flow comes from GET /stress-test. */
function StressTest() {
  const { c } = useReview()
  const ver = cands(c).map((x) => `${x.id}:${x.configuration_revision}:${x.classification}:${x.modification?.id ?? ''}`).join('|')
  const { data: x } = useGet<Obj>(`/api/cases/${c.id}/stress-test`, [ver])
  const [i, setI] = useState<number | null>(null)
  if (!x) return <Card id="stressCard" title="Stress test: what if the system gets dirtier?"><Empty>Loading the stress test…</Empty></Card>
  if (!x.available) return null
  const pumps: Obj[] = x.pumps.filter((p: Obj) => p.flows)
  if (!pumps.length) return null
  const sc = x.scenario
  const xs: number[] = x.factors.map((f: number) => Math.round(f * 100))
  const i0 = x.factors.indexOf(1)
  const at = i ?? i0
  const ys = pumps.flatMap((p) => p.flows.filter((v: number | null) => v != null)) as number[]
  const yr = [Math.floor((Math.min(sc.q_min, ...ys) - 2) / 5) * 5, Math.ceil((Math.max(sc.q_max, ...ys) + 2) / 5) * 5]
  const yt = Array.from({ length: (yr[1] - yr[0]) / 5 + 1 }, (_, k) => yr[0] + k * 5)
  const margin = (p: Obj): ReactNode => {
    if (p.margin_pct == null) return p.flows.every((v: number | null) => v != null && v >= sc.q_min) ? 'stays above the minimum across the whole range' : ''
    if (p.margin_pct < 0) return <><span className="font-semibold text-fail">already fails on the spec’s worst day</span> (it needs {Math.abs(p.margin_pct).toFixed(1)} % less resistance)</>
    return <>keeps working up to <b>+{p.margin_pct.toFixed(1)} %</b> more resistance</>
  }
  return (
    <Card id="stressCard" title="Stress test: what if the system gets dirtier?"
      note={<>On the spec’s worst day ({scenarioName(sc.name).replace(/^Worst day \(|\)$/g, '').toLowerCase()}) every pump must still deliver <b>{sc.q_min}–{sc.q_max} m³/h</b>. Drag the slider to make the system more (or less) resistive than that and watch each pump’s flow.</>}>
      <div className="text-[15px]">System resistance: <b>{xs[at]} %</b> <span className="text-slate">of the spec’s worst day</span></div>
      <input id="stressRange" type="range" min={0} max={xs.length - 1} step={1} value={at} onChange={(e) => setI(Number(e.target.value))} aria-label="System resistance" className="mt-2 w-full accent-teal" />
      <div className="flex justify-between text-[13px] text-slate"><span>cleaner ({xs[0]} %)</span><span>spec’s worst day (100 %)</span><span>much dirtier ({xs[xs.length - 1]} %)</span></div>
      <div className="mt-3">
        <LineChart height={300}
          series={pumps.map((p, k) => ({ name: letter(p.label), color: PUMP_COLORS[k % PUMP_COLORS.length], points: xs.map((xx, j) => [xx, p.flows[j]] as [number, number | null]) }))}
          x={{ label: 'System resistance (% of the spec’s worst day)', min: xs[0], max: xs[xs.length - 1], ticks: [80, 90, 100, 110, 120, 130, 140, 150, 160].filter((t) => t >= xs[0] && t <= xs[xs.length - 1]), suffix: ' %' }}
          y={{ label: 'Flow (m³/h)', min: yr[0], max: yr[1], ticks: yt }}
          bands={[{ y0: sc.q_min, y1: sc.q_max, color: 'rgba(18,119,61,.08)' }]}
          hlines={[{ y: sc.q_min, color: '#bf2b1d', label: `minimum ${sc.q_min} m³/h`, dash: true }]}
          vlines={[{ x: 100, color: '#b8c0c8', label: 'spec’s worst day' }, { x: xs[at], color: '#101418', dash: true }]}
          markers={pumps.map((p, k) => ({ x: xs[at], y: p.flows[at], color: PUMP_COLORS[k % PUMP_COLORS.length] })).filter((m) => m.y != null) as { x: number; y: number; color: string }[]} />
      </div>
      <div className="mt-3">
        <Table head={['Pump', 'Flow here', '', 'Margin on the spec’s worst day']} rows={pumps.map((p, k) => {
          const q = p.flows[at]
          const s = q == null ? <Word tone="unk">no point inside the published curve</Word> : q < sc.q_min ? <Word tone="fail">too little flow</Word> : q > sc.q_max ? <Word tone="unk">too much flow</Word> : <Word tone="pass">in range</Word>
          const other = clean(p.classification) === 'INCOMPATIBLE' && p.flow_at_worst_day != null && p.flow_at_worst_day >= sc.q_min
          return [
            <><b style={{ color: PUMP_COLORS[k % PUMP_COLORS.length] }}>{letter(p.label)}</b>{p.modification && <div className="text-[13px] text-slate">with {modName(p.modification)}</div>}</>,
            <span className="whitespace-nowrap tabular-nums">{q == null ? '—' : `${num(q)} m³/h`}</span>, s,
            <>{margin(p)}{other && <div className="text-[13px] text-slate">Does not work anyway: it fails other checks (see Engineering check).</div>}</>,
          ]
        })} />
      </div>
      <p className="mt-2 text-[13px] text-slate">{x.label}</p>
    </Card>
  )
}

/* ================================================================== ENGINEERING CHECK */
export function Analysis() {
  const { c, cand, setCand, go } = useReview()
  const list = cands(c).filter((x) => x.engineering || x.submittal)
  if (!list.length) return (
    <>
      <Lead>Each pump is checked here against the real system: flow in every condition, suction, motor and connections.</Lead>
      <Card><Empty>No pump has been checked yet. <button type="button" className="font-semibold text-teal hover:underline" onClick={() => go('ENGINEER', 'candidates')}>Go to Candidate pumps</button> and run steps 1–3.</Empty></Card>
    </>
  )
  const x = candById(c, cand) && list.some((l) => l.id === cand) ? candById(c, cand)! : (list.find((l) => letter(l.label) === 'C') || list[0])
  return (
    <>
      <Picker list={list} sel={x.id} onPick={(id) => setCand(id)} />
      <PumpCheck key={x.id} x={x} />
    </>
  )
}

function PumpCheck({ x }: { x: Obj }) {
  const { c, rfqs, run, call } = useReview()
  const checks = checksOf(x)
  const w = worstScenario(c)
  const v = verdict(x.classification)
  const wop = opsOf(x).find((o) => o.scenario === w?.name)
  const clearedSet = new Set(c.approvals.filter((a: Obj) => a.kind === 'ENGINEERING_CLEARANCE' && a.decision === 'APPROVED' && !a.voided_reason && a.candidate_id === x.id).map((a: Obj) => a.check_id))
  const open = checks.filter((k) => ['FAIL', 'UNKNOWN'].includes(st(k)))
  const unknownOpen = checks.filter((k) => st(k) === 'UNKNOWN' && !clearedSet.has(cref(k)))
  const openActive = open.filter((k) => !clearedSet.has(cref(k)))
  const needsSignoff = (k: Obj) => st(k) === 'UNKNOWN' && (k.mandatory || k.category === 'unsupported')
  const fixable = checks.some((k) => k.resolvable_by_modification)
  const sub = x.submittal
  const subDiffs: Obj[] = sub ? (sub.lines || []).filter((l: Obj) => ['DEVIATES', 'MISSING', 'AMBIGUOUS'].includes(clean(l.compliance))) : []
  const [note, setNote] = useState('Reviewed by responsible engineer - synthetic demo clearance input')

  const lead = (() => {
    const name = <b>Pump {letter(x.label)}</b>
    if (!x.engineering) return <>{name} has not been checked against the system yet.</>
    const flowTxt = wop && wop.q_m3h != null && w
      ? <>On the worst day (fouled strainers) it delivers <b>{num(wop.q_m3h)} m³/h</b>; the system needs {w.q_min}–{w.q_max}.</> : null
    const cls = clean(x.classification)
    const unsupp = unknownOpen.filter((k) => k.category === 'unsupported')
    const missing = [...new Set(unknownOpen.filter((k) => k.category !== 'unsupported' && k.mandatory).map((k) => checkName(k)))]
    const tail = cls === 'INCOMPATIBLE' ? null : <>
      {missing.length ? <> Data is missing for: <b>{listWords(missing)}</b>; ask the supplier below.</> : null}
      {unsupp.length ? <> {unsupp.length} check{unsupp.length > 1 ? 's' : ''} Equiva cannot do itself need an engineer’s sign-off before ordering.</> : null}</>
    const phrase = cls === 'CONDITIONAL_EQUIVALENT' ? 'works, but only with conditions' : cls === 'INSUFFICIENT_EVIDENCE' ? 'cannot be judged yet: data is missing' : v.word.toLowerCase()
    return <>{name} <span className={v.tone === 'pass' ? 'text-pass' : v.tone === 'fail' ? 'text-fail' : 'text-unk'}><b>{phrase}</b></span>{x.modification ? <>: it needs a {modName(x.modification.type_id)}</> : null}. {flowTxt}{tail}</>
  })()

  const clearAll = () => run(async () => {
    const targets = checks.filter((k) => st(k) === 'UNKNOWN' && !clearedSet.has(cref(k)))
    for (const k of targets) await call(`/api/cases/${c.id}/approvals`, { body: { kind: 'ENGINEERING_CLEARANCE', decision: 'APPROVED', candidate_id: x.id, check_id: cref(k), comments: note } })
    return targets.length
  }, (n: number) => `${n} sign-off${n === 1 ? '' : 's'} recorded`)

  return (
    <>
      <Lead>{lead}</Lead>

      <Card title={<>{x.label} · {pumpName(x)}</>}
        note={<>Configuration {x.configuration?.configuration_code} · {x.configuration_revision > 1 ? <b>supplier revision {x.configuration_revision}</b> : 'revision 1'} · <Synthetic /></>}
        right={<Verdict cls={x.classification} />}>
        <p className="text-[14.5px] text-ink2">{v.long}{x.modification ? ` Checked with the ${modName(x.modification.type_id)} in place.` : ''}</p>
        {x.invalidated?.length > 0 && (
          <p className="mt-1 text-[13px] text-slate">Checked again automatically {x.invalidated.length} time{x.invalidated.length > 1 ? 's' : ''}, after: {[...new Set(x.invalidated.map((i: Obj) => reasonWord(String(i.reason))))].join('; ')}.</p>
        )}
      </Card>

      {x.engineering && <WhereItRuns x={x} />}

      {x.engineering && (
        <Card title={openActive.length ? `What still needs attention (${openActive.length})` : open.length ? 'Everything open has been signed off' : 'Every check passes'}
          note="Unknown is never treated as a pass. Checks Equiva cannot do itself (nozzle loads, pipe stress, foundations, water hammer, protection settings) need a named engineer’s sign-off before anything is ordered.">
          {open.length ? (
            <Table head={['Check', 'Condition', 'Needs', 'Found', 'Result', '']} rows={open.map((k) => [
              <><b className="font-semibold">{checkName(k)}</b>{k.resolvable_by_modification && <div className="text-[13px] text-slate">fixable with a {modName(k.resolvable_by_modification)}</div>}{!k.mandatory && <div className="text-[13px] text-slate">not mandatory: a warning</div>}</>,
              <span className="text-[14px]">{condName(k)}</span>,
              <span className="text-[14px]">{k.category === 'unsupported' ? 'specialist analysis' : tidy(k.required) || '—'}</span>,
              <span className="text-[14px]">{tidy(k.observed) || '—'}</span>,
              clearedSet.has(cref(k)) ? <span className="whitespace-nowrap"><Word tone="pass">Signed off</Word></span> : <><span className="whitespace-nowrap"><Status s={k.status} /></span>{st(k) === 'UNKNOWN' && k.category === 'unsupported' && <div className="text-[13px] text-slate">not analysed by Equiva</div>}</>,
              <span className="flex flex-col items-start gap-1">
                {needsSignoff(k) && !clearedSet.has(cref(k)) && (
                  <Btn small onRun={() => run(() => call(`/api/cases/${c.id}/approvals`, { body: { kind: 'ENGINEERING_CLEARANCE', decision: 'APPROVED', candidate_id: x.id, check_id: cref(k), comments: note } }), 'Sign-off recorded')}>Record sign-off</Btn>
                )}
                <Sources ev={[...(k.spec_evidence || []), ...(k.submittal_evidence || [])]} />
              </span>,
            ])} />
          ) : <Callout tone="pass" title="No failed or unknown checks." />}
          {unknownOpen.length > 0 && (
            <div className="mt-4 rounded-lg border border-line bg-surface px-4 py-3">
              <label className="text-[13.5px] font-semibold text-ink" htmlFor="clrNote">Justification, evidence and authority for the sign-off (required)</label>
              <div className="mt-1.5 flex flex-wrap items-center gap-2">
                <input id="clrNote" value={note} onChange={(e) => setNote(e.target.value)} className="min-w-64 flex-1 rounded-lg border border-line bg-white px-3 py-2 text-[14px]" />
                <Btn guide="clearall" onRun={clearAll}>Record sign-off for all {unknownOpen.length} open unknowns</Btn>
              </div>
            </div>
          )}
        </Card>
      )}

      {sub && (
        <Card title="Datasheet compared with the specification"
          note={subDiffs.length ? undefined : 'The supplier’s datasheet matches the specification on every item compared.'}>
          {subDiffs.length > 0 && (
            <div className="space-y-2">
              {subDiffs.map((l) => (
                <div key={l.id || l.requirement_key} className={`rounded-lg border px-4 py-3 ${l.deviation_declared_by_vendor === false ? 'border-fail/25 bg-fail-bg' : 'border-unk/25 bg-unk-bg'}`}>
                  <div className="font-semibold">{checkName(l)}: <span className="font-normal">spec says <b>{l.required || '—'}</b>, datasheet says <b>{l.observed || 'nothing'}</b>.</span></div>
                  <div className="mt-0.5 text-[14px] text-ink2">
                    {clean(l.compliance) === 'MISSING' ? 'The datasheet leaves this out.' : clean(l.compliance) === 'AMBIGUOUS' ? 'The datasheet is unclear here.' : 'The pump differs from the specification.'}
                    {l.deviation_declared_by_vendor === false && <b className="text-fail"> The supplier did not declare this difference.</b>}
                    {l.deviation_declared_by_vendor === true && ' The supplier declared it.'}
                  </div>
                  <div className="mt-1 flex flex-wrap gap-x-4"><Sources ev={l.spec_evidence} label="Spec source" /><Sources ev={l.submittal_evidence} label="Datasheet source" /></div>
                </div>
              ))}
            </div>
          )}
          <div className="mt-3">
            <Fold title={`All ${(sub.lines || []).length} items compared`} note={String(sub.mode || '').toLowerCase()}>
              <Table head={['Item', 'Specification', 'Datasheet', 'Result', 'Declared?']} rows={(sub.lines || []).map((l: Obj) => [
                checkName(l), <span className="text-[14px]">{l.required}</span>, <span className="text-[14px]">{l.observed || '—'}</span>, <Status s={l.compliance} />,
                l.deviation_declared_by_vendor == null ? '' : l.deviation_declared_by_vendor ? 'yes' : <b className="text-fail">no</b>,
              ])} />
            </Fold>
          </div>
        </Card>
      )}

      {(fixable || x.modification) ? <TryChange x={x} /> : x.engineering && <TryChange x={x} folded />}

      <AskSupplier x={x} rfqs={rfqs} />

      {x.engineering && (
        <Fold title={`All ${checks.length} checks`} note={`${checks.filter((k) => st(k) === 'PASS').length} OK · ${checks.filter((k) => st(k) === 'FAIL').length} fail · ${checks.filter((k) => st(k) === 'UNKNOWN').length} unknown`}>
          <Table head={['Check', 'Condition', 'Needs', 'Found', 'Margin', 'Result', 'Detail']} rows={checks.map((k) => [
            <>{checkName(k)}{!k.mandatory && <div className="text-[12.5px] text-slate">not mandatory</div>}</>, <span className="text-[14px]">{condName(k)}</span>,
            <span className="text-[14px]">{tidy(k.required) || '—'}</span>, <span className="text-[14px]">{tidy(k.observed) || '—'}</span>,
            <span className="tabular-nums">{k.margin == null ? '' : num(k.margin)}</span>, <Status s={k.status} />,
            <span className="text-[13.5px] text-ink2">{tidy(k.message)}
              {(k.calc_evidence || []).length > 0 && <div className="mt-1 text-[12.5px] text-slate">Calculation: {(k.calc_evidence as Obj[]).map((e) => e.excerpt).join(' · ')}</div>}
              <div className="mt-1"><Sources ev={[...(k.spec_evidence || []), ...(k.submittal_evidence || [])]} /></div></span>,
          ])} />
        </Fold>
      )}

      <Fold title="Draft documents" note="deviation notice and substitution request">
        <div className="flex flex-wrap gap-2">
          <a className="rounded-lg border border-line px-3 py-1.5 text-[14px] font-semibold hover:bg-surface" target="_blank" rel="noreferrer" href={`/api/cases/${encodeURIComponent(c.id)}/deviation-notice.html?candidate_id=${encodeURIComponent(x.id)}`}>Deviation notice (draft)</a>
          {!x.is_original && <a className="rounded-lg border border-line px-3 py-1.5 text-[14px] font-semibold hover:bg-surface" target="_blank" rel="noreferrer" href={`/api/cases/${encodeURIComponent(c.id)}/substitution-request.html?candidate_id=${encodeURIComponent(x.id)}`}>Substitution request (draft)</a>}
        </div>
      </Fold>
    </>
  )
}

/* Pump curve, system curves and operating points (from GET /envelope), plus the plain per-condition table. */
const SC_COLOR: Record<string, string> = { 'Low resistance': '#5b9be6', Nominal: '#2563c4', 'High resistance': '#123a73' }
function WhereItRuns({ x }: { x: Obj }) {
  const { c } = useReview()
  const { data: env, err } = useGet<Obj>(`/api/cases/${c.id}/candidates/${x.id}/envelope`, [x.configuration_revision, x.modification?.id, x.classification])
  const r = env?.envelope?.result || null
  const ops: Obj[] = r?.operating_points || opsOf(x)
  const w = worstScenario(c)
  const series = r ? [
    ...(r.curve_plot ? [{ name: 'Pump curve (published range)', color: '#101418', points: (r.curve_plot.q as number[]).map((q, i) => [q, r.curve_plot.h[i]] as [number, number | null]), width: 3 }] : []),
    ...Object.entries(r.system_curves || {}).map(([name, s]: [string, any]) => ({
      name: `${scenarioName(name)}${env?.with_modification ? ' (with spool)' : ''}`, color: SC_COLOR[name] || '#66717d', dash: true,
      points: (s.q as number[]).map((q, i) => [q, s.h[i]] as [number, number | null]),
    })),
  ] : []
  return (
    <Card title="Where the pump actually runs"
      note="The pump runs where its curve meets the system’s curve. Equiva finds that point for each condition, only inside the range the supplier published, and never extends the curve.">
      {r ? (
        <LineChart height={330} series={series}
          x={{ label: 'Flow (m³/h)', min: 60, max: 125, ticks: [60, 70, 80, 90, 100, 110, 120] }}
          y={{ label: 'Head (m)', min: 0, max: 70, ticks: [0, 10, 20, 30, 40, 50, 60, 70] }}
          bands={[
            ...(r.curve_plot?.q_min_valid ? [{ x0: 60, x1: r.curve_plot.q_min_valid, color: 'rgba(102,113,125,.07)' }] : []),
            ...(w ? [{ x0: w.q_min, x1: w.q_max, color: 'rgba(255,216,74,.22)' }] : []),
          ]}
          vlines={w ? [{ x: w.q_min, color: '#9a5b00', label: `worst day: ${w.q_min}–${w.q_max} m³/h allowed` }] : []}
          markers={ops.filter((o) => o.q_m3h != null).map((o) => {
            const sc = c.scenarios.find((s: Obj) => s.name === o.scenario)
            return { x: o.q_m3h, y: o.h_m, color: inRange(o.q_m3h, sc) ? '#12773d' : '#bf2b1d', label: num(o.q_m3h) }
          })} />
      ) : <Empty>{err ? `Chart unavailable: ${err}` : 'Loading the curves…'}</Empty>}
      <div className="mt-3">
        <Table head={['Condition', 'Allowed flow', 'Flow it delivers', 'In range?']} rows={c.scenarios.map((s: Obj) => {
          const o = ops.find((op) => op.scenario === s.name)
          const q = o?.q_m3h
          return [
            <><b className="font-semibold">{scenarioName(s.name)}</b><div className="text-[13px] text-slate">{s.name}</div></>,
            <span className="whitespace-nowrap">{s.q_min}–{s.q_max} m³/h</span>,
            <span className="whitespace-nowrap tabular-nums">{q == null ? '—' : `${num(q)} m³/h`}{o?.h_m != null && <span className="text-[13px] text-slate"> at {num(o.h_m)} m</span>}</span>,
            q == null ? <Word tone="unk">No point inside the published curve</Word> : inRange(q, s) ? <Word tone="pass">Yes</Word>
              : <Word tone="fail">No: {q < s.q_min ? `${num(s.q_min - q)} m³/h too little` : `${num(q - s.q_max)} m³/h too much`}</Word>,
          ]
        })} />
      </div>
    </Card>
  )
}

function ChangeFrame({ folded, intro, children }: { folded: boolean; intro: string; children: ReactNode }) {
  return folded
    ? <Fold title="Try a permitted change" note="none of this pump’s failures is fixable by an allowed change"><p className="mb-3 text-[14px] text-slate">{intro}</p>{children}</Fold>
    : <Card title="Try a permitted change" note={intro}>{children}</Card>
}

function TryChange({ x, folded = false }: { x: Obj; folded?: boolean }) {
  const { c, run, call, toast } = useReview()
  const defDk = c.inputs?.modification_inputs?.discharge_spool?.delta_k
  const [type, setType] = useState('discharge_spool')
  const [dk, setDk] = useState<string>(defDk != null ? String(defDk) : '')
  const [sim, setSim] = useState<Obj | null>(null)
  const body = () => ({ type_id: type, delta_k: dk === '' ? null : Number(dk) })
  const simulate = async () => {
    try {
      const r = await call<Obj>(`/api/cases/${c.id}/candidates/${x.id}/modification/simulate`, { body: body() })
      setSim(r.evaluation)
    } catch (e) { toast((e as Error).message, (e as Obj).reasons, true) }
  }
  const m = x.modification
  const ev = sim
  const bad = ev && (ev.status === 'NEEDS_HUMAN' || ev.status === 'ERROR')
  const intro = 'Instead of rejecting a near-miss, Equiva tests an allowed change and re-runs every check, including any new problems the change creates. Only changes Equiva can calculate are offered; others go to a specialist.'
  return (
    <ChangeFrame folded={folded} intro={intro}>
      {m && (
        <Callout tone="info" title={`Applied: ${modName(m.type_id)} (revision ${m.revision})`}>
          Cost {inr(m.cost_inr)}. Extra resistance added: {m.delta_k}. Still needs: {(m.required_approvals || []).join('; ') || 'nothing'}.
          <div className="mt-1"><Sources ev={m.evidence} label="Basis" /></div>
        </Callout>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-2 text-[14px]">
        <select value={type} onChange={(e) => setType(e.target.value)} className="rounded-lg border border-line px-2 py-2" aria-label="Change">
          {MOD_TYPES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <label className="text-slate" htmlFor="modDk">extra resistance ΔK</label>
        <input id="modDk" type="number" step="0.0001" value={dk} onChange={(e) => setDk(e.target.value)} className="w-28 rounded-lg border border-line px-2 py-2" />
        <Btn onRun={simulate}>Simulate</Btn>
        <Btn primary guide="modapply" onRun={() => run(() => call(`/api/cases/${c.id}/candidates/${x.id}/modification/apply`, { body: body() }), 'Change applied; the pump was checked again')}>Apply to this pump</Btn>
      </div>
      {ev && (
        <div className="mt-4">
          {bad ? <Callout tone="unk" title="Equiva cannot evaluate this change">{(ev.errors || []).join('; ') || (ev.findings || []).map((f: Obj) => f.business_message).join('; ')}</Callout> : (
            <>
              <Table head={['Condition', 'Flow before', 'Flow after', 'Change']} rows={Object.entries(ev.result?.delta || {}).map(([k, d]: [string, any]) => [
                <><b className="font-semibold">{scenarioName(k)}</b><div className="text-[13px] text-slate">{k}</div></>,
                <span className="tabular-nums">{num(d.q_before)} m³/h</span>, <span className="tabular-nums font-semibold">{num(d.q_after)} m³/h</span>, <span className="tabular-nums">{num(d.dq)}</span>,
              ])} />
              <div className="mt-3">
                <Callout tone={ev.result.new_failures?.length ? 'fail' : 'pass'} title={<>After the change: {verdict(ev.result.after?.classification).word.toLowerCase()}. {ev.result.new_failures?.length ? 'New problems: ' + ev.result.new_failures.join('; ') : 'No new problems.'}</>}>
                  Needs: {(ev.result.required_approvals || []).join('; ') || 'nothing'}. This is a simulation only: nothing is saved until you apply it.
                </Callout>
              </div>
            </>
          )}
        </div>
      )}
    </ChangeFrame>
  )
}

function AskSupplier({ x, rfqs }: { x: Obj; rfqs: Obj[] }) {
  const { c, run, call } = useReview()
  const mine = rfqs.filter((r) => r.candidate_id === x.id && r.kind === 'clarification')
  const hasOpen = checksOf(x).some((k) => ['FAIL', 'UNKNOWN'].includes(st(k)) && k.category !== 'unsupported') || (x.submittal?.lines || []).some((l: Obj) => ['DEVIATES', 'MISSING'].includes(clean(l.compliance)))
  if (!mine.length && !hasOpen) return null
  const STATUS_WORD: Record<string, [string, Tone]> = { DRAFT: ['Draft: not sent', 'unk'], SENT: ['Sent', 'info'], REPLY_RECEIVED: ['Reply received', 'pass'], VALIDATED: ['Answered and applied', 'pass'], REVERIFY: ['Answered: checked again', 'pass'] }
  return (
    <Card title="Ask the supplier" note="The questions come from this pump’s open findings. The reply is read as untrusted data, becomes a new revision, and the pump is checked again automatically.">
      <Actions>
        <Btn primary={!mine.length} guide="clarify" onRun={() => run(() => call<Obj>(`/api/cases/${c.id}/candidates/${x.id}/clarification`, { method: 'POST' }), (r: Obj) => `Question ${r.rfq_id} drafted: approve and send it below`)}>Draft a question to the supplier</Btn>
      </Actions>
      <div className="mt-3 space-y-3">
        {mine.map((r) => {
          const s = STATUS_WORD[r.status] || [String(r.status).replaceAll('_', ' ').toLowerCase(), 'neutral' as Tone]
          return (
            <div key={r.id} className="rounded-lg border border-line px-4 py-3">
              <div className="flex flex-wrap items-center gap-3">
                <b className="flex-1 text-[14.5px]">{r.payload?.subject || r.id}</b>
                <Word tone={s[1]}>{s[0]}</Word>
                {r.status === 'DRAFT' && <Btn small primary guide="clarsend" onRun={() => run(() => call(`/api/rfqs/${r.id}/approve-send`, { method: 'POST' }), 'Approved and sent (simulated e-mail)')}>Approve and send</Btn>}
              </div>
              <ol className="mt-2 list-decimal space-y-1 pl-5 text-[14px] text-ink2">{(r.payload?.questions || []).map((q: string, i: number) => <li key={i}>{q}</li>)}</ol>
              {r.payload?.generated_by && <p className="mt-1 text-[12.5px] text-slate">{r.payload.generated_by}</p>}
            </div>
          )
        })}
        {!mine.length && <p className="text-[14px] text-slate">No questions sent yet.</p>}
      </div>
    </Card>
  )
}

/* ================================================================== RECOMMENDATION */
export function Recommendation() {
  const { c, cand, setCand, run, call } = useReview()
  const viable = cands(c).filter((x) => x.engineering)
  const recA = c.approvals.find((a: Obj) => a.kind === 'TECHNICAL' && a.decision === 'APPROVED' && !a.voided_reason)
  const sel: Obj | undefined = (cand && viable.find((v) => v.id === cand)) || viable.find((v) => v.id === recA?.candidate_id) || viable.find((v) => letter(v.label) === 'C') || viable[0]
  const [comment, setComment] = useState<string | null>(null)
  const text = comment ?? (sel?.modification ? 'Recommended subject to: approved discharge spool, pipe-support review and nozzle-load confirmation.' : '')
  const ver = c.approvals.length + ':' + (sel ? `${sel.configuration_revision}:${sel.classification}` : '')
  const { data: gate } = useGet<Obj>(sel ? `/api/cases/${c.id}/release-gate?candidate_id=${sel.id}` : null, [ver, c.purchase_orders.length])
  const approval = (kind: string, decision: string) => sel && run(() => call(`/api/cases/${c.id}/approvals`, { body: { kind, decision, candidate_id: sel.id, comments: text } }),
    decision === 'APPROVED' ? (APPROVED_MSG[kind] ?? `${APPROVAL_NAME[kind] ?? kind} recorded`) : `${APPROVAL_NAME[kind] ?? kind}: ${decision.toLowerCase().replaceAll('_', ' ')}`)
  const g = gate && gate.status !== 'STUB' ? gate.result : null
  const reasons: string[] = (g?.blocking_reasons || []).map((r: string) => {
    const m = r.match(/^unresolved mandatory check \(needs evidence or ENGINEERING_CLEARANCE\):\s*[\w:@ /-]+ —\s*([^:]+):\s*(.*)$/i)
    if (m) return /not implemented/i.test(m[2]) ? `Engineer sign-off needed: ${m[1]} (Equiva cannot analyse this)` : `Engineer sign-off needed: ${m[1]}: ${m[2]}`
    return r.charAt(0).toUpperCase() + r.slice(1)
  })

  if (!viable.length) return (
    <>
      <Lead>Recommend one pump for purchase once the pumps have been checked.</Lead>
      <Card><Empty>No pump has been checked yet.</Empty></Card>
    </>
  )
  return (
    <>
      <Lead>
        {recA ? <>You recommended <b>pump {letter(candById(c, recA.candidate_id)?.label)}</b>. </> : 'Recommend one pump for purchase. '}
        A recommendation does not order anything: the manager approves the spend, procurement releases the order, and the backend checks every gate first.
      </Lead>
      <Picker list={viable} sel={sel?.id} onPick={(id) => { setCand(id); setComment(null) }} />
      {sel && (
        <Card title={`Recommend pump ${letter(sel.label)}?`} right={<Verdict cls={sel.classification} />}>
          <p className="text-[14.5px] text-ink2">{verdict(sel.classification).long} {mainReason(sel, c)}</p>
          {(() => {
            const has = (kind: string) => c.approvals.find((a: Obj) => a.kind === kind && a.candidate_id === sel.id && !a.voided_reason)
            const t = has('TECHNICAL'), m = has('MODIFICATION')
            if (!t && !m) return null
            return (
              <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-[14px]">
                {t && <Word tone={t.decision === 'APPROVED' ? 'pass' : 'fail'}>{t.decision === 'APPROVED' ? 'Recommended' : 'Rejected'} by {t.actor}</Word>}
                {m && <Word tone="pass">{(() => { const n = modName(sel.modification?.type_id) || 'change'; return n.charAt(0).toUpperCase() + n.slice(1) })()} approved by {m.actor}</Word>}
              </div>
            )
          })()}
          {clean(sel.classification) === 'INCOMPATIBLE' && <div className="mt-3"><Callout tone="fail" title="This pump does not work in the real system.">The backend will refuse to approve spending on it.</Callout></div>}
          <label className="mt-4 block text-[13.5px] font-semibold" htmlFor="engComment">Comments and conditions (recorded with the approval)</label>
          <textarea id="engComment" value={text} onChange={(e) => setComment(e.target.value)} rows={2} className="mt-1 w-full rounded-lg border border-line px-3 py-2 text-[14.5px]" />
          <Actions>
            <Btn primary guide="recommend" onRun={() => approval('TECHNICAL', 'APPROVED')}>Recommend this pump</Btn>
            <Btn danger onRun={() => approval('TECHNICAL', 'REJECTED')}>Reject this pump</Btn>
            {sel.modification && <Btn guide="modapprove" onRun={() => approval('MODIFICATION', 'APPROVED')}>Approve the {modName(sel.modification.type_id)}</Btn>}
          </Actions>
        </Card>
      )}
      {gate && (
        <Card title="Can it be ordered yet?" note="Decided by the backend’s release gate, not by this screen.">
          {gate.status === 'STUB' ? <Callout tone="unk" title="The release gate is not available: ordering stays blocked." />
            : g?.allowed ? <Callout tone="pass" title="Yes: every condition is met." />
            : (
              <>
                <Callout tone="fail" title={`Not yet: ${reasons.length} thing${reasons.length === 1 ? '' : 's'} to close first.`} />
                <ul className="mt-3 list-disc space-y-1 pl-5 text-[14.5px] text-ink2">{reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>
              </>
            )}
        </Card>
      )}
      <ApprovalRecord />
    </>
  )
}

function ApprovalRecord() {
  const { c } = useReview()
  const a: Obj[] = c.approvals
  return (
    <Fold title="Approval record" note={`${a.length} entr${a.length === 1 ? 'y' : 'ies'} · each one is pinned to the exact revisions it approved; a change voids it`}>
      {a.length ? (
        <Table head={['What', 'Decision', 'By', 'Pump', 'Revisions', 'Comments']} rows={a.map((x) => [
          <>{APPROVAL_NAME[x.kind] ?? x.kind}{x.check_id && <div className="text-[12.5px] text-slate">{x.check_id}</div>}</>,
          <>{x.voided_reason ? <Word tone="neutral">Voided</Word> : <Word tone={x.decision === 'APPROVED' ? 'pass' : x.decision === 'REJECTED' ? 'fail' : 'unk'}>{status(x.decision).word === '—' ? x.decision : String(x.decision).toLowerCase().replaceAll('_', ' ')}</Word>}
            {x.voided_reason && <div className="text-[12.5px] text-slate">{x.voided_reason}</div>}</>,
          <>{x.actor}<div className="text-[12.5px] text-slate">{String(x.role).toLowerCase()} · {new Date(x.created_at).toLocaleString()}</div></>,
          letter(candById(c, x.candidate_id)?.label) || x.candidate_id || '',
          <span className="text-[12.5px] text-slate">pump r{x.configuration_revision ?? '–'} · quote r{x.quote_revision ?? '–'} · spec r{x.requirements_revision ?? '–'} · change r{x.modification_revision ?? '–'}</span>,
          <span className="text-[13.5px]">{x.comments}</span>,
        ])} />
      ) : <Empty>No approvals yet.</Empty>}
    </Fold>
  )
}

