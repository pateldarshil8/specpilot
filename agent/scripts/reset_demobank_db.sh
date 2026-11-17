#!/usr/bin/env bash
# Restore the local DemoBank database to its seeded state (used as SPECPILOT_RESET_COMMAND).
# Only for a LOCAL copy of the target. A hosted target is never reset by SpecPilot.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
seed="$here/../../test-website/database/seed.sql"
url="${DEMOBANK_DATABASE_URL:-postgresql://demobank:demobank_local@localhost:5432/demobank}"

psql_bin="$(command -v psql || true)"
if [ -z "$psql_bin" ] && [ -x /Applications/Postgres.app/Contents/Versions/latest/bin/psql ]; then
  psql_bin=/Applications/Postgres.app/Contents/Versions/latest/bin/psql
fi
[ -n "$psql_bin" ] || { echo "psql not found; add it to PATH." >&2; exit 1; }

"$psql_bin" "$url" -v ON_ERROR_STOP=1 -q -f "$seed" >/dev/null
