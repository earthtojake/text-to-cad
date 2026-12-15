# The hosted service

`cad.fun` (`apps/hosted`): accounts, the documents they keep and share by link, the viewer's page of them, builds
of their models and the command's verbs on their documents, and an MCP server agent apps reach over HTTP, on AWS: a
Python function behind CloudFront over S3 and DynamoDB, and two more that run CAD (`apps/hosted/service`), with front
pages of its own (`apps/hosted/site`). This page holds what is built; **Not built
yet** lists what is not.

## Words

| Word | The one thing it means |
|---|---|
| remote | The hosted service a `cad` talks to: `https://cad.fun` unless the `remote` setting names another |
| account | A person signed in to the remote. Owns documents and tokens |
| document | One document of an account, by its id (a random UUID) and its link, `<origin>/p/<id>`: its own file and its assets, and a model's source, at its current version |
| shared | A document whose owner lets anyone with its link read it, as it is now |
| stage | One deployment of the service, its own stack (`cad-fun-<stage>`): `production`, `staging`, or a trial's |

## How it is built

**The principle.** The hosted service and the local viewer service are one service in behaviour and API; only the
backend differs. The API is the local one's ([wire-format.md](wire-format.md): `/api/...`, no version in the path,
refusals `{"error", "hint"}` with their status), and so is a document's shape: its read, `{"id", "kind", "name",
"version", "files": [{"name", "size", "version"}], ...}`, its files fetched by name. What only one side has is a
capability `GET /api/server` declares, which the page reads. A deployment fills in five things:

| Interface | On a computer | On AWS |
| --- | --- | --- |
| files | the computer's folders | S3, each file's bytes by their SHA-256, and DynamoDB, each document's record (`cad_fun/storage.py`) |
| compute | cad's workers | Lambda functions running the native `cad`, an instance an account's own: a build of a model and the command's verbs, each a task (`cad_fun/tasks.py`, `cad_fun/work`) |
| the artifact store | the disk cache (`/api/derived`) | S3, under the account by the SHA-256 of the bytes a piece was made of, made by the `read` function with the viewer's own code (`cad_fun/pieces.py`, **What a page draws**) |
| who is asking | one person's token | an account's credential: a personal token, an access token, a session (`cad_fun/who.py`, `cad_fun/auth`) |
| events | the file watcher | the account's change feed, read by the event socket, a WebSocket API (`cad_fun/events.py`, `event_socket.py`, `publisher.py`) |

**What is cad's.** The service imports the local service's code wherever the two do the same thing, from `cad`
(`packages/cad/src`, a package: no app imports another): the request and its answer, written through the local
`Response` (`_viewer/response.py`: `Request`, `Response`, `Captured`, so an answer's headers are the local one's), the
target read as the local server reads it (`_viewer/url_norm.py`), the API's wire, which the local service answers
by too (`_service/wire.py`: the refusal, `ApiError` and `send_json`, the gate a change carries, `x-cad-viewer`, a
body's ceiling, a change to the home and a change of the settings as each is checked, the keys of what a service says
it does, a raw file's headers, the ways bytes are answered), the API's service (`_service/app.py`'s `Service`: the
one route table, its refusals, and the handlers written once -- who the service is, the settings, the home, a
document's read, files, picture, preview, deletion and export, what a page draws -- each answered over the service's own backend, `cad_fun/backend.py`, which
implements `_service/backend.py`'s Protocols as the local service's `_viewer/local.py` does), the page's `<base>`
(`_viewer/http_app.py`), a document's version
(`_viewer/document_files.together`) and kind (`_viewer/kinds.file_kind`), the home's places, its row's limit and a
place's revision (`_viewer/home.py`), a document's page address (`_viewer/pages.py`), a file's content type, a
document id's shape (`_engine/ids.is_id`) and a model's parameters as a page reads them with no worker
(`_engine/parameters.served`). It imports all of it, and what its pieces, settings, sharing and verbs use of cad
besides, through one module, `cad.hosted`, which is the whole of what the service depends on in cad, by six
groups: the API (`wire`, the service's handlers, what a backend holds and answers), the document types and which a
backend keeps, MCP as both servers answer it with the catalogue of verbs, sharing's rules, a request and its
answer, and the viewer service's own functions the hosted backend calls, a module of them where it calls several
(`home`, `kinds`, `ids`, `mesh_format`). It names nothing twice (what `wire` holds is `wire.ApiError`, never a
second name beside it) and keeps each thing where the local service has it; no module of the service imports a
private package of cad (`cad._viewer`, `cad._engine`, ...), and a
policy test holds it to that. What is the computer's -- its folders, projects, library, settings, workers and
watcher -- is the local backend's, and none of it is imported.

**Ids and links.** A document's id is a random UUID (version 4: 122 random bits, unguessable), the shape of a local
id, which the page checks (`@cad/core`'s `isDocumentId`); it is referred to by its link, `https://<host>/p/<id>`.

**Bytes** (`cad_fun/storage.py`). Each file's bytes are kept once an account, at `accounts/<account>/blobs/<sha256>`:
written once (`If-None-Match: *`, S3 checking the SHA-256 as it takes them), never changed, never shared between
accounts. A file's version is its SHA-256, so the bytes a key names are that version for good; bytes no document
names are swept a day after they were written (**Deletion and the sweep**, below). The bucket also holds
`site/` (the static site CloudFront serves), `deploy/` (the function's packages, deleted a month after they are
written), `held/` (a document's files a takedown for `csam` or `illegal` keeps, deleted a year after they are written:
**Moderation**, below) and `tmp/` (deleted a day after it is written).

**Tables** (DynamoDB, on demand: nothing is paid while nothing is read or written):

| Table | Key | What it holds |
| --- | --- | --- |
| accounts | `id` | who the account is (sign-in's: `email`, the address it was made with; `name`, the provider's until the person sets one, `name_set`; `username`; `identities`, the providers it signs in with; `keys`, the identities table's items it holds, its identities' and the addresses it claimed; `suspended` where an operator suspended it), `created`; `seq`, the account's feed's last number; `epoch`, a random token of the feed's, which a cursor of it names; `deleting`, when its deletion was asked; `stored` and `made`, the bytes of its documents and of what was made of them (**The account's documents**); the sweep's `sweep_queue` and `sweep_due` while it is queued (the index `sweep-due` lists them, the soonest due first), `sweep_mark`, `sweep_gen` and `sweep_until`, its lease (**Deletion and the sweep**, below) |
| documents | `id` | `account`, `kind`, `name` (its own file's), `location` (the account's name of it, `parts/arm.xbf`), `version` (its files and source together), `files` (what its page draws: its own first, then its assets), `source` (a model's, what a clone writes beside them), `facts`, `parameters` (what the document records), `shared`, `taken_down` (`{"reason", "at"}` while an operator's takedown is in force), `created`, `updated`, `starred`, `pictured` and `parts` (what its row of the home says of its own file's bytes once the service has drawn them: **What a page draws**), `seq` (the change that last changed it); the index `account-updated` lists an account's, the last changed first. Beside each document a name names, its name's claim, `name:<account>:<the name's SHA-256>` → `document`, which a commit of the name finds it by (it has no `updated`, so the index lists none) |
| feed | `account`, `seq` | each change: the `document` it changed, its `version` then, the home's `places` whose lists moved, `at`; kept 30 days (`expires`, the table's TTL); its stream (each new row) calls the publisher |
| tokens | `digest` | a personal token's SHA-256 (never the token): its `id`, `account`, `name`, `scopes`, `created`, `expires` (the table's TTL), `used`; the index `account-created` lists an account's |
| identities | `id` | `identity:<provider>:<subject>` → the account that identity signs in to (its `email`, its verified `addresses`, GitHub's `login`, `created`, `used`); `address:<email>` → the account that holds that address; `username:<name>` → the account whose username it is. Each is written only where no live account holds it, in one transaction with the account's item |
| sessions | `digest` | a session's SHA-256: its `account`, `created`, `used`, `expires`; the index `account` lists an account's, which its deletion deletes |
| codes | `id` | `code:<id>`, an email code (its HMAC, never the code), the browser it was asked in and its tries; `count:<what>:<digest>`, a limit's count in its window (an address or an account named by its SHA-256 alone, so a deleted account leaves no row naming it): both until they expire |
| oauth | `pk`, `sk` | the authorization server's records, each JSON in `data` until it expires: clients (`client:<id>`), an account's grants and access tokens (`account:<account>`: `grant:<id>`, `token:<grant>:<digest>`), consents, device flows, sign-in round trips and the refresh tokens used once |
| moderation | `pk`, `sk` | reports (`report`), takedowns (`takedown`, by document), the digests a takedown blocks (`blocked`, by SHA-256) and the record of every operator's act (`action`): **Moderation**, below; until they expire, where they do |
| connections | `connection` | an open event socket, by API Gateway's id of it: its `account`, the credential that admitted it (`via`: `bearer` or `cookie`), the address it asked (`origin`), `connected`, `expires` (the table's TTL, 2 hours and 10 minutes on), and what it watches: `documents`, `places`, their digest (`named`) and the feed's `cursor` when it said so; the index `account` lists an account's |
| tasks | `account`, `sk` | a task (`task:<id>`), one not ended (`run:<id>`), the build of a module going now (`lock:<name>`) and the bytes a module's name was last built from (`script:<digest>`), each until its `expires` but the last: **Tasks** |

**A commit** (`Store.commit`), which a push and a build's settling call: every file's bytes held already (`Missing` names
those that are not), then one transaction: the account's `seq` moved on by one (conditional on the number read), the
document written (a new one conditional on no document of its id; a changed one on the version it was read at, and
refused, `Conflict`, where the caller expected another) and the change written at that number. Two commits of one
account at once take turns: the one whose number was taken reads it again. The transaction is conditional too on the
account not being deleted and on the sweep's generation being the one read before the bytes were asked after, and a
commit waits while a sweep holds the account's lease (**Deletion and the sweep**, below). It changes the account's item
only where it numbers the feed (an update, not a write of the item), so who the account is stays as sign-in wrote it. So every
change to a document or to what an account's home lists has its number in the account's feed, in order, and the event
socket reads the feed as the local one reads the watcher (**The event socket**, below): what changed after a cursor,
each subject once at its latest state; a cursor older than the feed keeps, or of another epoch, reads the current
state, as a local cursor of another watcher does.

## The API

**The API function** (`cad_fun/function.py`, Python 3.13 on arm64, 1 GiB) is reached through an API Gateway HTTP
API, which CloudFront forwards `/api/*` and `/p/*` to. It reads the HTTP API's request (payload 2.0) as the local
service's `Request`, answers it through `HostedApp.handle` (`cad_fun/app.py`: the API's `Service` over this
service's backend, the route table the local service answers by) into a `Captured` handler, and gives back its status, headers, cookies and body. An HTTP
API passes an answer's headers on as the function gave them (a function's own URL renames `WWW-Authenticate`, which
a client's sign-in discovery reads), and waits for one at most 30 seconds, as CloudFront waits for an origin at most
60: the function's timeout is 29 seconds, and **every long piece of work is asynchronous**. A build or a long read is
a task of its own, which a route starts and another reads; an artifact's read answers what is ready and leaves the
rest for the next read. No route holds a request open on work; one waits on another service, a person's feedback
forwarded to the stage's own API, for at most 20 seconds (`Feedback.seconds`), within the function's own time. Routes:

| Route | What it answers |
| --- | --- |
| `GET /api/server` | the local facts' shape: `instance` (the deployment's: the package's digest, the same in every function instance, so a page reloads after a deploy and not on another instance), `identityToken`, `release` (cad's), `update` null, `notices` `[]`, `platform` null (the system it runs on is no computer of the asker's; `@cad/core`'s type allows it, and a page then names the keyboard's system by its own browser and offers no file manager); `features`, the features it has ([wire-format.md](wire-format.md)): `account` (its documents are a signed-in account's), saying the addresses a page reaches the account at (`home`, `manage`, `read`, `signin`, `signout`, `report`, `contact`, `guide`, `install`), `tasks` where the stack has CAD functions, and `feedback` to a signed-in account where the stack names its API (`ApiUrl`), never to a visitor of a shared document; none of a computer's is named (`computer`, `openIn`, `projects`, `previews`, `update`, `usage`), so a page shows none of them. None names the event socket, which a page finds as it finds the local one |
| `GET /api/home?place=&q=` | the local read: `recents` and `starred` are the account's documents (at most 200, starred first in Recents, then the last changed), a row the local row's keys, its `name` its own file's, its `path` the document's link, `project` null, and beside them `location` (the account's name of it: its folder is what comes before the last `/`), `shared` and, for one taken down, `takenDown` (`{"reason", "at"}`); a search matches the name, the link and the location; `projects` none; a project's place 404 |
| `POST /api/home` | a change to what the home shows, the local wire (**The account's documents**) |
| `GET`, `PUT /api/settings` | the account's settings, the local wire (**The account's documents**) |
| `GET`, `POST /api/feedback` | a person's feedback, the local route and its handler (`cad._service.feedback`): what the service adds to a report (`source` `viewer`, or `app` through the CAD app's `cad_http`; `version` the release it answers as; no platform and no agent app: it is no computer of the asker's), and the report forwarded to the `/feedback` of the API the stack names (`ApiUrl`, the function's `API_URL`: the stage's own, so staging's reports never reach production's; `CAD_API_URL` is not read), its answer the page's. A stage that names none offers no feedback: both routes answer the one refusal of a feature it has none of (501, `code` `absent`) and `GET /api/server` names none, so its pages show no Feedback. An account's, as every route but a visitor's (401 to no one; a credential that only reads may send one), and named in `features` to an account alone; the API's own limit, five a minute an address, counts the function's address, which every account's report shares |
| `POST /api/uploads` | links to PUT the bytes of files the account does not hold (**The account's documents**) |
| `POST /api/documents` | a commit: the next version of the account's document of a name, or a new one (**The account's documents**) |
| `GET /api/documents/<id>` | the local read with no `local` (no computer knows it); `parameters`, where the document records them, as the local service answers a model no live worker holds: none writable, `reason` `no_worker`; `source`, a model's sent with its source; and, to its owner alone, `location`, `shared`, `link` and, where it was taken down, `takenDown` |
| `DELETE /api/documents/<id>` | the document gone (**The account's documents**) |
| `POST /api/documents/<id>/share` | whether anyone with its link reads it (**The account's documents**) |
| `GET /api/documents/<id>/file?name=` | `307` to a link that reads the file's bytes from S3 for five minutes, `x-cad-version` the file's version: a function's answer is at most about 6 MB, and a Python function's is not streamed. A file of its `files` or of its `source`. The bucket answers the page's origin (CORS, any origin: the link is the credential), and the bytes come from S3's origin, never the service's |
| `GET .../thumbnail`, `POST .../preview` | the picture the service drew of its file as it is now, the local answer (`image/png`, `no-store`; 404 where none is kept of this version: **What a page draws**); a preview checked as the API checks one (a body of another shape a 400) and then refused as a model no live worker holds is (409, `code` `no_worker`): the hosted service builds no previews |
| `GET .../export?format=&version=` | the document written as another file, asked and refused as locally (`x-cad-viewer`, else 403; 400 a format its kind is not written as; 409 `moved` a version it is no longer in; 422 a document that cannot be written), its bytes by a `307` to a link, as a file's are; 503 with `Retry-After` while it is still being written (**What a page draws**, below) |
| `GET /api/derived?kind=&id=...&doc=&version=` | what a page draws of a document, the local read and its answer byte for byte (the pieces in the order asked, each after its length, or `none`, or `later`), of a document the asker reads; an answer carries 4 MiB at most, and a first piece larger than that is a `307` to a link that reads the same answer (**What a page draws**, below) |
| `GET /home` | the account's home: the viewer's page (**The viewer's page**, below); to a browser signed in to no one, `302` to `/`, the site's homepage, any session cookie it sent cleared (so a dead session ends there, and is not sent back by the edge) |
| `GET /p/<id>` | the viewer's page, where the asker owns the document or it is shared (and its account not suspended); any other id, one `404` page, the same whether a document of it exists, which to a browser signed in to no one carries the link to sign in and come back (`/signin?next=/p/<id>`) |
| `GET`, `POST /report` | the report form, anyone's (**Moderation**, below) |
| `GET /api/events` | asked of this function, which upgrades nothing: the API's 426, to someone it knows (401 first), and a handshake held to the API's gates and then refused 400 (a function's answer is no connection of its own). The event socket is the WebSocket API's (**The event socket**) |
| `POST /api/tasks`, `GET /api/tasks/<id>`, `DELETE /api/tasks/<id>` | a build of a model or one of the command's verbs on a document, started, read and canceled (**Tasks**, below) |

A route of what a deployment has none of (`/api/projects`, `/api/local/...`, and `/api/tasks` where the stack has
no CAD functions) is refused as the API refuses any route of a feature its backend lacks: 501,
`code` `absent`, naming `GET /api/server`'s features; `/api/look/environment` is the package's own image,
anyone's to read; another path is the API's 404 and another method its 405. A
change (`POST`, ...) without `x-cad-viewer` is refused 403, as locally. Every route but `/api/server` and the pages
asks who is asking (`who.Who.ask(request) → Asker | None`): 401 for no one, with `WWW-Authenticate: Bearer`; 403 for
a suspended account, and for a credential without the scope the request needs (`cad:read` to read, `cad:build` to
change something); another account's document is a 404, as one that is not there, but where it is shared (**A
shared document**, below). Sign-in's routes are answered
first, behind one line of `HostedApp.handle` (`auth.answers(request, response)`). The function is made once an
instance as it starts, boto3's clients with it.

**Who is asking** (`cad_fun/who.py`'s `Credentials`, over sign-in's parts), one of three:

* `Authorization: Bearer cad_pat_...`: a personal token, looked up in the tokens table by its digest, until it
  expires, with the scopes it was made with;
* `Authorization: Bearer <any other>`: an access token of the authorization server, which must be the API's (its
  audience `<ORIGIN>/v1`), with the scopes its grant allowed;
* no `Authorization`: the browser's session cookie (`cad_session`), with both scopes; a change is the session's only
  where its `Origin` is the service's own (the adapter joins the HTTP API's cookies into one `cookie` header again).

An `Authorization` this service does not take is no caller: it never falls back to the cookie. A suspended account's
token is refused with its line; its session signs in no one.

**Sign-in** (`cad_fun/auth`):
accounts (one verified email address is one account, whichever way it signs in: an identity seen before signs in to
its account; a new one joins the account that holds one of its verified addresses, its own first, then GitHub's other
verified ones in alphabetical order; otherwise it makes a new account; two accounts are never merged, and each
sign-in claims for its account the verified addresses of the identity no account holds: `accounts.py`), a second
sign-in method connected from the account page (the provider's round trip, started by a link only that session's page
holds, `?connect=<a digest of the session token>`, and ended only where the same session is still signed in; an
identity, or an address of it, that another account holds is refused, and nothing changes) or removed (never the
last: the addresses it alone vouched for are released, but the account's own), every account's name (the provider's,
none for a code, until the person sets one, which no sign-in changes) and unique username (`usernames.py`: made at the
account's making with no step of the person's, from the GitHub login, else the name, else the address; changed on the
account page; held by its own item in the identities table), the browser's session (`cad_session`: HttpOnly, Secure, SameSite=Lax, 30 days from its last
use, renewed at most once an hour as an answer goes out), GitHub and Google (each a round trip bound to the browser by
a cookie, with PKCE; Google's ID token checked for its issuer, audience, expiry and nonce), email codes (eight digits,
kept as an HMAC under the `email-code-key` secret, ten minutes, five tries, bound to the browser that asked, mailed by
SES from `MailFrom`; counted by the client's address, the address, and both; the sign-in page offers each way only
where it is set up, and says so where none is), the device flow `cad login` uses, personal
tokens, and the OAuth authorization server agent apps connect through: its metadata (RFC 8414, with the device grant),
registration (RFC 7591) and client metadata documents, authorization with PKCE (S256 alone) and a consent page bound to
the browser, the token endpoint (codes, refresh tokens rotated with the one before still good until the next, a
refresh token that worked once and is refused now ending its grant, and the device grant) and revocation (RFC 7009).
Its scopes are `cad:read` and `cad:build`; its resources `<ORIGIN>/v1` (the API) and `<ORIGIN>/mcp` (the MCP server).
Every request carries the stage's origin secret (`x-cad-origin-secret`, which CloudFront alone adds, and the adapter
checks and removes); one without it did not come through CloudFront (the HTTP API's own `execute-api` address) and is
refused, 403, on every route, before anything else is read (`function.through_cloudfront`; 503 where the secret
cannot be read, and on the `production` stage where it is empty: a parameter deleted, or a stack made by hand, never
runs open; any other stage that keeps none refuses nothing). A client's address, which limits count by, is the viewer's as CloudFront gives it
(`x-viewer-address`), taken beside the secret alone, else the HTTP API's (`x-cad-source-ip`, which the adapter sets,
in place of any the request carried). The pages are plain HTML (their
look is the site's to give), never framed or cached, their forms posting to the service alone.

| Path | Methods | What |
| --- | --- | --- |
| `/signin` | GET | the ways to sign in, or on to `next` where the browser is signed in |
| `/signin/github`, `/signin/google` | GET | on to the provider (404 where its secrets are not set); with `connect=<proof>`, to connect it to the account signed in |
| `/signin/github/callback`, `/signin/google/callback` | GET | the provider's answer, traded for a session |
| `/signin/email`, `/signin/email/verify` | POST | a code mailed; the code traded for a session |
| `/signout` | POST | the session ended (from the service's own page) |
| `/device` | GET, POST | the device flow's question, behind the session, and the person's answer |
| `/account` | GET, POST | the account page: its name and username set, sign-in methods connected and removed, tokens made and revoked, apps disconnected, the account deleted |
| `/.well-known/oauth-authorization-server` | GET, OPTIONS | the authorization server's metadata |
| `/.well-known/oauth-protected-resource`, `.../mcp` | GET, OPTIONS | the MCP server's resource metadata (RFC 9728) |
| `/oauth/authorize` | GET, POST | an app's request, and the person's answer |
| `/oauth/token` | POST, OPTIONS | the token endpoint |
| `/oauth/revoke` | POST | revocation |
| `/oauth/register` | POST, OPTIONS | registration |
| `/oauth/device` | POST | a device flow started |
| `/v1/account` | GET, DELETE | the account (`id`, `email`, `name`, `username`, `identities`), read by a token or the browser; deleted by the browser, with `{"confirm": "<its email>"}` |
| `/v1/tokens` | GET, POST | personal tokens, listed and made by the browser |
| `/v1/tokens/<id>` | DELETE | a personal token revoked by the browser |
| `/mcp` | any | the MCP server's resource: a caller without its token is challenged (`401`, `WWW-Authenticate: Bearer realm="OAuth", resource_metadata="<MCP_ORIGIN>/.well-known/oauth-protected-resource/mcp", scope="cad:read cad:build"`); POST, the MCP server (**The MCP server**, below) |

`/v1/account`, `/v1/tokens` and the API's resource `<ORIGIN>/v1` keep a versioned prefix, which `cad` and the page
call; the service's own API has none. Deleting an account (`DELETE /v1/account`, or the account
page's form) answers at once (`204`, the page's "deleted"): the account is marked as being deleted, and from then no
credential of it is taken; the sweeper deletes the rest (**Deletion and the sweep**, below).

**What it fetches** (`auth.settings.Fetcher`): an app's client metadata document, which an app names by its
`client_id` URL, and the sign-in providers' endpoints. Each fetch is https alone, to a name every address of which is
on the public internet (no loopback, private, link-local, shared or reserved address, IPv4-mapped ones included),
connected to the address checked (never resolved again), with no redirect followed, and ended at one deadline for the
whole exchange, 5 seconds, however slowly the other end answers (the providers' calls one deadline each). A
document that could not be read is not asked for again for a minute (the last good copy, where there is one, still
answers), and each read is counted by the caller's address (10 a minute) before it is made.

**`/oauth/authorize`** answers a request it cannot take (an unknown app, a redirect it did not register, a missing
PKCE challenge, a scope or resource it does not know) on the service's own page, 400, never by a redirect to the app:
any app registers its own redirect, so a redirect there would make the service's address an open redirector. Only the
person's answer on the consent page goes back to the app's redirect.

**The device flow's writes** are conditional on the state they read (`auth.store.Kv.put_if`, `delete_if`): a poll
never writes `pending` over the person's answer, an answer is written only over a pending flow (a code already
answered is the page's 404), and of polls that read `allowed` at once, the one whose conditional delete lands is given
tokens and every other `invalid_grant`.

**Its secrets** are SSM Parameter Store's SecureString parameters under `/cad-fun/<stage>/` (`github-client-id`,
`github-client-secret`, `google-client-id`, `google-client-secret`, `email-code-key`), put by
`scripts/deploy/hosted_aws.py secrets` from the environment, and `origin-secret`, a random value the deploy makes once a
stage and passes to the stack as the `NoEcho` parameter `OriginSecret`, which CloudFront sends both APIs as
`x-cad-origin-secret`. The function reads them once an instance, at its first need of them (the events function, which
signs no one in, reads `origin-secret` alone, `ORIGIN_SECRET_PARAMETER`); a provider without both of its secrets is not
offered, and no code is mailed without the key. Nothing secret is in the stack's outputs, the function's environment,
the package, a log or the repository. A failed read breaks only what needs a secret (a provider's round trip, a code
mailed: `500`), but the origin secret every request is checked against is one of them, so while they cannot be read
every route answers 503, to be asked again. The service's origins (`ORIGIN`, the authorization server's issuer, and
`MCP_ORIGIN`) are the function's environment, from the stack's parameter `Origin`, which the deploy script sets to
CloudFront's address, or to `https://<Domain>` with `--domain` (the stack's own default, where `Origin` is empty: **A
stage's own domain**).

## The event socket

**The event socket** is `/api/events` as a WebSocket, speaking the local socket's messages
([wire-format.md](wire-format.md): the event socket): a page says `{"watch": {"documents": [<id>], "places":
[<place>]}, "cursor": <the last answer's, or null>}` as it connects and whenever what it watches changes, and
`{"keepalive": true}` every four minutes; each is answered with a batch, `{"events": [{"event", "data"}], "cursor",
"refused"?}`, and a batch of the same shape comes by itself as each change is committed. Nothing holds a connection
here: an API Gateway WebSocket API does, and calls a function for each thing that happens on one.

| Piece | What it does |
| --- | --- |
| `cad_fun/events.py` | `since(app, account, origin, names, cursor)`, the local `events_since`: what the documents and places named are now, or what changed of them since the cursor, read from the account's feed. The socket answers a watch with it; a caller that holds no socket (the CAD app's sync) calls it again with the cursor it was given |
| `cad_fun/event_socket.py`, the events function | the WebSocket API's three routes. `$connect`: the handshake, held to the gates below, and a row of the connections table for one admitted. `$default`: a message, answered as the route's response; a watch is kept in the connection's row. `$disconnect`: the row deleted |
| `cad_fun/publisher.py`, the publisher function | called by the feed table's stream with each change written (an account's in order, read as soon as it is written). It reads the account's connections (the index `account`), and says to each one that named the change's document or a place it moved a batch of what the changes it was given touched: each subject once, as it is now, with the cursor of the last change for what that connection names. A connection API Gateway says is gone has its row deleted. An account with no socket open costs one read of the index |

*The handshake* passes every route's gates and the socket's own (`wire.event_handshake`, the check a computer's socket is held to), in the API's order: who is asking, the route
table's own gate (`HostedApp._asker`, over `who.Credentials`: an `Authorization` bearer, a personal token or an access
token for the API; or, since a browser cannot set a header on a WebSocket, the same token as `?token=`, as the local
socket takes its own; or the page's session, whose cookie a browser sends with a WebSocket's handshake to the page's
own origin), with `cad:read`: 401 for no one, 403 for a suspended account (whose session signs in no one) or a
credential without `cad:read`; then an address that names nothing but `token` (400); then a browser's `Origin`, which
must be the service's own by the local rule (403: its host and port are the `Host` asked, or the first
`X-Forwarded-Host`, which CloudFront's function sets), which is what holds a cookie to the service's own pages. The
handshake renews no session (the page's other requests do). Before every gate, the handshake must carry the origin
secret (the events origin's custom header, as the HTTP API's): one without it did not come through CloudFront (the
WebSocket API's own `execute-api` address) and is refused 403. It reads no viewer's address: the socket counts no
limit by address, so CloudFront sends none, and the function drops one, and the secret, before who is asking. With no credential the hosted handshake
is refused 401, where the local one is refused 403 ("engine token required"): the page's client reads both as
refused. A refused handshake is answered with the gate's status and its
`{"error", "hint"}` (its headers are API Gateway's: a 401's `WWW-Authenticate` does not reach the caller), and never
becomes a connection. What API Gateway answers before the function is asked is its own: 426 with
`Sec-WebSocket-Version: 13` and no body for a version other than 13, and a `Sec-WebSocket-Key` that is not 16 bytes is
taken as it is (the local service answers 400). `GET /api/events` with no handshake goes to the API function, which
answers the API's 426. A message is read, what it names checked and its batch shaped by the functions a computer's
socket uses (`wire.socket_said`, `wire.Names.of` with this service's limit of documents, `wire.batch`).

*The events* are the local ones: `engine`, the service's facts as `GET /api/server` says them (a deployment's, so it
changes with the code alone); `document`, `{"id", "version", "files", "facts"?}`, the read's, or `{"id", "gone":
true}`; `home`, `{"place", "revision"}`, the revision the home's read of the place answers at the address the socket
was asked at (a row names its document by its link), null for a place that names nothing. A first answer says the
service's facts, then each document, each place. There is no `settings` event yet: a page reads the account's
settings when it loads (`GET /api/settings`), and a change in another page is not said to it. A
name is refused as locally, alone, in `refused`: an id that is no document id, a place that is none; and a document
that is not there or is another account's, in the same words for both (a preview's id among them). One reader
names at most 200 documents (every one is read for each answer, since whose it is must be known), and one more is
refused the same way.

*A cursor* is `<feed>.<number>.<names>`, opaque: a digest of the account's feed (`epoch`) and the service's code
(`instance`), the feed's number read up to, and a digest of what was named, as a local cursor names its watcher, its
number and its names. It reads as none, and is answered with the current state, where it is of another account or
deployment (a deployment's new code says its facts again), given for other names, ahead of the feed, more than 1,000
changes behind it (the state is then fewer reads), or where the feed no longer keeps every change since (30 days).
Else it is answered with the subjects that changed since, each once as it is now, in the order they last changed.
The number is read before the state, and a watch is kept in the connection's row before the state it is answered
with is read: a change committed after that read finds the row and is said by the publisher, one before it is in the
answer, and one in between is said twice (a page hears a state it has as nothing new). A keepalive is answered with
the cursor the connection's watch was answered with.

*Where it differs from the local socket*, beside the above: the connection is not this service's, so it cannot ping a
quiet page (the page's keepalive is what keeps it), close with a status of its choice (a failure of the function's
ends the connection, which the page sees closed normally, 1000, and it connects again), or end a socket when its
credential ends (a token that expires is held until the connection does, two hours at most). A change is said by the
publisher within its few tries (three); past them it is dropped, and the page reads it when it next says a watch or
connects. A deployment's new facts are said to a page when it next connects, not to the sockets open then. The index
of an account's connections follows its table by a moment (it is eventually consistent), so a change committed within
that moment of a connection's watch may go unsaid to it until the next.

*Limits.* API Gateway carries text alone (a binary message closes the connection, 1003, as locally) of at most
128 KiB a message (1009 past it; the local socket takes 1 MiB), in frames it documents as 32 KiB at most (a page's
message of 130 KB in one frame was taken all the same). It drops a connection that said and heard nothing for 10
minutes, with no close frame, and ends any connection after 2 hours; the page connects again with its cursor and is
told what changed while it was away. A batch over 120,000 bytes is said in several, each a batch of its own, the
cursor on the last alone (the others say `null`, so a page that leaves in between asks again from the cursor it had);
a document whose own event is over that (about a thousand files) cannot be said and is refused by its name. The
stage lets through 100 messages a second, 200 at once (`DefaultRouteSettings`). The events function has API
Gateway's 29 seconds to answer a message.

*How long it takes* (measured on staging, through CloudFront, from us-east, with sign-in's credentials): a
connection opens in about 0.13 s, with a token or a session alike (0.6 to 0.8 s where the function starts anew), and
a watch is answered in about 0.06 s. A change reaches a socket 0.1 to 0.5 s after its commit returns (on a trial stage
before, up to 1.4 s after one that comes alone: Lambda reads a quiet stream less often). The publisher's first call
after a deployment adds about half a second.

*Through CloudFront*, a page opens `wss://<address>/api/events`. A WebSocket API answers at its stage's path alone
(`/events`; anything below it is 403), so the behaviour for `/api/events` runs a CloudFront function that sends a
handshake (a request with a `Sec-WebSocket-Key`: a function is not shown `Upgrade` or `Connection`) to the WebSocket
API as `/events`, and anything else to the HTTP API (with the viewer's address, as on `/api/*`, and its origin's
secret), each with the host the viewer asked for as `X-Forwarded-Host`. Every header but `Host` and the query are passed on, so the bearer token, the cookie, the origin
and `token` reach the function.

*What it costs* (us-east-2's list prices): a WebSocket API is $0.25 a million connection-minutes and $1.00 a million
messages, each way, counted in 32 KiB; a function $0.20 a million calls and $0.0000133 a GB-second (arm64, 1 GiB
here); a table $0.125 a million read units and $0.625 a million write units; CloudFront $1.00 a million requests and
$0.085 a GB. Lambda's reads of a table's stream are not charged. So an open socket with nothing changing is about
$0.00005 an hour: its 60 minutes ($0.000015), its fifteen keepalives and their answers ($0.00003), and the fifteen
calls that answer them, about 9 ms each with one read of the connection's row ($0.000007). Connecting adds about
$0.00001: CloudFront's request, three calls, the row written, changed and deleted, the first watch and its reads. A
page open all month is about 4 cents. A million events, each one change said to one socket, are about $2.30: the
messages ($1.00), the publisher's calls ($0.20) and their time (about 40 ms each, $0.55), its reads (the account's
connections, its feed's epoch, the document, and the place's revision, which reads the home's rows: about $0.50 for an
account of a few dozen documents, more for a longer home), and CloudFront's bytes (a few cents). Each further socket
that hears the same change adds its message. Nothing is paid while no socket is open and nothing changes.

## The account's documents

**The account's documents** (`cad_fun/documents.py`, `preferences.py`, `app.py`, over `storage.py`): everything a
client needs to put documents in an account, change them and share them, with no CAD work. Only a document's current
version is kept; a file's bytes once an account, by their SHA-256, whatever names them; held to the account's budget
(*The account's budget*, below).

*An upload*, `POST /api/uploads` `{"files": [{"sha256", "size", "name"?}]}` (at most 1,000), is answered `{"uploads":
[{"sha256", "url", "method": "PUT", "headers"}], "held": [<sha256>], "expires"}`: for each file whose bytes the
account does not hold, a link that PUTs them to their key, signed with the headers given (`content-type`
`application/octet-stream`, `content-length`, `x-amz-checksum-sha256`, `if-none-match: *`), which the client sends as
they are; for each it holds, its digest alone. S3 takes the bytes only of that length and SHA-256 (400 for others,
403 for other headers) and only once (412 to a PUT of bytes held since: done). A link may be started for 15 minutes
(S3 checks that as a request starts; the bytes may take longer). A file is one signed PUT, not a multipart upload: S3
checks a single PUT's whole bytes against their SHA-256, where a multipart upload's checksum is a digest of its parts'
digests, never the file's, so its bytes could not be held to the key that names them without reading them again; one
PUT takes up to 5 GB, past the 4 GiB a document holds in all. A size said of bytes held that is not theirs is refused
(400).

*A commit*, `POST /api/documents` `{"name", "kind", "files", "source"?, "facts"?, "parameters"?, "shared"?,
"expect"?}`, commits a document's next version of bytes the account holds:

* `name`, the account's name of the document, a path (`parts/arm.xbf`): the account's document of that name is
  found, or made (one name is one document, however many commits of it come at once: the name's claim is written in
  the commit's transaction, on condition that none is there). A row's `name` is its own file's (`arm.xbf`), as a local
  row's is; the name, and so its folder (`parts`), is the read's and the row's `location`;
* `kind`, its type's id, one the service keeps (`xbf`, `step`, `stl`, `threemf`, `glb`, `dxf`; the read's `3mf` too);
* `files`, `[{"name", "sha256", "size"?}]`: what its page draws, its own file first (of its kind's suffix), then the
  assets its viewing reads (`sharing.asset`): what a page fetches;
* `source`, a model's alone, the same shape: what a clone writes beside its files to build it again, each a name a
  source takes (`sharing.source_name`: never a hidden file, settings, compiled code or a library). A page never
  fetches it; the read lists it apart (`source`);
* every name a path a share takes (`sharing.sharable`), none beginning with `-` (a command handed it would read it as
  an option: `storage._name`); no two of them one file where a system compares names
  without their case (`sharing.collision_key`), none that would make a command in a clone's folder read a version
  control's settings (`sharing.controlled`): as `cad push` and `cad clone` judge them;
* `facts` (an object) and `parameters` (a list), where the client knows them; `shared`, where it says (else a new
  document is not shared, and a next version keeps what it was); `expect`, the version it read last.

It is answered with the owner's read and the document's `link`, `<origin>/p/<id>`: 201 for a new document, 200 for a
next version, and 200, nothing written, for the version it holds (a commit sent again). Refused 409 `code`
`missing`, `missing` the digests, where the account does not hold some file's bytes (upload them, commit again); 409
`code` `conflict` where the document is at another version than `expect`, or moved while the commit was made; 413
past a ceiling; 400 for anything else, saying what. A commit is the storage's transaction (**A commit**, above): the
document's change in the account's feed, which a page watching it, or its home, hears.

*The account's budget* (`storage.py`'s `ACCOUNT_BYTES`, the stack's `AccountBytes`): **none by default** (the
parameter's 0, the store's `None`): nothing below is checked or refused, no day's links are counted, and what an
account holds is counted on its item all the same. The parameter and the checks stay for a deployment that sets one
(`--account-bytes <n>`), and the rest of this paragraph, and every budget of bytes this document names, is of such a
deployment. The budget is of what an account's documents hold together, each document's current version (its files and source) counted, not deduplicated
across documents, so never less than the bucket holds of them. It is counted on the account's item (`stored`), set in
the commit's own transaction and given back by a document's delete (the sweep frees the bytes themselves within its
grace). A commit that would take the account past it is refused 413, as is an upload whose new bytes would (an MCP
tool's refusal says `too_large`); the error says what the account holds, its budget and what the request needs.
The links signed in a day are counted too (`signed`, `signed_day`), one budget's worth a day: bytes uploaded and
never committed are counted by nothing until the sweep removes them a day later, so at worst an account holds its
budget committed and two days' links (two budgets) uncommitted, 15 GiB of S3 ($0.023 a GB-month: about $0.37 a month
held so; a full budget alone about $0.12). The capability answer has no place for it, so the budget is said by the
413 alone. A task's commit is a commit: a build whose document would take the account past its budget fails
(`too_large`, the same words) and keeps nothing. What the service makes of a document for its page (**What a page
draws**: about as large again as a STEP, three times an `.xbf`) is not counted among its documents: it has a count
and a budget of its own, the same size (`made`, on the same item; *How much is kept*, there), so at worst an
account holds one more budget of S3 than the three above.

*Ceilings*, technical: a file at most 4 GiB (what a push sends in all, under one PUT's 5 GB); a document's
files and source at most 1,000 together and 4 GiB together; its item at most 300 KB (its names, facts and parameters:
a table's item holds 400 KB); a request's body 4 MiB (an upload's or a commit's); an upload's link 15 minutes; a file's
read link 5 minutes.

*A delete*, `DELETE /api/documents/<id>`, its owner's alone, answered `{"id", "gone": true}`: one transaction of the
document, its name's claim and its change in the feed, which names it with no version, so a page watching it hears
`{"id", "gone": true}` and its home's places move; its link answers no one after (404 to its owner, as to anyone).
Its bytes are left: another document of the account may name them. The sweep takes the bytes no document names
once they are a day old (**Deletion and the sweep**, below).

*A share*, `POST /api/documents/<id>/share` `{"shared": true|false}`, its owner's alone, answered with the owner's
read: a document is shared by a flag on it. Its link is its own, `<origin>/p/<id>`; anyone with it reads the document
as it is now, and a later commit changes what they see; unshared, it is refused them at once. A flag
and nothing else: no version pinned, no zip. The change is numbered in the feed as any other (its version unchanged); said again it
changes nothing.

*A shared document* is read without a credential, or with any credential that is not its owner's; nothing else of
its account answers a visitor. The routes that answer one, and nothing else:

| Route | To a visitor of a shared document |
| --- | --- |
| `GET /p/<id>` | the viewer's page (any other id: the one `404` page, the same for a document that is not there) |
| `GET /api/server` | the service's facts (public, as before) |
| `GET /api/documents/<id>` | the read, without what only its owner reads (`location`, `shared`, `link`, `takenDown`) |
| `GET /api/documents/<id>/file?name=` | a file of its `files` or its `source`, as its owner reads it |
| `GET /api/documents/<id>/thumbnail` | its picture, as its owner reads it (404 where none is kept) |

Any other route, and these for a document that is not shared, taken down, or whose account is suspended, answer a
visitor as a document that is not there: 401 with no credential (sign in), 404 with another account's. A visitor reaches no home,
no other document, no change (a delete, a share, a star, a preview, a commit) and no event socket. The page of a
shared document a visitor opens therefore reads it once: the socket admits accounts alone (its handshake is refused,
and the page closes it for good and shows the document as it read it, not live), and a watch names only the
account's own documents. A visitor signed in to another account keeps its socket, and its page watches no share it
does not own (only its owner's read carries the document's `link`): it reads it once and shows it not live. A visitor's watch of the one shared document would need an anonymous connection, admitted
by the document's id alone, held under the owner's account (so the publisher reaches it), metered nowhere: a public
surface that costs the owner and that nothing limits yet. It is left for when there are limits; until then a later
push is seen by a visitor when the page is loaded again.

*The home's changes*, `POST /api/home` `{"action", "id", ...}`, the local wire and its refusals (`wire.HOME_ACTIONS`; 413
past the local body's ceiling), answered `{"row"}`: `star` and `unstar` kept (a change in the feed moving `recents`
and `starred`); `opened`, a page shows the document: its picture is started where none is kept or being drawn (**What
a page draws**), and when it was opened is kept nowhere (a row's `opened` is null, and the home orders by when a
document changed); `picture` (`png`, `version`) checked by the API's one handler (the body's shape, then the document, then what its type
says) and refused (400) in its one sentence for every document here: a picture is the page's to send only of a kind its own reader draws (a board,
a schematic), none of which the service keeps, so every document's picture is the service's own. A document that is
not the account's is the local 404 ("no document <id> is here").

*The account's settings*, `GET` and `PUT /api/settings`, the local wire, kept per account (the `settings` map of the
account's item, a section a setting, as the local settings file keeps them), checked by the local modules' own rules
(`background`, `grid`, `language`, `navigation`, `theme`; What's new's `seen` and the notices' `dismissed` added to,
never taken from), the whole change checked before any of it is kept, 413 over 4,096 bytes. What only a computer does
answers as the local service answers where it cannot: `telemetry` null and a change of it 409 ("this viewer keeps no
usage stats"), `auto_update` null and a change 409 ("this cad does not update itself"); `share` null too, the local
switch being whether a computer pushes at all, and a change of it 409, naming a document's share. What's new's
`release` is the minor of the release the service answers as; an account with no section yet is a new person's, who
has seen everything up to it, which its first read keeps, so the next release's notes show.

*A clone* needs a document's files with what each is, and its source: its read lists both (`files`, its own first,
then its assets; `source`), each with its size and SHA-256, and its file route reads each of either, to its owner and
to a visitor of a shared document alike. Nothing is missing for it, and `cad clone` reads it so (**Sharing**).

*How long it takes* (measured on staging, through CloudFront, from us-east, with a personal token, the function
warm): an upload's answer 0.14 to 0.18 s, a PUT of a few KB to S3 by its link about 0.15 s, a commit 0.15 to 0.2 s,
a read, a share, a star or a settings change about 0.1 s each, and a page's socket hears a commit, or a delete,
0.3 to 0.4 s after it returns.

## The MCP server

**The MCP server** (`cad_fun/mcp.py`, over `views.py`, `tunnel.py` and `tools.py`) is `<origin>/mcp` on the API
function: the computer's tools, by their local names and shapes, over the account's documents, for an agent app that
signed the person in (an access token of the `<origin>/mcp` audience, or a personal token). One tool set, two
backends: where a tool here answers what the local one answers, its schema and its answer are the local ones; where
it cannot, the difference is said below.

*The transport* is Streamable HTTP, stateless, JSON only: each POST is one JSON-RPC message (a batch only where the
version header is absent or `2025-03-26`), answered `application/json`; a notification `202`; any other method `405`
(`Allow: POST`), a body that is not JSON `415`, an `Accept` that takes neither JSON nor an event stream `406`, a
version header the server does not speak `400`, a message over 5 MiB `413`. Versions `2025-11-25`, `2025-06-18`,
`2025-03-26` and `2024-11-05`; an `initialize` of another is answered with the newest. No session id is issued and
none is read. A caller with no token, or a token of another audience (the API's, `/v1`), is challenged `401`
(`error="invalid_token"` for the second); a tool whose scope the token lacks is `403`, `WWW-Authenticate: Bearer
error="insufficient_scope", scope="..."`. Reads need `cad:read`; `cad_push`, `cad_clone`,
`cad_delete` and the CAD work need `cad:build`.

*The tools*, listed in this order:

| Tool | Here | Where it differs from the local tool, and why |
| --- | --- | --- |
| `cad_open {source}` | opens a document in a new CAD tab: its launch (`{protocol: 11, page: "viewer", model: <id>, surface: "agent", browser: <origin>/p/<id>, version}`), and in `_meta` the read (`dev.texttocad/document`), the service's facts (`dev.texttocad/server`) and the view's capability (`dev.texttocad/httpToken`) | `source` is a path in the account (`parts/arm.xbf`) or a link to a document (`<origin>/p/<id>`, or cad.fun's), never a computer's file; another account's document only where it is shared |
| `cad_show {source, view?}` | sends a document to the thread's CAD view: `{delivered, view?, seen?, opening?}` | the same answers; which view is the thread's is told by the app's `_meta.threadId`, and a show made while a tab cad_open opened has not yet synced is held for it (a minute) |
| `cad_list {place?, search?}` | the account's home: `recents` or `starred`, the local row's keys beside `location` and `shared` | no projects or folders: the account's documents are named by path, not kept in folders |
| `cad_push {name, text \| content \| sha256+size}` | commits a document's next version: a small file in the call (at most 3 MiB), else an upload link | what the caller can reach: a computer's tool takes the path of a file there; here the call carries the content (a small file), or asks for a link the client PUTs the bytes to |
| `cad_clone {link, folder?}` | copies a share (its files, and its source where it was shared with it) into a folder of the account; a model's scripts answered as text (up to 256 KB) | where the clone lands: a computer's tool writes the files into a folder there; here they land in the account, as its documents |
| `cad_delete {source, yes?}` | deletes the account's document, once the person has said yes: without `yes` true it changes nothing and is refused (`confirmation_required`), naming the document | the local tool deletes a file of the computer's, asked the same way; here the document is the file |
| `cad_resume {page, model?, surface?}` | the page's: its launch issued again, as `cad_open` or the home made it, with the same `_meta` (the read where the asker still reads the document), for a view whose capability is refused or whose launch is an earlier protocol's | the model is a document's id, not a path; the capability is the account's under the stage's secret, so a view outlives a deployment and asks again only where the secret changed |
| `cad_sync {view, surface, app, model?, focused?, seen?, watch?, cursor?}` | the page's: says the view is open and takes the requests waiting for it, and answers the events of what it watches since `cursor` (`events.since`, the event socket's) | `nextSyncMs` 2000, not 1000: each sync is a function's call; the page alone calls it (`app`: the account's view capability) |
| `cad_http {method, url, headers, body?}` | the page's: one request to this service, answered `{status, headers, body (base64), encoding?}` as the local tunnel answers it | the document's file and `/app` are read from S3 in ranges, as bytes (the API answers a file by a `307` a page in an app's frame cannot follow); `GET /app` is answered whatever capability the call carries, as the local one is |
| `cad_build {name, code?, model?}` | builds a model of a script of the account on the CAD functions, and answers the build's report and the `document` it committed | the local tool builds a file of the computer's; here the script's text is sent (or was, the last time) and the built `.xbf` is the next version of the account's document of that name |
| `cad_inspect`, `cad_snapshot`, `cad_export`, `cad_dfm` | the command's verbs on a document, answered as the local tools answer: the command's JSON, a snapshot's pictures as images | the schemas are the local ones for the hosted server (`cad._mcp.catalog`); `source` is a document, and what a verb writes is answered in `downloads` (links), never at a path: an export takes a `format` and no `dst` |
| `cad_wait {task}` | waits for a task that was still running when its call answered | no local tool: a local call blocks until the work ends, a function's call cannot |

*Views.* A view is a CAD tab that syncs: the `Views` table (key `account`, `view:<id>`), one item a view with its
surface, thread, model, when it last synced and whether it is in sight, and the requests waiting for it; a sync is one
`UpdateItem` that says the view and takes its requests (`ALL_OLD`), a show one conditional append. A view is live for
75 s after its last sync (30 minutes while out of sight); items expire an hour after (TTL). An account's views are
the account's, not a connection's: the server is stateless and an app's session is unknown to it, so the thread is the
app's `_meta.threadId` where it gives one. Where no view of the account has synced, cad_open cannot tell whether the
app shows CAD tabs, and says so, with the browser link (the local server knows its client).

*The page* is the computer's MCP app (`apps/mcp`'s `shell.html` and its `app.js`), kept in the bucket under
`site/mcp/` (`hosted_aws.py site`; the page draws a stored document from `/api/derived` through `cad_http`), served as
`ui://cad/<build>/app.html` (`text/html;profile=mcp-app`, the local CSP: `connectDomains` and `resourceDomains`
`data:` and `blob:`, clipboard writes), and any build's URI is answered with the current one. It speaks the local
wire, `cad_sync` and `cad_http`, which this server answers; its requests run in the function, as the account (their
`authorization` and `cookie` dropped), never over the network.

*Limits*, Lambda's: an answer of at most 6 MB (6,291,456 bytes) and a request of at most 6 MB. A message at most
5 MiB; an answer at most 6,000,000 bytes, a larger one refused, saying so (a tool's as its error, any other as `-32603`); `cad_http` reads at
most 4 MiB a reply (the local tunnel's), so a page reads a large file in ranges; `cad_push` takes at most 3 MiB in the
call (base64 grows it by a third under the request's ceiling), else answers a link to upload by.

*The CAD tools* (`cad_fun/tools.py`) are tasks (**Tasks**, below): there is one task mechanism in the service, and a
tool's call starts, waits for and reads a task exactly as `/api/tasks` does, so nothing here runs CAD and the two
see each other's tasks. They are listed between `cad_show` and `cad_list`, only where the stack has the CAD
functions. The verb tools' entries (name, description, input schema, annotations) are the command's own catalogue
for the hosted server, read from `cad._mcp.catalog` as the package carries it: one source, and no generated copy is
read by this service. A call's arguments are checked against that schema first (a refusal in the local server's
words, and no task); `source` is resolved as every tool resolves one (a path in the account, or a link; a share by
its link), and the rest are the task's arguments. `cad_build` needs `cad:build`, the verbs and `cad_wait` `cad:read`.

A call waits up to 20 s for its task (the function answers within 29). One that ends in time is answered as the local
tool answers: the command's JSON as the text and the structured content, a snapshot's PNGs as image content (at most
the catalogue's eight, 3 MiB each, and no more than the answer has room for: one left out is named), a refusal or a
failure as an error result `{"ok": false, "error", "reason", ...}` (an account that runs as many tasks as it may is
`busy`, and told which to wait for with `cad_wait`). What the hosted answer adds is where things are: `downloads`,
each file the task wrote as `{"name", "bytes", "url"}` (an export's file, every picture), and `document`, what a build
committed (`{"id", "kind", "name", "location", "version", "new", "link"}`, its `location` what `cad_show` and the
verbs take as `source`). A task still going after 20 s is answered `{"task", "state"}` with a line saying to call
`cad_wait {"task"}`, which waits as long again and answers the same way, as often as it is asked. MCP's own tasks
(2025-11-25) are offered beside it for a client that speaks them: `tools/call` with `task` answers the task at once,
then `tasks/get`, `tasks/result` (which waits as a call waits, and is refused `-32000` while the task still works, to
be asked again) and `tasks/cancel`; a task's state `canceled` is MCP's `cancelled`.

*How long it takes* (staging, through CloudFront, from us-east, with an access token an app was given): after the
function idled 20 minutes, an `initialize` 0.79 s (a function's start), then `tools/list` 0.18 s and `cad_list`
0.22 s; warm, `initialize`, `tools/list`, `cad_list`, `cad_show` and `cad_sync` 0.06 to 0.12 s each, `cad_push` of a
small file and `cad_open` 0.13 to 0.16 s, a sync hearing a push 0.11 s after it returns, `cad_http` of a document's
read 0.06 to 0.1 s, and of the 1.9 MB `/app` about 0.4 s.

## Deletion and the sweep

**Deletion and the sweep** (`cad_fun/sweeper.py`, the sweeper function: Python 3.13 on arm64, 512 MB, at most 5
minutes a call). One function, called three ways: by the API, without waiting for it, to delete an account just
marked; by itself, to go on with a deletion its time ran out on; and each hour by an EventBridge rule, for the
accounts queued and due (the accounts table's index `sweep-due`). Nothing of it runs between its calls, and every
piece of work it does is bounded and done again from what is left: a call stops before its time does, and the next
goes on.

*An account's deletion.* `DELETE /v1/account` (or the account page's form) marks the account's item `deleting` and
queues it, due at once, then calls the sweeper and answers `204`. From the mark, no credential of the account is
taken (a session, a personal token, an access token: who is asking reads the account's standing; a refresh, a code's
exchange and a device flow's poll are refused, so no grant or token is made for it), nothing it shared answers a
visitor, and no change of its documents is written (every change's transaction is conditional on the mark's absence).
The sweeper then deletes, in batches, its tasks (each one still going marked to stop, then their rows and what
they left under the temporary prefix: **Tasks**, below), its event sockets (closed, then their rows), sessions, personal tokens, grants
and access tokens, views, documents and their names' claims, feed, bytes, and its identities, addresses and username,
each where it still names this account; its item is cut to a tombstone (its id, the mark, the queue's fields), its
email, name, username and settings gone with the rest. The tombstone is due once nothing begun before the mark can write anything of
the account (a request's 30 seconds; an upload's link signed before it, until the grace has passed); the call that
finds it due deletes everything once more and then the tombstone. A deletion that stops is taken up by the next call,
its own or the hour's: the account stays queued until the tombstone is gone. An email code, a device flow, a consent
or a sign-in's round trip is not kept by the account and ends in its minutes. *Signing in* with the same identity or
address during the deletion or after it makes a new, empty account with a new id: the old one is none to sign-in from
the mark, and the deletion leaves the identity and address items the new account holds. Its username is free to anyone
from the mark too.

*The sweep* takes, per account, the bytes no version of a current document names (uploaded and never committed, the
version a commit left behind, a deleted document's) once they are older than the grace. What may leave such bytes (an
upload's link, bytes written or copied, a commit, a delete) queues the account (`sweep_queue`, `sweep_due` the grace
on, kept where it was sooner) and writes its `sweep_mark` anew. A run reads every document of the account from the
index `account-updated`, then, a segment of at most 5,000 keys at a time: takes the account's lease, moving its
generation on (`sweep_gen`; `sweep_until`, a minute); reads the feed's changes since its read of the index less 5
minutes, consistently, and each document they name again; deletes the listed bytes no document named that are older
than the grace, no request sent later than 30 seconds into the lease, by an S3 client that sends each once and gives
up after 15 seconds; and gives the lease back once every delete answered (else lets it run out). A run that runs out
of time keeps where it reached and goes on in the next; one that reached the end takes the account off the queue,
unless it left bytes too young (due when they are old enough) or the mark moved while it ran (due a grace on).

*Why a commit never names bytes the sweep took.* A commit reads the account's item, waits while a lease is held (10
seconds at most, then `409`), keeps the generation it read, asks S3 which of its bytes are held, and writes its one
transaction conditional on the generation being the one it read. Take a segment that deletes bytes `b` under a lease
taken at `L`, and a commit naming `b`. If its transaction was written before `L`, the segment saw it: in the index, or
in the feed's changes it read under the lease, which reach back past any lag of the index. If it read the generation
before `L` and wrote after, the lease moved the generation, so its transaction is refused and its next turn reads the
item again, after `L`: the last case. If it read the item after `L`, it waited for the lease to be given back (every
delete answered) or to run out (30 seconds past the last delete sent, which itself is given up on after 15), so it
asked S3 after the segment's deletes and is told `b` is missing (`409` `missing`: send it again). The argument needs
every write that names bytes to be a commit (a star or a share keeps the files it had), the index to follow its table
by less than the 5 minutes less a request's 30 seconds, S3 to have done or dropped a delete within the lease, and the
functions' clocks to agree to well within those 15 seconds; it needs no grace. *The grace* (`SweepGraceSeconds`, a
day; at least a minute) keeps an upload from being taken before its client commits it: a link may be started for 15
minutes, and one PUT of a document's largest file, 4 GiB, takes about 18 hours at 64 KiB/s, so a day covers a slow
client with room. A trial shortens it by the stack's parameter, nothing else.

*Only a document's current version is kept*: nothing reads a version a commit left behind or a deleted document's,
but a read link signed before (5 minutes); the bucket keeps no object versions, and the sweep takes the bytes after the
grace. A file's bytes a later commit names again (the same SHA-256) are named, and kept. The pieces a page draws
(`accounts/<account>/derived/<the bytes' SHA-256>/`, **What a page draws**) go with the bytes they were made of, in
the same run, and those an earlier build of the service made go whatever names their bytes. A segment takes what
it deleted of them off the account's count (`made`), and a pass that reached the end with the mark where it began
sets the count to what it listed and left (`sweep_made`, the sum carried from segment to segment): *How much is
kept* (**What a page draws**).

*What it costs* (us-east-2's list prices): the hourly call, when nothing is due, is a query of the index and about
0.2 s of a 512 MB function: about 720 calls and 70 GB-seconds a month, within Lambda's free tier and otherwise about a
tenth of a cent; the rule is free. Each queued account's run is a query of its documents, an S3 list a thousand keys
($0.005 a thousand lists), the feed's tail, and its item written twice a segment and once at the end (S3's deletes are
free). The two indexes add a write to
each change of an account's queue fields and to each session made or ended (on demand, $0.625 a million writes).

## Moderation

What the acceptable use rules (`/acceptable-use`) promise, kept by the function and by commands an operator runs; how
an operator uses them is [apps/hosted/ABUSE.md](../../apps/hosted/ABUSE.md).

**Reports** (`cad_fun/reports.py`). `GET /report` is the form, anyone's, no account needed, its page the static
site's (`site/pages/report.ts`) with marks the function fills in: `?link=` fills in the document's link (the viewer's
page opens it so, from a document's ⋯ menu: Report). `POST /report` (a form, 16 KiB at most, else 413) takes the
document's `link` (one that names `/p/<id>`), a `reason` of the closed list (`illegal`, `copyright`, `malware`,
`harassment`, `csam`, `other`: `cad_fun/moderation.py`'s `REASONS`, which a test holds the form and the rules to),
`words` (2,000 characters kept) and an optional `address`; a report not taken is the form again, saying why, with
what was given (400). A report taken is kept (the moderation table's `report`, a year), the operator is told, and the
answer is `303` to `/report-sent`, the same whatever the link names: the reporter learns nothing of the document or
its owner. Reports are counted by the client's address alone (5 an hour), over it answered 429 with `Retry-After`;
never by the day's total, so no one can fill the day and silence everyone else's reports. Every field is kept as
printable text (control and format characters out). The operator is told by an SNS topic (`ReportsTopic`), which
mails the address the stack's `ReportsTo` names (SNS asks it once to confirm), of a report whose link names a
document that is there and shared (one taken down, or never shared, is kept and not mailed: the reporter's answer is
the same), once a day a document, within 50 notices a day, the 50th saying it is the day's last, so the form cannot
be used to flood that mailbox; a notice that fails is logged, its report kept. The notice names the document by the
service's own link, `<origin>/p/<id>`, built from its id, never the link the reporter typed. SES is not used: the
topic needs nothing always on and its first thousand mails a month cost nothing.

**A takedown** (`Moderation.takedown`) of one document: where its reason is one the law asks what was taken down to be
preserved for (`HOLDS`: `csam`, `illegal`), its files (its own, its assets and its source) copied under `held/<id>/`
(the bucket keeps them a year, whatever happens to the account), and for any other reason none (the terms promise
deleted content is gone but what the law asks to keep); then in one change numbered in its account's feed
(`Store.change`) its share ended and `taken_down` set (`{"reason", "at"}`), so its page hears it; then its record
(`takedown`, with its files' digests and those it `held`) and a `blocked` item for each digest. The digests are those of
the document the change wrote, with the first read's: a commit that lands between the read and the change has its files
held (for those reasons) and blocked too. From then its link answers a visitor and any other account as a document that
is not there; its owner still reads it, and their home's row and its read carry `takenDown`, which the viewer's page
says (Taken down, and why, with where to contest it). A share of any document, of any account, is refused (403, `code`
`taken_down`) where the document is taken down or any of its files' digests is blocked: the store asks
(`Store.share_check`, `Moderation.check_share`, one BatchGetItem) whenever a commit or a share would leave a document
shared. Every store made from a function's environment holds itself to it (the API's, the event socket's, the finish
function's, the sweeper's, and the operator's commands': `Tables.moderation`), so a task's commit is refused as a push's
is (the task fails, `reason` `taken_down`; an MCP tool's refusal says the same). Deleting the document or its account
deletes none of the moderation table's items or the held files. **A restore** undoes it: the digests unblocked (each
only where this takedown blocked it), the held copies (where any) deleted, the document, where it is still there, shared
again as it was and unmarked, and the record marked restored, kept a year more. **A suspension** is the account's
`suspended` and `suspended_reason`, as before (**Who is asking**), now set and lifted by a command.

**The operator's commands** are the deploy script's (`hosted_aws.py reports`, `reports --show`, `actions`, `takedown`,
`restore`, `suspend`, `unsuspend`), run on AWS credentials: no route of the service reaches any of it, and there is no
admin token. Each act writes an `action` record: what, to what, why, when, and who (the caller's ARN, `sts
get-caller-identity`), kept a year. What they print of a report (its link the document's own, built from its id; its
words and address as kept) escapes control and format characters, so nothing a reporter typed acts on the terminal. The stack's managed policy (its output `OperatorPolicy`) is what they
need, and nothing more: `DescribeStacks` on the stack; `GetItem`, `PutItem`, `DeleteItem`, `Query` and
`BatchGetItem` on the moderation table; `GetItem`, `UpdateItem`, `PutItem` and `ConditionCheckItem` on the accounts,
documents and feed tables; `s3:GetObject` on `accounts/*/blobs/*`; `s3:PutObject` and `s3:DeleteObject` on `held/*`.

**Limits.** No firewall product (WAF is a standing cost): API Gateway's own throttle on the stage, and counters in
the codes table (`cad_fun/limits.py`, `auth.store.count`: one conditional update a request, its window's row
expiring), by account or by the client's address. There are no per-route throttles: each was a total for everyone,
so one caller at a few requests a second took that route (sign-in, the report form, every build) from everyone.

| What | Limit | Where it came from |
| --- | --- | --- |
| The HTTP API, every route together | 50 requests a second, bursts of 100 (the stack's `ThrottleRate`, `ThrottleBurst`) | with the API function's 50 reserved instances (the stack's `ApiConcurrency`, of the account's 400), what one stage may hold; well above a person's use and a few agents' |
| An account | 600 requests a minute, API and MCP server together | the service this one replaced |
| A task (`POST /api/tasks`) | 6 tasks and 2 builds an account at once, and the CAD functions' reserved concurrency (`BuildConcurrency` 10, `ReadConcurrency` 20) | each starts a CAD function |
| A wait for a task's end (`?wait=`, `cad_wait`) that would hold | 6 begun in 20 seconds an account, 15 from everyone (30% of `ApiConcurrency`) | a wait holds an API instance up to 20 seconds, so waits hold 30 of the 50 at most (60%), and the rest answer every other request; a wait past either count is answered at once, as `wait=0` is |
| A visitor's read of a shared document (its read, files and page) | 120 a minute by the client's address | the replaced service's public limit |
| A client registration | 10 an hour by address | the replaced service's sign-ins: 10 |
| A sign-in's step (`GET /signin/github`, `GET /signin/google`, `POST /signin/email`, `POST /signin/email/verify`, `POST /oauth/device`) | 10 a minute by address, together | a person signs in a few times; an email code keeps its own counts besides (by address, by mailbox, by both) |
| An app's request (`GET /oauth/authorize`) | 30 a minute by address | an app asks once a sign-in; a few apps at once |
| A token's exchange or revocation (`POST /oauth/token`, `POST /oauth/revoke`) | 60 a minute by address | a refresh an hour an app; many apps behind one address |
| A read of an app's client metadata document | 10 a minute by address, before it is made; one that failed is not read again for a minute | each is a fetch the service makes on the caller's word (**What it fetches**) |
| A report | 5 an hour by address | a person reports a few things; never the day's total, which would let one caller silence everyone |
| The operator's notices | one a document a day, 50 a day | a mailbox a person reads |
| An account's documents | none by default; where the stack's `AccountBytes` sets one, that many bytes, and one budget's upload links a day | *The account's budget* (**The account's documents**) |
| What is made of an account's documents (their pieces, exports and pictures) | a pack of `max(64 MiB, 8 x its file)`, an export of 300 MiB, a picture of 1 MiB, and of an account nothing by default (where `AccountBytes` sets a budget, that again, counted apart from its documents) | *How much is kept* (**What a page draws**) |
| An account's time on the CAD functions | no budget of the hour by default (`tasks.HOUR_SECONDS`, which a deploy may give one); six makings of what a page draws at once (what two commits start), which stays: it is what one account holds of the `read` function's instances at once, not a quota | the instances are everyone's: *An hour's seconds* (**Tasks**) |

Over a counter's limit the answer is 429 with `Retry-After` (its window's length, in seconds), `code` `rate_limited`
where it is JSON. The HTTP API's own throttle answers 429 `{"message":"Too Many Requests"}` with no `Retry-After`:
API Gateway adds no header to its own answers. A request inside an MCP call is counted once, as the call. The
replaced service's 30 builds an account is the task mechanism's: 6 tasks and 2 builds an account at once
(`tasks.py`), beside the account's 600 requests a minute.

*What an attacker can still cost, an hour, at the limits* (us-east-2's prices). The stage's throttle is the
ceiling: the per-route throttles never lowered the total, and the counters by address add a write to a request at
most. Through the HTTP API, at its throttle of 50 a second, 180,000 requests: API Gateway $0.18, CloudFront's
requests $0.18 and its bytes out (the function's answers are a few KB; at 50 KB each) $0.77, Lambda's requests $0.04
and its time at most $2.40 (50 reserved instances of 1 GiB on arm64 busy the whole hour, as fetches held to their
5 seconds could keep them; about $0.25 at a tenth of a second each), DynamoDB about $0.45 (three writes and five
reads a request, on demand), CloudWatch's logs a few cents: about **$1.90 an hour typically, $4 at worst**, under
$100 a day. The accounts' bytes have no ceiling by default ($0.023 a GB-month of S3, whatever an account commits);
where a budget is set they are each account's budget at most (about $0.12 a month a full one of 5 GiB, $0.37 with
two days' uploads never committed). That is a bill, not an outage, but anyone at the stage's rate stops the API for
everyone: honest callers share the same 50 a second, and only a rule by address at the edge closes that, which is a
firewall's standing cost (WAF's rate rule, about $6 a month a stage and $0.60 a million requests); the owner decides
on the firewall. The event socket's
API (100 a second) adds about $1 an hour. The CAD functions, for whoever has accounts enough to fill them, are
bounded by their reserved concurrency: 10 builds of 10 GiB and 20 reads of 4 GiB (x86_64) busy the whole hour are
$6.00 and $4.80, **about $11 an hour** more at worst, a stack parameter each. Not bounded by any of this: what CloudFront serves without the function (the
static site and the viewer's files, cached: $0.085 a GB out, so a flood of the viewer's largest file costs what its
bytes do) and the bucket's own links, each good for five minutes and reusable ($0.09 a GB out). AWS Shield Standard,
included, absorbs floods at the network's layers, not requests that look real; the answer to a flood of those is the
WAF rate rule above, or a smaller throttle, a stack parameter, which lowers the bill and not the gap.

## The front pages and the static site

cad.fun and the project's site are one site. What the service shows a browser signed in to no one is the project's
own site (`apps/docs`, the documentation site: its homepage, the documentation, the Shop, the guide to connecting an
agent at `/install`, the software's own notices), served from the stage's bucket beside the service's pages; and the
service's own pages wear that site's header, footer and logo, the project's one logo, text-to-cad's. texttocad.dev,
where the site was before, leads here (**The project's earlier addresses**, below).

The service's own pages (`apps/hosted/site`), written into the site by its build, are each a whole page of one frame
(`site/pages/page.ts`): the site's header, whose logo is the project's C mark and its name
(`/brand/logo-c.svg`, a file of the site's own), top left and leading home, then Shop, Docs, GitHub and, for a
visitor, Sign in and Get started (`/#connect`, the homepage's agents), for a member the dashboard; the site's
one-line footer, which links the Terms, the Privacy Policy, the acceptable use, the software's privacy notice, GitHub
and Discord; the site's icons in its head. Its style is one stylesheet in its head, in the colours of the project's one
palette (`packages/ui/src/styles/palette.css`, the viewer's and the documentation site's), light or dark as the system
is: `render.mjs --palette` writes the palette out as `site/pages/palette.ts`, which the frame imports, and
`render.test.mjs` fails where that copy is behind it. No page of the frame runs a script, and each says so itself
(a content security policy in its head that allows none, and no style but that stylesheet, which the build names
there by its SHA-256).

The pages the function writes itself wear the same frame: sign-in's pages, the device flow's, an app's consent, the
account page and the page of nothing (`cad_fun/auth/pages.py` and `cad_fun/page.py`, through `auth/basics.py`'s
`page`). The function answers them, so they are not files of the site; the build writes the frame out for them
instead (`site/pages/frame.ts`, which `render.mjs --frame` makes `cad_fun/auth/frame.py` from, and `render.test.mjs`
holds to it): the frame's stylesheet and what these pages add to it, the header for each reader (a visitor, a member,
or the site's links alone on a page of signing in), the footer, the icons, and GitHub's and Google's marks for the
buttons that sign in with them. A page of one thing to do is a card in the middle of the page, which a phone shows
with no edge, as wide as its screen; the account page is a page of settings, a panel each for the connected apps, the
personal tokens and, set apart, the account's deletion. Each is answered with a policy of its own, stricter than a
file's can be: `default-src 'none'`, the stylesheet by its SHA-256 as the only style (generated with it, so the page
needs no second request and no `'unsafe-inline'`), pictures of the service's own address, never framed, its forms
posting to the service alone (but the consent page's, whose answer leads to the app). No page of them carries a style
of its own or runs a script, and each works with none. The report form, a file of the site that the function fills in
and answers with, is answered with the same policy, its stylesheet's hash taken from the page (`cad_fun/reports.py`).

A proxy in front of a stage may rewrite the email addresses in the HTML it passes and add a script that shows them,
which these policies refuse (the address would read as a placeholder). Every page of the frame, a file's or the
function's, therefore writes its text between `<!--email_off-->` and `<!--/email_off-->`, the marks such a proxy
leaves alone: the policy is not loosened for it.

*Connecting an agent* is one guide, made by
`apps/docs/src/cad-fun/connect-guide.ts` from `docs/install.md`'s routes and the service's origin (its MCP server at
`<origin>/mcp`, and the command that signs a computer in to it: `cad login` where the origin is `https://cad.fun`,
cad's own remote, else `cad login <origin>`), in the shape `@cad/core/connect` gives it: every app, whether it is a
chat app, which adds the MCP server, or a coding agent, which takes the plugin and signs the computer in; the app's
one action; its steps; and the first thing to ask it. The site's homepage, its `/install` and the viewer's empty home
show that one guide, so they cannot say different things: the first two are the documentation site's pages, built
for the stage's origin, and the third reads it as JSON (`site/connect.json`, which `site/render.mjs` makes).

*The Terms of Use and the Privacy Policy* (`/terms`, `/privacy`, its Cookie Notice a section of it), which the sign-in
page and the providers' consent screens link to, are `site/legal/`'s text (`terms.ts`, `privacy.ts`), written in a
small part of Markdown and filled in from one object of facts (`facts.ts`: the operator, the contact address, and each
fact not settled yet, `null`, which the documents then leave out), rendered when the site is built
(`site/pages/legal.ts`). Each says first what it covers: the service and this website. The software a person installs has documents of its own, the site's `/terms-of-service` and `/privacy-policy`, which every release and plugin manifest links and each of these names. *The acceptable use rules*
(`/acceptable-use`, `site/pages/rules.ts`) say what may not be shared, how to report and contest a removal, what a
copyright notice must hold, and that apparent CSAM is reported to NCMEC; the address for all of it is
`contact@cad.fun` (`ABUSE_ADDRESS`), and the report form (`/report`, **Moderation**, above), which every page's
footer links to. What an operator does is [apps/hosted/ABUSE.md](../../apps/hosted/ABUSE.md).

**The static site** (`apps/hosted/site.mjs`, which `hosted_aws.py site` runs and puts in the bucket's `site/`,
CloudFront's default origin): the project's site, which is the documentation site's static export built for the
stage's origin (`npm run build:docs` with `NEXT_PUBLIC_SITE_URL`; the build refuses an export made for another),
each page at its address with no `.html` (`/docs/install` is the object `site/docs/install`, put as HTML), its
homepage as `landing.html`, its files as they are (`_next/static/`, the pages as Markdown, `llms.txt`, `robots.txt`,
`sitemap.xml`, the install command's `install.sh`, `install.ps1` and `install.py`, the pictures, the logo's files
under `brand/` and the icons), its page for nothing (`404.html`) and its redirects (`redirects.json`); the service's
own pages, each a whole page of the service's frame (above): `/terms`, `/privacy`,
`/acceptable-use`, the report form's page (`report`, which the function fills in and answers at `/report`) and what a
report sent is answered with (`/report-sent`); the guide as JSON
(`/site/connect.json`, which the viewer's empty home shows). What they say of connecting an agent names the stage's own origin: its MCP server at
`<origin>/mcp`. Beside them the viewer's page (`index.html` and `assets/`: apps/web's build, the computer's own) and the CAD app's page the MCP server reads (`mcp/`). Two sources never write one path: the build fails, naming it. Each file is put
with its type and how long it is kept: a file named by its content a year, `immutable`; the pictures a day; the
install command's files five minutes; a page,
and anything else that keeps its name across deploys, `no-cache` (CloudFront's CachingOptimized keeps each as its
`Cache-Control` says, and asks the bucket again for a `no-cache` one). A put deletes nothing: a page loaded before
it still finds its files. `site.mjs --only docs` writes the project's site alone, which is what `Deploy Docs` puts:
the service's pages and the viewer's stay as the service's deploy left them.

At `/` a CloudFront function (`SiteRequest`) sends a browser with a session's cookie to
`/home` and shows any other the homepage, before the cache, so the cached homepage is everyone's. It reads the
cookie's presence alone; a session that is dead is the function's to find, which answers `/home` with a redirect back
to `/` and the cookie cleared, so the next `/` is the homepage and nothing loops.

*A path the bucket has no file for* is answered by the function, never by an error of S3's: the default behaviour's
origin is a group, the bucket first and, where it answers 403 or 404, the HTTP API under `/site-missing`
(`cad_fun/function.py`'s `site_missing`). There a path of the site's `redirects.json` is its redirect (a page that
moved, 308; the Shop's `/go/<product>`, 307), a path that ends in a slash or `.html` is sent to the one without, and
anything else is the site's `404.html`, with 404. An origin group fails over for reads alone, and a distribution-wide
error page would replace the API's own 403s and 404s, which is why it is done this way.

*The project's earlier addresses.* `FormerDomains` (texttocad.dev and www.texttocad.dev) are other names of the same
distribution, on the one certificate. A read of any path there is sent to the same path and query at the stage's
domain (308, by each behaviour's viewer-request function, as CloudFront's own address is), so every link a release,
a plugin manifest or another site holds still arrives; anything but a read is refused. The install command's three
files alone are answered there in place (`SiteRequest`): the one-line installer is piped to a shell from that
address by every copy of the command there is. What the tree names accordingly: the site's own origin (canonical
links, sitemap, `llms.txt`, the Markdown pages, the connect guide) is cad.fun's; what installed software and the
manifests carry (the install commands, the privacy notice's and the terms' links, a notice's link) keeps
texttocad.dev, and is never rewritten; api.texttocad.dev is another stack (`apps/api`).

*Security headers*, set where the answer is made, so each carries the policy of what it is: the site's pages and their
files, a CloudFront response-headers policy (`SitePagesHeaders`: never framed, `Referrer-Policy: same-origin`,
`nosniff`, HSTS, a content security policy of the site's own files, which is the widest any page of it needs, and,
on every stage but production, `X-Robots-Tag: noindex`: production's site is for search engines to read), since an
object in S3 carries no such header of its own. Each page then narrows that policy itself, in a `<meta>` the site's
build writes: a page of the project's site allows its inline scripts by their SHA-256 and no other (the header says
`'unsafe-inline'` only so that the page's own hashes decide: a browser holds a page to both policies), and a page of
the service's allows no script at all, and its one stylesheet by its SHA-256. The viewer's files under
`/assets/*`, another (`ViewerAssetsHeaders`), since a worker's policy is its script's answer's and
the viewer's workers need what its page does (WebAssembly, the bucket's links); and the viewer's page itself, the
function's (**The viewer's page**), since its policy names its inline scripts by their hashes and the bucket's
address, which only what reads the page knows.

## The viewer's page

**The viewer's page** (`cad_fun/page.py`, `app.py`) is the computer's own (`apps/web`), one page for the home and
every document, speaking the local wire to this origin with the session's cookie: no other client, no other wire.
The function reads the static site's `index.html` and answers it at `/home` and `/p/<id>` (above), `<base href="/">`
first in its head, under its own headers: `Content-Security-Policy` its own files, `'wasm-unsafe-eval'` (its mesh
decoders), each inline script by its SHA-256 (never `'unsafe-inline'`), its event socket (`wss://<host>`) and the
bucket's address, where a file's `307` sends it; `X-Frame-Options: DENY`; `Referrer-Policy: same-origin` (no
referrer to another site; a `no-referrer` page's changes would carry `Origin: null`, which the session refuses);
`nosniff`; `Cache-Control: private, no-cache` and `Vary: Cookie`. What it does on this service, told by `GET
/api/server`'s `account` ([apps/web](../../apps/web/README.md#on-a-hosted-service)): the home at `/home`, a read the
service answers 401 sending the browser to sign in and back, the account and Sign out in the panel's foot, a home row's
Share and copy link, Copy share link, Stop sharing and Delete (a document taken down: Taken down on its line, and
why, in place of sharing it), Report in a document's ⋯ menu (the form, its link filled in, in a new tab), the guide
when the home is empty, a document named in a
prompt by its link, and a visitor's page not live. A model and a drawing are drawn as on a computer, from the
pieces the service makes (**What a page draws**, next), and a document's picks and exports are the service's
answers too. It builds no parameter's preview (`POST .../preview` is refused).

## What a page draws

**What a page draws** (`cad_fun/pieces.py`; the CAD functions' side is `cad_fun/work/pieces.py`): `GET /api/derived`
and `GET /api/documents/<id>/export`, answered as a computer's viewer answers them
([wire-format.md](wire-format.md), **What a page draws**; [exports.md](exports.md), **Viewer exports**), from pieces
the `read` function makes and the bucket keeps. The page is the computer's and asks as it asks a computer: it does
not know which it is talking to.

*The same code as a computer's.* An answer's bytes are `cad._viewer.derived.answered`'s, and whether a piece the
store lacks is being made, is none or cannot be made is `cad._viewer.making.Asked`'s: the two are given this
service's store and its maker where a computer's viewer gives them its disk cache and its reader. The pieces
themselves are made in a CAD function by the viewer's own code: `work/pieces.py` is a program run in a read's
scratch folder on the document's own file (`read.KINDS`'s row `pieces`), which asks `making.Maker` through
`making.once` (a process that reads the file once, `python -m cad._engine.reading --once`), reads each piece back
through `derived.Store` by the name a page asks a computer for it by, and writes an export with
`cad._viewer.exporting.export`. What differs from a computer is where the pieces are kept, who makes them, and the
version in a piece's name: the SHA-256 of the file's bytes (a document's `version` here), where a computer says its
file's time and size.

*Where they are kept*: under the account, beside its bytes and never among them, in
`accounts/<account>/derived/<the file's SHA-256>/<maker>/<stem>/`: `draw.pack` and `draw.json` (what a page draws:
a model's structure and each part's mesh, or a DXF's drawing; every piece end to end in the pack, each after its
length, and the index saying where each is), `elements.pack` and `elements.json` (every part's whole element table,
what a pick in the part asks), `export-<format>` (the file written as another), and, under a maker of its own
(`picture-1`), `picture` (the document's picture for its row of the home). They are named by the bytes they
were made of, so a new version of a document never reads a piece of the last one and two documents of the same
bytes read the same pieces; by `maker`, a digest of what decides a piece's bytes (the mesh's, the structure's and
the facts' numbers of `cad._engine.mesh_format`; for a DXF's drawing, the release: its type's `made_by`), so a
build of the service that makes other bytes reads none an earlier one made (and still reads the pictures one drew,
whose maker is numbered apart); and by the name the file is read under (its stem, which a STEP's
unnamed roots are named by). An index is written last and never changed: a read finds every piece of a version or
none.

*When they are made.* Every commit of a model or a drawing (an `.xbf`, a STEP, a DXF: the types that say pieces are made of them for a page, `artifacts`) starts the
making of what its page draws and of its parts' element tables, and every commit of a document the viewer pictures
that of its picture (below): three tasks of the `read` function at once for a model, two for a drawing, one for a
mesh, so the first page that opens it finds them or waits for no more than is left of them; a miss by the document's
owner starts them where nothing did (a document committed before the service drew any, pieces a sweep took, a build of
the service that makes other bytes). *A visitor* of a shared document starts what the commit would have, once: each of
them where nothing ever tried it, which is where the tasks table has no row of it (`pieces._View._visited`). That is
the document shared and never opened by its owner, after a release that makes other bytes: its owner is often an agent
that pushed, shared the link and will not open it. The making runs on the owner's seconds, as the commit's does. Where
a row is there, whatever it says (being made, failed, lost, canceled), a visitor starts nothing: so a visitor costs an
owner at most the three makings a commit of that version would have run, once for as long as their rows are kept (a
day). Where nothing is being made after that (a making that ended without its pieces, which its owner's page starts
again; the owner's seconds of the hour spent; six makings running; the account's budget of what is made full) the read
is refused (501, which the page shows as a model not drawn here yet), and none of the last three leaves a row, so the
next visitor's read tries. Who may read the document is asked first: a document not shared, or taken down, is no
document to a visitor, and nothing of it is looked at. An export is made when its owner first asks for it, waited for
20 seconds (then 503 with `Retry-After`, and the page asks again) and kept; a visitor reads one that is kept and
starts none (403). Its link names the download after the document's file, and a file's name is its account's to
choose, so the header the link asks S3 for is written as a computer's viewer writes its own (`exporting.disposition`,
RFC 6266's two forms: `filename="..."` in ASCII with a quote, a backslash and anything else replaced, and
`filename*=UTF-8''...` percent-encoded), and a name says no more there than a name. One making a version: a row of the
tasks table (`pieces:<what>:...`, its task) is written only where there is none, so however many pages ask at once,
one task runs; and the making of a version a newer commit replaced is canceled (`drawn:<document>` says which tasks
the document's last commit started). A making that failed is answered as a computer's viewer answers a document its
reader cannot read (422, its words) for as long as its task is kept; one the service lost is started again after a
minute. A file of more than 256 MiB is not read at all (422, saying so): it is what the `read` function reads within
its memory and its time.

*A document's picture and its count of parts*, for its row of the home, as a computer's home has them
(`cad/_viewer/pictures.py`). The picture is the one the viewer's own code draws of the file for a computer's home
(the engine's still of the whole model from the default direction, 480 by 320), of every kind the viewer draws one
of (here an `.xbf`, a STEP, an STL, a 3MF, a GLB, a DXF), made by the `read` function as one more making under the
rules of the others: one a version, the account's seconds and its makings at once, its budget of what is made, the
sweep with the bytes it is of. A computer pictures a document when a page first shows it, because its home lists
what was opened. This home lists every document the account pushed, most of them by an agent and never opened, so
the picture is started at the commit with the rest; and where the commit started none (the account's makings at
once taken, its hour's seconds spent, a document committed before the service drew pictures), by the page that
shows the document: its owner's `opened`, or a read of its structure or its drawing, a visitor's only where nothing
ever tried, as above. It costs what drawing the file costs, so the commit's three makings cost half as much again as its two: measured on staging, a picture's work was 0.7 to 1.4 seconds of the function (a cold instance's half second of start beside it), what a page draws 0.6 to 1.1, for a 25 KB `.xbf` of three parts and a 600 KB STEP of sixteen, and a card showed its picture 1.7 to 4 seconds after the commit (11 on the first after a deploy). A picture that cannot be drawn is a card without one, and no error of the
document's. The count is of part occurrences, read from the structure a page draws the document from once that is
kept (a model's alone, and none of a structure of more than 32 MiB), by the code a computer's home counts with.
Both are said by the document's record (`pictured`: the bytes it is of, its maker, when it was noted; `parts`: the
bytes, the count), so the home reads no object for a row: each is written when what it says is kept, or found kept
at a commit or by a page that shows the document (another document of the same bytes), and only while the
document's own file is still those bytes. A row says them of the bytes the document is now and of no others: its
`picture` is a token that changes with the picture (when it was noted, in milliseconds), which the page puts in the
picture's address, and a new version's row says neither until its own are kept. Writing them is a change of the
document in the account's feed that moves the places listing it, so a home's page hears (`home`, with the place's
new revision) and reads its rows again: a card fills in without a reload. `GET /api/documents/<id>/thumbnail`
answers the picture as a computer's viewer does (`image/png`, `no-store`, the headers a file's raw bytes carry; 404
where the record says none of this version) to whoever may read the document, and starts nothing. A page sends no
picture here: the kinds a page pictures itself (a board, a schematic) are none the service keeps.

*How much is kept.* Of one version, a pack (what a page draws; the element tables) is at most 64 MiB or eight times
its file's bytes, the larger (`pieces.PACK_LEAST`, `PACK_TIMES`), an export at most 300 MiB, and a picture 1 MiB
(`PICTURE_BYTES`; one is a few kilobytes to a few tens) and a PNG of a card's size, or it is not kept: what a function
left past that is not kept, and the making failed (`too_large`). The numbers are from what was measured: what a page
draws is about the file's own size for a STEP (29 MB of a 46 MB assembly; 18 KB of a 53 KB bracket) and three times it
for an `.xbf` (29 MB of 9 MB), and the element tables under half of that again (0.8 MB beside 1.9 MB of meshes), so
eight times leaves a file whose mesh is unusually heavy its room, and the 64 MiB a small file its; a file at the 256
MiB the service reads is held to 2 GiB a pack. Of an account, every byte kept under `derived/` is counted on its item
(`made`: each pack, index, export and picture as it is kept, less what it replaced) and held to a budget the size of
its documents' (`AccountBytes`): with the account at or past it no making is started (413, `code` `too_large`, with
what it holds and its budget; a commit stands and starts none; a visitor's read is the 501 above), and what a making
left that would take it past is not kept (the making failed, `too_large`, the same words, read by its page as any
failure is). What is kept is read as ever. The count is approximate and the sweep puts it right: a sweep takes off
what it deletes, and a pass of it that reached every key of the account while nothing was kept or committed sets the
count to what it listed (`sweeper.py`), which mends what adding and taking off can get wrong (a delete done and never
answered, an index written over one that was lost). Makings that end together are each checked before any is added, so
an account goes past its budget by what its six makings at once leave, at most.

*They are tasks* (**Tasks**, next) of the service's own kind, `pieces`, which no caller starts: settled as every task
is, their files checked and then copied from the task's prefix to the account's folder above (each copy made only of
the object the service read the size of: its ETag, `CopySourceIfMatch`). They take no place among the six tasks an
account's callers run at once; an account has six of them at once, what two commits start (one past that is not
started: the page that reads it asks again, and a commit's is started by its owner's page), and they run on the
account's seconds of the `read` function in the hour, as any read does (**Limits**).

*An answer's size.* A function answers at most about 6 MB, so one answer here carries 4 MiB at most (a computer's
carries 32 MiB): the rest of a read is `later`, which the page asks for next, as it does of any server. A read's
first piece is carried whatever its size (the wire's rule), so one larger than that is answered by a `307` to a link
that reads the same answer from the bucket (the piece's frame copied out of its pack, then `later` for each name
after it; kept a day under `tmp/answers/`); the CAD app's page, which reaches no link, is answered the bytes
(`cad_http`). Pieces near each other in a pack are read from the bucket as one range (8 MiB at
most, 8 ranges at once), and an instance keeps the indexes it read.

*What removes them* (`sweeper.py`): the sweep of an account takes the pieces of bytes no document of it names any
more (a version a commit left behind, a deleted document's) when it takes those bytes, a grace after the commit or
the delete, and those an earlier build of the service made; an account's deletion takes everything under
`accounts/<account>/`, and its rows in the tasks table.

*Times*, measured on staging in us-east-2 through CloudFront, with a real browser (headless Chromium on a computer
in us-east, drawing in software): from the page's navigation to the model's first frame. *Cold* is a file just
pushed by an account no instance serves, its page opened at once (the page waits for what is left of the making its
commit started); *warm* the same bytes pushed under another name once an instance is the account's; *kept* the page
opened again, its pieces in the bucket. Beside them the same files on a computer's viewer on that machine, the same
page (`cad viewer`): *cold* the viewer just started and nothing kept, *warm* the same bytes under another name with
the viewer running, *kept* the page opened again.

| File | hosted: cold | warm | kept | a computer: cold | warm | kept |
| --- | --- | --- | --- | --- | --- | --- |
| a bracket as STEP (53 KB, 1 part) | 3.2 s | 2.7 s | 0.7-0.8 s | 1.2 s | 1.0 s | 0.6 s |
| the same as `.xbf` (10 KB) | 2.8 s | 2.2 s | 0.7-1.0 s | 1.0 s | 0.8 s | 0.6 s |
| an assembly of 600 parts as STEP (46 MB; 29 MB of pieces) | 23.0 s | 21.4 s | 2.9-4.2 s | 12.5 s | 14.5 s | 1.3-2.2 s |
| the same as `.xbf` (9 MB) | 11.1 s | 9.9 s | 3.0-4.0 s | 3.4 s | 2.3 s | 0.9 s |

(That machine is shared and was busy, so the computer's columns are rough: its warm STEP was slower than its cold
one.) A small model's page makes two reads of `/api/derived` (three where the first found nothing made yet), the
assembly's 11 where its pieces are kept and 14 to 20 while they are being made (a computer's answers carry 32 MiB, so
6 there). Not yet kept, the hosted service is two to three times a computer
for a small model, about twice for the assembly as STEP and three to four times as `.xbf`; kept, a small model is
within a few tenths of a second of a computer, and the assembly two to four times it, where the 29 MB of pieces come
4 MiB a read. Kept, the hosted page's time is the page itself and its reads through CloudFront and the function; not
kept, it is the making: a function's start where the account has none, the file fetched, read and meshed, and the
pieces written and copied.

*Costs.* A making is the `read` function's seconds at 4 GB ($0.0000667 a second), twice a version (what the page
draws, and the element tables): a small model's two are about 2 s each, **$0.0003** a version with what is around
them; the assembly's about 25 s each, **$0.003**; two that ran their whole 300 seconds, $0.04, which is the most a
version can cost. A read of kept pieces is the API function's fraction of a second and the bucket's reads ($0.0004 a
thousand). The pieces are stored beside the file at S3's price, about as large again as a STEP and three times an
`.xbf` here (29 MB for the assembly: $0.0007 a month), and go with the version.

## Tasks

**Tasks** (`cad_fun/tasks.py`) are the one way the service offers work that outlasts a request: a build of a model
from its code, and the command's verbs on a document. There is one mechanism, with two callers that start, read and
cancel the same tasks: the routes below, and the MCP server's CAD tools (**The MCP server**, above), so a task a
tool started is read at `GET /api/tasks/<id>` and the other way. The API never waits on such work; it writes the
task, asks the function that runs it (an asynchronous invocation, the account its tenant) and answers. The function
runs the account's code and is trusted with nothing: it is handed the task's files as links, leaves what it made
under the task's own prefix of the bucket, and the service settles the task from that (Settling, below). A stack
without the CAD functions offers none of this: the routes answer 501, and the tools are not listed.

| Route | What it does |
| --- | --- |
| `POST /api/tasks` | starts one: `{"kind": "build", "name", "code"?, "model"?, "out"?}` or `{"kind": "inspect" \| "snapshot" \| "export" \| "dfm", "source", ...the verb's arguments, "dst"?}`; `202 {"id", "state"}` |
| `GET /api/tasks/<id>` | `{"id", "kind", "state", "created", "started", "ended", "timings", "result" \| "error"}`: `state` is `queued`, `running`, `done`, `failed` or `canceled`, its `result` or `error` there once it has ended |
| `DELETE /api/tasks/<id>` | cancels it: one that waits is canceled at once, one that runs is asked to stop, which its function hears within a second and answers by killing what it started; `202 {"id", "state"}`, `409` for one that has ended |

`POST` and `GET` take `?wait=<seconds>`, 20 at most (the API function's own time is 29), and hold the answer until the
task ends or the wait runs out: a `POST` whose task ended in time answers `200` with the task as `GET` reads it, so a
short task is one round trip. A wait holds an API instance, so the waits begun are counted (6 in 20 seconds an account,
15 from everyone: **Limits**), and one past either is answered at once, as `wait=0` is. A verb that reads needs
`cad:read`; a build, and an export that names a destination in the account, `cad:build`; a task is canceled by the scope
that started it. A task is its account's: another's is a 404, as one that is not there. A task is kept a day.

*A build's input* is one module: `name`, its file's name in the account (`robots/arm.py`); `code`, its text (a
million characters at most), kept among the account's bytes before the task is written, so the task holds its digest
and the built document its source; and `model`, the function to build (`cad build FILE.py::MODEL`'s `MODEL`), which
may be left out where the module declares one. A build that sends no `code` builds the text the name was last
built from (the tasks table's `script:` item names those bytes), and is refused (400) where the account has none.
*Which document a build commits* is the request's to say, never the code's: the module's own (the file beside it
whose stem is the module's, or its `model`'s: `robots/arm.py` commits `robots/arm.xbf`), or the one name the request
gives as `out` (`"out": "robots/gripper.xbf"`); a build whose code declares another document is failed, saying which
`out` would commit it, and nothing of it is kept. So code sent to build one document cannot write the next version
of another the account holds.
*A verb's input* is its tool's as the command's own catalogue offers it hosted (`cad._mcp.catalog`, read by
`cad_fun/verbs.py`: the arguments are the command's parsers', never a second list): `source` names a document the
asker reads, as every caller of the service names one (`documents.named`): the account's own by its id, its link
(`<origin>/p/<id>`, or cad.fun's) or its name in the account (`robots/arm.xbf`), or another account's share by its
link or id; the rest are the command's options by their names (`query`, `camera`, `format`, ...), checked before the
task starts (400, in the catalogue's words). `dst`, on an export, is a name in the account of the format's kind: the
exported file is then committed there as a document.

*A result.* A build's is `{"document": {"id", "kind", "name", "location", "version", "new", "link"}, "report",
"warm", "left_out", "stdout", "stderr"}`: `document` is what it committed (`name` its own file's, `location` the account's
name of it, `new` whether the account named no document so before, `link` its page), and `report` is what `cad build
--json` prints for the model, its files by their names in the account.
`stdout` is what the module printed, as `cad build` shows it on a computer on a build that succeeds (the run's output less the command's own JSON lines, which are `report`); it and `stderr` are each the last 20,000 characters of their stream, and begin with `...` where they were cut.
A verb's is `{"json", "files", "document"?,
"stderr"}`: `json` is the command's own answer, and each file it wrote (a snapshot's PNG, an export) is `{"name",
"bytes", "url"}`, `url` a link that reads it from the bucket's temporary prefix for five minutes (signed at each
read of the task, for a day, for the task's own prefix and the file's checked name: a result stores names and
sizes, never a key or a link); an export with a `dst` answers its `document` instead. A failure's `error` is `{"reason", "message", ...}`: `message` is Python's own last line or the
command's own refusal, `reason` the command's (`failed`, `usage`, `invalid_argument`, `wrong_type`, `not_found`) or
the service's (`missing_package`, `timeout`, `too_large`, `taken_down`, `canceled`, `not_started`, `lost`,
`internal_error`; a `timeout` of a task given less than its function's time says the seconds it had: **Limits**), and a build's carries the build's own words in full (`error`, the model's frames) and the end of what it wrote (`stdout`,
`stderr`). `timings` splits the task's time: `queued` (from the API's write to its function taking it: the
invocation's wait, and an instance's start where none was warm), `cold` and `init` (whether an instance was started
for it, and how long its process took to be ready), `prepare`, `run` and `keep` (placing the files, the command,
writing what it made), `work` (the function's whole) and `settle` (the service's part: checking and committing).

*The record* is the stack's tasks table (`account`, `sk`; each item deleted at its `expires`): `task:<id>`, the
task (its request, state, times, the seconds it was given, result or error as JSON; a result over 200 KB is an
object of the temporary prefix instead, at `tmp/tasks/<account>/<task>.kept-result.json`, beside the task's prefix
and not under it, where the task's form cannot write); `run:<id>`, one for each task of the account that has not
ended, with when it was started and the seconds it was given; `spent:<function>:<hour>`, the seconds the account's
tasks of a CAD function ran in an hour of the clock (**Limits**), kept an hour past it; `lock:<name>`, the build of
a module going now; `script:<the name's SHA-256>`, the bytes a module's name was last built from, kept with no end;
and the rows of what a page draws (`pieces:...`, `drawn:<document>`: **What a page draws**). A state moves by a
conditional write, to its end by whoever ends it first.

*An account being deleted* starts no task and reads none (who is asking takes no credential of it, at `/api/tasks` as
at `/mcp`), and a task of it that settles meanwhile commits nothing (the commit refuses the account, and the task
fails saying so). Its deletion takes its tasks first of all (the sweeper's `_tasks`, **Deletion and the sweep**,
above): each task that has not ended is marked to stop, which the function running it hears within a second and one
not yet begun reads before it begins; every item of the account's in the tasks table is deleted; and what its tasks
left under `tmp/tasks/<account>/` is deleted, all but those marks, which go with the account's last trace. An
invocation that ends afterwards finds no task to settle. An instance that served the account stays the account's until
Lambda retires it, and nothing invokes it again. Measured on a trial stage: the `DELETE` answered in 0.14 s, the
account's token was refused from then, its build, 10 s into a run of ten minutes, was stopped within 2 s, and its
items and files were gone within 2.5 s; the stopped task's mark and its function's last word stayed under its prefix
until the sweeper's first scheduled call after the account's last trace was due.

*The sweep* is told of the bytes a task writes among the account's: a build's code as it is kept, and the built
file copied at settling (`Store.dirty`), each named by a document only once the task's commit is written. The commit
is the one every commit is (it waits on a sweep's lease and asks which bytes are held after it), so a built file a
sweep took in between is copied again from the task's prefix and committed. A build's code is safe while it is
younger than the sweep's grace (a day; a build has 20 minutes at most); bytes of the same text held from before,
named by nothing and older than the grace, can be taken while the build runs, and the task then fails saying the
account no longer holds them, to be sent again. A trial whose grace is shorter than a build can lose a long build's
code the same way.

*What a function is given.* A CAD function holds no credential of the service's (Isolation, below), so each
invocation carries what its task needs, as links the API signs for that task alone and that die with it
(`Tasks._grant`, read by `work/carry.py`): a read of each file to place (a build's module; a read's document, 64
files and 1 GiB at most, as it was when the task was started), one form (S3's POST) that writes under
`tmp/tasks/<account>/<task>/` and nowhere else, 500 MiB an object at most, each with the SHA-256 S3 checks as it
takes it, the seconds the task has (`seconds`: its function's time, or what the account has left of the hour), and
the reads of the task's two marks: `started`, which the function that takes the task writes (an
invocation delivered twice finds it and stops), and `cancel`, which the API writes where the task is asked to stop.
The function writes what its run made (`out/<name>`), then its answer (`result.json`: its state, its result or
error, its timings). The form is good until the task's deadline and S3 has no way to take one back, so the account's
code can write under the task's prefix for as long, after its answer too: the service therefore keeps nothing it
trusts there, and signs no link from anything read there but a file's own name.

*Settling* (`Tasks.settle`) is the service's: a task is brought up to what its prefix holds whenever it is read
(a `GET`, each turn of a `wait`), and when its invocation ends: Lambda sends every invocation's end to the `finish`
function (`cad_fun.tasks.finished`, the API's package and role), so a task nobody waits for is settled too, and one
whose function died is failed at once (`lost`; `not_started` where no instance took it in five minutes) and not at
its deadline. What a function left is the account's own word and is checked as such: the answer's shape and size,
each file's name, and its size as S3 holds it, never as the answer claims it. A file that is kept (a build's
document, an export's with a `dst`) is first copied to a key the service alone writes
(`tmp/tasks/<account>/<task>.kept/...`), the copy made only of the object whose size was read (its ETag,
`CopySourceIfMatch`: one written again meanwhile fails the task), and named among the account's bytes by the
SHA-256 S3 computes of that copy (`ChecksumAlgorithm`), then copied from it: the bytes under a name are the bytes
of that name, whatever the form writes in between, and no digest the function or its upload claimed is believed. A
build's document (its file, kept so, with the module's code the API kept as its source; refused where it is not the
document the request names, above) and an export's with a `dst` are committed here, through the one path every commit takes
(`documents.commit`, which `POST /api/documents` and `cad_push` call): the next version of the account's document of
that name, found by the name's claim item, or a new one, and one change in the account's feed, which the publisher
says to every connection that watches the document or the home. A page that has a model open therefore hears its
build's version on the event socket as it hears any other commit, about a third of a second after the commit. One
settles a task at a time (a conditional claim), an ended task is never settled again, and
the `finish` function believes a record only by the task's own word, a random key the API made for that invocation
and keeps as its digest. A task settled from an answer read before Lambda has said its invocation ended is also
asked to stop (its `cancel` mark): an answer the account's code wrote itself ends the task, and with that mark the
instance's run too, so a task that says it is done holds no instance on. A task whose function never answers and whose end never arrives is read as `failed` once
its deadline has passed (the function's timeout and five minutes to start).

**Limits.** One build at a time for a document: a second build of a module while one waits or runs is refused (409,
naming the first). An account runs at most six tasks at once, two of them builds (429, `Retry-After`, the tasks it
runs listed): the count is read before the task is written, so two requests at the same instant can pass it by one.
Across accounts, each function's reserved concurrency is the ceiling (the stack's `BuildConcurrency`, 10, and
`ReadConcurrency`, 20): an invocation past it waits in Lambda's queue for at most five minutes, then is dropped and
its task reads `not_started`. A build has 900 seconds and 10,240 MB, a read 300 seconds and 4,096 MB, each 2 GB of
scratch; a build commits a document of 300 MiB at most; a read answers 32 files and 500 MB at most.

*An hour's seconds.* **No budget by default**: `tasks.HOUR_SECONDS` gives neither function one (`None`), so every
task is given its function's whole time and none is refused for the hour; what an account's tasks ran is counted
all the same (`spent:<function>:<hour>`). The code path stays, and what follows is of a deployment whose
`HOUR_SECONDS` gives a function seconds (constants, changed by a deploy; 1,200 of the `build` function and 1,800 of
the `read` function are the numbers measured for below). The instances are everyone's, so what one account's tasks
hold of them then has an end: so many seconds of each function in an hour of the clock. A task that ends is counted for the seconds from its start to the service's
reading of its end, by the service's own clock and no more than it was given (the function's own timings are the
account's word, and count nothing; a task no function took counts nothing); a task started is given its function's
time, or what the account has left of the hour where that is less, and its function kills what runs past it
(`timeout`, said with the seconds it had); and one started with less than 10 seconds left (what the hour's ended
tasks ran, and what those still going have run so far) is refused `429` with `Retry-After`, the seconds to the
hour's end, and `seconds`, what it has run. The makings of what a page draws (**What a page draws**) run on the
account's `read` seconds: with none left a commit stands and starts none, a read of pieces not yet made is
refused the same `429`, and what is kept is read as ever (a read of kept pieces runs no function).
Tasks started together are each given what was left when they started, so an hour's worst is its seconds and the
time of the others an account runs at once (two builds: 1,200 and 900). The numbers are from what was measured: a
build takes seconds (7 of the function's time for a bracket), a read 2 to 10, a large assembly's two makings 25
each; so 1,200 seconds are some 170 builds, or one that runs its whole 900 and another of 300, and 1,800 some 300
reads or 36 versions of a large assembly drawn. Before, an account's two builds at once could hold two of the ten
`build` instances all hour and five accounts all of them; now it takes 30 accounts to hold every `build` instance
for an hour (17 at the worst above), and 40 every `read` instance. An hour at its end costs the service $0.20 of
builds and $0.12 of reads an account.

## The CAD functions

**The CAD functions** (`cad_fun/work`, the stack's `build` and `read`) are two Lambda functions of one container
image, each invoked with its task and what the task is given, and answering under the task's prefix alone.
`function.py` is their entries: it marks the task started, runs it and writes its answer, with the timings above.
`carry.py` is the task's links, called over HTTPS with the standard library (the image holds no AWS SDK). `runs.py`
is a run: one command started in a scratch folder (`/tmp/cad/work`, emptied before each run) with an environment
made for it, watched until it ends, is asked to stop (the task's `cancel` mark, read every second) or runs out of
time, and every process it started found again and killed.

* *A build* (`build.py`) places the module at its name and runs the command's own program on it (`python -P -m
  cad._internal.program --build --json FILE [MODEL]`, what `cad build` runs): the script imported as a module, never
  run as a program (a module that calls nothing under `__main__` still builds), its model called in the script's
  worker. The process that asks loads no kernel where the script says `import build123d as bd` (the kernel is
  loaded at a name's first use, which is in the worker); a script that says `from build123d import Box` loads it in
  that process too, by the package's design, which costs a warm build about 1.3 s. Built, the model's `.xbf` (a model that declares none: the first document it declares) is
  written under the task's prefix, and the service commits it with the module's code in one change, as the next
  version of the account's document whose own file has that name, or as a new one, with the model's parameters;
  what else the build wrote (a file the model derives beside its `.xbf`, a child model's document) is named in
  `left_out` and not kept. A build has its one module: another file of the account's is not placed beside it yet.
* *A read* (`read.py`) fetches the document's files to their names (16 at a time), runs the verb as the command
  (`python -m cad._cli <verb> ... --json`, the document read in the command's own process) and answers the
  command's JSON; a verb writes into `.out/` of the run's folder, which no name of an account's is, and each file
  there goes to `tmp/tasks/<account>/<task>/out/` in the bucket, from where the service answers it as a link, or
  commits it to the account where the request named a `dst`. A
  kind of read is one row of `read.KINDS` (the command it runs): the four verbs, and `pieces`, the service's own,
  which makes what a page draws of the document, its parts' element tables, its picture or the document written as
  another file with the viewer's own code (`work/pieces.py`, a program beside the module, run by its path; **What
  a page draws**). A document whose name begins with `-` is given to a command as `./<name>`, a file and never an option.

A build's worker (the engine's, which outlives the command on purpose) is kept between an account's builds in an
instance, so the next build of the module starts warm; it is killed with everything else where a build fails, is
canceled or runs out of time.

*The warm-up* (`warm.py`). Lambda reads a container image as it is used, so the first invocation after an image is
deployed waits while the kernel's files are fetched, whichever account's task it is. A deploy that changes the image
therefore ends by asking each function to run once (`hosted_aws.py warm`, a synchronous invocation `{"warm": true}`),
under a tenant no account has (`warm`; an account's id is 22 characters): it builds a model the image carries with the
command's own program, the read function reads it back with `cad inspect`, and everything it started and wrote is gone
before it answers how long it took. It is given no task, no link and no account's data, and an invocation that says
`warm` under any other tenant runs nothing. Measured on a trial stage, twice: the build function's warm-up took 75 s
(70 s of it the build) and the read function's 9 to 35 s (6 to 31 s its build, 1 s its inspect), and an account's
first build after it 7 to 10 s, an instance's start and a worker's and no more, where with no warm-up it waited 75 s.

**The CAD functions' image** (`apps/hosted/Dockerfile`) is `python:3.13-slim` (Debian) for Linux x86_64 with the
kernel's OpenGL library and the stills' font, cad's wheel of the commit with its `build123d` and `trimesh` extras,
Lambda's runtime interface client (and no AWS SDK: a CAD function has no credential to call with), and the
service's package at `/var/task`; every module is compiled at
the image's build into one folder (`PYTHONPYCACHEPREFIX`, which cad's workers honour), as a function's filesystem is
read-only and a cold start should compile nothing. It is built from the repository's own scripts:
`packages/libcad`'s scripts link the native library (`libcad.so`, in the manylinux_2_28 container, as the workflows'
`libcad-native` action does), `scripts/release/wheel_contents.py build` builds cad's wheel around it
(`manylinux_2_28_x86_64`), and `scripts/deploy/hosted_aws.py image` builds the image from that wheel with docker;
`deploy --image` pushes it to the stack's repository (ECR, the last three images kept) and deploys both functions
with it, named by its digest.

**What a build may import** is what the image holds: `cad`; the `build123d` extra (build123d, the nanocct kernel,
bd_materials, threejs-materials, matplotlib, shapely, ezdxf and what they bring, numpy and scipy among them); the
`trimesh` extra (trimesh, rtree, scipy, shapely, networkx); Pillow; and the standard library. Nothing is installed
for a build: its function has no route to a package index. A module that asks for anything else is refused before it
runs, saying which (`missing_package`: `missing` names each, from its PEP 723 header's `dependencies` and from each
import that names no module of the image; `packages` lists every package the image holds with its version); an
import only met at run time fails as Python says it and is named the same way. The versions are the image's: a
header's version bounds are not checked.

**Isolation.** Each function is isolated by tenant (`TenancyConfig: PER_TENANT`), the account its tenant: an instance
serves one account for its whole life, so what an account's code leaves in an instance's memory or its `/tmp` is met
by that account's later runs alone, and an invocation whose tenant is not its task's account is refused. Inside an
instance nothing separates an account's code from the function that started it: a function has one user, and Lambda
lets a process neither change it nor close itself to its own user's other processes (the `prctl` call that would is
refused there), so the account's code can read the function's memory and environment, the role's temporary credentials
among them. The design therefore gives a CAD function nothing worth reading. Each function has a role of its own,
which names no bucket and no table: it may write to its own log group, and Lambda, acting in its name outside the
function, may make the function's network interfaces in this stack's two subnets with its one security group, delete
an interface (any of the account's in the region: Lambda checks the role as it makes a function, and refuses one whose
`DeleteNetworkInterface` names less or carries a condition; both were tried) and send each invocation's end to the
`finish` function. The credentials an account's code can read are refused even those two: every request made with them
carries the function they were given to (`lambda:SourceFunctionArn`), wherever it is made from, and the role denies
EC2 and Lambda to any request that does. **What a credential taken from an instance can still do** is write log events
to that function's own log group (which nothing reads back to an account, and which costs what CloudWatch charges to
take them); it can read nothing, of the log or of anything else. (Tried on a trial stage, with a credential a build
read from its function's environment and carried out in its own output, then used from outside AWS: it said whose it
is, as any credential may (`sts:GetCallerIdentity`: the account's number and the role's name), made a stream and wrote
an event in its function's log group, and nothing else. EC2 and Lambda answered an explicit deny, to describe, to make
or delete an interface in the stack's own subnet, to invoke `finish`, the API or itself; the other functions' log
groups, reading its own, the bucket, the tables, the parameters, the repository, IAM and CloudFormation, that no
policy allows it. Lambda's own use of the role is untouched by the denial: the functions hold their interfaces, and
each invocation's end reaches `finish`.) Everything of an account's comes and goes by the task's own links, which
reach that account's files and that task's prefix alone, and what the function answers is checked by the service as
the account's own word, which is what it may be. The `finish` function believes a record only by its task's key. An
account's code can also call the function's own runtime interface on its instance's loopback address (read the
invocation waiting there, or answer it): the instance is its account's alone, so what it reads is a task of its own,
and what it answers in the function's place is again its own word.

Both functions run in a network with no route out: two private subnets whose route table holds the gateway endpoint
for S3 and nothing else (no internet gateway, no NAT gateway, no interface endpoint), the endpoint's policy letting
through reads of the accounts' bytes and reads and writes of the tasks' prefix in this stack's bucket alone, each
of which S3 still refuses without a link the API signed. *Its names.* A network with no route out still has a
resolver (the VPC's, which asks the world's name servers for whatever name it is given), and a question is a way to
carry bytes out: `<what was read>.example.com` reaches whoever answers for `example.com`. So the network's resolver
is held by a DNS Firewall rule group (Route 53 Resolver's; `WorkNamesRules`, associated with the VPC before either
function is made in it): it answers the bucket's own regional name, `<bucket>.s3.<region>.amazonaws.com`, which the
task's links are signed for, and what that name is an alias of, and answers every other name that it does not exist
(`NXDOMAIN`), asking no one. A rule group that cannot be reached holds nothing unless the network says its
resolver then answers nothing: that it fails closed (`FirewallFailOpen` `DISABLED`), which is how a network is
made. The stack cannot say so: CloudFormation's resource for the setting (`AWS::Route53Resolver::FirewallConfig`)
takes only a value other than a network's own, and refused this one when staging was deployed with it. So every
`deploy` reads the setting from AWS once the stack has settled and stops, loudly, where it is anything else
(`names_closed`, by the stack's output `WorkNetwork`); the deploy role may read it and cannot set it. Proven on a
trial stage: a build
whose code asked the resolver for `example.com`, `pypi.org`, `amazonaws.com`, S3's regional name, another bucket's
name and a name made up to carry bytes was told each does not exist, in 6 ms (no one was asked), sent a question
straight to `8.8.8.8` and `1.1.1.1` and got no answer, resolved its own stage's bucket, and its document was
committed through the task's links as ever; the same code on a stage without the rule group was answered
`example.com`'s and `pypi.org`'s addresses, and its made-up name was carried to `example.org`'s servers. The rule
group costs its two names ($0.0005 a name a month) and $0.60 a million questions asked from the network, a few a
task; nothing by the hour. The command runs in a process of its own whose environment
is made for it (`PATH`, cad's folders under `/tmp/cad`, the run's mark; none of the function's settings), and what
fails in the function is recorded by its type alone. Every process a run starts carries the scratch's mark in its
environment and is found by it (`/proc`), since the engine's workers leave their run's process group; a run that is
stopped is killed by group and by mark, then every other process of the function's user but the function itself,
and `/tmp` is emptied, so the account's next run in that instance starts as its first did.

**Times**, measured on a stage in us-east-2 through CloudFront, a small model (a box with a hole, a 12 KB `.xbf`),
the client's whole wait and the task's own `timings`:

| | client | `queued` (of it `init`) | `run` | `work` | `settle` | billed |
| --- | --- | --- | --- | --- | --- | --- |
| a build, its module built before in this instance (its worker warm) | 0.9 s | 0.22 s | 0.16-0.18 s | 0.34 s | 0.09-0.15 s | 0.54 s |
| a build, a module new to a warm instance (its worker started, the kernel loaded) | 4 s | 0.22 s | 2.5-3.0 s | 2.7-3.3 s | 0.13 s | 2.9-3.5 s |
| a build, an account's first in a while (an instance started) | 5.7-9.4 s | 0.9-1.5 s (0.5-1.0 s) | 4.1-6.8 s | 4.3-6.9 s | 0.1 s | 4.9-8.1 s |
| a build, the first of any account after an image is deployed and warmed | 7.2-10.2 s | 1.0 s (0.4-0.5 s) | 4.1-7.0 s | 4.2-7.2 s | 0.2 s | 5.3-8 s |
| a build with no warm-up after an image is deployed (Lambda fetches the image as it is read) | 75 s | 5.1 s (4.4 s) | 69 s | 69 s | 0.15 s | 73 s |
| an inspect, the instance warm | 0.8-1.1 s | 0.2 s | 0.25 s | 0.35-0.4 s | 0 | 0.51-0.6 s |
| an inspect, an instance started | 1.6 s | 0.8 s (0.3 s) | 0.34 s | 0.46 s | 0 | 0.99 s |
| a snapshot, warm (cold: 2.8 s) | 1.3 s | 0.3 s | 0.4 s | 0.6 s | 0.04 s | 0.86 s |

`queued` is the API's signing of the task's links, Lambda's delivery of the invocation and, cold, the instance's
start; a client's wait is those and a turn of the API's own poll (it reads the task every 0.1 to 0.5 seconds). A
cancel is heard within a second (measured: 0.5 to 1.1 s from the `DELETE` to the task read as `canceled`). A task no
one reads is settled by its invocation's end (the `finish` function): an inspect's item said `done` 1.1 s after its
`POST`, a build's 4.2 s. A page that watches a document hears a build's new version 0.1 to 0.5 s after the task's
answer, the home's place with it. By the MCP tools, with an access token an app was given: `cad_build` of a module
built before 1.3 s, `cad_inspect` 1.2 to 1.8 s, `cad_snapshot` 2.2 s (its picture, 24 KB, in the answer), `cad_export`
1.2 to 1.7 s, `cad_dfm` 3.8 s; a build that sleeps 35 s is answered `{"task", "state"}` after 20.2 s and by `cad_wait`
18.2 s later. The small build used 543 MB of its function's 10,240 (948 MB after builds of several modules, each with
a worker of its own), an inspect 102 MB of 4,096, a snapshot 262 MB.

**Costs**, by AWS's published prices for us-east-2 (Lambda x86 $0.0000166667 a GB-second and arm64 $0.0000133334,
$0.20 a million requests; DynamoDB on demand $0.625 a million writes, $0.125 a million reads; S3 $0.005 a thousand
writes, $0.0004 a thousand reads). A function is billed for the memory it is given, not what it uses, so a build's
price is its seconds times 10 GB:

* one small build, warm: 0.54 s x 10 GB = $0.00009, and about $0.00005 more for everything around it (the API's
  second of waiting, the `finish` function, some 14 writes to the tables, five writes and eight reads of the
  bucket): **$0.00014**, seven thousand builds a dollar. With a new worker $0.0006; an instance started, $0.0008 to
  $0.0014; the first after a deploy with no warm-up, $0.012 (the warm-up pays about $0.015 at each deploy of an
  image instead: 75 s of the build function, 35 s of the read). A build that runs its whole 900 seconds is $0.15;
* one inspect, warm: 0.56 s x 4 GB = $0.00004, about **$0.00005** in all; an instance started, $0.00007 to
  $0.00016;
* waiting is not free: a request that holds its answer (`?wait`) holds the API function, 1 GB, for as long,
  $0.00027 for the full 20 seconds;
* nothing is paid while nothing runs but storage: the image, about 0.46 GB a copy in the repository (three kept:
  $0.14 a month), and what the bucket and the tables keep. The network's pieces (the VPC, its subnets, the gateway
  endpoint) cost nothing.

The memory a build is given is the obvious lever: a small build fits in a tenth of it, and Lambda's price follows the
size, not the use (Not built yet, below).

## Its package, its stack and its deploy

**Its package** (`scripts/deploy/hosted_aws.py package`) is the service and the modules of cad it imports, found by
importing it, compiled for Python 3.13 (a start reads no source), with cad's version beside them, in a zip whose
bytes depend on its contents alone (about 2.0 MB, half of it the command's catalogue and parsers, which the tasks'
verbs and the MCP server's verb tools are read off): no numpy, no kernel, no page, none of `cad_fun/work`. It is
imported with nothing beside it before it is used. The API function, the events function, the publisher, the
sweeper and the `finish` function run the one package, each from its own entry.

**The stack** (`apps/hosted/template.yaml`, plain CloudFormation, one a stage: `cad-fun-staging`,
`cad-fun-production`, or a trial's own name, deleted when the trial is done): the bucket (private, TLS only, its
lifecycle rules, CORS for reads and uploads), the tables (deletion protection and point-in-time recovery in production), the API
function, its log (two weeks), its role (it reads the accounts' bytes, the site and the tables; it writes the
accounts' bytes, by the links it signs and as the MCP server, their documents, feed and settings, and the MCP
server's views, and nothing else)
and the HTTP API in front of it (one `$default` route to the function; its own `execute-api` address is refused 403
on every route, as it carries no origin secret); the sign-in section, marked apart: sign-in's four tables, what the
API function may do beside its reads (write sign-in's tables and the tokens table, call the sweeper, read its secrets'
path, and mail from `MailFrom` alone: it deletes no byte); the sweeper's section: its function, log and role (it reads
and deletes an account's rows, each table by its key or index, its bytes under `accounts/`, closes its sockets and
calls itself again, and nothing else), and the hourly rule that calls it; the event socket's section: the WebSocket
API, its three routes and its stage, the events function, the connections table, the feed table's stream and the
publisher it calls, each function with a log and a role of its own (the events function's reads who is asking as the
API function does, counts the account's requests as it does, and holds the origin secret alone); the CAD functions'
section, marked apart: the image's repository and the
tasks table (both there from the first step), what the API function may do for a task (ask either function, and
sign, read and clear what is under a task's prefix; a task's commit is the API's own), and, once the stack is given
an image (`ImageUri`): the `finish` function, the network (a VPC, two private subnets, one route table, the gateway
endpoint for S3, a security group, and the DNS Firewall rule group that holds its resolver to the bucket's name),
the two functions, each with its log and its role, the policy of what Lambda
does in their name, and each one's invocation settings (no retry; an invocation not taken in five minutes dropped;
every end sent to `finish`); and CloudFront: the static site from `site/` through an origin access
control, the default (its homepage at `/` by the function `SiteRequest`, what the bucket has no file for by the origin group's second origin, the HTTP API under `/site-missing`, its pages' headers by a response-headers
policy, the viewer's files under `/assets/*` by another: **The static site**); `/api/events` through its own CloudFront function, a handshake to the WebSocket API and
anything else to the HTTP API, both origins with the origin secret; `/api/*`, `/p/*` and sign-in's paths (`/signin*`, `/signout`, `/device*`, `/account`,
`/oauth/*`, `/.well-known/*`, `/v1/*`, `/mcp`) and the viewer's page at `/home` from the HTTP API, never cached, every header but `Host` sent on, and a
CloudFront function that sends the host a viewer asked for as `x-forwarded-host`, which the links name, and the
viewer's address as `x-viewer-address`, beside the origin secret, the HTTP API's origin's own header, which vouches for
it. The stack is made in two steps (its bucket first, since the function's package is kept in that bucket and the
template is read from it; then everything). The API function is told the tasks table and, where the stack has them, the two functions (`TASKS_TABLE`,
`BUILD_FUNCTION`, `READ_FUNCTION`): without them it offers no task and lists no CAD tool. Every role the stack makes
carries a permissions boundary where the stack is given one (`Boundary`: **Deploying**, below). Nothing in the stack
costs anything while it is not used, but what its bucket, its tables and its repository keep, and the firewall's two
names (a tenth of a cent a month).

**A stage's own domain.** The stack's `Domain` (one host: no `www`, no other) and `CertificateArn` (its ACM
certificate, in us-east-1, issued) together make it the distribution's one alias, with that certificate by SNI and TLS
1.2 at least (`TLSv1.2_2021`), and `https://<Domain>` the origin where `Origin` is empty; either empty, CloudFront's own
address is the service's, as before. With a domain the service answers at one address: each viewer-request function
(`SiteRequest`, which every path of the site's now runs, `ForwardedHost`, `EventsRequest`) first holds a request to it
(`canonical`): one asked of CloudFront's own `*.cloudfront.net` address is sent to the domain, 308 with the same path
and query, where it is a read (`GET`, `HEAD`), and refused 403 where it is not (a change, a sign-in's form, an agent's
MCP call are made again at the domain, never carried there with their credentials). The outputs' `Address` is then
the domain's, and `DistributionAddress` CloudFront's own (its DNS record's target). The deploy script's `certificate`
requests the certificate (DNS validation) and prints its record, `mail` makes the domain's SES identity (Easy DKIM)
and prints its three records, and `deploy --domain` names both to the stack once the certificate is issued; none of
them creates a DNS record, which is the DNS host's ([apps/hosted/README.md](../../apps/hosted/README.md), **A
stage on its own domain**, is the runbook). Moving a stage from CloudFront's address to its domain: a browser's
session (`cad_session`, its host's alone, no `Domain` attribute) is not sent to the new host, so a browser signs in
again there (its session at the old one ends as it would); a personal token works at either; an OAuth grant is bound
to the resources of the origin it was made for (`<origin>/v1`, `<origin>/mcp`), so an access token from before is
refused at the domain (401, its `WWW-Authenticate` naming the domain's metadata), its refresh token answers
`invalid_grant`, and the client (an MCP client, `cad login`) authorizes again; an MCP client registered at the old
address is added again at `https://<Domain>/mcp`, as its calls there are refused; a document's link at the old host
is sent to the domain.

*The template's size.* CloudFormation takes a template of 51,200 bytes with a request, and of 1 MB from a bucket. The
template is 71.5 KB as it is read, a quarter of it the comments that say what each resource is for, and 53.4 KB
without them (`compact`: without its comment lines, the comments at its lines' ends and its blank lines, a block
scalar's lines untouched; what CloudFormation reads is the same): over what a request takes. So the size is taken off
the path altogether, with no resource standing for it: a new stage's stack is first made of the template's bucket
alone (`first`: the template cut to that one resource and its output, 3.8 KB, in the template's own words, so the
whole template then changes nothing of it), and from then on the template is sent, compact, through that bucket's
`deploy/` prefix, where the packages are (as a trial stage was made from nothing: its bucket alone, then the template
read from `deploy/templates/`).

**Deploying.** `scripts/deploy/hosted_aws.py deploy --stage <stage>` (with `--image`, the CAD functions' image built,
pushed, deployed and warmed too; `--sweep-grace <seconds>` the stack's `SweepGraceSeconds`, a day unless a trial
shortens it; `--account-bytes <n>` the stack's `AccountBytes` (0, a new stack's default, is no budget), kept as it was where not given; `warm`, the warm-up
alone; and `delete` for any stage but production: its bucket and repository
emptied, the stack deleted, and the origin secret the first deploy made, `/cad-fun/<stage>/origin-secret`, with it;
the operator's `secrets`, `token`, `seed`, its `--document` a document's next version, `site`, the static site
built for the stage and put in the bucket (**The static site**), `end`, a session or personal token a file holds ended and the file deleted,
and, on any stage but production, `session`, a browser's cookie for a test where no provider is set up).

**The function's package** (`package`) is the service and the modules of cad it imports, found by importing it, and
each module one of those imports only inside a function or a branch, with what that imports in turn: such a line runs
only when a request reaches it, so importing the entries alone would leave its module out. The script's
`RUN_ELSEWHERE` names each such import that no function of the package runs (the command's, a computer's viewer's,
the engine's and the CAD functions' code), with why, and those stay out; a file a carried module reads beside itself
goes with it (`BESIDE`: the look's environment image). `test_aws_package.py` holds that list to the code: an import
neither carried nor named fails, and so does a name the package now carries or no module imports any more.

*From GitHub*, `Deploy Hosted (AWS)` (`.github/workflows/deploy-hosted-aws.yml`), with the role
`apps/hosted/deploy-role.yaml` makes, taken through GitHub's OpenID Connect token by the runs of the GitHub
environment `hosted-<stage>` alone: no AWS key is stored. **What builds holds no credential, and what holds one
builds nothing.** A build runs other people's code (npm's and PyPI's packages, their install scripts, a container's
base image), and a job that holds the role while it does hands the role to all of it. So the workflow is four jobs:
`build` (no environment, no token: the tests, the function's package, the native library, the CAD functions' image
saved as a file, `image --save`, the viewer's page and the CAD app's page; each handed on as an artifact), `deploy`
(the environment and the role: the repository's own script and the AWS CLI alone, `deploy --package FILE --image
--image-archive FILE`, which builds nothing), `site` (no credential: the static site rendered for the origin the
deploy answered, `site-build`, which needs the origin and so comes after), and `publish` (the role: `site --built
DIR`, which puts the files it is given and refuses a site built for another origin). An action that is not GitHub's
own is named by its commit.

*What whoever deploys can come to hold.* The role makes the stack's roles and replaces its functions' code, so
whoever may deploy a stage can run any code as any role of that stage; without more, also as a role it made to
order, with any policy. So the role file makes, beside the role and not changeable by it, a **permissions
boundary** (`cad-fun-<stage>-boundary`: the stage's own bucket, tables, functions' invocation, logs, parameters and
topic, with what no policy can name by a stage: a socket's connections, a function's network interfaces; and
mail, from the one address the role file is given as the stage's, `MailFrom`, which is the stack's `--mail-from`,
and from none where it is given none): the role may make a role, or write or delete a role's policy, only where that role carries the boundary
(`iam:PermissionsBoundary`), may take no boundary off and attach no managed policy, the template puts the boundary on
each of its six roles (its parameter `Boundary`), and the deploy script gives the stack the stage's boundary wherever
the account holds one (`boundary`: a deploy by hand in an account with no role file's stack goes without). What a
deploy can come to hold is therefore the stage's own data and functions, and nothing else of the account: not IAM,
not another stage's bucket. The role's own statements name the stage's resources wherever AWS names a resource by a
name the stack chooses; where AWS names one by an id of its own (the two APIs, CloudFront's distribution and
policies, the network's parts, the resolver's lists and rules, a stream's mapping) they are over the account's and
held to this stack's by the tag CloudFormation puts on what a stack makes (`aws:cloudformation:stack-name`, which no
caller can set), and the one endpoint it may make is S3's gateway. CloudFront alone says no tags, so the tag holds
nothing there: what the stack made at CloudFront is named to the role by its ARNs once it exists (the role file's
parameter `Edge`, given after a stage's first deploy), and until then whoever deploys the stage can change any
distribution of the account. One more thing is said where the role is made, so that it surprises no one: the
stack's managed policy for the operator is the role's to rewrite (it can attach it to nothing, and attached to a
principal within the boundary it gives no more than the stage's own). The role file's head lists what stays the
account's whole (making such a resource, and reads and lists). **One AWS account for two stages** means the wall
between staging and production is these names and that boundary, not the account's edge: the account's limits
(Lambda's concurrency, CloudFront's and IAM's quotas) and its bill are shared, and anyone who administers the
account administers both ([apps/hosted/README.md](../../apps/hosted/README.md), **Who may deploy**).

*Checked against AWS.* The role was proven on a trial stage: the stack first made without it, by the account's
owner, its roles carrying no boundary; then the role file's stack made, the role taken, and with it alone `deploy
--package --image --image-archive` (which put the boundary on the four roles there were, made the CAD functions'
two with it, the network and its rule group, and warmed the image), a second deploy that changes a parameter,
`site --built` (refused for a site built for another origin, then put) and a read of `/api/server` through
CloudFront; each of the stack's six roles then carried the boundary. IAM's simulator was asked 44 questions of the
role, each answered as meant: a role made or its policy written only with this stage's boundary, no boundary taken
off, no policy attached, the boundary and the role's own policies not rewritten, nothing of another stage's stack,
bucket, functions, parameter or repository, no endpoint but S3's gateway, no NAT or internet gateway. And the role
itself was sent against staging, reads and EC2's dry runs alone: refused staging's network, subnet, API (its routes,
integrations and stages), socket API, stream mapping, function, bucket, origin secret and stack; refused a role with
no boundary, taking a boundary off and rewriting the boundary; and, with `Edge` given, refused staging's
distribution, access control and headers policy, which it had read before (CloudFront says no tags), while it
still changed its own distribution. The trial was then deployed again with the role from the tree as merged, and
CloudTrail read for every call made in the role's name over both runs (some 2,200): three were refused, each a read
CloudFormation makes and goes on without (what carries the boundary, once; the tags of a CloudFront function, twice,
after `Edge` was given), and the role now allows both, as the simulator answers.

## Tests

**Tests** (`tests/python/hosted/test_aws_*.py`, in CI's `hosted` job; and `test_conformance.py` beside them, which asks
this service and a computer's the same things in process: what both answer alike, the table of where they differ
today, and who may ask this one): the storage, each route through the
function's adapter, sign-in (`test_aws_auth.py`: who is asking, the router's refusals, the authorization server, the
device flow, email codes, GitHub, sessions, tokens and the account), accounts (`test_aws_accounts.py`: one address one
account by every way, GitHub's verified addresses, a method connected, refused and removed, the name and the
username), the event socket called as API Gateway and the
feed's stream call its functions (`test_aws_events.py`), the MCP server (`test_aws_mcp.py`: the transport, the
tools and their refusals, views, the tunnel, and the CAD tools over the tasks: a verb answered as the command
answers it, a picture carried as an image, a task that outlasts a call waited for, MCP's own tasks), tasks
(`test_aws_tasks.py`: each route and refusal, a task's life, the limits, what a function left checked and settled,
an invocation's end believed by its task's key alone, a build asked again without its text, an account forgotten,
the template's names and the CAD functions' roles; and what the account's code is not believed in: no link signed
for a key a stored result names, the bytes kept under a name being the bytes of that name whatever the form writes
meanwhile, a build committing its module's own document or the one its request names, a file named as an option
read as a file, an hour's seconds, a task that answers before its invocation ends asked to stop), what a page draws
(`test_aws_pieces.py`: a commit starting the makings and a read finding each piece, the refusals a computer's
viewer makes, one making a version, a visitor's read starting what the commit would have and only where nothing
was tried, a pack past its file's share not kept, what is kept counted on the account and a making refused past
its budget, a download's name in its link, a new version, the sweep (and what it takes off the count) and an
account's deletion,
the makings an account has at once and the seconds they run on, a making that failed or was lost, an answer's size
and the link for a long piece, an export written once and answered by a link, a document's picture and its count of
parts (started at the commit and by a page that shows the document, once; said by its row as each is kept and of
the bytes the document is now alone; the home told; answered to whoever reads the document; what a function left
checked; counted, held to the budget and swept), the template's permissions; and, where the checkout has the
kernel, the functions' own program held to what libcad makes of the file and its picture to the one a computer's
viewer draws, byte for byte), who may
deploy (`test_aws_deploy.py`: the workflow's jobs that build holding no credential and those that hold one building
nothing, its actions named by their commits, the role making and changing roles within the boundary alone, the
boundary on every role of the template and holding every action those roles are given, the statements over the
whole account being the listed ones, the resolver's firewall answering the bucket's name alone, a site built for
another origin not put, a deploy taking what was built apart) and the CAD functions (`test_aws_work.py`: a task started through
the API, run as its function's invocation runs it with a command that stands in for `cad` and the stand-in bucket
answering the task's links, and read back: what is placed, left and settled, the run's environment, a cancel and a
timeout leaving no process and no file, the warm-up; and, where the checkout has the kernel, a build, an inspect and
a warm-up with the command itself, and that the process which asks for a build loads no kernel), the sweeper
(`test_aws_sweep.py`: an account's deletion and its credentials refused at once, a deletion that stops and goes on,
signing in again, the sweep after the grace and never of a committed byte, a commit racing a sweep, and its role
against the calls it makes), and the package, over stand-ins for S3, DynamoDB, SSM, SES, Lambda,
the providers and the WebSocket API's management client written for them (`aws_fakes.py`: the calls the service
makes, as boto3's low-level clients take them, with the conditions, updates and transactions it writes, a table's
stream and what each connection was told), the standard library and cad's source alone; the package answers every
route (a piece of each type it keeps that pieces are made of, asked before it is made, among them), a watch and a
change in a process with nothing but itself and the stand-ins on its path. No test reaches AWS.
The service's pages and the site are held by `apps/hosted/site/render.test.mjs` (the guide to connecting an agent as
a deploy makes it, the palette and the logo the frame wears) and
`apps/hosted/site.test.mjs` (a stage's site as its deploy writes it around the docs site's export: each page at its
address with its policy, each file's type and how long it is kept, the project's site alone); the edge's part (the
homepage, the earlier addresses, what the bucket has no file for) by `tests/python/hosted/test_aws_domain.py` and
`test_aws_routes.py`; `scripts/test/test-hosted.sh` runs them all.

## The account on a computer

`cad login`, `cad logout` and `cad status`'s account line (`packages/cad/src/cad/_account`; the CLI's side is in
[cli.md](cli.md), **The account**) speak the service's routes: `POST /oauth/device` (with the computer's
name and `cad <version>`, for the page that approves the sign-in to show) and the device
grant of `POST /oauth/token` (RFC 8628, client `cad-cli`), its refresh grant, which rotates the pair, `POST
/oauth/revoke` (RFC 7009) and `GET /v1/account` (`{"id", "email", "name", "username", "identities"}`: no plan, limits or
usage yet). Their tests run against a stand-in for
those routes (`tests/python/packages/cad/remote_stub.py`) and against the service itself, in process
(`remote_service.py`, below), with a keychain in memory.

## Publishing from a computer

`cad push FILE... [--name NAME] [--share] [--no-source] [--yes]`, `cad clone LINK [FOLDER]`, `cad list --remote` and
`cad delete LINK` (`packages/cad/src/cad/_cli/push.py`, `clone.py`, `list_.py`, `delete.py`; the client is
`cad._share.sharing`, its requests the account's, `cad._account.client`) speak the documents API (**The account's
documents**): `POST /api/uploads` and a `PUT` to each link it answers, `POST
/api/documents` (a commit's `missing` bytes uploaded again and a `conflict` committed again, once each), `GET
/api/documents/<id>` and `/file?name=`, `DELETE /api/documents/<id>` and `GET /api/home`. The file route's redirect
to the store is followed without the bearer. The library keeps a push's document there (`remote`: its id, name and
version) and a clone's link (`origin`), so the next push of either commits to the same document; the design page
**Sharing** says what goes, what is said, what is kept and the protocol as the client speaks it. No command signs
in: without a sign-in each fails `signin_required`, naming `cad login`, the one command that starts the device flow.
Their tests run the commands against the service's own code, in process, behind a local HTTP server and a second
one for the store's links (`tests/python/packages/cad/remote_service.py`, over the stand-ins the service's own tests
use); no test reaches AWS.

## CAD work from a computer

`cad build --remote FILE.py[::MODEL]` and `cad inspect`, `cad snapshot`, `cad export` and `cad dfm` given a document's
link (`packages/cad/src/cad/_cli/remote.py`; the client is `cad._share.tasks`, its requests the account's) speak the
tasks' routes (**Tasks**): `POST /api/tasks?wait=0`, so that the task's id is held before anything is waited for,
`GET /api/tasks/<id>?wait=20` until it has ended, and `DELETE /api/tasks/<id>` on an interrupt, or as a tool call's
command is stopped. A verb's `source` is the document's id, its other arguments the catalogue's; a build sends
`name`, `code` and `model`, and `out` where the command names the document (`--out`: the command never names it from
the script's text, and says the refusal of a document that is not the script's own with the `--out` that keeps it).
A build's `stdout` and `stderr` are printed on those streams, and a failed build's own failure document is read out
of its error's `stdout`, so that a failure is said as a build on the computer says it. A result's files are read
from their links with no bearer, and written where the command writes them on the computer; a result too long for
an answer is read from its `link` the same way. A refusal is the command's failure in its own words: a start's 429
is said and not waited out (with `running`, the account's tasks at once; with `seconds`, its seconds of the hour,
said with when the hour ends; with neither, its requests a minute), a read's 429 is asked again after its
`Retry-After`, a read answered sooner than it asked (**Limits**: the waits an account holds) is asked again a second
later, a 409 names the build in the way, a 501 says the remote runs no CAD work. The CLI's **Work on the remote**
says what each command takes, prints and writes. Their tests run the commands against the service's own tasks, in
process, the CAD functions' side run by their own handler with a command that stands in for `cad`, and once with the
command itself (`tests/python/packages/cad/share/test_remote_work.py`, over `remote_service.py`).

## Not built yet

- The account's usage and limits: `GET /v1/account` answers no plan, limits or usage; an account's budget of bytes,
  where a deployment sets one (*The account's budget*, **The account's documents**), is said by the 413 that refuses
  a request past it alone.
- Signing a client in by `private_key_jwt` (not offered: the metadata does not name it), remembering an app's consent
  (each authorization asks again), and the city and country of a device flow's address on its page.
- Of the tasks' client on a computer: a wait for the account's limit (a 429 is said, with what runs, and the
  command run again), an export or a snapshot written to a place of the account's (`dst`: the command writes to this
  computer, and `cad push` puts a file in the account), and, for an agent app's tool, an answer before the task ends
  with a tool that waits for it, as this server's `cad_wait` (a call waits as the command does).
- Of a build: a module that reads another file of the account's (a build has its one module), and a build's other
  documents (a child model's, a derived file's).
- Of the CAD functions' network: the resolver answers the bucket's name and what it is an alias of; a name of AWS's
  that alias chain does not pass through is not answered, so a library that asks S3 by another name (the global
  endpoint, a dual-stack one) fails there.
- Of the CAD functions: a build function sized to its build (a small one pays for ten times the memory it uses); a
  cap on the workers an instance keeps (each module built in an instance leaves its worker there until the instance
  ends: 948 MB after builds of several modules, of the 10,240 a build function has); an image whose first read costs
  no account a wait without the deploy's warm-up (a new instance in a zone the warm-up did not reach still fetches
  what it reads); a read of a document of more than 64 files.
- Of what a page draws: when a document was last opened (a row's `opened`), and a home ordered by it; a picture of
  a document whose making found no room at its commit before a page shows it (its card has none until then); a
  parameter's preview (the
  service runs none); a visitor's read starting again the
  making of a shared document one was tried for and left nothing of (its owner's page starts that again; 501
  until then), and a visitor's asking writing an export (403); a file of more than 256 MiB.
- Of the hour's seconds: a smaller allowance for a new account, one the stack's parameters set (they are constants
  of `tasks.py`), and a page that says when a `429` of its read ends. The command and the MCP server's `cad_build`
  do not send a build's `out` yet: a module that declares a document of another name is built through `POST
  /api/tasks`.
- The CAD app's sync over `events.since`, a visitor's watch of a shared document, and the `settings` event.
- A takedown of the copies shared before it: another account's document shared earlier with the same bytes stays
  shared (no index from bytes to documents); reporting to NCMEC is by hand; and mail to a reporter or an owner
  ([ABUSE.md](../../apps/hosted/ABUSE.md)).
- A rate limit in front of CloudFront: what CloudFront serves from its cache or the bucket (the static site, the
  viewer's files) and the bucket's own links are limited by nothing of the service's (**Moderation**, its cost).
- A stage's domain proven end to end: the alias, its certificate and the canonical address need a domain of the
  owner's (the functions' code is proven in Node and by CloudFront's own test of a function, the rest on fakes).
- An index of the documents that name each byte, which a sweep of an account of very many documents would need (each
  run reads all of an account's documents).
- A GSL model (`.gsl`): the service keeps none. `cad push` refuses one in one line ("stays on this computer",
  `wrong_type`), the service has no `gsl` kind, and no image or stack of its installs omega-core (`cad[omega]`), so
  its mesh is shared as a file of its own (`cad export part.gsl part.glb`). To keep one: omega-core in the `read`
  function's image (its Linux wheel, about 44 MB); the field a computer's viewer makes as its document's `field` and `texture` pieces (`Gsl.make`,
  `cad._documents.field`) made at a commit as every piece is (**What a page draws**: a row of each kind where the
  functions say what they make), named by a version of the document whole, and read by the same route; the files a model imports
  (an `importMesh`'s mesh, an `importWarp`'s solved field, a package folder's `.gsl`) pushed as part of its closure,
  found as the model's own key finds them (`cad.omega._mesh.made_of`), as a KiCad board's project files are; and
  `cad inspect`, `cad export` and `cad snapshot` of one, its checked mesh's, as tasks (**Tasks**: the verbs' kinds,
  each run in the `read` function where omega-core then is).
