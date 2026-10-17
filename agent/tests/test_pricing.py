import json

import pytest

from specpilot.llm.pricing import DEFAULT_PRICES, load_prices, spent_usd, summarize
from specpilot.llm.usage import Usage, UsageTracker


def tracker() -> UsageTracker:
    t = UsageTracker()
    t.record("agent", "claude-haiku-5-5", Usage(1_000_000, 100_000, 0, 0, calls=10))
    t.record("verify", "claude-sonnet-5-5", Usage(500_000, 50_000, 200_000, 100_000, calls=2))
    return t


def test_cost_is_computed_per_stage_and_model():
    cost = summarize(tracker(), criteria=2)
    by = {r.stage: r for r in cost.rows}
    assert by["agent"].usd == pytest.approx(0.10 + 0.05)  # 1M in * $0.10 + 0.1M out * $0.50
    # sonnet: 0.5M*2 + 0.05M*10 + 0.1M cache write*2.5 + 0.2M cache read*0.10 (USD per MTok)
    assert by["verify"].usd == pytest.approx(1.0 + 0.5 + 0.25 + 0.02)
    assert cost.total_usd == pytest.approx(0.15 + 1.77)
    assert cost.total_calls == 12 and cost.per_criterion_usd == pytest.approx(cost.total_usd / 2)


def test_unknown_model_leaves_total_unpriced_instead_of_guessing():
    t = tracker()
    t.record("agent", "some-other-model", Usage(10, 10, calls=1))
    cost = summarize(t)
    assert cost.total_usd is None and cost.unpriced_models == ["some-other-model"]
    assert [r.usd for r in cost.rows if r.model == "some-other-model"] == [None]
    assert spent_usd(t) > 0  # the budget guard still counts what it can price


def test_dated_model_snapshots_use_the_base_price():
    t = UsageTracker()
    t.record("agent", "claude-sonnet-5-5-20261001", Usage(1_000_000, 0, calls=1))
    assert summarize(t).total_usd == pytest.approx(DEFAULT_PRICES["claude-sonnet-5-5"]["input"])


def test_price_file_overrides_and_extends(tmp_path):
    path = tmp_path / "p.json"
    path.write_text(json.dumps({"my-model": {"input": 1, "output": 2}}))
    prices = load_prices(str(path))
    assert prices["my-model"] == {
        "input": 1.0,
        "output": 2.0,
        "cache_write": 1.0,
        "cache_read": 1.0,
    }
    assert "claude-sonnet-5-5" in prices
    t = UsageTracker()
    t.record("agent", "my-model", Usage(1_000_000, 1_000_000, calls=1))
    assert summarize(t, prices).total_usd == pytest.approx(3.0)
