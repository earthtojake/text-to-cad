# Cloudflare deploy: review

What `Deploy Hosted`, `Deploy API` and `Deploy Docs` set up on Cloudflare, what each needs before its first run, and
what is left to decide. It names resources and steps only: no account, zone or client id is written here, and none
is in the repository.

Wrangler is pinned at **4.167.0** in every deploy workflow. Where a line says "source", it was read in that
version's code (`wrangler-dist/cli.js`); 4.171.0 has the same code for provisioning and custom domains.

---

## 1. Workers, bindings and resource names

There are three Workers. Each name is fixed in its `wrangler.jsonc`, and no id is written there.

### `cad-fun` (production) and `cad-fun-staging` (staging): `apps/hosted/wrangler.jsonc`

| Binding | Kind | Production resource | Staging resource | How it is bound |
|---|---|---|---|---|
| `DB` | D1 | `cad-fun` | `cad-fun-staging` | By `database_name`. The workflow creates it first if missing, and Wrangler finds it by name (source: `D1Handler.isConnectedToExistingResource`) |
| `OAUTH_KV` | KV | namespace titled `cad-fun-oauth` | `cad-fun-staging-oauth` | The workflow finds it by title, or creates it, and then `sed`s its id into the run's own copy of `wrangler.jsonc`. The id is never committed |
| `FILES` | R2 | `cad-fun` | `cad-fun-staging` | By `bucket_name`. The workflow creates it if missing and sets its lifecycle rule |
| `SHARES` | R2 | `cad-shares` | `cad-shares-staging` | By `bucket_name`. The workflow creates it **empty** if missing (see decision D5) |
| `MAIL` | send_email | sender `login@cad.fun` (`allowed_sender_addresses`) | same | No resource. Needs cad.fun onboarded to Email Sending |
| `ACCOUNT` | Durable Object (SQLite) | class `Account` | same | Migration tag `v1` |
| `BUILDER` | Durable Object + container | class `Builder`; container app `cad-fun-builder`, `standard-1`, max 100 | app `cad-fun-staging-builder-staging`, `standard-1`, max 10 | `image: "./builder/Dockerfile"`. `wrangler deploy` builds it with Docker and pushes it to the account's registry (`registry.cloudflare.com`) |
| `LIMIT_ACCOUNT/BUILDS/SIGNIN/PUBLIC` | Rate limit | namespaces 47301–47304 | 47311–47314 | No resource to create |
| `ASSETS` | Static assets | `apps/hosted/viewer` (built by the deploy) | same | The viewer plus `privacy.html` |
| cron | trigger | `17 4 * * *` (the daily sweep) | same | |

- **Vars:**
  - `ORIGIN` / `MCP_ORIGIN`: `https://cad.fun` / `https://mcp.cad.fun` in production, `https://staging.cad.fun` / `https://mcp.staging.cad.fun` in staging.
  - The free-tier limits, the same in both: `FREE_BUILDER_SECONDS` 18000, `FREE_STORED_BYTES` 1 GiB, `BUILD_SECONDS` 300, `IDLE_SECONDS` 90, `MAX_BUILD_BYTES` 256 MiB, `MAX_PACK_BYTES` 8 MiB.
- **Custom domains** (`routes`, `custom_domain: true`): production gets `cad.fun` and `mcp.cad.fun`; staging gets `staging.cad.fun` and `mcp.staging.cad.fun`.
- **workers.dev:** `workers_dev: false`, so neither Worker has a workers.dev address (decision D2). `preview_urls: false`.

### `texttocad-api`: `apps/api/wrangler.jsonc`

- **Bindings:** ratelimits `LIMIT_FORGET` (47401) and `LIMIT_INSTALL` (47402); `CF_VERSION_METADATA`; assets `./public`. There is no storage resource to create.
- **Custom domain:** `api.texttocad.dev`, now in config.
- **workers.dev:** stays on, as before.
- **`keep_vars: true`:** variables set in the dashboard survive deploys.

### `texttocad-docs`: `apps/docs/wrangler.jsonc`

- **Bindings:** none, apart from the static assets `./out` (the `next build` export).
- **Custom domains:** `www.texttocad.dev` and `texttocad.dev`, now in config.
- **workers.dev and previews:** `workers_dev` stays on, and `preview_urls: true` (Deploy Docs `preview` uses it).

### `cad-share` (`apps/share`): not touched

Not to be deployed beside `cad-fun`: `cad.fun` is `cad-fun`'s. Its workflow `deploy-share.yml` stays as it was.

---

## 2. Secrets and variables

### GitHub: repository level

| Name | Kind | Used by | Who creates it, how |
|---|---|---|---|
| `CLOUDFLARE_API_TOKEN` | secret | Deploy Hosted, Deploy API, Deploy Docs, Deploy Share | The owner: Cloudflare dashboard, My Profile or Manage Account, API Tokens. An **account-owned** token with the permissions in section 5 |
| `CLOUDFLARE_ACCOUNT_ID` | secret | all four | The owner: the account's id, from the dashboard |
| `API_ORIGIN` | variable | Deploy API's smoke checks | The owner: `https://api.texttocad.dev` |
| `DOCS_ORIGIN` | variable | Deploy Docs' smoke checks | The owner: `https://www.texttocad.dev` |
| `SHARE_ORIGIN` | variable | Deploy Share only | Not needed if the share service is never deployed |

**Delete afterwards** (Vercel is gone from the tree): `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_API_PROJECT_ID` and
`VERCEL_DOCS_PROJECT_ID`, once the API and docs deploys have run green on Cloudflare. Also delete or disconnect
the two Vercel projects.

### GitHub environments `hosted-staging` and `hosted-production`

Each environment holds its own value for every name below, until the Worker does: Hosted Secrets
(`.github/workflows/hosted-secrets.yml`) copies them onto the Worker, after which they can be deleted from GitHub.

| GitHub env secret | Becomes the Worker secret | Who creates it, how |
|---|---|---|
| `OAUTH_GITHUB_CLIENT_ID` | `GITHUB_CLIENT_ID` | The owner: from the environment's GitHub OAuth app (cad.fun's app for production, staging.cad.fun's for staging) |
| `OAUTH_GITHUB_CLIENT_SECRET` | `GITHUB_CLIENT_SECRET` | The owner: generate a client secret in that OAuth app |
| `OAUTH_GOOGLE_CLIENT_ID` | `GOOGLE_CLIENT_ID` | The owner: the one Google web client's id, the same value in both environments. The workflow checks that it ends `.apps.googleusercontent.com` |
| `OAUTH_GOOGLE_CLIENT_SECRET` | `GOOGLE_CLIENT_SECRET` | The owner: that client's secret, the same value in both |
| `EXPORT_KEY` | `EXPORT_KEY` | The owner: `openssl rand -base64 32` (44 characters), a **different** one per environment. The workflow refuses fewer than 32 characters. Rotating it voids the export links issued in the hour before |

- **How the secrets reach the Worker:** the workflow writes them with `jq -n '{...$ENV...}'` into a `mktemp` file under `$RUNNER_TEMP` (mode 600). It passes the file to `wrangler deploy --secrets-file`, and a `trap` deletes it on exit. They never appear on a command line or in the log.
- **Secrets on later deploys:** a deploy adds or updates those the environment holds. A secret left out of the file is kept, not deleted (source and `--help`). One the environment does not hold must already be on the Worker (`wrangler secret list`, names only), or the deploy stops before deploying, naming it.
- **Moving them out of GitHub:** dispatch Hosted Secrets for the environment. It writes each secret the environment holds onto the Worker with `wrangler secret bulk` (the same 600-mode temp file), and deploys nothing else. Where the Worker does not exist yet, Wrangler creates it as an empty script (`export default { fetch() {} }`) on no route; the workflow turns its workers.dev subdomain off, and the first deploy replaces the script. It then lists the Worker's secret names and fails unless all five are there. After a green run, delete the five from the GitHub environment. To change one later, add just that one to the environment, run Hosted Secrets, and delete it again.
- **Removed:** `COOKIE_KEY` (decision D1).

### Worker variables and secrets per Worker

| Worker | Secrets | Plain variables |
|---|---|---|
| `cad-fun`, `cad-fun-staging` | The five above, put by the deploy | Those in `wrangler.jsonc` (section 1). Nothing else is set by hand |
| `texttocad-api` | `POSTHOG_REGION`, `POSTHOG_PROJECT_KEY`, `POSTHOG_PERSONAL_KEY`, `POSTHOG_PROJECT_ID`. The owner sets them once on the Worker (`npx wrangler secret put` in `apps/api`, or dashboard → Settings → Variables and Secrets). GitHub never holds them. `/v1/health` answers 503 until all four are right, and Deploy API checks it | `CAD_HELD_RELEASES` and `CAD_NOTICES`: plain-text variables The owner sets in the dashboard only when he needs them. `keep_vars: true` keeps them across deploys |
| `texttocad-docs` | none | none |

---

## 3. What Deploy Hosted does

The workflow is `.github/workflows/deploy-hosted.yml`. It runs on dispatch, with input `environment` set to
`staging` or `production`. It runs in the GitHub environment `hosted-<input>`, so production waits for its
reviewer. Concurrency is `deploy-hosted-<input>`, without cancellation. The job timeout is 150 min, because the
OCCT native and wasm builds take 36 and 30 min when their caches are cold.

1. **Check the settings.** The input must be valid, and the two Cloudflare secrets must be present. An `EXPORT_KEY` the environment holds must be at least 32 characters, and a Google client id must have the right form. (A Worker secret the environment does not hold is checked against the Worker in step 14.)
2. **Check out** the repo, without persisting credentials.
3. **Set up dependencies** (`setup-deps`): Python 3.14 and `uv sync`; npm workspaces core, ui, web and hosted; apt packages `libgl1-mesa-dri` and `fonts-dejavu-core`.
4. **Read the environment's names from `wrangler.jsonc`.** It parses the file with TypeScript's JSONC reader and writes `WRANGLER_ENV`, `WORKER`, `ORIGIN`, `MCP_ORIGIN`, `DATABASE`, `KV_TITLE`, `FILES_BUCKET` and `SHARES_BUCKET` to `GITHUB_ENV`. It fails if the custom domains are not exactly the two origins' hosts. Run locally for both environments, it gives the names section 1 lists.
5. **Link libcad's native library**, for Linux x86_64 in the manylinux_2_28 image (`libcad-native from: here`).
6. **Run the hosted tests** (`scripts/test/test-hosted.sh`): typecheck, Vitest in workerd, the privacy render test, then the machine's runner tests.
7. **Build the shared packages** (`npm run build:packages`).
8. **Build the view core's module** (`libcad-wasm`).
9. **Build the viewer** with `CAD_VIEWCORE=required`.
10. **Build the Worker's assets** (`npm --prefix apps/hosted run build`). This copies `apps/web/dist` into `apps/hosted/viewer`, leaving out source maps and writing `_headers`. It also renders `privacy.html` from the docs site's policy.
11. **Build cad's wheel for the machine.** `wheel_contents.py build apps/hosted/builder/wheels --platform manylinux_2_28_x86_64` produces it. The Dockerfile installs `wheels/cad-*-manylinux*_x86_64.whl`.
12. **Create the environment's resources**, each idempotent:
    - **D1:** `d1 list --json`, then `d1 create <name>` if missing.
    - **KV:** `kv namespace list`, then `kv namespace create <title>` if missing. The step fails unless exactly one 32-hex id is found, then writes that id into both `{ "binding": "OAUTH_KV" }` lines of the run's own copy of `wrangler.jsonc`. It checks that there are exactly 2 such lines.
    - **R2:** `r2 bucket info <bucket>` for FILES and SHARES, then `r2 bucket create` for any that is missing.
    - **Lifecycle:** `r2 bucket lifecycle set <FILES> --file files-lifecycle.json --force`.
13. **Apply the migrations:** `wrangler d1 migrations apply DB --remote --env=<"" | staging>`. In CI it does not prompt, and it takes a backup before applying.
14. **Deploy:** each of the five Worker secrets the environment does not hold must be among the Worker's (`wrangler secret list --name <worker>`), else it stops here. Then `wrangler deploy --env=<"" | staging> [--secrets-file <tmp>] --containers-rollout immediate`, the file passed only when it holds any. This one command:
    - builds and pushes the image;
    - uploads the Worker and its assets;
    - sets the secrets;
    - attaches the custom domains;
    - sets the cron.
15. **Smoke checks**, each retried every 5 s for up to 5 min to allow for the first certificate:

    | Check | Expect |
    |---|---|
    | `GET $ORIGIN/` | 302 to `https://www.texttocad.dev/` |
    | `GET $ORIGIN/privacy` | 200 |
    | `GET $ORIGIN/v1/account` | 401 |
    | `GET $ORIGIN/v1/shares/AAAAAAAAAAAAAAAAAAAAAA` | 404 |
    | `PUT` the same path | 410 |
    | `GET $ORIGIN/.well-known/oauth-authorization-server` | 200 |
    | `GET $MCP_ORIGIN/.well-known/oauth-protected-resource/mcp` | 200 |
    | `POST $MCP_ORIGIN/mcp` | 401 |
    | `GET $ORIGIN/signin` | 200, and links to both `/signin/github?` and `/signin/google?`. This proves the client ids reached the Worker |

Deploy API and Deploy Docs keep their earlier shape. The only change is that each `wrangler deploy` now also
attaches the custom domains in its config.

---

## 4. DNS records, custom domains, routes and email records

### Created by `wrangler deploy` (custom domains)

| Zone | Hostname | Worker | Created by |
|---|---|---|---|
| cad.fun | `cad.fun` | `cad-fun` | Deploy Hosted (production) |
| cad.fun | `mcp.cad.fun` | `cad-fun` | Deploy Hosted (production) |
| cad.fun | `staging.cad.fun` | `cad-fun-staging` | Deploy Hosted (staging) |
| cad.fun | `mcp.staging.cad.fun` | `cad-fun-staging` | Deploy Hosted (staging) |
| texttocad.dev | `api.texttocad.dev` | `texttocad-api` | Deploy API (it runs on every push to main that touches `apps/api`, or on dispatch) |
| texttocad.dev | `www.texttocad.dev` | `texttocad-docs` | Deploy Docs (production only; a preview attaches nothing) |
| texttocad.dev | `texttocad.dev` (apex) | `texttocad-docs` | Deploy Docs (production) |

- **The records Cloudflare makes:** the docs say Cloudflare "will create DNS records … pointing directly to your Worker". It also creates an **Advanced Certificate** for each hostname, which covers the two-level `mcp.staging.cad.fun` too, according to the docs.
- **Record type (unconfirmed):** the docs page does not name the record type. In the dashboard these appear as read-only, proxied records of type **"Worker"** under the hostname; that is from past behaviour, not from the docs page. No A, AAAA or CNAME is created that you could edit.
- **No other routes:** no zone routes (`pattern/*`) are created; every route is a custom domain.
- **If a domain is removed later:** deleting a custom domain does **not** delete its Advanced Certificate. Delete that by hand (docs).
- **Existing records:** the docs say "You cannot create a Custom Domain on a hostname with an existing CNAME DNS record".
  - Wrangler's code differs (source). When it runs non-interactively, as in CI, it sends `override_existing_dns_record: true` and `override_existing_origin: true`. In a TTY it asks you instead.
  - So the deploy *may* replace a conflicting record by itself. That is **not confirmed by the docs**, so the safe order in section 6 deletes the old records first.
- **cad.fun has no records today, so nothing conflicts there.**

### DNS changes on texttocad.dev (Vercel's records)

These are by hand, just before the first Cloudflare deploy of each Worker.

| Delete | Why |
|---|---|
| `api` CNAME (to Vercel) | Before Deploy API attaches `api.texttocad.dev` |
| apex `texttocad.dev` A or ALIAS record (Vercel's, e.g. 76.76.21.21) | Before Deploy Docs attaches the apex |
| `www` CNAME (`cname.vercel-dns.com`) | Before Deploy Docs attaches `www` |
| any `_vercel` TXT verification records | Housekeeping, any time after |

The site is down from the moment a record is deleted until the deploy finishes, typically a few minutes.
Section 6 orders the steps to keep that short.

### Email Sending onboarding records for cad.fun

Cloudflare adds these when you onboard (from the docs):

| Type | Name | Value |
|---|---|---|
| MX | `cf-bounce.cad.fun` | `route1.mx.cloudflare.net`, `route2.mx.cloudflare.net`, `route3.mx.cloudflare.net` (priorities assigned by Cloudflare) |
| TXT (SPF) | `cf-bounce.cad.fun` | `v=spf1 include:_spf.mx.cloudflare.net ~all` |
| TXT (DKIM) | `cf-bounce._domainkey.cad.fun` | `v=DKIM1; h=sha256; k=rsa; p=…` (Cloudflare's key; its selector is Cloudflare's) |
| TXT (DMARC) | `_dmarc.cad.fun` | `v=DMARC1; p=reject;`. It is added only where no DMARC record exists, and you can edit it |

- **Return path:** the envelope sender, the return path, is on `cf-bounce.cad.fun`; that is why the MX and SPF records sit there.
- **Email Routing is not needed.** Sending and Routing are configured separately. Nothing gets an MX on the apex `cad.fun`, so mail *to* `login@cad.fun` bounces. That is fine for a no-reply sender.
- **How to onboard:** dashboard → Compute → Email Service → Email Sending → Onboard Domain → `cad.fun`. DNS takes 5–15 min, and up to 24 h.
- **Binding config:** `send_email: [{ name: "MAIL", allowed_sender_addresses: ["login@cad.fun"] }]` with no destination restriction. This is correct for Email Service: the docs show the same shape, and a binding without a destination restriction reaches any recipient on Workers Paid.
- **The code was already correct, so nothing changed there.** `env.MAIL.send({ from: { name, email }, to, subject, text })` is the documented builder form, and the `{email, name}` sender has been supported since 2026-05-28.
- **Status:** Email Sending has been in **public beta since 2026-04-16**, and the changelog announces no GA. Workers Free can only send to verified addresses; any recipient needs Workers Paid, which the account has.
- **Limits:** new accounts start on "a conservative daily quota" that grows with reputation; no number is published. You can raise it with the limit-increase form.
- **Before onboarding:** sending fails with `E_SENDER_DOMAIN_NOT_AVAILABLE` and the sign-in page shows its error; the deploy itself does not fail. Onboard before launch.

---

## 5. API token: minimum permissions

Make an **account-owned** token on the account that holds cad.fun and texttocad.dev.

| Scope | Permission | Needed for |
|---|---|---|
| Account | Workers Scripts: Edit | deploying every Worker, and its secrets |
| Account | Workers KV Storage: Edit | `kv namespace list/create` |
| Account | Workers R2 Storage: Edit | `r2 bucket info/create`, `r2 bucket lifecycle set` |
| Account | D1: Edit | `d1 list/create`, `d1 migrations apply --remote` |
| Account | Containers: Edit | building and pushing the image, and the container application |
| Zone `cad.fun` | Workers Routes: Edit | its four custom domains |
| Zone `texttocad.dev` | Workers Routes: Edit | its three custom domains |
| Zones `cad.fun`, `texttocad.dev` | Zone: Read | Wrangler resolves each domain's zone by name |

**Unconfirmed, in case the first run fails with 403:**

- **Cloudchamber: Edit.** Containers used to sit under Cloudchamber; the permissions list still has both.
- **Account Settings: Read.** The "Edit Cloudflare Workers" template includes it.
- **DNS: Edit and SSL and Certificates: Edit** on both zones. Cloudflare's Workers authorization docs say custom domains need only Workers Routes, but Cloudflare does create DNS records and certificates for them.

If you want one token and no fuss, start from the **"Edit Cloudflare Workers"** template. Add D1 Edit and
Containers Edit, and scope its zones to exactly `cad.fun` and `texttocad.dev`.

---

## 6. One-time manual steps, in order

1. **Review and merge** the change. Merging to main triggers **Deploy API** (it runs on any `apps/api/**` change). Unless steps 2–4 and 9 are done first, it will fail (missing `API_ORIGIN`, or a token without Workers Routes on texttocad.dev), or it will attach `api.texttocad.dev` over Vercel's record (see section 4). If you want to control the timing, do steps 2–4 before merging, or temporarily disable the Deploy API workflow in the Actions tab.
2. **Create the API token** (section 5). Put it in `CLOUDFLARE_API_TOKEN`, and the account id in `CLOUDFLARE_ACCOUNT_ID`; replace them if they already exist.
3. **Set the repository variables** `API_ORIGIN=https://api.texttocad.dev` and `DOCS_ORIGIN=https://www.texttocad.dev`.
4. **Onboard cad.fun to Email Sending** (section 4). Wait until the dashboard shows it verified.
5. **Check the OAuth apps:**
   - GitHub: the production app's callback is `https://cad.fun/signin/github/callback`; the staging app's is `https://staging.cad.fun/signin/github/callback`.
   - Google web client: the redirect URIs are both origins' `/signin/google/callback`; the authorized domain is `cad.fun`; the privacy policy link is `https://cad.fun/privacy`.
6. **Generate the secrets.** Run `openssl rand -base64 32` twice, one value per environment, for `EXPORT_KEY`. Generate a client secret in each GitHub OAuth app, and copy the Google client secret.
7. **Fill in the environments:**
   - `hosted-staging`: the five secrets, staging's values.
   - `hosted-production`: the five secrets, production's values. Keep its required reviewer.
   - *Then, optionally:* run Hosted Secrets for each (`gh workflow run hosted-secrets.yml --ref main -f environment=staging`, then `production`) and, once each is green, delete the five from that environment. The deploys below then keep what the Workers hold.
8. **Deploy staging:** `gh workflow run deploy-hosted.yml --ref main -f environment=staging`. Then:
   - sign in on `https://staging.cad.fun/signin` with GitHub, Google and an email code;
   - push a file with `cad`, with `CAD_REMOTE_URL` or the `remote` setting pointing at staging;
   - run a build so the container starts.
9. **API:** delete the `api` CNAME on texttocad.dev, then immediately dispatch `gh workflow run deploy-api.yml --ref main`. Then set the four `POSTHOG_*` Worker secrets (`npx wrangler secret put …` in `apps/api` with the token in the env, or in the dashboard), and run Deploy API again until `/v1/health` is green.
   - *Alternative:* set the POSTHOG secrets first with `wrangler secret put`, which creates the Worker, so that the first deploy is already healthy.
10. **Docs:** delete the apex and `www` records on texttocad.dev, then immediately dispatch `gh workflow run deploy-docs.yml --ref main`.
11. **Deploy production:** `gh workflow run deploy-hosted.yml --ref main -f environment=production`, then approve it in the environment's review.
12. **Clean up:** delete the GitHub secrets `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_API_PROJECT_ID` and `VERCEL_DOCS_PROJECT_ID`, and any `_vercel` TXT records. Remove the Vercel projects.

---

## 7. What costs money

| Item | Cost |
|---|---|
| Workers Paid | **$5 / month** per account, already in place. It includes 10M requests and 30M CPU-ms a month (standard), and is the base for Durable Objects, Containers and the rest |
| Containers (`standard-1`: ½ vCPU, 4 GiB, 8 GB disk) | Included each month: 25 GiB-hours of memory, 375 vCPU-minutes and 200 GB-hours of disk. Beyond that: $0.0000025 per GiB-s, $0.000020 per vCPU-s and $0.00000007 per GB-s. One machine awake for an hour costs about $0.036 in memory, up to $0.036 in CPU and $0.002 in disk, so **≈ $0.07/hour** at most. The free tier lets each account keep its machine awake 5 h a month, so at most ≈ $0.37 per fully used account a month. The included amount covers about 6 machine-hours. Egress is free up to 1 TB in NA/EU, then $0.025/GB. Machines sleep after 90 s idle. Production allows at most 100 machines at once, staging 10 |
| Durable Objects | Billed separately from Containers. Paid includes 1M requests and 400k GB-s a month, plus SQLite storage. Negligible at launch  |
| R2 | 10 GB-month free, then $0.015/GB-month; Class A operations $4.50/M, Class B $0.36/M; free egress. Each account may store 1 GiB, so cost scales with active accounts |
| D1 | Paid includes 25B rows read, 50M rows written and 5 GB storage a month. Negligible at launch |
| KV | Paid includes 10M reads and 1M writes a month. Sign-ins, tokens and codes stay well under that |
| Email Sending | Paid includes **3,000 emails a month** per account, then **$0.35 per 1,000**. Each email sign-in sends one mail; the code caps them at 5 an hour per address and 20 per client address |
| Advanced Certificates for custom domains | No separate charge is stated on the custom-domains page, and none is expected |
| Container image storage | **Not stated** on the image-management page. The image is about 482 MB compressed, and each deploy pushes only the layers that changed |
| GitHub Actions | One cold Deploy Hosted run is up to ~2 h of ubuntu-latest time; warm runs take much less. Free on a public repository |

---

## 8. Decisions to check

- **D1. COOKIE_KEY is removed from the docs and the config comment.**
  - No code reads it. It was meant for "remembering an app's consent", which is the OAuth provider's `remember` option, and that option needs a ≥32-character secret.
  - The consent page does not remember consent: every authorization asks again.
  - Remembering consent stays in the design's "not built yet" list, without naming a secret.
- **D2. `workers_dev: false` on cad-fun and cad-fun-staging.** The service answers only on its own origins. The workers.dev address would serve the same Worker under an origin that matches neither its OAuth issuer nor its cookies. api and docs keep workers.dev on, as before.
- **D3. The KV namespace is found or created by title in the workflow, rather than left to Wrangler's automatic provisioning.**
  - Wrangler would name it `cad-fun-oauth-kv` and reuse it only through the deployed Worker's existing binding (source: `KVHandler.canInherit`).
  - A failed *first* deploy would then leave a namespace that no Worker binds. The next run would try to create it again and fail with "title already exists" (code 10014).
  - D1 and R2 don't have this problem: Wrangler finds them by name.
  - The cost of this choice is a `sed` on the run's copy of `wrangler.jsonc`, guarded by a check that the expected line appears exactly twice.
- **D4. The lifecycle file replaces *all* of the FILES bucket's rules on every deploy.**
  - It has two rules: `x/` deleted after 1 day (86400 s), and incomplete multipart uploads aborted after 7 days.
  - The second keeps the default rule a new bucket gets, which `lifecycle set` would otherwise remove.
  - Any rule added in the dashboard is overwritten.
- **D5. SHARES (`cad-shares`) is kept and created empty.**
  - Wrangler 4.167.0 does **not** fail when a bound bucket is missing; it creates it (source: `R2Handler`, which provisions a named bucket that does not exist). The workflow now creates it explicitly as well.
  - With an empty bucket, every earlier share link (`/<id>`, `/<id>.zip`, `/v1/shares/<id>…`) answers 404 `not_found` ("expired, deleted, or never existed"); `DELETE` answers the same; `PUT` answers 410. Nothing breaks, and the empty bucket costs nothing.
  - If no earlier share bucket exists anywhere, the legacy reader is dead code serving no one.
  - **Recommendation:** decide whether any earlier links ever existed. If they did, they are in a bucket on another account and can't be read from here. If they didn't, remove `src/legacy`, the SHARES binding and `apps/share` in a follow-up change. The feature is not removed here.
- **D6. `--containers-rollout immediate`.** Every running machine moves to the new image at once, instead of gradually. A build that is running is cut off; the design already says "a deploy fails `machine`". This keeps the Worker's code and the image in step.
- **D7. The machine's wheel is built inside Deploy Hosted** (libcad-native `from: here`, then `wheel_contents.py build`), not downloaded from a wheels-workflow run, because that workflow is not reusable. Like the wheels workflow, the wheel carries no bundled viewer (`_static`); the machine never serves pages.
- **D8. /privacy serves the whole text-to-cad privacy policy** (the one that covers cad.fun), not only a hosted section.
  - **Source:** at build time, `apps/hosted/privacy.mjs` compiles `apps/docs/src/app/privacy-policy/page.tsx` and its `@/components/legal-page.tsx` with TypeScript into plain HTML.
  - **What it outputs:** only the allowed prose elements; class attributes are dropped; site paths are made absolute to `https://www.texttocad.dev`; only https, mailto and # links are allowed. An unknown element or import fails the build.
  - **What /privacy returns:** the Worker wraps it as one of its own pages (no script, CSP `default-src 'none'`). The "← text-to-cad" link goes to texttocad.dev.
  - **Where:** only on `cad.fun` and `staging.cad.fun`, not on the mcp hosts, which serve MCP only.
  - **Wording:** the page says "this website, texttocad.dev" in its opening paragraph, because the same text is served on cad.fun.
- **D9. Both texttocad.dev and www.texttocad.dev serve the docs site directly.** Vercel used to redirect the apex to www; `releases.md` notes that PowerShell 5.1 does not follow that redirect. Serving both directly is better for the install commands. If you want the apex → www redirect back for SEO, add a zone Single Redirect rule; it runs before the Worker.
- **D10. No GitHub environments and no staging for api and docs.**
  - Deploy API deploys on every push to main.
  - Release Publish calls Deploy Docs with `workflow_call`, so a reviewer gate on an environment would hold up every release.
  - Docs already has previews.
  - Only custom domains in config were added, matching the hosted shape.
- **D11. Wrangler stays at 4.167.0**, the repo's existing pin, rather than 4.171.0 from 2026-12-03. The code paths compared are identical.
- **D12. Google's client is the same in both environments.** The workflow takes the same `OAUTH_GOOGLE_*` names in each environment, so you enter the same values twice.

---

## 9. Not confirmed from the docs (marked)

- **The DNS record type** custom domains create: believed to be "Worker", read-only and proxied, from past dashboard behaviour. The docs page doesn't say.
- **Whether a CI deploy replaces an existing CNAME or A record** at a custom-domain hostname. Wrangler sends the override flags (source), but the docs say a CNAME blocks a custom domain. The safe path is to delete the records first.
- **Token permissions:**
  - whether **Containers: Edit** alone suffices, or Cloudchamber is needed too;
  - whether **Zone: Read** and **DNS/SSL Edit** are needed beside Workers Routes.
- **`wrangler versions upload` (docs previews) with `routes` in config.** Believed to ignore routes, since triggers are only published by `deploy`; not found in the source.
- **Email Sending's daily quota** for a new account (not published), and whether onboarding a zone with no MX on the apex has any side effect (not stated).
- **Image storage cost** in the containers registry (not stated).
- **Durable Objects, R2, D1 and KV prices:** Their pricing pages were not re-read. The figures above are their standard Workers Paid prices.
- **The `cad-shares` bucket's history:** Not checked: whether any earlier bucket or links exist on another account (there was no API access).

---

## 10. Follow-ups

- **Privacy policy, export retention.** The policy (section 6, "the account's machine") says an export link lasts an hour and that "cad.fun deletes the export's record after a day". It does not say the **exported file** is deleted after a day. The lifecycle rule now does that in every deploy. Add to that sentence something like "… and the exported file itself after a day". Left for the policy's own change.
- **Legacy share reader and `apps/share`:** see D5.
- **Remembering consent:** see D1. If it's built, it needs a new secret, which should be added to the environments and the workflow.
- **Terms of service:** Google's brand verification may ask for a homepage and terms on the authorized domain. `cad.fun/` redirects to texttocad.dev, and no `/terms` exists on cad.fun.

---

