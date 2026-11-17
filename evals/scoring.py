"""Scoring for the benchmark: pure functions over plain data, no browser and no model.

Ground truth comes from each app's ``labels.json``. A *trial* is one audit of one version
("clean" or "buggy") of one app. Every metric is computed from the per-criterion verdicts that
trials produced, and every rate carries its numerator, denominator and a Wilson interval so a
small sample can never be read as a precise number.
"""

from __future__ import annotations

import json
import math
import random
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PASSED = "passed"
FAILED = "failed"
UNVERIFIED = "unverified"
MISSING = "missing"  # the criterion produced no verdict (the run itself failed)

CLEAN = "clean"
BUGGY = "buggy"

# Rates over fewer than this many items are always labelled "indicative only".
INDICATIVE_BELOW = 20
_Z95 = 1.96

# Causes that mean the agent could not finish the job, as opposed to unverified by design.
AGENT_LIMIT_CAUSES = frozenset(
    {
        "agent_loop",
        "step_budget",
        "time_budget",
        "scenario_error",
        "agent_incomplete",
        "no_evidence",
        "ungrounded_quote",
        "inconclusive_evidence",
        "run_error",
    }
)


# ---------------------------------------------------------------------------
# Statistics helpers
# ---------------------------------------------------------------------------


def wilson(k: int, n: int, z: float = _Z95) -> tuple[float, float] | None:
    """Wilson score interval for k successes in n trials; ``None`` when n is zero."""
    if n <= 0:
        return None
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def percentile(values: Sequence[float], q: float) -> float | None:
    """Linear-interpolated percentile (q in 0..1); ``None`` for an empty sequence."""
    if not values:
        return None
    xs = sorted(values)
    pos = (len(xs) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


@dataclass(frozen=True)
class Rate:
    """k out of n, always shown as a fraction first."""

    k: int
    n: int

    @property
    def value(self) -> float | None:
        return self.k / self.n if self.n else None

    @property
    def ci(self) -> tuple[float, float] | None:
        return wilson(self.k, self.n)

    @property
    def indicative(self) -> bool:
        return self.n < INDICATIVE_BELOW

    def text(self) -> str:
        if not self.n:
            return "n/a (n=0)"
        lo, hi = self.ci or (0.0, 0.0)
        tail = f"n={self.n}, indicative only" if self.indicative else f"n={self.n}"
        pct = round(100 * (self.value or 0.0))
        return f"{self.k}/{self.n} ({pct}%; 95% CI {round(100 * lo)}-{round(100 * hi)}%), {tail}"

    def as_dict(self) -> dict[str, Any]:
        ci = self.ci
        return {
            "k": self.k,
            "n": self.n,
            "value": self.value,
            "ci95": list(ci) if ci else None,
            "indicative_only": self.indicative,
            "text": self.text(),
        }


@dataclass(frozen=True)
class Dist:
    """Summary of a list of numbers; p95 of a short list is close to its maximum."""

    n: int
    mean: float | None
    p50: float | None
    p95: float | None

    @classmethod
    def of(cls, values: Sequence[float]) -> Dist:
        if not values:
            return cls(0, None, None, None)
        return cls(
            len(values),
            sum(values) / len(values),
            percentile(values, 0.5),
            percentile(values, 0.95),
        )

    @property
    def indicative(self) -> bool:
        return self.n < INDICATIVE_BELOW

    def as_dict(self) -> dict[str, Any]:
        return {
            "n": self.n,
            "mean": self.mean,
            "p50": self.p50,
            "p95": self.p95,
            "indicative_only": self.indicative,
        }


# ---------------------------------------------------------------------------
# Ground truth
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Defect:
    id: str
    title: str
    criteria: tuple[str, ...]
    author: str = "assistant"


@dataclass(frozen=True)
class AppLabels:
    app: str
    held_out: bool
    criteria: dict[str, str]  # criterion id -> expected verdict on the CLEAN version
    defects: tuple[Defect, ...] = ()

    def defect_criteria(self) -> set[str]:
        return {c for d in self.defects for c in d.criteria}

    def expected(self, version: str, criterion_id: str) -> str:
        """The correct verdict for a criterion in the given version."""
        if version == BUGGY and criterion_id in self.defect_criteria():
            return FAILED
        return self.criteria[criterion_id]


def parse_labels(data: dict[str, Any]) -> AppLabels:
    """Validate a labels document and return it; raises ``ValueError`` with the reason."""
    app = str(data.get("app", "")).strip()
    if not app:
        raise ValueError("labels: 'app' is required")
    criteria = dict(data.get("criteria") or {})
    if not criteria:
        raise ValueError(f"{app}: labels need at least one criterion")
    for cid, expected in criteria.items():
        if expected not in (PASSED, UNVERIFIED):
            raise ValueError(f"{app}: criterion {cid} must expect 'passed' or 'unverified'")
    defects: list[Defect] = []
    seen: set[str] = set()
    for raw in data.get("defects") or []:
        defect = Defect(
            id=str(raw["id"]),
            title=str(raw.get("title", "")),
            criteria=tuple(raw["criteria"]),
            author=str(raw.get("author", "assistant")),
        )
        if defect.id in seen:
            raise ValueError(f"{app}: duplicate defect id {defect.id}")
        seen.add(defect.id)
        if defect.author not in ("assistant", "user"):
            raise ValueError(f"{app}: defect {defect.id} has unknown author {defect.author!r}")
        if not defect.criteria:
            raise ValueError(f"{app}: defect {defect.id} breaks no criterion")
        for cid in defect.criteria:
            if cid not in criteria:
                raise ValueError(f"{app}: defect {defect.id} names unknown criterion {cid}")
            if criteria[cid] == UNVERIFIED:
                raise ValueError(
                    f"{app}: defect {defect.id} targets {cid}, which is unverifiable by design"
                )
        defects.append(defect)
    return AppLabels(app, bool(data.get("held_out", False)), criteria, tuple(defects))


def load_labels(path: Path) -> AppLabels:
    return parse_labels(json.loads(path.read_text(encoding="utf-8")))


# ---------------------------------------------------------------------------
# Trial results
# ---------------------------------------------------------------------------


@dataclass
class CriterionResult:
    criterion_id: str
    verdict: str
    confirmed: bool | None = None
    steps: int = 0  # steps taken in the first-pass scenarios (replays excluded)
    finish_reasons: list[str] = field(default_factory=list)  # first-pass scenarios only
    unverified_reason: str = ""
    limitation: str = ""


@dataclass
class RunResult:
    app: str
    version: str
    trial: int
    criteria: list[CriterionResult]
    cost_usd: float | None = None  # None: some model in the run has no known price
    duration_s: float = 0.0
    error: str = ""  # the run produced no report (harness or browser failure)


def verdicts_of(run: RunResult, labels: AppLabels) -> dict[str, str]:
    """Verdict per labelled criterion; criteria the run never reached are ``missing``."""
    got = {c.criterion_id: c.verdict for c in run.criteria}
    return {cid: got.get(cid, MISSING) for cid in labels.criteria}


def _by_app(
    runs: Iterable[RunResult], labels: dict[str, AppLabels]
) -> Iterable[tuple[RunResult, AppLabels]]:
    for run in runs:
        if run.app not in labels:
            raise KeyError(f"no labels for app {run.app!r}")
        yield run, labels[run.app]


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Recall:
    defects: Rate  # planted defects with at least one labelled criterion failed, pooled over trials
    criteria: Rate  # criteria that should fail and did
    confirmed: Rate  # ... and whose failure reproduced on the fresh re-run
    per_defect: dict[str, Rate]  # "app:Dn" -> detections across trials


def defect_recall(runs: Iterable[RunResult], labels: dict[str, AppLabels]) -> Recall:
    d_hit = d_all = c_hit = c_all = c_conf = 0
    per: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for run, lab in _by_app(runs, labels):
        if run.version != BUGGY:
            continue
        got = {c.criterion_id: c for c in run.criteria}
        failed = {cid for cid, c in got.items() if c.verdict == FAILED}
        for defect in lab.defects:
            hit = any(cid in failed for cid in defect.criteria)
            d_all += 1
            d_hit += hit
            per[f"{lab.app}:{defect.id}"][0] += hit
            per[f"{lab.app}:{defect.id}"][1] += 1
        for cid in lab.defect_criteria():
            c_all += 1
            if cid in failed:
                c_hit += 1
                c_conf += got[cid].confirmed is True
    return Recall(
        Rate(d_hit, d_all),
        Rate(c_hit, c_all),
        Rate(c_conf, c_all),
        {key: Rate(v[0], v[1]) for key, v in sorted(per.items())},
    )


@dataclass(frozen=True)
class FalsePositives:
    clean: Rate  # failed verdicts on clean versions / criteria that produced a verdict
    buggy_unaffected: Rate  # failed on criteria no defect touches, in buggy versions
    confirmed_on_clean: Rate  # failures on clean versions that even reproduced on re-run


def false_positives(runs: Iterable[RunResult], labels: dict[str, AppLabels]) -> FalsePositives:
    cl = [0, 0, 0]  # failed, judged, confirmed
    bu = [0, 0]
    for run, lab in _by_app(runs, labels):
        got = {c.criterion_id: c for c in run.criteria}
        for cid in lab.criteria:
            if lab.expected(run.version, cid) == FAILED or cid not in got:
                continue
            failed = got[cid].verdict == FAILED
            if run.version == CLEAN:
                cl[1] += 1
                cl[0] += failed
                cl[2] += failed and got[cid].confirmed is True
            else:
                bu[1] += 1
                bu[0] += failed
    return FalsePositives(Rate(cl[0], cl[1]), Rate(bu[0], bu[1]), Rate(cl[2], cl[1]))


def classify_unverified(c: CriterionResult) -> str:
    """Name the cause of an unverified verdict from the structured fields and the reason text."""
    reason = c.unverified_reason.lower()
    if "cost budget" in reason:
        return "cost_cap"
    if "cancelled" in reason:
        return "cancelled"
    if "did not reproduce" in reason or c.confirmed is False:
        return "replay_not_reproduced"
    if "only partly observable" in reason or c.limitation:
        return "limited_verifiability"
    if "no evidence was collected" in reason:
        return "no_evidence"
    if "could not be tied to recorded evidence" in reason:
        return "ungrounded_quote"
    if "testing was interrupted" in reason or "unexpected error" in reason:
        return "run_error"
    if "did not complete the main scenario" in reason:
        for finish, cause in (
            ("loop", "agent_loop"),
            ("max_steps", "step_budget"),
            ("timeout", "time_budget"),
            ("error", "scenario_error"),
        ):
            if finish in c.finish_reasons:
                return cause
        return "agent_incomplete"
    return "inconclusive_evidence"


@dataclass(frozen=True)
class UnverifiedStats:
    overall: Rate  # unverified / criteria that produced a verdict
    unexpected: Rate  # unverified on criteria that were checkable
    by_design_ok: Rate  # unverifiable-by-design criteria correctly left unverified
    causes: dict[str, int]  # causes of the unexpected ones
    agent_limited: int  # of those, caused by the agent's own limits


def unverified_stats(runs: Iterable[RunResult], labels: dict[str, AppLabels]) -> UnverifiedStats:
    total = unv = 0
    checkable = unexpected = 0
    designed = designed_ok = 0
    causes: Counter[str] = Counter()
    for run, lab in _by_app(runs, labels):
        got = {c.criterion_id: c for c in run.criteria}
        for cid, c in got.items():
            if cid not in lab.criteria:
                continue
            total += 1
            unv += c.verdict == UNVERIFIED
            if lab.expected(run.version, cid) == UNVERIFIED:
                designed += 1
                designed_ok += c.verdict == UNVERIFIED
            else:
                checkable += 1
                if c.verdict == UNVERIFIED:
                    unexpected += 1
                    causes[classify_unverified(c)] += 1
    limited = sum(n for cause, n in causes.items() if cause in AGENT_LIMIT_CAUSES)
    return UnverifiedStats(
        Rate(unv, total),
        Rate(unexpected, checkable),
        Rate(designed_ok, designed),
        dict(causes),
        limited,
    )


def review_sample(
    runs: Iterable[RunResult], labels: dict[str, AppLabels], k: int = 10, seed: int = 0
) -> list[dict[str, str]]:
    """A reproducible sample of unexpected unverified results, for a human to judge by hand."""
    pool = []
    for run, lab in _by_app(runs, labels):
        for c in run.criteria:
            if c.criterion_id in lab.criteria and c.verdict == UNVERIFIED:
                if lab.expected(run.version, c.criterion_id) != UNVERIFIED:
                    pool.append(
                        {
                            "app": run.app,
                            "version": run.version,
                            "trial": str(run.trial),
                            "criterion": c.criterion_id,
                            "cause": classify_unverified(c),
                            "reason": c.unverified_reason,
                        }
                    )
    pool.sort(key=lambda r: (r["app"], r["version"], r["trial"], r["criterion"]))
    random.Random(seed).shuffle(pool)
    return pool[:k]


@dataclass(frozen=True)
class ReplayStats:
    confirmation: Rate  # of failures that were re-run: how many reproduced
    reproduced: int
    not_reproduced: int  # first run failed, fresh re-run passed (reported unverified)
    unconfirmed_failures: int  # failed but not re-run, or the re-run was inconclusive


def replay_stats(runs: Iterable[RunResult]) -> ReplayStats:
    reproduced = not_repro = unconfirmed = 0
    for run in runs:
        for c in run.criteria:
            if c.verdict == FAILED and c.confirmed is True:
                reproduced += 1
            elif c.verdict == UNVERIFIED and c.confirmed is False:
                not_repro += 1
            elif c.verdict == FAILED:
                unconfirmed += 1
    return ReplayStats(Rate(reproduced, reproduced + not_repro), reproduced, not_repro, unconfirmed)


def steps_per_criterion(runs: Iterable[RunResult]) -> Dist:
    return Dist.of([c.steps for run in runs for c in run.criteria])


@dataclass(frozen=True)
class CostStats:
    total_usd: float | None
    per_run: Dist
    per_criterion_usd: float | None
    unpriced_runs: int  # runs whose cost is unknown; the totals then understate the spend


def cost_stats(runs: Sequence[RunResult]) -> CostStats:
    priced = [r for r in runs if r.cost_usd is not None]
    total = sum(r.cost_usd or 0.0 for r in priced)
    n_criteria = sum(len(r.criteria) for r in priced)
    return CostStats(
        total if priced else None,
        Dist.of([r.cost_usd for r in priced if r.cost_usd is not None]),
        total / n_criteria if n_criteria else None,
        len(runs) - len(priced),
    )


@dataclass(frozen=True)
class Latency:
    per_run_s: Dist
    per_criterion_s: Dist  # run duration divided by the number of criteria it covered


def latency_stats(runs: Sequence[RunResult]) -> Latency:
    done = [r for r in runs if not r.error]
    return Latency(
        Dist.of([r.duration_s for r in done]),
        Dist.of([r.duration_s / len(r.criteria) for r in done if r.criteria]),
    )


@dataclass(frozen=True)
class Consistency:
    k: int  # trials per criterion that pass^k is computed over
    pass_k: Rate  # criteria with the correct verdict in ALL k trials
    pass_1: Rate  # correct verdicts over all trials (single-trial accuracy)
    agreement: float | None  # mean share of trials that agree with the most common verdict
    incomplete_cells: int  # criteria with fewer than k trials, left out of pass^k


def consistency(
    runs: Iterable[RunResult], labels: dict[str, AppLabels], k: int | None = None
) -> Consistency:
    cells: dict[tuple[str, str, str], list[tuple[str, str]]] = defaultdict(list)
    for run, lab in _by_app(runs, labels):
        for cid, verdict in verdicts_of(run, lab).items():
            cells[(run.app, run.version, cid)].append((verdict, lab.expected(run.version, cid)))
    if not cells:
        return Consistency(k or 0, Rate(0, 0), Rate(0, 0), None, 0)
    k = k or max(len(v) for v in cells.values())
    complete = {key: v for key, v in cells.items() if len(v) == k}
    all_correct = sum(all(got == want for got, want in v) for v in complete.values())
    right = sum(got == want for v in cells.values() for got, want in v)
    trials = sum(len(v) for v in cells.values())
    shares = [Counter(got for got, _ in v).most_common(1)[0][1] / len(v) for v in complete.values()]
    return Consistency(
        k,
        Rate(all_correct, len(complete)),
        Rate(right, trials),
        sum(shares) / len(shares) if shares else None,
        len(cells) - len(complete),
    )


# ---------------------------------------------------------------------------
# Whole-benchmark summary
# ---------------------------------------------------------------------------


def _group(runs: Sequence[RunResult], labels: dict[str, AppLabels]) -> dict[str, Any]:
    rec, fp, unv = (
        defect_recall(runs, labels),
        false_positives(runs, labels),
        unverified_stats(runs, labels),
    )
    rep, cost, lat, con = (
        replay_stats(runs),
        cost_stats(runs),
        latency_stats(runs),
        consistency(runs, labels),
    )
    return {
        "apps": sorted({r.app for r in runs}),
        "runs": len(runs),
        "failed_runs": sum(1 for r in runs if r.error),
        "recall": {
            "defects": rec.defects.as_dict(),
            "criteria": rec.criteria.as_dict(),
            "confirmed": rec.confirmed.as_dict(),
            "per_defect": {key: rate.as_dict() for key, rate in rec.per_defect.items()},
        },
        "false_positives": {
            "clean": fp.clean.as_dict(),
            "buggy_unaffected": fp.buggy_unaffected.as_dict(),
            "confirmed_on_clean": fp.confirmed_on_clean.as_dict(),
        },
        "unverified": {
            "overall": unv.overall.as_dict(),
            "unexpected": unv.unexpected.as_dict(),
            "by_design_ok": unv.by_design_ok.as_dict(),
            "causes": unv.causes,
            "agent_limited": unv.agent_limited,
        },
        "replay": {
            "confirmation": rep.confirmation.as_dict(),
            "reproduced": rep.reproduced,
            "not_reproduced": rep.not_reproduced,
            "unconfirmed_failures": rep.unconfirmed_failures,
        },
        "steps_per_criterion": steps_per_criterion(runs).as_dict(),
        "cost": {
            "total_usd": cost.total_usd,
            "per_run": cost.per_run.as_dict(),
            "per_criterion_usd": cost.per_criterion_usd,
            "unpriced_runs": cost.unpriced_runs,
        },
        "latency_s": {
            "per_run": lat.per_run_s.as_dict(),
            "per_criterion": lat.per_criterion_s.as_dict(),
        },
        "consistency": {
            "k": con.k,
            "pass_k": con.pass_k.as_dict(),
            "pass_1": con.pass_1.as_dict(),
            "agreement": con.agreement,
            "incomplete_cells": con.incomplete_cells,
        },
    }


def summarize(runs: Sequence[RunResult], labels: dict[str, AppLabels]) -> dict[str, Any]:
    """Metrics for the development apps and the held-out apps, kept strictly apart."""
    dev = [r for r in runs if not labels[r.app].held_out]
    held = [r for r in runs if labels[r.app].held_out]
    out: dict[str, Any] = {}
    if dev:
        out["dev"] = _group(dev, labels)
    if held:
        out["held_out"] = _group(held, labels)
    return out
