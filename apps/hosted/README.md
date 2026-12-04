# Hosted

`cad-fun`: the hosted service's Cloudflare Worker, for `cad.fun` and `mcp.cad.fun`. What it does and how is
[docs/design/hosted.md](../../docs/design/hosted.md); this page is how to work on it.

**MAY DEPEND ON** — Cloudflare Workers' runtime and the bindings `wrangler.jsonc` declares; for its tests, Vitest
and `@cloudflare/vitest-plugin`, and the share service's table of names (`apps/share/src/share-names.json`), which
its names are held to. It imports nothing of any other app or package.

**DEPENDED ON BY** — nothing in the repo imports it.

```
wrangler.jsonc              # the Worker, every binding, production and staging
migrations/0001_init.sql    # D1's tables
src/worker.ts               # the router and the route table
src/http.ts                 # answers: JSON, refusals, the headers every answer carries
src/api/names.ts            # a file's name
src/auth/authenticate.ts    # who calls
src/storage.ts              # the storage interface
src/objects/                # the Durable Objects: Account, Builder
test/                       # Vitest in workerd
```

```bash
npm ci                                   # at the root: the workspaces, this one among them
npm --prefix apps/hosted test            # or scripts/test/test-hosted.sh, the type check first (CI's hosted job)
npm --prefix apps/hosted run typecheck
```

Nothing here deploys, and no test reaches Cloudflare: every binding runs locally in workerd.
