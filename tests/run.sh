#!/usr/bin/env bash
# One command to check the lab builder: syntax, range-config invariants, unit tests,
# a server integration smoke test, and a browser smoke test. Run from anywhere:
#   bash tests/run.sh
# Exits non-zero if anything fails. The browser smoke test is skipped (not failed)
# when Playwright isn't installed, so this still works in a minimal checkout.
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PW="${PLAYWRIGHT_PATH:-/opt/npm-tools/node_modules/playwright}"
STATIC_PORT="${STATIC_PORT:-8799}"
fails=0
step() {
  local name="$1"; shift
  printf '\n=== %s ===\n' "$name"
  if "$@"; then echo "--- $name: OK"; else echo "--- $name: FAIL"; fails=$((fails + 1)); fi
}

step "python syntax"   python3 -m py_compile lib/labcore.py lib/labops.py lib/labscenario.py web/server.py web/mcp_server.py
step "js syntax"       bash -c 'for f in web/static/app.js web/static/qr.js web/static/sw.js; do node --check "$f" || exit 1; done'
step "theme syntax"    node --check web/static/theme.js
step "shell syntax"    bash -c 'for f in setup.sh lab-update tools/bake-template.sh; do bash -n "$f" || exit 1; done'
step "range configs"   python3 tests/validate_range_configs.py
step "unit tests"      python3 -m unittest tests.test_units
step "lab features"    python3 -m unittest tests.test_labops
step "lab powershell"  python3 -m unittest tests.test_ps_roles
step "setup roles"     bash tests/test_setup_roles.sh
step "bake template"   bash tests/test_bake_template.sh
step "server smoke"    python3 tests/smoke_server.py

# Browser smoke test: needs Playwright + a static server. Skip cleanly if absent.
printf '\n=== browser smoke ===\n'
if [ ! -d "$PW" ]; then
  echo "--- browser smoke: SKIPPED (Playwright not found at $PW)"
else
  python3 -m http.server "$STATIC_PORT" --directory web >/tmp/bastion-static.log 2>&1 &
  http_pid=$!
  sleep 1
  if BASE_URL="http://localhost:$STATIC_PORT" node tests/smoke_ui.js; then
    echo "--- browser smoke: OK"
  else
    echo "--- browser smoke: FAIL"; fails=$((fails + 1))
  fi
  kill "$http_pid" 2>/dev/null
fi

printf '\n========================================\n'
if [ "$fails" -eq 0 ]; then echo "ALL CHECKS PASSED"; else echo "$fails CHECK(S) FAILED"; fi
exit $((fails > 0 ? 1 : 0))
