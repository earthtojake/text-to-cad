# Hosted

`cad-fun`: the hosted service's Cloudflare Worker, for `cad.fun` and `mcp.cad.fun`. What it does and how is
[docs/design/hosted.md](../../docs/design/hosted.md); this page is how to work on it.

**MAY DEPEND ON** — Cloudflare Workers' runtime and the bindings `wrangler.jsonc` declares, and
`@cloudflare/workers-oauth-provider` and `@cloudflare/containers` (pinned); for its tests, Vitest and `@cloudflare/vitest-plugin`, the share
service's table of names (`apps/share/src/share-names.json`), which its names are held to, and the share service's
Worker (`apps/share/src/worker.mjs`), which writes the earlier links its tests read and makes the zips its zips are
held to; and the verb tools' catalogue (`src/mcp/tools.generated.json`), which `scripts/generated/regenerate.py`
writes from cad's command parsers. Its own code imports nothing of any other app or package. Its build
(`build.mjs`) copies in the viewer's built client (`apps/web/dist`) and renders the privacy policy from the docs
site's page (`apps/docs/src/app/privacy-policy/page.tsx` and the components it is written with), with TypeScript.

**DEPENDED ON BY** — nothing in the repo imports it.

```
wrangler.jsonc              # the Worker, every binding, production and staging
build.mjs                   # the assets a deploy builds: the viewer, and privacy.html (privacy.mjs) beside it
privacy.mjs                 # the docs site's privacy policy rendered to plain HTML; privacy.test.mjs, its tests
migrations/0001_init.sql    # D1's tables
src/worker.ts               # the router and the route table
src/http.ts                 # answers: JSON, refusals, the headers every answer carries
src/api/names.ts            # a file's name
src/api/account.ts          # GET and DELETE /v1/account
src/api/manifest.ts         # a revision's manifest, cad-file/1
src/api/routes.ts           # the storage routes (files, packs, uploads, documents, shares) and the machine's
src/api/builds.ts           # /v1/builds
src/api/verbs.ts            # /v1/inspect, /v1/snapshot, /v1/dfm, /v1/export
src/api/exports.ts          # export links: signed, an hour, /x/<export>/<name>
src/api/clone.ts            # POST /v1/clone: a share copied into the account
src/api/zip.ts              # a document's zip, the share service's byte for byte
src/auth/routes.ts          # the routes of signing in, the authorization server and the account
src/auth/authenticate.ts    # who calls: a personal token, an access token, or the session
src/auth/provider.ts        # the authorization server (the Workers OAuth Provider), consent, refresh reuse
src/auth/device.ts          # the device flow cad login speaks
src/auth/signin.ts          # the sign-in page's routes, GitHub's and Google's round trips, signing out
src/auth/github.ts, google.ts, email.ts   # each way to sign in
src/auth/accounts.ts        # which account a sign-in is, made on a first sign-in
src/auth/sessions.ts        # the session cookie
src/auth/tokens.ts          # personal tokens
src/pages/                  # the sign-in, consent, device, account and privacy pages: plain HTML, no script; and
                            # viewer.ts, the viewer's pages of a document (/d/<id>) and a share (/s/<id>)
src/storage.ts              # the storage interface, and its implementation over R2 and D1
src/legacy/share.ts         # the share service's links, read and deleted until they expire
src/sweep.ts                # the daily sweep
src/mcp/server.ts           # the MCP server on mcp.cad.fun: its host (the protected resource), the protocol, scopes
src/mcp/tools.ts            # its tools, each a route called as the token's account
src/mcp/tasks.ts            # cad_build, its 200 s answer, and MCP tasks
src/mcp/views.ts            # the views cad_show switches, kept by the account's object
src/mcp/calls.ts            # what the tools share: a route called, its answer as a tool's result
src/mcp/tools.generated.json  # the verb tools' catalogue, generated: never edited by hand
src/objects/                # the Durable Objects: Account (queue, lease, meter), Builder (the container); runs.ts,
                            # what a build or a read sends the machine and keeps of its answer
src/tar.ts                  # the tar the Worker and the runner speak
builder/                    # the machine's image (Dockerfile) and its runner (runner.py, the standard library alone)
test/                       # Vitest in workerd; browser.ts and computer.ts drive the Worker as a browser and as cad,
                            # hosted.ts calls its routes as a test caller and packs files as cad does; main.ts is
                            # the Worker with a stub machine, StubBuilder, that machine.ts drives; mcp.ts speaks to
                            # the MCP server as an app does, apps.ts gets an app its token
```

```bash
npm ci                                   # at the root: the workspaces, this one among them
npm --prefix apps/hosted test            # or scripts/test/test-hosted.sh, the type check first (CI's hosted job);
                                         # then the privacy policy's render (node --test privacy.test.mjs)
npm --prefix apps/hosted run typecheck
scripts/test/test-hosted.sh              # both, then the machine's runner's tests (uv sync, libcad's native library)
```

Nothing here deploys, and no test reaches Cloudflare: every binding runs locally in workerd.
