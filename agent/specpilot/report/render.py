"""Render a :class:`RunReport` as Markdown or a self-contained HTML page."""

from __future__ import annotations

import base64
from collections import defaultdict
from importlib import resources
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from specpilot.report.cost_export import to_csv
from specpilot.schemas import CriterionVerdict, RunReport, Severity, Verdict
from specpilot.security import redact

_SEVERITY_ORDER = {Severity.CRITICAL: 0, Severity.HIGH: 1, Severity.MEDIUM: 2, Severity.LOW: 3}
_ICON = {Verdict.PASSED: "PASS", Verdict.FAILED: "FAIL", Verdict.UNVERIFIED: "UNVERIFIED"}


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.0f}%"


def _usd(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"${value:.4f}" if value < 1 else f"${value:.2f}"


def failed_sorted(report: RunReport) -> list[CriterionVerdict]:
    failed = [v for v in report.verdicts if v.verdict is Verdict.FAILED]
    return sorted(
        failed, key=lambda v: (_SEVERITY_ORDER.get(v.severity or Severity.LOW, 9), v.criterion_id)
    )


def by_requirement(report: RunReport) -> dict[str, list[CriterionVerdict]]:
    groups: dict[str, list[CriterionVerdict]] = defaultdict(list)
    for v in report.verdicts:
        groups[v.requirement_id].append(v)
    return dict(groups)


# --------------------------------------------------------------------------- markdown


def to_markdown(report: RunReport) -> str:
    n = len(report.verdicts)
    out = [
        f"# QA audit report: {report.spec_title}",
        "",
        f"- **Target:** {report.target_url}",
        f"- **Run:** `{report.run_id}` ({report.started_at:%Y-%m-%d %H:%M} UTC)",
        f"- **Criteria tested:** {n}  |  **passed:** {report.count(Verdict.PASSED)}  |  "
        f"**failed:** {report.count(Verdict.FAILED)}  |  "
        f"**unverified:** {report.count(Verdict.UNVERIFIED)}",
        f"- **Pass rate (decided criteria, priority-weighted):** {_pct(report.pass_rate)}  |  "
        f"**Coverage (decided / all):** {_pct(report.coverage)}",
        f"- **Estimated cost:** {_usd(report.cost.total_usd)} "
        f"({report.cost.total_calls} model calls, "
        f"{_usd(report.cost.per_criterion_usd)} per criterion)",
        "",
    ]
    for note in report.notes:
        out.append(f"> {note}")
    if report.notes:
        out.append("")

    out += [
        "## Requirement-level results",
        "",
        "| Criterion | Priority | Result | Summary |",
        "|---|---|---|---|",
    ]
    for v in report.verdicts:
        summary = v.defect_title or v.unverified_reason or v.observed
        out.append(
            f"| {v.criterion_id} {_cell(v.statement)} | {v.priority.value} | "
            f"**{_ICON[v.verdict]}** | {_cell(summary)} |"
        )

    failed = failed_sorted(report)
    out += ["", f"## Defects ({len(failed)})", ""]
    if not failed:
        out.append("No confirmed defects were found among the criteria that could be verified.")
    for i, v in enumerate(failed, start=1):
        sev = v.severity.value if v.severity else "unrated"
        conf = {True: "reproduced on a fresh re-run", False: "not reproduced", None: "not re-run"}[
            v.confirmed
        ]
        out += [
            f"### D{i}. {v.defect_title}  ({sev}; {v.criterion_id}; {conf})",
            "",
            f"- **Expected:** {v.expected}",
            f"- **Observed:** {v.observed}",
        ]
        if v.observed_quote:
            out.append(f'- **Evidence quote:** "{v.observed_quote}"')
        if v.source_excerpt:
            out.append(f'- **PRD wording:** "{v.source_excerpt}"')
        out.append("- **Steps to reproduce:**")
        out += [f"  {k}. {s}" for k, s in enumerate(v.repro_steps, start=1)] or [
            "  (no steps recorded)"
        ]
        if v.evidence_screenshots:
            out.append("- **Screenshots:** " + ", ".join(f"`{s}`" for s in v.evidence_screenshots))
        if v.console_errors:
            out.append("- **Console errors:** " + "; ".join(v.console_errors[:4]))
        if v.failed_requests:
            out.append("- **Failed requests:** " + "; ".join(v.failed_requests[:4]))
        out.append("")

    unverified = [v for v in report.verdicts if v.verdict is Verdict.UNVERIFIED]
    out += [f"## Unverified ({len(unverified)})", ""]
    out.append(
        "These could not be decided from evidence. Each reason is stated, nothing was guessed."
    )
    out.append("")
    for v in unverified:
        out.append(f"- **{v.criterion_id}** {v.statement}: {v.unverified_reason or 'inconclusive'}")

    if report.out_of_scope:
        out += ["", "## Out of scope (stated in the PRD, not tested)", ""]
        out += [f"- {item}" for item in report.out_of_scope]

    c = report.cost
    out += [
        "",
        "## Cost breakdown",
        "",
        "| Stage | Model | Calls | Input tok | Output tok | Cache read | Cache write | USD |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in c.rows:
        out.append(
            f"| {r.stage} | {r.model} | {r.calls} | {r.input_tokens:,} | {r.output_tokens:,} | "
            f"{r.cache_read_tokens:,} | {r.cache_write_tokens:,} | {_usd(r.usd)} |"
        )
    out.append(
        f"| **Total** | | {c.total_calls} | {c.total_input_tokens:,} | "
        f"{c.total_output_tokens:,} | | | **{_usd(c.total_usd)}** |"
    )
    if c.unpriced_models:
        out += [
            "",
            "No price known for: "
            + ", ".join(c.unpriced_models)
            + " (total omitted; set SPECPILOT_PRICING_FILE).",
        ]
    return "\n".join(out) + "\n"


def _cell(text: str) -> str:
    return " ".join(text.replace("|", "\\|").split())[:160]


# --------------------------------------------------------------------------- html


def to_html(report: RunReport, run_dir: Path | None = None, embed_images: bool = True) -> str:
    env = Environment(
        loader=FileSystemLoader(str(resources.files("specpilot.report") / "templates")),
        autoescape=select_autoescape(["html", "j2"]),
    )
    env.filters["pct"] = _pct
    env.filters["usd"] = _usd
    template = env.get_template("report.html.j2")

    def image(relative: str) -> str | None:
        if not (embed_images and run_dir):
            return None
        path = (run_dir / relative).resolve()
        if run_dir.resolve() not in path.parents or not path.is_file():
            return None
        return "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode("ascii")

    return template.render(
        report=report,
        failed=failed_sorted(report),
        unverified=[v for v in report.verdicts if v.verdict is Verdict.UNVERIFIED],
        groups=by_requirement(report),
        Verdict=Verdict,
        image=image,
    )


def write_all(report: RunReport, run_dir: Path) -> dict[str, Path]:
    """Write report.md, report.html and cost.csv next to report.json. Returns the paths."""
    paths = {
        "markdown": run_dir / "report.md",
        "html": run_dir / "report.html",
        "cost": run_dir / "cost.csv",
    }
    paths["markdown"].write_text(redact(to_markdown(report)), encoding="utf-8")
    paths["html"].write_text(redact(to_html(report, run_dir)), encoding="utf-8")
    paths["cost"].write_text(to_csv(report.cost), encoding="utf-8")
    return paths
