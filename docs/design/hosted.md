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
each with who may call it: anyone (`public`), any signed-in caller (`account`), or a credential that carries a
scope (`cad:read`, `cad:build`). The router answers what no route takes: `404 not_found` for a path no route has,
`405 method_not_allowed` with `Allow` for a method its route has not (`HEAD` wherever `GET` is), `400 bad_request`
for a segment that does not decode. A route that needs a caller asks `authenticate` (`src/auth/authenticate.ts`:
`(request, env) → {account, scopes, via} | null`), and answers `401 unauthorized` (with `WWW-Authenticate:
Bearer`) for none and `403 forbidden` for a credential without the route's scope, before its handler runs. The one
route now is `GET /`, a `302` to `https://www.texttocad.dev`; no credential is taken yet, so every other path is
`404`.

**Answers.** A refusal is `{"error": <word>, "hint": <a sentence>}` with its word's one status (`src/http.ts`,
`REFUSALS`: `bad_request` 400, `unauthorized` 401, `forbidden` and `quota_exceeded` 403, `not_found` 404,
`method_not_allowed` 405, `conflict` and `missing_packs` 409, `gone` 410, `length_required` 411, `too_large` 413,
`rate_limited` and `busy` 429), as the share service's are. Every answer carries `X-Robots-Tag: noindex, nofollow`,
and `Cache-Control: no-store` unless it says otherwise; none carries CORS headers.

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

## What runs, what is kept

`apps/hosted/wrangler.jsonc` binds every resource, in production and in the `staging` environment (each its own;
an id of zeros is a placeholder for the one the account gives):

| Binding | What |
|---|---|
| `ACCOUNT` | The `Account` Durable Object (SQLite), one an account |
| `BUILDER` | The `Builder` Durable Object and its container (`standard-1`), one an account; `dev.enable_containers` off, so tests and a plain `wrangler dev` need no Docker |
| `DB` | D1 `cad-fun`: `migrations/0001_init.sql` makes `accounts`, `identities`, `allowlist`, `sessions`, `tokens`, `files`, `revisions`, `packs`, `revision_packs`, `shares`, `builds`, `usage`, `exports`; an account's rows go with it |
| `OAUTH_KV` | Grants and tokens, device records, email codes, upload tokens |
| `FILES`, `SHARES` | R2 `cad-fun` (packs, manifests, exports) and `cad-shares` (the share service's, read and deleted from only) |
| `MAIL` | `send_email`, from `login@cad.fun`: sign-in codes |
| `LIMIT_ACCOUNT`, `LIMIT_BUILDS`, `LIMIT_SIGNIN`, `LIMIT_PUBLIC` | 600 requests a minute an account, 30 builds a minute an account, 10 sign-ins a minute an address, 120 public reads a minute an address |
| `ASSETS` | The viewer's built client |

Variables: `SIGNUP` (`allowlist`: an account is made only for an address in `allowlist`; or `open`), and the free
tier's `FREE_BUILDER_SECONDS` (18000), `FREE_STORED_BYTES` (1 GiB), `BUILD_SECONDS` (300), `IDLE_SECONDS` (90),
`MAX_BUILD_BYTES` (256 MiB), `MAX_PACK_BYTES` (8 MiB). A daily cron is declared for the sweeps. The secrets
(`GITHUB_CLIENT_ID/SECRET`, `GOOGLE_CLIENT_ID/SECRET`, `EXPORT_KEY`, `COOKIE_KEY`) are never in the file.

## Tests

`npm --prefix apps/hosted test` (and `scripts/test/test-hosted.sh`, the type check first, which CI's `hosted` job
runs) runs Vitest in workerd through `@cloudflare/vitest-plugin`: every binding local and in memory, no account,
network or container, the migrations applied before each file. Tests call the router with their own routes and a
test-only authenticator that reads `Cad-Test-Account: <account> [<scope> ...]` (`test/auth.ts`); the Worker never
reads that header.

## The account on a computer

`cad login`, `cad logout` and `cad status`'s account line (`packages/cad/src/cad/_account`; the CLI's side is in
[cli.md](cli.md), **The account**) speak the routes the Worker is to serve: `POST /oauth/device` and the device
grant of `POST /oauth/token` (RFC 8628, client `cad-cli`), its refresh grant, which rotates the pair, `POST
/oauth/revoke` (RFC 7009) and `GET /v1/account` (`{"id", "email", "name", "identities", "plan", "limits",
"usage"}`). Their tests run against a stand-in for those routes (`tests/python/packages/cad/remote_stub.py`) and a
keychain in memory.

## Not built yet

- On the Worker: sign-in (GitHub, Google, an email code), sessions, personal tokens, the OAuth authorization server
  and the device flow's routes (`/oauth/device`, `/oauth/token`, `/oauth/revoke`, `/device`), `/v1/account`, the
  allow-list.
- Files, packs, uploads, documents, shares and their zips; the share service's links read here, and its writes
  answered `410`.
- The machine: its image and runner, the `Account` object's queue, lease and meters, builds, reads (`inspect`,
  `snapshot`, `dfm`, `export`) and export links.
- The MCP server on `mcp.cad.fun`, its tools generated from the commands' parsers, tasks for long builds.
- The pages (`/signin`, `/account`, `/d/<id>`, `/s/<id>`), the end-to-end run under `wrangler dev`, and the deploy
  workflow.
