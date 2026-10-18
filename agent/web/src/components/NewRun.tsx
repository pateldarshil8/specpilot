import { useState, type FormEvent } from 'react'
import { api, ApiError, type Health } from '../lib/api'

export default function NewRun({ health, onStarted }: { health: Health | null; onStarted: (id: string) => void }) {
  const [url, setUrl] = useState('')
  const [prd, setPrd] = useState('')
  const [replay, setReplay] = useState(true)
  const [limit, setLimit] = useState('')
  const [maxCost, setMaxCost] = useState('')
  const [only, setOnly] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function loadFile(file: File | undefined) {
    if (file) setPrd(await file.text())
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const run = await api.start({
        url: url.trim(),
        prd,
        replay,
        limit: limit ? Number(limit) : undefined,
        max_cost_usd: maxCost ? Number(maxCost) : undefined,
        only: only
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean),
      })
      onStarted(run.id)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not reach the SpecPilot API.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="max-w-3xl space-y-5">
      <header>
        <h1 className="text-2xl font-semibold">Audit an application</h1>
        <p className="mt-1 text-muted">
          SpecPilot reads the requirements, tests the running app in a real browser, and reports each
          requirement as passed, failed or unverified. Use test data only.
        </p>
      </header>

      {health && !health.ready && (
        <p role="alert" className="border-l-4 border-unv bg-white px-3 py-2 text-sm">
          No Anthropic API key is set. Add <code className="font-mono">ANTHROPIC_API_KEY</code> to{' '}
          <code className="font-mono">agent/.env</code> and restart <code className="font-mono">specpilot serve</code>;
          runs will fail until then.
        </p>
      )}

      <label className="block">
        <span className="mb-1 block font-medium">Application URL</span>
        <input
          className="field font-mono"
          type="url"
          required
          placeholder="http://localhost:3000"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
        />
        <span className="mt-1 block text-sm text-muted">
          SpecPilot only navigates within this site.
        </span>
      </label>

      <div>
        <div className="mb-1 flex items-end justify-between gap-3">
          <label htmlFor="prd" className="font-medium">
            Product requirements (PRD)
          </label>
          <label className="btn-quiet">
            Load from file
            <input
              type="file"
              accept=".md,.txt,.json,text/*"
              className="sr-only"
              onChange={(e) => loadFile(e.target.files?.[0])}
            />
          </label>
        </div>
        <textarea
          id="prd"
          className="field h-72 font-mono text-xs"
          required
          placeholder="Paste the PRD here, in Markdown, user stories or plain text."
          value={prd}
          onChange={(e) => setPrd(e.target.value)}
        />
      </div>

      <details className="border-t border-rule pt-3">
        <summary className="cursor-pointer font-medium">Run options</summary>
        <div className="mt-3 grid gap-4 sm:grid-cols-3">
          <label className="block text-sm">
            <span className="mb-1 block">Only these criteria</span>
            <input className="field font-mono" placeholder="R1, R3.C2" value={only} onChange={(e) => setOnly(e.target.value)} />
          </label>
          <label className="block text-sm">
            <span className="mb-1 block">Test at most</span>
            <input className="field" type="number" min={1} placeholder="all criteria" value={limit} onChange={(e) => setLimit(e.target.value)} />
          </label>
          <label className="block text-sm">
            <span className="mb-1 block">Stop at this cost (USD)</span>
            <input className="field" type="number" min={0.01} step="any" placeholder="no limit" value={maxCost} onChange={(e) => setMaxCost(e.target.value)} />
          </label>
        </div>
        <label className="mt-4 flex items-center gap-2 text-sm">
          <input type="checkbox" checked={replay} onChange={(e) => setReplay(e.target.checked)} />
          Re-run each failure in a fresh browser to confirm it
        </label>
      </details>

      {error && (
        <p role="alert" className="border-l-4 border-fail bg-white px-3 py-2 text-sm">
          {error}
        </p>
      )}
      <button className="btn" disabled={busy || !url.trim() || !prd.trim()}>
        {busy ? 'Starting…' : 'Start audit'}
      </button>
    </form>
  )
}
