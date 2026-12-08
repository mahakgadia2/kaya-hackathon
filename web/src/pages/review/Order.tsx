/* Procurement › Purchase order: the order handoff (what the buying agent receives), the simulated purchase order and
   its three steps, the goods-receipt check and the "supplier changes the unit after approval" demo control.
   Same endpoints and bodies as frontend/views.js (VIEWS.po, handoffCard, receiptCard); every gate is decided by the backend. */
import { useEffect, useState, type ReactNode } from 'react'
import { Actions, Btn, Callout, Card, Empty, Facts, Fold, Lead, Table, Word } from '@/components/review/kit'
import { type Obj, type Role, type Tone, ROLE_NAME, RELEASED, approved, candById, inr, letter, useReview } from '@/lib/review'

/* ------------------------------------------------------------------ plain words for backend strings */
const FIELD: Record<string, string> = {
  configuration_code: 'Configuration code', motor_kw: 'Motor rating (kW)', full_load_current_a: 'Full-load current (A)',
  voltage_v: 'Voltage (V)', frequency_hz: 'Frequency (Hz)', phases: 'Phases', speed_rpm: 'Speed (rpm)', manufacturer: 'Manufacturer',
  model: 'Model', impeller_mm: 'Impeller (mm)', discharge_orientation: 'Discharge orientation', flange_standard: 'Flange standard',
  flange_pressure_class: 'Flange pressure class', casing_material: 'Casing material', impeller_material: 'Impeller material',
  suction_size_dn: 'Suction size (DN)', discharge_size_dn: 'Discharge size (DN)',
}
const field = (k: string) => FIELD[k] ?? k.replaceAll('_', ' ')
const UNIT: Record<string, string> = { motor_kw: 'kW', full_load_current_a: 'A', voltage_v: 'V', frequency_hz: 'Hz', speed_rpm: 'rpm', impeller_mm: 'mm' }
/** "motor rating 18.5 kW (was 15 kW)" */
const changeText = (k: string, v: Obj) => {
  const u = UNIT[k] ? ` ${UNIT[k]}` : ''
  return `${field(k).replace(/\s*\(.*\)$/, '').toLowerCase()} ${v.now_offered}${u} (was ${v.ordered}${u})`
}
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

const UNCHECKED = /^unresolved mandatory check \(needs evidence or ENGINEERING_CLEARANCE\):\s*[^—]+—\s*([^:]+):\s*(.*)$/
const FIXED: [RegExp, string][] = [
  [/^engineering \(technical\) approval not recorded/, 'No engineering recommendation for the current configuration'],
  [/^modification approval not recorded/, 'The site change (discharge spool) is not approved yet'],
  [/^commercial \(manager\) approval not recorded/, 'The manager has not approved the spend for the current quote'],
  [/^procurement authorisation not recorded/, 'Procurement has not verified the quote and terms'],
  [/^purchase order not drafted/, 'The purchase order is not drafted'],
  [/^a simulated PO has already been released/, 'An order was already released for this case; a second release is refused'],
]
/** Turn a backend gate reason into a plain sentence; the original stays available as a tooltip. */
function plainReason(r: string): string {
  let m = r.match(UNCHECKED)
  if (m) return /not implemented/i.test(m[2]) ? `${m[1].trim()}: needs an engineer's sign-off` : `${m[1].trim()}: needs evidence or an engineer's sign-off`
  m = r.match(/^supplier changed (\S+) after the order: (.*) -> (.*)$/)
  if (m) return `The supplier changed ${field(m[1]).toLowerCase()} after the order: ${m[2]} → ${m[3]}`
  m = r.match(/^quote revised after the order \(rev (\d+) -> (\d+)\)$/)
  if (m) return `The quote was revised after the order (revision ${m[1]} → ${m[2]})`
  m = r.match(/^quote expired on day (\d+)/)
  if (m) return `The quote expired on day ${m[1]}`
  for (const [re, s] of FIXED) if (re.test(r)) return s
  return cap(r.replaceAll('ENGINEERING_CLEARANCE', "engineer's sign-off").replaceAll(' -> ', ' → '))
}

/** Reasons as a plain list: the analyses Equiva does not do are grouped under one heading, by name only. */
function Reasons({ items }: { items: string[] }) {
  const signoff = items.map((r) => r.match(UNCHECKED)).filter((m): m is RegExpMatchArray => !!m && /not implemented/i.test(m[2]))
  const rest = items.filter((r) => { const m = r.match(UNCHECKED); return !(m && /not implemented/i.test(m[2])) })
  return (
    <div className="space-y-2 text-[14px] leading-snug">
      {rest.length > 0 && <ul className="list-disc space-y-1 pl-5">{rest.map((r, i) => <li key={i} title={r}>{plainReason(r)}</li>)}</ul>}
      {signoff.length > 0 && (
        <div>
          <p className="text-ink2">Needs an engineer’s sign-off ({signoff.length}): Equiva does not analyse these, so a named engineer must clear each one.</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-5">{signoff.map((m, i) => <li key={i} title={m[0]}>{m[1].trim()}</li>)}</ul>
        </div>
      )}
    </div>
  )
}

const KIND: Record<string, string> = {
  TECHNICAL: 'Engineering recommendation', COMMERCIAL: 'Spend approval', PROCUREMENT: 'Quote and terms check',
  MODIFICATION: 'Spool change approval', ENGINEERING_CLEARANCE: "Engineer's sign-off",
}
const DECISION: Record<string, [string, Tone]> = {
  APPROVED: ['Approved', 'pass'], REJECTED: ['Rejected', 'fail'], RETURNED_FOR_REVISION: ['Sent back', 'unk'],
}
const HANDOFF: Record<string, [string, Tone]> = {
  READY: ['Ready to order', 'pass'], BLOCKED: ['Not orderable yet', 'fail'], ALREADY_ORDERED: ['Already ordered', 'pass'],
  CHANGED_AFTER_ORDER: ['Changed after the order', 'fail'],
}
const PO_STATUS: Record<string, [string, Tone]> = {
  DRAFT: ['Drafted, not released', 'unk'], RELEASED_SIMULATED: ['Released (simulated)', 'pass'], RECEIVED_SIMULATED: ['Delivered and checked (simulated)', 'pass'],
  RECEIVED_NONCONFORMING: ['Delivered, does not match the order', 'fail'], VOIDED: ['Voided', 'fail'], CANCELLED: ['Cancelled', 'neutral'],
}

function resvText(r?: Obj | null, today?: number): string {
  if (!r || r.status === 'NONE') return 'no stock or hold stated'
  if (r.status === 'HOLD_CONFIRMED') return `written hold to day ${r.hold_until_day}${r.reference ? ` (reference ${r.reference})` : ''}${today != null && r.hold_until_day < today ? ', expired' : ''}`
  return r.note || String(r.status).replaceAll('_', ' ').toLowerCase()
}
const List = ({ items }: { items: ReactNode[] }) => <ul className="list-disc space-y-1 pl-5 text-[14.5px] leading-snug text-ink">{items.map((x, i) => <li key={i}>{x}</li>)}</ul>

/* ------------------------------------------------------------------ the lead sentence */
function leadFor(h: Obj | null, sel: Obj | undefined): ReactNode {
  if (!sel && (!h || !h.candidate_id)) return <>No pump has been recommended yet, so there is nothing to order. The engineer recommends a pump first.</>
  if (!h) return <>Checking the order status…</>
  const d = h.deadlines
  const by = d && d.decide_by_day != null ? <> Decide by <b>day {d.decide_by_day}</b>: {d.decide_by_basis}.</> : null
  const pump = `pump ${h.candidate_label ?? ''}`.trim()
  if (h.status === 'READY') return <><b className="text-pass">Ready to order</b> {pump}, exactly as quoted ({inr(h.order?.price?.unit_price_inr)}).{by} Equiva never places the order: the buying agent does.</>
  if (h.status === 'ALREADY_ORDERED') return <><b className="text-pass">Already ordered (simulated)</b>: {pump} is on order {h.po_id ? <>({h.po_id})</> : null}. Do not order again; check the delivered unit against the order when it arrives.</>
  if (h.status === 'CHANGED_AFTER_ORDER') {
    const ch = Object.entries(h.changes_since_order ?? {}).filter(([k]) => k !== 'configuration_code') as [string, Obj][]
    const what = ch.length ? ch.map(([k, v]) => changeText(k, v)).join(', ') : 'a different configuration'
    return <><b className="text-fail">Changed after the order</b>: the supplier now offers {what}. The approvals that depended on the old unit are void and engineering must review the change. Do not place a second order.</>
  }
  const steps: Obj[] = h.next_steps ?? []
  const n = steps.reduce((a, s) => a + (s.must_resolve?.length ?? 0), 0)
  const roleName = (r: string) => ROLE_NAME[r as Role]?.toLowerCase() ?? r.toLowerCase()
  const who = steps.length === 1 ? <>the {roleName(steps[0].role)} has {n} item{n === 1 ? '' : 's'} to close first</>
    : <>{n} items to close first ({steps.map((s) => `${s.must_resolve.length} for the ${roleName(s.role)}`).join(', ')})</>
  return <><b className="text-fail">Not orderable yet</b>: before {pump} can be ordered, {who}.{by}</>
}

/* ------------------------------------------------------------------ the order handoff */
function Handoff({ h }: { h: Obj }) {
  const [word, tone] = HANDOFF[h.status] ?? [String(h.status), 'neutral' as Tone]
  const o = h.order, d = h.deadlines
  return (
    <Card id="handoff" title={<span className="flex flex-wrap items-center gap-3">Order handoff <Word tone={tone}>{word}</Word></span>}
      note="What the buying agent (for example Kaya's Amber) receives over MCP from prepare_order_handoff. Equiva prepares the order; it never places it.">
      {h.changes_since_order && (
        <div className="mb-4">
          <p className="mb-1 text-[14.5px] font-semibold">What changed since the order</p>
          <Table head={['', 'Ordered', 'Now offered']} rows={Object.entries(h.changes_since_order as Obj).map(([k, v]) => [field(k), <span className="font-mono text-[13px]">{String(v.ordered)}</span>, <span className="font-mono text-[13px] font-semibold text-fail">{String(v.now_offered)}</span>])} />
        </div>
      )}

      {o && (
        <>
          {h.note && <div className="mb-3"><Callout>{h.note}</Callout></div>}
          <Facts rows={[
            ['What to order', <><b>{o.item.quantity} ×</b> <span className="font-mono text-[13.5px]">{o.item.configuration_code}</span> <span className="text-slate">(configuration revision {o.item.configuration_revision})</span><div className="text-[13.5px] text-ink2">{o.item.description}</div></>],
            ['From', <>{o.supplier.name} <span className="text-[13px] text-slate">{o.supplier.contact_email}</span></>],
            ['Price', <>{inr(o.price.unit_price_inr)} <span className="text-slate">{o.price.tax_basis}</span></>],
            ['Delivery', o.delivery ? `${o.delivery.lead_time_days_min}–${o.delivery.lead_time_days_max} days ${o.delivery.trigger ?? ''}` : null],
            ['Stock held for us', resvText(o.reservation, d?.today)],
            ['Quote', `${o.quote.quote_id}, revision ${o.quote.revision}, valid to day ${o.quote.valid_until_day ?? '—'}`],
            ['Decide by', d && d.decide_by_day != null ? <><b>day {d.decide_by_day}</b> <span className="text-slate">({d.decide_by_basis}; today is day {d.today})</span></> : null],
          ]} />
          {h.readiness_if_ordered_now && (
            <p className="mt-3 text-[14.5px] text-ink2">If ordered today: running around <b>day {Math.round(h.readiness_if_ordered_now.p50)}</b> (likely day {Math.round(h.readiness_if_ordered_now.p10)}–{Math.round(h.readiness_if_ordered_now.p90)}),{' '}
              a {Math.round(h.readiness_if_ordered_now.probability_ready_by_target * 100)}% chance of running by day {h.readiness_if_ordered_now.target_ready_day}.</p>
          )}
          {d?.warnings?.length > 0 && <p className="mt-2 text-[13.5px] text-slate">{d.warnings.join(' ')}</p>}
          <div className="mt-4 space-y-3">
            {h.po_clauses?.length > 0 && <Fold title="Clauses for the purchase order" note={`${h.po_clauses.length} clauses that lock in exactly what was checked`}><List items={h.po_clauses} /></Fold>}
            {h.open_points_before_signing?.length > 0 && <Fold title="Open points before signing" note={`${h.open_points_before_signing.length}`} open><List items={h.open_points_before_signing} /></Fold>}
            {h.internal_conditions?.length > 0 && <Fold title="Buyer-side conditions" note={`${h.internal_conditions.length}, including the engineer's sign-offs`}><List items={h.internal_conditions} /></Fold>}
            {h.goods_receipt && (
              <Fold title="Goods-receipt checklist" note="what the delivered nameplate must say">
                <p className="mb-2 text-[13.5px] text-slate">{h.goods_receipt.how}</p>
                <Facts rows={Object.entries(h.goods_receipt.approved_configuration as Obj).map(([k, v]) => [field(k), <span className="font-mono text-[13.5px]">{v == null ? '—' : String(v)}</span>])} />
              </Fold>
            )}
          </div>
        </>
      )}

      {!o && (h.status === 'BLOCKED' || h.status === 'CHANGED_AFTER_ORDER') && (
        <>
          {h.status === 'BLOCKED' && d && d.decide_by_day != null && (
            <div className="mb-3"><Callout tone={d.decide_by_day < d.today ? 'fail' : 'unk'} title={`Decide by day ${d.decide_by_day}`}>{cap(d.decide_by_basis)}; today is day {d.today}. The open items below have until then.</Callout></div>
          )}
          <p className="text-[14.5px] text-ink2"><b className="text-ink">{h.status === 'BLOCKED' ? 'Nothing to order yet.' : 'The supplier changed the unit after the order.'}</b> The handoff carries no order lines until every gate passes. Who has to act:</p>
          <div className={`mt-3 grid gap-4 ${(h.next_steps ?? []).length > 1 ? 'sm:grid-cols-2' : ''}`}>
            {(h.next_steps ?? []).map((s: Obj) => (
              <div key={s.role} className="rounded-lg border border-line px-4 py-3">
                <p className="text-[14.5px] font-semibold">{ROLE_NAME[s.role as Role] ?? s.role} <span className="font-normal text-slate">({s.must_resolve.length})</span></p>
                <div className="mt-1.5"><Reasons items={s.must_resolve} /></div>
              </div>
            ))}
          </div>
        </>
      )}

      <p className="mt-4 text-[13px] text-slate">{h.label} <a className="font-semibold text-teal hover:underline" href={`/api/cases/${h.case_id}/order-handoff`} target="_blank" rel="noopener">Open the handoff JSON</a></p>
    </Card>
  )
}

/* ------------------------------------------------------------------ goods receipt (after release) */
const RC_FIELDS: [string, string][] = [['manufacturer', 'Manufacturer'], ['model', 'Model'], ['motor_kw', 'Motor kW'], ['voltage_v', 'Voltage V'],
  ['frequency_hz', 'Frequency Hz'], ['phases', 'Phases'], ['speed_rpm', 'Speed rpm'], ['full_load_current_a', 'Full-load current A']]
const RECEIPT: Record<string, [string, Tone]> = {
  CONFORMS: ['Matches the order', 'pass'], NONCONFORMING: ['Does not match the order: stop installation', 'fail'],
}
function Receipt({ po }: { po: Obj }) {
  const { c, docs, run, call } = useReview()
  const [vals, setVals] = useState<Record<string, string>>({})
  const [docId, setDocId] = useState('')
  const plates = docs.filter((d) => d.kind === 'delivery_nameplate' || d.kind === 'nameplate')
  const last = (po.receipts ?? [])[(po.receipts ?? []).length - 1]
  const [rw, rt] = last ? RECEIPT[last.result] ?? ['Not decided: some fields could not be read', 'unk' as Tone] : ['', 'neutral' as Tone]
  return (
    <Card title="Check the delivered unit" note={<>Compare the delivered nameplate with the approved configuration <span className="font-mono text-[13px]">{po.configuration_code}</span>. Type what the nameplate says, or pick a nameplate photo to read. A field that is not read stays unknown; any difference stops installation and reopens engineering review.</>}>
      <div className="grid gap-2 sm:grid-cols-4">
        {RC_FIELDS.map(([k, l]) => (
          <label key={k} className="text-[13px] text-slate">{l}
            <input type="text" value={vals[k] ?? ''} onChange={(e) => setVals({ ...vals, [k]: e.target.value })} aria-label={l}
              className="mt-1 block w-full rounded-lg border border-line px-2.5 py-1.5 text-[14px] text-ink" />
          </label>
        ))}
      </div>
      <Actions>
        <select value={docId} onChange={(e) => setDocId(e.target.value)} className="rounded-lg border border-line px-2.5 py-2 text-[14px]" aria-label="Nameplate photo">
          <option value="">No photo</option>
          {plates.map((d) => <option key={d.id} value={d.id}>{d.title}</option>)}
        </select>
        <Btn primary onRun={() => {
          const fields: Record<string, string> = {}
          RC_FIELDS.forEach(([k]) => { const v = (vals[k] ?? '').trim(); if (v) fields[k] = v })
          return run(() => call(`/api/cases/${c.id}/delivery/verify`, { method: 'POST', body: { fields, document_id: docId || null } }), (r: Obj) => `Goods receipt: ${RECEIPT[r.result]?.[0] ?? r.result}`)
        }}>Check the delivered unit</Btn>
      </Actions>
      {last && (
        <div className="mt-4">
          <p className="mb-2 text-[14.5px]"><Word tone={rt}>{rw}</Word> <span className="text-slate">checked by {last.by} ({String(last.mode).toLowerCase()})</span></p>
          <Table head={['', 'Ordered', 'Delivered', '', 'Note']} rows={last.lines.map((l: Obj) => {
            const st = l.status === 'PASS' || l.status === 'MATCH' ? ['Matches', 'pass'] : l.status === 'FAIL' || l.status === 'MISMATCH' ? ['Differs', 'fail'] : ['Not read', 'unk']
            return [<>{field(l.field)}{!l.critical && <span className="text-[13px] text-slate"> (not critical)</span>}</>, String(l.approved ?? '—'), String(l.delivered ?? '—'), <Word tone={st[1] as Tone}>{st[0]}</Word>, <span className="text-[13.5px] text-ink2">{l.note}</span>]
          })} />
        </div>
      )}
    </Card>
  )
}

/* ------------------------------------------------------------------ the view */
export function PurchaseOrder() {
  const { c, rfqs, run, call, toast, refresh } = useReview()
  const [h, setH] = useState<Obj | null>(null)
  const [gate, setGate] = useState<Obj | null>(null)
  const [comment, setComment] = useState('')
  useEffect(() => {
    let live = true
    call(`/api/cases/${c.id}/order-handoff`).then((x) => live && setH(x)).catch(() => live && setH(null))
    call(`/api/cases/${c.id}/release-gate`).then((x) => live && setGate(x)).catch(() => live && setGate(null))
    return () => { live = false }
  }, [c]) // eslint-disable-line react-hooks/exhaustive-deps -- ctx.call is recreated every render; refetch when the case changes

  const sel = candById(c, c.selected_candidate_id)
  const selRfq = sel && rfqs.find((r) => r.candidate_id === sel.id && r.kind === 'rfq')
  const released = c.purchase_orders.some((p: Obj) => RELEASED.includes(p.status))
  const releasedPo = c.purchase_orders.find((p: Obj) => RELEASED.includes(p.status))
  const done = [!!sel && approved(c, 'PROCUREMENT', sel.id), c.purchase_orders.length > 0, released]
  const nextI = done.findIndex((x) => !x)
  const gateRes = gate && gate.status !== 'STUB' ? gate.result : null

  const release = async () => {
    try {
      const r = await call<Obj>(`/api/cases/${c.id}/po/release`, { method: 'POST' })
      if (r.released) toast('Simulated purchase order released.')
      else toast('Release blocked by the backend gate', (r.blocking_reasons ?? []).map(plainReason), true)
    } catch (e) {
      toast((e as Error).message, (e as { reasons?: string[] }).reasons, true)
    }
    await refresh()
  }

  const step = (i: number, label: string, guide: string, onRun: () => Promise<unknown>, enabled: boolean) => (
    <div className="flex flex-wrap items-center gap-3 py-2">
      <span className={`flex size-7 shrink-0 items-center justify-center rounded-full text-[13px] font-bold ${done[i] ? 'bg-pass text-white' : i === nextI ? 'bg-ink text-white' : 'bg-line text-slate'}`}>{done[i] ? '✓' : i + 1}</span>
      <Btn guide={guide} primary={i === nextI} onRun={onRun} disabled={!enabled}>{label}</Btn>
      {done[i] && <span className="text-[13.5px] text-slate">done</span>}
    </div>
  )

  return (
    <>
      <Lead>{leadFor(h, sel)}</Lead>

      {h && <Handoff h={h} />}

      <Card title={<span className="flex flex-wrap items-center gap-3">Purchase order <span className="rounded border border-line px-1.5 py-px text-[12px] font-medium text-slate">simulated, never sent</span></span>}
        note="Three steps, in order. The backend checks every gate before it releases anything.">
        {sel ? (
          <Facts rows={[
            ['Recommended pump', <>Pump {letter(sel.label)} · <span className="font-mono text-[13.5px]">{sel.configuration?.configuration_code}</span> <span className="text-slate">(revision {sel.configuration_revision})</span></>],
            ['Quote', sel.quote ? <>{inr(sel.quote.unit_price_inr)}, revision {sel.quote.revision}, valid to day {sel.quote.validity_until_day ?? '—'} <span className="text-slate">(today is day {c.project.sim_day})</span></> : 'none yet'],
            ['Site change', sel.modification ? `${String(sel.modification.type_id).replaceAll('_', ' ')}, revision ${sel.modification.revision}` : 'none'],
          ]} />
        ) : <Empty>No pump has been recommended yet. The engineer records a recommendation first.</Empty>}

        {released ? (
          <p className="mt-3 text-[14.5px] text-ink2">All three steps are done: quote and terms verified, order drafted, order released on day {releasedPo?.released_day ?? '—'}{releasedPo?.released_by ? ` by ${releasedPo.released_by}` : ''}.</p>
        ) : <>
        <div className="mt-3 divide-y divide-line2">
          {step(0, 'Verify the quote and terms', 'procok', () => run(() => call(`/api/cases/${c.id}/approvals`, { method: 'POST', body: { kind: 'PROCUREMENT', decision: 'APPROVED', candidate_id: sel ? sel.id : '', comments: comment } }), 'Quote and terms verified (procurement approval recorded).'), !!sel)}
          {step(1, 'Draft the purchase order', 'podraft', () => run(() => call(`/api/cases/${c.id}/po/draft`, { method: 'POST' }), 'Purchase order drafted (simulated).'), !!sel)}
          {step(2, 'Release the order', 'release', release, true)}
        </div>
        <label className="mt-2 block text-[13px] text-slate">Procurement comments (saved with the approval)
          <textarea value={comment} onChange={(e) => setComment(e.target.value)} rows={2} aria-label="Procurement comments"
            className="mt-1 block w-full rounded-lg border border-line px-3 py-2 text-[14px] text-ink" />
        </label>
        </>}

        <div className="mt-4">
          {released ? (
            <Callout tone="pass" title="The order is released (simulated)">The backend refuses a second release. Any later change by the supplier is handled as a change to this order (see the demo control below).</Callout>
          ) : gate && gate.status === 'STUB' ? (
            <Callout tone="unk" title="Release checks are not available yet">Release is blocked by default.</Callout>
          ) : gateRes ? (
            gateRes.allowed ? <Callout tone="pass" title="All release conditions are met" /> : (
              <Fold title={<span className="text-fail">The backend's release check: blocked</span>} note={`${(gateRes.blocking_reasons ?? []).length} open item${(gateRes.blocking_reasons ?? []).length === 1 ? '' : 's'}`}>
                <Reasons items={gateRes.blocking_reasons ?? []} />
              </Fold>
            )
          ) : null}
        </div>

        {c.purchase_orders.length > 0 && (
          <div className="mt-4 space-y-2">
            {c.purchase_orders.map((p: Obj) => {
              const [w, t] = PO_STATUS[p.status] ?? [String(p.status).replaceAll('_', ' ').toLowerCase(), 'neutral' as Tone]
              return (
                <div key={p.id} className="rounded-lg border border-line px-4 py-3 text-[14.5px]">
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1"><Word tone={t}>{w}</Word><span className="font-mono text-[13px]">{p.id}</span></div>
                  <div className="mt-1 text-ink2"><span className="font-mono text-[13px]">{p.configuration_code}</span> · {inr(p.unit_price_inr)} × {p.quantity}{p.delivery ? ` · ${p.delivery}` : ''}</div>
                  {(p.note || p.voided_reason) && <div className="mt-1 text-[13px] text-slate">{p.note}{p.voided_reason ? ` Voided: ${p.voided_reason}` : ''}</div>}
                </div>
              )
            })}
          </div>
        )}
      </Card>

      {releasedPo && <Receipt po={releasedPo} />}

      <Fold title="Demo: the supplier changes the unit after approval" note="watch Equiva void the approvals and reopen the case">
        <p className="text-[14.5px] text-ink2">Makes the simulated supplier of the recommended pump send an unsolicited change (a bigger motor). Equiva spots the material change, voids the approvals that depended on the old unit and sends the case back to engineering.</p>
        <Actions>
          {selRfq ? (
            <Btn danger onRun={() => run(() => call<Obj[]>(`/api/cases/${c.id}/supplier-event`, { method: 'POST', body: { rfq_id: selRfq.id, trigger: 'post_approval_change' } }),
              (r) => `Supplier change processed: ${(r[0] && r[0].impact && r[0].impact.voided.length) || 0} approval(s) voided.`)}>Simulate a supplier configuration change</Btn>
          ) : <span className="text-[14px] text-slate">Needs a recommended pump with a quote request.</span>}
        </Actions>
      </Fold>

      <Approvals />
    </>
  )
}

function Approvals() {
  const { c } = useReview()
  const a: Obj[] = c.approvals
  return (
    <Fold title="Approval record" note={`${a.length} entr${a.length === 1 ? 'y' : 'ies'}, each pinned to the configuration, quote, requirements and spool revision it approved`}>
      {a.length ? (
        <Table head={['What', 'Decision', 'By', 'Pump', 'Approved revision', 'Comments']} rows={a.map((x) => {
          const [w, t] = x.voided_reason ? ['Voided', 'unk' as Tone] : DECISION[x.decision] ?? [String(x.decision), 'neutral' as Tone]
          return [
            <>{KIND[x.kind] ?? String(x.kind).replaceAll('_', ' ').toLowerCase()}{x.check_id && <div className="text-[13px] text-slate">{String(x.check_id).replace(/@/, ', ').replaceAll('_', ' ')}</div>}</>,
            <><Word tone={t}>{w}</Word>{x.voided_reason && <div className="text-[13px] text-slate">{x.voided_reason}</div>}</>,
            <>{x.actor}<div className="text-[13px] text-slate">{ROLE_NAME[x.role as Role] ?? x.role} · {new Date(x.created_at).toLocaleString()}</div></>,
            letter(candById(c, x.candidate_id)?.label) || x.candidate_id || '—',
            <span className="text-[13px] text-ink2">configuration {x.configuration_revision ?? '–'}, quote {x.quote_revision ?? '–'}, requirements {x.requirements_revision ?? '–'}, spool {x.modification_revision ?? '–'}</span>,
            <span className="text-[13.5px]">{x.comments}</span>,
          ]
        })} />
      ) : <Empty>No approvals yet.</Empty>}
    </Fold>
  )
}
