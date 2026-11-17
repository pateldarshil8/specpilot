import json

import pytest

from evals.scoring import (
    BUGGY,
    CLEAN,
    FAILED,
    MISSING,
    PASSED,
    UNVERIFIED,
    CriterionResult,
    Dist,
    Rate,
    RunResult,
    classify_unverified,
    consistency,
    cost_stats,
    defect_recall,
    false_positives,
    latency_stats,
    load_labels,
    parse_labels,
    percentile,
    replay_stats,
    review_sample,
    steps_per_criterion,
    summarize,
    unverified_stats,
    verdicts_of,
    wilson,
)

LABELS = {
    "demo": parse_labels(
        {
            "app": "demo",
            "criteria": {
                "R1.C1": "passed",
                "R1.C2": "passed",
                "R2.C1": "passed",
                "R3.C1": "unverified",
            },
            "defects": [
                {"id": "D1", "title": "boundary", "criteria": ["R1.C1", "R1.C2"]},
                {"id": "D2", "title": "message", "criteria": ["R2.C1"]},
            ],
        }
    ),
    "ho": parse_labels(
        {
            "app": "ho",
            "held_out": True,
            "criteria": {"R1.C1": "passed"},
            "defects": [{"id": "D1", "title": "x", "criteria": ["R1.C1"], "author": "user"}],
        }
    ),
}


def cr(cid, verdict, **kw):
    return CriterionResult(cid, verdict, **kw)


def run(version, trial, results, app="demo", **kw):
    return RunResult(app, version, trial, results, **kw)


def clean_ok(trial=1, **kw):
    return run(
        CLEAN,
        trial,
        [cr("R1.C1", PASSED), cr("R1.C2", PASSED), cr("R2.C1", PASSED), cr("R3.C1", UNVERIFIED)],
        **kw,
    )


def buggy_all_found(trial=1, **kw):
    return run(
        BUGGY,
        trial,
        [
            cr("R1.C1", FAILED, confirmed=True),
            cr("R1.C2", FAILED, confirmed=True),
            cr("R2.C1", FAILED, confirmed=True),
            cr("R3.C1", UNVERIFIED),
        ],
        **kw,
    )


# --- statistics -----------------------------------------------------------------------------


def test_wilson_known_values():
    four_of_five = wilson(4, 5)
    assert four_of_five is not None
    assert four_of_five[0] == pytest.approx(0.376, abs=0.002)
    assert four_of_five[1] == pytest.approx(0.964, abs=0.002)
    five_of_five = wilson(5, 5)
    assert five_of_five is not None
    assert five_of_five[0] == pytest.approx(0.566, abs=0.002) and five_of_five[1] == 1.0
    none_of_five = wilson(0, 5)
    assert none_of_five is not None and none_of_five[0] == 0.0
    assert wilson(0, 0) is None


def test_percentile_interpolates_and_handles_edges():
    assert percentile([], 0.5) is None
    assert percentile([7.0], 0.95) == 7.0
    assert percentile([1, 2, 3, 4], 0.5) == 2.5
    assert percentile([0, 10], 0.95) == pytest.approx(9.5)


def test_rate_text_shows_the_fraction_and_flags_small_samples():
    assert Rate(4, 5).text() == "4/5 (80%; 95% CI 38-96%), n=5, indicative only"
    assert "indicative only" not in Rate(17, 20).text()
    assert Rate(17, 20).text().endswith("n=20")
    assert Rate(0, 0).text() == "n/a (n=0)" and Rate(0, 0).value is None
    assert Rate(4, 5).as_dict()["indicative_only"] is True


def test_dist_summarises_and_flags_small_samples():
    d = Dist.of([1.0, 2.0, 3.0])
    assert (d.n, d.mean, d.p50) == (3, 2.0, 2.0) and d.indicative
    assert Dist.of([]).mean is None


# --- labels ----------------------------------------------------------------------------------


def test_expected_verdicts_follow_the_labels():
    lab = LABELS["demo"]
    assert lab.expected(CLEAN, "R1.C1") == PASSED
    assert lab.expected(BUGGY, "R1.C1") == FAILED
    assert lab.expected(BUGGY, "R3.C1") == UNVERIFIED and lab.expected(CLEAN, "R3.C1") == UNVERIFIED


@pytest.mark.parametrize(
    "patch, message",
    [
        ({"app": ""}, "'app' is required"),
        ({"criteria": {}}, "at least one criterion"),
        ({"criteria": {"R1.C1": "failed"}}, "must expect"),
        ({"defects": [{"id": "D1", "criteria": ["R9.C9"]}]}, "unknown criterion"),
        (
            {"defects": [{"id": "D1", "criteria": ["R1.C1"]}, {"id": "D1", "criteria": ["R1.C1"]}]},
            "duplicate",
        ),
        ({"defects": [{"id": "D1", "criteria": ["R1.C1"], "author": "bot"}]}, "unknown author"),
        ({"defects": [{"id": "D1", "criteria": []}]}, "breaks no criterion"),
        (
            {"criteria": {"R1.C1": "unverified"}, "defects": [{"id": "D1", "criteria": ["R1.C1"]}]},
            "unverifiable",
        ),
    ],
)
def test_invalid_labels_are_rejected(patch, message):
    base = {"app": "a", "criteria": {"R1.C1": "passed"}, "defects": []}
    with pytest.raises(ValueError, match=message):
        parse_labels({**base, **patch})


def test_labels_load_from_a_file(tmp_path):
    path = tmp_path / "labels.json"
    path.write_text(json.dumps({"app": "a", "held_out": True, "criteria": {"R1.C1": "passed"}}))
    lab = load_labels(path)
    assert lab.app == "a" and lab.held_out and lab.defects == ()


def test_missing_criteria_are_reported_as_missing():
    assert verdicts_of(run(CLEAN, 1, [cr("R1.C1", PASSED)]), LABELS["demo"])["R2.C1"] == MISSING


# --- recall ----------------------------------------------------------------------------------


def test_recall_counts_defects_pooled_over_trials():
    runs = [
        buggy_all_found(1),
        run(BUGGY, 2, [cr("R1.C1", PASSED), cr("R1.C2", PASSED), cr("R2.C1", FAILED)]),
    ]
    rec = defect_recall(runs, LABELS)
    assert (rec.defects.k, rec.defects.n) == (3, 4)  # D1, D2 in trial 1; only D2 in trial 2
    assert (rec.criteria.k, rec.criteria.n) == (4, 6)
    assert rec.per_defect["demo:D1"] == Rate(1, 2) and rec.per_defect["demo:D2"] == Rate(2, 2)


def test_a_defect_spanning_two_criteria_needs_only_one_to_fail():
    runs = [run(BUGGY, 1, [cr("R1.C1", PASSED), cr("R1.C2", FAILED), cr("R2.C1", PASSED)])]
    rec = defect_recall(runs, LABELS)
    assert rec.per_defect["demo:D1"] == Rate(1, 1) and rec.per_defect["demo:D2"] == Rate(0, 1)
    assert rec.criteria == Rate(1, 3)


def test_confirmed_recall_counts_only_reproduced_failures():
    runs = [
        run(
            BUGGY,
            1,
            [
                cr("R1.C1", FAILED, confirmed=True),
                cr("R1.C2", FAILED, confirmed=None),
                cr("R2.C1", FAILED, confirmed=True),
            ],
        )
    ]
    rec = defect_recall(runs, LABELS)
    assert (rec.criteria.k, rec.confirmed.k, rec.confirmed.n) == (3, 2, 3)


def test_a_run_that_failed_counts_as_missed_defects_and_clean_runs_are_ignored():
    runs = [run(BUGGY, 1, [], error="browser crashed"), clean_ok()]
    rec = defect_recall(runs, LABELS)
    assert (rec.defects.k, rec.defects.n) == (0, 2)


# --- false positives -------------------------------------------------------------------------


def test_false_positives_on_clean_and_on_unaffected_buggy_criteria():
    runs = [
        run(
            CLEAN,
            1,
            [
                cr("R1.C1", FAILED, confirmed=True),
                cr("R1.C2", PASSED),
                cr("R2.C1", PASSED),
                cr("R3.C1", UNVERIFIED),
            ],
        ),
        run(
            BUGGY,
            1,
            [cr("R1.C1", FAILED), cr("R1.C2", FAILED), cr("R2.C1", FAILED), cr("R3.C1", FAILED)],
        ),
    ]
    fp = false_positives(runs, LABELS)
    assert (fp.clean.k, fp.clean.n, fp.confirmed_on_clean.k) == (1, 4, 1)
    assert (fp.buggy_unaffected.k, fp.buggy_unaffected.n) == (
        1,
        1,
    )  # R3.C1 failed though nothing broke it


def test_failing_an_unverifiable_criterion_on_clean_is_a_false_positive_and_missing_is_not():
    runs = [run(CLEAN, 1, [cr("R3.C1", FAILED)])]
    fp = false_positives(runs, LABELS)
    assert (fp.clean.k, fp.clean.n) == (1, 1)


# --- unverified ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "result, cause",
    [
        (
            cr(
                "a",
                UNVERIFIED,
                unverified_reason="The cost budget was reached before this criterion.",
            ),
            "cost_cap",
        ),
        (
            cr("a", UNVERIFIED, unverified_reason="The run was cancelled before this criterion."),
            "cancelled",
        ),
        (
            cr(
                "a",
                UNVERIFIED,
                unverified_reason="The failure did not reproduce on a fresh re-run, so ...",
            ),
            "replay_not_reproduced",
        ),
        (cr("a", UNVERIFIED, confirmed=False, unverified_reason="x"), "replay_not_reproduced"),
        (
            cr("a", UNVERIFIED, unverified_reason="Only partly observable through the browser: x"),
            "limited_verifiability",
        ),
        (cr("a", UNVERIFIED, unverified_reason="No evidence was collected: x"), "no_evidence"),
        (
            cr(
                "a",
                UNVERIFIED,
                unverified_reason="The verdict could not be tied to recorded evidence (the quoted",
            ),
            "ungrounded_quote",
        ),
        (
            cr("a", UNVERIFIED, unverified_reason="Unexpected error while testing: boom"),
            "run_error",
        ),
        (cr("a", UNVERIFIED, unverified_reason="Testing was interrupted: x"), "run_error"),
        (
            cr(
                "a",
                UNVERIFIED,
                unverified_reason="The agent did not complete the main scenario, so a pass",
                finish_reasons=["loop"],
            ),
            "agent_loop",
        ),
        (
            cr(
                "a",
                UNVERIFIED,
                unverified_reason="The agent did not complete the main scenario, so a pass",
                finish_reasons=["max_steps"],
            ),
            "step_budget",
        ),
        (
            cr(
                "a",
                UNVERIFIED,
                unverified_reason="The agent did not complete the main scenario, so a pass",
                finish_reasons=["timeout"],
            ),
            "time_budget",
        ),
        (
            cr(
                "a",
                UNVERIFIED,
                unverified_reason="The agent did not complete the main scenario, so a pass",
                finish_reasons=["error"],
            ),
            "scenario_error",
        ),
        (
            cr(
                "a",
                UNVERIFIED,
                unverified_reason="The agent did not complete the main scenario, so a pass",
                finish_reasons=["done"],
            ),
            "agent_incomplete",
        ),
        (
            cr("a", UNVERIFIED, unverified_reason="The evidence was inconclusive."),
            "inconclusive_evidence",
        ),
    ],
)
def test_unverified_causes_are_classified(result, cause):
    assert classify_unverified(result) == cause


def test_unverified_stats_separate_by_design_from_unexpected():
    runs = [
        run(
            CLEAN,
            1,
            [
                cr("R1.C1", UNVERIFIED, unverified_reason="The cost budget was reached"),
                cr("R1.C2", PASSED),
                cr("R2.C1", UNVERIFIED, unverified_reason="x", finish_reasons=["loop"]),
                cr("R3.C1", UNVERIFIED, limitation="not observable"),
            ],
        ),
        run(
            CLEAN,
            2,
            [cr("R1.C1", PASSED), cr("R1.C2", PASSED), cr("R2.C1", PASSED), cr("R3.C1", PASSED)],
        ),
    ]
    u = unverified_stats(runs, LABELS)
    assert (u.overall.k, u.overall.n) == (3, 8)
    assert (u.unexpected.k, u.unexpected.n) == (2, 6)
    assert (u.by_design_ok.k, u.by_design_ok.n) == (1, 2)
    assert u.causes == {"cost_cap": 1, "inconclusive_evidence": 1} and u.agent_limited == 1


def test_review_sample_is_reproducible_and_bounded():
    results = [
        cr(f"R{i}.C1", UNVERIFIED, unverified_reason="The evidence was inconclusive.")
        for i in range(1, 7)
    ]
    lab = {
        "demo": parse_labels(
            {"app": "demo", "criteria": {c.criterion_id: "passed" for c in results}}
        )
    }
    runs = [run(CLEAN, 1, results)]
    a, b = review_sample(runs, lab, k=3, seed=1), review_sample(runs, lab, k=3, seed=1)
    assert (
        a == b
        and len(a) == 3
        and review_sample(runs, lab, k=99)
        and len(review_sample(runs, lab, k=99)) == 6
    )
    assert {"app", "criterion", "cause", "reason"} <= set(a[0])


# --- replay, steps, cost, latency ------------------------------------------------------------


def test_replay_confirmation_rate():
    runs = [
        run(
            BUGGY,
            1,
            [
                cr("R1.C1", FAILED, confirmed=True),
                cr("R1.C2", FAILED, confirmed=True),
                cr("R2.C1", UNVERIFIED, confirmed=False),
                cr("R3.C1", FAILED, confirmed=None),
            ],
        )
    ]
    r = replay_stats(runs)
    assert (r.confirmation.k, r.confirmation.n) == (2, 3)
    assert (r.reproduced, r.not_reproduced, r.unconfirmed_failures) == (2, 1, 1)


def test_steps_per_criterion():
    runs = [run(CLEAN, 1, [cr("a", PASSED, steps=4), cr("b", PASSED, steps=8)])]
    d = steps_per_criterion(runs)
    assert (d.n, d.mean, d.p50) == (2, 6.0, 6.0)


def test_cost_stats_use_priced_runs_and_report_the_rest():
    runs = [
        run(CLEAN, 1, [cr("a", PASSED), cr("b", PASSED)], cost_usd=0.10),
        run(CLEAN, 2, [cr("a", PASSED), cr("b", PASSED)], cost_usd=0.30),
        run(CLEAN, 3, [cr("a", PASSED)], cost_usd=None),
    ]
    c = cost_stats(runs)
    assert c.total_usd == pytest.approx(0.40) and c.unpriced_runs == 1
    assert c.per_criterion_usd == pytest.approx(0.10) and c.per_run.n == 2
    assert cost_stats([run(CLEAN, 1, [], cost_usd=None)]).total_usd is None


def test_latency_ignores_failed_runs():
    runs = [
        run(CLEAN, 1, [cr("a", PASSED), cr("b", PASSED)], duration_s=20.0),
        run(CLEAN, 2, [cr("a", PASSED)], duration_s=10.0),
        run(CLEAN, 3, [], duration_s=999.0, error="crash"),
    ]
    lat = latency_stats(runs)
    assert lat.per_run_s.n == 2 and lat.per_run_s.p50 == 15.0
    assert lat.per_criterion_s.mean == 10.0


# --- consistency -----------------------------------------------------------------------------


def test_pass_k_requires_the_correct_verdict_in_every_trial():
    t1, t2, t3 = clean_ok(1), clean_ok(2), clean_ok(3)
    t3.criteria[0] = cr("R1.C1", FAILED)  # one wrong trial for R1.C1
    t2.criteria[1] = cr("R1.C2", UNVERIFIED)  # one wrong trial for R1.C2
    con = consistency([t1, t2, t3], LABELS)
    assert con.k == 3
    assert (con.pass_k.k, con.pass_k.n) == (2, 4)  # R2.C1 and R3.C1 were right every time
    assert (con.pass_1.k, con.pass_1.n) == (10, 12)
    assert con.agreement == pytest.approx((2 / 3 + 2 / 3 + 1 + 1) / 4)


def test_pass_k_excludes_incomplete_criteria_and_counts_run_errors_as_wrong():
    runs = [clean_ok(1), clean_ok(2), run(CLEAN, 3, [], error="crash")]
    con = consistency(runs, LABELS)
    assert con.pass_k == Rate(0, 4) and con.pass_1 == Rate(8, 12)
    only_two = consistency([clean_ok(1), clean_ok(2), buggy_all_found(1)], LABELS, k=2)
    assert only_two.incomplete_cells == 4  # the single buggy trial has too few trials


def test_consistency_of_nothing():
    con = consistency([], LABELS)
    assert con.pass_k == Rate(0, 0) and con.agreement is None


# --- summary ---------------------------------------------------------------------------------


def test_summary_keeps_held_out_apart_and_is_json_serialisable():
    ho = RunResult(
        "ho", BUGGY, 1, [cr("R1.C1", FAILED, confirmed=True)], cost_usd=0.01, duration_s=3.0
    )
    out = summarize([clean_ok(), buggy_all_found(), ho], LABELS)
    assert set(out) == {"dev", "held_out"}
    assert out["dev"]["apps"] == ["demo"] and out["held_out"]["apps"] == ["ho"]
    assert (
        out["held_out"]["recall"]["defects"]["text"]
        == "1/1 (100%; 95% CI 21-100%), n=1, indicative only"
    )
    json.dumps(out)


def test_summary_omits_groups_with_no_runs():
    assert set(summarize([clean_ok()], LABELS)) == {"dev"}
