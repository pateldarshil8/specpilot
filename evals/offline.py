"""A scripted stand-in for the model, so the benchmark harness can run with no API key.

It never looks at the page. The "agent" opens the app and says it is done; the "verifier" then
answers from the ground-truth labels (profile ``perfect``) or always says ``passed`` for anything
checkable (profile ``blind``). That makes it a test of the plumbing (browser, scoring, replay,
cost cap, result files), never a measure of accuracy: results written in offline mode say so, and
their numbers must not be quoted as SpecPilot's accuracy.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from evals.scoring import FAILED, PASSED, AppLabels
from specpilot.llm.base import LLMError, T
from specpilot.llm.usage import Usage, UsageTracker
from specpilot.schemas import Action, ActionKind, AgentDecision, ParsedSpec, Severity, Verdict
from specpilot.verify.verifier import RawVerdict

MODEL = "offline-scripted"
PROFILES = ("perfect", "blind")
# Nominal token counts per call, so cost and cap logic have something to count.
TOKENS_PER_CALL = (1000, 100)
# A made-up price table for the offline model (USD per million tokens); never a real price.
OFFLINE_PRICES = {MODEL: {"input": 2.0, "output": 10.0}}


class ScriptedLLM:
    name = MODEL

    def __init__(self, spec: ParsedSpec, labels: AppLabels, version: str, profile: str = "perfect"):
        if profile not in PROFILES:
            raise ValueError(f"unknown offline profile {profile!r}; choose from {PROFILES}")
        self.title = spec.title
        self.labels = labels
        self.version = version
        self.profile = profile
        self.usage = UsageTracker()

    def complete_json(
        self,
        *,
        system: str,
        user: str,
        schema: type[T],
        images: Sequence[bytes] | None = None,
        max_tokens: int | None = None,
        stage: str = "",
        model: str | None = None,
    ) -> T:
        name = schema.__name__
        if name == "RawPlans":
            # Not answering makes the planner fall back to one default scenario per criterion.
            raise LLMError("offline model: no plan, use the default scenarios")
        tokens_in, tokens_out = TOKENS_PER_CALL
        self.usage.record(stage, model or MODEL, Usage(tokens_in, tokens_out, calls=1))
        if name == "AgentDecision":
            answer: object = AgentDecision(
                thought="Offline model: nothing to do but report.",
                action=Action(
                    kind=ActionKind.DONE, completed=True, summary=f"Opened {self.title}."
                ),
            )
        elif name == "RawVerdict":
            answer = self._verdict(user)
        else:
            raise LLMError(f"offline model cannot answer {name}")
        assert isinstance(answer, schema)
        return answer

    def _verdict(self, user: str) -> RawVerdict:
        match = re.search(r"## Criterion (\S+)", user)
        if not match:
            raise LLMError("offline model: no criterion id in the prompt")
        cid = match.group(1)
        expected = self.labels.expected(self.version, cid)
        if self.profile == "blind" and expected == FAILED:
            expected = PASSED
        base = {"confidence": 0.9, "observed_quote": self.title, "observed": "Offline model."}
        if expected == FAILED:
            return RawVerdict(
                verdict=Verdict.FAILED,
                severity=Severity.MEDIUM,
                defect_title=f"Offline: {cid} does not behave as specified",
                **base,
            )
        if expected == PASSED:
            return RawVerdict(verdict=Verdict.PASSED, **base)
        return RawVerdict(
            verdict=Verdict.UNVERIFIED,
            unverified_reason="Not observable through the browser.",
            **base,
        )
