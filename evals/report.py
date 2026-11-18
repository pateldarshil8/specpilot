"""Turn benchmark results into a plain-language report, as Markdown and as a web page.

The wording is meant to be read aloud: "rules" instead of criteria, "bugs found" instead of
recall. Every share carries its sample size, and anything under 20 items says "indicative only".
Held-out apps are shown as totals only, never bug by bug, so nobody is tempted to tune against them.
"""

from __future__ import annotations

import html
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # lets `python evals/report.py file.json` work from anywhere
    sys.path.insert(0, str(ROOT))

from evals.scoring import CriterionResult, classify_unverified  # noqa: E402

Block = tuple[Any, ...]

CAUSES = {
    "limited_verifiability": "the rule cannot be seen through a browser",
    "agent_loop": "the agent kept repeating itself",
    "step_budget": "the agent ran out of steps",
    "time_budget": "the agent ran out of time",
    "scenario_error": "the browser hit an error",
    "agent_incomplete": "the agent did not finish the test",
    "no_evidence": "nothing was recorded to judge from",
    "ungrounded_quote": "the judgement could not be tied to what the browser saw",
    "inconclusive_evidence": "the evidence did not settle it",
    "replay_not_reproduced": "a failure did not happen again on re-check",
    "cost_cap": "the cost cap was reached",
    "cancelled": "the run was cancelled",
    "run_error": "the run was interrupted by an error",
}


def _pct(x: float) -> str:
    return f"{round(100 * x)}%"


def rate(d: dict[str, Any] | None) -> str:
    """'4 of 5 (80%), n=5, indicative only; plausible range 38-96%'."""
    if not d or not d.get("n"):
        return "not measured (no data)"
    tail = f"n={d['n']}, indicative only" if d["indicative_only"] else f"n={d['n']}"
    lo, hi = d["ci95"]
    return (
        f"{d['k']} of {d['n']} ({_pct(d['value'])}), {tail}; plausible range {_pct(lo)}-{_pct(hi)}"
    )


def _usd(x: float | None) -> str:
    return "unknown" if x is None else f"${x:.2f}" if x >= 0.01 else f"${x:.4f}"


def _secs(x: float | None) -> str:
    if x is None:
        return "n/a"
    m, s = divmod(round(x), 60)
    return f"{m} min {s:02d} s" if m else f"{s} s"


def _dist(d: dict[str, Any], fmt: Any) -> str:
    if not d.get("n"):
        return "not measured"
    note = f", n={d['n']}, indicative only" if d["indicative_only"] else f", n={d['n']}"
    return f"typical {fmt(d['p50'])}, slowest {fmt(d['p95'])}{note}"


def _rows(g: dict[str, Any], detail: bool) -> list[list[str]]:
    rec, fp, unv = g["recall"], g["false_positives"], g["unverified"]
    con, rep = g["consistency"], g["replay"]
    k = con["k"]
    rows = [
        ["Planted bugs found", rate(rec["defects"])],
        ["Wrongly reported as broken (correct apps)", rate(fp["clean"])],
        ["Could not decide when it should have", rate(unv["unexpected"])],
        ["Correct answer in a single trial", rate(con["pass_1"])],
    ]
    if k > 1:
        rows.insert(4, [f"Same correct answer in all {k} trials", rate(con["pass_k"])])
    if detail:
        rows += [
            [
                "Rules that cannot be seen in a browser, left undecided (correct)",
                rate(unv["by_design_ok"]),
            ],
            ["Failures that happened again on re-check", rate(rep["confirmation"])],
            ["Actions per rule", _steps(g["steps_per_criterion"])],
        ]
    c, lat = g["cost"], g["latency_s"]["per_run"]
    rows += [
        ["Cost of one full audit", _dist(c["per_run"], _usd)],
        ["Time for one full audit", _dist(lat, _secs)],
    ]
    return rows


def _steps(d: dict[str, Any]) -> str:
    if not d.get("n"):
        return "not measured"
    tail = ", indicative only" if d["indicative_only"] else ""
    return f"average {d['mean']:.1f}, most {d['p95']:.0f} (over {d['n']} rules{tail})"


def headline_lines(data: dict[str, Any]) -> list[str]:
    """A few lines for the console."""
    out: list[str] = []
    names = {"dev": "Development apps", "held_out": "Held-out app (totals only)"}
    for key, title in names.items():
        g = data.get("summary", {}).get(key)
        if not g:
            continue
        out.append(f"{title}:")
        for label, value in _rows(g, detail=False)[:4]:
            out.append(f"  {label}: {value}")
    if data.get("mode") == "offline":
        out.append("OFFLINE run: scripted model, these numbers are not SpecPilot's accuracy.")
    return out or ["No completed runs."]


def _share(d: dict[str, Any]) -> str:
    tag = f"n={d['n']}, indicative only" if d["indicative_only"] else f"n={d['n']}"
    return f"{d['k']} of {d['n']} ({tag})"


def _in_short(data: dict[str, Any]) -> str:
    """One sentence for the top of a real run's report (offline runs get none)."""
    g = data.get("summary", {}).get("dev")
    if data["mode"] != "real" or not g or not g["recall"]["defects"]["n"]:
        return ""
    fp = g["false_positives"]["clean"]
    return (
        f"**In short:** on the development apps SpecPilot found "
        f"{_share(g['recall']['defects'])} planted bugs, and wrongly reported "
        f"{_share(fp)} checks of the correct versions as broken."
    )


def _per_bug(data: dict[str, Any], g: dict[str, Any]) -> list[list[str]]:
    per = g["recall"]["per_defect"]
    rows = []
    for app in g["apps"]:
        for d in data["labels"][app]["defects"]:
            found = per.get(f"{app}:{d['id']}")
            rows.append([app, d["title"], ", ".join(d["criteria"]), rate(found)])
    return rows


def _said_instead(data: dict[str, Any], app: str, defect: dict[str, Any]) -> str:
    """What SpecPilot answered on the buggy version where it did not report the bug."""
    said: Counter[str] = Counter()
    for run in data["runs"]:
        if run["app"] != app or run["version"] != "buggy" or run["error"]:
            continue
        for c in run["criteria"]:
            if c["criterion_id"] not in defect["criteria"] or c["verdict"] == "failed":
                continue
            if c["verdict"] == "unverified":
                cause = CAUSES.get(classify_unverified(CriterionResult(**c)), "no clear reason")
                said[f"could not decide ({cause})"] += 1
            else:
                said["passed"] += 1
    return ", ".join(f"{k} x{n}" if n > 1 else k for k, n in said.items())


def _problems(data: dict[str, Any], g: dict[str, Any]) -> list[str]:
    items = []
    for key, r in g["recall"]["per_defect"].items():
        if r["k"] < r["n"]:
            app, did = key.split(":")
            title = next(d["title"] for d in data["labels"][app]["defects"] if d["id"] == did)
            instead = _said_instead(
                data, app, next(d for d in data["labels"][app]["defects"] if d["id"] == did)
            )
            items.append(
                f"**Missed bug** ({app}): {title}. Found in {r['k']} of {r['n']} trials."
                + (f" Instead it said: {instead}." if instead else "")
            )
    fp = g["false_positives"]
    if fp["clean"]["k"]:
        items.append(f"**False alarms:** {rate(fp['clean'])} on the correct versions.")
    if fp["buggy_unaffected"]["k"]:
        items.append(f"**Extra alarms on the buggy versions:** {rate(fp['buggy_unaffected'])}.")
    for cause, n in sorted(g["unverified"]["causes"].items(), key=lambda kv: -kv[1]):
        items.append(f"**Undecided {n} time(s):** {CAUSES.get(cause, cause)}.")
    if g["failed_runs"]:
        items.append(f"**{g['failed_runs']} run(s) failed to produce a report** and are left out.")
    return items


def _group_blocks(title: str, data: dict[str, Any], g: dict[str, Any], detail: bool) -> list[Block]:
    blocks: list[Block] = [
        ("h2", title),
        ("table", ["Question", "Answer"], _rows(g, detail)),
    ]
    if detail:
        blocks += [
            ("h3", "Each planted bug"),
            ("table", ["App", "Bug", "Rule it breaks", "Found"], _per_bug(data, g)),
        ]
    problems = _problems(data, g) if detail else []
    if detail:
        blocks += [("h3", "Where it went wrong")]
        blocks += (
            [("ul", problems)]
            if problems
            else [
                (
                    "p",
                    "Nothing in this run: no missed bugs, no false alarms and no undecided rules.",
                )
            ]
        )
    return blocks


def _technical(data: dict[str, Any]) -> list[list[str]]:
    runs = data["runs"]
    s = data["settings"]
    return [
        ["Date", data["created_at"]],
        [
            "Mode",
            data["mode"] + (f" ({data['offline_profile']})" if data.get("offline_profile") else ""),
        ],
        ["Model", data["model"]],
        ["Code version", data["code_version"]],
        ["Prompt fingerprint", data["prompt_hash"]],
        ["Trials per app and version", str(data["trials"])],
        ["Apps", ", ".join(data["apps"])],
        [
            "Audits completed",
            f"{sum(1 for r in runs if not r['error'])} of {len(runs) + len(data['skipped_runs'])}",
        ],
        ["Audits that errored", str(sum(1 for r in runs if r["error"]))],
        ["Audits not started", str(len(data["skipped_runs"]))],
        ["Cost cap / spent", f"{_usd(data['max_cost_usd'])} / {_usd(data['spent_usd'])}"],
        [
            "Settings",
            f"up to {s['max_steps_per_criterion']} actions per rule, {s['max_scenarios_per_criterion']} scenarios per rule, re-check failures: {s['replay_failures']}, screenshots: {s['use_vision']}",
        ],
    ]


def blocks(data: dict[str, Any]) -> list[Block]:
    out: list[Block] = [
        ("h1", "How accurate is SpecPilot?"),
        ("p", "Results of a test on small web apps with bugs planted on purpose."),
    ]
    if data["mode"] == "offline":
        out.append(
            (
                "note",
                "warn",
                "**Offline test run.** A scripted stand-in replaced the language model, so this only checks "
                "that the benchmark machinery works. These numbers say nothing about how accurate "
                "SpecPilot is.",
            )
        )
    if data.get("stopped_early"):
        out.append(
            (
                "note",
                "warn",
                f"**Stopped early:** {data['stopped_early']}. Some audits did not run.",
            )
        )
    short = _in_short(data)
    if short:
        out.append(("p", short))
    out += [
        ("h2", "What this is"),
        (
            "p",
            "SpecPilot is an agent that reads a product requirements document, opens a web app "
            "in a real browser, tries out each rule and reports **passed**, **failed** or "
            "**unverified** (it could not tell). To measure how accurate it is, the benchmark "
            "uses small web apps in two versions: a correct one, and one with bugs planted on "
            "purpose. The rules each bug breaks are known, so SpecPilot's answers can be checked "
            "against the truth, and the test is repeated to see whether it gives the same answer "
            "each time.",
        ),
        (
            "p",
            "The list of rules for each app is fixed in advance, so this measures how well SpecPilot plans, browses "
            "and judges, not how well it reads the requirements document.",
        ),
    ]
    summary = data.get("summary", {})
    if "dev" in summary:
        out += _group_blocks("Results on the development apps", data, summary["dev"], detail=True)
    if "held_out" in summary:
        out += _group_blocks("Results on the held-out app", data, summary["held_out"], detail=False)
        held = [a for a in data["apps"] if data["labels"][a]["held_out"]]
        n_user = sum(1 for a in held for d in data["labels"][a]["defects"] if d["author"] == "user")
        total = sum(len(data["labels"][a]["defects"]) for a in held)
        out.append(
            (
                "p",
                "The held-out app was never used to tune the agent, so it is the fairer test. Only totals are "
                "shown, on purpose, so nobody tunes against individual bugs."
                + (
                    f" {n_user} of its {total} bugs were added separately, after the rest of the benchmark was written."
                    if n_user
                    else ""
                ),
            )
        )
    if not summary:
        out.append(("p", "No audit finished, so there is nothing to report."))
    out += [
        ("h2", "How to read this"),
        (
            "ul",
            [
                '**Small samples.** Shares are shown as "k of n" with the size of the sample next to them. Anything under '
                '20 is marked "indicative only": it is a hint, not a proven rate. The plausible range shows how much '
                "the true value could differ.",
                "**Small apps.** The apps are tiny on purpose so every answer is known. Real applications are harder.",
                "**One model, one day.** These are the results for one model and one version of the code (see below).",
                "**Unverified is not a failure.** When the agent cannot tell, it says so instead of guessing. Rules that "
                "cannot be seen in a browser, such as what a server stores, should be left unverified.",
            ],
        ),
        ("h2", "Run details"),
        ("table", ["Detail", "Value"], _technical(data)),
        ("h2", "Run it again"),
        ("code", "cd agent\npython ../evals/run_benchmark.py --trials 3 --max-cost 20"),
    ]
    return out


# ---------------------------------------------------------------------------
# Renderers
# ---------------------------------------------------------------------------


def _md_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def to_markdown(items: list[Block]) -> str:
    lines: list[str] = []
    for b in items:
        kind = b[0]
        if kind in ("h1", "h2", "h3"):
            lines += [f"{'#' * int(kind[1])} {b[1]}", ""]
        elif kind == "p":
            lines += [b[1], ""]
        elif kind == "note":
            lines += [f"> {b[2]}", ""]
        elif kind == "ul":
            lines += [f"- {t}" for t in b[1]] + [""]
        elif kind == "table":
            lines.append("| " + " | ".join(b[1]) + " |")
            lines.append("|" + "---|" * len(b[1]))
            lines += ["| " + " | ".join(_md_cell(c) for c in row) + " |" for row in b[2]]
            lines.append("")
        elif kind == "code":
            lines += ["```", b[1], "```", ""]
    return "\n".join(lines).rstrip() + "\n"


def _inline(text: str) -> str:
    out = html.escape(text)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    return re.sub(r"`(.+?)`", r"<code>\1</code>", out)


CSS = """
body{font-family:system-ui,-apple-system,sans-serif;max-width:860px;margin:32px auto;padding:0 20px;color:#1d2433;line-height:1.5}
h1{margin-bottom:4px}h2{margin-top:36px;border-bottom:2px solid #e3e7ef;padding-bottom:4px}h3{margin-top:24px}
table{border-collapse:collapse;width:100%;margin:12px 0}th,td{border:1px solid #d5dae6;padding:8px 10px;text-align:left;vertical-align:top}
th{background:#f1f3f9}td:first-child{width:38%}
.note{padding:12px 14px;border-radius:6px;margin:14px 0}.warn{background:#fff3cd;border:1px solid #e0b100}
pre{background:#f1f3f9;padding:12px;border-radius:6px;overflow:auto}code{background:#f1f3f9;padding:1px 4px;border-radius:3px}
"""


def to_html(items: list[Block]) -> str:
    body: list[str] = []
    for b in items:
        kind = b[0]
        if kind in ("h1", "h2", "h3"):
            body.append(f"<{kind}>{_inline(b[1])}</{kind}>")
        elif kind == "p":
            body.append(f"<p>{_inline(b[1])}</p>")
        elif kind == "note":
            body.append(f'<div class="note {b[1]}">{_inline(b[2])}</div>')
        elif kind == "ul":
            body.append("<ul>" + "".join(f"<li>{_inline(t)}</li>" for t in b[1]) + "</ul>")
        elif kind == "table":
            head = "".join(f"<th>{_inline(h)}</th>" for h in b[1])
            rows = "".join(
                "<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in row) + "</tr>" for row in b[2]
            )
            body.append(f"<table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>")
        elif kind == "code":
            body.append(f"<pre>{html.escape(b[1])}</pre>")
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>How accurate is SpecPilot?</title><style>{CSS}</style></head><body>"
        + "\n".join(body)
        + "</body></html>\n"
    )


def render(data: dict[str, Any]) -> tuple[str, str]:
    """(Markdown, HTML) for one results document."""
    items = blocks(data)
    return to_markdown(items), to_html(items)


def main(argv: list[str] | None = None) -> int:
    """Rebuild the .md and .html next to a results .json: python evals/report.py <file.json>"""
    import json

    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python evals/report.py <results.json>", file=sys.stderr)
        return 2
    path = Path(args[0])
    markdown, page = render(json.loads(path.read_text(encoding="utf-8")))
    path.with_suffix(".md").write_text(markdown, encoding="utf-8")
    path.with_suffix(".html").write_text(page, encoding="utf-8")
    print(f"Wrote {path.with_suffix('.html')} and {path.with_suffix('.md')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
