import pytest

from specpilot.llm import MockLLM
from specpilot.schemas import Priority
from specpilot.spec import SpecParseError, SpecParser
from specpilot.spec.parser import (
    MAX_CRITERIA,
    MAX_SPEC_CHARS,
    RawCriterion,
    RawRequirement,
    RawSpec,
    detect_format,
)


def parse(raw: RawSpec, text: str = "- some spec"):
    return SpecParser(MockLLM({"RawSpec": [raw]})).parse(text)


def crit(statement: str, outcome: str = "it works", **kw) -> RawCriterion:
    return RawCriterion(statement=statement, expected_outcome=outcome, **kw)


def test_assigns_stable_ids_and_inherits_priority():
    spec = parse(
        RawSpec(
            title="Shop",
            requirements=[
                RawRequirement(
                    title="Cart",
                    priority=Priority.HIGH,
                    criteria=[crit("Add an item"), crit("Remove an item", priority=Priority.LOW)],
                ),
                RawRequirement(title="Checkout", criteria=[crit("Pay")]),
            ],
        )
    )
    assert spec.title == "Shop"
    assert [r.id for r in spec.requirements] == ["R1", "R2"]
    assert [c.id for c in spec.all_criteria()] == ["R1.C1", "R1.C2", "R2.C1"]
    assert spec.all_criteria()[0].priority is Priority.HIGH  # inherited
    assert spec.all_criteria()[1].priority is Priority.LOW  # explicit
    assert all(c.requirement_id == c.id.split(".")[0] for c in spec.all_criteria())


def test_excerpts_are_checked_against_the_prd_text():
    text = "## Transfers\n- The amount must not exceed the **source** account's available balance."
    spec = parse(
        RawSpec(
            requirements=[
                RawRequirement(
                    title="Transfers",
                    criteria=[
                        crit(
                            "Over-balance transfer rejected",
                            source_excerpt=(
                                "The amount must not exceed the source account's available balance."
                            ),
                        ),
                        crit(
                            "Invented rule", source_excerpt="Transfers over $10,000 need approval."
                        ),
                        crit("No excerpt at all"),
                    ],
                )
            ]
        ),
        text,
    )
    grounded, invented, missing = spec.all_criteria()
    assert grounded.excerpt_verified is True  # survives markdown emphasis and quote styles
    assert invented.excerpt_verified is False
    assert missing.excerpt_verified is False


def test_limited_verifiability_and_out_of_scope_are_kept():
    spec = parse(
        RawSpec(
            out_of_scope=["Signup", " ", "Loans"],
            requirements=[
                RawRequirement(
                    title="Safety",
                    criteria=[
                        crit(
                            "Never contacts an external bank",
                            verifiability="limited",
                            verifiability_note="Only browser-visible network requests can be seen.",
                        )
                    ],
                )
            ],
        )
    )
    only = spec.all_criteria()[0]
    assert only.verifiability == "limited" and "network" in only.verifiability_note
    assert spec.out_of_scope == ["Signup", "Loans"]


def test_requirement_without_criteria_gets_a_synthesised_one():
    spec = parse(
        RawSpec(requirements=[RawRequirement(title="Search", description="Users can search")])
    )
    only = spec.all_criteria()[0]
    assert only.statement == "Search" and only.expected_outcome == "Users can search"


def test_duplicates_and_blank_criteria_are_dropped():
    spec = parse(
        RawSpec(
            requirements=[
                RawRequirement(
                    title="A",
                    criteria=[
                        crit("Log in"),
                        crit("  log   IN "),
                        crit(""),
                        crit("Log out", outcome=" "),
                    ],
                )
            ]
        )
    )
    assert [c.statement for c in spec.all_criteria()] == ["Log in"]


def test_requirements_left_empty_are_removed_and_ids_stay_contiguous():
    spec = parse(
        RawSpec(
            requirements=[
                RawRequirement(title="", criteria=[]),
                RawRequirement(title="Real", criteria=[crit("Do it")]),
            ]
        )
    )
    assert [r.id for r in spec.requirements] == ["R1"]


def test_criteria_are_capped_and_the_summary_says_so():
    many = [crit(f"criterion {i}") for i in range(MAX_CRITERIA + 5)]
    spec = parse(RawSpec(requirements=[RawRequirement(title="Big", criteria=many)]))
    assert len(spec.all_criteria()) == MAX_CRITERIA
    assert f"first {MAX_CRITERIA}" in spec.summary


def test_preconditions_are_cleaned():
    spec = parse(
        RawSpec(
            requirements=[
                RawRequirement(
                    title="Cart",
                    criteria=[crit("Checkout", preconditions=[" cart not empty ", ""])],
                )
            ]
        )
    )
    assert spec.all_criteria()[0].preconditions == ["cart not empty"]


def test_empty_overlong_and_unusable_specs_are_rejected():
    with pytest.raises(SpecParseError, match="empty"):
        SpecParser(MockLLM()).parse("   \n ")
    with pytest.raises(SpecParseError, match="too long"):
        SpecParser(MockLLM()).parse("x" * (MAX_SPEC_CHARS + 1))
    with pytest.raises(SpecParseError, match="No testable criteria"):
        parse(RawSpec(requirements=[]))


def test_prompt_contains_the_specification_and_the_call_is_labelled():
    raw = RawSpec(requirements=[RawRequirement(title="x", criteria=[crit("y")])])
    llm = MockLLM({"RawSpec": [raw]})
    SpecParser(llm, model="planner-model").parse("Users can reset their password")
    call = llm.calls[0]
    assert "Users can reset their password" in call.user
    assert (call.stage, call.model) == ("spec", "planner-model")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Feature: Login\nScenario: ok\nGiven a user\nWhen they log in\nThen home", "gherkin"),
        ("As a shopper, I want to save items so that I can buy later", "user_story"),
        ("# Cart\n- Users can add items\n- Users can remove items", "markdown"),
        ("The cart should update when items are added.", "free_text"),
    ],
)
def test_detect_format(text, expected):
    assert detect_format(text) == expected
