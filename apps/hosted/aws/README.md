# Hosted on AWS

The hosted service rebuilt on AWS in Python, beside the Cloudflare Worker (`apps/hosted`) it replaces: the local
viewer service's API, answered from accounts' documents kept in S3 and DynamoDB, by a Lambda function behind
CloudFront. What it does and how is [docs/design/hosted.md](../../../docs/design/hosted.md#the-service-on-aws); this
page is how to work on it.

**MAY DEPEND ON** — the `cad` package's source (`packages/cad/src`), whose modules it imports where the local
service has the same code (its request and answer, its refusals, its document version, its home's places and
revision, a model's parameters); the Python standard library; and, in the function alone, boto3, which Lambda's
Python runtime carries. Nothing of any other app.

**DEPENDED ON BY** — nothing in the repo imports it.

```
service/cad_fun/            # the API function's code (the package the function runs, with the cad it imports)
  app.py                    # the route table: the local service's routes, answered from an account's documents
  storage.py                # an account's bytes (S3, by SHA-256), documents and change feed (DynamoDB); commits
  who.py                    # who is asking: the interface, and bearer tokens looked up in the tokens table
  function.py               # the Lambda entry: a function URL's request in, the route table's answer out
  events.py                 # what changed of what a reader names since its cursor, from the account's feed
  event_socket.py           # /api/events as a WebSocket: the WebSocket API's routes, the connections it holds
  publisher.py              # the feed's stream: each change said to the account's sockets that watch it
template.yaml               # the stack cad-fun-<stage>: the bucket, the tables, the functions, the WebSocket API, CloudFront
deploy-role.yaml            # the role GitHub Actions deploys a stage with, through OpenID Connect (made by hand)
```

Its tests are `tests/python/hosted/test_aws_*.py`, over stand-ins for S3, DynamoDB and the WebSocket API's
management client written for them (`tests/python/hosted/aws_fakes.py`: the calls the service makes, as boto3's
low-level clients take them), with the standard library and cad's source alone; `scripts/test/test-hosted.sh` runs
them (CI's `hosted` job), or alone:

```bash
PYTHONPATH=.:packages/cad/src python3 -m unittest tests.python.hosted.test_aws_storage \
  tests.python.hosted.test_aws_routes tests.python.hosted.test_aws_events tests.python.hosted.test_aws_package
```

No test reaches AWS.

## Deploy

`scripts/deploy/hosted_aws.py` (`--help`) with the AWS CLI's credentials and region:

```bash
scripts/deploy/hosted_aws.py package                     # tmp/hosted-aws/function.zip, and its SHA-256
scripts/deploy/hosted_aws.py deploy --stage staging      # the stack cad-fun-staging, made or changed; its addresses
operator="uv run --no-project --with boto3 scripts/deploy/hosted_aws.py"
$operator token --stage staging --account <account>             # a bearer token for the account, printed once
$operator seed --stage staging --account <account> part.step    # a document of the account: its id and link
$operator seed --stage staging --account <account> --document <id> part.step    # its next version
curl -H "Authorization: Bearer <token>" "<Address>/api/home?place=recents"
scripts/deploy/hosted_aws.py delete --stage staging      # its bucket emptied, the stack deleted
```

The event socket is `wss://<Address's host>/api/events` (`?token=<token>` from a page, the bearer header from a
program): say `{"watch": {"documents": ["<id>"], "places": ["recents"]}, "cursor": null}` and seed the document's
next version to see its event come. A stage is `staging`, `production`, or a trial's own short name (`--stage
trial`): a stack of its own, deleted when the trial is done.

A stack is made in two steps, since the function's package is kept in its own bucket: its bucket and tables first,
then everything. Its outputs are its addresses (`Address`, CloudFront's; `FunctionUrl`, the function's own;
`EventsEndpoint`, the WebSocket API's own), its bucket and its tables. Nothing in it costs anything while it is not used but what its bucket keeps.

From GitHub, `Deploy Hosted (AWS)` (`.github/workflows/deploy-hosted-aws.yml`) deploys a stage on dispatch or on a
push to `deploy/hosted-aws-staging` or `deploy/hosted-aws-production`, with the role its GitHub environment
(`hosted-aws-staging`, `hosted-aws-production`) names in its variable `AWS_DEPLOY_ROLE`, beside `AWS_REGION`. The
role is made once a stage from `deploy-role.yaml` (its head says how); no AWS key is stored.
