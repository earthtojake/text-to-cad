#!/usr/bin/env bash
set -euo pipefail

# fab (packages/fab), the optional command line for manufacturing vendors: its type check, its
# build and its Vitest suite. The suite replays recorded vendor responses and saved pages, so it
# reaches no vendor; the browser runtime's tests drive the computer's Chrome against a local server
# and are skipped where there is no Chrome. Needs the workspace installed: npm ci --workspace @cad/fab.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
cd "$REPO_ROOT"
section "fab"
npm --prefix packages/fab run typecheck
npm --prefix packages/fab run build
npm --prefix packages/fab test
