# SpecPilot

**SpecPilot** is an autonomous QA agent. Give it a live web application and its written product
requirements (PRD); it interprets the PRD, plans normal, negative and boundary scenarios, drives a
real browser, and reports **passed / failed / unverified** for every requirement, with evidence,
reproduction steps and a cost breakdown.

> Status: under active development for the CDF Agentic QA Hackathon. See [PLAN.md](PLAN.md).

## Repository layout

```text
README.md
PLAN.md
test-website/      # DemoBank, the application under test (organizer-provided)
agent/             # SpecPilot, the autonomous QA agent (this project)
```

## Quick start

```bash
cd agent
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
playwright install chromium
cp .env.example .env          # add your ANTHROPIC_API_KEY
```

```bash
# 1. See how the PRD is understood
specpilot parse-spec ../test-website/PRD.md

# 2. Full audit of a running app against its PRD
specpilot run http://localhost:3000 --spec ../test-website/PRD.md --out runs/demo

# 3. Re-render a report, or resume an interrupted run
specpilot report runs/demo
specpilot run http://localhost:3000 --spec ../test-website/PRD.md --out runs/demo --resume
```

Useful options: `--only R1,R3.C2`, `--limit 5`, `--max-cost 2` (USD), `--no-replay`, `--headed`.

## Dashboard and API

```bash
cd agent
make web-install web-build     # once: installs and builds the React dashboard (needs Node 20+)
specpilot serve                # http://127.0.0.1:8000
```

Paste a PRD and a URL, start an audit, and watch the verdict tape fill in while the agent works.
Each failed criterion shows what was expected, what was observed, reproduction steps and
screenshots; the Cost tab breaks spend down by stage and model. Runs can be cancelled, and finished
runs stay available after a restart. For dashboard development run `make web-dev` next to
`specpilot serve`.

The same features are available as a JSON API (interactive docs at `/docs`): `POST /api/runs`,
`GET /api/runs/{id}`, `GET /api/runs/{id}/events` (server-sent events), `POST /api/runs/{id}/cancel`,
and `GET /api/runs/{id}/report.html|md|json`. The API has no authentication; keep it on
`127.0.0.1` (the default).

## How a verdict is reached

1. **Parse** the PRD into criteria, each tied to verbatim PRD wording.
2. **Plan** normal / negative / boundary scenarios, only where the PRD states a rule.
3. **Execute** each scenario in a fresh browser context (observe, act, repeat) with step and time budgets.
4. **Verify**: a reviewer compares expected vs observed and must quote evidence that is mechanically
   checked against what the browser recorded. Otherwise the result is *unverified*.
5. **Confirm**: failures are re-run in a clean browser; a defect that does not reproduce is not reported as one.
6. **Report**: `report.html`, `report.md`, `report.json`, with reproduction steps, screenshots and cost per stage and model.

Everything a run produces is plain files in the run directory (`verdicts/`, per-scenario evidence, reports).
More documentation arrives with each development day; the final architecture README replaces this file.
