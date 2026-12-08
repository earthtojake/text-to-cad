#!/usr/bin/env bash
set -euo pipefail

# The hosted service: first, the logo's files are what apps/hosted/site/brand/generate.mjs draws; then the type check
# of its front pages (apps/hosted/site) and their tests and the site's build's (node --test: the docs site's components
# rendered, and the site as a stage's deploy writes it). Needs the workspace installed: npm ci --workspace apps/docs
# --workspace apps/hosted. Then the service on AWS (apps/hosted/aws/service): its storage, routes, documents API,
# sign-in, event socket and MCP server over stand-ins for its AWS clients, and its function's package
# (scripts/deploy/hosted_aws.py), which answers them with nothing beside it. Needs the development environment
# (uv sync) and libcad's native library: the service is cad's own code.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
cd "$REPO_ROOT"
section "Hosted"
node apps/hosted/site/brand/generate.mjs --check
npm --prefix apps/hosted run typecheck
npm --prefix apps/hosted test
run_python_unittest "The service on AWS" "tests/python/hosted" "${PACKAGE_SOURCES[@]}"
