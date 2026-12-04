# Hosted

`cad-fun`: the hosted service's Cloudflare Worker, for `cad.fun` and `mcp.cad.fun`. What it does and how is
[docs/design/hosted.md](../../docs/design/hosted.md); this page is how to work on it.

**MAY DEPEND ON** — Cloudflare Workers' runtime and the bindings `wrangler.jsonc` declares; for its tests, Vitest
and `@cloudflare/vitest-plugin`, the share service's table of names (`apps/share/src/share-names.json`), which its
names are held to, and the share service's Worker (`apps/share/src/worker.mjs`), which writes the earlier links its
tests read and makes the zips its zips are held to. Its own code imports nothing of any other app or package.

**DEPENDED ON BY** — nothing in the repo imports it.

```
wrangler.jsonc              # the Worker, every binding, production and staging
migrations/0001_init.sql    # D1's tables
src/worker.ts               # the router and the route table
src/http.ts                 # answers: JSON, refusals, the headers every answer carries
src/api/names.ts            # a file's name
src/api/manifest.ts         # a revision's manifest, cad-file/1
src/api/routes.ts           # the storage routes: files, packs, uploads, documents, shares
src/api/zip.ts              # a document's zip, the share service's byte for byte
src/auth/authenticate.ts    # who calls
src/storage.ts              # the storage interface, and its implementation over R2 and D1
src/legacy/share.ts         # the share service's links, read and deleted until they expire
src/sweep.ts                # the daily sweep
src/objects/                # the Durable Objects: Account, Builder
test/                       # Vitest in workerd
```

```bash
npm ci                                   # at the root: the workspaces, this one among them
npm --prefix apps/hosted test            # or scripts/test/test-hosted.sh, the type check first (CI's hosted job)
npm --prefix apps/hosted run typecheck
```

Nothing here deploys, and no test reaches Cloudflare: every binding runs locally in workerd.
