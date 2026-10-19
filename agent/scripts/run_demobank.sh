#!/usr/bin/env bash
# Audit the DemoBank application against its PRD, then print the cost breakdown.
#   scripts/run_demobank.sh https://demobank.example.org
#   DEMOBANK_URL=https://demobank.example.org scripts/run_demobank.sh --limit 5
# Any extra options are passed on to `specpilot run` (see `specpilot run --help`).
set -euo pipefail
cd "$(dirname "$0")/.."

if [ $# -gt 0 ] && [[ "$1" != --* ]]; then
  URL="$1"
  shift
else
  URL="${DEMOBANK_URL:-}"
fi
if [ -z "$URL" ]; then
  echo "usage: scripts/run_demobank.sh <DemoBank URL> [specpilot run options]" >&2
  echo "   or: set DEMOBANK_URL" >&2
  exit 2
fi

if [ -f .venv/bin/activate ]; then
  # shellcheck disable=SC1091
  . .venv/bin/activate
fi

OUT="runs/demobank-$(date +%Y%m%d-%H%M%S)"
specpilot run "$URL" --spec ../test-website/PRD.md --out "$OUT" "$@"
specpilot cost "$OUT"
echo
echo "Audit report: $OUT/report.html"
echo "Also written: report.md, report.json, cost.csv and per-scenario evidence in $OUT/"
