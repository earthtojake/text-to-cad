#!/usr/bin/env bash
set -euo pipefail

# api.texttocad.dev's Worker (apps/api): its entry's tests in workerd, every binding local and in memory (no
# Cloudflare account, no network). Needs the workspace installed: npm ci --workspace apps/api. The handler's own
# tests need nothing installed: test-api.sh.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
cd "$REPO_ROOT"
section "API Worker"
npm --prefix apps/api run test:worker
