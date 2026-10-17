"""Cost estimation: token usage -> USD, from a price table (USD per million tokens)."""

from __future__ import annotations

import json
from pathlib import Path

from specpilot.llm.usage import UsageTracker
from specpilot.schemas import CostRow, CostSummary

# Published list prices (USD per million tokens). Cache reads are discounted, cache writes
# carry a premium. Override or extend with ``SPECPILOT_PRICING_FILE`` when prices change.
DEFAULT_PRICES: dict[str, dict[str, float]] = {
    "claude-fable-5-1": {"input": 10, "output": 50, "cache_write": 12.5, "cache_read": 0.25},
    "claude-opus-5-5": {"input": 4, "output": 20, "cache_write": 5, "cache_read": 0.20},
    "claude-sonnet-5-5": {"input": 2, "output": 10, "cache_write": 2.5, "cache_read": 0.10},
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50, "cache_write": 0.125, "cache_read": 0.01},
}


def load_prices(pricing_file: str | None = None) -> dict[str, dict[str, float]]:
    prices = {k: dict(v) for k, v in DEFAULT_PRICES.items()}
    if pricing_file:
        extra = json.loads(Path(pricing_file).read_text(encoding="utf-8"))
        for model, p in extra.items():
            prices[model] = {
                "input": float(p["input"]),
                "output": float(p["output"]),
                "cache_write": float(p.get("cache_write", p["input"])),
                "cache_read": float(p.get("cache_read", p["input"])),
            }
    return prices


def _lookup(model: str, prices: dict[str, dict[str, float]]) -> dict[str, float] | None:
    if model in prices:
        return prices[model]
    # tolerate dated snapshots such as "<model>-20261001"
    for name in sorted(prices, key=len, reverse=True):
        if model.startswith(name):
            return prices[name]
    return None


def summarize(
    tracker: UsageTracker,
    prices: dict[str, dict[str, float]] | None = None,
    criteria: int = 0,
) -> CostSummary:
    """Per stage and model token counts and USD, plus totals."""
    prices = prices if prices is not None else load_prices()
    rows: list[CostRow] = []
    unpriced: set[str] = set()
    for row in tracker.rows():
        u, price = row.usage, _lookup(row.model, prices)
        usd: float | None = None
        if price is not None:
            usd = (
                u.input_tokens * price["input"]
                + u.output_tokens * price["output"]
                + u.cache_write_tokens * price["cache_write"]
                + u.cache_read_tokens * price["cache_read"]
            ) / 1_000_000
        else:
            unpriced.add(row.model)
        rows.append(
            CostRow(
                stage=row.stage,
                model=row.model,
                calls=u.calls,
                input_tokens=u.input_tokens,
                output_tokens=u.output_tokens,
                cache_read_tokens=u.cache_read_tokens,
                cache_write_tokens=u.cache_write_tokens,
                usd=None if usd is None else round(usd, 6),
            )
        )
    priced = [r.usd for r in rows if r.usd is not None]
    total = round(sum(priced), 6) if priced and not unpriced else None
    total_all = tracker.total()
    return CostSummary(
        rows=rows,
        total_usd=total,
        total_calls=total_all.calls,
        total_input_tokens=total_all.input_tokens,
        total_output_tokens=total_all.output_tokens,
        unpriced_models=sorted(unpriced),
        per_criterion_usd=round(total / criteria, 6) if total is not None and criteria else None,
    )


def spent_usd(tracker: UsageTracker, prices: dict[str, dict[str, float]] | None = None) -> float:
    """Best-effort running spend (unpriced models count as zero) for budget guards."""
    return sum(r.usd or 0.0 for r in summarize(tracker, prices).rows)
