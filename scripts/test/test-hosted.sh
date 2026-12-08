#!/usr/bin/env bash
set -euo pipefail

# The hosted service (apps/hosted): its type check, then its tests in workerd, every binding local and in memory
# (no Cloudflare account, no network, no container). Needs the workspace installed: npm ci --workspace apps/hosted.
# Then its machine's runner (apps/hosted/builder/runner.py) on this checkout's cad, with no container: real builds and
# reads in a temporary folder. Needs the development environment (uv sync) and libcad's native library. With them, the
# service on AWS (apps/hosted/aws/service): its storage, routes, documents API, sign-in and event socket over stand-ins for its AWS clients, and its
# function's package (scripts/deploy/hosted_aws.py), which answers them with nothing beside it. First, the logo's files
# are what apps/hosted/brand/generate.mjs draws.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
cd "$REPO_ROOT"
section "Hosted"
node apps/hosted/brand/generate.mjs --check
npm --prefix apps/hosted run typecheck
npm --prefix apps/hosted test
run_python_unittest "Hosted machine's runner and the service on AWS" "tests/python/hosted" "${PACKAGE_SOURCES[@]}"
