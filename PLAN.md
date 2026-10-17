# SpecPilot — Build Plan

> **SpecPilot** is an autonomous QA agent. Give it a live web application and its product
> requirements (PRD); it plans and runs normal, negative and edge-case tests in a real browser and
> reports **passed / failed / unverified** for every requirement, with reproducible evidence.

Hackathon: *CDF Agentic QA — Autonomous Specification-Driven QA Testing*.

**Design principle:** fully app-agnostic. No app-specific selectors, scripts or answer keys. The PRD is
the source of truth, the running app is the evidence, and target source code (if supplied) is context only.

**Guardrails:** use only synthetic data. Do not submit secrets, run denial-of-service tests or probe
infrastructure outside the supplied app. SpecPilot enforces a navigation origin allow-list.

---

## 1. How it works

```text
PRD + URL ─▶ 1 Spec parser ─▶ 2 Scenario planner ─▶ 3 Browser agent ─▶ 4 Verifier ─▶ 5 Audit report
             requirements      normal / negative /    observe→act loop    expected vs     passed / failed /
             + criteria with   edge scenarios         on real Chromium    observed        unverified + evidence
             verbatim excerpt                                             + replay        + repro + cost
```

1. **Spec parser** – extracts testable criteria, each with a verbatim PRD excerpt (checked against the
   PRD text to catch invented requirements), priority, and a `direct`/`limited` verifiability flag.
2. **Scenario planner** – per criterion: happy path, negative and boundary scenarios.
3. **Browser agent** – observe → decide → act on a real browser (DOM scan with element refs,
   screenshots on demand), with step/time budgets, loop detection and recovery.
4. **Verifier** – compares expected vs observed; failures are re-run to confirm (cuts false positives);
   anything that could not be checked is `unverified` with a reason, never guessed.
5. **Audit report** – requirement-level results, bug evidence, reproduction steps, cost breakdown (JSON/MD/HTML).

## 2. Mapping to the judging rubric

| Rubric item (weight) | What we build for it |
|---|---|
| Accuracy & defect detection (30%) | Verbatim-grounded criteria; negative/boundary scenarios; replay-confirmed failures |
| Verification rigor (25%) | Explicit expected vs observed; three-state verdicts; `unverified` with reasons; no vacuous passes |
| Cost efficiency (20%) | Per-stage model routing, prompt caching, vision only on demand, step budgets, token/cost ledger |
| Autonomous resilience (15%) | Loop detection, retry/replan, stability waits, per-criterion isolation, partial results on failure |
| Evidence & actionability (10%) | Screenshots, step logs, console/network errors, copy-paste reproduction steps |

## 3. Tech stack

Python 3.11+, Pydantic v2, Anthropic SDK (forced tool use for structured output), Playwright (Chromium),
Typer + Rich CLI, file-based run store (plain JSON), Jinja2 reports, FastAPI + SSE, React + TypeScript + Vite + Tailwind
dashboard, pytest/ruff/mypy/Vitest, Docker + GitHub Actions.

## 4. Repository layout (mirrors the participant package)

```text
README.md            # architecture, environment requirements, run commands, known limitations
PLAN.md
test-website/        # DemoBank, organizer-provided target app (PRD.md, setup)
agent/               # SpecPilot source, setup scripts, tests, .env.example
```

## 5. Five-day plan (one commit-day per folder)

| Day | Theme | Deliverables |
|---|---|---|
| 1 | Foundation + spec understanding | Repo scaffold, config, schemas, LLM layer (Anthropic + mock, usage tracking, model routing, caching), PRD parser with excerpt grounding, `parse-spec` CLI, tests, CI-ready tooling, `test-website/` from kit |
| 2 | Browser execution + resilience | Playwright session, DOM observation, action executor, origin guard, evidence capture, loop detection, budgets, `explore` CLI, fixture-site tests |
| 3 | Planning, verification, reporting | Scenario planner, verifier + replay confirmation, passed/failed/unverified model, run store, audit report (JSON/MD/HTML) with repro steps and cost breakdown, `run` CLI |
| 4 | API + dashboard | FastAPI run API with SSE progress, React dashboard (live run, results, evidence viewer), API tests |
| 5 | Ship | DemoBank runner scripts, hardening (secret redaction, retries), Docker, GitHub Actions, final architecture README (env requirements, run commands, known limitations), demo video script, audit report + cost exports, submission checklist |

## 6. Submission checklist

- [ ] Repo made **public** (private until then) with agent source, setup scripts, architecture README
- [ ] 3–5 minute video of a complete real run (not a mock)
- [ ] QA audit report: requirement-level results, bug evidence, reproduction steps
- [ ] Cost breakdown
- [ ] Only synthetic data; no secrets committed

## 7. Known constraints

- Real-LLM behavior and cost numbers must be produced with a real `ANTHROPIC_API_KEY`; automated tests
  use a scripted mock LLM and a local fixture site.
- Black-box by default: source code of the target is never required.
