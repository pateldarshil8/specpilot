"""Run the SpecPilot accuracy benchmark.

Each benchmark app has a correct version and a version with planted defects, plus a frozen list
of criteria and the true verdict for every one of them (labels.json). SpecPilot audits every
version several times; the verdicts are then scored against the labels.

Run it from ``agent/`` so the API key in ``agent/.env`` is found::

    python ../evals/run_benchmark.py --only cart --trials 1      # pilot: one app, real model
    python ../evals/run_benchmark.py                             # development apps, 3 trials
    python ../evals/run_benchmark.py --held-out                  # the held-out app, once
    python ../evals/run_benchmark.py --offline                   # scripted model, no key needed

Real runs cost money, so ``--max-cost`` (default 20 USD) is a hard stop: a run is not started if
the cap could be passed, and the real total is written to the results.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals import apps, offline, report, results  # noqa: E402
from evals.apps import common  # noqa: E402
from evals.scoring import (  # noqa: E402
    BUGGY,
    CLEAN,
    AppLabels,
    CriterionResult,
    RunResult,
    load_labels,
    summarize,
)
from specpilot.audit import AuditRunner  # noqa: E402
from specpilot.config import Settings, get_settings  # noqa: E402
from specpilot.llm import LLMClient, LLMError, create_llm  # noqa: E402
from specpilot.llm.pricing import _lookup, load_prices, spent_usd  # noqa: E402
from specpilot.schemas import ParsedSpec, RunReport  # noqa: E402

DEFAULT_TRIALS = 3
DEFAULT_MAX_COST = 20.0


@dataclass
class App:
    name: str
    labels: AppLabels
    spec: ParsedSpec
    server: ModuleType

    @property
    def held_out(self) -> bool:
        return self.labels.held_out


@dataclass(frozen=True)
class Job:
    trial: int
    app: App
    version: str

    @property
    def label(self) -> str:
        return f"{self.app.name} {self.version} trial {self.trial}"


def load_app(name: str) -> App:
    folder = apps.APPS_DIR / name
    return App(
        name,
        load_labels(folder / "labels.json"),
        ParsedSpec.model_validate_json((folder / "spec.json").read_text(encoding="utf-8")),
        apps.load_module(name, "server"),
    )


class CostGuard:
    """Tracks real spend across runs and refuses to start a run that could pass the cap."""

    def __init__(self, cap: float | None) -> None:
        self.cap = cap
        self.spent = 0.0
        self.biggest = 0.0  # the most expensive run so far, our estimate for the next one
        self.unpriced = False

    def remaining(self) -> float | None:
        return None if self.cap is None else max(0.0, self.cap - self.spent)

    def record(self, usd: float | None) -> None:
        if usd is None:
            self.unpriced = True
            return
        self.spent += usd
        self.biggest = max(self.biggest, usd)

    def refusal(self) -> str | None:
        """Why the next run must not start, or ``None`` if it may."""
        if self.cap is None:
            return None
        if self.unpriced:
            return "a run had no known price, so the cost cap can no longer be enforced"
        if self.spent >= self.cap:
            return f"the cost cap of ${self.cap:.2f} is used up (spent ${self.spent:.2f})"
        if self.spent + self.biggest > self.cap:
            return (
                f"the next run could pass the ${self.cap:.2f} cap (spent ${self.spent:.2f}, "
                f"the largest earlier run cost ${self.biggest:.2f})"
            )
        return None


def plan_jobs(selected: list[App], trials: int) -> list[Job]:
    """Trial by trial, so a cap that stops the run early still leaves whole trials behind."""
    return [
        Job(trial, app, version)
        for trial in range(1, trials + 1)
        for app in selected
        for version in (CLEAN, BUGGY)
    ]


def select_apps(only: list[str], held_out: bool) -> list[App]:
    names = apps.app_names()
    for name in only:
        if name not in names:
            raise ValueError(f"unknown app {name!r}; available: {', '.join(names)}")
    loaded = [load_app(n) for n in (only or names)]
    if held_out:
        if only and any(not a.held_out for a in loaded):
            raise ValueError("--held-out runs only the held-out app; do not name other apps")
        chosen = [a for a in loaded if a.held_out]
    else:
        if only and any(a.held_out for a in loaded):
            raise ValueError("a held-out app only runs with --held-out, on its own")
        chosen = [a for a in loaded if not a.held_out]
    if not chosen:
        raise ValueError("no apps selected")
    return chosen


def unpriced_models(settings: Settings) -> list[str]:
    prices = load_prices(settings.pricing_file)
    models = {settings.model_for(stage) for stage in ("spec", "plan", "agent", "verify")}
    return sorted(m for m in models if _lookup(m, prices) is None)


def to_run_result(rep: RunReport, job: Job, seconds: float) -> RunResult:
    criteria = []
    for v in rep.verdicts:
        first = [s for s in v.scenarios if s.replay_of is None]
        criteria.append(
            CriterionResult(
                criterion_id=v.criterion_id,
                verdict=v.verdict.value,
                confirmed=v.confirmed,
                steps=sum(s.steps for s in first),
                finish_reasons=[s.finished_reason.value for s in first],
                unverified_reason=v.unverified_reason,
                limitation=v.limitation,
            )
        )
    return RunResult(
        app=job.app.name,
        version=job.version,
        trial=job.trial,
        criteria=criteria,
        cost_usd=rep.cost.total_usd,
        duration_s=seconds,
    )


def run_job(job: Job, settings: Settings, make_llm: Any, runs_dir: Path) -> RunResult:
    started = time.monotonic()
    client: LLMClient | None = None
    try:
        client = make_llm(job)
        run_dir = runs_dir / f"{job.app.name}-{job.version}-t{job.trial}"
        with common.serving(job.app.server.build(job.version == BUGGY)) as url:
            rep = AuditRunner(settings, client, run_dir, url).run(job.app.spec)
        return to_run_result(rep, job, time.monotonic() - started)
    except Exception as exc:  # noqa: BLE001 - one failed run must not end the benchmark
        spent = None
        if client is not None:
            spent = round(spent_usd(client.usage, load_prices(settings.pricing_file)), 6)
        return RunResult(
            job.app.name,
            job.version,
            job.trial,
            [],
            spent,
            time.monotonic() - started,
            f"{type(exc).__name__}: {exc}"[:300],
        )


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Run the SpecPilot accuracy benchmark.")
    p.add_argument("--trials", type=int, default=DEFAULT_TRIALS, help="runs per app and version")
    p.add_argument(
        "--max-cost", type=float, default=DEFAULT_MAX_COST, help="hard stop in USD (default 20)"
    )
    p.add_argument("--only", default="", help="comma-separated app names")
    p.add_argument("--held-out", action="store_true", help="run the held-out app (on its own)")
    p.add_argument(
        "--force-held-out",
        action="store_true",
        help="rerun the held-out app with unchanged prompts",
    )
    p.add_argument("--offline", action="store_true", help="scripted model: no key, no real cost")
    p.add_argument("--offline-profile", default="perfect", choices=offline.PROFILES)
    p.add_argument("--out-dir", type=Path, default=results.RESULTS_DIR)
    p.add_argument("--runs-dir", type=Path, default=None, help="keep every run's evidence here")
    return p.parse_args(argv)


def settings_for(args: argparse.Namespace, runs_dir: Path, pricing: Path | None) -> Settings:
    s = get_settings().model_copy()
    s.headless = True
    s.reset_command = None  # every scenario already gets a fresh browser context
    s.data_dir = str(runs_dir)
    if args.offline:
        s.llm_model = offline.MODEL
        s.llm_model_planner = s.llm_model_agent = s.llm_model_verifier = None
        s.pricing_file = str(pricing) if pricing else None
    return s


def build_results(
    args: argparse.Namespace,
    settings: Settings,
    selected: list[App],
    runs: list[RunResult],
    skipped: list[dict[str, str]],
    guard: CostGuard,
    started: datetime,
    stop_reason: str,
) -> dict[str, Any]:
    labels = {a.name: a.labels for a in selected}
    return {
        "schema": results.SCHEMA_VERSION,
        "created_at": started.isoformat(timespec="seconds"),
        "mode": "offline" if args.offline else "real",
        "offline_profile": args.offline_profile if args.offline else None,
        "held_out": args.held_out,
        "model": settings.llm_model,
        "settings": {
            "max_steps_per_criterion": settings.max_steps_per_criterion,
            "max_scenarios_per_criterion": settings.max_scenarios_per_criterion,
            "replay_failures": settings.replay_failures,
            "use_vision": settings.use_vision,
        },
        "code_version": results.code_version(),
        "prompt_hash": results.prompt_hash(),
        "trials": args.trials,
        "max_cost_usd": guard.cap,
        "spent_usd": round(guard.spent, 6),
        "stopped_early": stop_reason or None,
        "apps": [a.name for a in selected],
        "labels": {
            a.name: {
                "held_out": a.held_out,
                "criteria": len(a.labels.criteria),
                "defects": [
                    {"id": d.id, "title": d.title, "criteria": list(d.criteria), "author": d.author}
                    for d in a.labels.defects
                ],
            }
            for a in selected
        },
        "runs": [results.run_to_dict(r) for r in runs],
        "skipped_runs": skipped,
        "summary": summarize([r for r in runs if not r.error], labels) if runs else {},
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    only = [n.strip() for n in args.only.split(",") if n.strip()]
    if args.trials < 1:
        print("--trials must be at least 1", file=sys.stderr)
        return 2
    try:
        selected = select_apps(only, args.held_out)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.held_out and not args.offline and not args.force_held_out:
        earlier = results.held_out_hashes(args.out_dir).get(results.prompt_hash())
        if earlier:
            print(
                f"Error: the held-out app was already run with these exact prompts ({earlier}).\n"
                "A rerun is only meaningful after the prompts changed. To run it anyway, pass "
                "--force-held-out.",
                file=sys.stderr,
            )
            return 2

    tmp = tempfile.TemporaryDirectory(prefix="specpilot-bench-")
    try:
        runs_dir = args.runs_dir or Path(tmp.name) / "runs"
        pricing: Path | None = None
        if args.offline:
            pricing = Path(tmp.name) / "prices.json"
            pricing.write_text(json.dumps(offline.OFFLINE_PRICES), encoding="utf-8")
        settings = settings_for(args, runs_dir, pricing)

        if args.offline:

            def make_llm(job: Job) -> LLMClient:
                return offline.ScriptedLLM(
                    job.app.spec, job.app.labels, job.version, args.offline_profile
                )

        else:
            try:
                create_llm(settings)  # fail now, not after the first server has started
            except LLMError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 2
            missing = unpriced_models(settings)
            if missing:
                print(
                    f"Error: no price known for {', '.join(missing)}, so --max-cost could not be "
                    "enforced. Add it with SPECPILOT_PRICING_FILE.",
                    file=sys.stderr,
                )
                return 2

            def make_llm(job: Job) -> LLMClient:
                return create_llm(settings)

        jobs = plan_jobs(selected, args.trials)
        guard = CostGuard(args.max_cost)
        started = datetime.now()
        runs: list[RunResult] = []
        skipped: list[dict[str, str]] = []
        stop_reason = ""
        who = "OFFLINE (scripted model)" if args.offline else f"REAL model {settings.llm_model}"
        print(
            f"{who}: {len(jobs)} runs ({', '.join(a.name for a in selected)}; "
            f"{args.trials} trial(s)); cost cap ${args.max_cost:.2f}"
        )
        try:
            for n, job in enumerate(jobs, start=1):
                why = stop_reason or guard.refusal()
                if why:
                    stop_reason = why
                    skipped.append({"run": job.label, "reason": why})
                    continue
                run_settings = settings.model_copy()
                run_settings.max_cost_usd = guard.remaining()
                result = run_job(job, run_settings, make_llm, runs_dir)
                guard.record(result.cost_usd)
                runs.append(result)
                states = [c.verdict for c in result.criteria]
                cost = "?" if result.cost_usd is None else f"${result.cost_usd:.4f}"
                print(
                    f"[{n}/{len(jobs)}] {job.label}: "
                    + (
                        f"ERROR {result.error}"
                        if result.error
                        else f"{states.count('passed')} passed, {states.count('failed')} failed, "
                        f"{states.count('unverified')} unverified"
                    )
                    + f"; {cost}, {result.duration_s:.0f}s (total ${guard.spent:.4f} of "
                    f"${args.max_cost:.2f})"
                )
        except KeyboardInterrupt:
            stop_reason = "interrupted by the user"
            print("\nInterrupted: saving what has been collected so far.")

        data = build_results(args, settings, selected, runs, skipped, guard, started, stop_reason)
        args.out_dir.mkdir(parents=True, exist_ok=True)
        stamp = started.strftime("%Y%m%d-%H%M%S")
        base = args.out_dir / (f"offline-{stamp}" if args.offline else stamp)
        base.with_suffix(".json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        markdown, html_page = report.render(data)
        base.with_suffix(".md").write_text(markdown, encoding="utf-8")
        base.with_suffix(".html").write_text(html_page, encoding="utf-8")

        print()
        print("\n".join(report.headline_lines(data)))
        if stop_reason:
            print(f"\nStopped early: {stop_reason}. {len(skipped)} planned run(s) did not start.")
        print(f"\nSpent ${guard.spent:.4f} of the ${args.max_cost:.2f} cap.")
        print(f"Results: {base.with_suffix('.html')}  (also .md and .json)")
        return 0
    finally:
        tmp.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
