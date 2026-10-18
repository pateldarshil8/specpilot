import { useState } from 'react'
import { evidenceUrl } from '../lib/format'
import Lightbox from './Lightbox'

/** Screenshot thumbnails that open full size. */
export default function Evidence({ runId, paths }: { runId: string; paths: string[] }) {
  const [open, setOpen] = useState<string | null>(null)
  if (!paths.length) return null
  return (
    <>
      <ul className="flex flex-wrap gap-2">
        {paths.map((p) => (
          <li key={p}>
            <button type="button" onClick={() => setOpen(p)} className="block border border-rule bg-white">
              <img src={evidenceUrl(runId, p)} alt={`Screenshot ${p}`} loading="lazy" className="h-20 w-auto" />
            </button>
          </li>
        ))}
      </ul>
      {open && <Lightbox src={evidenceUrl(runId, open)} caption={open} onClose={() => setOpen(null)} />}
    </>
  )
}
