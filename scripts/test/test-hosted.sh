#!/usr/bin/env bash
set -euo pipefail

# The hosted service (apps/hosted): its type check, then its tests in workerd, every binding local and in memory
# (no Cloudflare account, no network, no container). Needs the workspace installed: npm ci --workspace apps/hosted.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
cd "$REPO_ROOT"
section "Hosted"
npm --prefix apps/hosted run typecheck
npm --prefix apps/hosted test
