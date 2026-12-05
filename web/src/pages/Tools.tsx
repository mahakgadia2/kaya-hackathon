import { SiteNav } from '@/components/site'
import { Playground } from '@/components/console/Playground'

/** Not linked from the chat: a direct tool playground for anyone who wants to call Equiva's MCP tools by hand. */
export default function Tools() {
  return (
    <div className="min-h-dvh bg-white text-ink">
      <SiteNav active="console" />
      <main className="mx-auto max-w-[1400px] px-5 pt-8 pb-16 sm:px-8">
        <h1 className="mb-6 text-[2rem] font-extrabold tracking-[-0.03em]">Call an Equiva tool over MCP</h1>
        <Playground />
      </main>
    </div>
  )
}
