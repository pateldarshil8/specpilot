from __future__ import annotations

from specpilot.schemas import Action, ActionKind, AgentDecision, Observation


def find(obs: Observation, name: str) -> str:
    """Ref of the first element whose accessible name contains ``name``."""
    for el in obs.elements:
        if name.lower() in el.name.lower():
            return el.ref
    raise AssertionError(f"no element named {name!r}; have {[e.name for e in obs.elements]}")


def decision(kind: ActionKind, thought: str = "t", **kw: object) -> dict:
    return AgentDecision(thought=thought, action=Action(kind=kind, **kw)).model_dump(mode="json")  # type: ignore[arg-type]


def ref_in(prompt: str, name: str) -> str:
    """Ref of the element line ``[eN] ... "name"`` inside a rendered agent prompt."""
    import re

    match = re.search(r'\[(e\d+)\][^\n]*"' + re.escape(name) + '"', prompt)
    assert match, f"{name!r} not in prompt"
    return match.group(1)
