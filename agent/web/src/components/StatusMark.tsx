import type { Verdict } from '../lib/api'

export type Shown = Verdict | 'waiting' | 'testing'

const LABEL: Record<Shown, string> = {
  passed: 'Passed',
  failed: 'Failed',
  unverified: 'Unverified',
  waiting: 'Waiting',
  testing: 'Testing',
}
const STYLE: Record<Shown, string> = {
  passed: 'bg-pass text-white',
  failed: 'bg-fail text-white',
  unverified: 'bg-unv text-white',
  waiting: 'border border-rule bg-panel text-muted',
  testing: 'bg-live text-white',
}

export function StatusMark({ status }: { status: Shown }) {
  return <span className={`chip ${STYLE[status]}`}>{LABEL[status]}</span>
}
