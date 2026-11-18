"""The benchmark harness: scripted model, cost cap, app selection, results and report."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from evals import apps, offline, report, results, run_benchmark
from evals.run_benchmark import CostGuard, load_app, plan_jobs, select_apps, to_run_result
from evals.scoring import BUGGY, CLEAN, CriterionResult, RunResult, summarize
from specpilot.config import get_settings
from specpilot.llm.base import LLMError
from specpilot.plan.planner import RawPlans
from specpilot.schemas import (
    ActionKind,
    AgentDecision,
    CostSummary,
    CriterionVerdict,
    FinishReason,
    RunReport,
    ScenarioKind,
    ScenarioOutcome,
    Verdict,
)
from specpilot.verify.verifier import RawVerdict


def _verdict(llm: offline.ScriptedLLM, cid: str) -> RawVerdict:
    return llm.complete_json(
        system="", user=f"## Criterion {cid} (priority: high)\nstatement", schema=RawVerdict
    )


# --- scripted model --------------------------------------------------------------------------


def test_scripted_model_perfect_follows_the_labels():
    app = load_app("cart")
    buggy = offline.ScriptedLLM(app.spec, app.labels, BUGGY, "perfect")
    assert _verdict(buggy, "R2.C2").verdict is Verdict.FAILED  # planted defect
    assert _verdict(buggy, "R2.C1").verdict is Verdict.PASSED
    assert _verdict(buggy, "R8.C1").verdict is Verdict.UNVERIFIED  # unverifiable by design
    clean = offline.ScriptedLLM(app.spec, app.labels, CLEAN, "perfect")
    assert _verdict(clean, "R2.C2").verdict is Verdict.PASSED


def test_scripted_model_blind_misses_every_defect():
    app = load_app("cart")
    blind = offline.ScriptedLLM(app.spec, app.labels, BUGGY, "blind")
    assert _verdict(blind, "R2.C2").verdict is Verdict.PASSED
    assert _verdict(blind, "R8.C1").verdict is Verdict.UNVERIFIED


def test_scripted_model_other_calls():
    app = load_app("cart")
    llm = offline.ScriptedLLM(app.spec, app.labels, CLEAN)
    with pytest.raises(LLMError):
        llm.complete_json(system="", user="", schema=RawPlans)  # planner falls back to defaults
    decision = llm.complete_json(system="", user="", schema=AgentDecision, stage="agent")
    assert decision.action.kind is ActionKind.DONE and decision.action.completed is True
    assert llm.usage.total().calls == 1  # only answered calls are counted
    with pytest.raises(LLMError):
        llm.complete_json(system="", user="no id here", schema=RawVerdict)
    with pytest.raises(ValueError):
        offline.ScriptedLLM(app.spec, app.labels, CLEAN, "genius")


# --- cost cap --------------------------------------------------------------------------------


def test_cost_guard_allows_until_the_next_run_could_pass_the_cap():
    guard = CostGuard(1.0)
    assert guard.refusal() is None and guard.remaining() == 1.0
    guard.record(0.4)
    assert guard.refusal() is None  # 0.4 + 0.4 <= 1.0
    guard.record(0.5)
    assert guard.refusal() is not None and "could pass" in guard.refusal()  # type: ignore[operator]
    assert guard.remaining() == pytest.approx(0.1)


def test_cost_guard_stops_at_the_cap_and_on_unknown_prices():
    guard = CostGuard(0.5)
    guard.record(0.5)
    assert "used up" in (guard.refusal() or "")
    unknown = CostGuard(5.0)
    unknown.record(None)
    assert "no known price" in (unknown.refusal() or "")
    assert CostGuard(None).refusal() is None


# --- choosing apps and runs ------------------------------------------------------------------


def test_the_held_out_app_is_only_selected_on_its_own():
    held = [a.name for a in select_apps([], held_out=True)]
    dev = [a.name for a in select_apps([], held_out=False)]
    assert held == ["library"] and "library" not in dev and len(dev) >= 3
    with pytest.raises(ValueError, match="held-out"):
        select_apps(["library"], held_out=False)
    with pytest.raises(ValueError, match="held-out"):
        select_apps(["cart"], held_out=True)
    with pytest.raises(ValueError, match="unknown app"):
        select_apps(["nope"], held_out=False)


def test_jobs_run_trial_by_trial_so_a_cap_leaves_whole_trials():
    jobs = plan_jobs(select_apps(["cart", "tasks"], held_out=False), trials=2)
    assert [(j.trial, j.app.name, j.version) for j in jobs[:4]] == [
        (1, "cart", CLEAN),
        (1, "cart", BUGGY),
        (1, "tasks", CLEAN),
        (1, "tasks", BUGGY),
    ]
    assert len(jobs) == 8 and jobs[4].trial == 2


# --- turning a report into a run result --------------------------------------------------------


def _outcome(steps: int, replay_of: str | None = None) -> ScenarioOutcome:
    return ScenarioOutcome(
        kind=ScenarioKind.NORMAL,
        goal="g",
        finished_reason=FinishReason.DONE,
        steps=steps,
        replay_of=replay_of,
    )


def test_run_result_counts_first_pass_steps_only():
    verdict = CriterionVerdict(
        criterion_id="R1.C1",
        requirement_id="R1",
        statement="s",
        expected="e",
        verdict=Verdict.FAILED,
        confirmed=True,
        scenarios=[_outcome(4), _outcome(6, replay_of="R1.C1")],
    )
    rep = RunReport(
        run_id="x",
        target_url="http://localhost",
        spec_title="t",
        started_at=datetime.now(UTC),
        verdicts=[verdict],
        cost=CostSummary(total_usd=0.25),
    )
    job = plan_jobs(select_apps(["cart"], held_out=False), 1)[1]
    run = to_run_result(rep, job, 12.5)
    assert (run.app, run.version, run.trial, run.cost_usd, run.duration_s) == (
        "cart",
        BUGGY,
        1,
        0.25,
        12.5,
    )
    only = run.criteria[0]
    assert (only.verdict, only.confirmed, only.steps) == ("failed", True, 4)
    assert only.finish_reasons == ["done"]


# --- results files -----------------------------------------------------------------------------


def test_prompt_hash_changes_only_when_a_prompt_changes(tmp_path: Path):
    for rel in results.PROMPT_FILES:
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f"prompt {rel}")
    first = results.prompt_hash(tmp_path)
    assert results.prompt_hash(tmp_path) == first
    (tmp_path / results.PROMPT_FILES[0]).write_text("changed")
    assert results.prompt_hash(tmp_path) != first
    assert len(first) == 16


def test_run_result_survives_a_save_and_load():
    run = RunResult(
        "cart", BUGGY, 2, [CriterionResult("R1.C1", "failed", True, 3, ["done"], "", "")], 0.5, 9.0
    )
    assert results.run_from_dict(json.loads(json.dumps(results.run_to_dict(run)))) == run


def test_only_real_held_out_runs_count_for_the_rerun_rule(tmp_path: Path):
    def write(name: str, **fields: Any) -> None:
        (tmp_path / name).write_text(json.dumps({"schema": results.SCHEMA_VERSION, **fields}))

    write("a.json", mode="real", held_out=True, prompt_hash="aaa")
    write("b.json", mode="offline", held_out=True, prompt_hash="bbb")
    write("c.json", mode="real", held_out=False, prompt_hash="ccc")
    (tmp_path / "broken.json").write_text("{not json")
    assert results.held_out_hashes(tmp_path) == {"aaa": "a.json"}


# --- the plain-language report -----------------------------------------------------------------


def _fake_results(mode: str = "real", with_held_out: bool = False) -> dict[str, Any]:
    names = ["cart"] + (["library"] if with_held_out else [])
    selected = [load_app(n) for n in names]
    labels = {a.name: a.labels for a in selected}
    runs: list[RunResult] = []
    for trial in (1, 2):
        for a in selected:
            for version in (CLEAN, BUGGY):
                crit = []
                for cid in a.labels.criteria:
                    verdict = a.labels.expected(version, cid)
                    if a.name == "cart" and trial == 2 and cid == "R2.C2" and version == BUGGY:
                        verdict = "passed"  # one missed defect
                    crit.append(
                        CriterionResult(cid, verdict, True if verdict == "failed" else None, 3)
                    )
                runs.append(RunResult(a.name, version, trial, crit, 0.5, 30.0))
    return {
        "schema": results.SCHEMA_VERSION,
        "created_at": "2026-11-17T12:00:00",
        "mode": mode,
        "offline_profile": "perfect" if mode == "offline" else None,
        "held_out": False,
        "model": "m",
        "settings": {
            "max_steps_per_criterion": 25,
            "max_scenarios_per_criterion": 3,
            "replay_failures": True,
            "use_vision": True,
        },
        "code_version": "abc1234",
        "prompt_hash": "0123456789abcdef",
        "trials": 2,
        "max_cost_usd": 20.0,
        "spent_usd": 4.0,
        "stopped_early": None,
        "apps": names,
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
        "skipped_runs": [],
        "summary": summarize(runs, labels),
    }


def test_report_is_plain_and_always_shows_sample_sizes():
    markdown, page = report.render(_fake_results())
    assert "**In short:**" in markdown
    assert "Planted bugs found" in markdown and "n=" in markdown
    assert "indicative only" in markdown
    assert "Missed bug" in markdown and "R2.C2" in markdown  # the one missed defect is named
    assert "not how well it reads the requirements document" in markdown  # frozen-spec sentence
    assert "Instead it said: passed" in markdown  # what it answered where it missed the bug
    assert "also showed up on a fresh re-check" not in markdown
    assert "Offline test run" not in markdown
    assert "<table>" in page and "<script" not in page
    for word in ("Claude", "Anthropic", " AI "):
        assert word not in markdown


def test_report_labels_offline_runs_and_gives_no_headline():
    markdown, _ = report.render(_fake_results(mode="offline"))
    assert "Offline test run" in markdown and "**In short:**" not in markdown


def test_report_shows_held_out_totals_only():
    data = _fake_results(with_held_out=True)
    markdown, _ = report.render(data)
    assert "Results on the held-out app" in markdown
    library = load_app("library")
    for defect in library.labels.defects:
        assert defect.title not in markdown
    assert "were added separately" not in markdown
    defects = data["labels"]["library"]["defects"]
    for d in defects:
        d["author"] = "assistant"
    defects[0]["author"] = "user"  # works whatever number of held-out bugs there are
    again, _ = report.render(data)
    assert f"1 of its {len(defects)} bugs were added separately" in again


def test_report_says_when_a_run_was_cut_short():
    data = _fake_results()
    data["stopped_early"] = "the cost cap is used up"
    markdown, _ = report.render(data)
    assert "Stopped early" in markdown


def test_rates_carry_their_sample_size():
    small = {"k": 4, "n": 5, "value": 0.8, "ci95": [0.38, 0.96], "indicative_only": True}
    assert report.rate(small).startswith("4 of 5 (80%), n=5, indicative only")
    big = {"k": 30, "n": 40, "value": 0.75, "ci95": [0.6, 0.86], "indicative_only": False}
    assert "indicative" not in report.rate(big) and "n=40" in report.rate(big)
    assert "not measured" in report.rate({"k": 0, "n": 0})


# --- command line ------------------------------------------------------------------------------


def test_cli_rejects_bad_choices(capsys: pytest.CaptureFixture[str], tmp_path: Path):
    out = ["--out-dir", str(tmp_path)]
    assert run_benchmark.main(["--trials", "0", *out]) == 2
    assert run_benchmark.main(["--only", "library", *out]) == 2
    assert run_benchmark.main(["--held-out", "--only", "cart", *out]) == 2
    assert run_benchmark.main(["--only", "nope", *out]) == 2
    assert "held-out" in capsys.readouterr().err


def test_cli_refuses_to_rerun_the_held_out_app_with_unchanged_prompts(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
):
    earlier = {
        "schema": results.SCHEMA_VERSION,
        "mode": "real",
        "held_out": True,
        "prompt_hash": results.prompt_hash(),
    }
    (tmp_path / "20260101-000000.json").write_text(json.dumps(earlier))
    assert run_benchmark.main(["--held-out", "--out-dir", str(tmp_path)]) == 2
    assert "already run with these exact prompts" in capsys.readouterr().err


def test_cli_needs_a_key_for_real_runs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
):
    for name in ("ANTHROPIC_API_KEY", "SPECPILOT_ANTHROPIC_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)  # no .env here
    get_settings.cache_clear()
    try:
        assert run_benchmark.main(["--only", "cart", "--out-dir", str(tmp_path)]) == 2
    finally:
        get_settings.cache_clear()
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err


# --- whole runs, offline, through a real browser -------------------------------------------------


def _offline(tmp_path: Path, *args: str) -> dict[str, Any]:
    """Run the script the way a person would. A separate process also keeps it clear of the
    Playwright instance that the shared ``browser`` fixture holds open in this one."""
    root = Path(__file__).resolve().parents[2]
    done = subprocess.run(
        [sys.executable, str(root / "evals" / "run_benchmark.py"), "--offline", *args]
        + ["--out-dir", str(tmp_path)],
        cwd=root / "agent",
        capture_output=True,
        text=True,
        timeout=280,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    files = sorted(tmp_path.glob("offline-*.json"))
    assert len(files) == 1, done.stdout
    assert files[0].with_suffix(".md").exists() and files[0].with_suffix(".html").exists()
    return json.loads(files[0].read_text())


def test_offline_run_scores_the_scripted_model_against_the_labels(browser, tmp_path: Path):
    data = _offline(tmp_path, "--only", "cart", "--trials", "1")
    assert data["mode"] == "offline" and data["model"] == offline.MODEL
    assert [(r["app"], r["version"]) for r in data["runs"]] == [("cart", CLEAN), ("cart", BUGGY)]
    dev = data["summary"]["dev"]
    assert dev["recall"]["defects"]["k"] == 5 and dev["recall"]["defects"]["n"] == 5
    assert dev["false_positives"]["clean"]["k"] == 0
    assert dev["replay"]["reproduced"] == 5  # every failure was re-run and reproduced
    assert data["spent_usd"] > 0 and data["spent_usd"] <= data["max_cost_usd"]
    assert data["stopped_early"] is None and "held_out" not in data["summary"]


def test_offline_blind_profile_misses_every_defect(browser, tmp_path: Path):
    data = _offline(tmp_path, "--only", "tasks", "--trials", "1", "--offline-profile", "blind")
    dev = data["summary"]["dev"]
    assert dev["recall"]["defects"]["k"] == 0 and dev["recall"]["defects"]["n"] == 5
    assert dev["false_positives"]["clean"]["k"] == 0


def test_cost_cap_stops_new_runs_and_reports_the_real_total(browser, tmp_path: Path):
    data = _offline(tmp_path, "--only", "tasks", "--trials", "2", "--max-cost", "0.1")
    assert data["stopped_early"] and "cap" in data["stopped_early"]
    assert len(data["runs"]) + len(data["skipped_runs"]) == 4
    assert data["skipped_runs"] and data["spent_usd"] <= 0.1
    assert data["spent_usd"] == pytest.approx(sum(r["cost_usd"] for r in data["runs"]), abs=1e-5)


def test_held_out_offline_run_keeps_its_bugs_out_of_the_report(browser, tmp_path: Path):
    data = _offline(tmp_path, "--held-out", "--trials", "1")
    assert data["held_out"] is True and list(data["summary"]) == ["held_out"]
    markdown = next(tmp_path.glob("offline-*.md")).read_text()
    assert "Each planted bug" not in markdown
    assert "library" in markdown or "held-out" in markdown
    assert apps.app_names()  # the registry still sees every app


def test_report_script_rebuilds_files_from_a_results_json(tmp_path: Path):
    source = tmp_path / "run.json"
    source.write_text(json.dumps(_fake_results()))
    root = Path(__file__).resolve().parents[2]
    done = subprocess.run(
        [sys.executable, str(root / "evals" / "report.py"), str(source)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert "How accurate is SpecPilot?" in source.with_suffix(".md").read_text()
    assert source.with_suffix(".html").exists()
