# The hosted service

`cad.fun` and `mcp.cad.fun`, served by one Cloudflare Worker, `cad-fun` (`apps/hosted`): accounts, the files they
keep, builds on a machine of their own, public links, and an MCP server agent apps reach over HTTP. This page holds
what is built; the last section lists what is not yet.

## Words

| Word | The one thing it means |
|---|---|
| remote | The hosted service a `cad` talks to: `https://cad.fun` unless the `remote` setting names another |
| account | A person signed in to the remote. Owns files, shares, tokens and usage |
| file | One entry of an account, by its **name**: a relative `/`-separated path (`parts/bracket.xbf`), unique in the account under the collision key. Its kind is its suffix |
| module | A file of kind `py`: the one Python module a build runs |
| machine | The container an account's builds and reads run on |

## The Worker

**Routes.** `src/worker.ts` is one router over a table of routes: a path (`/v1/files/:name+/content`, a `:word`
one segment, a `:word+` one or more joined by `/`, each percent-decoded, none empty) and the methods it answers,
each with who may call it: anyone (`public`), any signed-in caller (`account`), only the browser signed in
(`session`), or a credential that carries a scope (`cad:read`, `cad:build`). The router answers what no route
takes: `404 not_found` for a path no route has, `405 method_not_allowed` with `Allow` for a method its route has
not (`HEAD` wherever `GET` is), `400 bad_request` for a segment that does not decode. A route that needs a caller
asks `authenticate` (`src/auth/authenticate.ts`: `(request, env) → {account, scopes, via} | null`), and answers
`401 unauthorized` (with `WWW-Authenticate: Bearer`) for none and `403 forbidden` for a credential without the
route's scope, or a bearer on a `session` route, before its handler runs. The session cookie is a caller for a
request that changes something only on a `session` route: everywhere else it reads. `GET /` is a `302` to
`https://www.texttocad.dev`; the routes of signing in are below (`src/auth/routes.ts`).

**Answers.** A refusal is `{"error": <word>, "hint": <a sentence>}` with its word's one status (`src/http.ts`,
`REFUSALS`: `bad_request` 400, `unauthorized` 401, `forbidden` and `quota_exceeded` 403, `not_found` 404,
`method_not_allowed` 405, `conflict` and `missing_packs` 409, `gone` 410, `length_required` 411, `too_large` 413,
`rate_limited` and `busy` 429), as the share service's are. Every answer carries `X-Robots-Tag: noindex, nofollow`,
and `Cache-Control: no-store` unless it says otherwise. Only the authorization server's own endpoints (its
metadata, `/oauth/token`, `/oauth/register`) carry CORS headers, for an MCP client in a browser. A page
(`src/pages/`) is plain HTML with no script, under `Content-Security-Policy: default-src 'none'` (inline styles
alone; forms post only to the service, the consent page's excepted, whose answer goes on to the app),
`X-Frame-Options: DENY` and `Referrer-Policy: no-referrer`.

**Names.** `src/api/names.ts`: a name is a path a share's files and its source both take (the rules of
`sharing.name_key`, `sharing.collision_key` and `sharing.source_name`, which `cad`, the share service and the page
follow, held to the one table their tests read, `apps/share/src/share-names.json`), ending in a suffix of one of
seven kinds: `.xbf`, `.step` or `.stp`, `.stl`, `.3mf`, `.glb`, `.dxf`, `.py`. The source's rules hold for every
name because an account's files are written into a folder, a computer's or a machine's, as a share's source is.
Two names of one collision key are one name.

**Storage.** `src/storage.ts` is the interface every commit and read goes through: `missingPacks`, `putPack`,
`commit` (one compare and set of the file's revision, `If-Match` or `If-None-Match: *`, refused as
`missing_packs`, `conflict`, `too_large` or `quota_exceeded`) and `readManifest`. A revision is a manifest of
format `cad-file/1`, the share manifest's members unsealed, and the packs it names, an account's, by their SHA-256.

## Signing in, sessions and tokens

`src/auth/` and `src/pages/`. Every secret the service hands out (a session, a code, a token) is random and kept
only as its SHA-256.

**Signing in.** `GET /signin[?next=<path>]` offers GitHub (`/signin/github`, its OAuth app's web flow, scope
`read:user user:email`, the primary verified address), Google (`/signin/google`, OpenID Connect's code flow with
PKCE and a nonce; the ID token's issuer, audience, expiry, nonce and `email_verified` are checked) and an email code
(`POST /signin/email {email}` mails a 6-digit code from `login@cad.fun` through `MAIL`, good for 10 minutes and 5
tries; `POST /signin/email/verify {email, code}`). A provider's offer is shown only where its client id is set. A
round trip through GitHub or Google is bound to the browser that started it: its random `state` is in the cookie
`cad_signin` (`Path=/signin`, 10 minutes) and KV keeps what its second half needs under `signin:<sha256(state)>`,
read once. An identity (`github:<id>`, `google:<sub>`, `email:<address>`) seen before signs in to its account; a new
one whose verified address is an account's joins it; otherwise it makes an account, unless `SIGNUP` is
`allowlist` and the address is not in D1's `allowlist`, when it is refused (`403`, before any code is mailed).
`LIMIT_SIGNIN` holds the email code's two steps and the device flow's start and answer to 10 a minute an address
(`CF-Connecting-IP`; `429`); an address is mailed 5 codes an hour, a client's address 20. `next` is a path of the
service, never another origin.

**Sessions.** Signing in sets `cad_session` (HttpOnly, Secure, SameSite=Lax), 30 days from its last use, renewed at
most hourly (D1 `sessions`). It answers for a read from anywhere, and for a change only where `Origin` is the
service's own. `POST /signout` ends it.

**The authorization server.** `src/auth/provider.ts`: `@cloudflare/workers-oauth-provider` in its
authorization-server role, issuer `ORIGIN` (`https://cad.fun`), for two protected resources: the API,
`<ORIGIN>/v1`, and the MCP server, `<MCP_ORIGIN>/mcp` (RFC 8707: every grant and access token is bound to one, and a
token of one is refused by the other). A client that names no resource is given the MCP server. It serves
`/.well-known/oauth-authorization-server`, `/oauth/token` (the code and refresh grants; it also revokes, as
`/oauth/revoke`, RFC 7009, which always answers `200`), `/oauth/register` (RFC 7591; a client may instead name
itself by its metadata document's URL, which needs `global_fetch_strictly_public`) and `/oauth/authorize`, whose
consent page is the service's own, behind the session: the app's name and where it sends the person, and the
scopes, each kept or not. Access tokens live an hour; a refresh token rotates on each use, the one before good until
the new one is used, and its grant ends 30 days after its last use. A refresh token used again after that (a copy
someone kept) ends its whole grant: KV `refresh-used:<sha256(token)>` marks one that has worked. A grant's props are
`{account}`. The MCP server, once built, is the provider's `OAuthResourceServer` on `mcp.cad.fun` with
`authorization_servers: ["https://cad.fun"]`; it serves its metadata at
`https://mcp.cad.fun/.well-known/oauth-protected-resource/mcp` (RFC 9728's path-inserted address) and checks tokens
with the authorization server's `validateToken`.

**The device flow** (RFC 8628, `src/auth/device.ts`), which `cad login` signs in by, for the public client
`cad-cli` alone (made on first use, no secret). `POST /oauth/device` keeps a flow for 10 minutes in KV under
`device:<sha256(device code)>`, with `device-user:<user code>` pointing at it; the user code is 8 consonants,
`XXXX-XXXX`. `GET /device?code=` (behind the session) shows it with Allow and Deny, and `POST /device` records the
answer. The device grant at `/oauth/token` answers `authorization_pending`, `slow_down` (an ask sooner than the
interval, which grows by 5 seconds), `access_denied`, `expired_token`, and once allowed the tokens, made at that ask
and never kept: the service completes an authorization for `cad-cli` (a PKCE pair of its own, the API's resource)
and trades its code itself, so the answer is the provider's own. A flow answers with tokens once; each computer
keeps a grant of its own.

**Personal tokens**, for CI through `CAD_TOKEN`: `cad_pat_` and 43 characters, D1 `tokens`, with a name, scopes
(`cad:read`, `cad:build`, both unless fewer are named) and an expiry (never, or 30, 90 or 365 days); at most 100 an
account. `GET` and `POST /v1/tokens` and `DELETE /v1/tokens/:id` (`session` routes) list, make (`201`, the token in
that answer alone) and revoke them; a token never makes another. `/account` does the same in a form.

**Who calls.** `authenticate` takes a `cad_pat_` bearer from D1, any other bearer from the provider's
`validateToken` for the API's resource (its scopes those of the grant), and with no `Authorization` the session,
which carries both scopes. A credential that is not taken is no caller: it never falls back to the cookie.

**The account.** `GET /v1/account` (`account`, `src/api/account.ts`): `{"id", "email", "name", "identities",
"plan", "limits", "usage"}`, what `cad status` reads. `/account` shows the same, the personal tokens and a way out.

## What runs, what is kept

`apps/hosted/wrangler.jsonc` binds every resource, in production and in the `staging` environment (each its own;
an id of zeros is a placeholder for the one the account gives):

| Binding | What |
|---|---|
| `ACCOUNT` | The `Account` Durable Object (SQLite), one an account |
| `BUILDER` | The `Builder` Durable Object and its container (`standard-1`), one an account; `dev.enable_containers` off, so tests and a plain `wrangler dev` need no Docker |
| `DB` | D1 `cad-fun`: `migrations/0001_init.sql` makes `accounts`, `identities`, `allowlist`, `sessions`, `tokens`, `files`, `revisions`, `packs`, `revision_packs`, `shares`, `builds`, `usage`, `exports`; an account's rows go with it |
| `OAUTH_KV` | The provider's clients, grants and tokens; device flows, email codes, sign-in round trips, used refresh tokens' marks; upload tokens |
| `FILES`, `SHARES` | R2 `cad-fun` (packs, manifests, exports) and `cad-shares` (the share service's, read and deleted from only) |
| `MAIL` | `send_email`, from `login@cad.fun`: sign-in codes |
| `LIMIT_ACCOUNT`, `LIMIT_BUILDS`, `LIMIT_SIGNIN`, `LIMIT_PUBLIC` | 600 requests a minute an account, 30 builds a minute an account, 10 sign-ins a minute an address, 120 public reads a minute an address |
| `ASSETS` | The viewer's built client |

Variables: `ORIGIN` and `MCP_ORIGIN` (`https://cad.fun`, `https://mcp.cad.fun`; staging's own), `SIGNUP`
(`allowlist`: an account is made only for an address in `allowlist`; or `open`), and the free
tier's `FREE_BUILDER_SECONDS` (18000), `FREE_STORED_BYTES` (1 GiB), `BUILD_SECONDS` (300), `IDLE_SECONDS` (90),
`MAX_BUILD_BYTES` (256 MiB), `MAX_PACK_BYTES` (8 MiB). A daily cron is declared for the sweeps. The secrets
(`GITHUB_CLIENT_ID/SECRET`, `GOOGLE_CLIENT_ID/SECRET`, `EXPORT_KEY`, `COOKIE_KEY`) are never in the file.

## Tests

`npm --prefix apps/hosted test` (and `scripts/test/test-hosted.sh`, the type check first, which CI's `hosted` job
runs) runs Vitest in workerd through `@cloudflare/vitest-plugin`: every binding local and in memory, no account,
network or container, the migrations applied before each file. Router tests call the router with their own
routes and a test-only authenticator that reads `Cad-Test-Account: <account> [<scope> ...]` or `Cad-Test-Session:
<account>` (`test/auth.ts`); the Worker never reads those headers. The sign-in tests drive the Worker as a browser
with a cookie jar (`test/browser.ts`) and as `cad login` does (`test/computer.ts`): GitHub and Google are stubbed by
a mock of `fetch`, and the email codes are read from the mail the local `send_email` binding writes, through the
test-only service `TEST_MAILBOX` (`vitest.config.ts`). GitHub's and Google's client ids and secrets there are
placeholders.

## The account on a computer

`cad login`, `cad logout` and `cad status`'s account line (`packages/cad/src/cad/_account`; the CLI's side is in
[cli.md](cli.md), **The account**) speak the routes the Worker serves: `POST /oauth/device` and the device
grant of `POST /oauth/token` (RFC 8628, client `cad-cli`), its refresh grant, which rotates the pair, `POST
/oauth/revoke` (RFC 7009) and `GET /v1/account` (`{"id", "email", "name", "identities", "plan", "limits",
"usage"}`). Their tests run against a stand-in for those routes (`tests/python/packages/cad/remote_stub.py`) and a
keychain in memory.

## Not built yet

- `DELETE /v1/account`; the daily sweep (expired sessions, tokens and the provider's expired grants); remembering
  an app's consent (`COOKIE_KEY`); files and shares on `/account`.
- Files, packs, uploads, documents, shares and their zips; the share service's links read here, and its writes
  answered `410`.
- The machine: its image and runner, the `Account` object's queue, lease and meters, builds, reads (`inspect`,
  `snapshot`, `dfm`, `export`) and export links.
- The MCP server on `mcp.cad.fun`, its tools generated from the commands' parsers, tasks for long builds.
- The pages `/d/<id>` and `/s/<id>`, the end-to-end run under `wrangler dev`, and the deploy
  workflow.
