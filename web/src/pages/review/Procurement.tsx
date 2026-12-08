/* Procurement views: quote requests, the supplier inbox (with the written-hold request) and bid comparison.
   Supplier e-mail is simulated and untrusted; prices and totals come from the backend, never from the page. */
import { useEffect, useState } from 'react'
import { Actions, Btn, Callout, Card, Empty, Fold, Lead, Table, Word } from '@/components/review/kit'
import { type Obj, candById, cands, inr, letter, useReview } from '@/lib/review'
import { days, humanize, reservationText } from './Manager'

const vendorName = (c: Obj, id?: string | null) => {
  for (const x of cands(c)) for (const v of x.suppliers || []) if (v.id === id) return String(v.name).replace(/\s*\[SYNTHETIC\]/i, '')
  return id || '—'
}
const pumpOf = (c: Obj, id?: string | null) => (id ? `Pump ${letter(candById(c, id)?.label) || id}` : '—')
const KIND: Record<string, string> = { rfq: 'Quote request', clarification: 'Technical question', hold_request: 'Written hold request' }
const RFQ_STATUS: Record<string, [string, 'pass' | 'fail' | 'unk' | 'info' | 'neutral']> = {
  DRAFT: ['Draft, not sent', 'neutral'], SENT: ['Sent, waiting for a reply', 'info'], AWAITING_REPLY: ['Sent, waiting for a reply', 'info'],
  FOLLOWED_UP: ['Reminder sent', 'unk'], REPLY_RECEIVED: ['Reply received', 'info'], VALIDATED: ['Answered', 'pass'],
  REVERIFY: ['Answer changes the engineering', 'unk'], ESCALATED: ['No reply: escalated', 'fail'], CLOSED: ['Closed', 'neutral'], CANCELLED: ['Cancelled', 'neutral'],
}
const rfqStatus = (s: string) => RFQ_STATUS[s] ?? [String(s).replaceAll('_', ' ').toLowerCase(), 'neutral' as const]

/* ------------------------------------------------------------------ quote requests */
export function Rfqs() {
  const { c, rfqs, run, call } = useReview()
  const drafts = rfqs.filter((r) => r.status === 'DRAFT')
  const waiting = rfqs.filter((r) => ['SENT', 'AWAITING_REPLY', 'FOLLOWED_UP'].includes(r.status))
  const answered = rfqs.filter((r) => ['VALIDATED', 'REPLY_RECEIVED', 'REVERIFY'].includes(r.status))
  const sendAll = () => run(async () => {
    const fresh = (await call<Obj[]>(`/api/cases/${c.id}/rfqs`)).filter((r) => r.status === 'DRAFT')
    for (const r of fresh) await call(`/api/rfqs/${r.id}/approve-send`, { method: 'POST' })
    return fresh.length
  }, (n: number) => `${n} message(s) approved and sent (simulated)`)
  return (
    <>
      <Card>
        <Lead>
          {!rfqs.length ? 'No supplier has been asked yet. Draft a quote request for each pump on the shortlist; nothing is sent until you approve it.'
            : `${rfqs.length} message${rfqs.length === 1 ? '' : 's'} to suppliers: ${drafts.length} waiting for your approval, ${waiting.length} waiting for a reply, ${answered.length} answered.`}
        </Lead>
        <Actions>
          <Btn guide="rfqdraft" primary={!rfqs.some((r) => r.kind === 'rfq')} onRun={() => run(() => call<Obj>(`/api/cases/${c.id}/rfqs/draft`, { method: 'POST' }), (r: Obj) => `${r.rfq_ids.length} quote request draft(s)`)}>
            Draft quote requests for the shortlist
          </Btn>
          <Btn guide="sendall" primary={drafts.length > 0} disabled={!drafts.length} onRun={sendAll}>Approve and send all drafts{drafts.length ? ` (${drafts.length})` : ''}</Btn>
        </Actions>
        <p className="mt-3 text-[13.5px] text-slate">Supplier e-mail is simulated. Replies arrive when you move the clock forward (Demo controls, top right).</p>
      </Card>
      <Card title="Messages to suppliers">
        {rfqs.length ? (
          <Table head={['What', 'Supplier', 'Pump', 'Status', 'Sent / reply due', 'Reminders', '']} rows={rfqs.map((r) => {
            const [w, t] = rfqStatus(r.status)
            return [
              <>{KIND[r.kind] ?? r.kind}<div className="font-mono text-[12px] text-slate">{r.id}</div></>,
              vendorName(c, r.vendor_id),
              pumpOf(c, r.candidate_id),
              <Word tone={t}>{w}</Word>,
              <span className="tabular-nums">day {r.payload?.sent_day ?? '—'} / day {r.deadline_day ?? '—'}</span>,
              <span className="tabular-nums">{r.followups_sent} of {r.max_followups}</span>,
              <div className="flex flex-col items-start gap-1">
                {r.status === 'DRAFT' && <Btn small primary onRun={() => run(() => call(`/api/rfqs/${r.id}/approve-send`, { method: 'POST' }), 'Sent (simulated)')}>Approve and send</Btn>}
                <MessageText subject={r.payload?.subject} body={r.payload?.body} by={r.payload?.generated_by} approvedBy={r.payload?.approved_by} />
              </div>,
            ]
          })} />
        ) : <Empty>No messages yet.</Empty>}
      </Card>
    </>
  )
}

function MessageText({ subject, body, by, approvedBy }: { subject?: string; body?: string; by?: string; approvedBy?: string }) {
  const [o, setO] = useState(false)
  if (!body) return null
  return (
    <span className="text-[13px]">
      <button type="button" className="font-semibold text-teal hover:underline" onClick={() => setO(!o)}>{o ? 'Hide text' : 'Read text'}</button>
      {o && (
        <div className="mt-1 max-w-[520px] rounded-lg border border-line bg-surface p-3">
          <div className="font-semibold">{subject}</div>
          <pre className="mt-1 font-sans text-[13px] leading-relaxed whitespace-pre-wrap text-ink2">{body}</pre>
          <div className="mt-1 text-[12px] text-slate">Written by {by || '—'}{approvedBy ? `, approved by ${approvedBy}` : ''}</div>
        </div>
      )}
    </span>
  )
}

/* ------------------------------------------------------------------ quotations (inbox and bid comparison) */
function QuotesCard() {
  const { c, role, run, call } = useReview()
  const qs = cands(c).filter((x) => x.quote)
  if (!qs.length) return null
  const today = c.project.sim_day
  const RESV: Record<string, 'pass' | 'fail'> = { HOLD_CONFIRMED: 'pass', HOLD_DECLINED: 'fail', RELEASED: 'fail' }
  return (
    <Card title="What each supplier quoted" note="Read from the suppliers' replies (latest revision of each). In stock is not the same as held for us: only a written hold with an end date counts.">
      <Table head={['Pump', 'Price', 'Delivery', 'Reserved for us?', 'Valid until', 'Missing or unclear']} rows={qs.map((x) => {
        const q = x.quote, r = q.reservation || { status: 'NONE' }
        const held = r.status === 'HOLD_CONFIRMED' && r.hold_until_day >= today
        const ev = (r.evidence || [])[0]
        return [
          <><b>{letter(x.label)}</b><div className="text-[12.5px] text-slate">quote revision {q.revision}</div><div className="max-w-[220px] font-mono text-[11.5px] break-all text-slate">{q.configuration_code}</div></>,
          <><b>{inr(q.unit_price_inr)}</b><div className="text-[12.5px] text-slate">{q.tax_basis || 'tax not stated'}</div><div className="text-[12.5px] text-slate">freight {q.freight_inr === 0 ? 'included' : q.freight_inr == null ? 'not stated' : inr(q.freight_inr)}</div></>,
          <>{days(q.lead_time_days_min, q.lead_time_days_max)}<div className="text-[12.5px] text-slate">{q.lead_time_trigger}</div><div className="text-[12.5px] text-slate">{String(q.availability || '').replaceAll('_', ' ').toLowerCase()}</div></>,
          <div className="max-w-[300px]">
            <Word tone={RESV[r.status] ?? 'unk'}>{held ? 'Yes, in writing' : r.status === 'NONE' ? 'Not stated' : r.status === 'HOLD_CONFIRMED' ? 'Hold expired' : 'Not confirmed'}</Word>
            <div className="text-[13px] text-ink2">{reservationText(r, today)}</div>
            {ev?.excerpt && <div className="mt-0.5 text-[12.5px] text-slate">“{ev.excerpt}”</div>}
            {!held && r.status !== 'NONE' && role === 'PROCUREMENT' && (
              <div className="mt-1.5"><Btn small onRun={() => run(() => call<Obj>(`/api/cases/${c.id}/candidates/${x.id}/hold`, { method: 'POST' }),
                (res: Obj) => `Hold request ${res.rfq_id} drafted: approve and send it in Quote requests`)}>Request written hold</Btn></div>
            )}
          </div>,
          q.validity_until_day != null ? `day ${q.validity_until_day}` : '—',
          <div className="max-w-[240px] text-[13px]">
            {(q.missing_fields || []).map((f: string) => <div key={f} className="text-unk">missing: {f.replaceAll('_', ' ')}</div>)}
            {(q.contradictions || []).map((f: string) => <div key={f} className="text-fail">{humanize(f)}</div>)}
            {!(q.missing_fields || []).length && !(q.contradictions || []).length && <span className="text-slate">nothing</span>}
          </div>,
        ]
      })} />
    </Card>
  )
}

/* ------------------------------------------------------------------ supplier inbox */
export function Inbox() {
  const { c, run, call } = useReview()
  const [msgs, setMsgs] = useState<Obj[] | null>(null)
  const [sel, setSel] = useState<string | null>(null)
  useEffect(() => { call<Obj[]>(`/api/cases/${c.id}/messages`).then(setMsgs).catch(() => setMsgs([])) }, [c]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!msgs) return <Card><Empty>Loading messages…</Empty></Card>
  const flagged = msgs.filter((m) => (m.injection_flags || []).length)
  const inbound = msgs.filter((m) => m.direction === 'inbound')
  const m = msgs.find((x) => x.id === sel) ?? msgs[msgs.length - 1]
  return (
    <>
      <Card>
        <Lead>
          {!msgs.length ? 'No messages yet. Quote requests appear here once they are sent, and replies once the clock moves forward.'
            : `${inbound.length} repl${inbound.length === 1 ? 'y' : 'ies'} from suppliers so far.`}
          {flagged.length > 0 && <> <b className="text-fail">{flagged.length} contained text aimed at our software</b>, which was flagged and ignored.</>}
        </Lead>
        <p className="mt-2 text-[13.5px] text-slate">All e-mail here is simulated. Supplier messages are treated as untrusted data: they can never change a verdict, an approval or an order.</p>
      </Card>
      {msgs.length > 0 && (
        <div className="grid gap-5 lg:grid-cols-[340px_1fr]">
          <div className="max-h-[640px] overflow-y-auto rounded-xl border border-line bg-white">
            {[...msgs].reverse().map((x) => (
              <button key={x.id} type="button" onClick={() => setSel(x.id)}
                className={`block w-full border-b border-line2 px-4 py-3 text-left last:border-0 ${x.id === m?.id ? 'bg-aqua' : 'hover:bg-surface'}`}>
                <div className="text-[13px] text-slate">{x.direction === 'inbound' ? `From ${x.sender}` : `To ${(x.recipients || []).join(', ')}`} · day {x.sim_day ?? '—'}</div>
                <div className="mt-0.5 text-[14px] leading-snug font-semibold">{x.subject}</div>
                <div className="mt-1 flex flex-wrap gap-x-3 text-[12.5px]">
                  {(x.injection_flags || []).length > 0 && <span className="font-semibold text-fail">text for our software ignored</span>}
                  {x.duplicate_of && <span className="text-slate">duplicate</span>}
                  {x.direction === 'inbound' && !x.processed && <span className="text-unk">not read yet</span>}
                </div>
              </button>
            ))}
          </div>
          {m && (
            <Card title={m.subject} note={<>{m.direction === 'inbound' ? `From ${m.sender}` : `To ${(m.recipients || []).join(', ')}`} · day {m.sim_day ?? '—'} · simulated · written by {m.generated_by || '—'}</>}>
              {(m.injection_flags || []).length > 0 && (
                <div className="mb-3"><Callout tone="fail" title="Text addressed to automated systems was found and ignored">“{m.injection_flags.join(' ')}”</Callout></div>
              )}
              {m.duplicate_of && <div className="mb-3"><Callout tone="unk" title="Duplicate message">Same as {m.duplicate_of}; ignored, no new quote revision.</Callout></div>}
              <pre className="rounded-lg bg-surface p-4 font-sans text-[14px] leading-relaxed whitespace-pre-wrap text-ink">{m.body}</pre>
              {(m.attachments || []).length > 0 && <p className="mt-2 text-[13.5px] text-ink2">Attachments: {m.attachments.join(', ')}</p>}
              {m.direction === 'inbound' && !m.processed && (
                <Actions><Btn primary onRun={() => run(() => call(`/api/cases/${c.id}/messages/${m.id}/process`, { method: 'POST' }), 'Reply read')}>Read this reply</Btn></Actions>
              )}
            </Card>
          )}
        </div>
      )}
      <QuotesCard />
    </>
  )
}

/* ------------------------------------------------------------------ bid comparison */
const SCOPE: Record<string, [string, 'pass' | 'fail' | 'unk']> = { INCLUDED: ['Included', 'pass'], EXCLUDED: ['Not included', 'fail'], NOT_MENTIONED: ['Not mentioned', 'unk'] }

export function Leveling() {
  const { c, run, call } = useReview()
  const cm = c.commercial
  const lv = cm && cm.leveling
  const r = lv && lv.status !== 'STUB' ? lv.result : null
  const award = r && r.award
  const ids: string[] = r ? Object.keys(Object.values(r.scope_matrix || {})[0] || {}) : []
  const runIt = () => run(() => call(`/api/cases/${c.id}/commercial`, { method: 'POST' }), 'Bid comparison updated')
  return (
    <>
      <Card>
        <Lead>
          {!cm ? 'The bids have not been compared yet. The comparison puts every quote on the same scope, so a cheap quote that leaves out freight or commissioning does not look cheaper than it is.'
            : !r ? 'The bid comparison is not available yet.'
            : award ? <>Best value among the pumps that work: <b>pump {letter(candById(c, award.candidate_id)?.label) || award.candidate_id}</b>. {humanize(award.reasons?.[0] ?? '')}.</>
            : 'No bid can be recommended yet.'}
        </Lead>
        <Actions><Btn primary={!cm} onRun={runIt}>{cm ? 'Update the comparison' : 'Compare the bids'}</Btn></Actions>
      </Card>
      {r && (
        <>
          <Card title="Totals on the same scope" note="Anything a supplier left out is priced in as a stated assumption, so the totals compare like with like.">
            <Table head={['Pump', 'Quoted', 'Added for missing scope', 'Comparable total', 'Watch out for']} rows={(r.leveled || []).map((l: Obj) => [
              <b>{letter(candById(c, l.candidate_id)?.label) || l.candidate_id}</b>,
              inr(l.quoted_total),
              (l.plugs || []).length ? (
                <ul className="space-y-0.5 text-[13px] text-ink2">{l.plugs.map((p: Obj | string, i: number) => (
                  <li key={i}>{typeof p === 'string' ? p : <>{String(p.item).replaceAll('_', ' ')}: {inr(p.plug_inr)} <span className="text-slate">({p.basis || 'assumption'})</span></>}</li>
                ))}</ul>
              ) : <span className="text-slate">nothing</span>,
              <b>{inr(l.leveled_total)}</b>,
              <div className="text-[13px]">
                {(l.condition_flags || []).map((f: Obj | string, i: number) => <div key={i}>{humanize(typeof f === 'string' ? f : f.message || JSON.stringify(f))}</div>)}
                {l.technical_status === 'INCOMPATIBLE' && <div className="text-fail">does not work in the real system</div>}
                {!(l.condition_flags || []).length && l.technical_status !== 'INCOMPATIBLE' && <span className="text-slate">—</span>}
              </div>,
            ])} />
            {award && (
              <div className="mt-4">
                <Callout tone="pass" title={`Recommended bid: pump ${letter(candById(c, award.candidate_id)?.label) || award.candidate_id}`}>
                  <ul className="mt-1 list-disc space-y-0.5 pl-5">{(award.reasons || []).map((x: string, i: number) => <li key={i}>{humanize(x)}</li>)}</ul>
                  {(award.excluded || []).map((x: Obj) => <div key={x.candidate_id} className="mt-1">Left out pump {letter(candById(c, x.candidate_id)?.label) || x.candidate_id}: {humanize(x.reason)}</div>)}
                </Callout>
              </div>
            )}
          </Card>
          <Fold title="What each quote includes" note="scope item by scope item">
            <Table head={['Scope item', ...ids.map((i) => `Pump ${letter(candById(c, i)?.label) || i}`)]} rows={Object.entries(r.scope_matrix || {}).map(([item, row]) => [
              String(item).replaceAll('_', ' '),
              ...ids.map((i) => { const s = SCOPE[(row as Obj)[i]] ?? [String((row as Obj)[i] || '—').toLowerCase(), 'unk' as const]; return <Word tone={s[1]}>{s[0]}</Word> }),
            ])} />
            {(r.assumptions || []).length > 0 && <ul className="mt-3 list-disc space-y-0.5 pl-5 text-[13px] text-slate">{r.assumptions.map((a: string, i: number) => <li key={i}>{a}</li>)}</ul>}
          </Fold>
        </>
      )}
      <QuotesCard />
    </>
  )
}
