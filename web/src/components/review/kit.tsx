/* Review dashboard kit: the few plain building blocks every view uses, so the screens look and read the same.
   Rules (Mahak): plain words, not codes; one idea per card; details (sources, raw values) folded away; no decoration. */
import { useState, type ReactNode } from 'react'
import { ChevronDown, ChevronRight, Loader2 } from 'lucide-react'
import { type Obj, type Tone, status, useReview, verdict } from '@/lib/review'

export const TONE_TEXT: Record<Tone, string> = { pass: 'text-pass', fail: 'text-fail', unk: 'text-unk', info: 'text-info', neutral: 'text-slate' }
const TONE_DOT: Record<Tone, string> = { pass: 'bg-pass', fail: 'bg-fail', unk: 'bg-unk', info: 'bg-info', neutral: 'bg-slate' }
const TONE_BOX: Record<Tone, string> = {
  pass: 'border-pass/25 bg-pass-bg', fail: 'border-fail/25 bg-fail-bg', unk: 'border-unk/25 bg-unk-bg', info: 'border-info/20 bg-info-bg', neutral: 'border-line bg-surface',
}

/* ------------------------------------------------------------------ layout */
export function Card({ title, note, children, className = '', right, id }: { title?: ReactNode; note?: ReactNode; children: ReactNode; className?: string; right?: ReactNode; id?: string }) {
  return (
    <section id={id} className={`rounded-xl border border-line bg-white px-5 py-5 sm:px-6 ${className}`}>
      {(title || right) && (
        <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
          <div>
            {title && <h3 className="text-[17px] leading-snug font-bold text-ink">{title}</h3>}
            {note && <p className="mt-1 text-[14px] leading-relaxed text-slate">{note}</p>}
          </div>
          {right}
        </div>
      )}
      {children}
    </section>
  )
}

/** A card whose body is folded away until opened (for detail most readers do not need). */
export function Fold({ title, note, children, open = false, id }: { title: ReactNode; note?: ReactNode; children: ReactNode; open?: boolean; id?: string }) {
  const [o, setO] = useState(open)
  return (
    <section id={id} className="rounded-xl border border-line bg-white">
      <button type="button" onClick={() => setO(!o)} aria-expanded={o} className="flex w-full items-start gap-2 px-5 py-4 text-left sm:px-6">
        {o ? <ChevronDown className="mt-0.5 size-4 shrink-0 text-slate" /> : <ChevronRight className="mt-0.5 size-4 shrink-0 text-slate" />}
        <span>
          <span className="text-[16px] font-bold text-ink">{title}</span>
          {note && <span className="ml-2 text-[14px] text-slate">{note}</span>}
        </span>
      </button>
      {o && <div className="border-t border-line2 px-5 py-4 sm:px-6">{children}</div>}
    </section>
  )
}

/** The one-sentence summary at the top of a view: what is going on, in plain words. */
export function Lead({ children }: { children: ReactNode }) {
  return <p className="text-[16px] leading-relaxed text-ink">{children}</p>
}

export function Callout({ tone = 'neutral', title, children }: { tone?: Tone; title?: ReactNode; children?: ReactNode }) {
  return (
    <div className={`rounded-lg border px-4 py-3 text-[14.5px] leading-relaxed ${TONE_BOX[tone]}`}>
      {title && <div className={`font-semibold ${tone === 'neutral' ? 'text-ink' : TONE_TEXT[tone]}`}>{title}</div>}
      {children && <div className="text-ink2">{children}</div>}
    </div>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-lg border border-dashed border-line px-4 py-8 text-center text-[14.5px] text-slate">{children}</div>
}

/** Label → value rows, e.g. on a quote or the order package. */
export function Facts({ rows }: { rows: [ReactNode, ReactNode][] }) {
  return (
    <dl className="divide-y divide-line2">
      {rows.filter((r) => r[1] !== null && r[1] !== undefined && r[1] !== false).map(([k, v], i) => (
        <div key={i} className="grid gap-1 py-2 sm:grid-cols-[200px_1fr] sm:gap-4">
          <dt className="text-[14px] text-slate">{k}</dt>
          <dd className="text-[14.5px] leading-relaxed text-ink">{v}</dd>
        </div>
      ))}
    </dl>
  )
}

/** A plain table: header labels + rows of cells. Keep columns few; put detail in a Fold. */
export function Table({ head, rows, className = '' }: { head: ReactNode[]; rows: ReactNode[][]; className?: string }) {
  return (
    <div className={`overflow-x-auto ${className}`}>
      <table className="w-full border-collapse text-left text-[14.5px]">
        <thead>
          <tr className="border-b border-line text-[13px] text-slate">{head.map((h, i) => <th key={i} className="py-2 pr-4 font-medium">{h}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b border-line2 align-top last:border-0">{r.map((cell, j) => <td key={j} className="py-2.5 pr-4 leading-snug">{cell}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/* ------------------------------------------------------------------ words with a colour, no pills */
export function Word({ tone, children, dot = true }: { tone: Tone; children: ReactNode; dot?: boolean }) {
  return (
    <span className={`inline-flex items-center gap-1.5 font-semibold ${TONE_TEXT[tone]}`}>
      {dot && <span className={`size-2 shrink-0 rounded-full ${TONE_DOT[tone]}`} aria-hidden />}{children}
    </span>
  )
}
export function Verdict({ cls, long = false }: { cls?: string | null; long?: boolean }) {
  const v = verdict(cls)
  return <Word tone={v.tone}>{long && v.long ? v.long : v.word}</Word>
}
export function Status({ s }: { s?: string | null }) {
  const v = status(s)
  return <Word tone={v.tone}>{v.word}</Word>
}
export function Synthetic() {
  return <span className="rounded border border-line px-1.5 py-px text-[12px] font-medium text-slate">synthetic</span>
}

/* ------------------------------------------------------------------ buttons */
/** Button for a backend action. `onRun` should go through ctx.run so errors and refresh are handled. */
export function Btn({ children, onRun, primary, danger, small, guide, disabled, title }: {
  children: ReactNode; onRun: () => Promise<unknown> | unknown; primary?: boolean; danger?: boolean; small?: boolean; guide?: string; disabled?: boolean; title?: string
}) {
  const [busy, setBusy] = useState(false)
  const { nextStep } = useReview()
  const nudge = guide && nextStep && nextStep.target === guide
  const look = primary ? 'bg-teal text-white hover:bg-teal-hover border-teal' : danger ? 'border-fail/40 text-fail hover:bg-fail-bg' : 'border-line text-ink hover:bg-surface'
  return (
    <button type="button" data-guide={guide} title={title} disabled={busy || disabled}
      onClick={async () => { setBusy(true); try { await onRun() } finally { setBusy(false) } }}
      className={`inline-flex items-center gap-2 rounded-lg border font-semibold transition disabled:cursor-not-allowed disabled:opacity-50 ${small ? 'px-2.5 py-1 text-[13px]' : 'px-3.5 py-2 text-[14px]'} ${look} ${nudge ? 'ring-2 ring-mark ring-offset-2' : ''}`}>
      {busy && <Loader2 className="size-4 animate-spin" />}{busy ? 'Working…' : children}
    </button>
  )
}
export function Actions({ children }: { children: ReactNode }) {
  return <div className="mt-3 flex flex-wrap items-center gap-2">{children}</div>
}

/* ------------------------------------------------------------------ sources (evidence), folded by default */
function findDoc(docs: Obj[], e: Obj): Obj | undefined {
  const f = String(e.file_or_url || '').replace(/\\/g, '/').replace(/^.*data\/demo\//, 'data/demo/')
  return docs.find((d) => d.path && f && String(d.path).replace(/\\/g, '/').endsWith(f)) || docs.find((d) => d.path === e.file_or_url)
}
/** "Sources (n)" disclosure: each source names the document and page; pages open in the document viewer. */
export function Sources({ ev, label = 'Sources' }: { ev?: Obj[] | null; label?: string }) {
  const [o, setO] = useState(false)
  const { docs, viewDoc } = useReview()
  if (!ev || !ev.length) return null
  return (
    <span className="text-[13px]">
      <button type="button" onClick={() => setO(!o)} className="font-semibold text-teal hover:underline">{o ? 'Hide' : label} ({ev.length})</button>
      {o && (
        <ul className="mt-1 space-y-1">
          {ev.map((e, i) => {
            const d = findDoc(docs, e)
            const name = `${e.document_title || e.source_type || 'source'}${e.page ? `, page ${e.page}` : ''}`
            return (
              <li key={i} className="leading-snug text-ink2">
                {d && e.page ? <button type="button" className="text-left font-medium text-teal hover:underline" onClick={() => viewDoc(d.id, Number(e.page), e.excerpt || '')}>{name}</button> : <span className="font-medium">{name}</span>}
                {e.excerpt && <span className="text-slate"> — “{e.excerpt}”</span>}
              </li>
            )
          })}
        </ul>
      )}
    </span>
  )
}

/* ------------------------------------------------------------------ a small SVG line chart (no chart library) */
export interface Series { name: string; color: string; points: [number, number | null][]; dash?: boolean; width?: number }
export function LineChart({ series, x, y, bands = [], hlines = [], vlines = [], markers = [], height = 300 }: {
  series: Series[]
  x: { label: string; min: number; max: number; ticks?: number[]; suffix?: string }
  y: { label: string; min: number; max: number; ticks?: number[] }
  bands?: { x0?: number; x1?: number; y0?: number; y1?: number; color: string; label?: string }[]
  hlines?: { y: number; color: string; label?: string; dash?: boolean }[]
  vlines?: { x: number; color: string; label?: string; dash?: boolean }[]
  markers?: { x: number; y: number; color: string; label?: string }[]
  height?: number
}) {
  const W = 760, H = height, L = 56, R = 16, T = 16, B = 46
  const sx = (v: number) => L + ((v - x.min) / (x.max - x.min)) * (W - L - R)
  const sy = (v: number) => T + (1 - (v - y.min) / (y.max - y.min)) * (H - T - B)
  const ticks = (a: { min: number; max: number; ticks?: number[] }) => a.ticks ?? Array.from({ length: 6 }, (_, i) => +(a.min + (i * (a.max - a.min)) / 5).toFixed(2))
  const clampY = (v: number) => Math.max(y.min, Math.min(y.max, v))
  const path = (pts: [number, number | null][]) => {
    let d = '', pen = false
    for (const [px, py] of pts) {
      if (py == null || py < y.min - 1e-9 || py > y.max + 1e-9 || px < x.min || px > x.max) { pen = false; continue }
      d += `${pen ? 'L' : 'M'}${sx(px).toFixed(1)},${sy(py).toFixed(1)} `
      pen = true
    }
    return d
  }
  return (
    <div className="w-full">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={`${y.label} against ${x.label}`}>
        {bands.map((b, i) => (
          <rect key={i} x={sx(b.x0 ?? x.min)} y={sy(clampY(b.y1 ?? y.max))} width={sx(b.x1 ?? x.max) - sx(b.x0 ?? x.min)} height={sy(clampY(b.y0 ?? y.min)) - sy(clampY(b.y1 ?? y.max))} fill={b.color} />
        ))}
        {ticks(y).map((t) => (
          <g key={'y' + t}><line x1={L} x2={W - R} y1={sy(t)} y2={sy(t)} stroke="#eef0f2" /><text x={L - 8} y={sy(t) + 4} textAnchor="end" fontSize="12" fill="#66717d">{t}</text></g>
        ))}
        {ticks(x).map((t) => (
          <g key={'x' + t}><line x1={sx(t)} x2={sx(t)} y1={T} y2={H - B} stroke="#f3f4f6" /><text x={sx(t)} y={H - B + 18} textAnchor="middle" fontSize="12" fill="#66717d">{t}{x.suffix ?? ''}</text></g>
        ))}
        {hlines.map((h, i) => (
          <g key={'h' + i}><line x1={L} x2={W - R} y1={sy(h.y)} y2={sy(h.y)} stroke={h.color} strokeWidth="1.5" strokeDasharray={h.dash ? '6 4' : undefined} />
            {h.label && <text x={W - R - 4} y={sy(h.y) - 6} textAnchor="end" fontSize="12" fill={h.color}>{h.label}</text>}</g>
        ))}
        {vlines.map((v, i) => (
          <g key={'v' + i}><line x1={sx(v.x)} x2={sx(v.x)} y1={T} y2={H - B} stroke={v.color} strokeWidth="1.5" strokeDasharray={v.dash ? '3 4' : undefined} />
            {v.label && <text x={sx(v.x) + 5} y={T + 12} fontSize="12" fill={v.color}>{v.label}</text>}</g>
        ))}
        {series.map((s) => <path key={s.name} d={path(s.points)} fill="none" stroke={s.color} strokeWidth={s.width ?? 2.5} strokeDasharray={s.dash ? '7 5' : undefined} strokeLinejoin="round" />)}
        {markers.map((m, i) => (
          <g key={'m' + i}><circle cx={sx(m.x)} cy={sy(clampY(m.y))} r="6" fill={m.color} stroke="#fff" strokeWidth="2" />
            {m.label && <text x={sx(m.x) + 9} y={sy(clampY(m.y)) - 8} fontSize="12" fontWeight="600" fill={m.color}>{m.label}</text>}</g>
        ))}
        <text x={(L + W - R) / 2} y={H - 6} textAnchor="middle" fontSize="13" fill="#3a434d">{x.label}</text>
        <text x={14} y={(T + H - B) / 2} textAnchor="middle" fontSize="13" fill="#3a434d" transform={`rotate(-90 14 ${(T + H - B) / 2})`}>{y.label}</text>
      </svg>
      <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-[13px] text-ink2">
        {series.filter((s) => !s.name.startsWith('_')).map((s) => (
          <span key={s.name} className="inline-flex items-center gap-1.5"><span className="inline-block h-0.5 w-5" style={{ background: s.color, borderTop: s.dash ? `2px dashed ${s.color}` : undefined }} />{s.name}</span>
        ))}
      </div>
    </div>
  )
}

export const PUMP_COLORS = ['#0F5C63', '#bf2b1d', '#9a5b00', '#1f4fb0', '#5b6b7a', '#7a3fa0']
