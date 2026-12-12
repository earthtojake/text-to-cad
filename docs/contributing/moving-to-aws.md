# Moving to AWS

Everything the project deploys is on AWS in the tree: the hosted service and the project's site, which it serves
(`apps/hosted`, `apps/docs`: the stack `cad-fun-<stage>`), and the API (`apps/api`: the stack
`texttocad-api-<stage>`). This page is the switch itself: the ordered steps that move the three addresses people and
installed copies use from the Cloudflare Workers that answered them, without a moment in which an update check, a
telemetry batch or an install command goes unanswered for longer than a DNS change takes. It is done once, by the
owner, and it is also how to go back.

| Address | Before | After |
| --- | --- | --- |
| `cad.fun` | not pointed anywhere | the hosted service's distribution: the project's site signed out, the service signed in |
| `texttocad.dev`, `www.texttocad.dev` | the Worker `texttocad-docs` (the site) | the same distribution: every read sent to the same path at `cad.fun`, the install command's three files answered in place |
| `api.texttocad.dev` | the Worker `texttocad-api` | the API's distribution |

DNS for both domains stays at Cloudflare, as records alone. Nothing here is a registrar or name-server change.

**What must keep answering, and what a gap costs.** Every installed cad from 0.11.12 to 0.11.18 asks
`api.texttocad.dev/v1/releases` once an hour, and every release from 0.7.12 reads `/v1/versions` or `/v1/notices`: a
check that fails is silent and tried again an hour later. A telemetry batch that is not taken is kept by its sender
and sent again. The install command (`curl -fsSL https://texttocad.dev/install.sh | sh`, `irm
https://www.texttocad.dev/install.ps1 | iex`) fails outright if its address does not answer, and `install.sh` fetches
`install.py` from beside itself. So a gap of seconds costs a handful of failed installs and nothing else; the steps
below hold it to that.

**Until the switch, Cloudflare's copies are frozen.** From the merge of this change on, `Deploy Docs` and `Deploy
API` deploy to AWS, and nothing deploys to the Workers again: the site at `texttocad.dev` keeps the pages, the header
version and the install command of its last deploy, and the Worker `texttocad-api` keeps the receiver it has. So do
the switch before the first release whose install command differs from the one the Worker serves, and before a
release that sends a telemetry schema the old receiver does not read (it answers such a batch `503`, and senders
keep it: nothing is lost, but nothing arrives). Doing it before the release that carries this change ships is
simplest.

## Who does what

Only the owner can do these, and each is marked **(owner)** below: anything at Cloudflare (DNS records, a Worker's
custom domains, the zone's TLS mode); requesting certificates for the real domains; updating the deploy role's stack
(it makes IAM policies); putting the API's PostHog settings; the first deploy of each production stack with its
domain; the sign-in providers' consoles; GitHub's environments, variables and secrets; approving a production
deployment. Everything else is a workflow, or a command anyone with the stage's operator credentials can run.

`$api` is `scripts/deploy/api_aws.py`, `$hosted` is `scripts/deploy/hosted_aws.py`, each with the AWS CLI's
credentials and region for production in the environment.

## 1. Before anything changes for anyone

Nothing in this part is visible to a visitor or an installed copy. Stop after any step and nothing is worse.

1. **The deploy role, updated (owner).** Each stage's role stack, from the file as it is now, with the parameters
   it already has: it gains what the API's deploy needs and the API's own boundary.

   ```bash
   aws cloudformation deploy --stack-name cad-fun-<stage>-deploy-role --template-file apps/hosted/deploy-role.yaml \
     --capabilities CAPABILITY_NAMED_IAM --parameter-overrides Stage=<stage> Repository=<owner>/<name>
   ```

   (`--parameter-overrides` keeps every parameter it does not name. If the stack has `Edge`, empty it for step 3's
   first deploys, `Edge=`, and give it again in step 6.)
2. **The certificates (owner).** Two, both in us-east-1, validated by DNS:

   ```bash
   $hosted certificate --stage production --domain cad.fun --former texttocad.dev --former www.texttocad.dev
   $api certificate --stage production --domain api.texttocad.dev
   ```

   Each prints its validation records: three `CNAME`s for the first (one in the zone `cad.fun`, two in
   `texttocad.dev`), one for the second. Create each at Cloudflare exactly as printed, **DNS only** (grey cloud).
   Where a zone has `CAA` records, it needs one that allows `amazon.com`. Run each command again until it says
   `ISSUED` (minutes, usually). Keep the validation records for good: ACM renews by them.
3. **The API on AWS, beside the Worker (owner).** The stack, on its own host name though no DNS names it yet:

   ```bash
   $api deploy --stage production --domain api.texttocad.dev
   ```

   Then its settings. PostHog's four are the same project's as the Worker's, so nothing moves in PostHog; a secret
   of the Worker cannot be read back, so take the region, the project key and the project id from PostHog, and make
   a new personal API key there (`person:write` and `project:read`, scoped to the project). Copy
   `CAD_HELD_RELEASES` and `CAD_NOTICES` from the Worker's variables as they are (Workers & Pages, `texttocad-api`,
   Settings, Variables and Secrets), where either is set:

   ```bash
   POSTHOG_REGION=... POSTHOG_PROJECT_KEY=... POSTHOG_PERSONAL_KEY=... POSTHOG_PROJECT_ID=... \
     CAD_HELD_RELEASES='...' CAD_NOTICES='...' $api settings --stage production
   ```
4. **The API checked against the Worker.** `<api>` is the host of the stack's `DistributionAddress`
   (`<id>.cloudfront.net`). The first asks AWS by the real name before DNS does; the rest must match the Worker byte
   for byte:

   ```bash
   aws_api() { curl -s --connect-to api.texttocad.dev:443:<api>:443 "https://api.texttocad.dev$1" "${@:2}"; }
   aws_api /v1/health                       # {"ok":true}
   for path in /v1/releases /v1/versions /v1/notices /robots.txt /v1/nothing; do
     diff <(curl -s "https://api.texttocad.dev$path") <(aws_api "$path") && echo "$path: the same"
   done
   aws_api /v1/events -X POST -H 'content-type: application/json' -d '{}' -w ' %{http_code}\n'   # 400, as the Worker
   ```

   A feed that differs is a hold or a notice not copied (step 3), or PyPI read minutes apart: ask again.
5. **The site and the service on AWS, on their names (owner for the first, with the domain).** The production stage
   of the hosted service as [its README](../../apps/hosted/README.md#a-stage-on-its-own-domain) has it (the mail
   identity and the sign-in providers' callbacks for `cad.fun` are steps 4 and 5 there), deployed with the project's
   earlier hosts beside its own:

   ```bash
   $hosted deploy --stage production --image --domain cad.fun --former texttocad.dev --former www.texttocad.dev
   ```

   then the site for that origin: the workflow `Deploy Hosted (AWS)` on production (which keeps the domain and the
   earlier hosts, and puts the site), or that README's step 8 by hand. Check, with `<site>`
   the host of that stack's `DistributionAddress`:

   ```bash
   at() { curl -s -o /dev/null -w '%{http_code} %{content_type} %{redirect_url}\n' --connect-to "$1:443:<site>:443" "https://$1$2"; }
   at cad.fun /                             # 200 text/html; charset=utf-8
   at cad.fun /docs/install                 # 200 text/html; charset=utf-8
   at cad.fun /terms                        # 200 text/html; charset=utf-8
   at texttocad.dev /install.sh             # 200 text/plain; charset=utf-8, no redirect
   at www.texttocad.dev /install.ps1        # 200 text/plain; charset=utf-8, no redirect
   at texttocad.dev /install.py             # 200 text/plain; charset=utf-8, no redirect
   at texttocad.dev /docs/install           # 308 ... https://cad.fun/docs/install
   at www.texttocad.dev /privacy-policy     # 308 ... https://cad.fun/privacy-policy
   at texttocad.dev '/?a=1'                 # 308 ... https://cad.fun/?a=1
   diff <(curl -s --connect-to texttocad.dev:443:<site>:443 https://texttocad.dev/install.sh) scripts/install/install.sh && echo the same
   ```

   and a sign-in at `cad.fun` once step 7 has pointed it, as that README's smoke checks have it.
6. **The role held to what was made (owner).** Step 1's command again with `Edge`, the ARNs of the hosted stack's
   four CloudFront resources and the API stack's three (`apps/hosted/deploy-role.yaml`'s head says how to list
   them). From here `Deploy API`, `Deploy Docs` and `Deploy Hosted (AWS)` deploy production through the role.

## 2. The switch

Each host is moved only after AWS has answered for it by name (steps 4 and 5). All of it is at Cloudflare **(owner)**.
First, once: the zones' TLS mode (SSL/TLS, Overview) must be **Full (strict)** for the two-step move below; under
Flexible, Cloudflare would ask CloudFront over plain HTTP and be sent back to HTTPS for ever.

**Why two steps a host.** A Worker's custom domain is a record Cloudflare answers with its own edge's addresses,
kept by resolvers for five minutes. Replace it with a DNS-only record at once and, for those five minutes, some
callers still reach Cloudflare's edge, which no longer has anything at that name. So each host is first made a
**proxied** record (orange cloud) to the distribution: the same edge addresses go on answering, now by asking
CloudFront. Ten minutes later it is made **DNS only**, and callers move to CloudFront as their resolvers ask again;
both paths give the same answer meanwhile. While a host is proxied, CloudFront sees Cloudflare's address in place of
the caller's, so the API's limits by address and its countries are Cloudflare's for those minutes: keep them few.

7. **`cad.fun`.** Nothing answered there before, so one step: a `CNAME` at the apex to `<site>` (Cloudflare flattens
   it), **DNS only**. Check `curl -sI https://cad.fun/` (200, `server: CloudFront` or an `x-amz-cf-id` header), then
   the hosted README's smoke checks. It goes first: the earlier hosts will send people here.
8. **`api.texttocad.dev`.** In Workers & Pages, `texttocad-api`, Settings, Domains & Routes: remove the custom domain
   `api.texttocad.dev`; at once, in the zone's DNS, add `CNAME` `api` to `<api>`, **proxied**. (The seconds between
   the two are the only gap. The Worker itself is untouched and still answers at its `workers.dev` address.) Check:

   ```bash
   curl -s https://api.texttocad.dev/v1/health          # {"ok":true}
   curl -sI https://api.texttocad.dev/v1/releases | grep -i -E 'x-amz-cf-id|x-cache'   # CloudFront answered
   ```

   Ten minutes later, edit the record to **DNS only**, and check the same two again.
9. **`texttocad.dev` and `www.texttocad.dev`.** The same, for each of the Worker `texttocad-docs`'s two custom
   domains: remove it, add the record (`CNAME` at the apex, flattened, and `CNAME` `www`, each to `<site>`),
   **proxied**; check; ten minutes later, **DNS only**; check again:

   ```bash
   curl -fsSL https://texttocad.dev/install.sh | head -5                      # the installer, no redirect
   curl -s -o /dev/null -w '%{http_code}\n' https://www.texttocad.dev/install.ps1    # 200
   curl -s -o /dev/null -w '%{http_code} %{redirect_url}\n' https://texttocad.dev/docs/install   # 308 https://cad.fun/docs/install
   ```

   Then one real install on a clean machine from each command, as a release's rehearsal does
   (`gh workflow run install-linux.yml -f published=true`, `install-windows.yml` likewise).

## Going back

Each host goes back alone, in a minute, for as long as its Worker is not deleted: delete the host's `CNAME`, and add
the custom domain to the Worker again (Workers & Pages, the Worker, Settings, Domains & Routes, Add, Custom domain).
The Worker answers as it did, with the settings it kept. `cad.fun` goes back by deleting its record. On AWS nothing
needs undoing; to take a name off a stack all the same, `$api deploy --stage production --no-domain` and `$hosted
deploy --stage production --no-domain`.

Going back loses nothing: both receivers write to the same PostHog project, the site is static, and the API keeps no
state but a minute's counts and the feedback people send, which stays where it was sent: in the Worker's D1 database
and R2 bucket while the Worker answered, in the stack's table and bucket ([Reading
feedback](../../apps/api/README.md#reading-feedback)) once AWS did. Read both until the Worker is deleted.

## After

Once the three hosts have answered from AWS for a week:

- **GitHub (owner):** delete the secrets `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` and the variables
  `DOCS_ORIGIN` and `API_ORIGIN`. No workflow reads them.
- **Feedback (owner):** before `texttocad-api` is deleted, export what its D1 database (`feedback`) and R2 bucket hold
  and has not been dealt with (`wrangler d1 export`, and the bucket's objects); then delete the database and the
  bucket, which outlive the Worker.
- **Cloudflare (owner):** delete the Workers `texttocad-docs` and `texttocad-api` (their `workers.dev` addresses go
  with them, and with `texttocad-api` its secrets and its two rate-limit bindings); revoke the API token the deploys
  used; delete any rate limiting rule of the zone `texttocad.dev` over `/v1/*` (a DNS-only record is not behind
  it); turn off Web Analytics for the zone (it counted visits by a beacon Cloudflare added to the pages it served,
  and serves none now). Keep both zones and every record in them, the certificates' validation records among them.
- **PostHog (owner):** revoke the personal API key the Worker held.
- **The privacy notice** (`apps/docs/src/app/privacy-policy/page.tsx`) names both hosts while both serve; once the
  Workers are gone, whether Cloudflare, which still answers the domains' DNS, stays named there is the owner's to
  decide.
- **Visits** are no longer counted by anything; a counter, if one is wanted, is a decision of its own.

## What this page has not been run against

The AWS half was deployed and checked on a staging stage with no domain. The Cloudflare half (step 2, and going
back) is written from how custom domains and proxied records behave and has not been rehearsed on the live zones:
read each step there against the dashboard as it is that day.
