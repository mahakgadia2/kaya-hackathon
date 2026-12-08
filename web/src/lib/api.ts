// Thin client for the FastAPI backend (equiva/api/console.py). Same origin in production; Vite proxies /api in dev.

export type Json = null | boolean | number | string | Json[] | { [k: string]: Json }
export type Obj = Record<string, any>

export interface ToolResponse {
  tool_name?: string
  status?: string
  result?: Obj | null
  findings?: { severity?: string; message?: string; business_message?: string }[]
  calculated_values?: Record<string, unknown>
  evidence?: Obj[]
  assumptions?: string[]
  missing_information?: string[]
  errors?: string[]
  confidence_score?: number | null
  requires_human_review?: boolean
  execution_time_ms?: number
  model_used?: string | null
}

export interface BriefCandidate {
  candidate_id: string; name: string | null; revision: number | null; classification: string | null; rank?: number
  flows: Record<string, number>; modification: { type: string; delta_k: number } | null
  cost: { equipment_inr: number | null; modification_inr: number | null; installation_inr: number | null; commissioning_inr: number | null
    installed_total_inr: number | null; lifecycle_npv_inr: number | null; unknown: string[]; status: string } | null
  forecast: { p10_ready_day: number | null; p50_ready_day: number | null; p90_ready_day: number | null; point_estimate_ready_day: number | null
    target_day: number | null; prob_ready_by_target: number | null } | null
  excluded_reason: string | null; finding: string | null
  fails: { what: string; scenario: string | null; required: string | null; observed: string | null }[]
}
export interface Brief {
  top: { candidate_id: string; classification: string; reasons: string[]; rank: number } | null
  pareto_front: string[]; candidates: BriefCandidate[]; target_day: number
  release: { allowed: boolean; items: { kind: 'clearance' | 'approval' | 'other'; label: string; spool: boolean; text: string }[] } | null
}

export interface Mode { id: 'recorded' | 'scripted' | 'swgr1' | 'live'; label: string; model: string | null; available: boolean; detail: string }
export interface ToolInfo { name: string; description: string; input_schema?: Obj; uses_case_db?: boolean }
export interface RefInfo { name: string; about: string }

export type RunEvent =
  | { type: 'start'; mode: string; prompt: string; model: string | null; recorded_on: string | null; source: string | null }
  | { type: 'connected'; transport: string; tools: number; names: string[] }
  | { type: 'model_turn'; turn: number; model_ms: number; tokens: [number | null, number | null]; note?: string; calls: string[] }
  | { type: 'call_start'; step: number; tool: string; by: string; raw_args: Obj | null; reconstructed?: Record<string, string> | null; args: Obj }
  | { type: 'call_end'; step: number; tool: string; ms: number; is_error: boolean; response: ToolResponse }
  | { type: 'model_saw'; steps: number[]; items: { tool: string; brief: Obj }[] }
  | { type: 'mailbox'; text: string }
  | { type: 'sendback'; text: string }
  | { type: 'model_answer'; turn: number; model_ms: number; tokens: [number | null, number | null]; repeat: boolean; text: string }
  | ({ type: 'brief' } & Brief)
  | { type: 'done'; footer: string | null; summary?: string; calls: number }
  | { type: 'error'; message: string }
  | { type: 'end' }

export async function getJSON<T>(url: string, opts?: RequestInit): Promise<T> {
  const res = await fetch(url, opts)
  const body = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(body.detail || body.error || `HTTP ${res.status}`)
  return body as T
}

/** Read the server-sent event stream of a run; calls onEvent for each JSON event. */
export async function streamRun(mode: string, prompt: string, onEvent: (ev: RunEvent) => void, signal?: AbortSignal) {
  const qs = new URLSearchParams({ mode })
  if (mode === 'live' && prompt) qs.set('prompt', prompt)
  const res = await fetch(`/api/console/run/stream?${qs}`, { signal })
  if (!res.ok || !res.body) {
    const b = await res.json().catch(() => ({}))
    throw new Error(b.detail || `HTTP ${res.status}`)
  }
  const reader = res.body.getReader()
  const dec = new TextDecoder()
  let buf = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buf += dec.decode(value, { stream: true })
    let i: number
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const chunk = buf.slice(0, i)
      buf = buf.slice(i + 2)
      const line = chunk.split('\n').find((l) => l.startsWith('data: '))
      if (line) onEvent(JSON.parse(line.slice(6)))
    }
  }
}
