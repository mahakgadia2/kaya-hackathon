import { useState } from 'react'

/* The demo case from CLAUDE.md / spec §15, drawn from the closed form the solver must reproduce:
   pump  H = H0 − a·Q²,  system  H = K·Q²,  operating point  Q = √(H0 / (a + K)). Synthetic pumps. */
const PUMPS = [
  { id: 'A', h0: 55, a: 0.002 },
  { id: 'B', h0: 45, a: 0.001 },
  { id: 'C', h0: 65, a: 0.003 },
] as const
const SCEN = {
  nominal: { label: 'Nominal resistance', k: 0.0035, band: [99, 101] as const },
  high: { label: 'High resistance', k: 0.0045, band: [91, 105] as const },
}
type Scen = keyof typeof SCEN

const W = 640, H = 430, M = { l: 50, r: 20, t: 34, b: 50 }
const X = [76, 116] as const, Y = [22, 52] as const
const pw = W - M.l - M.r, ph = H - M.t - M.b
const sx = (q: number) => M.l + ((q - X[0]) / (X[1] - X[0])) * pw
const sy = (h: number) => M.t + ((Y[1] - h) / (Y[1] - Y[0])) * ph
const path = (f: (q: number) => number) => {
  let d = ''
  for (let q = X[0]; q <= X[1] + 1e-9; q += 0.5) d += `${d ? 'L' : 'M'}${sx(q).toFixed(1)},${sy(f(q)).toFixed(1)}`
  return d
}
const halo = { stroke: '#fff', strokeWidth: 4, paintOrder: 'stroke', strokeLinejoin: 'round' } as const
export const opPoint = (h0: number, a: number, k: number) => Math.sqrt(h0 / (a + k))

export function PumpFigure() {
  const [scen, setScen] = useState<Scen>('high')
  const s = SCEN[scen]
  const pts = PUMPS.map((p) => {
    const q = opPoint(p.h0, p.a, s.k)
    return { ...p, q, h: s.k * q * q, ok: q >= s.band[0] && q <= s.band[1] }
  })
  const fail = pts.find((p) => !p.ok)

  return (
    <figure className="m-0">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <figcaption className="text-sm font-semibold text-ink">Where each pump actually runs</figcaption>
        <div role="radiogroup" aria-label="Operating scenario" className="inline-flex rounded-lg border border-line bg-surface p-0.5 text-[13px] font-semibold">
          {(Object.keys(SCEN) as Scen[]).map((k) => (
            <button key={k} role="radio" aria-checked={scen === k} onClick={() => setScen(k)}
              className={`rounded-md px-3 py-1 transition-colors ${scen === k ? 'bg-teal text-white shadow-[0_1px_2px_rgba(16,20,24,.12)]' : 'text-slate hover:text-ink'}`}>
              {SCEN[k].label}
            </button>
          ))}
        </div>
      </div>

      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full select-none" role="img"
        aria-label={`Pump curves A, B and C against the ${s.label.toLowerCase()} system curve. ${pts.map((p) => `${p.id}: ${p.q.toFixed(2)} m³/h${p.ok ? '' : ', outside the allowed range'}`).join('; ')}.`}>
        <defs>
          <clipPath id="plot"><rect x={M.l} y={M.t} width={pw} height={ph} /></clipPath>
        </defs>
        {/* allowed flow band */}
        <rect x={sx(s.band[0])} y={M.t} width={Math.max(2, sx(s.band[1]) - sx(s.band[0]))} height={ph} fill="#fff6cf" />
        <line x1={sx(s.band[0])} x2={sx(s.band[0])} y1={M.t} y2={M.t + ph} stroke="#e6c34a" strokeWidth="1" />
        <line x1={sx(s.band[1])} x2={sx(s.band[1])} y1={M.t} y2={M.t + ph} stroke="#e6c34a" strokeWidth="1" />
        <text x={sx((s.band[0] + s.band[1]) / 2)} y={M.t - 10} textAnchor="middle" className="fill-[#7a5200] text-[12.5px] font-semibold">
          Allowed flow {s.band[0]}–{s.band[1]} m³/h
        </text>

        {/* grid + axes */}
        {[25, 30, 35, 40, 45, 50].map((h) => (
          <g key={h}>
            <line x1={M.l} x2={M.l + pw} y1={sy(h)} y2={sy(h)} stroke="#eef0f2" />
            <text x={M.l - 8} y={sy(h) + 4} textAnchor="end" className="fill-slate text-[12px] tabular-nums">{h}</text>
          </g>
        ))}
        {[80, 90, 100, 110].map((q) => (
          <text key={q} x={sx(q)} y={M.t + ph + 18} textAnchor="middle" className="fill-slate text-[12px] tabular-nums">{q}</text>
        ))}
        <line x1={M.l} x2={M.l + pw} y1={M.t + ph} y2={M.t + ph} stroke="#c9ced4" />
        <text x={M.l + pw / 2} y={H - 6} textAnchor="middle" className="fill-slate text-[12.5px]">Flow, m³/h</text>
        <text x={14} y={M.t + ph / 2} textAnchor="middle" transform={`rotate(-90 14 ${M.t + ph / 2})`} className="fill-slate text-[12.5px]">Head, m</text>

        <g clipPath="url(#plot)">
          {/* system curve */}
          <path d={path((q) => s.k * q * q)} fill="none" stroke="#0F5C63" strokeWidth="2" strokeDasharray="6 5" />
          {/* pump curves: B is the one the story is about */}
          {PUMPS.map((p) => (
            <path key={p.id} d={path((q) => p.h0 - p.a * q * q)} fill="none"
              stroke={p.id === 'B' ? '#101418' : '#9aa3ad'} strokeWidth={p.id === 'B' ? 2.5 : 2} strokeLinecap="round" />
          ))}
        </g>

        {/* direct labels at the left end of each pump curve */}
        {PUMPS.map((p) => (
          <text key={p.id} x={sx(X[0]) + 6} y={sy(p.h0 - p.a * X[0] * X[0]) - 7}
            className={`text-[13px] font-bold ${p.id === 'B' ? 'fill-ink' : 'fill-slate'}`} {...halo}>Pump {p.id}</text>
        ))}
        <text x={sx(81) + 10} y={sy(s.k * 81 * 81) + 20} className="fill-teal text-[12px] font-semibold" {...halo}>System curve, {s.label.toLowerCase()}</text>

        {/* operating points */}
        {scen === 'nominal' ? (
          <g>
            <circle cx={sx(100)} cy={sy(35)} r="6" fill="#fff" stroke="#101418" strokeWidth="2"><title>A, B and C: 100.00 m³/h</title></circle>
            <text x={sx(100) + 12} y={sy(35) + 26} className="fill-ink text-[13px] font-semibold" {...halo}>A, B and C all deliver 100.00 m³/h.</text>
            <text x={sx(100) + 12} y={sy(35) + 44} className="fill-slate text-[12.5px]" {...halo}>On the datasheet they are interchangeable.</text>
          </g>
        ) : (
          <g>
            {pts.map((p) => {
              const lab = { A: { dx: 18, dy: 40 }, B: { dx: -16, dy: 44 }, C: { dx: 18, dy: -16 } }[p.id]
              const anchor = p.id === 'B' ? 'end' : 'start'
              return (
                <g key={p.id}>
                  <line x1={sx(p.q)} y1={sy(p.h)} x2={sx(p.q) + lab.dx * 0.7} y2={sy(p.h) + lab.dy - 12} stroke={p.ok ? '#9aa3ad' : '#bf2b1d'} strokeWidth="1" />
                  <circle cx={sx(p.q)} cy={sy(p.h)} r={p.ok ? 5 : 6.5} fill={p.ok ? '#fff' : '#bf2b1d'} stroke={p.ok ? '#3a434d' : '#fff'} strokeWidth="2">
                    <title>{`Pump ${p.id}: ${p.q.toFixed(2)} m³/h at ${p.h.toFixed(1)} m${p.ok ? '' : ' (below the allowed range)'}`}</title>
                  </circle>
                  <text x={sx(p.q) + lab.dx} y={sy(p.h) + lab.dy} textAnchor={anchor} {...halo}
                    className={`text-[13px] font-bold tabular-nums ${p.ok ? 'fill-ink2' : 'fill-fail'}`}>
                    {p.id} {p.q.toFixed(2)}{p.ok ? ' · pass' : ' · FAIL'}
                  </text>
                </g>
              )
            })}
          </g>
        )}
      </svg>
      <p className="mt-2 text-[13px] leading-relaxed text-slate">
        {scen === 'high' && fail
          ? <>When the system runs at high resistance, pump B delivers <b className="text-fail tabular-nums">{fail.q.toFixed(2)} m³/h</b>, short of the 91 m³/h minimum. A and C stay inside the range.</>
          : <>At the duty point all three pumps meet the specification exactly. Switch to high resistance to see the difference.</>}{' '}
        Synthetic demo pumps; Q = √(H₀ / (a + K)).
      </p>
    </figure>
  )
}
