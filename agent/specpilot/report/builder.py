"""Assemble the final report object."""

from __future__ import annotations

from datetime import datetime

from specpilot.llm.pricing import load_prices, summarize
from specpilot.llm.usage import UsageTracker
from specpilot.schemas import CriterionVerdict, ParsedSpec, RunReport, utcnow


def build_report(
    *,
    run_id: str,
    target_url: str,
    spec: ParsedSpec,
    verdicts: list[CriterionVerdict],
    started_at: datetime,
    usage: UsageTracker,
    pricing_file: str | None = None,
    notes: list[str] | None = None,
) -> RunReport:
    order = {c.id: i for i, c in enumerate(spec.all_criteria())}
    ordered = sorted(verdicts, key=lambda v: order.get(v.criterion_id, 10_000))
    return RunReport(
        run_id=run_id,
        target_url=target_url,
        spec_title=spec.title,
        started_at=started_at,
        finished_at=utcnow(),
        out_of_scope=list(spec.out_of_scope),
        verdicts=ordered,
        cost=summarize(usage, load_prices(pricing_file), criteria=len(ordered)),
        notes=notes or [],
    )
