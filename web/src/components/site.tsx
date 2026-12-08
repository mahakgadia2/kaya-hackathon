import { Link, NavLink } from 'react-router-dom'
import { ArrowUpRight } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Tone } from '@/lib/format'

export function Wordmark({ className = '' }: { className?: string }) {
  return (
    <span className={`text-[1.35rem] font-extrabold tracking-[-0.04em] ${className || 'text-ink'}`}>
      equiva<span className="text-mark [-webkit-text-stroke:0.5px_#b8950f]">.</span>
    </span>
  )
}

export function SiteNav({ active }: { active?: 'home' | 'console' }) {
  const link = 'rounded-md px-2.5 py-1.5 text-sm font-medium text-ink2 transition-colors hover:bg-surface hover:text-ink'
  return (
    <header className="sticky top-0 z-30 border-b border-line bg-white/90 backdrop-blur supports-[backdrop-filter]:bg-white/80">
      <div className="mx-auto flex h-14 max-w-[1240px] items-center gap-2 px-5 sm:px-8">
        <Link to="/" className="mr-4 rounded" aria-label="Equiva home"><Wordmark /></Link>
        <nav className="hidden items-center gap-0.5 md:flex" aria-label="Sections">
          {active === 'home' ? (
            <>
              <a className={link} href="#problem">The problem</a>
              <a className={link} href="#how">How it works</a>
              <a className={link} href="#mcp">MCP</a>
              <a className={link} href="#limits">Limits</a>
            </>
          ) : (
            <NavLink className={link} to="/">Overview</NavLink>
          )}
          <NavLink className={link} to="/switchgear">Switchgear case</NavLink>
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <a href="/app/review" className="hidden items-center gap-1 rounded-md border border-line px-3 py-1.5 text-sm font-semibold text-ink transition-colors hover:border-[#c9ced4] hover:bg-surface sm:inline-flex">
            Review dashboard <ArrowUpRight className="size-3.5" aria-hidden />
          </a>
          {active !== 'console' && (
            <Link to="/chat" className="inline-flex items-center rounded-md bg-teal px-3 py-1.5 text-sm font-semibold text-white transition-colors hover:bg-teal-hover">
              Talk to the agent
            </Link>
          )}
        </div>
      </div>
    </header>
  )
}

export function SiteFooter() {
  return (
    <footer className="relative overflow-hidden bg-teal-ink text-white/80">
      <div className="mx-auto grid max-w-[1240px] gap-8 px-5 py-12 text-sm sm:px-8 md:grid-cols-[1.4fr_1fr_1fr]">
        <div>
          <Wordmark className="text-white" />
          <p className="mt-2 max-w-[44ch]">Proof before procurement. An entry to the Kaya AI Grand Challenge 2026, Track 03.</p>
          <p className="mt-3 max-w-[52ch] text-[13px] text-white/60">
            All pumps, suppliers, prices and documents in this demo are synthetic. Supplier e-mail is simulated, the role
            switcher in the dashboard is not authentication, and no real order is ever placed.
          </p>
        </div>
        <div>
          <h3 className="mb-2 font-semibold text-mist">Try it</h3>
          <ul className="space-y-1.5">
            <li><Link className="hover:text-white hover:underline" to="/chat">Agent demo (chat)</Link></li>
            <li><Link className="hover:text-white hover:underline" to="/tools">Call a tool yourself</Link></li>
            <li><a className="hover:text-white hover:underline" href="/app/review">Review dashboard</a></li>
            <li><a className="hover:text-white hover:underline" href="/docs">REST API reference</a></li>
          </ul>
        </div>
        <div>
          <h3 className="mb-2 font-semibold text-mist">The demo case</h3>
          <ul className="space-y-1.5">
            <li>CHWP-001, chilled-water pump</li>
            <li>Data Centre Alpha (synthetic)</li>
            <li>Target: in service by day 21</li>
          </ul>
        </div>
      </div>
    </footer>
  )
}

const TONE: Record<Tone, string> = {
  pass: 'text-pass before:bg-pass',
  fail: 'text-fail before:bg-fail',
  unk: 'text-unk before:bg-unk',
  info: 'text-info before:bg-info',
  neutral: 'text-ink2 before:bg-[#9aa3ad]',
}

/** Status shown as a dot plus a word: colour is never the only signal. */
export function Status({ tone, children, className = '' }: { tone: Tone; children: ReactNode; className?: string }) {
  return (
    <span className={`inline-flex items-center gap-1.5 text-[13px] font-semibold whitespace-nowrap before:size-2 before:shrink-0 before:rounded-full before:content-[''] ${TONE[tone]} ${className}`}>
      {children}
    </span>
  )
}

export function Tag({ children, tone = 'neutral' }: { children: ReactNode; tone?: 'neutral' | 'warn' | 'info' }) {
  const t = { neutral: 'border-line bg-white text-ink2', warn: 'border-[#ecd48a] bg-[#fffaea] text-[#7a5200]', info: 'border-[#c9d6f2] bg-info-bg text-info' }[tone]
  return <span className={`inline-flex items-center rounded border px-1.5 py-px text-[12px] font-medium whitespace-nowrap ${t}`}>{children}</span>
}
