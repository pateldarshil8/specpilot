import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, ApiError, type RunDetail } from '../lib/api'
import { duration, hostOf, pct, usd } from '../lib/format'
import { useRunStream } from '../lib/useRunStream'
import Activity from './Activity'
import CostTable from './CostTable'
import Results from './Results'
import Tape from './Tape'

type Tab = 'results' | 'activity' | 'cost'

export default function RunView({ runId }: { runId: string }) {
  const events = useRunStream(runId)
  const [detail, setDetail] = useState<RunDetail | null>(null)
  const [missing, setMissing] = useState(false)
  const [tab, setTab] = useState<Tab>('results')
  const [focusId, setFocusId] = useState<string | null>(null)
  const [now, setNow] = useState(Date.now())

  const refetch = useCallback(() => {
    api
      .run(runId)
      .then((d) => {
        setDetail(d)
        setMissing(false)
      })
      .catch((e) => e instanceof ApiError && setMissing(true))
  }, [runId])

  useEffect(() => {
    setDetail(null)
    setFocusId(null)
  }, [runId])

  // Reload the stored results whenever the run reports progress that changes them.
  const marker = events.filter((e) =>
    ['started', 'criterion_finished', 'status', 'end'].includes(e.type),
  ).length
  useEffect(refetch, [refetch, marker])

  const meta = detail?.meta
  const live = meta?.status === 'running' || meta?.status === 'queued'
  useEffect(() => {
    if (!live) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [live])

  const verdicts = useMemo(
    () => new Map((detail?.verdicts ?? []).map((v) => [v.criterion_id, v])),
    [detail],
  )
  const activeId = useMemo(() => {
    if (!live) return null
    const started = [...events].reverse().find((e) => e.type === 'criterion_started')
    return started?.criterion_id && !verdicts.has(started.criterion_id) ? started.criterion_id : null
  }, [events, live, verdicts])

  function select(id: string) {
    setTab('results')
    setFocusId(id)
    setTimeout(() => document.getElementById(`c-${id}`)?.scrollIntoView({ block: 'center' }), 0)
  }

  if (missing) return <p>This run no longer exists.</p>
  if (!detail || !meta) return <p className="text-muted">Loading…</p>

  const { summary } = detail
  const decided = summary.passed + summary.failed + summary.unverified

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="truncate text-2xl font-semibold">{meta.spec_title || 'New audit'}</h1>
          <p className="text-muted">
            <span className="font-mono text-sm">{hostOf(meta.target_url)}</span> · {meta.status}
            {meta.error ? ` · ${meta.error}` : ''}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {live && (
            <button type="button" className="btn-quiet" onClick={() => api.cancel(runId).then(refetch)}>
              Cancel run
            </button>
          )}
          {meta.status === 'completed' || meta.status === 'cancelled' ? (
            <>
              <a className="btn-quiet" href={`/api/runs/${runId}/report.html`} target="_blank" rel="noreferrer">
                Open report
              </a>
              <a className="btn-quiet" href={`/api/runs/${runId}/report.md`} download>
                Markdown
              </a>
              <a className="btn-quiet" href={`/api/runs/${runId}/report.json`} download>
                JSON
              </a>
            </>
          ) : null}
        </div>
      </header>

      <section aria-label="Progress" className="space-y-3">
        <Tape criteria={detail.criteria} verdicts={verdicts} activeId={activeId} onSelect={select} />
        <p>
          <strong className="text-pass">{summary.passed} passed</strong>,{' '}
          <strong className="text-fail">{summary.failed} failed</strong>,{' '}
          <strong className="text-unv">{summary.unverified} unverified</strong>
          <span className="text-muted">
            {' '}
            — {decided} of {detail.criteria.length || meta.criteria_total || '?'} criteria done
            {activeId ? `, testing ${activeId}` : ''}
          </span>
        </p>
        <dl className="flex flex-wrap gap-x-8 gap-y-2 border-y border-rule py-2 text-sm">
          <Stat label="Pass rate (decided criteria)" value={pct(summary.pass_rate)} />
          <Stat label="Coverage (decided of all)" value={pct(summary.coverage)} />
          <Stat label="Estimated cost" value={usd(detail.cost.total_usd)} />
          <Stat
            label="Time"
            value={duration(meta.started_at ?? meta.created_at, meta.finished_at, now) || '–'}
          />
        </dl>
        {detail.notes.map((n) => (
          <p key={n} className="border-l-4 border-unv bg-white px-3 py-2 text-sm">
            {n}
          </p>
        ))}
      </section>

      <div>
        <div role="tablist" className="mb-4 flex gap-1 border-b border-rule">
          {(['results', 'activity', 'cost'] as const).map((t) => (
            <button
              key={t}
              role="tab"
              type="button"
              aria-selected={tab === t}
              onClick={() => setTab(t)}
              className={`-mb-px border-b-2 px-3 py-2 text-sm ${
                tab === t ? 'border-ink font-semibold' : 'border-transparent text-muted hover:text-ink'
              }`}
            >
              {t === 'results' ? 'Results' : t === 'activity' ? 'Live activity' : 'Cost'}
            </button>
          ))}
        </div>
        {tab === 'results' && (
          <Results runId={runId} criteria={detail.criteria} verdicts={verdicts} activeId={activeId} focusId={focusId} />
        )}
        {tab === 'activity' && <Activity runId={runId} events={events} />}
        {tab === 'cost' && <CostTable cost={detail.cost} />}
      </div>

      {detail.out_of_scope.length > 0 && tab === 'results' && (
        <section>
          <h2 className="mb-1 font-semibold">Out of scope in the PRD (not tested)</h2>
          <ul className="list-disc pl-5 text-sm text-muted">
            {detail.out_of_scope.map((o) => (
              <li key={o}>{o}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-muted">{label}</dt>
      <dd className="text-lg font-semibold">{value}</dd>
    </div>
  )
}
