from specpilot.llm.usage import Usage, UsageTracker


def test_tracker_aggregates_by_stage_and_model():
    t = UsageTracker()
    t.record("agent", "small", Usage(100, 10, calls=1))
    t.record("agent", "small", Usage(200, 20, 50, 5, calls=1))
    t.record("verify", "big", Usage(300, 30, calls=1))
    t.record("", "big", Usage(1, 1, calls=1))  # unlabeled calls are not lost

    assert t.by_stage()["agent"] == Usage(300, 30, 50, 5, 2)
    assert set(t.by_stage()) == {"agent", "verify", "other"}
    total = t.total()
    assert (total.input_tokens, total.output_tokens, total.calls) == (601, 61, 4)
    assert [(r.stage, r.model) for r in t.rows()] == [
        ("agent", "small"),
        ("other", "big"),
        ("verify", "big"),
    ]


def test_rows_are_snapshots_not_live_views():
    t = UsageTracker()
    t.record("agent", "m", Usage(10, 1, calls=1))
    row = t.rows()[0]
    t.record("agent", "m", Usage(10, 1, calls=1))
    assert row.usage.input_tokens == 10
