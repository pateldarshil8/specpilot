import type { CostSummary } from '../lib/api'
import { usd } from '../lib/format'

export default function CostTable({ cost }: { cost: CostSummary }) {
  if (!cost.rows.length) return <p className="text-muted">The cost breakdown appears when the run has finished.</p>
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[34rem] text-left text-sm">
        <thead>
          <tr className="border-b border-ink">
            <th className="py-1 pr-3 font-medium">Stage</th>
            <th className="py-1 pr-3 font-medium">Model</th>
            <th className="py-1 pr-3 text-right font-medium">Calls</th>
            <th className="py-1 pr-3 text-right font-medium">Input</th>
            <th className="py-1 pr-3 text-right font-medium">Output</th>
            <th className="py-1 pr-3 text-right font-medium">Cached</th>
            <th className="py-1 text-right font-medium">Cost</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-rule">
          {cost.rows.map((r) => (
            <tr key={`${r.stage}-${r.model}`}>
              <td className="py-1 pr-3">{r.stage}</td>
              <td className="py-1 pr-3 font-mono text-xs">{r.model}</td>
              <td className="py-1 pr-3 text-right">{r.calls}</td>
              <td className="py-1 pr-3 text-right">{r.input_tokens.toLocaleString()}</td>
              <td className="py-1 pr-3 text-right">{r.output_tokens.toLocaleString()}</td>
              <td className="py-1 pr-3 text-right">{r.cache_read_tokens.toLocaleString()}</td>
              <td className="py-1 text-right">{usd(r.usd)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr className="border-t border-ink font-medium">
            <td className="py-1 pr-3" colSpan={2}>
              Total
            </td>
            <td className="py-1 pr-3 text-right">{cost.total_calls}</td>
            <td className="py-1 pr-3 text-right">{cost.total_input_tokens.toLocaleString()}</td>
            <td className="py-1 pr-3 text-right">{cost.total_output_tokens.toLocaleString()}</td>
            <td />
            <td className="py-1 text-right">{usd(cost.total_usd)}</td>
          </tr>
        </tfoot>
      </table>
      {cost.unpriced_models.length > 0 && (
        <p className="mt-2 text-sm text-muted">
          No price is known for {cost.unpriced_models.join(', ')}; set SPECPILOT_PRICING_FILE to include it.
        </p>
      )}
    </div>
  )
}
