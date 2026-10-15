# SpecPilot

**SpecPilot** is an autonomous QA agent. Give it a live web application and its written product
requirements (PRD); it interprets the PRD, plans normal, negative and boundary scenarios, drives a
real browser, and reports **passed / failed / unverified** for every requirement, with evidence.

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
python -m venv .venv && source .venv/bin/activate
make install
cp .env.example .env          # add your ANTHROPIC_API_KEY
specpilot parse-spec ../test-website/PRD.md
```

More documentation arrives with each development day; the final architecture README replaces this file.
