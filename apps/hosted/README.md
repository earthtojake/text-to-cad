# Hosted

`cad-fun`: the hosted service's Cloudflare Worker, for `cad.fun` and `mcp.cad.fun`. What it does and how is
[docs/design/hosted.md](../../docs/design/hosted.md); this page is how to work on it.

The service on AWS that replaces this Worker is built beside it, in `aws/`: [aws/README.md](aws/README.md).

**MAY DEPEND ON** — Cloudflare Workers' runtime and the bindings `wrangler.jsonc` declares, and
`@cloudflare/workers-oauth-provider` and `@cloudflare/containers` (pinned); the project's palette
(`packages/ui/src/styles/palette.css`), which its pages wear; for its tests, Vitest and `@cloudflare/vitest-plugin`, the share
service's table of names (`apps/share/src/share-names.json`), which its names are held to, and the share service's
Worker's zip (`apps/share/src/worker.mjs`), which its zips are held to; and the verb tools' catalogue (`src/mcp/tools.generated.json`), which `scripts/generated/regenerate.py`
writes from cad's command parsers. Its own code imports nothing of any other app or package. Its build
(`build.mjs`) copies in the viewer's built client (`apps/web/dist`) and the CAD app's page (`apps/mcp/dist/shell.html`
and the hosted app, `apps/mcp/dist/hosted/app.js`, into `mcp/`), and renders the landing page and the install guide
from the docs site's components (`apps/docs/src/cad-fun/`, `apps/docs/src/components/`) with the docs workspace's
React and Tailwind, and their one script from `apps/docs/src/cad-fun/client.ts`. What they say about connecting an
agent is one guide, made from `docs/install.md`'s routes (`apps/docs/src/cad-fun/connect-guide.ts`; its shape and
its reader are `@cad/core/connect`); the viewer's empty home shows the same guide. The build and `site.test.mjs` need the `apps/docs` workspace installed
beside this one.

**DEPENDED ON BY** — nothing in the repo imports it.

```
wrangler.jsonc              # the Worker, every binding, production and staging
build.mjs                   # the assets a deploy builds: the viewer, site/ (the front pages, their stylesheet, their
                            # script and the guide to connecting an agent), agents/ and brand/ (their pictures, the
                            # logo, the icons), mcp/ (the CAD app); and src/pages/palette.ts
site.mjs                    # the front pages rendered from the docs site's components, their stylesheet and script
site.test.mjs               # what they say, link and carry; the palette the service's pages wear is the project's
apps.test.mjs               # the apps the consent page knows: each one's picture is a file the service serves
brand/                      # the logo's files (the mark, the word, the word building itself, the icons), drawn by
                            # generate.mjs; --check holds them to it (scripts/test/test-hosted.sh)
migrations/                 # D1's tables: 0001_init.sql, 0002_abuse.sql (reports, takedowns, actions, suspension),
                            # and 0003_signin.sql (email codes, sign-in counters)
src/worker.ts               # the router and the route table: /, /install, /terms and /privacy, then the others
src/http.ts                 # answers: JSON, refusals, the headers every answer carries
src/api/names.ts            # a file's name
src/api/account.ts          # GET and DELETE /v1/account
src/api/manifest.ts         # a revision's manifest, cad-file/1
src/api/routes.ts           # the storage routes (files, packs, uploads, documents, shares) and the machine's
src/api/documents.ts        # /v1/documents: the account's documents, the last changed first (the home's list), and each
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
src/auth/mail.ts            # the mail a sign-in code goes in, as plain text and as HTML
src/auth/accounts.ts        # which account a sign-in is, made on a first sign-in
src/auth/sessions.ts        # the session cookie
src/auth/tokens.ts          # personal tokens
src/legal/                  # the Terms of Use (terms.ts, /terms) and the Privacy Policy with its Cookie Notice
                            # (privacy.ts, /privacy), filled in from facts.ts, whose null is a fact not settled yet;
                            # markdown.ts renders them
src/pages/                  # the sign-in, consent, device, account, legal, report and acceptable use pages: plain
                            # HTML, no script; and viewer.ts, the viewer's pages of the account's home (/home) and of a
                            # document or a share (both /p/<id>, by what the id is), a share's with its Report link
src/pages/page.ts           # every page's frame: its policy, its header (the mark, GitHub, Discord, signing in) and
                            # footer, and its style in the palette's colours
src/pages/site.ts           # GET / (the landing page; a signed-in visitor goes to /home) and GET /install, the
                            # built front pages inside that frame, and the guide the home's page carries
src/pages/card.ts           # a page that is one centred card under the logo (sign in, a code, consent, a computer's
                            # sign-in, a change to confirm), and the buttons and notices every page wears
src/pages/apps.ts, apps.json  # the apps the consent page knows, each by where its redirect leads, and its picture
src/pages/logo.ts           # the logo in a page: the mark (the header's) and the word, brand/'s files
src/pages/palette.ts        # the palette, light and dark, as page.ts declares it: written by build.mjs, never by hand
src/storage.ts              # the storage interface, and its implementation over R2 and D1
src/abuse.ts                # the abuse address, whether a share is down, whether an account is suspended
src/pages/report.ts         # GET and POST /report: the form anyone reports a share with, and its confirmation
src/pages/rules.ts          # GET /acceptable-use: the rules, reporting, contesting, copyright notices; the operator
                            # from src/legal/facts.ts, the copyright agent its own (OWNER_FACTS)
src/api/admin.ts            # the operator's routes, /v1/admin/... (404 without ADMIN_TOKEN): reports, takedowns,
                            # suspensions; how they are used is ABUSE.md
src/sweep.ts                # the daily sweep
src/mcp/server.ts           # the MCP server on mcp.cad.fun: its host (the protected resource), the protocol, scopes
src/mcp/tools.ts            # its tools, each a route called as the token's account
src/mcp/tasks.ts            # cad_build, its 200 s answer, and MCP tasks
src/mcp/views.ts            # the views cad_show switches, kept by the account's object
src/mcp/app.ts              # the CAD app's page: its resource (ui://cad/...), cad_open's launch, and cad_http
src/mcp/calls.ts            # what the tools share: a route called, its answer as a tool's result
src/mcp/tools.generated.json  # the verb tools' catalogue, generated: never edited by hand
src/objects/                # the Durable Objects: Account (queue, lease, meter), Builder (the container); runs.ts,
                            # what a build or a read sends the machine and keeps of its answer
src/tar.ts                  # the tar the Worker and the runner speak
builder/                    # the machine's image (Dockerfile) and its runner (runner.py, the standard library alone);
                            # pieces.generated.json names the meshes and structures its library makes, generated
test/                       # Vitest in workerd; browser.ts and computer.ts drive the Worker as a browser and as cad,
                            # hosted.ts calls its routes as a test caller and packs files as cad does; main.ts is
                            # the Worker with a stub machine, StubBuilder, that machine.ts drives; mcp.ts speaks to
                            # the MCP server as an app does, apps.ts gets an app its token; site.test.ts the front pages
                            # and the frame
```

```bash
npm ci                                   # at the root: the workspaces, this one among them
npm --prefix apps/hosted test            # Vitest, then site.test.mjs and apps.test.mjs; or scripts/test/test-hosted.sh (CI's hosted job)
npm --prefix apps/hosted run typecheck
scripts/test/test-hosted.sh              # both, then the machine's runner's tests (uv sync, libcad's native library)
```

No test reaches Cloudflare: every binding runs locally in workerd. `npx wrangler@4.167.0 deploy --dry-run --outdir
<dir> --env="" --containers-rollout=none` (or `--env=staging`), Wrangler at the deploy's pin, bundles the Worker and lists its bindings with no account.

## Run it locally

`wrangler dev` runs the Worker with every binding local, as the tests do, with Wrangler at the deploy's pin (`WRANGLER`
in `deploy-hosted.yml`). The assets are built at the root as the deploy builds them, and the rest runs in
`apps/hosted`:

```bash
npm run build:web && npm run build -w @cad/mcp && npm run build:hosted -w @cad/mcp   # at the root: the viewer, the CAD app
npm --prefix apps/hosted run build                                                  # ./viewer, with both and site/
npx wrangler@4.167.0 d1 migrations apply DB --local                 # D1's tables, once, before the first run
npx wrangler@4.167.0 dev --infer-origin-from-routes=false           # --enable-containers too: the machine, with Docker
```

`--infer-origin-from-routes=false`, or Wrangler serves the Worker as the custom domains `routes` names. The two
origins go in `.dev.vars` (ignored), the address `wrangler dev` listens on, each by a host of its own, since the
Worker tells the MCP server's requests by their host: `ORIGIN` (e.g. `http://localhost:8787`) and `MCP_ORIGIN`
(`http://127.0.0.1:8787`). Beside them, any of the five a sign-in or an export needs, each off where it is unset:
`GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET`, `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` (an OAuth client whose
callback is `<ORIGIN>/signin/<github|google>/callback`), and `EXPORT_KEY`. The machine's image needs cad's Linux
x86_64 wheel in `builder/wheels/`, as the deploy puts it there.

## Deploy

Deployment is the `Deploy Hosted` workflow only (`.github/workflows/deploy-hosted.yml`), on dispatch, with
`environment` `staging` or `production`, or on a push to `deploy/hosted-staging` or `deploy/hosted-production`
(step 6 below):

| | staging | production |
|---|---|---|
| GitHub environment | `hosted-staging` | `hosted-production` (its reviewer approves each run) |
| Worker (`wrangler.jsonc`) | `cad-fun-staging` (`env.staging`) | `cad-fun` (the top level) |
| Custom domains | `staging.cad.fun`, `mcp.staging.cad.fun` | `cad.fun`, `mcp.cad.fun` |
| D1 (`DB`) | `cad-fun-staging` | `cad-fun` |
| KV (`OAUTH_KV`), by title | `cad-fun-staging-oauth` | `cad-fun-oauth` |
| R2 `FILES` | `cad-fun-staging` | `cad-fun` |
| The machine's containers | `standard-1`, at most 10 | `standard-1`, at most 100 |

It checks its settings, runs `scripts/test/test-hosted.sh`, builds the viewer and the assets (`build.mjs`) and cad's
Linux x86_64 wheel into `builder/wheels/` (ignored), makes each resource above the account has none of by its name
(the KV namespace's id written into the run's own copy of `wrangler.jsonc`, never committed), sets the files
bucket's lifecycle rule (`files-lifecycle.json`: `x/` deleted a day after it is written, an unfinished multipart
upload stopped after a week; every rule of the bucket replaced by these), applies the migrations
(`wrangler d1 migrations apply DB --remote`), checks the Worker holds its five (below), and deploys with Wrangler
(pinned, through `npx`), sending none of them: `wrangler deploy` builds the machine's image with Docker and pushes it to the account's
registry, moves the machines to it at once, and attaches the custom domains, whose DNS records and certificates
Cloudflare makes. Then it asks both origins what a deployed service answers, the sign-in page offering GitHub and
Google among them. A staging kept private behind Cloudflare Access (both its origins answer Access's sign-in) is asked
nothing more, and one with only one origin behind Access fails.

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
5. The GitHub environments `hosted-staging` and `hosted-production` (production with a required reviewer), which
   hold no secret of their own. Each Worker's five are set on it by hand and live there alone (the dashboard's
   Variables and Secrets, or `wrangler secret put`): `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET` (its OAuth
   app's), `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` (the web client's), and `EXPORT_KEY`, 32 random bytes made
   once for that Worker alone (`openssl rand -base64 32`). The client ids may be plain variables. A deploy sends
   none and keeps each (`keep_vars`), and stops before deploying a Worker that lacks one; a first deploy makes the
   Worker, and they are set on it after. A new `EXPORT_KEY` ends the export links of the hour before, and the email
   codes pending (a key derived from it keeps them). Optionally, the
   same way, `ADMIN_TOKEN`: the operator's key (`openssl rand -base64 32`, one for each Worker), which the operator's
   routes take as a bearer token ([ABUSE.md](ABUSE.md)). The deploy never checks it: unset, those routes answer 404.
6. `gh workflow run deploy-hosted.yml --ref main -f environment=staging`; then `production`. Or, from any commit,
   before it is on main: `git push --force origin HEAD:deploy/hosted-staging` (`deploy/hosted-production`).

No id of the account's resources is in the repository, and none is a setting: each is found by its name.

Every record, secret, permission and cost the deploys bring, and what is left to decide, is in
[DEPLOY-REVIEW.md](DEPLOY-REVIEW.md).
