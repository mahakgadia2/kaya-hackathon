// Run state for one agent run streamed from /api/console/run/stream, with presentation pacing.
import { useCallback, useEffect, useReducer, useRef } from 'react'
import { streamRun, type Brief, type Obj, type RunEvent, type ToolResponse } from './api'

export const SWGR1_TASK = 'Switchboard SWGR-1 for the data centre is late; three substitutes are quoted. Which one will really work in our system, can we trust the supplier, and what must happen before ordering?'
export const RECORDED_TASK = 'CHWP-001 chilled-water pump for Data Centre Alpha is late; find a substitute that will work in the real system and tell me what must happen before ordering.'

export interface CallData {
  step: number; tool: string; turn: number; by: string; raw: Obj | null; args: Obj
  rebuilt?: Record<string, string> | null
  end?: { ms: number; is_error: boolean; response: ToolResponse }
  saw?: Obj
}
export type Item =
  | { id: string; kind: 'turn'; who: 'model' | 'stand-in' | 'script'; turn: number; ms?: number; calls?: number }
  | { id: string; kind: 'call'; step: number }
  | { id: string; kind: 'mailbox'; text: string }
  | { id: string; kind: 'sendback'; text: string }
  | { id: string; kind: 'answer'; texts: string[]; sendbacks: string[]; turn: number; ms: number }
  | { id: string; kind: 'done'; footer: string | null; summary?: string; calls: number }

export interface RunState {
  phase: 'idle' | 'running' | 'paused' | 'finished'
  error: string | null
  mode: string; model: string | null; recordedOn: string | null; prompt: string
  tools: number | null
  items: Item[]; calls: Record<number, CallData>; turn: number
  answer: string | null; flagged: string[]; brief: Brief | null
}
export const initialRun: RunState = { phase: 'idle', error: null, mode: 'recorded', model: null, recordedOn: null, prompt: '',
  tools: null, items: [], calls: {}, turn: 0, answer: null, flagged: [], brief: null }

type Action = { type: 'reset'; prompt: string; mode: string } | { type: 'ev'; ev: RunEvent } | { type: 'phase'; phase: RunState['phase'] }
let seq = 0
const nid = (k: string) => `${k}${++seq}`

function reducer(s: RunState, a: Action): RunState {
  if (a.type === 'reset') return { ...initialRun, phase: 'running', prompt: a.prompt, mode: a.mode }
  if (a.type === 'phase') return { ...s, phase: a.phase }
  const ev = a.ev
  const add = (it: Item): RunState => ({ ...s, items: [...s.items, it] })
  switch (ev.type) {
    case 'start': {
      const d = ev.recorded_on ? new Date(ev.recorded_on + 'T12:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : null
      return { ...s, mode: ev.mode, model: ev.model, recordedOn: d, prompt: ev.prompt }
    }
    case 'connected': return { ...s, tools: ev.tools }
    case 'model_turn': return { ...add({ id: nid('t'), kind: 'turn', who: 'model', turn: ev.turn, ms: ev.model_ms, calls: ev.calls.length }), turn: ev.turn }
    case 'call_start': {
      let items = s.items
      if (ev.by === 'stand-in') items = [...items, { id: nid('t'), kind: 'turn', who: 'stand-in', turn: s.turn }]
      if (ev.by === 'script' && !items.some((i) => i.kind === 'turn')) items = [...items, { id: nid('t'), kind: 'turn', who: 'script', turn: 0 }]
      const c: CallData = { step: ev.step, tool: ev.tool, turn: s.turn, by: ev.by, raw: ev.raw_args, args: ev.args, rebuilt: ev.reconstructed }
      return { ...s, calls: { ...s.calls, [ev.step]: c }, items: [...items, { id: `c${ev.step}`, kind: 'call', step: ev.step }] }
    }
    case 'call_end': {
      const c = s.calls[ev.step]
      return c ? { ...s, calls: { ...s.calls, [ev.step]: { ...c, end: { ms: ev.ms, is_error: ev.is_error, response: ev.response } } } } : s
    }
    case 'model_saw': {
      const calls = { ...s.calls }
      ev.steps.forEach((st, i) => { if (calls[st]) calls[st] = { ...calls[st], saw: ev.items[i]?.brief } })
      return { ...s, calls }
    }
    case 'mailbox': return add({ id: nid('m'), kind: 'mailbox', text: ev.text })
    case 'sendback': {
      // a send-back belongs to the answer it rejected: keep them together instead of repeating the answer in the thread
      const i = s.items.map((x) => x.kind).lastIndexOf('answer')
      if (i < 0) return add({ id: nid('s'), kind: 'sendback', text: ev.text })
      const a = s.items[i] as Extract<Item, { kind: 'answer' }>
      const items = [...s.items]; items[i] = { ...a, sendbacks: [...a.sendbacks, ev.text] }
      return { ...s, items }
    }
    case 'model_answer': {
      const i = s.items.map((x) => x.kind).lastIndexOf('answer')
      if (i >= 0) {
        const a = s.items[i] as Extract<Item, { kind: 'answer' }>
        const items = [...s.items]; items[i] = { ...a, texts: [...a.texts, ev.text], turn: ev.turn }
        return { ...s, items, answer: ev.text }
      }
      return { ...add({ id: nid('a'), kind: 'answer', texts: [ev.text], sendbacks: [], turn: ev.turn, ms: ev.model_ms }), answer: ev.text }
    }
    case 'brief': { const { type: _t, ...b } = ev; return { ...s, brief: b } }
    case 'done': {
      const m = (ev.footer || '').match(/NOT matched by any tool output: (.*)/)
      const flagged = m ? m[1].split(/,\s+/)  /* items are joined with ", "; "270,000" itself has no space */.map((x) => x.trim()).filter(Boolean) : []
      return { ...add({ id: nid('d'), kind: 'done', footer: ev.footer, summary: ev.summary, calls: ev.calls }), flagged }
    }
    case 'error': return { ...s, error: ev.message }
    case 'end': return { ...s, phase: 'finished' }
  }
  return s
}

const WEIGHT: Partial<Record<RunEvent['type'], number>> = { call_start: 1, model_turn: 0.8, mailbox: 1.4, sendback: 1.4, model_answer: 1.6, done: 1.2 }

export function useRun(pace: number) {
  const [state, dispatch] = useReducer(reducer, initialRun)
  const q = useRef<RunEvent[]>([])
  const timer = useRef<number | null>(null)
  const paused = useRef(false)
  const paceRef = useRef(pace)
  paceRef.current = pace

  const pump = useCallback(() => {
    if (timer.current) { clearTimeout(timer.current); timer.current = null }
    if (paused.current || !q.current.length) return
    const ev = q.current.shift()!
    dispatch({ type: 'ev', ev })
    const wait = paceRef.current * (WEIGHT[q.current[0]?.type] || 0)
    if (q.current.length) timer.current = window.setTimeout(pump, wait)
  }, [])

  const push = useCallback((ev: RunEvent) => { q.current.push(ev); if (!timer.current && !paused.current) pump() }, [pump])

  const run = useCallback(async (mode: string, prompt: string) => {
    q.current = []; paused.current = false
    if (timer.current) { clearTimeout(timer.current); timer.current = null }
    dispatch({ type: 'reset', prompt, mode })
    try { await streamRun(mode, prompt, push) } catch (e) { push({ type: 'error', message: (e as Error).message }); push({ type: 'end' }) }
  }, [push])

  const togglePause = useCallback(() => {
    paused.current = !paused.current
    dispatch({ type: 'phase', phase: paused.current ? 'paused' : 'running' })
    if (!paused.current) pump(); else if (timer.current) { clearTimeout(timer.current); timer.current = null }
  }, [pump])

  useEffect(() => () => { if (timer.current) clearTimeout(timer.current) }, [])
  return { state, run, togglePause }
}
