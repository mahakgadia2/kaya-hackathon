import { useEffect, useMemo, useRef, useState } from 'react'
import { Loader2, Search } from 'lucide-react'
import { getJSON, type Obj, type RefInfo, type ToolInfo, type ToolResponse } from '@/lib/api'
import { ArgsTable, Callout, ResponseView, Section } from './ResponseView'
import { Tag } from '@/components/site'

interface CallResult { tool: string; raw_args: Obj; args: Obj; response: ToolResponse; ms: number; is_error: boolean }

export function Playground() {
  const [tools, setTools] = useState<ToolInfo[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [q, setQ] = useState('')
  const [cur, setCur] = useState<ToolInfo | null>(null)
  const [refs, setRefs] = useState<RefInfo[]>([])
  const [args, setArgs] = useState('{}')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [out, setOut] = useState<CallResult | null>(null)
  const ta = useRef<HTMLTextAreaElement>(null)

  useEffect(() => { getJSON<ToolInfo[]>('/api/console/tools').then(setTools).catch((e) => setErr(e.message)) }, [])
  const loadRefs = () => getJSON<RefInfo[]>('/api/console/refs').then(setRefs).catch(() => {})
  useEffect(() => { loadRefs() }, [])

  const list = useMemo(() => {
    const t = q.trim().toLowerCase()
    return (tools ?? []).filter((x) => !t || x.name.includes(t) || x.description.toLowerCase().includes(t))
  }, [tools, q])

  async function example(tool: ToolInfo) {
    try {
      const ex = await getJSON<{ args: Obj; source: string }>(`/api/console/examples/${encodeURIComponent(tool.name)}`)
      setArgs(JSON.stringify(ex.args, null, 2))
      setNote(ex.source === 'schema' ? 'Input skeleton from the tool’s schema: fill in the values.' : 'Example input for the demo case.')
    } catch (e) { setArgs('{}'); setNote((e as Error).message) }
  }
  function pick(tool: ToolInfo) { setCur(tool); setOut(null); example(tool) }

  async function call() {
    if (!cur) return
    let parsed: Obj
    try { parsed = JSON.parse(args || '{}') } catch (e) { setNote('The input is not valid JSON: ' + (e as Error).message); return }
    setBusy(true); setNote('Calling over MCP…')
    try {
      const r = await getJSON<CallResult>('/api/console/call', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ tool: cur.name, args: parsed }) })
      setOut(r)
      setNote(`Done in ${Math.round(r.ms)} ms. The result is saved as $ref:${r.tool}_result for later calls.`)
      loadRefs()
    } catch (e) { setNote('Call failed: ' + (e as Error).message) } finally { setBusy(false) }
  }

  function insertRef(name: string) {
    const el = ta.current
    if (!el) return
    el.setRangeText(`"$ref:${name}"`, el.selectionStart, el.selectionEnd, 'end')
    setArgs(el.value)
    el.focus()
  }

  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(250px,320px)_minmax(0,1fr)]">
      <aside className="lg:sticky lg:top-[72px]">
        <label className="relative block">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-slate" aria-hidden />
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter tools" aria-label="Filter tools"
            className="w-full rounded-lg border border-line bg-white py-2 pr-3 pl-8 text-[14px] outline-none focus:border-[#b9c0c8]" />
        </label>
        <p className="mt-2 mb-2 text-[12.5px] text-slate">
          {err ? `Could not list tools: ${err}` : tools ? `${tools.length} tools, listed by the MCP server.` : 'Starting the Equiva MCP server…'}
        </p>
        <ul className="divide-y divide-line2 overflow-hidden rounded-xl border border-line lg:max-h-[calc(100dvh-170px)] lg:overflow-y-auto">
          {list.map((t) => (
            <li key={t.name}>
              <button onClick={() => pick(t)} aria-current={cur?.name === t.name}
                className={`block w-full px-3.5 py-2.5 text-left transition-colors ${cur?.name === t.name ? 'bg-mark-bg shadow-[inset_3px_0_0_var(--color-mark)]' : 'bg-white hover:bg-surface'}`}>
                <span className="block font-mono text-[12.5px] font-semibold">{t.name}</span>
                <span className="block truncate text-[12.5px] text-slate">{t.description.split('\n')[0]}</span>
              </button>
            </li>
          ))}
          {tools && !list.length && <li className="px-3.5 py-3 text-[13px] text-slate">No tool matches.</li>}
        </ul>
      </aside>

      <section className="min-w-0">
        {!cur ? (
          <div className="max-w-[60ch] pt-1">
            <h2 className="text-[1.6rem] leading-tight font-extrabold tracking-[-0.02em]">Call any tool yourself.</h2>
            <p className="mt-2 leading-relaxed text-ink2">Choose a tool on the left. Its input is prefilled for the demo case, and you can edit it. Write <span className="font-mono text-[13px]">"$ref:name"</span> to pass one of the case objects, such as a pump configuration or the system model.</p>
            <p className="mt-4 text-[13px] text-slate">The server runs without a model key and with its own empty database, so nothing here calls a live model or changes the review dashboard’s demo case. Tools that need a procurement case return an error here.</p>
          </div>
        ) : (
          <>
            <header className="mb-4">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="font-mono text-[1.25rem] font-bold break-all">{cur.name}</h2>
                {cur.uses_case_db && <Tag tone="warn">needs a procurement case</Tag>}
              </div>
              <p className="mt-2 max-w-[90ch] text-[14px] leading-relaxed whitespace-pre-wrap text-ink2">{cur.description}</p>
            </header>
            <label htmlFor="args" className="mb-1.5 block text-[13px] font-semibold">Input (JSON)</label>
            <textarea id="args" ref={ta} value={args} onChange={(e) => setArgs(e.target.value)} spellCheck={false} rows={Math.min(18, Math.max(5, args.split(String.fromCharCode(10)).length + 1))}
              className="block w-full resize-y rounded-lg border border-line bg-surface/60 p-3 font-mono text-[12.5px] leading-relaxed outline-none focus:border-[#b9c0c8] focus:bg-white" />
            {refs.length > 0 && (
              <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                <span className="mr-1 text-[12.5px] text-slate">Insert a case object:</span>
                {refs.map((r) => (
                  <button key={r.name} title={r.about} onClick={() => insertRef(r.name)}
                    className="rounded-md border border-line bg-white px-2 py-0.5 font-mono text-[12px] hover:border-[#b9c0c8] hover:bg-surface">{r.name}</button>
                ))}
              </div>
            )}
            <div className="mt-4 flex flex-wrap items-center gap-2">
              <button onClick={call} disabled={busy} className="inline-flex items-center gap-1.5 rounded-lg bg-ink px-4 py-2 text-[14px] font-semibold text-white hover:bg-[#262d35] disabled:opacity-50">
                {busy && <Loader2 className="size-4 animate-spin" />}Call over MCP
              </button>
              <button onClick={() => example(cur)} className="rounded-lg border border-line px-3 py-2 text-[14px] font-semibold hover:bg-surface">Reset input</button>
              <span className="text-[13px] text-slate" aria-live="polite">{note}</span>
            </div>
            {out && (
              <div className="mt-8">
                <Section title="What Equiva received"><ArgsTable raw={out.raw_args} resolved={out.args} rawLabel="As you wrote it" /></Section>
                <Section title="What Equiva returned">
                  {out.is_error && <Callout tone="fail">The MCP call itself reported an error.</Callout>}
                  <ResponseView r={out.response} ms={out.ms} />
                </Section>
              </div>
            )}
          </>
        )}
      </section>
    </div>
  )
}
