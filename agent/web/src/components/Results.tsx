import { useMemo, useState } from 'react'
import type { CriterionInfo, CriterionVerdict, Verdict } from '../lib/api'
import Evidence from './Evidence'
import { StatusMark, type Shown } from './StatusMark'

interface Props {
  runId: string
  criteria: CriterionInfo[]
  verdicts: Map<string, CriterionVerdict>
  activeId: string | null
  focusId: string | null
}

type Filter = 'all' | Verdict

export default function Results({ runId, criteria, verdicts, activeId, focusId }: Props) {
  const [filter, setFilter] = useState<Filter>('all')
  const counts = useMemo(() => {
    const c = { all: criteria.length, passed: 0, failed: 0, unverified: 0 }
    verdicts.forEach((v) => (c[v.verdict] += 1))
    return c
  }, [criteria, verdicts])

  const groups = useMemo(() => {
    const map = new Map<string, { title: string; items: CriterionInfo[] }>()
    for (const c of criteria) {
      if (filter !== 'all' && verdicts.get(c.id)?.verdict !== filter) continue
      const group = map.get(c.requirement_id) ?? { title: c.requirement_title, items: [] }
      group.items.push(c)
      map.set(c.requirement_id, group)
    }
    return [...map.entries()]
  }, [criteria, verdicts, filter])

  if (!criteria.length) {
    return <p className="text-muted">The criteria appear here once the PRD has been read.</p>
  }

  return (
    <div>
      <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label="Filter by result">
        {(['all', 'failed', 'unverified', 'passed'] as const).map((f) => (
          <button
            key={f}
            type="button"
            aria-pressed={filter === f}
            onClick={() => setFilter(f)}
            className={`btn-quiet ${filter === f ? '!border-ink font-medium' : ''}`}
          >
            {f === 'all' ? 'All' : f[0].toUpperCase() + f.slice(1)} ({counts[f]})
          </button>
        ))}
      </div>
      {!groups.length && <p className="text-muted">Nothing matches this filter yet.</p>}
      {groups.map(([id, group]) => (
        <section key={id} className="mb-6">
          <h3 className="mb-2 border-b border-rule pb-1 text-base font-semibold">
            {id} <span className="font-normal text-muted">{group.title}</span>
          </h3>
          <ul className="divide-y divide-rule">
            {group.items.map((c) => (
              <CriterionRow
                key={c.id}
                runId={runId}
                criterion={c}
                verdict={verdicts.get(c.id)}
                testing={c.id === activeId}
                focused={c.id === focusId}
              />
            ))}
          </ul>
        </section>
      ))}
    </div>
  )
}

function CriterionRow({
  runId,
  criterion,
  verdict,
  testing,
  focused,
}: {
  runId: string
  criterion: CriterionInfo
  verdict?: CriterionVerdict
  testing: boolean
  focused: boolean
}) {
  const shown: Shown = verdict ? verdict.verdict : testing ? 'testing' : 'waiting'
  const summary = verdict?.defect_title || verdict?.unverified_reason || ''
  return (
    <li id={`c-${criterion.id}`} className={focused ? 'bg-white' : ''}>
      <details open={verdict?.verdict === 'failed' || focused} className="group py-2">
        <summary className="flex cursor-pointer list-none flex-wrap items-baseline gap-x-3 gap-y-1">
          <StatusMark status={shown} />
          <span className="font-mono text-xs text-muted">{criterion.id}</span>
          <span className="min-w-0 flex-1">{criterion.statement}</span>
          <span className="text-xs text-muted">{criterion.priority} priority</span>
        </summary>
        {verdict && (
          <div className="mt-3 space-y-3 pl-1 text-sm sm:pl-8">
            {summary && <p className="font-medium">{summary}</p>}
            {verdict.verdict === 'failed' && (
              <p className="text-muted">
                {verdict.severity ? `Severity: ${verdict.severity}. ` : ''}
                {verdict.confirmed === true && 'Reproduced on a fresh re-run.'}
                {verdict.confirmed === false && 'Did not reproduce on a re-run.'}
                {verdict.confirmed === null && 'Not re-run.'}
              </p>
            )}
            <dl className="grid gap-x-4 gap-y-2 sm:grid-cols-[7rem_1fr]">
              <dt className="text-muted">Expected</dt>
              <dd>{verdict.expected}</dd>
              {verdict.observed && (
                <>
                  <dt className="text-muted">Observed</dt>
                  <dd>{verdict.observed}</dd>
                </>
              )}
              {verdict.observed_quote && (
                <>
                  <dt className="text-muted">Evidence</dt>
                  <dd className="font-mono text-xs">“{verdict.observed_quote}”</dd>
                </>
              )}
              {verdict.source_excerpt && (
                <>
                  <dt className="text-muted">PRD says</dt>
                  <dd className="italic">“{verdict.source_excerpt}”</dd>
                </>
              )}
            </dl>
            {verdict.repro_steps.length > 0 && (
              <div>
                <h4 className="mb-1 font-medium">Steps to reproduce</h4>
                <ol className="list-decimal space-y-0.5 pl-5">
                  {verdict.repro_steps.map((s, i) => (
                    <li key={i}>{s}</li>
                  ))}
                </ol>
              </div>
            )}
            <Evidence runId={runId} paths={verdict.evidence_screenshots} />
            {verdict.console_errors.length > 0 && (
              <Lines title="Console errors" lines={verdict.console_errors} />
            )}
            {verdict.failed_requests.length > 0 && (
              <Lines title="Failed requests" lines={verdict.failed_requests} />
            )}
            {verdict.notes.length > 0 && <Lines title="Notes" lines={verdict.notes} />}
          </div>
        )}
      </details>
    </li>
  )
}

function Lines({ title, lines }: { title: string; lines: string[] }) {
  return (
    <div>
      <h4 className="mb-1 font-medium">{title}</h4>
      <ul className="space-y-0.5 font-mono text-xs text-muted">
        {lines.slice(0, 6).map((l, i) => (
          <li key={i}>{l}</li>
        ))}
      </ul>
    </div>
  )
}
