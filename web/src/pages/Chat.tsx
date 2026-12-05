import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { ArrowUp, ArrowUpRight, Bot, ChevronDown, ChevronRight, Loader2, Lock, Mail, Pause, Play, ShieldAlert, ShieldCheck, SquarePen, Check } from 'lucide-react'
import { Link } from 'react-router-dom'
import { getJSON, type Mode } from '@/lib/api'
import { firstFinding, mdLite, STATUS } from '@/lib/format'
import { RECORDED_TASK, useRun, type CallData, type Item, type RunState } from '@/lib/run'
import { ArgsTable, Callout, ChecksList, Pre, ResponseView, Section } from '@/components/console/ResponseView'
import { Status, Tag } from '@/components/site'
import { FindingsCard } from '@/components/chat/FindingsCard'

const FALLBACK_MODES: Mode[] = [
  { id: 'recorded', label: 'Gemini, recorded run', model: 'gemini', available: true, detail: 'Replays the tool choices Gemini made in a recorded live run. Every tool runs again now.' },
  { id: 'scripted', label: 'Fixed script', model: null, available: true, detail: 'No model: a fixed plan calls the tools in a set order.' },
  { id: 'live', label: 'Gemini, live', model: null, available: false, detail: 'Off on this server.' },
]
const PACES = [{ v: 1600, label: 'Presenting' }, { v: 700, label: 'Normal' }, { v: 0, label: 'Instant' }]

// ------------------------------------------------------------------ thread blocks
type Block =
  | { key: string; kind: 'tools'; head: Extract<Item, { kind: 'turn' }>; steps: number[] }
  | { key: string; kind: 'item'; item: Exclude<Item, { kind: 'turn' } | { kind: 'call' }> }

function toBlocks(items: Item[]): Block[] {
  const out: Block[] = []
  for (const it of items) {
    if (it.kind === 'turn') out.push({ key: it.id, kind: 'tools', head: it, steps: [] })
    else if (it.kind === 'call') {
      const last = out[out.length - 1]
      if (last && last.kind === 'tools') last.steps.push(it.step)
      else out.push({ key: it.id, kind: 'tools', head: { id: it.id, kind: 'turn', who: 'script', turn: 0 }, steps: [it.step] })
    } else out.push({ key: it.id, kind: 'item', item: it })
  }
  return out
}

function AgentAvatar() {
  return <span className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-full bg-teal text-white ring-2 ring-mist/60" aria-hidden><Bot className="size-4" /></span>
}

function ToolRow({ c, s }: { c: CallData; s: RunState }) {
  const [open, setOpen] = useState(false)
  const st = c.end ? STATUS[c.end.response?.status ?? ''] ?? { tone: 'neutral' as const, word: c.end.response?.status ?? '—' } : null
  return (
    <li className="border-t border-line2 first:border-t-0">
      <button onClick={() => setOpen(!open)} aria-expanded={open}
        className="grid w-full grid-cols-[16px_minmax(0,1fr)_auto] items-start gap-x-2.5 px-3.5 py-2.5 text-left transition-colors hover:bg-surface">
        {open ? <ChevronDown className="mt-0.5 size-4 text-slate" /> : <ChevronRight className="mt-0.5 size-4 text-slate" />}
        <span className="min-w-0">
          <span className="font-mono text-[13px] font-semibold">{c.tool}</span>
          <span className="mt-0.5 block truncate text-[13px] text-ink2">{c.end ? firstFinding(c.end.response) || '(no findings)' : 'Running over MCP…'}</span>
        </span>
        <span className="flex items-center gap-2 pt-0.5">
          {c.rebuilt && <Tag tone="warn">input rebuilt</Tag>}
          {st ? <Status tone={st.tone}>{st.word}</Status> : <Loader2 className="size-4 animate-spin text-slate" aria-label="running" />}
          {c.end && <span className="hidden text-[12px] tabular-nums text-slate sm:inline">{Math.round(c.end.ms)} ms</span>}
        </span>
      </button>
      {open && (
        <div className="border-t border-line2 bg-[#fbfbfc] px-4 pt-4 pb-2 sm:px-5">
          {c.by === 'stand-in' && <p className="mb-4 text-[13px] text-slate">Run by the stand-in itself after the answer, not chosen by the model.</p>}
          {c.rebuilt && Object.entries(c.rebuilt).map(([k, why]) => <Callout key={k} tone="warn"><b>Input “{k}” was rebuilt.</b> {why}</Callout>)}
          <Section title="What the agent sent"><ArgsTable raw={c.raw} resolved={c.args} /></Section>
          <Section title="What Equiva returned">
            {c.end ? <>{c.end.is_error && <Callout tone="fail">The MCP call itself reported an error.</Callout>}<ResponseView r={c.end.response} ms={c.end.ms} /></>
              : <p className="text-slate">Running…</p>}
          </Section>
          {c.saw && (
            <Section title="What the model saw back">
              <p className="mb-2 text-[13px] text-slate">A short summary, not the full response. Any number the model quotes must match a value a tool returned.</p>
              <Pre value={c.saw} />
            </Section>
          )}
          {s.mode === 'recorded' && c.by === 'model' && <p className="pb-2 text-[12px] text-slate">Chosen by Gemini in turn {c.turn} of the live run on {s.recordedOn}; executed again just now.</p>}
        </div>
      )}
    </li>
  )
}

function ToolGroup({ b, s }: { b: Extract<Block, { kind: 'tools' }>; s: RunState }) {
  const h = b.head
  const n = b.steps.length
  const label = h.who === 'stand-in' ? 'Release check by the stand-in'
    : h.who === 'script' ? `Called ${n} Equiva tool${n === 1 ? '' : 's'} (fixed script, no model)`
    : `Called ${n} Equiva tool${n === 1 ? '' : 's'}`
  const meta = h.who === 'model' && h.ms !== undefined ? `${s.mode === 'recorded' ? 'Gemini' : s.model} turn ${h.turn} · ${(h.ms / 1000).toFixed(1)} s${s.mode === 'recorded' ? ' (recorded)' : ''}` : null
  if (!n) return null
  return (
    <div className="overflow-hidden rounded-xl border border-[#d3ebe5] bg-white">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 border-b border-[#d3ebe5] bg-aqua px-3.5 py-2 text-[12.5px]">
        <span className="font-semibold text-teal-ink">{label}</span>
        {meta && <span className="text-slate">{meta}</span>}
      </div>
      <ul>{b.steps.map((st) => s.calls[st] && <ToolRow key={st} c={s.calls[st]} s={s} />)}</ul>
    </div>
  )
}

function AnswerBlock({ item, s }: { item: Extract<Item, { kind: 'answer' }>; s: RunState }) {
  const [open, setOpen] = useState(false)
  const text = item.texts[item.texts.length - 1]
  const same = item.texts.every((t) => t === text)
  const outline = text.split('\n').map((l) => l.match(/^#{1,4}\s+(.*)/)?.[1]).filter(Boolean) as string[]
  const who = s.mode === 'recorded' ? 'Gemini' : s.model || 'The model'
  return (
    <div className="rounded-xl border border-line bg-white">
      <button onClick={() => setOpen(!open)} aria-expanded={open} className="flex w-full items-start gap-3 px-4 py-3 text-left hover:bg-surface/60">
        {open ? <ChevronDown className="mt-0.5 size-4 shrink-0 text-slate" /> : <ChevronRight className="mt-0.5 size-4 shrink-0 text-slate" />}
        <span className="min-w-0 flex-1">
          <span className="block text-[14px] font-bold">{who}’s written answer</span>
          <span className="block text-[12.5px] text-slate">
            {s.mode === 'recorded' ? `Live run on ${s.recordedOn}, word for word` : 'Written just now'}
            {outline.length > 0 && <> · {outline.slice(0, 3).join(' · ')}</>}
          </span>
        </span>
        <span className="shrink-0 text-[12.5px] font-semibold text-teal">{open ? 'Hide' : 'Read'}</span>
      </button>
      {item.sendbacks.length > 0 && (
        <div className="flex items-start gap-2 border-t border-line2 bg-[#fffaea] px-4 py-2.5 text-[13px] leading-snug text-[#5c3a00]">
          <ShieldAlert className="mt-0.5 size-4 shrink-0" />
          <span>
            <b>Guardrail: sent back {item.sendbacks.length === 1 ? 'once' : `${item.sendbacks.length} times`}</b>
            {s.flagged.length > 0 ? <> for numbers no tool returned: {s.flagged.join(', ')}.</> : ' for steps or numbers the tools do not support.'}
            {' '}{same ? (item.texts.length > 1 ? `${who} resubmitted the same answer${s.mode === 'recorded' ? ' (the recording has no reply to the send-back)' : ''}.` : '') : `${who} revised it ${item.texts.length - 1} time${item.texts.length > 2 ? 's' : ''}.`}
            {' '}The card below uses only the tools’ numbers.
          </span>
        </div>
      )}
      {open && (
        <div className="border-t border-line2 px-5 py-3">
          {s.flagged.length > 0 && <p className="mb-2 text-[12.5px] text-slate"><span className="rounded-sm bg-fail-bg px-1 text-fail shadow-[inset_0_-1px_0_var(--color-fail)]">Underlined in red</span>: numbers the stand-in’s check could not find in any tool output.</p>}
          <div className="prose-answer text-[15px] leading-[1.7] text-ink" dangerouslySetInnerHTML={{ __html: mdLite(text, s.flagged) }} />
          {item.sendbacks.length > 0 && (
            <div className="mt-3 space-y-1.5 border-t border-line2 pt-3 text-[12.5px] text-ink2">
              <div className="font-semibold text-ink">What the guardrail told the model</div>
              {item.sendbacks.map((t, i) => <p key={i}>{t}</p>)}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

function ItemBlock({ item, s }: { item: Extract<Block, { kind: 'item' }>['item']; s: RunState }) {
  if (item.kind === 'mailbox')
    return (
      <div className="rounded-xl border border-[#c9d6f2] bg-info-bg/60 px-4 py-3">
        <div className="mb-1.5 flex flex-wrap items-center gap-2 text-[13px] font-semibold text-info">
          <Mail className="size-4" /> Supplier reply received <Tag tone="info">simulated e-mail</Tag>
        </div>
        <p className="text-[14px] leading-relaxed text-ink">{item.text}</p>
        <p className="mt-1.5 text-[12.5px] text-slate">Treated as untrusted until the new revision is verified, so the agent has to check it again.</p>
      </div>
    )
  if (item.kind === 'sendback')
    return (
      <div className="rounded-xl border border-[#ecd48a] bg-[#fffaea] px-4 py-3">
        <div className="mb-1.5 flex items-center gap-2 text-[13px] font-semibold text-[#7a5200]"><ShieldAlert className="size-4" /> Guardrail: the answer was sent back to the model</div>
        <p className="text-[14px] leading-relaxed text-ink">{item.text}</p>
      </div>
    )
  if (item.kind === 'answer') return <AnswerBlock item={item} s={s} />
  if (s.brief) return <FindingsCard brief={s.brief} footer={item.footer} summary={item.summary} calls={item.calls} />
  return (
    <div className="rounded-xl border border-line bg-white">
      <div className="flex flex-wrap items-center gap-2 border-b border-line2 px-4 py-2.5 text-[14px] font-bold">
        <ShieldCheck className="size-4" />{item.summary ? 'Summary from the tool outputs' : 'Checked before ordering'}
      </div>
      <div className="px-4 py-2">{item.footer ? <ChecksList footer={item.footer} /> : item.summary ? <Pre value={item.summary} /> : null}</div>
      <div className="flex items-center gap-2 border-t border-line2 bg-surface/70 px-4 py-2.5 text-[13px] font-semibold text-ink2 rounded-b-xl">
        <Check className="size-4 text-pass" /> {item.calls} MCP tool calls, all executed just now. Nothing was approved, sent or ordered.
      </div>
    </div>
  )
}

function workingLabel(s: RunState): string {
  const last = s.items[s.items.length - 1]
  if (!last) return s.tools ? `Connected to Equiva over MCP · ${s.tools} tools` : 'Connecting to Equiva over MCP…'
  if (last.kind === 'call') { const c = s.calls[last.step]; return c?.end ? 'Thinking…' : `Calling ${c?.tool}…` }
  if (last.kind === 'sendback') return 'Model is revising its answer…'
  if (last.kind === 'answer') return 'Checking the answer against the tool outputs…'
  return 'Working…'
}

// ------------------------------------------------------------------ composer
function ModeMenu({ modes, mode, onMode, disabled }: { modes: Mode[]; mode: Mode['id']; onMode: (m: Mode['id']) => void; disabled: boolean }) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const close = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])
  const cur = modes.find((m) => m.id === mode)
  return (
    <div ref={ref} className="relative">
      <button type="button" disabled={disabled} onClick={() => setOpen(!open)} aria-haspopup="listbox" aria-expanded={open}
        className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[13px] font-semibold text-ink2 transition-colors hover:bg-surface disabled:opacity-50">
        {cur?.label}<ChevronDown className="size-3.5" />
      </button>
      {open && (
        <ul role="listbox" className="absolute bottom-full left-0 z-20 mb-2 w-[330px] overflow-hidden rounded-xl border border-line bg-white p-1 shadow-[0_12px_40px_-12px_rgba(16,20,24,.3)]">
          {modes.map((m) => (
            <li key={m.id}>
              <button type="button" role="option" aria-selected={m.id === mode} disabled={!m.available}
                onClick={() => { onMode(m.id); setOpen(false) }}
                className="grid w-full grid-cols-[18px_minmax(0,1fr)] gap-x-2 rounded-lg px-2.5 py-2 text-left hover:bg-surface disabled:cursor-not-allowed disabled:hover:bg-transparent">
                <span className="pt-0.5">{m.id === mode ? <Check className="size-4" /> : !m.available ? <Lock className="size-3.5 text-slate" /> : null}</span>
                <span>
                  <span className={`block text-[13.5px] font-semibold ${m.available ? 'text-ink' : 'text-slate'}`}>{m.label}{!m.available && ' (locked)'}</span>
                  <span className="block text-[12.5px] leading-snug text-slate">{m.detail}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

// ------------------------------------------------------------------ page
export default function Chat() {
  const [modes, setModes] = useState<Mode[]>(FALLBACK_MODES)
  const [mode, setMode] = useState<Mode['id']>('recorded')
  const [draft, setDraft] = useState(RECORDED_TASK)
  const [pace, setPace] = useState(1600)
  const { state: s, run, togglePause } = useRun(pace)
  const [started, setStarted] = useState(false)
  const bottom = useRef<HTMLDivElement>(null)
  const follow = useRef(true)

  useEffect(() => { getJSON<Mode[]>('/api/console/modes').then(setModes).catch(() => {}) }, [])
  useEffect(() => { document.title = 'Procurement agent · uses Equiva over MCP' }, [])
  useEffect(() => {
    const onScroll = () => { follow.current = window.innerHeight + window.scrollY >= document.body.scrollHeight - 160 }
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])
  useLayoutEffect(() => { if (follow.current) bottom.current?.scrollIntoView({ block: 'end' }) }, [s.items.length, s.phase])

  const blocks = useMemo(() => toBlocks(s.items), [s.items])
  const live = mode === 'live'
  const busy = s.phase === 'running' || s.phase === 'paused'
  const task = live ? draft.trim() : RECORDED_TASK
  const send = () => { if (!task || busy) return; follow.current = true; setStarted(true); run(mode, task) }
  const reset = () => { if (busy) return; setStarted(false); setDraft(RECORDED_TASK) }

  return (
    <div className="flex min-h-dvh flex-col bg-gradient-to-b from-aqua-2 via-white to-white text-ink">
      <header className="sticky top-0 z-30 border-b border-[#d3ebe5] bg-white/90 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-[1100px] items-center gap-3 px-4 sm:px-6">
          <Link to="/" className="mr-1 hidden rounded pr-3 text-[1.2rem] font-extrabold tracking-[-0.04em] text-ink sm:block sm:border-r sm:border-line" aria-label="Equiva home">
            equiva<span className="text-mark [-webkit-text-stroke:0.5px_#b8950f]">.</span>
          </Link>
          <AgentAvatar />
          <div className="min-w-0 leading-tight">
            <div className="truncate text-[15px] font-bold">Procurement agent</div>
            <div className="truncate text-[12px] text-slate">Stand-in, not Kaya’s Amber · uses <b className="font-semibold text-ink2">equiva.</b> over MCP</div>
          </div>
          <div className="ml-auto flex items-center gap-1.5">
            <button onClick={reset} disabled={busy || !started} className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[13px] font-semibold text-ink2 hover:bg-surface disabled:opacity-40">
              <SquarePen className="size-4" /><span className="hidden sm:inline">New chat</span>
            </button>
            <Link to="/" className="hidden rounded-lg px-2.5 py-1.5 text-[13px] font-semibold text-ink2 hover:bg-surface md:inline-flex">About Equiva</Link>
            <a href="/index.html" className="inline-flex items-center gap-1 rounded-lg border border-line px-2.5 py-1.5 text-[13px] font-semibold hover:bg-surface">
              <span className="hidden sm:inline">Review dashboard</span><span className="sm:hidden">Dashboard</span><ArrowUpRight className="size-3.5" />
            </a>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-[860px] flex-1 px-4 pb-8 sm:px-6">
        {!started ? (
          <div className="flex min-h-[calc(100dvh-260px)] flex-col justify-center py-10">
            <div className="relative overflow-hidden rounded-3xl bg-teal-ink px-7 py-10 text-white shadow-[0_24px_60px_-30px_rgba(11,47,54,.8)] sm:px-10 sm:py-12">
              <div className="grid-tex pointer-events-none absolute inset-0" aria-hidden />
              <div className="pointer-events-none absolute -top-24 -right-16 size-72 rounded-full bg-teal-2/30 blur-3xl" aria-hidden />
              <div className="relative">
                <p className="text-[13px] font-semibold text-mist">Procurement agent · uses Equiva over MCP</p>
                <h1 className="mt-3 text-[clamp(1.9rem,4vw,2.6rem)] leading-tight font-extrabold tracking-[-0.03em]">What do you need to <span className="hl text-ink">source</span>?</h1>
                <p className="mt-3 max-w-[58ch] text-[15.5px] leading-relaxed text-white/80">
                  This agent finds substitutes for late equipment. Before it recommends anything, it asks Equiva’s specialist tools whether
                  the substitute will really work in your system, what it costs installed, and when it can be in service.
                </p>
              </div>
            </div>
            <button onClick={() => { setDraft(RECORDED_TASK); send() }}
              className="group mt-6 max-w-[680px] rounded-2xl border border-[#cfe9e3] bg-white px-5 py-4 text-left shadow-[0_10px_30px_-22px_rgba(11,47,54,.5)] transition-colors hover:border-teal-2 hover:bg-aqua-2">
              <span className="flex items-center justify-between text-[12.5px] font-semibold text-teal">Try the demo case <ArrowUp className="size-4 rotate-45 transition-transform group-hover:translate-x-0.5" /></span>
              <span className="mt-1 block text-[15px] font-semibold text-ink">{RECORDED_TASK}</span>
            </button>
          </div>
        ) : (
          <div className="space-y-6 pt-8">
            {/* the user's message */}
            <div className="flex justify-end">
              <div className="max-w-[85%] rounded-2xl rounded-br-md bg-teal px-4 py-3 text-[15.5px] leading-relaxed text-white shadow-[0_8px_24px_-14px_rgba(15,92,99,.7)]">{s.prompt || task}</div>
            </div>
            <div className="flex gap-3">
              <AgentAvatar />
              <div className="min-w-0 flex-1 space-y-4">
                {s.mode === 'recorded' && s.recordedOn && (
                  <p className="text-[12.5px] text-slate">Replaying the tool choices Gemini made in a live run on {s.recordedOn}. Every Equiva tool runs again now, over MCP{s.tools ? ` (${s.tools} tools connected)` : ''}.</p>
                )}
                {s.mode === 'scripted' && <p className="text-[12.5px] text-slate">No model in this mode: a fixed plan calls Equiva’s tools in order.</p>}
                {blocks.map((b) => b.kind === 'tools' ? <ToolGroup key={b.key} b={b} s={s} /> : <ItemBlock key={b.key} item={b.item} s={s} />)}
                {busy && (
                  <p className="flex items-center gap-2 text-[13.5px] text-slate" aria-live="polite">
                    <Loader2 className="size-4 animate-spin" />{s.phase === 'paused' ? 'Paused' : workingLabel(s)}
                  </p>
                )}
                {s.error && <Callout tone="fail">{s.error}</Callout>}
              </div>
            </div>
          </div>
        )}
        <div ref={bottom} />
      </main>

      {/* composer */}
      <div className="sticky bottom-0 z-20 bg-gradient-to-t from-white via-white to-white/0 pt-4">
        <div className="mx-auto max-w-[860px] px-4 pb-4 sm:px-6">
          <form onSubmit={(e) => { e.preventDefault(); send() }}
            className="rounded-2xl border border-line bg-white shadow-[0_1px_0_#eef0f2,0_10px_30px_-18px_rgba(16,20,24,.3)] focus-within:border-teal-2">
            <textarea value={live ? draft : RECORDED_TASK} readOnly={!live} rows={2} maxLength={2000} aria-label="Message"
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }}
              className={`block w-full resize-none bg-transparent px-4 pt-3.5 pb-1 text-[15px] leading-relaxed outline-none ${live ? '' : 'text-ink2'}`} />
            <div className="flex items-center gap-1 px-2 pb-2">
              <ModeMenu modes={modes} mode={mode} onMode={setMode} disabled={busy} />
              <label className="inline-flex items-center gap-1 rounded-lg px-2 py-1.5 text-[13px] text-slate">
                <span className="hidden sm:inline">Speed</span>
                <select value={pace} onChange={(e) => setPace(+e.target.value)} className="bg-transparent font-semibold text-ink2 outline-none">
                  {PACES.map((p) => <option key={p.v} value={p.v}>{p.label}</option>)}
                </select>
              </label>
              <div className="ml-auto flex items-center gap-1.5">
                {busy && (
                  <button type="button" onClick={togglePause} aria-label={s.phase === 'paused' ? 'Resume' : 'Pause'}
                    className="grid size-9 place-items-center rounded-full border border-line text-ink hover:bg-surface">
                    {s.phase === 'paused' ? <Play className="size-4" /> : <Pause className="size-4" />}
                  </button>
                )}
                <button type="submit" disabled={busy || !task} aria-label="Send"
                  className="grid size-9 place-items-center rounded-full bg-teal text-white transition-colors hover:bg-teal-hover disabled:opacity-30">
                  <ArrowUp className="size-4" />
                </button>
              </div>
            </div>
          </form>
          <p className="mt-2 text-center text-[11.5px] text-slate">
            {live ? 'Live: a real model chooses the tools.' : 'Replay modes answer the demo task only.'} Synthetic data · supplier e-mail simulated · nothing is ever ordered.
          </p>
        </div>
      </div>
    </div>
  )
}
