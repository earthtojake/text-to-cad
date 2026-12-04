# Hosted

`cad-fun`: the hosted service's Cloudflare Worker, for `cad.fun` and `mcp.cad.fun`. What it does and how is
[docs/design/hosted.md](../../docs/design/hosted.md); this page is how to work on it.

**MAY DEPEND ON** — Cloudflare Workers' runtime and the bindings `wrangler.jsonc` declares, and
`@cloudflare/workers-oauth-provider` (pinned); for its tests, Vitest and `@cloudflare/vitest-plugin`, and the share
service's table of names (`apps/share/src/share-names.json`), which its names are held to. It imports nothing of any
other app or package.

**DEPENDED ON BY** — nothing in the repo imports it.

```
wrangler.jsonc              # the Worker, every binding, production and staging
migrations/0001_init.sql    # D1's tables
src/worker.ts               # the router and the route table
src/http.ts                 # answers: JSON, refusals, the headers every answer carries
src/api/names.ts            # a file's name
src/api/account.ts          # GET /v1/account
src/auth/routes.ts          # the routes of signing in, the authorization server and the account
src/auth/authenticate.ts    # who calls: a personal token, an access token, or the session
src/auth/provider.ts        # the authorization server (the Workers OAuth Provider), consent, refresh reuse
src/auth/device.ts          # the device flow cad login speaks
src/auth/signin.ts          # the sign-in page's routes, GitHub's and Google's round trips, signing out
src/auth/github.ts, google.ts, email.ts   # each way to sign in
src/auth/accounts.ts        # which account a sign-in is, and the allow-list
src/auth/sessions.ts        # the session cookie
src/auth/tokens.ts          # personal tokens
src/pages/                  # the sign-in, consent, device and account pages: plain HTML, no script
src/storage.ts              # the storage interface
src/objects/                # the Durable Objects: Account, Builder
test/                       # Vitest in workerd; browser.ts and computer.ts drive the Worker as a browser and as cad
```

```bash
npm ci                                   # at the root: the workspaces, this one among them
npm --prefix apps/hosted test            # or scripts/test/test-hosted.sh, the type check first (CI's hosted job)
npm --prefix apps/hosted run typecheck
```

Nothing here deploys, and no test reaches Cloudflare: every binding runs locally in workerd.
