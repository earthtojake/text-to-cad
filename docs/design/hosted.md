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
| document | A file of a kind the viewer opens: `xbf`, `step` (`.step`, `.stp`), `stl`, `3mf`, `glb`, `dxf` |
| module | A file of kind `py`: the one Python module a build runs |
| revision | One committed state of a file: a manifest and the packs it names. A file's id and link never change across revisions |
| share | A public, read-only link to one revision of one document, made by its owner |
| machine | The container an account's builds and reads run on |

## The Worker

**Routes.** `src/worker.ts` is one router over a table of routes: a path (`/v1/files/:name+/content`, a `:word`
one segment, a `:word+` one or more joined by `/`, each percent-decoded, none empty) and the methods it answers,
each with who may call it: anyone (`public`), any signed-in caller (`account`), or a credential that carries a
scope (`cad:read`, `cad:build`). The router answers what no route takes: `404 not_found` for a path no route has,
`405 method_not_allowed` with `Allow` for a method its route has not (`HEAD` wherever `GET` is), `400 bad_request`
for a segment that does not decode. A route that needs a caller asks `authenticate` (`src/auth/authenticate.ts`:
`(request, env) → {account, scopes, via} | null`), and answers `401 unauthorized` (with `WWW-Authenticate:
Bearer`) for none and `403 forbidden` for a credential without the route's scope, before its handler runs; a
public route that takes a caller where one comes (a share's delete) asks the router's `who` itself. `GET /` is a
`302` to `https://www.texttocad.dev`; the storage routes are `src/api/routes.ts`'s, and the earlier share service's
pages come last, since any path of one segment is theirs. No credential is taken yet, so every route that needs an
account answers `401`.

**Answers.** A refusal is `{"error": <word>, "hint": <a sentence>}` with its word's one status (`src/http.ts`,
`REFUSALS`: `bad_request` and `bad_pack` 400 (and the earlier share service's `bad_id`, `bad_pack_id` and
`bad_secret`), `unauthorized` 401, `forbidden` and `quota_exceeded` 403, `not_found` 404,
`method_not_allowed` 405, `conflict` and `missing_packs` 409, `gone` 410, `length_required` 411, `too_large` 413,
`rate_limited` and `busy` 429), as the share service's are. Every answer carries `X-Robots-Tag: noindex, nofollow`,
and `Cache-Control: no-store` unless it says otherwise; none carries CORS headers.

**Names.** `src/api/names.ts`: a name is a path a share's files and its source both take (the rules of
`sharing.name_key`, `sharing.collision_key` and `sharing.source_name`, which `cad`, the share service and the page
follow, held to the one table their tests read, `apps/share/src/share-names.json`), ending in a suffix of one of
seven kinds: `.xbf`, `.step` or `.stp`, `.stl`, `.3mf`, `.glb`, `.dxf`, `.py`. The source's rules hold for every
name because an account's files are written into a folder, a computer's or a machine's, as a share's source is.
Two names of one collision key are one name.

## Files

**Storage.** `src/storage.ts` is the interface every commit and read goes through (`missingPacks`, `putPack`,
`commit`, `readManifest`) and its one implementation, `HostedStorage`, over R2 (`FILES`) and D1 (`DB`). A revision is
a manifest of format `cad-file/1` and the packs it names. The manifest is the share manifest (`apps/share`,
`cad-share/3`) unsealed under its own format name: the same members (`format`, `name`, `document`, `files`,
`source`), the same rules for its shape and its paths (`src/api/manifest.ts`, held to the share service's), the same
packs (gzip members back to back, closed at 4 MiB by the command, named by their SHA-256); and beside them, its
document is of the kind its file's name says (`threemf` for `.3mf`, `py` for a module), and it names 10,000 packs
at most. Packs are an account's, held once whatever names them.

| Kept | Where |
|---|---|
| A pack | `a/<account>/p/<pack>` in R2; a `packs` row (its size, when it was uploaded) |
| A revision's manifest | `a/<account>/m/<file>/<revision>` in R2, its JSON; a `revisions` row, and a `revision_packs` row a pack it names |
| A file | A `files` row: its name, its collision key (unique in the account), its kind, its current revision, the size of its document's own file, and the build and module that made it |

**A commit** checks the manifest, then that every pack it names is held (`409 missing_packs`, each missing pack once,
sorted), that each range lies inside its pack, that the packs it names hold 256 MiB at most together
(`MAX_BUILD_BYTES`, `413 too_large`), that the account would keep no more than its stored bytes after it
(`FREE_STORED_BYTES`, 1 GiB, `403 quota_exceeded` with `used` and `limit`), and that a new file is not past the
account's 10,000. Then it puts the manifest at its revision's key only where that key holds none (of two commits of
one revision, one puts it; one left by a commit cut off before its rows is written over once a minute old), and
writes the rows as one D1 transaction that fails whole: the file's revision compared and set (`If-Match: "<n>"`
replaces only revision n, `If-None-Match: *` makes only a new file, neither replaces whichever is current; another
commit's win is `409 conflict`), the revision, and a row for each pack it names, each of which must still be held (a
pack the sweep took meanwhile is `missing_packs`). A commit that fails takes its manifest back.

**Stored bytes** are the distinct packs the account's revisions name, together: what the quota counts and `GET
/v1/account` will say. A revision no longer current is counted until the sweep takes it; a file deleted stops counting
at once. Packs no revision names are not counted, but an account holds at most one commit's worth of them past its
stored bytes (`PUT /v1/packs` refuses `quota_exceeded` beyond).

**Routes.** Every one of these is the caller's own account's; a bearer token reads and writes them, and the browser's
session cookie only the documents' reads (`src/api/common.ts`, `bearer`). An `Entry` is `{id, name, kind, bytes,
revision, created, updated, link, share, made_by}`: `bytes` is its document's own file's size, `link` its private page
(`<origin>/d/<id>`, null for a module), `share` `{id, link, revision}` or null.

| Route | Scope | Answer |
|---|---|---|
| `GET /v1/files?prefix=&kind=&cursor=&limit=` | read | `{"files": [Entry], "next"}`, by name (its UTF-8 bytes), 200 a page at most |
| `GET /v1/files/<name>` | read | `Entry`, `ETag: "<revision>"` |
| `GET /v1/files/<name>/content` | read | The document's own file of the current revision, inflated from its packs as it is sent; `Content-Disposition: attachment`, `ETag` |
| `PUT /v1/files/<name>` | build | A manifest (`Content-Length`, 16 MiB at most): `201` made or `200` a new revision, `Entry`; or a commit's refusal above, `400 bad_request` saying what is wrong with the manifest |
| `DELETE /v1/files/<name>` | build | `204`: every revision and share of it at once, its manifests with it; its packs are the sweep's |
| `POST /v1/packs/missing` | build | `{"packs": [...]}` (10,000 at most) → `{"missing": [...]}`, each once, sorted |
| `PUT /v1/packs/<pack>` | build | `201 {"pack", "bytes"}`; `400 bad_pack` for bytes of another SHA-256; `411`; `413` over `MAX_PACK_BYTES` |
| `POST /v1/uploads` | build | `{"name"}` → `{"url", "expires", "max_bytes"}`: an upload link, one use, 15 minutes, its token's SHA-256 kept in `OAUTH_KV` |
| `PUT /v1/uploads/<token>` | public | The file's raw bytes (`Content-Length`, at most `MAX_BUILD_BYTES`): compressed into one gzip member, cut into 4 MiB packs as it comes, committed as a one-file manifest (the file at its base name, named for it) as the name's next revision; `201 Entry`. `410 gone` for a used, expired or unknown token |
| `GET /v1/documents/<id>/manifest` | read, owner | The current revision's manifest, `ETag: "<revision>"`, `Cad-Revision`; `304` to an `If-None-Match` of that revision |
| `GET /v1/documents/<id>/packs/<pack>` | read, owner | A pack, `Cache-Control: private, max-age=31536000, immutable` |
| `GET /v1/documents/<id>/zip` | read, owner | The current revision's files and source as a zip |

A document another account owns, and a module, is `404` to the documents' routes.

## Shares

A share pins one revision of one document; a document has one at most. A later commit changes nothing anyone sees
until the owner shares again, which moves the share to the current revision; reading a share never changes it. A
share's revision is kept as long as it pins it.

| Route | Who | Answer |
|---|---|---|
| `POST /v1/shares` | build | `{"source": <name, id or /d/ link>, "with_source": true}` → `201` made, `200` moved: `{"id", "link": "<origin>/s/<id>", "zip": "<origin>/s/<id>.zip", "document", "revision"}`. A module is not shared (`400`) |
| `GET /v1/shares` | read | `{"shares": [{"id", "link", "document", "name", "revision", "created", "updated"}]}`, the newest first |
| `DELETE /v1/shares/<id>` | its owner's bearer, build | `204`; another account's is `404` |
| `GET /v1/shares/<id>` | public | The pinned revision's manifest, without `source` where it was shared without it; `Cache-Control: no-store`, `Cad-Revision` |
| `GET /v1/shares/<id>/packs/<pack>` | public | A pack the pinned manifest names (its source's only with the source), immutable; any other `404` |
| `GET /s/<id>.zip`, `GET /v1/shares/<id>/zip` | public | The pinned revision's files (and source) as a zip |

Public reads count in `LIMIT_PUBLIC`, by the client's address (`CF-Connecting-IP`), `429` past it.

## The zip

`src/api/zip.ts`, ported from the share service's Worker as it is: one folder named for the manifest's name made safe,
every file of `files` and `source` under it sorted by the bytes of its path, UTF-8 names, every time 1980-01-01 00:00,
a plain gzip member's deflate stream taken as the entry's data with its trailer's CRC-32 and size (any other member
inflated and stored), Zip64 where needed, made as it is read and holding two packs at most; `Content-Disposition:
attachment; filename="<name>.zip"`, `Cad-Share-Document` the document's own file. A document's, a share's and an
earlier link's zip are the share service's, byte for byte, for the same manifest and packs (tested so).

## The earlier share service's links

`src/legacy/share.ts` reads the share service's bucket (`SHARES`, `cad-shares`) as that service answered it, until
each share expires (7 days after its last commit, enforced on read: an expired share's read deletes it):
`GET`/`HEAD /<id>` (the viewer, under the service's page policy), `/<id>.zip`, `/v1/shares/<id>` (the sealed
manifest) and `/v1/shares/<id>/packs/<pack>` (a sealed pack), and `DELETE /v1/shares/<id>` with its delete or write
secret. Under `/v1/shares/<id>`, D1's `shares` is asked first: an id it holds is a share of this service; any other
goes to the earlier reader. Its uploads are over: `PUT /v1/shares/<id>[/packs/<pack>]`, whatever the id, is `410
gone`, "Sharing needs a cad.fun account now: update cad (cad update), then cad login and cad run SCRIPT.py --share,
or cad push FILE --share." Nothing here writes a share.

## The sweep

Daily (the cron trigger, `src/sweep.ts`, the Worker's `scheduled` handler):

- A revision not its file's current one, pinned by no share and made over a day ago is deleted, with its manifest:
  a page may be reading one younger.
- A pack no kept revision names, uploaded over a day ago, is deleted: its row first, in one statement that holds only
  while it is still unnamed and old, then its object, unless it was uploaded again meanwhile. A commit may be about to
  name one younger.
- Every object under `a/<account>/` of an account D1 no longer holds (an account is deleted at once in D1).
- The rows of exports made over a day ago.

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
`MAX_BUILD_BYTES` (256 MiB), `MAX_PACK_BYTES` (8 MiB). A daily cron runs the sweep. The secrets
(`GITHUB_CLIENT_ID/SECRET`, `GOOGLE_CLIENT_ID/SECRET`, `EXPORT_KEY`, `COOKIE_KEY`) are never in the file.

## Tests

`npm --prefix apps/hosted test` (and `scripts/test/test-hosted.sh`, the type check first, which CI's `hosted` job
runs) runs Vitest in workerd through `@cloudflare/vitest-plugin`: every binding local and in memory, no account,
network or container, the migrations applied before each file. Tests call the router, with their own routes or the
Worker's, and a test-only authenticator that reads `Cad-Test-Account: <account> [<scope> ...]` (`test/auth.ts`); the
Worker never reads that header. The earlier share service's links are written in the tests by that service's own
Worker (`apps/share/src/worker.mjs`) into the bucket this one reads, and every legacy answer and zip is held to the
one that service gives.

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
- The documents' and shares' pages (`/d/<id>`, `/s/<id>`), and `POST /v1/clone`.
- The machine: its image and runner, the `Account` object's queue, lease and meters, builds, reads (`inspect`,
  `snapshot`, `dfm`, `export`) and export links.
- The MCP server on `mcp.cad.fun`, its tools generated from the commands' parsers, tasks for long builds.
- The sign-in and account pages (`/signin`, `/account`), the end-to-end run under `wrangler dev`, and the deploy
  workflow.
