import type { CriterionInfo, CriterionVerdict } from '../lib/api'

interface Props {
  criteria: CriterionInfo[]
  verdicts: Map<string, CriterionVerdict>
  activeId: string | null
  onSelect: (id: string) => void
}

const COLOR = { passed: 'bg-pass', failed: 'bg-fail', unverified: 'bg-unv' } as const

/** One cell per criterion; it fills in as each one is decided. */
export default function Tape({ criteria, verdicts, activeId, onSelect }: Props) {
  if (!criteria.length) return <div className="tape-cell tape-waiting w-full" aria-hidden />
  return (
    <ol className="flex gap-[3px]" aria-label="Verdict for each criterion">
      {criteria.map((c) => {
        const verdict = verdicts.get(c.id)
        const state = verdict ? COLOR[verdict.verdict] : c.id === activeId ? 'tape-live' : 'tape-waiting'
        const name = verdict ? verdict.verdict : c.id === activeId ? 'testing' : 'waiting'
        return (
          <li key={c.id} className="flex min-w-0 flex-1">
            <button
              type="button"
              className={`tape-cell ${state}`}
              title={`${c.id}: ${c.statement} (${name})`}
              aria-label={`${c.id}, ${name}`}
              onClick={() => onSelect(c.id)}
            />
          </li>
        )
      })}
    </ol>
  )
}
