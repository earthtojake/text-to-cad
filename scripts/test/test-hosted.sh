#!/usr/bin/env bash
set -euo pipefail

# The hosted service: first, the type check of its own pages (apps/hosted/site) and their tests and the site's
# build's (node --test: the guide to connecting an agent, and the site as a stage's deploy writes it around the docs
# site's export). Needs the workspace installed: npm ci --workspace apps/docs --workspace apps/hosted. Then the service on AWS (apps/hosted/service): its storage, routes, documents API,
# sign-in, event socket and MCP server over stand-ins for its AWS clients, and its function's package
# (scripts/deploy/hosted_aws.py), which answers them with nothing beside it. Needs the development environment
# (uv sync) and libcad's native library: the service is cad's own code.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
cd "$REPO_ROOT"
section "Hosted"
npm --prefix apps/hosted run typecheck
npm --prefix apps/hosted test
run_python_unittest "The service on AWS" "tests/python/hosted" "${PACKAGE_SOURCES[@]}"
