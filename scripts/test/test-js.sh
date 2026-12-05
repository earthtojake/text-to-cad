#!/usr/bin/env bash
set -euo pipefail

# Shared JavaScript suites: @cad/core, @cad/ui, the web app and the CAD app.
# --select lets a small change run only the affected workspace and its build. `ui` is all of
# @cad/ui's; CI runs it as two jobs: `ui-units` (the checks, the type check, the Node tests and
# Vitest) and `ui-browser` (the browser specs alone), every test once between them.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
SELECT=all
while [ "$#" -gt 0 ]; do
  case "$1" in
    --select) SELECT="${2:?--select wants core|ui|ui-units|ui-browser|web|mcp|all}"; shift ;;
    --select=*) SELECT="${1#--select=}" ;;
    *) echo "test-js.sh: unknown argument $1" >&2; exit 2 ;;
  esac
  shift
done
case "$SELECT" in
  core|ui|ui-units|ui-browser|web|mcp|all) ;;
  *) echo "test-js.sh: --select wants core|ui|ui-units|ui-browser|web|mcp|all, not '$SELECT'" >&2; exit 2 ;;
esac
cd "$REPO_ROOT"
if [ "$SELECT" = core ]; then
  npm run build --workspace @cad/core
else
  npm run build:packages
fi
# The checks below are `ui-units`'s; `ui-browser` goes straight to its specs.
if [ "$SELECT" = ui-browser ]; then
  section "@cad/ui browser tests"
  UI_TEST_PASS=browser npm --prefix packages/ui test
  exit 0
fi
node --test scripts/test/check-dependencies.test.mjs
node scripts/test/check-dependencies.mjs
node --test scripts/test/check-kit-boundaries.test.mjs
node scripts/test/check-kit-boundaries.mjs
# Every string the viewer and the CAD app show reads through the locale files. It reads the UI and the
# two apps and parses with @cad/ui's Babel, so it runs where those are installed: every group
# but core (whose job installs packages/core alone).
if [ "$SELECT" != core ]; then
  node --test scripts/test/check-ui-strings.test.mjs
  node scripts/test/check-ui-strings.mjs
fi
if [ "$SELECT" = core ] || [ "$SELECT" = all ]; then
  section "@cad/core tests"
  npm --prefix packages/core test
  # The KiCad reader's goldens, @cad/core's and the renderers' fixtures, are what the reader makes of them now.
  node scripts/generated/kicad-goldens.mjs --check
fi
# Each selected workspace is type-checked (tsc) before its suite runs: the apps' Vite builds and
# the Node test runners check no types, so this is where a type error in them fails.
if [ "$SELECT" = ui ] || [ "$SELECT" = all ]; then
  section "@cad/ui tests"
  npm --prefix packages/ui run typecheck
  npm --prefix packages/ui test
fi
if [ "$SELECT" = ui-units ]; then
  section "@cad/ui tests (no browser)"
  npm --prefix packages/ui run typecheck
  UI_TEST_PASS=units npm --prefix packages/ui test
fi
if [ "$SELECT" = web ] || [ "$SELECT" = all ]; then
  section "Viewer tests"
  npm --prefix apps/web run typecheck
  npm --prefix apps/web run test
fi
if [ "$SELECT" = mcp ] || [ "$SELECT" = all ]; then
  section "CAD app tests"
  npm --prefix apps/mcp run typecheck
  npm --prefix apps/mcp run test
  # The build is the other half of the contract: one index.html with nothing outside it; and the hosted service's
  # app, one module beside it (dist/hosted/app.js), which its MCP server serves through the same shell.
  npm --prefix apps/mcp run build
  npm --prefix apps/mcp run build:hosted
fi
