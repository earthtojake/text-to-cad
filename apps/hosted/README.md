# Hosted

`cad.fun`, the hosted service: the account that keeps the files `cad push` publishes, its viewer page and its MCP
server, on AWS, in Python: the local viewer service's API, answered from accounts' documents kept in S3 and DynamoDB,
by a Lambda function behind CloudFront, with two more functions, of one container image, that run an account's builds
and the command's verbs. What it does and how is [docs/design/hosted.md](../../docs/design/hosted.md); this page is
how to work on it and deploy it.

Two parts:

- the service: the functions' code (`service/`), the CAD functions' image (`Dockerfile`), the stack
  (`template.yaml`), the role a stage is deployed with (`deploy-role.yaml`) and the site's build (`site.mjs`);
- `site/`: the service's own pages, its words and drawing whatever serves them: the terms, the privacy policy, the
  acceptable use rules and the report form, in the frame they are shown in (the project's site's header and footer,
  its logo, the palette), and the guide to connecting an agent that the viewer's home shows. `site.mjs` writes them
  into the site a stage's deploy puts in its bucket, around the project's site.

**One site.** The service and the project's site (`apps/docs`) answer on one address, from one bucket through one
distribution. The site is the docs site's static export, built for the stage's origin; `site.mjs` lays it out as it
is served (each page at its address with no `.html`, with its content security policy; the homepage as
`landing.html`). `/` is the site's homepage for a browser signed in to no one, and a redirect to `/home` for one that
carries a session (decided at the edge, by the cookie's presence alone: a session that turns out to be dead is sent
back from `/home` to `/` with the cookie cleared, so it ends at the homepage). Every path that is no route of the
service's is the bucket's to answer; where it holds no file, the function answers with the site's redirect for that
path (its `redirects.json`) or its own 404 page (`cad_fun/function.py`'s `site_missing`, reached as the second
origin of an origin group: a 403 or 404 from the bucket alone, never an answer of the service's API). The project's
earlier addresses, `texttocad.dev` and `www.texttocad.dev`, are the same distribution's other names
(`FormerDomains`): a read there is sent to the same path at the stage's own host, except the install command's three
files, which are answered in place for good ([A stage on its own domain](#a-stage-on-its-own-domain)). A change to
the site's pages alone is deployed by `Deploy Docs`; `Deploy Hosted (AWS)` builds and puts all of it.

**MAY DEPEND ON** — for the service: the `cad` package's source (`packages/cad/src`), through `cad.hosted` alone (and
the root's `__version__`), which names what it depends on in cad and nothing twice: the API's wire, handlers and
what a backend holds, the document types, MCP's protocol and the command's catalogue of verbs, sharing's rules, a
request and its answer, and the viewer service's own functions its backend calls; the Python standard library; and, in the API's functions alone, boto3, which Lambda's Python runtime carries.
The CAD functions' image holds the `cad` package itself, as its wheel, with its `build123d` and `trimesh` extras, and
no AWS SDK. For `site/` and `site.mjs`: the docs site's static export (`apps/docs/out`, built by `npm run
build:docs` for the stage's origin), which is the project's site as the stage serves it, its logo and icons among
its files (`apps/docs/public/brand/`, `apps/docs/public/favicon.*`); the install guide's routes (`docs/install.md`),
which the guide to connecting an agent is made from (`apps/docs/src/cad-fun/connect-guide.ts`, its shape and reader
`@cad/core/connect`'s, taken from source); and the project's palette (`packages/ui/src/styles/palette.css`), which
every page wears. The build and its tests need the `apps/docs` workspace installed beside this one. Nothing of any
other app.

**DEPENDED ON BY** — nothing in the repo imports it.

```
service/cad_fun/            # the API function's code (the package the function runs, with the cad it imports)
  app.py                    # the app: the API's one route table (cad's), answered from an account's documents
  backend.py                # the service's backend: what the API's handlers are answered from here
  page.py                   # the viewer's page at /home and /p/<id>: its headers, sign-in, the page of nothing
  storage.py                # an account's bytes (S3, by SHA-256), documents and change feed (DynamoDB); commits
  who.py                    # who is asking: a personal token, an access token or the browser's session
  auth/                     # sign-in and the account (routes.py: all of their routes; pages.py: their pages, in
                            # the site's frame, which the site's build writes out as frame.py)
  function.py               # the Lambda entry: an HTTP API's request in, the route table's answer out
  events.py                 # what changed of what a reader names since its cursor, from the account's feed
  event_socket.py           # /api/events as a WebSocket: the WebSocket API's routes, the connections it holds
  publisher.py              # the feed's stream: each change said to the account's sockets that watch it
  sweeper.py                # an account's deletion in the background, and the sweep of bytes no document names
  tasks.py                  # the task mechanism: a build or a verb started, read, canceled and settled; /api/tasks
  verbs.py                  # the command's verbs and their arguments, read off cad's own catalogue
  tools.py                  # the MCP server's CAD tools (cad_build, the verbs, cad_wait), each a task
  work/                     # the CAD functions' code (the image's, never the API's package)
    function.py             # the two Lambda entries, build and read: a task taken, run and answered
    carry.py                # what a task is given: its files, its upload form and its marks, as links
    build.py                # a build: the module placed, `cad build --json`, the document handed over
    read.py                 # a read: the document's files placed, one verb run, its JSON and files answered
    runs.py                 # a run: its scratch folder, its environment, every process it starts found and killed
    warm.py                 # the model the image carries, which a warm-up builds
Dockerfile                  # the CAD functions' image: cad's wheel with its kernel, and work/
template.yaml               # the stack cad-fun-<stage>: the bucket, the tables, the functions, the APIs, CloudFront
deploy-role.yaml            # the role GitHub Actions deploys a stage with, through OpenID Connect (made by hand)
site.mjs                    # the static site a stage's deploy puts in the bucket's site/: the project's site (the
                            # docs site's export), the service's pages, the viewer's page, the CAD app's
site.test.mjs               # a stage's site as its deploy writes it
site/
  render.mjs                # the guide to connecting an agent, made from the site's source, which the viewer's
                            # home shows; --palette writes pages/palette.ts, --frame the service's auth/frame.py
  render.test.mjs           # the guide; the palette and the logo the service's pages wear are the project's, and
                            # the frame the function's pages wear is the site's
  pages/                    # the service's own pages: the frame (page.ts: the site's header and footer, its one
                            # stylesheet), the frame as the pages the function writes wear it (frame.ts), the
                            # project's logo (logo.ts), the palette written out (palette.ts), the terms and the
                            # privacy policy (legal.ts), the rules (rules.ts), the report form (report.ts)
  legal/                    # the terms' and the privacy policy's text, and the facts they are filled in from
ABUSE.md                    # how abuse is handled: reports, takedowns, suspensions, the operator's commands
```

## Tests

```bash
npm ci --workspace apps/docs --workspace apps/hosted   # once
scripts/test/test-hosted.sh                            # all of it, as CI's hosted job runs it
npm --prefix apps/hosted run typecheck                 # the pages' types
npm --prefix apps/hosted test                          # the service's pages, the guide and the site's build (node --test)
```

After a change to the palette, `node apps/hosted/site/render.mjs --palette` writes `site/pages/palette.ts` again
(`render.test.mjs` fails until it does). After a change to the frame (the palette, `site/pages/page.ts`,
`site/pages/frame.ts` or `site/pages/logo.ts`), `node apps/hosted/site/render.mjs --frame` writes
`service/cad_fun/auth/frame.py` again, which the pages the function answers with are drawn from (sign-in's, the
device flow's, an app's consent, the account page, the page of nothing): the same test fails until it does.

The service's tests are `tests/python/hosted/test_aws_*.py`, over stand-ins for S3, DynamoDB, SSM, SES, Lambda, the
providers and the WebSocket API's management client written for them (`tests/python/hosted/aws_fakes.py`: the calls
the service makes, as boto3's low-level clients take them), with the standard library and cad's source alone;
`scripts/test/test-hosted.sh` runs them, or alone. Beside them, `test_conformance.py` asks this service and a
computer's viewer service the same things in process and holds their answers to each other: what both answer alike,
a table of where they differ today (`DIFFERENCES`: a difference added or taken away changes its row), and who may
ask this one (no credential, another account, a scope, a suspension, a visitor's reach):

```bash
PYTHONPATH=.:packages/cad/src python3 -m unittest tests.python.hosted.test_aws_storage \
  tests.python.hosted.test_aws_routes tests.python.hosted.test_aws_auth tests.python.hosted.test_aws_accounts \
  tests.python.hosted.test_aws_documents \
  tests.python.hosted.test_aws_events tests.python.hosted.test_aws_mcp tests.python.hosted.test_aws_sweep \
  tests.python.hosted.test_aws_package tests.python.hosted.test_aws_tasks tests.python.hosted.test_aws_work
```

No test reaches AWS. `test_aws_work.py` runs the CAD functions' handlers with a command that stands in for `cad`
(Linux: a run's processes are found by `/proc`), and, where the checkout has the kernel (the native library built,
`build123d` installed), a build, an inspect and a warm-up with the command itself.

## Deploy

`scripts/deploy/hosted_aws.py` (`--help`) with the AWS CLI's credentials and region:

```bash
scripts/deploy/hosted_aws.py package                     # tmp/hosted-aws/function.zip, and its SHA-256
scripts/deploy/hosted_aws.py deploy --stage staging      # the stack cad-fun-staging, made or changed; its addresses
scripts/deploy/hosted_aws.py image                       # the CAD functions' image, built here with docker
scripts/deploy/hosted_aws.py deploy --stage staging --image   # the same, the image pushed and its functions deployed
scripts/deploy/hosted_aws.py deploy --stage trial --sweep-grace 120   # a trial's sweep: unnamed bytes go at 2 minutes
scripts/deploy/hosted_aws.py deploy --stage staging --reports-to ops@example.com   # where new reports are mailed (kept)
scripts/deploy/hosted_aws.py deploy --stage staging --api https://<staging api>/v1   # the API its feedback goes to (kept)
scripts/deploy/hosted_aws.py deploy --stage trial --api-concurrency 0   # an account too small to reserve the API's 50
scripts/deploy/hosted_aws.py deploy --stage trial --account-bytes 1048576   # each account's budget of bytes (none by default; kept)
scripts/deploy/hosted_aws.py certificate --stage staging --domain <host>  # its certificate (us-east-1), and its record
scripts/deploy/hosted_aws.py mail --stage staging --domain <host>         # its SES identity, and its three records
scripts/deploy/hosted_aws.py deploy --stage staging --domain <host>       # the stage on its own host (kept)
scripts/deploy/hosted_aws.py deploy --stage production --domain <host> --former <earlier host> --former <another>
                                                         # and the project's earlier hosts, sent there (kept)
scripts/deploy/hosted_aws.py deploy --stage staging --no-domain           # back to CloudFront's address
operator="uv run --no-project --with boto3 scripts/deploy/hosted_aws.py"
CAD_GITHUB_CLIENT_ID=... CAD_GITHUB_CLIENT_SECRET=... $operator secrets --stage staging --new-code-key
$operator token --stage staging --email me@example.com --out tmp/token    # a personal token, written to the file
$operator session --stage staging --email me@example.com --out tmp/cookie # a browser's session cookie (staging)
$operator seed --stage staging --account <account> part.step    # a document of the account: its id and link
curl -H "Authorization: Bearer $(cat tmp/token)" "<Address>/api/home?place=recents"
$operator seed --stage staging --account <account> --document <id> part.step    # its next version
npm run build:web && npm run build -w @cad/mcp
$operator site --stage staging                           # the static site built for the stage (the docs site's
                                                         # export with it: npm run build:docs), put in its bucket
scripts/deploy/hosted_aws.py delete --stage staging      # its bucket and image repository emptied, the stack and its origin secret deleted
```

`package` carries the service, the modules of cad it imports, and each module one of those imports only inside a
function or a branch, unless the script's `RUN_ELSEWHERE` names that import and why no function of the package runs
it (the command's, a computer's viewer's, the engine's and the CAD functions' code); a file such a module reads beside
itself goes with it (`BESIDE`). `tests/python/hosted/test_aws_package.py` holds the list to the code.

The API function's reserved concurrency is one number, the stack's `ApiConcurrency` (50; `--api-concurrency`, kept
as it was where not given): the function is given it too (`API_CONCURRENCY`) and counts from it how many waits for a
task's end may hold an instance, 60% of it at most (`cad_fun/limits.py`), so the rest always answers. `0` reserves
none, for an account whose own concurrency is too small to reserve 50 from; its waits are then counted as of 50.

An operator's commands (reports, takedowns, suspensions, and the record of each), on credentials with the stack's
`OperatorPolicy`, are in [ABUSE.md](ABUSE.md):

```bash
$operator reports --stage staging [--show <report>]      # the newest reports, or one with its document's state
$operator takedown --stage staging --document <id|link> --reason copyright [--report <report>]
$operator restore --stage staging --document <id|link>
$operator suspend --stage staging --account <account> --reason "Breaks the acceptable use rules"
$operator unsuspend --stage staging --account <account>
$operator actions --stage staging                        # who did what, and when
```

The event socket is `wss://<Address's host>/api/events` (the bearer header from a program, `?token=<token>` or the
session's cookie from a page of the service's own): say `{"watch": {"documents": ["<id>"], "places": ["recents"]}, "cursor": null}` and seed the document's
next version to see its event come. A stage is `staging`, `production`, or a trial's own short name (`--stage
trial`): a stack of its own, deleted when the trial is done.

The CAD functions' image (`Dockerfile`) needs the native library for Linux x86_64 at `packages/libcad/dist/libcad.so`
(or `--library FILE`): `packages/libcad`'s scripts link it, in the manylinux_2_28 container as the workflows'
`libcad-native` action does, and `image` builds cad's wheel around it (`scripts/release/wheel_contents.py`) and the
image from that wheel. `deploy --image` ends by warming it (`warm --stage <stage>` does that alone): each CAD function
is asked once, under a tenant no account has, and the build function builds the model the image carries, so Lambda
has read the image before an account's first build waits for it. A deploy without `--image` leaves the functions the
image they have; a stack that never had one has no CAD functions: a task is refused there (501) and the MCP server
lists no CAD tool. Deleting a stack that has them waits for Lambda to give up their network interfaces, which can
take half an hour. Every `deploy` of a stack that has them reads that their network's resolver fails closed (it
answers no name while its DNS Firewall cannot be asked), and stops where it does not: nothing in a stack can hold
that setting, so a deploy that stops there names the command that sets it back.

A stack is made in two steps, since the function's package is kept in its own bucket: its bucket first (the template cut
to that one resource), then everything, the template sent without its comments through the bucket (it is larger than
CloudFormation takes with a request); a stack made new is deployed once more with its `Origin` (the authorization
server's issuer) set to CloudFront's address, known only then (`--origin` names another, a domain's; `--mail-from` the
address codes are mailed from; `--api` the base of the stage's own API a person's feedback is sent to, the
stack's `ApiUrl`, kept until `--no-api`: production's is `https://api.texttocad.dev/v1`, a staging stage names its own,
and a stage with none offers no feedback at all, no Feedback button and `/api/feedback` refused as absent). Sign-in's secrets are SSM parameters under `/cad-fun/<stage>/`, put by `secrets` from
the environment (its `--help` names the variables) and never printed, beside `origin-secret`, which `deploy` makes once
a stage and hands the stack (CloudFront sends it to both APIs: the functions answer nothing without it, and believe
CloudFront's `x-viewer-address` beside it alone); a function instance reads them once, so one already running keeps what
it read until it is replaced. Its outputs are its addresses (`Address`, the service's: its domain's where it has one,
else CloudFront's; `DistributionAddress`, CloudFront's own; `ApiEndpoint` and `EventsEndpoint`, its HTTP and WebSocket
APIs' own, which refuse every request that did not come through CloudFront), its bucket, its tables, its image
repository and, once it has them, its CAD functions. Nothing in it costs anything while it is not used but what its
bucket and its repository keep.

From GitHub, `Deploy Hosted (AWS)` (`.github/workflows/deploy-hosted-aws.yml`) deploys a stage on dispatch or on a
push to `deploy/hosted-aws-staging` or `deploy/hosted-aws-production`, with the role its GitHub environment
(`hosted-staging`, `hosted-production`) names in its variable `AWS_DEPLOY_ROLE`, beside `AWS_REGION`. The
role is made once a stage from `deploy-role.yaml` (its head says how); no AWS key is stored. Its jobs that build
hold no credential, and its jobs that hold the role build nothing: `build` (the tests, the function's package, the
native library, the CAD functions' image as a file, the viewer's page and the CAD app's page), `deploy` (the role:
the stack and the image, from what `build` handed on), `site` (the static site rendered for the origin the deploy
answered) and `publish` (the role: the site's files put). The two jobs that take the role each name the GitHub
environment, so an environment that asks for a reviewer asks twice in a run. By hand the same split is:

```bash
scripts/deploy/hosted_aws.py package --out tmp/built/package        # no credential
scripts/deploy/hosted_aws.py image --save tmp/built/cad-fun.tar     # no credential
scripts/deploy/hosted_aws.py deploy --stage staging --package tmp/built/package/function.zip \
    --image --image-archive tmp/built/cad-fun.tar                    # the role: builds nothing
scripts/deploy/hosted_aws.py site-build --origin <the stage's origin> --out tmp/built/site   # no credential
scripts/deploy/hosted_aws.py site --stage staging --built tmp/built/site                     # the role
```

The viewer's page draws a document from the pieces the service makes of it; nothing of it is read in the page.

### Who may deploy

Whoever may deploy a stage can run any code as any of that stage's roles: a deploy replaces the functions' code and
makes their roles. What that reaches is held by the **permissions boundary** `deploy-role.yaml` makes beside the role
(`cad-fun-<stage>-boundary`: the stage's own bucket, tables, functions, logs, parameters and topic): the role may
make or change a role only with that boundary on it, the template puts it on each of its roles, and the deploy script
names it to the stack wherever the account holds one (`Boundary`; a deploy by hand in an account without the role
file's stack goes without one). So a deploy of staging reaches staging's data and functions, and nothing of
production's or of the account's.

Staging and production in **one AWS account** share more than that boundary separates:

- the account's limits: Lambda's concurrency (a stage that reserves or uses it all starves the other), CloudFront's,
  IAM's and DynamoDB's quotas, SES's sending allowance and reputation;
- the bill, and any budget's alarm;
- whoever administers the account (or holds a role that may write IAM) administers both stages, whatever this
  repository's roles say;
- what a policy cannot name by a stage: the deploy role may make an HTTP API, a CloudFront distribution, a VPC and
  its parts, and a DNS Firewall rule group anywhere in the account, and reads the account's lists. It changes and
  deletes only its own stack's APIs, network and rule group, by the tag CloudFormation puts on them.

What is left of the deploy role's reach past its own stage, so that it surprises no one:

1. **CloudFront is `*` until `Edge` is given.** CloudFront says no tags, so **after a stage's first deploy give its
   role the stack's CloudFront resources** (`Edge`, in `deploy-role.yaml`'s head): until then whoever deploys one
   stage can change the other's distribution, which is where its visitors' requests go.
2. **The operator's policy is the deploy role's to rewrite.** The stack's `OperatorPolicy` (an operator's reports,
   takedowns and suspensions) is a managed policy the stack makes, so whoever deploys can change its document. The
   role cannot attach it to anything, and a boundary does not hold a managed policy: attach it only to a principal
   that carries the stage's boundary, and what a rewritten one gives is no more than the stage's own.

The boundary lets a role of the stage **mail from one address**, the role file's `MailFrom`: give it the address the
stack mails from (`deploy --mail-from`), and change the two together. With none there, the stage's roles mail
nothing, whatever the stack's own policy says.

So give `hosted-staging` (the GitHub environment) only to people you would let spend the account's money and use
up its limits, and give `hosted-production` required reviewers and a deployment branch (`deploy/hosted-aws-production`).
A second account for production is the stronger wall: nothing here needs the two stages to share one.

`site` builds `site.mjs` for the stage's address (`--origin` names another) from the builds in `apps/web/dist` and
`apps/mcp/dist`, and puts each file with its type and `Cache-Control` (a file named by its content a year, the pictures
a day, a page `no-cache`), the pages last; it deletes nothing, so a page loaded before still finds its files.

## Signing in: what the consoles and DNS need

Nothing of it is set up by the stack: each is made once a stage, by hand, and its secrets put by `secrets`.

* **GitHub**: an OAuth app whose callback URL is `<Origin>/signin/github/callback` (it asks for `read:user user:email`);
  its client id and secret are `CAD_GITHUB_CLIENT_ID` and `CAD_GITHUB_CLIENT_SECRET`.
* **Google**: an OAuth client (a web application) whose redirect URI is `<Origin>/signin/google/callback` (it asks for
  `openid email profile`); its id and secret are `CAD_GOOGLE_CLIENT_ID` and `CAD_GOOGLE_CLIENT_SECRET`.
* **Email**: SES's identity for the domain of `--mail-from` (its DKIM records in the domain's DNS, and a custom MAIL
  FROM domain if wanted), and SES's production access for the account (out of the sandbox, which mails verified
  addresses alone); the codes' key is `CAD_EMAIL_CODE_KEY`, or made by `--new-code-key`.

## A stage on its own domain

Without a domain a stage answers at CloudFront's address (`Address`, `https://<id>.cloudfront.net`). With one
(`Domain`, one host: no `www`, no other) it answers there alone: CloudFront's own address sends a read there (308, the
same path and query) and refuses anything else (403), and, with or without a domain, neither the HTTP API's nor the
WebSocket API's own `execute-api` address answers anything (403: a request that did not come through CloudFront
carries no origin secret). Nothing below creates a DNS record: each record is created by whoever holds the domain, at
the DNS host, **DNS only** (not proxied: CloudFront must see the viewer, and ACM and SES the record as given). The
certificate and the mail identity are made once, on the owner's own credentials; the deploy role reads the
certificate alone. In order (`<host>` the stage's host, `$operator` as above):

1. **Request the certificate**: `scripts/deploy/hosted_aws.py certificate --stage <stage> --domain <host>`. It finds
   or requests the host's certificate in us-east-1 (where CloudFront reads them), validated by DNS. Check: `status`
   `PENDING_VALIDATION`, and one record in `records`: a `CNAME` named `_<token>.<host>` whose value is
   `_<token>.acm-validations.aws`.
2. **Its validation record**: created at the DNS host exactly as printed, DNS only. Keep it for as long as the stage
   has the domain: ACM renews the certificate by it.
3. **Issued**: the same `certificate` command again, until `status` is `ISSUED` (usually minutes; ACM stops waiting
   after 72 hours, and the certificate is then requested again).
4. **The mail identity**, beside the certificate: `scripts/deploy/hosted_aws.py mail --stage <stage> --domain <host>`
   makes the host's SES identity in the stage's region with Easy DKIM, and prints three `CNAME` records
   (`<token>._domainkey.<host>` → `<token>.dkim.amazonses.com`), whether the identity is `verified`, and whether the
   account is still in SES's `sandbox` (which mails verified addresses alone). Create the three records at the DNS
   host, DNS only; run `mail` again until `verified`; while `sandbox` is true, the owner asks AWS for SES production
   access (the SES console's account dashboard) before anyone else is mailed a code. A `_dmarc.<host>` `TXT` record
   (`v=DMARC1; p=none`) is the DNS host's to add if the owner wants one; SES needs none.
5. **The sign-in providers' callbacks**: the GitHub OAuth app's callback URL becomes
   `https://<host>/signin/github/callback` (GitHub takes one: sign-in by GitHub at the old address ends here, which
   step 7 makes moot), and the Google OAuth client gets `https://<host>/signin/google/callback` beside its current
   redirect URI (remove the old one once step 9 passes).
6. **The host's record**: at the DNS host, `<host>` → the stack's `DistributionAddress` host (`<id>.cloudfront.net`,
   `outputs` of the stack): at the apex, a `CNAME` flattened by the DNS host (an `ALIAS` or `ANAME` record, or CNAME
   flattening), DNS only, not proxied; it answers IPv4 and IPv6 alike. Until step 7, CloudFront answers that host with
   an error of its own; nobody is sent there yet.
7. **Deploy**: `scripts/deploy/hosted_aws.py deploy --stage <stage> --domain <host>` (with `--mail-from
   login@<host>` once step 4 says `verified` and the account is out of the sandbox). It refuses, saying why, while the
   certificate is not issued; then the distribution takes `<host>` as its alias with that certificate (SNI, TLS 1.2 at
   least) and the stack's `Origin` becomes `https://<host>`. Check: the printed `Address` is `https://<host>` and
   `DistributionAddress` CloudFront's own. CloudFront takes some minutes to carry the change everywhere; meanwhile
   some requests still reach the service at its old address unredirected.
8. **The site for the origin**: `$operator site --stage <stage>` (its origin is now the stack's): the front pages name
   `https://<host>/mcp` and the command that signs a computer in there. Pages are `no-cache`, so the next read has it.
9. **Smoke checks**:
   * `curl -sv https://<host>/ -o /dev/null` answers 200, the certificate's subject `<host>`, TLS 1.2 or 1.3;
   * `curl -s https://<host>/.well-known/oauth-authorization-server` names `"issuer": "https://<host>"`, and
     `curl -s https://<host>/.well-known/oauth-protected-resource/mcp` the resource `https://<host>/mcp`;
   * `curl -sI 'https://<id>.cloudfront.net/p/x?a=1'` answers 308 to `https://<host>/p/x?a=1`, and
     `curl -s -o /dev/null -w '%{http_code}' -X POST https://<id>.cloudfront.net/mcp` 403;
   * the stack's `ApiEndpoint`, asked directly (`curl -s <ApiEndpoint>/api/home`), answers 403, as does a WebSocket
     handshake at its `EventsEndpoint`;
   * `$operator session --stage <stage> --email <address> --out <file>` (not production), then `/home`, a document's
     page `/p/<id>`, `/mcp`'s metadata and the event socket (`wss://<host>/api/events`) with that cookie, and `$operator
     end` after; in a browser, sign-in by GitHub, by Google and by a mailed code; an MCP client added at
     `https://<host>/mcp` authorizes and lists its tools.
10. **Going back**: `scripts/deploy/hosted_aws.py deploy --stage <stage> --no-domain` (the alias removed, the origin
    CloudFront's address again), `$operator site --stage <stage>`, and the providers' callbacks as they were. The
    certificate, the identity and the records may stay: none costs anything, and step 7 puts the domain back.

### The project's earlier addresses

The project's site answered at `texttocad.dev` and `www.texttocad.dev` before it was the service's, and installed
software, plugin manifests and every page that ever linked the project name those hosts for good. A stage takes
them as other names of its distribution (`FormerDomains`, the deploy's `--former`, once for each; given with
`--domain`, kept by later deploys, taken off by `--no-domain`):

* the certificate names them too: `certificate --stage <stage> --domain <host> --former <earlier> --former <another>`
  requests one certificate of all three names and prints a validation record for each, to create at the earlier
  hosts' DNS host; `deploy --domain <host> --former ...` refuses until it is issued;
* a read of any path there is sent to the same path and query at `<host>` (308), and anything else is refused, as
  CloudFront's own address is;
* **except the install command's files**, `/install.sh`, `/install.ps1` and `/install.py`, which are answered there
  in place, the same bytes as at `<host>`: `curl -fsSL` aside, a client need follow no redirect to be answered, and
  the commands are in every README, post and release that ever named them;
* each earlier host's record at its DNS host points at the stack's `DistributionAddress`, as `<host>`'s does (step 6).

The order that keeps installed copies answered while the project's site moves is [Moving to
AWS](../../docs/contributing/moving-to-aws.md).

What moving changes for those already using the stage: a browser's session belongs to the host it was made at, so a
browser signs in again at `<host>` (a page at the old address is sent there, signed out). A personal token works at
either. An OAuth grant (an MCP client's, `cad login`'s) is bound to its origin's resources: its access token is
refused at the new host (401, naming the new metadata), its refresh token answers `invalid_grant`, and the client
authorizes again; an MCP client registered at the old address is added again at `https://<host>/mcp` (its calls to
the old one are refused), and a `cad` pointed at the old address (`CAD_REMOTE_URL`, or its `remote` setting) is
pointed at the new one and signed in again. A document's link at the old host is sent to the new one.
