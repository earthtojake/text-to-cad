#!/usr/bin/env bash
set -euo pipefail

# shellcheck source=scripts/test/common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

cd "$REPO_ROOT"

# api.texttocad.dev's handler: Node alone, so nothing to install first (its Worker's entry: test-api-worker.sh).
section "API"
npm --prefix apps/api test
