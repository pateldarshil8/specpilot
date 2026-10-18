export function pct(value: number | null | undefined): string {
  return value == null ? 'n/a' : `${Math.round(value * 100)}%`
}

export function usd(value: number | null | undefined): string {
  if (value == null) return 'n/a'
  return value < 1 ? `$${value.toFixed(4)}` : `$${value.toFixed(2)}`
}

export function duration(startIso?: string | null, endIso?: string | null, now = Date.now()): string {
  if (!startIso) return ''
  const start = Date.parse(startIso)
  const end = endIso ? Date.parse(endIso) : now
  const seconds = Math.max(0, Math.round((end - start) / 1000))
  if (seconds < 60) return `${seconds}s`
  const minutes = Math.floor(seconds / 60)
  return minutes < 60 ? `${minutes}m ${seconds % 60}s` : `${Math.floor(minutes / 60)}h ${minutes % 60}m`
}

export function hostOf(url: string): string {
  try {
    return new URL(url).host
  } catch {
    return url
  }
}

/** URL of a file inside a run directory, with every path segment encoded. */
export function evidenceUrl(runId: string, relative: string): string {
  const path = relative.split('/').map(encodeURIComponent).join('/')
  return `/api/runs/${runId}/files/${path}`
}
