# Hosted on AWS

The hosted service on AWS, in Python: the local viewer service's API, answered from accounts' documents kept in S3
and DynamoDB, by a Lambda function behind CloudFront. What it does and how is
[docs/design/hosted.md](../../../docs/design/hosted.md); this page is how to work on it.

**MAY DEPEND ON** — the `cad` package's source (`packages/cad/src`), whose modules it imports where the local
service has the same code (its request and answer, its refusals, its document version, its home's places and
revision, a model's parameters); the Python standard library; and, in the function alone, boto3, which Lambda's
Python runtime carries. Nothing of any other app.

**DEPENDED ON BY** — nothing in the repo imports it.

```
service/cad_fun/            # the API function's code (the package the function runs, with the cad it imports)
  app.py                    # the route table: the local service's routes, answered from an account's documents
  page.py                   # the viewer's page at /home and /p/<id>: its headers, sign-in, the page of nothing
  storage.py                # an account's bytes (S3, by SHA-256), documents and change feed (DynamoDB); commits
  who.py                    # who is asking: a personal token, an access token or the browser's session
  auth/                     # sign-in and the account (routes.py: all of their routes)
  function.py               # the Lambda entry: an HTTP API's request in, the route table's answer out
  events.py                 # what changed of what a reader names since its cursor, from the account's feed
  event_socket.py           # /api/events as a WebSocket: the WebSocket API's routes, the connections it holds
  publisher.py              # the feed's stream: each change said to the account's sockets that watch it
  sweeper.py                # an account's deletion in the background, and the sweep of bytes no document names
site.mjs                    # the static site a stage's deploy puts in the bucket's site/: the front pages, the viewer
template.yaml               # the stack cad-fun-<stage>: the bucket, the tables, the functions, the APIs, CloudFront
deploy-role.yaml            # the role GitHub Actions deploys a stage with, through OpenID Connect (made by hand)
```

Its tests are `tests/python/hosted/test_aws_*.py`, over stand-ins for S3, DynamoDB, SSM, SES, Lambda, the providers and the
WebSocket API's management client written for them (`tests/python/hosted/aws_fakes.py`: the calls the service makes,
as boto3's low-level clients take them), with the standard library and cad's source alone;
`scripts/test/test-hosted.sh` runs them (CI's `hosted` job), or alone:

```bash
PYTHONPATH=.:packages/cad/src python3 -m unittest tests.python.hosted.test_aws_storage \
  tests.python.hosted.test_aws_routes tests.python.hosted.test_aws_auth tests.python.hosted.test_aws_events \
  tests.python.hosted.test_aws_sweep tests.python.hosted.test_aws_package
```

No test reaches AWS.

## Deploy

`scripts/deploy/hosted_aws.py` (`--help`) with the AWS CLI's credentials and region:

```bash
scripts/deploy/hosted_aws.py package                     # tmp/hosted-aws/function.zip, and its SHA-256
scripts/deploy/hosted_aws.py deploy --stage staging      # the stack cad-fun-staging, made or changed; its addresses
scripts/deploy/hosted_aws.py deploy --stage trial --sweep-grace 120   # a trial's sweep: unnamed bytes go at 2 minutes
scripts/deploy/hosted_aws.py deploy --stage staging --reports-to ops@example.com   # where new reports are mailed (kept)
operator="uv run --no-project --with boto3 scripts/deploy/hosted_aws.py"
CAD_GITHUB_CLIENT_ID=... CAD_GITHUB_CLIENT_SECRET=... $operator secrets --stage staging --new-code-key
$operator token --stage staging --email me@example.com --out tmp/token    # a personal token, written to the file
$operator session --stage staging --email me@example.com --out tmp/cookie # a browser's session cookie (staging)
$operator seed --stage staging --account <account> part.step    # a document of the account: its id and link
curl -H "Authorization: Bearer $(cat tmp/token)" "<Address>/api/home?place=recents"
$operator seed --stage staging --account <account> --document <id> part.step    # its next version
npm run build:web && npm run build -w @cad/mcp
$operator site --stage staging                           # the static site built for the stage, put in its bucket
scripts/deploy/hosted_aws.py delete --stage staging      # its bucket emptied, the stack deleted
```

An operator's commands (reports, takedowns, suspensions, and the record of each), on credentials with the stack's
`OperatorPolicy`, are in [ABUSE.md](../ABUSE.md):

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

A stack is made in two steps, since the function's package is kept in its own bucket: its bucket and tables first,
then everything; a stack made new is deployed once more with its `Origin` (the authorization server's issuer) set to
CloudFront's address, known only then (`--origin` names another, a domain's; `--mail-from` the address codes are
mailed from). Sign-in's secrets are SSM parameters under `/cad-fun/<stage>/`, put by `secrets` from the environment
(its `--help` names the variables) and never printed, beside `origin-secret`, which `deploy` makes once a stage and
hands the stack (CloudFront sends it to the HTTP API, so the function believes only CloudFront's `x-viewer-address`);
a function instance reads them once, so one already running keeps what it read until it is replaced. Its outputs are
its addresses (`Address`, CloudFront's; `ApiEndpoint`, its HTTP API's own; `EventsEndpoint`, its WebSocket API's
own), its bucket and its tables. Nothing in it costs anything while it is not used but what its bucket keeps.

From GitHub, `Deploy Hosted (AWS)` (`.github/workflows/deploy-hosted-aws.yml`) deploys a stage on dispatch or on a
push to `deploy/hosted-aws-staging` or `deploy/hosted-aws-production`, with the role its GitHub environment
(`hosted-aws-staging`, `hosted-aws-production`) names in its variable `AWS_DEPLOY_ROLE`, beside `AWS_REGION`. The
role is made once a stage from `deploy-role.yaml` (its head says how); no AWS key is stored. It deploys the stack, then
builds the viewer's page (with the view core's module, which it reads every model with) and the CAD app's page and
puts the static site (`site`).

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
