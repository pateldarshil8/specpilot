import { useEffect, useState } from 'react'
import NewRun from './components/NewRun'
import RunList from './components/RunList'
import RunView from './components/RunView'
import { api, type Health } from './lib/api'

function useHash(): string {
  const [hash, setHash] = useState(window.location.hash)
  useEffect(() => {
    const onChange = () => setHash(window.location.hash)
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return hash
}

export default function App() {
  const hash = useHash()
  const [health, setHealth] = useState<Health | null>(null)
  const [offline, setOffline] = useState(false)

  useEffect(() => {
    api
      .health()
      .then(setHealth)
      .catch(() => setOffline(true))
  }, [])

  const runId = /^#\/runs\/([\w-]+)$/.exec(hash)?.[1] ?? null

  return (
    <div className="mx-auto grid min-h-screen max-w-7xl gap-x-8 px-4 py-4 lg:grid-cols-[17rem_1fr]">
      <aside className="mb-6 lg:mb-0 lg:border-r lg:border-rule lg:pr-4">
        <a href="#/" className="mb-4 block text-xl font-semibold tracking-tight">
          SpecPilot
        </a>
        <a href="#/" className="btn mb-4 w-full">
          New audit
        </a>
        <h2 className="mb-2 px-1 text-sm font-semibold text-muted">Previous runs</h2>
        <RunList activeId={runId} />
        {health && (
          <p className="mt-6 px-1 text-xs text-muted">
            {health.llm_provider} · {health.model} · v{health.version}
          </p>
        )}
      </aside>
      <main className="min-w-0 pb-16">
        {offline && (
          <p role="alert" className="mb-4 border-l-4 border-fail bg-white px-3 py-2 text-sm">
            Cannot reach the SpecPilot API. Start it with <code className="font-mono">specpilot serve</code>.
          </p>
        )}
        {runId ? <RunView key={runId} runId={runId} /> : <NewRun health={health} onStarted={(id) => (window.location.hash = `#/runs/${id}`)} />}
      </main>
    </div>
  )
}
