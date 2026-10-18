import { useState } from 'react'
import type { RunEvent } from '../lib/api'
import { evidenceUrl } from '../lib/format'
import Lightbox from './Lightbox'

const NOTES: Record<string, string> = {
  queued: 'Waiting for a free slot',
  parsing: 'Reading the PRD',
  planning: 'Planning test scenarios',
  cancel_requested: 'Cancel requested; finishing the current step',
}

/** Newest first. Steps show what the agent did and what the page looked like afterwards. */
export default function Activity({ runId, events }: { runId: string; events: RunEvent[] }) {
  const [open, setOpen] = useState<string | null>(null)
  const shown = events.filter((e) => e.type !== 'status' && e.type !== 'finished').slice(-80).reverse()
  if (!shown.length) return <p className="text-muted">Nothing has happened yet.</p>

  return (
    <>
      <ul className="divide-y divide-rule">
        {shown.map((e) => (
          <li key={e.id} className="flex gap-3 py-2 text-sm">
            <div className="min-w-0 flex-1">{describe(e)}</div>
            {e.type === 'step' && e.screenshot && (
              <button type="button" onClick={() => setOpen(e.screenshot ?? null)} className="shrink-0 border border-rule">
                <img
                  src={evidenceUrl(runId, e.screenshot)}
                  alt="Page after this step"
                  loading="lazy"
                  className="h-14 w-auto"
                />
              </button>
            )}
          </li>
        ))}
      </ul>
      {open && <Lightbox src={evidenceUrl(runId, open)} caption={open} onClose={() => setOpen(null)} />}
    </>
  )
}

function describe(e: RunEvent) {
  switch (e.type) {
    case 'criterion_started':
      return (
        <p className="font-medium">
          Testing {e.criterion_id} <span className="font-normal text-muted">({e.index} of {e.total})</span>
        </p>
      )
    case 'criterion_finished':
      return (
        <p>
          {e.criterion_id}: <strong>{e.verdict}</strong>
          {e.defect_title ? ` — ${e.defect_title}` : e.unverified_reason ? ` — ${e.unverified_reason}` : ''}
        </p>
      )
    case 'confirming':
      return <p className="text-muted">Re-running {e.criterion_id} in a fresh browser to confirm the failure</p>
    case 'step':
      return (
        <>
          <p>
            <span className="font-mono text-xs">{e.action}</span> {e.target}
            {e.ok === false && <span className="text-fail"> (did not work: {e.message})</span>}
          </p>
          {e.thought && <p className="text-muted">{e.thought}</p>}
        </>
      )
    case 'started':
      return <p className="font-medium">Started: {e.total} criteria to test</p>
    case 'error':
      return <p className="text-fail">{e.message}</p>
    case 'end':
      return <p className="font-medium">Run {e.status}</p>
    default:
      return <p className="text-muted">{NOTES[e.type] ?? e.type}</p>
  }
}
