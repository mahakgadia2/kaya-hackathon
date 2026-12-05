// Formatting helpers shared by the console views. Everything that ends up as HTML is escaped first.
import type { Obj, ToolResponse } from './api'

export const esc = (s: unknown) =>
  s === null || s === undefined
    ? ''
    : String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!)

export function fmt(v: unknown): string {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'number')
    return Number.isInteger(v)
      ? v.toLocaleString('en-IN')
      : Math.abs(v) >= 100
        ? v.toLocaleString('en-IN', { maximumFractionDigits: 1 })
        : String(+v.toFixed(4))
  if (typeof v === 'boolean') return v ? 'yes' : 'no'
  if (typeof v === 'object') return JSON.stringify(v)
  return String(v)
}

/** One-line, human description of a tool argument (the full value is available behind a disclosure). */
export function about(v: unknown): string {
  if (v === null || v === undefined) return 'none'
  if (Array.isArray(v)) {
    if (!v.length) return 'empty list'
    const f = v[0]
    if (f && typeof f === 'object') {
      if ('candidate_id' in f && 'unit_price_inr' in f) return `${v.length} quotations (${v.map((q: Obj) => q.candidate_id).join(', ')})`
      if ('candidate_id' in f && 'classification' in f) return `${v.length} candidate rows (${v.map((q: Obj) => q.candidate_id).join(', ')})`
      if ('fixed_finish_day' in f || 'duration_days' in f || 'depends_on' in f) return `schedule: ${v.length} activities`
      return `list of ${v.length} objects`
    }
    return v.join(', ')
  }
  if (typeof v === 'object') {
    const o = v as Obj
    if (o.manufacturer && o.model) return `pump configuration ${o.manufacturer} ${o.model}, revision ${o.revision}`
    if ('unit_price_inr' in o) return `quotation for ${o.candidate_id}: ₹${fmt(o.unit_price_inr)}, ${o.lead_time_days_min}–${o.lead_time_days_max} days`
    if (o.scenarios && o.requirements) return `project system model: ${o.scenarios.length} operating scenarios, ${o.requirements.length} requirements`
    if ('classification' in o && 'checks' in o) return `engineering result: ${o.classification}, ${o.checks.length} checks`
    if (o.type_id && o.delta_k !== undefined) return `modification plan ${String(o.type_id).replaceAll('_', ' ')} for ${o.candidate_id}: adds ΔK ${o.delta_k}`
    if ('state' in o && 'candidate_id' in o) return `case snapshot for ${o.candidate_id} (state ${o.state})`
    const keys = Object.keys(o)
    return keys.length <= 6 ? keys.map((k) => `${k}: ${fmt(o[k])}`).join(', ') : `object with ${keys.length} fields`
  }
  return fmt(v)
}

export const isBig = (v: unknown) => v !== null && typeof v === 'object' && JSON.stringify(v).length > 120

export function firstFinding(r?: ToolResponse | null): string {
  const f = r?.findings?.[0]
  return f ? f.business_message || f.message || '' : r?.errors?.[0] || ''
}

/** Tool status says whether the call produced a usable result, not whether the pump passes: OK stays neutral. */
export const STATUS: Record<string, { tone: Tone; word: string }> = {
  OK: { tone: 'neutral', word: 'Completed' },
  PARTIAL: { tone: 'unk', word: 'Partial result' },
  NEEDS_HUMAN: { tone: 'unk', word: 'Needs a person' },
  ERROR: { tone: 'fail', word: 'Error' },
  STUB: { tone: 'neutral', word: 'Not implemented' },
}
export type Tone = 'pass' | 'fail' | 'unk' | 'info' | 'neutral'

/** Small markdown subset for the model's answer. Input is escaped first, so the output is safe as HTML. */
export function mdLite(text: string, flagged: string[] = []): string {
  const inline = (s: string) => {
    let h = esc(s)
      .replace(/\$([^$]+)\$/g, (_, m: string) =>
        '<code>' + m.replace(/\\Delta\s*/g, 'Δ').replace(/\\text\{([^}]*)\}/g, '$1').replace(/\^2/g, '²').replace(/\^3/g, '³').replace(/[{}]/g, '') + '</code>')
      .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/(^|\s)\*([^*]+)\*/g, '$1<i>$2</i>')
    for (const f of flagged) h = h.split(esc(f)).join(`<span class="flag" title="Not found in any tool output">${esc(f)}</span>`)
    return h
  }
  const out: string[] = []
  let list: string | null = null
  const close = () => { if (list) { out.push(`</${list}>`); list = null } }
  for (const line of text.split('\n')) {
    const t = line.trim()
    let m: RegExpMatchArray | null
    if (!t) { close(); continue }
    if (t === '---') { close(); out.push('<hr>'); continue }
    if ((m = t.match(/^#{1,4}\s+(.*)/))) { close(); out.push(`<h4>${inline(m[1])}</h4>`); continue }
    const indent = line.length - line.trimStart().length
    if ((m = t.match(/^[-*]\s+(.*)/)) || (m = t.match(/^\d+\.\s+(.*)/))) {
      const kind = /^\d/.test(t) && indent === 0 ? 'ol' : 'ul'
      if (list !== kind) { close(); out.push(`<${kind}>`); list = kind }
      out.push(`<li style="margin-left:${Math.min(indent, 9) * 6}px">${inline(m[1])}</li>`)
      continue
    }
    close()
    out.push(`<p>${inline(t)}</p>`)
  }
  close()
  return out.join('')
}
