"""Export the cost breakdown of a run (CSV for spreadsheets, Markdown for write-ups)."""

from __future__ import annotations

import csv
import io

from specpilot.schemas import CostSummary

HEADER = [
    "stage",
    "model",
    "calls",
    "input_tokens",
    "output_tokens",
    "cache_read_tokens",
    "cache_write_tokens",
    "usd",
]


def _usd(value: float | None) -> str:
    return "" if value is None else f"{value:.6f}"


def to_csv(cost: CostSummary) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADER)
    for r in cost.rows:
        writer.writerow(
            [
                r.stage,
                r.model,
                r.calls,
                r.input_tokens,
                r.output_tokens,
                r.cache_read_tokens,
                r.cache_write_tokens,
                _usd(r.usd),
            ]
        )
    cache_read = sum(r.cache_read_tokens for r in cost.rows)
    cache_write = sum(r.cache_write_tokens for r in cost.rows)
    writer.writerow(
        [
            "total",
            "",
            cost.total_calls,
            cost.total_input_tokens,
            cost.total_output_tokens,
            cache_read,
            cache_write,
            _usd(cost.total_usd),
        ]
    )
    return out.getvalue()


def to_markdown(cost: CostSummary) -> str:
    lines = [
        "| Stage | Model | Calls | Input tok | Output tok | Cache read | Cache write | USD |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in cost.rows:
        usd = "n/a" if r.usd is None else f"${r.usd:.4f}"
        lines.append(
            f"| {r.stage} | {r.model} | {r.calls} | {r.input_tokens:,} | {r.output_tokens:,} | "
            f"{r.cache_read_tokens:,} | {r.cache_write_tokens:,} | {usd} |"
        )
    total = "n/a" if cost.total_usd is None else f"${cost.total_usd:.4f}"
    lines.append(
        f"| **Total** | | {cost.total_calls} | {cost.total_input_tokens:,} | "
        f"{cost.total_output_tokens:,} | | | **{total}** |"
    )
    if cost.per_criterion_usd is not None:
        lines += ["", f"Average cost per criterion: ${cost.per_criterion_usd:.4f}"]
    if cost.unpriced_models:
        lines += ["", "No price known for: " + ", ".join(cost.unpriced_models)]
    return "\n".join(lines) + "\n"
