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

No test reaches Cloudflare: every binding runs locally in workerd. `npx wrangler deploy --dry-run --outdir <dir>
--env="" --containers-rollout=none` (or `--env=staging`) bundles the Worker and lists its bindings with no account.

## Deploy

Deployment is the `Deploy Hosted` workflow only (`.github/workflows/deploy-hosted.yml`), on dispatch, with
`environment` `staging` or `production`:

| | staging | production |
|---|---|---|
| GitHub environment | `hosted-staging` | `hosted-production` (its reviewer approves each run) |
| Worker (`wrangler.jsonc`) | `cad-fun-staging` (`env.staging`) | `cad-fun` (the top level) |
| Custom domains | `staging.cad.fun`, `mcp.staging.cad.fun` | `cad.fun`, `mcp.cad.fun` |
| D1 (`DB`) | `cad-fun-staging` | `cad-fun` |
| KV (`OAUTH_KV`), by title | `cad-fun-staging-oauth` | `cad-fun-oauth` |
| R2 `FILES`, `SHARES` | `cad-fun-staging`, `cad-shares-staging` | `cad-fun`, `cad-shares` |
| The machine's containers | `standard-1`, at most 10 | `standard-1`, at most 100 |

It checks its settings, runs `scripts/test/test-hosted.sh`, builds the viewer and the assets (`build.mjs`) and cad's
Linux x86_64 wheel into `builder/wheels/` (ignored), makes each resource above the account has none of by its name
(the KV namespace's id written into the run's own copy of `wrangler.jsonc`, never committed), sets the files
bucket's lifecycle rule (`files-lifecycle.json`: `x/` deleted a day after it is written, an unfinished multipart
upload stopped after a week; every rule of the bucket replaced by these), applies the migrations
(`wrangler d1 migrations apply DB --remote`), and deploys with Wrangler (pinned, through `npx`) with the
environment's secrets (those it holds; any other must be on the Worker already): `wrangler deploy` builds the machine's image with Docker and pushes it to the account's
registry, moves the machines to it at once, and attaches the custom domains, whose DNS records and certificates
Cloudflare makes. Then it asks both origins what a deployed service answers, the sign-in page offering GitHub and
Google among them.

### Set-up, once

1. The Cloudflare account on Workers Paid (Containers come with it), holding the zone `cad.fun`.
2. Email sending: Compute, Email Service, Email Sending, Onboard Domain, `cad.fun`. It adds the records the mail is
   sent and signed with on `cf-bounce.cad.fun` (MX, SPF, DKIM at `cf-bounce._domainkey.cad.fun`) and a DMARC record
   at `_dmarc.cad.fun` where none is. Email Routing need not be on. Both environments mail from `login@cad.fun`.
3. An account API token for the deploy, and in the repository's secrets `CLOUDFLARE_API_TOKEN` and
   `CLOUDFLARE_ACCOUNT_ID` (the other deploys' too). Its permissions: the account's Workers Scripts, Workers KV
   Storage, Workers R2 Storage, D1 and Containers, each Edit; the zone `cad.fun`'s Workers Routes Edit and Zone Read.
4. A GitHub OAuth app for each environment, its callback `https://cad.fun/signin/github/callback`
   (`https://staging.cad.fun/signin/github/callback`), and one Google web client whose redirects are both origins'
   `/signin/google/callback` and whose consent screen links `https://cad.fun/privacy`.
5. The GitHub environments `hosted-staging` and `hosted-production` (production with a required reviewer), each
   with its own secrets: `OAUTH_GITHUB_CLIENT_ID` and `OAUTH_GITHUB_CLIENT_SECRET` (its OAuth app's),
   `OAUTH_GOOGLE_CLIENT_ID` and `OAUTH_GOOGLE_CLIENT_SECRET` (the web client's), and `EXPORT_KEY`, 32 random bytes
   made once for that environment alone (`openssl rand -base64 32`). They become the Worker's `GITHUB_CLIENT_ID`,
   `GITHUB_CLIENT_SECRET`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `EXPORT_KEY`: Hosted Secrets
   (`.github/workflows/hosted-secrets.yml`) writes them onto the Worker alone, deploying nothing else and making the
   Worker, an empty script on no route, where there is none yet; a deploy writes each the environment holds. Each
   the environment does not hold must be on the Worker already, so once they are, the environment's copies can be
   deleted and the Worker is the one place they live. A changed one is written by Hosted Secrets, at once; a new
   `EXPORT_KEY` ends the export links of the hour before.
6. `gh workflow run deploy-hosted.yml --ref main -f environment=staging`; then `production`.

No id of the account's resources is in the repository, and none is a setting: each is found by its name.

Every record, secret, permission and cost the deploys bring, and what is left to decide, is in
[DEPLOY-REVIEW.md](DEPLOY-REVIEW.md).
