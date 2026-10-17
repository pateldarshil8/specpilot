from datetime import UTC, datetime

import pytest

from specpilot.audit.store import RunStore, safe_name
from specpilot.llm.usage import Usage, UsageTracker
from specpilot.report.builder import build_report
from specpilot.report.render import to_html, to_markdown, write_all
from specpilot.schemas import (
    Criterion,
    CriterionVerdict,
    ParsedSpec,
    Priority,
    Requirement,
    Severity,
    Verdict,
)


def verdict(cid: str, outcome: Verdict, priority=Priority.MEDIUM, **kw) -> CriterionVerdict:
    return CriterionVerdict(
        criterion_id=cid,
        requirement_id=cid.split(".")[0],
        statement=f"statement {cid}",
        expected="exp",
        priority=priority,
        verdict=outcome,
        **kw,
    )


def spec() -> ParsedSpec:
    def c(cid, rid):
        return Criterion(id=cid, requirement_id=rid, statement="s", expected_outcome="e")

    return ParsedSpec(
        title="Shop",
        out_of_scope=["Signup"],
        requirements=[
            Requirement(id="R1", title="Cart", criteria=[c("R1.C1", "R1"), c("R1.C2", "R1")]),
            Requirement(id="R2", title="Pay", criteria=[c("R2.C1", "R2")]),
        ],
    )


def report(verdicts):
    usage = UsageTracker()
    usage.record("agent", "claude-sonnet-5-5", Usage(1000, 100, calls=3))
    return build_report(
        run_id="r1",
        target_url="http://app.test",
        spec=spec(),
        verdicts=verdicts,
        started_at=datetime(2026, 10, 15, tzinfo=UTC),
        usage=usage,
        notes=["Budget note"],
    )


def sample():
    return [
        verdict("R2.C1", Verdict.UNVERIFIED, unverified_reason="Login wall"),
        verdict(
            "R1.C2",
            Verdict.FAILED,
            Priority.HIGH,
            severity=Severity.HIGH,
            defect_title="Wrong total",
            observed="Total shows $9",
            observed_quote="Total: $9",
            repro_steps=["Open x", "Click y"],
            confirmed=True,
            evidence_screenshots=["R1.C2-s1/step-001.jpg"],
        ),
        verdict("R1.C1", Verdict.PASSED, Priority.LOW),
    ]


def test_verdicts_follow_the_order_of_the_spec_and_counts_add_up():
    r = report(sample())
    assert [v.criterion_id for v in r.verdicts] == ["R1.C1", "R1.C2", "R2.C1"]
    assert (r.count(Verdict.PASSED), r.count(Verdict.FAILED), r.count(Verdict.UNVERIFIED)) == (
        1,
        1,
        1,
    )
    assert r.cost.total_calls == 3 and r.cost.total_usd is not None


def test_pass_rate_is_priority_weighted_and_ignores_unverified():
    r = report(sample())
    assert r.pass_rate == 1 / (1 + 3)  # passed LOW (1) of decided LOW(1)+HIGH(3)
    assert r.coverage == pytest.approx(2 / 3)
    assert report([verdict("R1.C1", Verdict.UNVERIFIED)]).pass_rate is None


def test_markdown_has_every_section_and_the_repro_steps():
    md = to_markdown(report(sample()))
    for heading in (
        "## Requirement-level results",
        "## Defects (1)",
        "## Unverified (1)",
        "## Out of scope",
        "## Cost breakdown",
    ):
        assert heading in md
    assert "Wrong total" in md and "1. Open x" in md and "2. Click y" in md
    assert "reproduced on a fresh re-run" in md and "Login wall" in md and "> Budget note" in md


def test_html_escapes_untrusted_text_and_embeds_failure_screenshots(tmp_path):
    shot = tmp_path / "R1.C2-s1" / "step-001.jpg"
    shot.parent.mkdir()
    shot.write_bytes(b"\xff\xd8\xff fake jpeg")
    v = sample()
    v[1].defect_title = "<script>alert(1)</script>"
    html = to_html(report(v), tmp_path)
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html
    assert "data:image/jpeg;base64," in html and "Total shows $9" in html


def test_html_works_without_a_run_directory():
    assert "Defects (1)" in to_html(report(sample()))


def test_write_all_and_store_round_trip(tmp_path):
    r = report(sample())
    store = RunStore(tmp_path)
    store.save_report(r)
    store.save_verdict(r.verdicts[1])
    store.save_spec(spec())
    assert store.load_report() == r and store.load_verdict("R1.C2") == r.verdicts[1]
    assert store.load_spec().title == "Shop" and store.load_verdict("nope") is None
    paths = write_all(r, tmp_path)
    assert paths["html"].exists() and "Shop" in paths["markdown"].read_text()


def test_store_ignores_corrupt_files_and_refuses_path_traversal(tmp_path):
    store = RunStore(tmp_path / "run")
    (tmp_path / "run" / "report.json").write_text("{not json")
    assert store.load_report() is None
    (tmp_path / "secret.txt").write_text("x")
    assert store.read_bytes("../secret.txt") is None
    assert safe_name("R1.C1/../x") == "R1.C1_.._x"
