# SpecPilot

SpecPilot is an autonomous QA agent. You give it the URL of a running web application and its
product requirements document (PRD). It reads the PRD, plans normal, negative and boundary
scenarios, drives a real browser through them, and reports every requirement as **passed**,
**failed** or **unverified**, with the evidence behind each verdict, steps to reproduce every defect
and an estimate of what the run cost.

It was first built for the Agentic QA Hackathon, with DemoBank as the example application under
test. Nothing in it is specific to DemoBank: there are no hard-coded selectors, scripts or expected
answers. The PRD is
the source of truth, the running application is the evidence, and the application's source code is
never read.

## Repository layout

```text
README.md
test-website/      DemoBank PRD and setup notes (the application under test)
agent/             SpecPilot
  specpilot/       the agent: spec parsing, planning, browser, verification, reports, API
  web/             dashboard (React + TypeScript)
  scripts/         setup and DemoBank runner scripts
  tests/           automated tests (scripted model, local fixture site, no network needed)
evals/             accuracy benchmark: apps with known defects, labels, scoring, runner, reports
.github/workflows/ CI
```

## How it works

```text
 PRD + URL
    |
    v
 1. Spec parser        criteria, each tied to a verbatim PRD excerpt
    |
    v
 2. Scenario planner   normal / negative / boundary scenarios per criterion
    |
    v
 3. Browser agent      observe -> decide -> act loop on real Chromium
    |
    v
 4. Verifier           expected vs observed, with evidence checks
    |
    v
 5. Replay             every failure is re-run in a fresh browser
    |
    v
 6. Report             report.html / report.md / report.json / cost.csv
```

1. **Spec parser.** The PRD becomes a list of testable criteria. Each carries a verbatim excerpt,
   which is checked against the PRD text, so an invented requirement is flagged. Behaviour that
   cannot be seen through a UI (for example "never connects to an external bank") is marked
   *limited* and can never be reported as passed.
2. **Scenario planner.** One batched model call plans up to three scenarios per criterion: the
   normal path first, then negative and boundary cases where the PRD states a rule to test.
3. **Browser agent.** For every scenario the agent starts a fresh browser context. Each step it is
   shown the visible text, the interactive elements (each with a short ref) and, optionally, a
   screenshot, and chooses one action: click, type, select, press a key, scroll, navigate, go back, wait,
   assert that text is (or is not) on the page, or finish. Step and time budgets, loop detection
   and an origin allow-list bound every scenario.
4. **Verifier.** A separate model call compares what the PRD expects with what was recorded. The
   verdict must quote the evidence, and the quote is mechanically checked against what the browser
   actually showed. A pass needs the main scenario to have completed; a missing or unmatched quote
   downgrades the result to *unverified*. With no evidence recorded, the model is not called at all.
5. **Replay.** A failure is re-run from scratch in a new browser context. If it reproduces it is
   marked confirmed; if the re-run passes, it is reported as *unverified* (possibly flaky, or an
   agent mistake) rather than as a defect.
6. **Report.** Requirement-level results, defects with expected and observed values, evidence quotes,
   screenshots, console errors, failed requests, numbered reproduction steps and the cost breakdown.

Two figures summarise a run: the **pass rate** over criteria that could be decided (weighted by
priority) and the **coverage**, the share of criteria that could be decided at all. Unverified
criteria are listed with the reason, never guessed.

## Environment requirements

| Need | Details |
|---|---|
| OS | macOS or Linux. On Windows use WSL or Docker. |
| Python | 3.11 or newer. |
| Browser | Chromium, installed by `playwright install chromium` (the setup script does this). |
| Model access | An Anthropic API key in `ANTHROPIC_API_KEY`. Provide your own; none is bundled. |
| Network | Outbound HTTPS to the Anthropic API, and access to the application under test. |
| Node.js | 22.12 or newer, only to build and develop the dashboard. The command line does not need it. |
| Docker | Optional, for the container image. |

## Setup

```bash
cd agent
scripts/setup.sh              # virtual environment, dependencies, Chromium, dashboard build
source .venv/bin/activate
# add your key to agent/.env:  ANTHROPIC_API_KEY=...
```

`SKIP_WEB=1 scripts/setup.sh` skips the dashboard and needs no Node. The manual equivalent:

```bash
cd agent
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
playwright install chromium
cp .env.example .env
make web-install web-build    # optional: dashboard
```

## Run commands

Audit DemoBank (the URL is provided by the organisers):

```bash
cd agent
scripts/run_demobank.sh https://<demobank-url>
```

That runs `specpilot run <url> --spec ../test-website/PRD.md`, prints the cost breakdown and tells
you where the report is. The underlying commands:

```bash
specpilot parse-spec ../test-website/PRD.md          # see how the PRD is understood
specpilot explore <url> --goal "open the first account"   # let the agent roam, with evidence
specpilot run <url> --spec ../test-website/PRD.md --out runs/demo
specpilot report runs/demo                           # re-render report.md / report.html
specpilot cost runs/demo --format csv                # cost by stage and model
specpilot serve                                      # dashboard and API on http://127.0.0.1:8000
```

Useful options for `run`: `--only R1,R3.C2` (criteria or requirements), `--limit 5`,
`--max-cost 2` (stop starting new criteria after about 2 USD), `--no-replay`, `--headed` (show the
browser), `--resume` (continue an interrupted run in the same `--out` directory) and
`--fail-on-defects` (exit 1 when any criterion fails, for CI use).

### Dashboard

`specpilot serve` opens a dashboard where you paste a PRD and a URL, start a run, and watch a verdict
tape fill in as each criterion is decided, with a live feed of the agent's actions and screenshots.
Failed criteria show expected and observed values, reproduction steps and screenshots. Runs can be
cancelled, and finished runs stay available after a restart. The same functions are exposed as a
JSON API (documentation at `/docs`); `GET /api/runs/{id}/events` streams progress as server-sent
events. During dashboard development run `make web-dev` next to `specpilot serve`.

### Docker

```bash
cd agent
cp .env.example .env          # add ANTHROPIC_API_KEY
docker compose up --build     # dashboard at http://localhost:8000
```

To audit an application running on your own machine from the container, use
`http://host.docker.internal:<port>` as the URL.

## Configuration

Everything is set through environment variables or `agent/.env` (see `agent/.env.example`).

| Variable | Default | Meaning |
|---|---|---|
| `ANTHROPIC_API_KEY` | none | API key. Required for real runs. |
| `SPECPILOT_LLM_MODEL` | see `.env.example` | Model used for every stage unless overridden. |
| `SPECPILOT_LLM_MODEL_AGENT` / `_PLANNER` / `_VERIFIER` | unset | Per-stage models, for example a cheaper one for the browser-driving agent. |
| `SPECPILOT_MAX_STEPS_PER_CRITERION` | 25 | Step budget for one scenario. |
| `SPECPILOT_CRITERION_TIMEOUT_S` | 240 | Time budget for one scenario. |
| `SPECPILOT_MAX_SCENARIOS_PER_CRITERION` | 3 | Normal plus negative or boundary scenarios per criterion. |
| `SPECPILOT_REPLAY_FAILURES` | true | Re-run failures to confirm them. |
| `SPECPILOT_MAX_COST_USD` | unset | Stop starting new criteria once estimated spend reaches this. |
| `SPECPILOT_USE_VISION` | true | Send a screenshot with each agent decision. |
| `SPECPILOT_ALLOWED_HOSTS` | unset | Extra hostnames the agent may visit (for example a login host). |
| `SPECPILOT_BROWSER_ARGS` | unset | Extra Chromium flags, such as `--no-sandbox` when running as root. |
| `SPECPILOT_RESET_COMMAND` | unset | Command run before every scenario to restore seed data (local targets only; for example `scripts/reset_demobank_db.sh`). |
| `SPECPILOT_PRICING_FILE` | unset | JSON file overriding the built-in price table. |
| `SPECPILOT_LLM_MAX_RETRIES` / `_TIMEOUT_S` | 4 / 120 | Retry and timeout policy for API calls. |

## Cost

Every model call is recorded with its stage, model and token counts (input, output, cache reads and
cache writes). The report converts these to USD using a price table in `llm/pricing.py`, shows the
total, the cost per criterion, and a table by stage and model, and writes the same table to
`cost.csv`. The figures are estimates from token usage, not an invoice.

How the agent keeps the cost down:

- one batched planning call for up to eight criteria instead of one call each;
- prompt caching on the long, repeated system prompts;
- a text-first observation, with screenshots as a supplement and capped at two for the verifier;
- step and time budgets, loop detection, and skipping the remaining scenarios of a criterion when
  its main path is blocked;
- per-stage model routing, and a hard spending limit with `--max-cost`;
- no model call at all for a criterion that produced no evidence.

## Resilience

- Each scenario runs in a fresh browser context, so one broken page cannot affect the next.
- After every action SpecPilot waits for the page to settle, which copes with asynchronous UI updates.
- Repeating the same action on an unchanged page triggers a warning and then a stop; consecutive
  failed actions end the scenario instead of looping.
- Any failure while testing one criterion becomes an *unverified* result with the reason, and the run
  carries on. A crashed browser is restarted for the next criterion.
- Verdicts are written to disk as soon as they are known, so `--resume` continues after a crash.
- Transient API errors (rate limits, overload, dropped connections) are retried with backoff.
- The agent keeps a running notes scratchpad of what it has read, so it does not forget values
  after navigating away and loop back to re-read them.
- Checks whose scenarios change application state run after the read-only ones, so destructive
  tests cannot corrupt the data that balances, seed records and history checks depend on. For a
  local copy of the target, `SPECPILOT_RESET_COMMAND` restores seed data before every scenario.

## Safety and guardrails

- **Synthetic data only.** The agent never invents or enters real credentials. A value that looks
  like an API key, token, private key or social security number is refused before it is typed into the
  application, and the same patterns are masked in reports, stored results and the live event stream.
  Reproduction steps hide the value typed into any password-like field.
- **Stays inside the application.** Browser navigation is limited to the target's origin (plus hosts
  you list in `SPECPILOT_ALLOWED_HOSTS`); anything else is aborted and recorded.
- **No load testing or probing.** Scenarios run one at a time in one browser, under step and time
  budgets. SpecPilot does not scan ports, crawl other hosts or send bulk traffic.
- **The API has no authentication.** It binds to `127.0.0.1` by default and warns if you change that.

## What a run produces

```text
runs/<id>/
  report.html  report.md  report.json  cost.csv
  spec.json  plan.json  run.json
  verdicts/<criterion>.json
  <criterion>-s1/  steps.jsonl  result.json  step-001.jpg ...   evidence for each scenario
```

Everything is plain files, so a run can be inspected, archived or diffed without special tools.

## Evaluation

How accurate is SpecPilot? `evals/` answers that with small web apps whose defects are known in
advance, audited repeatedly, then scored against the truth.

- **Apps.** Four tiny web apps served from the standard library (no extra dependencies), each with a
  correct and a buggy version and a PRD of eight requirements: `cart`, `tasks` and `signup` for
  development, and `library`, which is held out. The planted defects include wrong validation
  boundaries, missing error messages, wrong calculations, a broken redirect, an unimplemented
  requirement and a confirmation banner that appears too slowly.
- **Truth.** Each app has a `labels.json` giving the true verdict of every criterion and which
  criteria each defect breaks. Browser checks that use no model (`oracle.py`) prove the labels: the
  correct version meets every checkable criterion and the buggy one breaks exactly the labelled ones.
  `make check` runs them.
- **Frozen spec.** Each app ships a fixed `spec.json`, so the benchmark measures planning, browsing
  and verification, not PRD parsing.
- **Held-out app.** Prompts are not tuned against the benchmark without a held-out app. `library` only
  runs with `--held-out`, is reported separately and as totals only, and the runner refuses to rerun it
  while the prompts are unchanged (compared by a hash of the prompt files).
- **Metrics.** Bugs found (recall), false alarms on the correct versions, the share of unverified
  results and why, how many failures reproduced on the fresh re-run, actions per criterion, cost per
  run in USD, time per run (median and slowest) and consistency (the same correct verdict in all k
  trials). Every share is written as "k of n" with its sample size, and anything under 20 is marked
  "indicative only".

Run it from `agent/`, so that the key in `agent/.env` is found:

```bash
python ../evals/run_benchmark.py --only cart --trials 1   # pilot: one app, check the real cost first
python ../evals/run_benchmark.py                          # development apps, 3 trials
python ../evals/run_benchmark.py --held-out               # the held-out app, on its own
python ../evals/run_benchmark.py --offline                # scripted model: no key, no cost
```

Real runs cost money. `--max-cost` (default 20 USD) is a hard stop: a run is not started if it could
pass the cap, and the real total is written to the results. Each run saves
`evals/results/<timestamp>.json` (everything), `.md` and `.html` (the same results in plain language,
meant to be shown to someone who has not seen the project). `python evals/report.py <file>.json`
rebuilds the last two.

`--offline` swaps the model for a script that answers from the labels. It checks that the machinery
works (browser, scoring, re-checks, cost cap, result files) and says nothing about accuracy; its files
are marked as such and are not committed (`evals/results/offline-*` is git-ignored).

The measured results are the newest files in `evals/results/`; numbers are not copied into this README.

## Tests and CI

```bash
cd agent
make check                    # ruff, mypy and pytest
cd web && npm test            # dashboard unit tests
```

The automated tests use a scripted model and small local sites, so they need neither an API key
nor network access, but they do launch Chromium. `make check` also covers `evals/`: the scoring
logic, the benchmark apps and their labels, and the benchmark runner in offline mode. GitHub Actions runs lint, type checks and tests for
the agent (Python 3.11 and 3.12) and type checks, tests and a build for the dashboard.

## Known limitations

- **Accuracy is measured on small synthetic apps only** (see Evaluation). Real applications are
  larger and messier, so treat those numbers as a floor on difficulty, not a promise.
- **Verdicts come from a model.** Verification checks and replay cut false positives, but they do not
  remove them, and results can differ between runs. Treat a report as strong evidence to review, not
  as a certificate.
- **Only what the UI shows can be verified.** Database contents, e-mail, file downloads, server logs
  and timing behaviour are out of reach and are reported as *unverified* with the reason.
- **Black-box only.** SpecPilot takes a URL and a PRD. It does not read the application's source
  code or repository.
- **Observation is page-level.** The agent sees the main frame's DOM: content inside iframes, canvas
  elements and shadow DOM is not observed, and only the first 120 interactive elements of a page are
  shown to the model.
- **No login barriers.** CAPTCHAs, multi-factor prompts and e-mail confirmation are not handled.
  Credentials that the PRD supplies for a test account can be used; none are invented.
- **Chromium only.** The agent can resize the viewport to check responsive layouts, but other
  browsers are not exercised.
- **Shared state on a hosted target.** SpecPilot cannot reset someone else's database. State-changing
  checks run last and test data stays synthetic, but earlier changes can still affect later checks
  unless you can supply a reset command.
- **Sequential by design.** Criteria run one after another, which keeps load on the target low but
  makes a full run take minutes rather than seconds.
- **Cost figures are estimates.** They depend on the built-in price table; update it, or point
  `SPECPILOT_PRICING_FILE` at your own, if prices change.
- **Run history is files on disk**, not a database, and the dashboard is meant for local use.
