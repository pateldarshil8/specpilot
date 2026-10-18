export type Verdict = 'passed' | 'failed' | 'unverified'
export type RunStatus = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'

export interface Health {
  status: string
  version: string
  llm_provider: string
  model: string
  ready: boolean
  api_key_set: boolean
}

export interface RunOptions {
  only: string[] | null
  limit: number | null
  replay: boolean
  max_cost_usd: number | null
}

export interface RunMeta {
  id: string
  target_url: string
  status: RunStatus
  created_at: string
  started_at: string | null
  finished_at: string | null
  spec_title: string
  criteria_total: number
  error: string | null
  options: RunOptions
}

export interface CriterionInfo {
  id: string
  requirement_id: string
  requirement_title: string
  statement: string
  priority: 'high' | 'medium' | 'low'
}

export interface ScenarioOutcome {
  kind: string
  goal: string
  finished_reason: string
  completed: boolean | null
  summary: string
  steps: number
  replay_of: string | null
}

export interface CriterionVerdict {
  criterion_id: string
  requirement_id: string
  statement: string
  expected: string
  priority: 'high' | 'medium' | 'low'
  source_excerpt: string
  verdict: Verdict
  observed: string
  reasoning: string
  observed_quote: string
  severity: 'critical' | 'high' | 'medium' | 'low' | null
  defect_title: string
  repro_steps: string[]
  evidence_screenshots: string[]
  console_errors: string[]
  failed_requests: string[]
  scenarios: ScenarioOutcome[]
  confirmed: boolean | null
  unverified_reason: string
  notes: string[]
}

export interface CostRow {
  stage: string
  model: string
  calls: number
  input_tokens: number
  output_tokens: number
  cache_read_tokens: number
  cache_write_tokens: number
  usd: number | null
}

export interface CostSummary {
  rows: CostRow[]
  total_usd: number | null
  total_calls: number
  total_input_tokens: number
  total_output_tokens: number
  unpriced_models: string[]
  per_criterion_usd: number | null
}

export interface Summary {
  passed: number
  failed: number
  unverified: number
  total: number
  pass_rate: number | null
  coverage: number | null
}

export interface RunDetail {
  meta: RunMeta
  criteria: CriterionInfo[]
  verdicts: CriterionVerdict[]
  summary: Summary
  cost: CostSummary
  notes: string[]
  out_of_scope: string[]
}

/** One progress event from the live stream. Only the fields relevant to its type are set. */
export interface RunEvent {
  id: number
  ts: string
  type: string
  total?: number
  criterion_id?: string
  index?: number
  statement?: string
  verdict?: Verdict
  defect_title?: string
  unverified_reason?: string
  action?: string
  target?: string
  thought?: string
  ok?: boolean
  message?: string
  url?: string
  screenshot?: string | null
  status?: RunStatus
}

export const EVENT_TYPES = [
  'queued',
  'status',
  'parsing',
  'started',
  'planning',
  'criterion_started',
  'step',
  'confirming',
  'criterion_finished',
  'finished',
  'cancel_requested',
  'error',
  'end',
]

export interface NewRunRequest {
  url: string
  prd: string
  only?: string[]
  limit?: number
  replay: boolean
  max_cost_usd?: number
}

export class ApiError extends Error {}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
  })
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`
    try {
      const body = await response.json()
      if (typeof body.detail === 'string') detail = body.detail
      else if (Array.isArray(body.detail)) detail = body.detail.map((d: { msg: string }) => d.msg).join('; ')
    } catch {
      /* keep the status line */
    }
    throw new ApiError(detail)
  }
  return (await response.json()) as T
}

export const api = {
  health: () => request<Health>('/api/health'),
  runs: () => request<RunMeta[]>('/api/runs'),
  run: (id: string) => request<RunDetail>(`/api/runs/${id}`),
  start: (body: NewRunRequest) =>
    request<RunMeta>('/api/runs', { method: 'POST', body: JSON.stringify(body) }),
  cancel: (id: string) => request<RunMeta>(`/api/runs/${id}/cancel`, { method: 'POST' }),
}
