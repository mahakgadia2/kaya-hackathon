import type { ReactNode } from 'react'
import type { Obj, ToolResponse } from '@/lib/api'
import { about, fmt, isBig, STATUS } from '@/lib/format'
import { Status, Tag } from '@/components/site'

export function Section({ title, note, children }: { title: string; note?: ReactNode; children: ReactNode }) {
  return (
    <section className="mb-7">
      <h3 className="mb-2.5 flex items-baseline gap-2 text-[15px] font-bold text-ink">
        {title}
        {note && <span className="text-[13px] font-medium text-slate">{note}</span>}
      </h3>
      {children}
    </section>
  )
}

export function Callout({ tone = 'mark', children }: { tone?: 'mark' | 'info' | 'warn' | 'fail'; children: ReactNode }) {
  const t = { mark: 'bg-mark-bg', info: 'bg-info-bg', warn: 'bg-unk-bg', fail: 'bg-fail-bg' }[tone]
  return <div className={`mb-5 rounded-lg px-4 py-3 text-[14px] leading-relaxed text-ink ${t}`}>{children}</div>
}

export function Disclosure({ label, children }: { label: string; children: ReactNode }) {
  return (
    <details className="group mt-2">
      <summary className="cursor-pointer list-none text-[13px] font-semibold text-info select-none hover:underline [&::-webkit-details-marker]:hidden">
        <span className="mr-1 inline-block transition-transform group-open:rotate-90">›</span>{label}
      </summary>
      <div className="mt-2">{children}</div>
    </details>
  )
}

export const Pre = ({ value }: { value: unknown }) => (
  <pre className="max-h-[420px] overflow-auto rounded-lg border border-line bg-surface p-3 font-mono text-[12px] leading-relaxed text-ink2">
    {typeof value === 'string' ? value : JSON.stringify(value, null, 2)}
  </pre>
)

/** Each argument: what the agent wrote (often a $ref name) and what Equiva actually received. */
export function ArgsTable({ raw, resolved, rawLabel = 'As the agent wrote it' }: { raw: Obj | null | undefined; resolved: Obj | null | undefined; rawLabel?: string }) {
  const keys = [...new Set([...Object.keys(raw || {}), ...Object.keys(resolved || {})])]
  if (!keys.length) return <p className="text-[13px] text-slate">No input.</p>
  const showRaw = !!raw
  return (
    <div className="overflow-x-auto rounded-lg border border-line">
      <table className="w-full border-collapse text-left text-[13.5px]">
        <thead>
          <tr className="border-b border-line bg-surface text-[12.5px] text-slate">
            <th className="px-3 py-2 font-semibold">Argument</th>
            {showRaw && <th className="px-3 py-2 font-semibold">{rawLabel}</th>}
            <th className="px-3 py-2 font-semibold">What Equiva received</th>
          </tr>
        </thead>
        <tbody>
          {keys.map((k) => {
            const rv = raw ? raw[k] : undefined
            const v = resolved && k in resolved ? resolved[k] : rv
            const rawTxt = typeof rv === 'string' ? rv : JSON.stringify(rv)
            return (
              <tr key={k} className="border-b border-line2 align-top last:border-0">
                <td className="px-3 py-2 font-mono text-[12.5px] font-semibold whitespace-nowrap">{k}</td>
                {showRaw && (
                  <td className="max-w-[260px] px-3 py-2 font-mono text-[12.5px] break-words text-ink2">
                    {rawTxt && rawTxt.length > 90 ? rawTxt.slice(0, 90) + '…' : rawTxt}
                  </td>
                )}
                <td className="px-3 py-2">
                  {about(v)}
                  {isBig(v) && <Disclosure label="Show full value"><Pre value={v} /></Disclosure>}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function Cell({ label, value, note }: { label: string; value: ReactNode; note?: string }) {
  return (
    <div className="bg-white px-4 py-3">
      <div className="text-[12.5px] text-slate">{label}</div>
      <div className="mt-0.5 text-[15px] font-bold text-ink">{value}</div>
      {note && <div className="text-[12px] text-slate">{note}</div>}
    </div>
  )
}

const sevDot = (s?: string) => (s === 'blocking' ? 'bg-fail' : s === 'warning' ? 'bg-unk' : 'bg-info')

export function ResponseView({ r, ms }: { r?: ToolResponse | null; ms?: number }) {
  if (!r || typeof r !== 'object') return <p className="text-slate">No response.</p>
  const st = STATUS[r.status ?? ''] ?? { tone: 'neutral' as const, word: r.status || '—' }
  const vals = Object.entries(r.calculated_values || {})
  const ev = r.evidence || []
  const fnd = r.findings || []
  const lists = ([['Assumptions', r.assumptions], ['Missing information', r.missing_information], ['Errors', r.errors]] as const)
    .filter(([, l]) => l && l.length) as [string, string[]][]
  const time = ms !== undefined ? `${Math.round(ms)} ms` : r.execution_time_ms ? `${Math.round(r.execution_time_ms)} ms` : '—'
  return (
    <div>
      <div className="mb-6 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-3 xl:grid-cols-5">
        <Cell label="Tool status" value={<Status tone={st.tone}>{st.word}</Status>} />
        <Cell label="Evidence quality" value={r.confidence_score == null ? '—' : r.confidence_score.toFixed(2)} note="0–1, not a probability" />
        <Cell label="Human review" value={r.requires_human_review ? <Status tone="unk">Required</Status> : <Status tone="pass">Not required</Status>} />
        <Cell label="Model used" value={r.model_used || 'None'} note={r.model_used ? 'language only' : 'deterministic code'} />
        <Cell label="Time" value={time} note="round trip over MCP" />
      </div>

      {fnd.length > 0 && (
        <Section title="Findings" note={fnd.length}>
          <ul className="divide-y divide-line2">
            {fnd.map((f, i) => (
              <li key={i} className="grid grid-cols-[14px_minmax(0,1fr)] gap-2 py-2 text-[14px] leading-relaxed">
                <span className={`mt-[7px] size-2 rounded-full ${sevDot(f.severity)}`} aria-label={f.severity} />
                <span>
                  {f.business_message || f.message}
                  {f.business_message && f.message && f.message !== f.business_message && (
                    <span className="block text-[13px] text-slate">{f.message}</span>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {vals.length > 0 && (
        <Section title="Calculated values" note={`from deterministic code · ${vals.length}`}>
          <Vals rows={vals.slice(0, 24)} />
          {vals.length > 24 && <Disclosure label={`All ${vals.length} values`}><Vals rows={vals.slice(24)} /></Disclosure>}
        </Section>
      )}

      {ev.length > 0 && (
        <Section title="Evidence" note={ev.length}>
          <ul className="divide-y divide-line2">
            {ev.slice(0, 8).map((e, i) => (
              <li key={i} className="py-2.5 text-[13.5px]">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <b>{e.document_title || e.file_or_url || e.source_type}</b>
                  {e.page && <span className="text-slate">page {e.page}</span>}
                  {e.section && <span className="text-slate">{e.section}</span>}
                  {e.verification_status && <Tag>{String(e.verification_status).toLowerCase().replaceAll('_', ' ')}</Tag>}
                  {e.provenance && <Tag tone="warn">{String(e.provenance).toLowerCase().replaceAll('_', ' ')}</Tag>}
                </div>
                {e.excerpt && <q className="mt-1 block font-mono text-[12px] text-ink2 [quotes:none]">{e.excerpt}</q>}
              </li>
            ))}
          </ul>
          {ev.length > 8 && <p className="text-[13px] text-slate">and {ev.length - 8} more in the raw response</p>}
        </Section>
      )}

      {lists.map(([t, l]) => (
        <Section key={t} title={t}>
          <ul className="divide-y divide-line2">
            {l.map((x, i) => (
              <li key={i} className="grid grid-cols-[14px_minmax(0,1fr)] gap-2 py-2 text-[14px]">
                <span className={`mt-[7px] size-2 rounded-full ${t === 'Errors' ? 'bg-fail' : t === 'Missing information' ? 'bg-unk' : 'bg-[#9aa3ad]'}`} />
                <span>{x}</span>
              </li>
            ))}
          </ul>
        </Section>
      ))}

      <Disclosure label="Raw ToolResponse (JSON)"><Pre value={r} /></Disclosure>
    </div>
  )
}

function Vals({ rows }: { rows: [string, unknown][] }) {
  return (
    <div className="grid gap-x-6 sm:grid-cols-2">
      {rows.map(([k, v]) => (
        <div key={k} className="flex justify-between gap-3 border-b border-line2 py-1.5 text-[13px]">
          <span className="break-all text-ink2">{k}</span>
          <span className="font-semibold whitespace-nowrap tabular-nums">{fmt(v)}</span>
        </div>
      ))}
    </div>
  )
}

/** The stand-in's own deterministic footer, one line per check. */
export function ChecksList({ footer }: { footer: string }) {
  const lines = footer.split('\n').filter((l) => l.trim() && !/^[-=]{5,}$/.test(l.trim()) && !/^Checked by the stand-in/.test(l.trim()))
  return (
    <ul className="divide-y divide-line2 text-[14px]">
      {lines.map((l, i) => {
        const sub = /^\s+\*/.test(l)
        const t = l.replace(/^\s*[-*]\s*/, '')
        const bad = /NOT matched|did not complete|blocking condition/.test(t)
        return (
          <li key={i} className={`py-2 leading-relaxed ${sub ? 'pl-5 text-[13px] text-ink2' : ''}`}>
            {bad && !sub && <Status tone="unk" className="mr-2">Check</Status>}
            {t}
          </li>
        )
      })}
    </ul>
  )
}
