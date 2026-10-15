from specpilot.schemas import Criterion, ParsedSpec, Priority, Requirement


def _crit(cid: str, rid: str) -> Criterion:
    return Criterion(id=cid, requirement_id=rid, statement="a", expected_outcome="b")


def test_priority_weights_rank_high_above_low():
    assert Priority.HIGH.weight > Priority.MEDIUM.weight > Priority.LOW.weight


def test_all_criteria_flattens_requirements():
    spec = ParsedSpec(
        requirements=[
            Requirement(
                id="R1", title="Cart", criteria=[_crit("R1.C1", "R1"), _crit("R1.C2", "R1")]
            ),
            Requirement(id="R2", title="Checkout", criteria=[_crit("R2.C1", "R2")]),
        ]
    )
    assert [c.id for c in spec.all_criteria()] == ["R1.C1", "R1.C2", "R2.C1"]


def test_criterion_defaults_are_conservative():
    c = _crit("R1.C1", "R1")
    assert c.verifiability == "direct" and c.source_excerpt == "" and c.preconditions == []


def test_models_round_trip_through_json():
    spec = ParsedSpec(title="X", source_format="markdown", out_of_scope=["Signup"])
    assert ParsedSpec.model_validate_json(spec.model_dump_json()) == spec
