import { useEffect, useState } from 'react'
import { api, type RunMeta, type RunStatus } from '../lib/api'
import { hostOf } from '../lib/format'

const DOT: Record<RunStatus, string> = {
  queued: 'bg-muted',
  running: 'bg-live',
  completed: 'bg-pass',
  failed: 'bg-fail',
  cancelled: 'bg-unv',
}

export default function RunList({ activeId }: { activeId: string | null }) {
  const [runs, setRuns] = useState<RunMeta[] | null>(null)

  useEffect(() => {
    let alive = true
    const load = () =>
      api
        .runs()
        .then((r) => alive && setRuns(r))
        .catch(() => undefined)
    load()
    const timer = setInterval(load, 4000)
    return () => {
      alive = false
      clearInterval(timer)
    }
  }, [])

  if (runs === null) return <p className="px-1 text-sm text-muted">Loading runs…</p>
  if (!runs.length) return <p className="px-1 text-sm text-muted">No runs yet. Start your first audit.</p>
  return (
    <ul className="space-y-0.5">
      {runs.map((r) => (
        <li key={r.id}>
          <a
            href={`#/runs/${r.id}`}
            aria-current={r.id === activeId ? 'page' : undefined}
            className={`block border-l-4 px-3 py-2 text-sm hover:bg-white ${
              r.id === activeId ? 'border-ink bg-white' : 'border-transparent'
            }`}
          >
            <span className="flex items-center gap-2">
              <span className={`inline-block h-2 w-2 rounded-full ${DOT[r.status]}`} aria-hidden />
              <span className="truncate font-medium">{r.spec_title || hostOf(r.target_url)}</span>
            </span>
            <span className="block truncate text-xs text-muted">
              {r.status} · {hostOf(r.target_url)} · {new Date(r.created_at).toLocaleString()}
            </span>
          </a>
        </li>
      ))}
    </ul>
  )
}
