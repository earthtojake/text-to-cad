# The hosted service

`cad.fun` and `mcp.cad.fun`, served by one Cloudflare Worker, `cad-fun` (`apps/hosted`): accounts, the files they
keep, builds on a machine of their own, public links, and an MCP server agent apps reach over HTTP. This page holds
what is built; **Not built yet** lists what is not yet. The service on AWS that replaces the Worker, built beside it, is
the last section (**The service on AWS**).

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
| Worker | The Cloudflare Worker `cad-fun` (`apps/hosted`), always capitalised; never a worker process (the design's *worker*, which runs on the machine) |

## The Worker

**Routes.** `src/worker.ts` is one router over a table of routes: a path (`/v1/files/:name+/content`, a `:word`
one segment, a `:word+` one or more joined by `/`, each percent-decoded, none empty) and the methods it answers,
each with who may call it: anyone (`public`), any signed-in caller (`account`), only the browser signed in
(`session`), or a credential that carries a scope (`cad:read`, `cad:build`). The router answers what no route
takes: `404 not_found` for a path no route has, `405 method_not_allowed` with `Allow` for a method its route has
not (`HEAD` wherever `GET` is), `400 bad_request` for a segment that does not decode. A route that needs a caller
asks `authenticate` (`src/auth/authenticate.ts`: `(request, env) → {account, scopes, via} | null`), and answers
`401 unauthorized` (with `WWW-Authenticate: Bearer`) for none and `403 forbidden` for a credential without the
route's scope, or a bearer on a `session` route, and `403 suspended` (with the account's one line) for a bearer of an
account an operator suspended, before its handler runs; a public route that takes a caller where
one comes (a share's delete) asks the router's `who` itself, which asks once a request and takes a caller as the
router does. The session cookie is a caller only where a route takes it: on a `session` route, which takes nothing
else, and on a read (`GET`, `HEAD`) of a method marked `cookie` (a page's reads: `GET /v1/account`, the home's list
`GET /v1/documents` and the documents'). Everywhere else a caller is a bearer token's, and the cookie alone is `401`. `GET /` is the landing
page, and `GET /install` the install guide (**The front pages**, below); `GET /terms` and `GET /privacy` are the service's own Terms of Use and Privacy Policy
(its Cookie Notice a section of it), which the sign-in page and the sign-in providers' consent screens link to: their
text is `src/legal/` (`terms.ts`, `privacy.ts`), written in a small part of Markdown and filled in from one object of
facts (`facts.ts`: the operator, the contact address, and each fact not settled yet, `null`, which the documents
then leave out), rendered by `markdown.ts` as each is asked for, every heading with its anchor, and served as the
service's pages (`src/pages/legal.ts`); texttocad.dev's own terms and policy do not cover the service; `GET /acceptable-use` and `GET`/`POST /report` are the rules and the report form (**Reports
and takedowns**, below), and `/v1/admin/...` the operator's; the routes of signing in are below (`src/auth/routes.ts`), the storage routes and the
machine's are `src/api/routes.ts`'s. A
request to `MCP_ORIGIN`'s host never reaches the router: it is the MCP server's (below).

**Answers.** A refusal is `{"error": <word>, "hint": <a sentence>}` with its word's one status (`src/http.ts`,
`REFUSALS`: `bad_request` and `bad_pack` 400, `unauthorized` 401, `forbidden`, `quota_exceeded` and `suspended` 403, `not_found` 404,
`method_not_allowed` 405, `not_acceptable` 406, `conflict` and `missing_packs` 409, `gone` 410, `length_required` 411, `too_large` 413,
`rate_limited` and `busy` 429), as the share service's are; a read's own are not (**Reads**, below: the command's
words, `not_found` among them, are `400`, and `failed` is `422`). Every answer carries `X-Robots-Tag: noindex, nofollow`,
and `Cache-Control: no-store` unless it says otherwise. Only the authorization server's own endpoints (its
metadata, `/oauth/token`, `/oauth/register`) carry CORS headers, for an MCP client in a browser. A page of
its own (`src/pages/`) is plain HTML with no script, under `Content-Security-Policy: default-src 'none'` (inline
styles alone, pictures only the service's own files, `img-src 'self'`; forms post only to the service, the consent
page's excepted, whose answer goes on to the app),
`X-Frame-Options: DENY` and `Referrer-Policy: same-origin` (no referrer to another site; not `no-referrer`, under which
a browser posts a form with `Origin: null`, which the session refuses); the viewer's pages are the built client's,
under their own policy (below). Every such page has one frame (`src/pages/page.ts`): a header whose logo is the
mark, the C alone (`brand/cadfun-mark.svg`, 2rem a side), top left and leading home, then GitHub, Discord and, for
a visitor, Sign in (the sign-in page, then the dashboard) and Get started (`/#connect`, the landing page's agents);
a phone's row, too narrow for all of them, gives a visitor's two the room of GitHub and Discord, which the footer
has. The landing page's header has the mark, Sign in and Get started alone, no edge, and its Get started outlined:
the page's one filled button is the hero's. A footer links the Terms, the Privacy Policy, the acceptable use, the
install guide, GitHub and Discord; the head names the icons (`/brand/favicon.svg`, `/favicon.ico`,
`/brand/apple-touch-icon.png`).
Its style is inline, in the colours of the project's one palette (`packages/ui/src/styles/palette.css`, the viewer's and
the documentation site's), light or dark as the system is: `build.mjs` writes the palette out as
`src/pages/palette.ts`, which the frame imports, and `site.test.mjs` fails where that copy is behind it.

A page that asks one thing of a person (signing in, a code, an app's consent, a computer's sign-in, a change to
confirm) is one card instead (`src/pages/card.ts`): no header and no footer of the frame's, the logo above the card,
leading home and sized by its height alone, the card centred at 26rem at most, and under it whatever the page adds
(who is signed in and Switch account, or where abuse is reported) and the Terms, the Privacy Policy and the
acceptable use. A card has one filled button, its one obvious answer; any other is plain or quiet, and what the page
has to say (a refusal, a warning, "Signed out.") is one notice inside the card. `card.ts` also holds the buttons
and notices every page of the service wears, the account page among them. Same policy, same palette, no script.

**The front pages.** `GET /` and `GET /install` are public, and take the cookie: a browser signed in at `/` is sent
to `/home`. Each is a fragment the build renders (`site.mjs`) from components of the documentation site's
(`apps/docs/src/cad-fun/`) with React, and one stylesheet Tailwind makes from the documentation site's styles for
the classes they use, its dark theme the system's (`@media (prefers-color-scheme: dark)`).

What they say about connecting an agent is one guide, made by `apps/docs/src/cad-fun/connect-guide.ts` from
`docs/install.md`'s routes and the MCP server's address, in the shape `@cad/core/connect` gives it
(`packages/core/src/connect/`, which names no app and reads a guide back from JSON): every app, whether it is a chat
app, which adds the MCP server, or a coding agent, which takes the plugin (from its listing where it has one, else
installed by its own commands) and signs the computer in with `cad login`; the app's one action (a link that does it
or leads to where it is done, its steps, or a prompt to copy and send to the agent, which sets it up and asks for a
model); its steps; and the first thing to ask it. The landing page, the install guide and the viewer's empty home (below) show that one
guide, so they cannot say different things.

The landing page's first screen is its hero: the logo, the word CAD.FUN (`brand/cadfun-word-animated.svg`, in the
page itself), one line, and the agents as tabs (Claude, Claude Code, ChatGPT, Codex and Cursor named, every other
under Other; a narrow row names two), each showing its one action and "How to connect?", its steps as a popup over
the page. Under it are the documentation site's Features, every one, from that site's own component, each linking
its page of the documentation. `/install` is the whole guide, a part for each app at `/install#<app>`.

The pages work with no script: the tabs are radio buttons the stylesheet draws, Other's list a popover the browser
opens, "How to connect?" a link to the app's part of `/install`, and every command text to select. One script, a
file the build makes from `apps/docs/src/cad-fun/client.ts` (`site/cad-fun.<hash>.js`), adds the rest: Copy on
every command, address and prompt; the steps as a popup, closed by Escape with the keyboard back on its link;
Other's list under its tab; the Features drawing themselves in; and the logo leaning toward the pointer and building
itself again when pressed. The logo builds itself as the page loads and then keeps moving (its own animation, in
the file); a reader who prefers less motion is shown the still drawing, `brand/cadfun-word.svg`, in its place. The
page's heading says its words.

The assets hold the pages in `site/` (`landing.html`, `install.html`, `connect.json`, the guide, and
`cad-fun.<hash>.css` and `cad-fun.<hash>.js`, kept for good), the agents' pictures in `agents/` and the logo's files
in `brand/` (both kept a day), with `favicon.ico` at the root, which a browser asks for on any page. The Worker
serves a fragment inside the frame, its first two lines, the stylesheet's link and the script's, moved to the head.
What the build wrote as production's the Worker makes its own (`ours`, `src/pages/site.ts`): the MCP server's
address is `MCP_ORIGIN`'s, in text and inside a link's query, so staging's pages connect an app to staging's MCP
server; and the sign-in command is `cad login` where `ORIGIN` is cad's own remote, else `cad login <ORIGIN>`. The
policy of these two pages adds `style-src 'self'` and `script-src 'self'`: the service's own files, nothing inline
and no other origin. No other page of the service runs a script.
Without the built pages (`site/` absent) both routes answer `404`.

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
| A revision's pieces | `a/<account>/m/<file>/<revision>.pieces` in R2, its index (below); a `revision_packs` row a pack it names, as its manifest's |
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

**A revision's pieces** are what a page reads of its `.xbf` instead of deriving it: the document's structure and its
parts' meshes, by the names a page asks for them by. Each is of what made it, by what decides its bytes: a structure
of its `structurer` (cad's `kept.structurer_folder()`: the structure's number, `mesh_format.STRUCTURE`, OCCT and the
tessellation, which libcad's library and its module make alike), a mesh of its `mesher` (cad's
`kept.mesher_folder("native")`, the same name the local viewer keeps its meshes under: its mesher, cad's mesh format,
OCCT and the tessellation), which a page of any module of the same numbers reads alike, whatever module the build was
made beside. Only a build makes them (**Builds**): its machine makes them of each `.xbf` it kept, from
the file's own bytes in a fresh process, never from what the run left in its cache, and the Worker commits them with
the revision. They are the account's claim about its own document, as its files are: the run's script is the same
user on the machine as that process, and could change what it says. So the Worker relies on none being true: it
checks each as it keeps it and as it reads it (**Pieces, read**), never inflates one, and keeps it for that account's
revision alone (no other account's build or read reaches it), and the page checks what it reads as it checks its core's
answers. A false one still costs the pieces read beside it: its member, joined in one gzip stream with theirs, can make
the whole answer fail to inflate, and the page then derives every piece of that read, of the account's own document. Their index (`cad-pieces/1`, `src/api/manifest.ts`'s `checkPieces`) is `{"format", "structurer",
"mesher", "document", "pieces": {"structure": {<id>: <file entry>}, "mesh": {...}}}`: `document` is the SHA-256 of the
document's file they were made of, and each piece is kept as a manifest's file is, its own bytes' SHA-256 and length
and the ranges of the account's packs its gzip member lies in. They count in the account's stored bytes as its
manifest's packs do. A commit keeps them only where their index is of its shape, of the revision's own document, each
pack held and each range inside it, and the account within its stored bytes with them; else the revision is committed
without them: pieces never fail a commit (a pack only they name, swept between the commit's checks and its rows, is
the revision committed once more without them). An index holds 5,000 pieces at most (`PIECES_MOST`: some seven times the hypercar's 694 meshes, its JSON some 1 MiB, so the indexes parsed at once in one isolate stay far inside its memory), each 32 MiB at
most (`PIECE_KINDS`: some eight times the largest measured, the hypercar's 706 parts, its largest mesh 4.0 MiB and its
structure 1.8 MiB, the robot arm's largest mesh 0.5 MiB; a longer one the page derives), and each member between the
shortest a gzip member is and the longest deflate makes of its bytes (`MEMBER_LEAST`, `memberMost`). A revision without them is read as ever: the page derives what it reads.

**Stored bytes** are the distinct packs the account's revisions name, together (`HostedStorage.storedBytes`): what
the quota counts and `GET /v1/account` says. A revision no longer current is counted until the sweep takes it; a file
deleted stops counting at once. Packs no revision names are not counted, but every pack an account holds, named or
not, comes to at most its stored-bytes limit and one commit's worth more (`FREE_STORED_BYTES` + `MAX_BUILD_BYTES`;
`PUT /v1/packs` refuses `quota_exceeded` beyond).

**Routes.** Every one of these is the caller's own account's; a bearer token reads and writes them, and the browser's
session cookie only the documents' reads (their methods marked `cookie`). An `Entry` is `{id, name, kind, bytes,
revision, created, updated, link, share, made_by}`: `bytes` is its document's own file's size, `link` its private page
(`<origin>/p/<id>`, null for a module), `share` `{id, link, revision}` or null.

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
| `PUT /v1/uploads/<token>` | public | The file's raw bytes (`Content-Length`, at most `MAX_BUILD_BYTES`): compressed into one gzip member, cut into 4 MiB packs as it comes, committed as a one-file manifest (the file at its base name, named for it) as the name's next revision; `201 Entry`. `410 gone` for a used, expired or unknown token, or one whose account was deleted |
| `GET /v1/documents?cursor=&limit=` | read | `{"documents": [Entry], "next"}`: the account's documents (its files but its modules), the last changed first (`updated`, then `id`), 200 a page at most; `next` is the last one's place, which a cursor goes on from |
| `GET /v1/documents/<id>/manifest` | read, owner | The current revision's manifest, `ETag: "<revision>"`, `Cad-Revision`, and the file's name (`Cad-File-Name`, percent-encoded UTF-8); `304` to an `If-None-Match` of that revision |
| `GET /v1/documents/<id>/packs/<pack>` | read, owner | A pack, `Cache-Control: private, max-age=31536000, immutable` |
| `GET /v1/documents/<id>/zip` | read, owner | The current revision's files and source as a zip |
| `GET /v1/documents/<id>/pieces?revision=&producer=&kind=&id=...` | read, owner | A revision's pieces (its current one by default), as **Pieces, read** says |

A document another account owns, and a module, is `404` to the documents' routes.

## Shares

A share pins one revision of one document; a document has one at most. A later commit changes nothing anyone sees
until the owner shares again, which moves the share to the current revision; reading a share never changes it. A
share's revision is kept as long as it pins it.

| Route | Who | Answer |
|---|---|---|
| `POST /v1/shares` | build | `{"source": <name, link, or the id a push answered, as cad push sends it>, "with_source": true}` → `201` made, `200` moved: `{"id", "link": "<origin>/p/<id>", "zip": "<origin>/p/<id>.zip", "document", "revision"}`. A module is not shared (`400`) |
| `GET /v1/shares` | read | `{"shares": [{"id", "link", "document", "name", "revision", "created", "updated"}]}`, the newest first |
| `DELETE /v1/shares/<id>` | its owner's bearer, build | `204`; another account's is `404` |
| `GET /v1/shares/<id>` | public | The pinned revision's manifest, without `source` where it was shared without it; `Cache-Control: no-store`, `Cad-Revision` |
| `GET /v1/shares/<id>/packs/<pack>` | public | A pack the pinned manifest names (its source's only with the source), immutable; any other `404` |
| `GET /p/<id>.zip`, `GET /v1/shares/<id>/zip` | public | The pinned revision's files (and source) as a zip |
| `GET /v1/shares/<id>/pieces?revision=&producer=&kind=&id=...` | public | The pinned revision's pieces (`revision`, where given, must be it: else `404`), as **Pieces, read** says |

A share that is down -- taken down by an operator, or its owner's account suspended -- answers `410 gone`, "This share
is no longer available.", to every public read (and to a clone, a read on a machine, and its page),
whatever took it down (**Reports and takedowns**). Public reads count in
`LIMIT_PUBLIC`, by the client (**Signing in, sessions and tokens**), `429` past it; a share's pieces in a count of
their own, by the same limit (**Pieces, read**). A share's reads
through the MCP server's `cad_http` (below) count in `LIMIT_ACCOUNT` instead, by the reading account, and not in
`LIMIT_PUBLIC`: the share routes choose by the caller such a read carries (`readLimited`, `src/api/shares.ts`).

**Pieces, read** (`src/api/pieces.ts`). A page asks a revision's pieces as it asks the local viewer's store
(`/api/derived`, docs/design/wire-format.md), through the one client of both (`@cad/core`'s `createDerivedClient`),
and both servers are held to one table (`packages/core/src/lib/xbf/derived-wire.json`): `producer`, the page's module,
which must be the one this release serves (the Worker knows the numbers of its own page's module alone, so a page of
an earlier deploy, refused `409`, derives what it reads); `kind`, `structure`, `mesh`, `fact` or `elements` (a fact and a part's element table are never held);
up to 256 names. A structure is found where the index's `structurer` is the one this release's machine makes
structures by, a mesh where its `mesher` is the one it meshes by (`builder/pieces.generated.json`), whatever module
it was made beside: a page of this deploy reads a revision an earlier deploy built while the numbers are the same. The
page reads a structure as it reads its core's (its prototypes, each its index and key, and its instances, every
placement finite numbers); one that does not read it derives, never failing the read, and one its core's own does not
confirm, where the core is open to mesh, it reads again by the core's (`docs/design/mesh.md`). The answer is
per name four bytes, little-endian, of the piece's length (`0xFFFFFFFF`: none held; `0xFFFFFFFE`: left for the next
read), then its bytes; a piece that would take the answer past 4 MiB, its lengths among them, is left for the next
read with every name after it, the first but, so that an answer is one `cad_http` reply unless one piece is longer.
Nothing relies on a piece's bytes, and none is held whole: a member is read from its packs a range at a time (up to
1 MiB a range; a short range read with what follows it in its pack, 256 KiB, held for the next) and goes into the
answer as it comes. A piece is answered NONE where its member is longer than deflate makes of the bytes it says
(`memberMost`, so that no member inflates to more than it says), shorter than a member, past its kind's most, or where
its header, its last block or its size (ISIZE) is not as said; a name asked twice in one read is answered once, NONE
the second time. A read from `cad_http` (below) answers one reply at most: a piece longer than one reply is NONE,
which the page derives (the hypercar's largest mesh is), and the pieces past that reply are left for the next read. A
share's pieces count apart from its other reads (`pieces/<client>` in the same limit), so a page's many reads of them
never hold up its manifest and packs.
`409` for a page of another module than this release's, `404` where the revision has none this page reads, `400` for a
kind that is none or too many names, `406` (`not_acceptable`) for a client that takes no gzip, `Cache-Control: no-store`. The answer is one gzip stream made of the pieces'
members as they are kept, never compressed again: a member's deflate blocks end on a byte (the machine makes them so),
so its blocks, cut of its header, last block and trailer, follow one another in one deflate stream, the lengths
between them in stored blocks, and its CRC-32 is the members' trailers' combined. It is sent `Content-Encoding: gzip`,
one gzip member, which every browser inflates as it reads it; `cad_http` hands the page that gzip as it is, never
inflating it. The Worker never inflates a member, whose bytes are the account's claim (an inflater holds all it makes
of one write before any of it is read, so one member could take the isolate's memory): a client that takes no gzip is
refused. Every client it has takes gzip: a browser always asks with it, and `cad_http` does.
The page reads an answer as it arrives and 256 MiB of it at most (`createDerivedClient`): a piece past that is none,
as is each after it, and is derived. A revision's index is read once a minute an isolate at most, and the indexes an
isolate holds come to 8 MiB at most.

**A share cloned** (`src/api/clone.ts`): `POST /v1/clone {"link": "<origin>/p/<id>", "folder"?}` (build) copies the
share's revision into the caller's account under `folder` (the manifest's name by default): its document at its
file's path under the folder, its manifest as shared (without `source` where it was shared without it), and where it
was shared with its source each file of the source on its own, a module or a document, at its path under the folder.
The packs are copied from the owner's in the service; a name taken is `409 conflict` (naming it) before anything is
made. `201 {"folder", "files": [Entry], "modules": [{"name", "code"}], "left_out"}`: each module's text, 200,000
characters at most (cut short, it says `"truncated": true`), so an agent can edit it and build it. A document of one's
own is not cloned here: its link is no share's, `404` as any other, whose hint says a document of one's own is copied by building it again.

## The zip

`src/api/zip.ts`, ported from the share service's Worker as it is: one folder named for the manifest's name made safe,
every file of `files` and `source` under it sorted by the bytes of its path, UTF-8 names, every time 1980-01-01 00:00,
a plain gzip member's deflate stream taken as the entry's data with its trailer's CRC-32 and size (any other member
inflated and stored), Zip64 where needed, made as it is read and holding two packs at most; `Content-Disposition:
attachment; filename="<name>.zip"`, `Cad-Share-Document` the document's own file. A document's and a share's
zip are the share service's, byte for byte, for the same manifest and packs (tested so).

## The home

*The Worker's viewer pages, this section and the next, are what it served; the page that read them (`apps/web`'s
hosted entry, `openHosted`) is gone: `apps/web` is now one page over the local wire, which the service on AWS serves
(**The service on AWS**, **The viewer's page**). The Worker's `/home` and `/p/<id>` show nothing until it is
removed.*

`GET /home` is the account's home, the page a browser signed in lands on: the viewer's built client as a document's
page serves it (below), under the same policy, its head marked `<meta name="cad-page" content="home">` after its base,
since the viewer serves its own page at any path of one segment and tells the home by the mark. A browser with no
session (a bearer token is no browser) is sent to `/signin?next=/home`.

The page (`apps/web`, `HostedApp.tsx`) is the viewer's own home and sidebar over the account (`host/hostedHome.js`), set
flat by its options, its navbar's logo the service's small mark (`brand/cadfun-mark-small.svg`, the host's `mark`) and
its icon the service's (`brand/favicon.svg`), as on a document's and a share's page: one place, Models, of every document `GET /v1/documents` lists (its first page, the newest 200,
said cut where more follow), the last changed first, each a card or a row by its name, its kind and when it last
changed, and a format's glyph for a picture (the service keeps none); no Starred, no projects and no star. The list is
asked again every 30 s while the page is seen and at once when it is seen again. A card opens the document's page
(`/p/<id>`), a page load; Search looks through the same list. A document's ⋯ adds what the account's page does to it:
Copy share link and Stop sharing… where it is shared, and Delete…, each change asked first in a dialog and posted
as `/account`'s own forms (`delete-share`, `delete-file`) from the page's origin, after which the list is read again.
Making a share stays a computer's (`POST /v1/shares`, a bearer's).

With nothing in the account, the home is a Get started screen in the list's place (`GetStarted.tsx`, the host's
`welcome`), with no Models heading, no search and no sort or view controls: the logo, the agents as the landing
page's tabs, and for the chosen one what to do, from the same guide (read by `@cad/core/connect`), which the page carries
as data (`<script type="application/json" id="cad-connect">`, the Worker's own addresses in it; the policy runs
none of it). A chat app has two steps: connect it (its one action, and "How to connect?", its steps in a dialog),
then ask it for a model, a prompt to copy and, where the app takes one in its address, a link to a new chat with it.
A coding agent has one: a prompt to copy and send, which sets the agent up where it is not and asks for the model.
The list is still read every 30 s: the first model's arrival puts the list in the screen's place, with no reload.
A deploy with no front pages gives no guide, and the home then says how an agent reaches it in a few lines and links
`/install` and `/account`.

The panel's foot, on the home and on a document's page, has the account beside Settings: its initial, and a menu of
who is signed in (`GET /v1/account`'s name and email), this month's machine time and stored bytes against the plan's
limits, the account's page (`/account`) and Sign out, which posts `/signout` from the page's origin and goes to the
sign-in page. The viewer's pages send no referrer, under which a browser sends a script's `POST` with `Origin: null`;
the page's posts set the referrer policy `same-origin`, so their `Origin` is the service's own and the session answers
them as it answers the account page's forms. A share's page has no foot and no account.

## The pages of a document and a share

`src/pages/viewer.ts` serves the viewer's built client (`ASSETS`, its `index.html`) at one path, `GET /p/<id>`, for
what the id is (`idPage`): a share's id, the share's page, for anyone, the session never read (`/p/<id>.zip` stays
the share's zip); else, for the browser signed in to the account that holds a document of that id (its session's
cookie, read only here: a bearer token is no browser), the document's page. Any other answers one page of the
service's own, `404` "Nothing is here": an id that is neither, a document of another account's, and any document's
id asked by a browser signed in to none answer alike, so the page never says a private document exists; to a browser
signed in to none it carries the link to sign in, `/signin?next=/p/<id>`, which comes back. Each page of the viewer
is marked in its head, after its base, as what it is (`<meta name="cad-page" content="document">`,
`content="share"`), as the home is: an engine serves its own page of a document at `/p/<id>` too, and marks none, so
the client takes a page for the service's, and of which kind, by its mark, never by its address or the form of an
id. A share's page carries more: a share that is down answers a plain page of the service's own, `410`, saying it is
no longer available; and every other carries the link that reports it, `/report?share=/p/<id>`, written last in the
body as a small fixed link with an inline stylesheet of its own (the policy takes inline styles), so the viewer's
client knows nothing of it. It wears the viewer's palette, light or dark as the viewer is, and stands where nothing of
the viewer does: the view's bottom-right corner in a window 720px wide or more (Quick Edit's bar, at most 560px, is
centred); in a narrower one, whose bottom is Quick Edit's, the view's top-right under the navbar, with the viewer's
corner control lowered clear of it by `--cad-viewport-corner-top`, the viewer's variable for a host's control there.
The viewer's dialogs and a phone's sheet come over it. Each
page gets `<base href="/">` first in its head, as the build's asset URLs are relative and the page is two segments
deep, and runs under the earlier share service's page policy (`default-src 'self'`, `script-src 'self'
'wasm-unsafe-eval'` and each inline script by its hash, `connect-src 'self' data: blob:`, `frame-ancestors 'none'`,
...) with `base-uri 'self'` in place of `'none'`; `Cache-Control: no-cache`. A page of `/p/<id>` the session's
cookie chose, a document's or its not-found page, is `Cache-Control: private` with `Vary: Cookie` besides.

The page (`apps/web`, `main.tsx`; its reader is `@cad/core`'s `openHosted`) reads a revision as a share is read now:
the manifest (`GET /v1/documents/<id>/manifest` with the session's cookie, or `GET /v1/shares/<id>` with none), then
the packs of the document's own file (`.../packs/<pack>`, which the browser keeps: a pack is immutable), then the
document from its files as files in hand are read. A document's page follows rebuilds: while it is visible it asks for
the manifest every 3 s with `If-None-Match: "<revision>"` (`304` while current), and once as soon as it is seen again;
a new revision is read behind the one on screen and replaces it when it is drawn. A share's page shows its pinned
revision and never asks again. The files a later revision names unchanged are never fetched again: they are read
through the page's memory of files by their SHA-256.

## The sweep

Daily (the cron trigger, `src/sweep.ts`, the Worker's `scheduled` handler):

- A revision not its file's current one, pinned by no share and made over a day ago is deleted, with its manifest
  and its pieces' index: a page may be reading one younger. The packs only its pieces named go as any other below.
- A pack no kept revision names, uploaded over a day ago, is deleted: its row first, in one statement that holds only
  while it is still unnamed and old, then its object, unless it was uploaded again meanwhile. A commit may be about to
  name one younger.
- Every object under `a/<account>/` of an account D1 no longer holds (an account is deleted at once in D1).
- The rows of exports made over a day ago.
- Sessions past their expiry, at once: an expired session answers nothing, and no row points at one. A session
  signed out of is deleted then. Email codes and the counters of signing in (an hour's or a day's), past theirs, at once too.
- Personal tokens 30 days past their expiry: until then `/account` still lists one, with the day it ended, so a
  person sees why a CI job stopped signing in. A revoked token is deleted as it is revoked.
- The authorization server's grants that expired (30 days after a refresh token's last use) or whose client is gone
  (a registered client lapses after 90 days), each revoked with its tokens, and its tokens whose grant is gone: the
  provider's own purge, 500 grant and 500 token keys a sweep at most (each one a read of KV, a Worker's calls being
  bounded), where it stopped kept in KV (`sweep:grants`) for the next sweep to go on from.
- Reports resolved over a year ago, and operators' actions made over a year ago. An open report stays until it is
  resolved; a takedown, which holds no personal data, stays for good, so a share stays down.

Each step is bounded (a statement deletes 1,000 rows at most, the purge checks its keys) and holds when it is run twice
or cut off: what it deletes is what no longer answers, decided in the statement that deletes it. KV expires the rest
of what it keeps by itself, at its own time, and nothing of it is swept: device flows (5 minutes past their 10, so a
late ask is told it expired), the user codes that point at them and what each said of its computer (their 10 minutes
alone), sign-in round trips, upload links,
used refresh tokens' marks, and the provider's grants and access tokens (KV's expiry is each one's own; the purge
takes those whose expiry KV holds later than the grant's, or never, and the grants of a client gone).

## Reports and takedowns

Anyone can report a share, and an operator acts on reports; the rules are the page `GET /acceptable-use`
(`src/pages/rules.ts`, linked from the sign-in, account and report pages), which also says how to report, how to
contest a removal, what a copyright notice must hold, and that apparent CSAM is reported to NCMEC. The address for
all of it is `contact@cad.fun` (`ABUSE_ADDRESS`, `src/abuse.ts`). Who operates the service, and its postal address,
are the Terms' and the Privacy Policy's facts (`FACTS`, `src/legal/facts.ts`), read from there; the one fact of this
page alone, a registered copyright agent, is `OWNER_FACTS` in `rules.ts`. The address and the agent are each left off
the page while null. The operator's procedure is [apps/hosted/ABUSE.md](../../apps/hosted/ABUSE.md).
`migrations/0002_abuse.sql` adds the tables.

**The report form** (`src/pages/report.ts`): `GET /report?share=<link or path>` is the form, the share's link filled
in; `POST /report` takes `share` (a share's link or its id), `reason` (one of `illegal`, `copyright`,
`malware`, `harassment`, `other`), `details` (1 to 4,000 characters) and an optional `contact` (an email address).
No sign-in. It is taken only with the service's own `Origin` (`403` otherwise), counts in `LIMIT_PUBLIC` by client,
is refused (`429`, naming the abuse address) past 10 reports of one share in a day or 1,000 of all, and names a share
this service holds or took down (`400` otherwise, saying what to change, the form filled
again). It keeps a `reports` row (the share's id, the reason, the words, the contact or null, the time, `state` open)
and nothing of where it came from, and answers a page with the report's id as its reference. The form says what is
kept.

**Down.** A share is down where `takedowns` holds its id, or its owner's account is suspended (`shareDown`); every
public read of it, its page, a clone and a machine's read answer `410` (**Shares**). A takedown row holds the
share's id, its owner then, its file and its document's own file's SHA-256; it has no foreign key, so it outlasts
the share, the file and the account. `POST /v1/shares` refuses (`403 forbidden`, naming the abuse address) a
document whose file was taken down, at any revision, or whose current revision's document is the same bytes as one
taken down, whoever's: a takedown is not undone by sharing again, nor by pushing the file again under another name.
Its share's row and pinned revision are kept, so a restore brings it back.

**Suspended.** `accounts.suspended` (when) and `suspended_reason` (the one line it is told). The account's sessions
sign in nothing (`sessionAccount`), a sign-in ends on a `403` page with "This account is suspended: <reason>. To
contest it, write to contact@cad.fun." and no session, its bearer tokens are refused `403 suspended` with that line
(the router; no handler sees such a caller, and a public route's `who` gets none), the MCP server takes none of its
tokens (`401`), an upload link it made is refused, and every share of it is down. Nothing is deleted or revoked:
lifting the suspension restores all of it.

**The operator's routes** (`src/api/admin.ts`), each under `/v1/admin/` and answering only `Authorization: Bearer
<ADMIN_TOKEN>`, the Worker's secret, compared as SHA-256 digests in constant time, from a client within
`LIMIT_ADMIN` (60 a minute). One route takes every method there, so that anything else -- no key set, none given,
another, a client past its limit, a method or path no operation has -- is the router's own `404`, alike, and the check
does the same work (the limiter, both digests, their comparison) whether a key is set or not:

| Route | Answer |
|---|---|
| `GET reports?state=open\|resolved\|all` | `{"reports": [...]}`, the oldest first, 500 at most |
| `GET reports/<id>` | `{"report", "share", "actions"}`: the share as below |
| `POST reports/<id>/resolve` | `{"resolution"}`: the report resolved, with what was done |
| `GET shares/<id>` | Its kind (`share`, `gone`), owner, document, takedown, reports and actions |
| `GET shares/<id>/zip` | The pinned files (and source, where shared with it), taken down or not |
| `POST shares/<id>/takedown` | `{"report"?, "note"?}`: down for good |
| `POST shares/<id>/restore` | `{"report"?, "note"?}`: the takedown lifted |
| `GET accounts/<id>` | The account, its suspension, its shares and actions |
| `POST accounts/<id>/suspend` | `{"reason", "report"?, "note"?}`: the reason one line of 200 characters at most |
| `POST accounts/<id>/unsuspend` | `{"report"?, "note"?}` |

Every change is a row of `actions`: what (`takedown`, `restore`, `suspend`, `unsuspend`, `resolve`), when, the share
or account, the report, the note.

## The machine

An account's builds and reads run on its machine: one container, the `Builder` (`apps/hosted/builder/`), that holds no
credential and reaches no network. Its image (`Dockerfile`) is Python 3.14 with cad's wheel of the commit for Linux
x86_64 and the integrations a build and a read use (`cad[build123d,trimesh]`), the runner, the manifest of the module
the Worker's page reads documents with (`/opt/cad/libcad-manifest.json`, put beside the Dockerfile by the deploy, the
same file the Worker serves at `/libcad/manifest.json`), what names the meshes and structures its wheel makes
(`/opt/cad/pieces.generated.json`, `{"meshed_by", "mesher", "structured_by", "structurer"}`, written by
`scripts/generated/regenerate.py` from cad's `kept.pieces_json` and committed: the Worker reads the same file), an unprivileged user, the working folder `/work`
and the library's cache `/cache` on the instance's disk (kept while the machine is awake), and `/etc/nsswitch.conf`
resolving names from the hosts file alone, so a lookup fails at once. The wheel is put beside the Dockerfile, in
`wheels/`, by the deploy.

**The runner** (`runner.py`, the standard library alone) listens on port 8080 and runs one request at a time (a
second is `409 busy`). Each request is a tar, `request.json` first, then each file to place at `in/<name>`; each
answer a tar, `report.json` first, then each file it keeps at `out/<name>`.

| Route | Request | Answer |
|---|---|---|
| `GET /health` | | `{"ok": true, "busy"}` |
| `POST /run` | `{"module", "seconds", "max_bytes", "pieces"?: {"held", "max_bytes"}}` and the files | The module run as `cad run <name>` runs it, in the image's one environment (`python -P -m cad._internal.program <name>`), in the working folder emptied and holding the files placed alone. `report.json`: `exit`, `seconds`, `warm`, each model's report (`model`, `ok`, `state` `built`, `cached` or `failed`, its run `line`, `summary`, `delta`, `xbf`, the `files` it wrote, the `sources` its build record names, its `notice`, the one line saying its file was written outside the working folder (an absolute path, or one that climbs out with `..`) and is not kept, and its `error`: message, type, frames and the kernel's call), the `outputs` (each file of a document's kind the run wrote or changed, by digest against what was placed), `left_out` (any other file, by name), the last 20,000 characters of `stdout` and `stderr`, `error` (`timeout`, `cancelled`, `failed`, `too_large`) and the files a failed run's words name that were not placed (`missing`); where the request asks and the image names its page's module, `pieces` (below), each piece's member at `pieces/<n>` after the outputs |
| `POST /verb` | `{"argv", "seconds", "max_bytes"}` and the files | `cad ARGV` (`inspect`, `snapshot`, `dfm` or `export` alone) in the working folder: `exit`, `seconds`, `stdout`, `stderr`, its `json`, `outputs` (every file it wrote or changed), `error` |
| `POST /stop` | | The run going stopped: `{"stopped"}` |

The models' reports are read from the library's sink, never from the run's output: a program's call writes each,
as a JSON line, to the file `CAD_REPORTS` names (`cad._engine.said.sink`). A module's PEP 723 header that asks
for any package but cad is refused before anything runs, in one line: the machine installs nothing. The answers
name every file by its name, never by the working folder's place. A run stops past `seconds`, and at `/stop`:
SIGTERM to its program and to every process any run started (each carries the runner's mark in its environment, so
the engine's workers and readers go too, the warm ones with them), SIGKILL 5 s later. Documents past `max_bytes`
together are refused whole (`too_large`), none sent; a stopped run sends none. The image sets a run's processes to
512 and its files to 2 GiB each.

A build's pieces (`report.json`'s `pieces`: `{"producer", "mesher", "structurer", "documents": [{"name", "sha256", "complete",
"pieces": [{"kind", "id", "entry", "bytes", "sha256", "stored"} | {"kind", "id", "held": true}]}]}`) are made after
the run, of each `.xbf` it kept, in a fresh process (`cad._internal.pieces`, started isolated: `python -I`, its home
the image's empty `/opt/cad/home`, made untraceable before it imports cad, though not from its start: between its
exec and that, while the interpreter starts, a process of the same user can open its input and output through
`/proc/<pid>/fd`, so one the script left can rewrite the file's copy or write on its output in its place), given on its input a copy of the file
whose SHA-256 is the one the report gives it (read through no symbolic link) and saying each piece with its member on
its output, which the runner keeps in a file of its own that has no name: the document's structure and its parts'
meshes as a page names and reads them (`cad._engine.giving.page_pieces`), each one gzip member whose deflate blocks
end on a byte. The runner, untraceable from its own start, writes its answer in a file that has no name, and reads the
process's output only within its seconds, whoever else holds that pipe. None of this makes them more
than the account's claim (**Files**): the script runs as the same user, and a process it leaves can act as that
user. A mesh the request names `held` (one the module's documents' last
revisions hold, meshed alike) is named, not made. A document whose pieces' process names its meshes or its structure
otherwise than the image's `pieces.generated.json` has none (a checkout's names its own library's, which no image
names). They take what
is left of the run's seconds since its request began to come, less 10 s kept for its answer, 60 s at most, and a
document whose members would pass what is left of `max_bytes` has none; a run stopped meanwhile is `cancelled`.
Anything that goes wrong making them, or writing them in the answer (a disk the run filled: the answer is then
written in memory, without them), drops them, never the build.

The runner is the container's PID 1 (no init: it is the one process the image starts), and PID 1 receives only the
signals it handles, so it handles the machine's stop itself. At SIGTERM (or SIGINT) it takes no new request, stops the
run going as `/stop` does, ends every process any run started (the engine's warm workers where no run is going), answers
the run's request `503 stopping` (`{"error": "stopping"}`, never a report: its caller did not cancel it), closes its
port and exits 0, within the 5 s grace and the answer's own time. The image needs no `STOPSIGNAL`: SIGTERM is the
default, and the one the platform sends.

**The `Builder` object** (`src/objects/builder.ts`) is the container's Durable Object, one an account (named
`<account>:0`): `standard-1`, `enableInternet: false`, asleep 90 s after its last request ends (`sleepAfter`; a
request in flight keeps it awake). It is put to sleep with SIGTERM, and the runner exits at once, so the machine, and
the time it is paid for, ends then. A run going when the machine is stopped all the same (a deploy's new image, the
platform moving it) is answered `503 stopping`, or its connection lost, and the account's object fails it `machine`
as any answer not the runner's (below): the build is sent again by its caller. The Worker
speaks to it in tars (`src/tar.ts`: ustar, a pax header for a long or non-ASCII name, written as a stream of a
length known before it starts, read as it comes) and never sends it two requests at once: the account's object
holds its lease.

## Builds and reads

**The `Account` object** (`src/objects/account.ts`), one an account, is its machine's queue, lease and meter, over
RPC from the Worker:

- **The queue**: builds and reads, first in first out, one running at a time, 8 waiting behind it at most; one
  more is `429 busy` (`Retry-After: 30`). A job is kept in the object's SQLite as it waits. A build's row in D1
  (`builds`) is its state as anyone reads it (`queued`, `running`, `done`, `failed`, `cancelled`), and its result
  once it ends; the object writes it. A submit the object already holds, or ran, is answered its state and queues
  nothing, so the Worker sends one again where its answer was lost (once). A build running when the object starts
  again (a deploy) fails `machine`; the reads, whose callers went with it, are dropped; the builds waiting go on.
- **The cap**: the runner stops a run past its `BUILD_SECONDS` itself; a machine whose answer has not begun 15 s
  later is destroyed and its run fails `timeout`. A build cancelled while it waits leaves the queue; one running is
  stopped by its runner (`/stop`), and its machine destroyed where the runner does not answer within 10 s.
- **The meter**: the machine is awake from the first run that finds it asleep to `IDLE_SECONDS` after the last
  run's end (or its destruction), and that time is added to `usage`, a row a calendar month (UTC), at each run's
  end and at its sleep (the object's alarm). What the month has used is that row and the time awake not yet added
  (from the month's start at the earliest), counted as it is asked and written nowhere: the quota's check and
  `GET /v1/account` both ask the object. Past `FREE_BUILDER_SECONDS` a month, new builds and reads are `403
  quota_exceeded` (`used`, `limit`); one waiting fails `quota_exceeded` when its turn comes; one running finishes.

**Builds** (`src/api/builds.ts`, `src/objects/runs.ts`):

| Route | What |
|---|---|
| `POST /v1/builds?wait=S` | `{"name", "code"?, "inputs"?}`: the code committed as the module's next revision (none: its current one runs), queued with up to 64 of the account's files as its inputs (no module among them). `202 {"build", "state"}`, or `200` and its result where it ends within S seconds (200 at most). `cad:build`, 30 a minute an account |
| `GET /v1/builds/<id>?wait=S` | Its result, or its state so far |
| `DELETE /v1/builds/<id>` | `202 {"build", "state": "cancelled"}`; `409 conflict` for one that has ended |
| `GET /v1/builds?limit=` | The account's builds, the newest first, 50 at most |

A build places the module, its inputs and every document the module's last build wrote, each at its name, and runs the
module. Where the Worker serves a page (its view core's `libcad/manifest.json`), it asks the machine for each `.xbf`'s
pieces, naming the meshes held already (`held`: those of the module's documents' last
revisions whose `mesher` is the Worker's, 5,000 at most) and the most bytes their members come to (`max_bytes`:
`MAX_PIECES_BYTES`, 256 MiB, or what the account's stored bytes leave, if less; none asked where they leave none); it
keeps a document's pieces only where its report's meshes are of the Worker's `mesher` (its structure only where of the
Worker's `structurer`), each piece's member sent as said and of its form (a piece past its kind's most, or its member longer
than its bytes make, left out alone; a member sent twice packed once), within the build's most, and packs the members
as they come into the account's packs, back to back, never compressed again; a mesh held is the last revision's
entry, its pack named by the new revision too. Held meshes are never made again, so the account's claim about one
stands while its name, which its geometry decides, does; no account's held meshes are another's. A document's pieces are committed with its revision (**Files**), and left out, never the build, where anything of
them is not so. Each document it wrote or changed is committed as its file's next revision, made by the build: a
model's `.xbf` with its `source`, the module and each placed file its build record names. A module that raised keeps
what it wrote before; a run stopped (`timeout`, `cancelled`) or past its bytes (`too_large`) keeps nothing, nor one
past the account's stored bytes (`quota_exceeded`). A file whose name is not a name is in `left_out`; a model whose
own document (its `.xbf`) was written outside the project has no `document`, and its `notice` says so; a file derived
from a kept `.xbf` written there is not kept and not said. A failed run's words that name a file of the account not
given as an input say to name it in `inputs`. The result is `{"build", "state", "name", "revision", "seconds", "warm",
"exit", "models", "files", "left_out", "stdout", "stderr", "error"}`, each file (`name`, `kind`, `revision`, `link`)
and each model's report with its `document` (`name`, `revision`, `link`) named by its path in the account and its
link, never a bare id.

**Reads** (`src/api/verbs.ts`): `POST /v1/inspect`, `/v1/snapshot`, `/v1/dfm` and `/v1/export` (`cad:read`), each
with its tool's input as the hosted server offers it (`src/mcp/tools.generated.json`), run in the account's queue
and within the cap, the document placed at its name: any share's revision by its link, `<origin>/p/<id>` (placed at
its base name), or the caller's own by its path in the account (`parts/bracket.xbf`) or its link of the same form;
a bare id names none, refused `404` saying the two forms. A module is no document. The answer is the command's JSON;
its own refusals (`wrong_type`, `invalid_argument`, `not_found`, `usage`) are `400` with their word, anything else
it fails `422 failed`. A snapshot answers `{"report", "images": [{"name", "png"}]}` (base64, 8 pictures of 4 MiB at
most); an export, `{"download": {"url", "expires", "name", "format", "bytes", "sha256"}, "said"}`.

**Export links** (`src/api/exports.ts`): the exported file is kept at `x/<export>/<name>` in R2, its row in
`exports`; the link is `<origin>/x/<export>/<name>?e=<unix seconds>&s=<hex>`, `s` the HMAC-SHA256 under
`EXPORT_KEY` of `<export>\n<name>\n<e>`, valid an hour. `GET` it with no caller: the file as an attachment
(`Cache-Control: private, no-store`); `403 forbidden` for a signature that does not hold, `410 gone` past its hour,
once the file is gone, or while its owner's account is suspended.

## Signing in, sessions and tokens

`src/auth/` and `src/pages/`. Every secret the service hands out (a session, a code, a token) is random and kept
only as its SHA-256.

**Signing in.** `GET /signin[?next=<path>]` offers GitHub (`/signin/github`, its OAuth app's web flow, scope
`read:user user:email`, the primary verified address), Google (`/signin/google`, OpenID Connect's code flow with
PKCE and a nonce; the ID token's issuer, audience, expiry, nonce and `email_verified` are checked) and an email code
(`POST /signin/email {email}` mails an 8-digit code from `login@cad.fun` through `MAIL`, good for 10 minutes and 5
tries; `POST /signin/email/verify {code}`; below). The page is one card (`src/pages/signin.ts`): "Continue with
GitHub" and "Continue with Google", each a full-width button in its provider's colours and shown only where its
client id is set, a rule, then a labelled Email field and "Email me a code" (the card's filled button where no
provider is set up), and a line that continuing agrees to the Terms (`/terms`) and acknowledges the Privacy Policy
(`/privacy`), with no box to tick. A refusal is the card's one notice. A
round trip through GitHub or Google is bound to the browser that started it: its random `state` is in the cookie
`cad_signin` (`Path=/signin`, 10 minutes) and KV keeps what its second half needs under `signin:<sha256(state)>`,
read once. Both send a PKCE challenge (S256) whose verifier is kept there and sent only with the code's trade, so a
code taken from the redirect is worth nothing without the record this browser's cookie names. A provider that signs
someone in but vouches for no address of theirs (GitHub with no verified primary address, Google with
`email_verified` false) does not end the sign-in: its callback answers the sign-in page's email step alone, saying
why, with the address the provider named filled in where it named one, and the same `next`. The sign-in is then the
email code's, and nothing of the provider's answer is kept or joined to the account. An identity (`github:<id>`, `google:<sub>`, `email:<address>`) seen before signs in to its account; a new
one whose verified address is an account's joins it; otherwise it makes an account. Signing up is open: cad.fun is a
public service, and any address a provider or a code vouches for may make an account.
`next` is a path of the service, never another origin; with none, a browser signed in goes to its home, `/home`.

**An email code** (`src/auth/email.ts`, D1 `email_codes` and `counters`, `migrations/0003_signin.sql`). Both posts
are taken only with the service's own `Origin` (the sign-in page's referrer policy lets a browser send it with the
form); any other, or none, is the sign-in page again with "start again here" (`403`). A code is 8 digits, drawn
without bias, and belongs to the browser that asked for it: asking sets the cookie `cad_email` (`<code id>.<secret>`,
HttpOnly, Secure, SameSite=Lax, `Path=/signin/email`, the code's 10 minutes), and the code's row keeps its id, its
address, the HMAC-SHA256 of `<id>:<code>` under a key derived from `EXPORT_KEY` (HKDF, for this use alone; never the
code), the SHA-256 of the cookie's secret, and its tries. Verifying reads which code from the cookie alone, never the
form's address, so a page elsewhere cannot sign a browser in to an account of its own choosing, and a code entered in
another browser is refused with a line saying so (the code page says it works only in this browser). A new code ends
only the same browser's code before it: a stranger asking for an address ends nothing of its owner's, and several
browsers may each hold a live code for one address. Every try counts, the right one too: it is taken in one statement,
only while one of the 5 is left and the code has not expired, before the code is compared in constant time. A wrong
one says how many tries are left ("Wrong code. 3 tries left."), and the fifth ends the code ("Too many wrong codes").
A right code is used in one statement that only one request can win, so a code makes one session; the cookie is
cleared once the code is used or dead. The code's page ("Check your email", the address, one field for the 8 digits
that a phone offers from the mail, `autocomplete="one-time-code"`) has two quiet actions: "Send a new code" and "Use
another email", the sign-in page again. A code that is dead (expired, out of tries, or used) has a page of its own,
which says why and has one button, "Send a new code". That button, on either page, is a form that posts the address
and `next` to `POST /signin/email` itself: there is no route for sending again, so a new code is taken only from the
service's own page and counted against the mail's limits exactly as a first one is. The mail
(`src/auth/mail.ts`) is plain text and HTML saying the same: the service's name, the code (first in the subject, so
a notification shows it), that it works for 10 minutes and only in the browser that asked, and that nothing happens
without it. The HTML carries no picture, link or font of anyone's, so nothing is fetched and no opening is counted. A new `EXPORT_KEY` ends the codes pending; with none set, email sign-in
answers that it is not set up (`503`).

**Limits.** Every limit counts a client: the address Cloudflare names (`CF-Connecting-IP`), an IPv6 one by its /64
(the network one subscriber is handed), an IPv4-mapped one as IPv4 (`clientAddress`, `src/http.ts`). `LIMIT_SIGNIN`
holds the email code's two steps and the device flow's start and answer to 10 a minute a client (`429`). The email
code's counts are each one D1 statement that counts and answers the new count (`counters`, keyed by digests), so
requests at once cannot each see the same one. Mail: 5 an hour to an address from one client, 20 an hour from a client,
20 a day to an address; one past a cap is refused (`429`) with nothing mailed or kept. Wrong codes: 10 in an hour for
an address from one client, after which that pair is refused until the hour is out, told so and that GitHub or Google
sign-in still works where offered; and 100 in a day for an address, past which each new code for it takes one try.
Someone who knows an address can spend its day's mail, so that its person signs in another way or waits; they cannot
end a code its person already holds.

**Sessions.** Signing in sets `cad_session` (HttpOnly, Secure, SameSite=Lax), 30 days from its last use, renewed at
most hourly (D1 `sessions`): a use that finds the last renewal older than an hour renews the row and, on its answer,
sets the cookie again as the sign-in set it, so the browser keeps it as long as the service does. The router does
both, for every route. An answer that sets the cookie itself (a sign-in's, a sign-out's) or that a cache may give
again (a pack's) renews neither, and the next use does. It answers for a read from anywhere, and for a change only where `Origin` is the
service's own; the router takes it only where a route does (above). `POST /signout` from the service's own page ends
it and clears the cookie (on to `/signin`, with the form's `next` where it names one); posted from anywhere else it
changes nothing, the browser's cookie included. A sign-out that ended a session also sets `cad_signed_out`
(`Path=/signin`, HttpOnly, 30 seconds, holding nothing), and the sign-in page says "Signed out." while the browser
carries it: no address of the page says so, so no link can, and the cookie is left to run out rather than cleared
when read, since the home signs out by a script's request, which follows the redirect before the browser does.

**A session that ends on the way.** A page that asks for a session sends a browser without one to
`/signin?next=<the page, its query whole>`, and every way of signing in carries `next` to its end: a provider's
round trip in the record its `state` names, the email code in each of its forms ("Send a new code" too). So a device
page comes back with its code and an authorization with its whole request. Their answers do the same where the
session ended after the page was shown: `POST /device` goes to sign in and back to its code, and
`POST /oauth/authorize`, from the service's own page, back to the request the form carries (`asked`, taken only
where it is a path of `/oauth/authorize`), which is parsed and asked again.

**The authorization server.** `src/auth/provider.ts`: `@cloudflare/workers-oauth-provider` in its
authorization-server role, issuer `ORIGIN` (`https://cad.fun`), for two protected resources: the API,
`<ORIGIN>/v1`, and the MCP server, `<MCP_ORIGIN>/mcp` (RFC 8707: every grant and access token is bound to one, and a
token of one is refused by the other). A client that names no resource is given the MCP server. It serves
`/.well-known/oauth-authorization-server` (the provider's metadata, with the device grant among `grant_types_supported`
and `device_authorization_endpoint`, `/oauth/device`, added), `/oauth/token` (the code and refresh grants; it also revokes, as
`/oauth/revoke`, RFC 7009, which always answers `200`), `/oauth/register` (RFC 7591; a client may instead name
itself by its metadata document's URL, which needs `global_fetch_strictly_public`) and `/oauth/authorize`, whose
consent page is the service's own, behind the session, one card (`src/pages/consent.ts`): the service's mark joined
to the app's; "<App> wants to connect to your cad.fun account"; who vouches for it; what it will be able to do, a
line a scope, with nothing to tick (the form carries every scope asked for; the answer still grants the scopes its
form names, among those asked); one Allow and a quiet Deny; and that it can be disconnected any time on the account
page (`/account#apps`, below). Under the card, "Signed in as <name or email>" and Switch account, which signs out
and comes back to the same request to be asked as someone else. An app's name is its own word, so nothing is drawn
from it: its mark is chosen by where its redirect leads (`src/pages/apps.ts`, over `apps.json`, the few https hosts
and private schemes the service knows, each with a picture of the service's own under `/agents/`), and any other
app has a neutral one. The line under the heading is "By <domain>" for an app named by its metadata document (the
document's host) or whose redirect's host is a known one, else "Unverified app" and, for a site, where access is
sent. A redirect to this computer has a warning, one sentence: a loopback address, that any program listening
there receives the access; a scheme of an app's own, that whichever app opens such links does (the page is ready
for one, though the provider is not set to take a request with a private-use redirect).
Access tokens live an hour; a refresh token rotates on each use, the one before good until the new one is used, and
its grant ends 30 days after its last use. A refresh token used again after that (a copy someone kept) ends its whole
grant: KV `refresh-used:<sha256(token)>` marks one that has worked. A grant's props are
`{account}`. The MCP server (below) is the provider's `OAuthResourceServer` on `mcp.cad.fun`, with
`authorization_servers: ["https://cad.fun"]`, and checks tokens with the authorization server's `validateToken`.

**The device flow** (RFC 8628, `src/auth/device.ts`), which `cad login` signs in by, for the public client
`cad-cli` alone (made on first use, no secret). `POST /oauth/device` keeps a flow for 10 minutes in KV under
`device:<sha256(device code)>`, with `device-user:<user code>` pointing at it; the user code is 8 consonants,
`XXXX-XXXX`. `GET /device?code=` (behind the session) is one card (`src/pages/device.ts`): "Sign in to the CLI?",
"Approve only if your terminal shows this code", the code in a dashed box, a table of the computer that asked
(Machine, Program, From, Started), Approve and a quiet Cancel, and under the card the account it would sign in and
Switch account, which comes back to the code. `POST /device` records the answer and says "Approved. Return to your
terminal." or "Cancelled. Nothing was signed in." Machine and Program are what `cad login` said of itself when it
started the flow (`device_name`, its computer's name, and `client`, `cad <version>`: both optional, so an earlier
`cad` signs in as before and the page says "not given"); From is where that request came from as Cloudflare says it
(`request.cf`'s city and country, and `CF-Connecting-IP`). Each is a line of text: control and formatting
characters taken out, 64 characters at most, escaped on the page. They help a person see a sign-in that is not
theirs and prove nothing, a computer names itself as it likes; the code in the terminal is the check. They are
kept apart from the flow, in KV under `device-asked:<user code>` for the code's 10 minutes, deleted with the answer,
and written nowhere else. The device grant at `/oauth/token`
answers `authorization_pending`, `slow_down` (an ask sooner than the interval, which grows by 5 seconds),
`access_denied`, `expired_token`, and once allowed the tokens, made at that ask and never kept: the service
completes an authorization for `cad-cli` (a PKCE pair of its own, the API's resource) and trades its code itself,
so the answer is the provider's own. A flow answers with tokens once; each computer keeps a grant of its own.

**Personal tokens**, for CI through `CAD_TOKEN` (which `cad` sends to the remote it is configured with alone, over
https, never along a redirect to another origin): `cad_pat_` and 43 characters, D1 `tokens`, with a name, scopes
(`cad:read`, `cad:build`, both unless fewer are named) and an expiry (never, or 30, 90 or 365 days); at most 100 an
account. `GET` and `POST /v1/tokens` and `DELETE /v1/tokens/:id` (`session` routes) list, make (`201`, the token in
that answer alone) and revoke them; a token never makes another. `/account` does the same in a form.

**Who calls.** `authenticate` takes a `cad_pat_` bearer from D1, any other bearer from the provider's
`validateToken` for the API's resource (its scopes those of the grant), and with no `Authorization` the session,
which carries both scopes. A credential that is not taken is no caller: it never falls back to the cookie.

**The account.** `GET /v1/account` (`account`, `src/api/account.ts`): `{"id", "email", "name", "identities",
"plan", "limits", "usage"}`, what `cad status` reads; `usage` is `{"month", "builder_seconds", "stored_bytes"}`, its
machine time the account's object's count (above), true while the machine is awake (D1's row alone where the object
does not answer). `/account` shows the same, each part a card, in the buttons and notices of the service's other
pages, its figures worded as the home's account menu words them (`amount`, `src/pages/account.ts`: the viewer's
`usageAmount` rule, "34 MB of 1 GB", "12 min of 5 hr"); the account's files, by name, a
page of `GET /v1/files` at a time (200, the next at `/account?files=<next>`), each with its size, when it changed
and its `/p/<id>` link; its shares, each with what it pins and its `/p/<id>` link (a share does not expire); the
computers and apps connected to it (`#apps`: the provider's grants of the account, 100 at most, a computer signed in
by `cad login` as "cad", an app by its metadata document's host or else by the name it gave itself, said to be its
own word), each with a Disconnect, which revokes that grant and every token of it; the
personal tokens; and a way out. Its forms post to `/account`, which the session answers only from the service's own
page (above): they delete a file as `DELETE /v1/files/<name>` does and a share as `DELETE /v1/shares/<id>` does, the
account's own alone; make and revoke tokens; and delete the account as below, once its email is typed in, the page
saying what goes at once and that its objects in R2 go at the next daily sweep. No button deletes or revokes at
once: a file's, a share's, an app's or a token's leads to a page that confirms it, with no script
(`GET /account?confirm=delete-file|delete-share|disconnect|revoke&id=<id>`), a card which names it and says what goes
with it (a file's every revision and its share, a share's link, an app's access, a token's use), and whose Delete
(Disconnect, Revoke) posts the change and whose Cancel leads back. The change posted itself is done at once, as the home's own dialog posts it, having asked.
`DELETE /v1/account {"confirm": "<the account's email>"}` (a `session` route; any other `confirm` is `400`) is `204`
and ends the browser's cookie: the provider's grants of the account are revoked first, so no computer or app acts for
it again, then its `accounts` row is deleted, and with it, by the foreign keys, every identity, session, personal
token, file, revision, pack and share of it, at once. Its objects in R2 are the sweep's; an upload link it made is
`410 gone`.

## The MCP server

`https://mcp.cad.fun/mcp` (`src/mcp/`), for agent apps: Streamable HTTP, stateless. Each POST is one JSON-RPC message,
answered as JSON in its own response (a notification `202`, nothing kept); there is no session and no stream of the
server's own (`GET` and `DELETE` are `405`, to a caller with a token: as the protocol's authorization asks, any
request without a valid one, of any method, is first the `401` challenge). The service speaks the protocol itself, with no SDK: revision 2026-07-28
(`server/discover`; the revision in each request's `_meta` or `MCP-Protocol-Version`, and the server's `serverInfo` in
each result's `_meta`) and before it 2025-11-25, 2025-06-18, 2025-03-26 and 2024-11-05 (`initialize`, which answers a
revision it does not serve with 2025-11-25). `serverInfo` is `{"name": "cad", "title": "CAD", "version": <release>}`,
and its instructions name the tools. A message's body is 8 MiB at most (`MESSAGE_BYTES`, beside `INLINE_BYTES` in
`tools.ts`: room for `cad_upload`'s 4 MiB as base64 and its envelope): one past it, by its `Content-Length` or as its
read runs past it, is refused unread and unparsed, `413` with a JSON-RPC error (`-32600`, as the transport's other
refusals) whose message names the limit and the upload link `cad_upload` answers for a larger file.

**Its host** (`server.ts`): requests to `MCP_ORIGIN`'s host go to the authorization server's protected resource,
`<MCP_ORIGIN>/mcp`, and nothing else is there (`404`). It serves its metadata (RFC 9728: the resource, its issuer
`ORIGIN`, the scopes `cad:read` and `cad:build`) at `/.well-known/oauth-protected-resource/mcp` and at the bare
`/.well-known/oauth-protected-resource`, and answers a call with no token it takes `401 unauthorized` with
`WWW-Authenticate: Bearer resource_metadata="<that address>", scope="cad:read cad:build"`. It takes an access token the
authorization server issued for this resource (one for the API is refused, as this one is by the API) and a personal
token. Each tool and each task method checks its own scope: one the token lacks is `403` with `WWW-Authenticate:
Bearer error="insufficient_scope", scope="<the scopes it has, and the one needed>"`, so the app asks the person again.

**Its tools** (`tools.ts`) are the service's routes, called as the token's account on the service's own origin (every
link they answer is `ORIGIN`'s). Every result has text content and `structuredContent`, and each tool an
`outputSchema`; a refusal is a result with `isError: true`, its `structuredContent` the route's refusal (`{"error",
"hint"}` and what else it said) with its `reason` (the command's own where it gave one, else the error), its text the
hint.

| Tool | Scope | What |
|---|---|---|
| `cad_build` | build | `{"name", "code"?, "inputs"?}`: `POST /v1/builds`; or `{"build"}` alone, to wait for an earlier one. Its result (`BuildResult`), its text each model's line then its link, and who opens it ("your own document: only you, signed in"); a build that failed or was cancelled is an error. `execution.taskSupport: "optional"`. This server's own, not the catalogue's: the catalogue's `cad_build` (`cad build` of a script of the computer's) is `cad mcp`'s alone, and its copy leaves it out |
| `cad_inspect`, `cad_snapshot`, `cad_export`, `cad_dfm` | read | Listed from the catalogue as it gives them to the hosted server (`tools.generated.json`: titles, descriptions, annotations, the arguments marked `hosted` as the input schema), each its read's route. A snapshot answers `{"report"}`, each picture an `image` content item (PNG, base64) beside it; an export `{"download", "said"}` and a `resource_link` to the download |
| `cad_open` | read | `{"source"}`: `{"link", "name", "launch"}`: the page, `<ORIGIN>/p/<id>`, of the caller's own document or of a share; its listing mounts the CAD app's page (`_meta.ui.resourceUri`, below), which `launch` starts on; its text says a view opens on the document with the answer where the app shows them, so nothing more is called to show it (`cad_show` is for another document later: one called before the page has loaded and synced finds no view), and gives the link for an app that does not, with who opens it ("a share: anyone with the link", or "your own document: only you, signed in": the link does not say) |
| `cad_show` | read | `{"source", "view"?}`: the view named, or the one heard from last, is asked to show it: `{"shown": true, "view"}`; with none open, `{"shown": false, "link"}`, its text "no view is open: call cad_open once, or give the person this link", with who opens it as `cad_open` says it |
| `cad_list` | read | `{"prefix"?, "kind"?, "cursor"?}`: `GET /v1/files`, each file by its path and its link (its `id` and its share's left out) |
| `cad_delete` | build | `{"source"}`, a file of the caller's by its path or its link, deleted as `DELETE /v1/files/<name>` deletes it: `{"deleted": <name>, "shares": <how many went with it>}` |
| `cad_upload` | build | `{"name", "text"?, "content"?}`: the file put in the account as an upload link's PUT puts it (one gzip member cut into 4 MiB packs, a one-file manifest, the name's next revision; the names, kinds, commit size, stored bytes and files a push meets), answering its `Entry` without its `id` or its share's, its text its link and who opens it (a module's, its path alone). With neither, `POST /v1/uploads`'s link: `{"name", "upload": {"url", "expires", "max_bytes"}}`, whose PUT answers the `Entry` (below) |
| `cad_clone` | build | `{"link", "folder"?}`: `POST /v1/clone`, each file by its path and its link (its `id` and its share's left out) |
| `cad_sync` | read | A view's own call (`_meta.ui.visibility: ["app"]`): `{"view", "document"?, "watch"?}` → `{"show", "revisions"}`: what `cad_show` asked of it since (once), and the current revision of each document of the account it watches (32 at most) |
| `cad_http` | read | A view's own call (`_meta.ui.visibility: ["app"]`), the computer's shape: `{"method", "url", "headers"?, "body"?}` → `{"status", "headers", "body", "encoding"?}`, a read of the page's (below) answered as its route answers it |

**The CAD app's page** (`app.ts`). Where an app shows MCP Apps, `cad_open` mounts the CAD app's page, the one resource
the server lists (`resources/list`, `resources/read`; the `resources` capability): the shell the computer's `cad mcp`
serves (`apps/mcp`, `shell.html`), under the computer's URI form, `ui://cad/<build>/app.html`, its build the
first 16 hex of the shell's SHA-256 (any build's URI reads as the current shell, so a view an app kept still opens). The
shell takes `cad_open`'s `launch` (`{"protocol": 1, "page": "viewer", "surface": "agent", "model", "kind",
"browser", "version"}`, `model` and `browser` the document's link, `kind` what that page is of, `document` or
`share`, which the link does not say; a `cad_show` the sync hands on carries its `kind` too) and loads the app through `cad_http` (`GET /app`): here the
hosted app (`apps/mcp`'s `src/hosted/`, built as one module, `dist/hosted/app.js`), the shared viewer over one document
or share, read as the web viewer's page of it reads it (`@cad/core`'s `openHosted`). It syncs once a second, and
each 30 s while no one sees it, inside `VIEW_SECONDS` (`cad_sync`, the hosted shape above; an answer's `nextSyncMs`,
where it says one, sets the pace): a `cad_show` switches it; a new revision of the document it shows (a build) is
read behind it and replaces it when drawn, asked for only when the sync's `revisions` say it moved. The deploy's build
copies both files into the assets (`mcp/shell.html`, 19 KB; `mcp/app.js`, 1.9 MB: the renderers, each a gzip'd chunk
loaded when a document needs it), which the server reads through the binding; the Worker's script is unchanged.

The frame reaches no origin of its own. The resource declares the computer's policy (`_meta.ui.csp`: `data:` and
`blob:` alone, the clipboard), and every byte the page reads comes through `cad_http`, a tool call on the token the
app holds: no cookie, no CORS and no credential is in the frame, and each request is the token's account's under its
scopes (`cad:read`). `cad_http` answers reads alone (`GET`, `HEAD`; any other method `405`) of `/app`, the view core's
files (`/libcad/<file>`, the viewer's own assets), and a document's or share's reads by the routes the web viewer's
page reads them by, their query with them (`/v1/documents/<id>/manifest`, `/packs/<pack>` and `/pieces`, the owner's
alone; `/v1/shares/<id>`, its packs and pieces, anyone's, counted in `LIMIT_ACCOUNT` by the reading account, not in `LIMIT_PUBLIC` by a client, since every
MCP call comes from its app's own servers; an account's reads of its own documents are not limited);
anything else is `404`. A reply is the computer's (`cad._mcp.tunnel`): a body past 4 MiB is answered a range at a time
as the page asks for it (`206`, `Content-Range`, the route's `ETag` or one of the body's SHA-256):
`bytes=<first>-<last>`, `bytes=<first>-` or the last bytes, `bytes=-<n>`, clamped to the body and to one reply, and
`416` for one that asks for none of it (a first byte past the end, `bytes=-0`); any other `Range` is no range, as RFC
9110 allows (the API's own routes take none, and send a file whole). One longer without a range is `502`, and a body
over 4 KiB travels gzipped (`encoding: "gzip"`) where it is JSON or that saves a tenth (a pack, gzip members already,
never; a pieces' answer travels in the gzip its route made, as it is, never inflated: its route makes it one reply at
most for `cad_http`, a piece longer than that none, and one longer still is `502`). A `HEAD` answers the headers its `GET` carries, the body's whole length (`content-length`) among them, and no
body, so the page can size a file and plan its ranges before it reads one. `cad_open`, `cad_sync` and `cad_http` keep
the computer's names; the computer's page capability (`dev.texttocad/httpToken`) has no part here, as the token is the
app's and every call is the account's own.

**A file handed over** (`cad_upload`). A `tools/call` carries its arguments as JSON alone in every revision the server
speaks: content of bytes (an image, a resource's `blob`) is a result's, never a request's. So bytes come in a call as a
string the model writes into its own output, which costs its context and is worth it only for a small file; an app
that holds a larger one, or an agent with a shell, sends it over HTTP. The tool takes both ways: up to 4 MiB in the
call (`INLINE_BYTES`, the most one `cad_http` reply carries the other way, so a host's message ceiling is never near),
as `text` (UTF-8: a STEP, a DXF, a module) or `content` (base64), committed at once; and for any file up to
`MAX_BUILD_BYTES`, the upload link the API gives (`POST /v1/uploads`), PUT once within 15 minutes with no token. Both
commit through the one path (`uploaded`, `src/api/uploads.ts`). A file past 4 MiB in the call is `too_large`, its hint
naming the link; one given both ways is `bad_request`; a message past 8 MiB (`MESSAGE_BYTES`) is refused before the
tool sees it, as above.

**Views** (`views.ts`): the account's object keeps the CAD pages the account has open, in memory, each by the id it
gives itself, with what it shows and when it was last heard from; one not heard from in 60 s is dropped, and 32 are kept
at most. `cad_sync` is how a view says it is open and takes what `cad_show` asked of it.

**Long builds** (`tasks.ts`). Called without `task`, `cad_build` waits for its build's end up to 200 s (below the 240 s
some hosts cut a call at); one still running then answers `{"build", "state"}`, its text "still building: call
cad_build with {"build": "<id>"} to wait for it", and that call waits up to 200 s more. Called with `task` (MCP's
tasks, 2025-11-25), it answers `{"task"}` at once: the task is the build, its `taskId` the build's id, `pollInterval`
2 s, `ttl` an hour. `tasks/get` reads the build's row (`queued` and `running` are `working`, the state its
`statusMessage`; `done` is `completed`; `failed`, with its reason and message; `cancelled`); `tasks/result` waits as
long as the build runs, held by the account's object 200 s at a time, and answers `cad_build`'s result with
`_meta["io.modelcontextprotocol/related-task"]`; `tasks/cancel` (build) is `DELETE /v1/builds/<id>`, an error for one
that ended; `tasks/list` is the account's builds, the newest 50. A task is its account's; any other id is `-32602`. A
build refused before it was made (`bad_request`, `not_found`, `busy`, `quota_exceeded`) makes no task: the call is a
JSON-RPC error carrying the refusal. No other tool runs as a task (`-32601`). No build runs past its 300 s, however it
was called.

## What runs, what is kept

`apps/hosted/wrangler.jsonc` binds every resource, in production (the Worker `cad-fun`) and in the `staging`
environment (`cad-fun-staging`), each its own, by name and never by id; staging's names are production's with
`-staging` (`cad-fun-staging`), its KV namespace `cad-fun-staging-oauth`:

| Binding | What |
|---|---|
| `ACCOUNT` | The `Account` Durable Object (SQLite), one an account |
| `BUILDER` | The `Builder` Durable Object and its container (`standard-1`), one an account; `dev.enable_containers` off, so tests and a plain `wrangler dev` need no Docker |
| `DB` | D1 `cad-fun`: `migrations/0001_init.sql` makes `accounts`, `identities`, `sessions`, `tokens`, `files`, `revisions`, `packs`, `revision_packs`, `shares`, `builds`, `usage`, `exports`; an account's rows go with it; `0002_abuse.sql` adds `reports`, `takedowns`, `actions` and the accounts' suspension, whose rows outlast what they name; `0003_signin.sql` adds `email_codes` and `counters`, the email code's sign-in, keyed by digests and swept past their time |
| `OAUTH_KV` | KV `cad-fun-oauth`: the provider's clients, grants and tokens; device flows and, for a code's 10 minutes, what its computer said of itself; sign-in round trips, used refresh tokens' marks; upload tokens |
| `FILES` | R2 `cad-fun` (packs, manifests, exports; its lifecycle rule, `files-lifecycle.json`, deletes `x/` a day after it is written) |
| `MAIL` | `send_email`, from `login@cad.fun`: sign-in codes |
| `LIMIT_ACCOUNT`, `LIMIT_BUILDS`, `LIMIT_SIGNIN`, `LIMIT_PUBLIC`, `LIMIT_ADMIN` | 600 reads of shares a minute an account through `cad_http`, 30 builds a minute an account, 10 sign-ins a minute a client, 120 public reads and reports a minute a client, 60 of the operator's requests a minute a client (a client: an IPv4 address, or an IPv6 /64) |
| `ASSETS` | The viewer's built client, the front pages (`site/`) and their pictures (`agents/`), the logo's files (`brand/`), and the CAD app's page (`mcp/shell.html`, `mcp/app.js`) |

Variables: `ORIGIN` and `MCP_ORIGIN` (`https://cad.fun`, `https://mcp.cad.fun`; staging's own), and the free
tier's `FREE_BUILDER_SECONDS` (18000), `FREE_STORED_BYTES` (1 GiB), `BUILD_SECONDS` (300), `IDLE_SECONDS` (90),
`MAX_BUILD_BYTES` (256 MiB), `MAX_PACK_BYTES` (8 MiB), `MAX_PIECES_BYTES` (256 MiB, a build's pieces as stored). A daily cron runs the sweep. The secrets
(`GITHUB_CLIENT_ID/SECRET`, `GOOGLE_CLIENT_ID/SECRET`, `EXPORT_KEY`) are never in the file: they are set on the Worker
by hand and kept by every deploy (the client ids may be plain variables, kept by `keep_vars`). One more is set the
same way where an operator acts on reports, and the deploy never asks for it: `ADMIN_TOKEN`, without which the
operator's routes answer `404`.

**Deploying.** `Deploy Hosted` (`.github/workflows/deploy-hosted.yml`), on dispatch (from the default branch) or on
a push to `deploy/hosted-staging` or `deploy/hosted-production` (any commit), to `staging` or `production`, each a
GitHub environment (`hosted-staging`, `hosted-production`, production with a required reviewer) holding no secret of
its own (the repository's `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` are the deploy's): it runs the tests,
builds the viewer, the CAD app's page and the assets, and cad's Linux x86_64 wheel into `builder/wheels/`, and
puts the page's view core's manifest beside the machine's Dockerfile (`builder/libcad-manifest.json`, checked the
same as the assets'); makes the D1 database, the KV
namespace (writing its id into its own copy of `wrangler.jsonc`) and the buckets the account has none of by name, and
sets the files bucket's lifecycle rule; applies the migrations; checks the Worker holds its five secrets and client
ids (a first deploy makes it, and they are set after); and `wrangler deploy`s, sending none, which builds and pushes the machine's image and attaches the Worker's custom domains (`routes`, `custom_domain`: `cad.fun`
and `mcp.cad.fun`, staging's `staging.cad.fun` and `mcp.staging.cad.fun`), whose DNS records and certificates
Cloudflare makes. The Worker has no `workers.dev` address: it answers on its own origins alone. Then it asks both
origins what a deployed service answers (a staging whose two origins are both behind Cloudflare Access is private and
is asked no more; one behind Access on one origin only fails). The one-time set-up is `apps/hosted/README.md`'s.

## Tests

`npm --prefix apps/hosted test` (and `scripts/test/test-hosted.sh`, which CI's `hosted` job runs: the logo check, the
type check, then these, then the runner's tests below) runs Vitest in workerd through `@cloudflare/vitest-plugin`: every binding local and in memory, no account,
network or container, the migrations applied before each file. Tests call the router, with their own routes or the
Worker's, and a test-only authenticator that reads `Cad-Test-Account: <account> [<scope> ...]` or
`Cad-Test-Session: <account>` (`test/auth.ts`); the Worker never reads those headers. The sign-in tests drive the
Worker as a browser with a cookie jar (`test/browser.ts`, which posts a form from the page it shows, with the `Origin`
that page's `Referrer-Policy` lets a browser send) and as `cad login` does (`test/computer.ts`): GitHub and
Google are stubbed by a mock of `fetch`, and the email codes are read from the mail the local `send_email` binding
writes, its text and its HTML, through the test-only service `TEST_MAILBOX` (`vitest.config.ts`). They hold each
page's one filled button, a new code's limits, a dead code's page, a provider with no verified address, the consent
page's mark for a known redirect and for a name that only claims one, what a computer says of itself (escaped, cut,
absent), "Signed out.", and that a device page and an authorization each come back whole through GitHub, Google and
an email code. `apps.test.mjs`, which `npm test` runs in Node after Vitest, holds every picture `apps.json` names
to be a file the service serves. GitHub's and Google's client ids and
secrets there are placeholders. Its zips are held to the share service's Worker's (`apps/share/src/worker.mjs`), byte for
byte.

The runner's tests (`tests/python/hosted/test_runner.py`) start it as the machine does, a process of its own on a
port, on this checkout's `cad`, its working folder and the engine's folders in a temporary folder: real builds and
reads, a cap and a stop, and the machine's stop: SIGTERM, idle and with a run going, ends it with an exit of 0, no
process left and the port closed, the run answered `503 stopping`. There the runner is no PID 1, which would die of the
signal unhandled, so the test holds what only a handled stop does, SIGTERM caught (`SigCgt`) among it; no container.
The image itself is built only by the deploy.

The Worker's tests reach no container either: their Worker module (`test/main.ts`) is the Worker's with a stub
`StubBuilder`, which `vitest.config.ts` binds as `BUILDER`. It speaks the runner's tars with the answers a test
plans, holds one until it is released, stopped or destroyed, and keeps what it was sent. The builds' tests hold the
queue's order and size, the cap (its margin shortened through `timing`), cancelling, the meter (its clock through
`timing` and the alarm run by hand) and the month's limit, and a lost submit's retry; the reads' tests, each verb's
words, placement and answers, and the export link's signature and expiry under the tests' own `EXPORT_KEY`.

The abuse tests (`test/abuse.test.ts`) post the report form as a browser would and check the rows it keeps, its
refusals and caps; take a share down and read it every way (its page, manifest, packs, zips, a clone, a machine's
read, `cad_http`), then share it again as its owner; suspend an account signed in by an email code and with a
personal token, and lift it; and call the operator's routes with and without the key the tests set on their own
bindings.

The MCP server's tests post JSON-RPC to `https://mcp.cad.fun/mcp` through the Worker's own `fetch`, with a personal
token of the account's (`test/mcp.ts`), and once with an access token an app was given by the authorization server
(`test/apps.ts`): the host's metadata and challenges, the protocol, every tool's contract over the stub machine, the
scopes, and tasks (`get`, `result`, `cancel`, `list`) and the 200 s answer, its wait shortened through `waiting`. The
CAD app's page (`test/app.test.ts`) is held with a stand-in for the built shell and app in the assets: the resource and
its URI, `cad_open`'s launch, and `cad_http`'s reads, ranges, gzip and refusals; the page's own modules are held in
`apps/mcp` (`src/hosted/hosted.test.ts`), and no test runs the page in an app's frame.

The front pages are held twice: `test/site.test.ts` serves stand-in fragments through the Worker (the frame, the
policy, the redirect, the address and the sign-in command made the Worker's own, the guide in the home's page, a
`404` with none built), and `site.test.mjs`, which `npm test` runs after Vitest in Node, renders the real ones as
the build does: the hero's logo, tabs, actions and steps, every Feature, that the guide names every app
`docs/install.md` does and every command it gives, that the stylesheet draws every tab, that the script asks for no
other file, that the palette the frame carries is `palette.css`'s, and that a change to the documentation site's
styles the render does not know fails it. The guide's making is tested there too, its reading in
`packages/core/src/connect/`, and the home's Get started screen in `apps/web/src/GetStarted.test.mjs`.
`scripts/test/test-hosted.sh` first runs `brand/generate.mjs --check`: the logo's files are what it draws.

## The account on a computer

`cad login`, `cad logout` and `cad status`'s account line (`packages/cad/src/cad/_account`; the CLI's side is in
[cli.md](cli.md), **The account**) speak the routes the Worker serves, and the service on AWS as it serves them: `POST /oauth/device` (with the computer's
name and `cad <version>`, for the page that approves the sign-in to show) and the device
grant of `POST /oauth/token` (RFC 8628, client `cad-cli`), its refresh grant, which rotates the pair, `POST
/oauth/revoke` (RFC 7009) and `GET /v1/account` (`{"id", "email", "name", "identities", "plan", "limits",
"usage"}`; the service on AWS answers `id`, `email`, `name` and `identities`, with no quotas yet). Their tests run against a stand-in for
those routes (`tests/python/packages/cad/remote_stub.py`) and against the service on AWS itself, in process
(`remote_service.py`, below), with a keychain in memory.

## Publishing from a computer

`cad push FILE... [--name NAME] [--share] [--no-source] [--yes]`, `cad clone LINK [FOLDER]`, `cad list --remote` and
`cad delete LINK` (`packages/cad/src/cad/_cli/push.py`, `clone.py`, `list_.py`, `delete.py`; the client is
`cad._share.sharing`, its requests the account's, `cad._account.client`) speak the documents API of the service on
AWS (**The service on AWS**), no route of the Worker's: `POST /api/uploads` and a `PUT` to each link it answers, `POST
/api/documents` (a commit's `missing` bytes uploaded again and a `conflict` committed again, once each), `GET
/api/documents/<id>` and `/file?name=`, `DELETE /api/documents/<id>` and `GET /api/home`. The file route's redirect
to the store is followed without the bearer. The library keeps a push's document there (`remote`: its id, name and
version) and a clone's link (`origin`), so the next push of either commits to the same document; the design page
**Sharing** says what goes, what is said, what is kept and the protocol as the client speaks it. No command signs
in: without a sign-in each fails `signin_required`, naming `cad login`, the one command that starts the device flow.
Their tests run the commands against the service's own code, in process, behind a local HTTP server and a second
one for the store's links (`tests/python/packages/cad/remote_service.py`, over the stand-ins the service's own tests
use); no test reaches AWS.

## Not built yet

- Remembering an app's consent (each authorization asks again).
- The home's projects (documents in folders, as the viewer's own home has them), its pictures of each document, more
  than its newest 200, and making a share from the browser.
- Pieces of a revision no build made (an upload, a push, a clone): the machine would make them as a read of its own
  after the commit (a runner route `POST /pieces` and a job of the account's object), each one waking the machine.
- The end-to-end run under `wrangler dev` (the CLI's push and clone against the Worker itself, and a browser gate on
  the shares' page opened from it).

## The service on AWS

The Worker above is being replaced by a service on AWS, written in Python (`apps/hosted/aws`), built beside it until
it does all the Worker does; the sections above describe the Worker until it is removed, this one the service that
replaces it, as far as it is built.

**The principle.** The hosted service and the local viewer service are one service in behaviour and API; only the
backend differs. The API is the local one's ([wire-format.md](wire-format.md): `/api/...`, no version in the path,
refusals `{"error", "hint"}` with their status), and so is a document's shape: its read, `{"id", "kind", "name",
"version", "files": [{"name", "size", "version"}], ...}`, its files fetched by name. What only one side has is a
capability `GET /api/server` declares, which the page reads. A deployment fills in five things:

| Interface | On a computer | On AWS |
| --- | --- | --- |
| files | the computer's folders | S3, each file's bytes by their SHA-256, and DynamoDB, each document's record (`cad_fun/storage.py`) |
| compute | cad's workers | Lambda functions running the native `cad`, an instance an account's own: a build of a model and the command's verbs, each a task (`cad_fun/tasks.py`, `cad_fun/work`) |
| the artifact store | the disk cache (`/api/derived`) | S3 (not built yet) |
| who is asking | one person's token | an account's credential: a personal token, an access token, a session (`cad_fun/who.py`, `cad_fun/auth`) |
| events | the file watcher | the account's change feed, read by the event socket, a WebSocket API (`cad_fun/events.py`, `event_socket.py`, `publisher.py`) |

**What is cad's.** The service imports the local service's code wherever the two do the same thing, from `cad`
(`packages/cad/src`, a package: no app imports another): the request and its answer, written through the local
`Response` (`_viewer/response.py`: `Request`, `Response`, `Captured`, so an answer's headers are the local one's), the
target read as the local server reads it (`_viewer/url_norm.py`), the refusal (`_viewer/http_app.py`'s `ApiError`,
`send_json`, the gate a change carries, `x-cad-viewer`, the page's headers and its `<base>`), a document's version
(`_viewer/document_files.together`) and kind (`_viewer/kinds.file_kind`), the home's places, its row's limit and a
place's revision (`_viewer/home.py`), a document's page address (`_viewer/pages.py`), a file's content type, a
document id's shape (`_engine/ids.is_id`) and a model's parameters as a page reads them with no worker
(`_engine/parameters.served`). What is the computer's -- its folders, projects, library, settings, workers and
watcher -- is the local backend's, and none of it is imported.

**Ids and links.** A document's id is a random UUID (version 4: 122 random bits, unguessable), the shape of a local
id, which the page checks (`@cad/core`'s `isDocumentId`); it is referred to by its link, `https://<host>/p/<id>`.

**Bytes** (`cad_fun/storage.py`). Each file's bytes are kept once an account, at `accounts/<account>/blobs/<sha256>`:
written once (`If-None-Match: *`, S3 checking the SHA-256 as it takes them), never changed, never shared between
accounts. A file's version is its SHA-256, so the bytes a key names are that version for good; bytes no document
names are swept a day after they were written (**Deletion and the sweep**, below). The bucket also holds
`site/` (the static site CloudFront serves), `deploy/` (the function's packages, deleted a month after they are
written) and `tmp/` (deleted a day after it is written).

**Tables** (DynamoDB, on demand: nothing is paid while nothing is read or written):

| Table | Key | What it holds |
| --- | --- | --- |
| accounts | `id` | who the account is (sign-in's: `email`, `name`, `identities`, the providers it signs in with, `keys`, its identities' items, `suspended` where an operator suspended it), `created`; `seq`, the account's feed's last number; `epoch`, a random token of the feed's, which a cursor of it names; `deleting`, when its deletion was asked; the sweep's `sweep_queue` and `sweep_due` while it is queued (the index `sweep-due` lists them, the soonest due first), `sweep_mark`, `sweep_gen` and `sweep_until`, its lease (**Deletion and the sweep**, below) |
| documents | `id` | `account`, `kind`, `name` (its own file's), `location` (the account's name of it, `parts/arm.xbf`), `version` (its files and source together), `files` (what its page draws: its own first, then its assets), `source` (a model's, what a clone writes beside them), `facts`, `parameters` (what the document records), `shared`, `created`, `updated`, `starred`, `seq` (the change that last changed it); the index `account-updated` lists an account's, the last changed first. Beside each document a name names, its name's claim, `name:<account>:<the name's SHA-256>` → `document`, which a commit of the name finds it by (it has no `updated`, so the index lists none) |
| feed | `account`, `seq` | each change: the `document` it changed, its `version` then, the home's `places` whose lists moved, `at`; kept 30 days (`expires`, the table's TTL); its stream (each new row) calls the publisher |
| tokens | `digest` | a personal token's SHA-256 (never the token): its `id`, `account`, `name`, `scopes`, `created`, `expires` (the table's TTL), `used`; the index `account-created` lists an account's |
| identities | `id` | `identity:<provider>:<subject>` → the account that identity signs in to; `address:<email>` → the account whose address it is |
| sessions | `digest` | a session's SHA-256: its `account`, `created`, `used`, `expires`; the index `account` lists an account's, which its deletion deletes |
| codes | `id` | `code:<id>`, an email code (its HMAC, never the code), the browser it was asked in and its tries; `count:<what>:<digest>`, a limit's count in its window: both until they expire |
| oauth | `pk`, `sk` | the authorization server's records, each JSON in `data` until it expires: clients (`client:<id>`), an account's grants and access tokens (`account:<account>`: `grant:<id>`, `token:<grant>:<digest>`), consents, device flows, sign-in round trips and the refresh tokens used once |
| connections | `connection` | an open event socket, by API Gateway's id of it: its `account`, the credential that admitted it (`via`: `bearer` or `cookie`), the address it asked (`origin`), `connected`, `expires` (the table's TTL, 2 hours and 10 minutes on), and what it watches: `documents`, `places`, their digest (`named`) and the feed's `cursor` when it said so; the index `account` lists an account's |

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

**The API function** (`cad_fun/function.py`, Python 3.13 on arm64, 1 GiB) is reached through an API Gateway HTTP
API, which CloudFront forwards `/api/*` and `/p/*` to. It reads the HTTP API's request (payload 2.0) as the local
service's `Request`, answers it through `HostedApp.handle` (`cad_fun/app.py`, the local route table's style: a family
a path, a method table each) into a `Captured` handler, and gives back its status, headers, cookies and body. An HTTP
API passes an answer's headers on as the function gave them (a function's own URL renames `WWW-Authenticate`, which
a client's sign-in discovery reads), and waits for one at most 30 seconds, as CloudFront waits for an origin at most
60: the function's timeout is 29 seconds, and **every long piece of work is asynchronous**. A build or a long read is
a task of its own, which a route starts and another reads; an artifact's read answers what is ready and leaves the
rest for the next read. No route holds a request open on work. Routes:

| Route | What it answers |
| --- | --- |
| `GET /api/server` | the local facts' shape: `instance` (the deployment's: the package's digest, the same in every function instance, so a page reloads after a deploy and not on another instance), `identityToken`, `release` (cad's), `update` null, `notices` `[]`, `platform` null (the system it runs on is no computer of the asker's; `@cad/core`'s type allows it, and a page then names the keyboard's system by its own browser and offers no file manager); `capabilities`, exactly the local service's keys ([wire-format.md](wire-format.md)): `account` true (its documents are a signed-in account's), every other false (`pick`, `pickAny`, `reveal`, `link`, `activity`; `projects`, the home has none; `openIn`, it opens nothing in an app of the asker's): none names the event socket, which a page finds as it finds the local one |
| `GET /api/home?place=&q=` | the local read: `recents` and `starred` are the account's documents (at most 200, starred first in Recents, then the last changed), a row the local row's keys, its `name` its own file's, its `path` the document's link, `project` null, and beside them `location` (the account's name of it: its folder is what comes before the last `/`) and `shared`; a search matches the name, the link and the location; `projects` none; a project's place 404 |
| `POST /api/home` | a change to what the home shows, the local wire (**The account's documents**) |
| `GET`, `PUT /api/settings` | the account's settings, the local wire (**The account's documents**) |
| `POST /api/uploads` | links to PUT the bytes of files the account does not hold (**The account's documents**) |
| `POST /api/documents` | a commit: the next version of the account's document of a name, or a new one (**The account's documents**) |
| `GET /api/documents/<id>` | the local read with no `local` (no computer knows it); `parameters`, where the document records them, as the local service answers a model no live worker holds: none writable, `reason` `no_worker`; `source`, a model's sent with its source; and, to its owner alone, `location`, `shared` and `link` |
| `DELETE /api/documents/<id>` | the document gone (**The account's documents**) |
| `POST /api/documents/<id>/share` | whether anyone with its link reads it (**The account's documents**) |
| `GET /api/documents/<id>/file?name=` | `307` to a link that reads the file's bytes from S3 for five minutes, `x-cad-version` the file's version: a function's answer is at most about 6 MB, and a Python function's is not streamed. A file of its `files` or of its `source`. The bucket answers the page's origin (CORS, any origin: the link is the credential), and the bytes come from S3's origin, never the service's |
| `GET .../thumbnail`, `POST .../preview` | no picture yet (404); a preview refused as the local service refuses a model no live worker holds (409, `code` `no_worker`): the hosted service builds no previews |
| `GET .../export?format=&version=` | asked as locally (`x-cad-viewer`, else 403) of a document the asker reads, then 501, naming `GET /api/server`'s capabilities: the hosted service writes no exports yet, and its pages write their own |
| `GET /home` | the account's home: the viewer's page (**The viewer's page**, below); to a browser signed in to no one, `302` to `/signin?next=/home` |
| `GET /p/<id>` | the viewer's page, where the asker owns the document or it is shared (and its account not suspended); any other id, one `404` page, the same whether a document of it exists, which to a browser signed in to no one carries the link to sign in and come back (`/signin?next=/p/<id>`) |
| `GET /api/events` | asked of this function, which upgrades nothing: the local 426, to someone it knows (401 first). The event socket is the WebSocket API's (**The event socket**) |
| `POST /api/tasks`, `GET /api/tasks/<id>`, `DELETE /api/tasks/<id>` | a build of a model or one of the command's verbs on a document, started, read and canceled (**Tasks**, below) |

`/api/derived`, `/api/projects`, `/api/local/...` and `/api/look/environment`
answer 501, naming `GET /api/server`'s capabilities; another path is the local 404 and another method its 405. A
change (`POST`, ...) without `x-cad-viewer` is refused 403, as locally. Every route but `/api/server` and the pages
asks who is asking (`who.Who.ask(request) → Asker | None`): 401 for no one, with `WWW-Authenticate: Bearer`; 403 for
a suspended account, and for a credential without the scope the request needs (`cad:read` to read, `cad:build` to
change something); another account's document is a 404, as one that is not there, but where it is shared (**A
shared document**, below). Sign-in's routes are answered
first, behind one line of `HostedApp.handle` (`auth.answers(request, response)`). The function is made once an
instance as it starts, boto3's clients with it.

**Who is asking** (`cad_fun/who.py`'s `Credentials`, over sign-in's parts), one of three, as the Worker asks:

* `Authorization: Bearer cad_pat_...`: a personal token, looked up in the tokens table by its digest, until it
  expires, with the scopes it was made with;
* `Authorization: Bearer <any other>`: an access token of the authorization server, which must be the API's (its
  audience `<ORIGIN>/v1`), with the scopes its grant allowed;
* no `Authorization`: the browser's session cookie (`cad_session`), with both scopes; a change is the session's only
  where its `Origin` is the service's own (the adapter joins the HTTP API's cookies into one `cookie` header again).

An `Authorization` this service does not take is no caller: it never falls back to the cookie. A suspended account's
token is refused with its line; its session signs in no one.

**Sign-in** (`cad_fun/auth`, ported from the Worker's `src/auth`, every path and wire as the Worker answers it):
accounts (an identity seen before signs in to its account; a new one whose verified address is an account's joins it;
otherwise a new account), the browser's session (`cad_session`: HttpOnly, Secure, SameSite=Lax, 30 days from its last
use, renewed at most once an hour as an answer goes out), GitHub and Google (each a round trip bound to the browser by
a cookie, with PKCE; Google's ID token checked for its issuer, audience, expiry and nonce), email codes (eight digits,
kept as an HMAC under the `email-code-key` secret, ten minutes, five tries, bound to the browser that asked, mailed by
SES from `MailFrom`; counted by the client's address, the address, and both), the device flow `cad login` uses, personal
tokens, and the OAuth authorization server agent apps connect through: its metadata (RFC 8414, with the device grant),
registration (RFC 7591) and client metadata documents, authorization with PKCE (S256 alone) and a consent page bound to
the browser, the token endpoint (codes, refresh tokens rotated with the one before still good until the next, a
refresh token that worked once and is refused now ending its grant, and the device grant) and revocation (RFC 7009).
Its scopes are `cad:read` and `cad:build`; its resources `<ORIGIN>/v1` (the API) and `<ORIGIN>/mcp` (the MCP server).
A client's address, which limits count by, is the viewer's as CloudFront gives it (`x-viewer-address`), taken only
from a request that carries the stage's origin secret (`x-cad-origin-secret`, which CloudFront alone adds, and the
adapter checks and removes), else the HTTP API's (`x-cad-source-ip`, which the adapter sets, in place of any the
request carried): a caller of the `execute-api` address names no viewer. The pages are plain HTML (their
look is the site's to give), never framed or cached, their forms posting to the service alone.

| Path | Methods | What |
| --- | --- | --- |
| `/signin` | GET | the ways to sign in, or on to `next` where the browser is signed in |
| `/signin/github`, `/signin/google` | GET | on to the provider (404 where its secrets are not set) |
| `/signin/github/callback`, `/signin/google/callback` | GET | the provider's answer, traded for a session |
| `/signin/email`, `/signin/email/verify` | POST | a code mailed; the code traded for a session |
| `/signout` | POST | the session ended (from the service's own page) |
| `/device` | GET, POST | the device flow's question, behind the session, and the person's answer |
| `/account` | GET, POST | the account page: tokens made and revoked, apps disconnected, the account deleted |
| `/.well-known/oauth-authorization-server` | GET, OPTIONS | the authorization server's metadata |
| `/.well-known/oauth-protected-resource`, `.../mcp` | GET, OPTIONS | the MCP server's resource metadata (RFC 9728) |
| `/oauth/authorize` | GET, POST | an app's request, and the person's answer |
| `/oauth/token` | POST, OPTIONS | the token endpoint |
| `/oauth/revoke` | POST | revocation |
| `/oauth/register` | POST, OPTIONS | registration |
| `/oauth/device` | POST | a device flow started |
| `/v1/account` | GET, DELETE | the account (`id`, `email`, `name`, `identities`), read by a token or the browser; deleted by the browser, with `{"confirm": "<its email>"}` |
| `/v1/tokens` | GET, POST | personal tokens, listed and made by the browser |
| `/v1/tokens/<id>` | DELETE | a personal token revoked by the browser |
| `/mcp` | any | the MCP server's resource: a caller without its token is challenged (`401`, `WWW-Authenticate: Bearer realm="OAuth", resource_metadata="<MCP_ORIGIN>/.well-known/oauth-protected-resource/mcp", scope="cad:read cad:build"`); POST, the MCP server (**The MCP server**, below) |

`/v1/account`, `/v1/tokens` and the API's resource `<ORIGIN>/v1` keep the Worker's versioned prefix, which `cad`
and the page call today; the service's own API has none. Deleting an account (`DELETE /v1/account`, or the account
page's form) answers at once (`204`, the page's "deleted"): the account is marked as being deleted, and from then no
credential of it is taken; the sweeper deletes the rest (**Deletion and the sweep**, below).

**Its secrets** are SSM Parameter Store's SecureString parameters under `/cad-fun/<stage>/` (`github-client-id`,
`github-client-secret`, `google-client-id`, `google-client-secret`, `email-code-key`), put by
`scripts/deploy/hosted_aws.py secrets` from the environment, and `origin-secret`, a random value the deploy makes once a
stage and passes to the stack as the `NoEcho` parameter `OriginSecret`, which CloudFront sends the HTTP API as
`x-cad-origin-secret`. The function reads them once an instance, at its first need of them; a provider without both of
its secrets is not offered, and no code is mailed without the key. Nothing secret is in the stack's outputs, the
function's environment, the package, a log or the repository. A failed read breaks only what needs a secret (a
provider's round trip, a code mailed: `500`; `/signin` then offers no provider, and no viewer's address is believed):
the metadata, a token's check and the rest answer as before. The service's origins (`ORIGIN`, the authorization
server's issuer, and `MCP_ORIGIN`) are the function's environment, from the stack's parameter `Origin`, which the
deploy script sets to CloudFront's address (a domain's, once there is one).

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

*The handshake* passes every route's gates and the socket's own, in the local order: who is asking, the route
table's own gate (`HostedApp._asker`, over `who.Credentials`: an `Authorization` bearer, a personal token or an access
token for the API; or, since a browser cannot set a header on a WebSocket, the same token as `?token=`, as the local
socket takes its own; or the page's session, whose cookie a browser sends with a WebSocket's handshake to the page's
own origin), with `cad:read`: 401 for no one, 403 for a suspended account (whose session signs in no one) or a
credential without `cad:read`; then an address that names nothing but `token` (400); then a browser's `Origin`, which
must be the service's own by the local rule (403: its host and port are the `Host` asked, or the first
`X-Forwarded-Host`, which CloudFront's function sets), which is what holds a cookie to the service's own pages. The
handshake renews no session (the page's other requests do). It reads no viewer's address and no origin secret: the
socket counts no limit by address, so CloudFront sends neither to the WebSocket API, and the function drops both
should a caller send them. A caller of the WebSocket API's own address is held to the same gates; a browser's page
there sends no cookie of the service's and cannot name the service's host. With no credential the hosted handshake
is refused 401, where the local one is refused 403 ("engine token required"): the page's client reads both as
refused. A refused handshake is answered with the gate's status and its
`{"error", "hint"}` (its headers are API Gateway's: a 401's `WWW-Authenticate` does not reach the caller), and never
becomes a connection. What API Gateway answers before the function is asked is its own: 426 with
`Sec-WebSocket-Version: 13` and no body for a version other than 13, and a `Sec-WebSocket-Key` that is not 16 bytes is
taken as it is (the local service answers 400). `GET /api/events` with no handshake goes to the API function, which
answers the local 426.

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

**The account's documents** (`cad_fun/documents.py`, `preferences.py`, `app.py`, over `storage.py`): everything a
client needs to put documents in an account, change them and share them, with no CAD work. Only a document's current
version is kept; a file's bytes once an account, by their SHA-256, whatever names them; no packs, no quotas.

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
* every name a path a share takes (`sharing.sharable`); no two of them one file where a system compares names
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

*Ceilings*, technical, no quota: a file at most 4 GiB (what a push sends in all, under one PUT's 5 GB); a document's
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
as it is now, and a later commit changes what they see; unshared, it is refused them at once. No share ids, no
version pinned, no zip. The change is numbered in the feed as any other (its version unchanged); said again it
changes nothing.

*A shared document* is read without a credential, or with any credential that is not its owner's; nothing else of
its account answers a visitor. The routes that answer one, and nothing else:

| Route | To a visitor of a shared document |
| --- | --- |
| `GET /p/<id>` | the viewer's page (any other id: the one `404` page, the same for a document that is not there) |
| `GET /api/server` | the service's facts (public, as before) |
| `GET /api/documents/<id>` | the read, without what only its owner reads (`location`, `shared`, `link`) |
| `GET /api/documents/<id>/file?name=` | a file of its `files` or its `source`, as its owner reads it |
| `GET /api/documents/<id>/thumbnail` | its answer: no picture yet (404) |

Any other route, and these for a document that is not shared or whose account is suspended, answer a visitor as a
document that is not there: 401 with no credential (sign in), 404 with another account's. A visitor reaches no home,
no other document, no change (a delete, a share, a star, a preview, a commit) and no event socket. The page of a
shared document a visitor opens therefore reads it once: the socket admits accounts alone (its handshake is refused,
and the page closes it for good and shows the document as it read it, not live), and a watch names only the
account's own documents. A visitor's watch of the one shared document would need an anonymous connection, admitted
by the document's id alone, held under the owner's account (so the publisher reaches it), metered nowhere: a public
surface that costs the owner and that nothing limits yet. It is left for when there are limits; until then a later
push is seen by a visitor when the page is loaded again.

*The home's changes*, `POST /api/home` `{"action", "id", ...}`, the local wire and its refusals (`_HOME_ACTIONS`;
413 past the local body's ceiling), answered `{"row"}`: `star` and `unstar` kept (a change in the feed moving
`recents` and `starred`); `opened`, `picture` (`png`, `version`) and `count` (`parts`, `version`) checked as the local
service checks them and kept nowhere yet: the hosted home has no pictures or counts of parts, and orders by when a
document changed. A document that is not the account's is the local 404 ("no document <id> is here").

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
error="insufficient_scope", scope="..."`, as the Worker answers it. Reads need `cad:read`; `cad_push`, `cad_clone`,
`cad_delete` and the CAD work need `cad:build`.

*The tools*, listed in this order:

| Tool | Here | Where it differs from the local tool, and why |
| --- | --- | --- |
| `cad_open {source}` | opens a document in a new CAD tab: its launch (`{protocol: 11, page: "viewer", model: <id>, surface: "agent", browser: <origin>/p/<id>, version}`), and in `_meta` the read (`dev.texttocad/document`), the service's facts (`dev.texttocad/server`) and the view's capability (`dev.texttocad/httpToken`) | `source` is a path in the account (`parts/arm.xbf`) or a link to a document (`<origin>/p/<id>`, or cad.fun's), never a computer's file; another account's document only where it is shared |
| `cad_show {source, view?}` | sends a document to the thread's CAD view: `{delivered, view?, seen?, opening?}` | the same answers; which view is the thread's is told by the app's `_meta.threadId`, and a show made while a tab cad_open opened has not yet synced is held for it (a minute) |
| `cad_list {place?, search?}` | the account's home: `recents` or `starred`, the local row's keys beside `location` and `shared` | no projects or folders: the account's documents are named by path, not kept in folders |
| `cad_push {name, text \| content \| sha256+size}` | commits a document's next version: a small file in the call (at most 3 MiB), else an upload link | what the caller can reach: a computer's tool takes the path of a file there; here the call carries the content (a small file), or asks for a link the client PUTs the bytes to |
| `cad_clone {link, folder?}` | copies a share (its files, and its source where it was shared with it) into a folder of the account; a model's scripts answered as text (up to 256 KB) | where the clone lands: a computer's tool writes the files into a folder there; here they land in the account, as its documents |
| `cad_delete {source}` | deletes the account's document | the local tool forgets a file the computer keeps; here the document is the file |
| `cad_sync {view, surface, app, model?, focused?, seen?, watch?, cursor?}` | the page's: says the view is open and takes the requests waiting for it, and answers the events of what it watches since `cursor` (`events.since`, the event socket's) | `nextSyncMs` 2000, not 1000: each sync is a function's call; the page alone calls it (`app`: the account's view capability) |
| `cad_http {method, url, headers, body?}` | the page's: one request to this service, answered `{status, headers, body (base64), encoding?}` as the local tunnel answers it | the document's file, `/app` and `/libcad/*` are read from S3 in ranges, as bytes (the API answers a file by a `307` a page in an app's frame cannot follow) |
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

*The page* is the computer's MCP app (`apps/mcp`'s `shell.html` and its `app.js`, and the viewer's core under
`libcad/`), kept in the bucket under `site/mcp/` and `site/libcad/` (`hosted_aws.py site`), served as
`ui://cad/<build>/app.html` (`text/html;profile=mcp-app`, the local CSP: `connectDomains` and `resourceDomains`
`data:` and `blob:`, clipboard writes), and any build's URI is answered with the current one. It speaks the local
wire, `cad_sync` and `cad_http`, which this server answers; its requests run in the function, as the account (their
`authorization` and `cookie` dropped), never over the network. `apps/mcp`'s hosted page speaks the Worker's wire
(packs, a manifest) and is not what is served here.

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
read 0.06 to 0.1 s, and of the 1.9 MB `/app` or a 4 MiB range of the view core about 0.4 s.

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
and access tokens, views, documents and their names' claims, feed, bytes, and its identities and address, each
where it still names this account; its item is cut to a tombstone (its id, the mark, the queue's fields), its email,
name and settings gone with the rest. The tombstone is due once nothing begun before the mark can write anything of
the account (a request's 30 seconds; an upload's link signed before it, until the grace has passed); the call that
finds it due deletes everything once more and then the tombstone. A deletion that stops is taken up by the next call,
its own or the hour's: the account stays queued until the tombstone is gone. An email code, a device flow, a consent
or a sign-in's round trip is not kept by the account and ends in its minutes. *Signing in* with the same identity or
address during the deletion or after it makes a new, empty account with a new id: the old one is none to sign-in from
the mark, and the deletion leaves the identity and address items the new account holds.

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
grace. A file's bytes a later commit names again (the same SHA-256) are named, and kept.

*What it costs* (us-east-2's list prices): the hourly call, when nothing is due, is a query of the index and about
0.2 s of a 512 MB function: about 720 calls and 70 GB-seconds a month, within Lambda's free tier and otherwise about a
tenth of a cent; the rule is free. Each queued account's run is a query of its documents, an S3 list a thousand keys
($0.005 a thousand lists), the feed's tail, and its item written twice a segment and once at the end (S3's deletes are
free). The two indexes add a write to
each change of an account's queue fields and to each session made or ended (on demand, $0.625 a million writes).

**The static site** (`apps/hosted/aws/site.mjs`, which `hosted_aws.py site` runs and puts in the bucket's `site/`,
CloudFront's default origin): the front pages, each a whole page of the service's frame drawn as the Worker draws its
own (`apps/hosted/src/pages/`, the front two from the documentation site's components, **The front pages** above), the
landing page (`landing.html`, at `/`), the guide to connecting an agent (`/install`), `/terms`, `/privacy` and
`/acceptable-use`, with their stylesheet and script (`site/cad-fun.<hash>.css|js`), the guide as JSON
(`/site/connect.json`, which the viewer's empty home shows), the agents' pictures (`agents/`) and the logo's files
(`brand/`, `favicon.ico`). What they say of connecting an agent names the stage's own origin: its MCP server at
`<origin>/mcp`. Beside them the viewer's page (`index.html`, `assets/`, and `libcad/` where its build carries the
view core: apps/web's build, the computer's own) and the CAD app's page the MCP server reads (`mcp/`). Each file is put
with its type and how long it is kept: a file named by its content a year, `immutable`; the pictures a day; a page,
and anything else that keeps its name across deploys, `no-cache` (CloudFront's CachingOptimized keeps each as its
`Cache-Control` says, and asks the bucket again for a `no-cache` one). A put deletes nothing: a page loaded before
it still finds its files. At `/` a CloudFront function (`SiteRequest`) sends a browser with a session's cookie to
`/home` and shows any other the landing page, before the cache, so the cached landing page is everyone's.

*Security headers*, set where the answer is made, so each carries the policy of what it is: the front pages and their
files, a CloudFront response-headers policy (`SitePagesHeaders`: the Worker's pages' own, `default-src 'none'`, the
site's own script, style and pictures, never framed, `Referrer-Policy: same-origin`, `nosniff`, HSTS and
`X-Robots-Tag: noindex`), since an object in S3 carries no such header of its own; the viewer's files under
`/assets/*` and `/libcad/*`, another (`ViewerAssetsHeaders`), since a worker's policy is its script's answer's and
the viewer's workers need what its page does (WebAssembly, the bucket's links); and the viewer's page itself, the
function's (**The viewer's page**), since its policy names its inline scripts by their hashes and the bucket's
address, which only what reads the page knows.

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
Share and copy link, Copy share link, Stop sharing and Delete, the guide when the home is empty, a document named in a
prompt by its link, and a visitor's page not live. No drawing of a model is made here yet (`/api/derived` and a
document's exports answer 501): the page says so where it would draw one, and everything else of it works.

**Its package** (`scripts/deploy/hosted_aws.py package`) is the service and the modules of cad it imports, found by
importing it, compiled for Python 3.13 (a start reads no source), with cad's version beside them, in a zip whose
bytes depend on its contents alone (about 2.0 MB, half of it the command's catalogue and parsers, which the tasks'
verbs and the MCP server's verb tools are read off): no numpy, no kernel, no page, none of `cad_fun/work`. It is
imported with nothing beside it before it is used. The API function, the events function, the publisher, the
sweeper and the `finish` function run the one package, each from its own entry.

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
| `POST /api/tasks` | starts one: `{"kind": "build", "name", "code"?, "model"?}` or `{"kind": "inspect" \| "snapshot" \| "export" \| "dfm", "source", ...the verb's arguments, "dst"?}`; `202 {"id", "state"}` |
| `GET /api/tasks/<id>` | `{"id", "kind", "state", "created", "started", "ended", "timings", "result" \| "error"}`: `state` is `queued`, `running`, `done`, `failed` or `canceled`, its `result` or `error` there once it has ended |
| `DELETE /api/tasks/<id>` | cancels it: one that waits is canceled at once, one that runs is asked to stop, which its function hears within a second and answers by killing what it started; `202 {"id", "state"}`, `409` for one that has ended |

`POST` and `GET` take `?wait=<seconds>`, 20 at most (the API function's own time is 29), and hold the answer until
the task ends or the wait runs out: a `POST` whose task ended in time answers `200` with the task as `GET` reads
it, so a short task is one round trip. A verb that reads needs `cad:read`; a build, and an export that names a
destination in the account, `cad:build`; a task is canceled by the scope that started it. A task is its account's:
another's is a 404, as one that is not there. A task is kept a day.

*A build's input* is one module: `name`, its file's name in the account (`robots/arm.py`); `code`, its text (a
million characters at most), kept among the account's bytes before the task is written, so the task holds its digest
and the built document its source; and `model`, the function to build (`cad build FILE.py::MODEL`'s `MODEL`), which
may be left out where the module declares one. A build that sends no `code` builds the text the name was last
built from (the tasks table's `script:` item names those bytes), and is refused (400) where the account has none.
*A verb's input* is its tool's as the command's own catalogue offers it hosted (`cad._mcp.catalog`, read by
`cad_fun/verbs.py`: the arguments are the command's parsers', never a second list): `source` names a document the
asker reads, as every caller of the service names one (`documents.named`): the account's own by its id, its link
(`<origin>/p/<id>`, or cad.fun's) or its name in the account (`robots/arm.xbf`), or another account's share by its
link or id; the rest are the command's options by their names (`query`, `camera`, `format`, ...), checked before the
task starts (400, in the catalogue's words). `dst`, on an export, is a name in the account of the format's kind: the
exported file is then committed there as a document.

*A result.* A build's is `{"document": {"id", "kind", "name", "location", "version", "new", "link"}, "report",
"warm", "left_out", "stderr"}`: `document` is what it committed (`name` its own file's, `location` the account's
name of it, `new` whether the account named no document so before, `link` its page), and `report` is what `cad build
--json` prints for the model, its files by their names in the account. A verb's is `{"json", "files", "document"?,
"stderr"}`: `json` is the command's own answer, and each file it wrote (a snapshot's PNG, an export) is `{"name",
"bytes", "url"}`, `url` a link that reads it from the bucket's temporary prefix for five minutes (signed at each
read of the task, for a day); an export with a `dst` answers its `document` instead. A failure's `error` is `{"reason", "message", ...}`: `message` is Python's own last line or the
command's own refusal, `reason` the command's (`failed`, `usage`, `invalid_argument`, `wrong_type`, `not_found`) or
the service's (`missing_package`, `timeout`, `too_large`, `canceled`, `not_started`, `lost`, `internal_error`), and a
build's carries the build's own words in full (`error`, the model's frames) and the end of what it wrote (`stdout`,
`stderr`). `timings` splits the task's time: `queued` (from the API's write to its function taking it: the
invocation's wait, and an instance's start where none was warm), `cold` and `init` (whether an instance was started
for it, and how long its process took to be ready), `prepare`, `run` and `keep` (placing the files, the command,
writing what it made), `work` (the function's whole) and `settle` (the service's part: checking and committing).

*The record* is the stack's tasks table (`account`, `sk`; each item deleted at its `expires`): `task:<id>`, the
task (its request, state, times, result or error as JSON; a result over 200 KB is an object of the temporary prefix
instead); `run:<id>`, one for each task of the account that has not ended; `lock:<name>`, the build of a module
going now; and `script:<the name's SHA-256>`, the bytes a module's name was last built from, kept with no end. A
state moves by a conditional write, to its end by whoever ends it first.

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
takes it, and the reads of the task's two marks: `started`, which the function that takes the task writes (an
invocation delivered twice finds it and stops), and `cancel`, which the API writes where the task is asked to stop.
The function writes what its run made (`out/<name>`), then its answer (`result.json`: its state, its result or
error, its timings).

*Settling* (`Tasks.settle`) is the service's: a task is brought up to what its prefix holds whenever it is read
(a `GET`, each turn of a `wait`), and when its invocation ends: Lambda sends every invocation's end to the `finish`
function (`cad_fun.tasks.finished`, the API's package and role), so a task nobody waits for is settled too, and one
whose function died is failed at once (`lost`; `not_started` where no instance took it in five minutes) and not at
its deadline. What a function left is the account's own word and is checked as such: the answer's shape and size,
each file's name, and its size and SHA-256 as S3 holds them, never as the answer claims them. A build's document
(its file, copied within the bucket to the account's bytes by its SHA-256, with the module's code the API kept as
its source) and an export's with a `dst` are committed here, through the one path every commit takes
(`documents.commit`, which `POST /api/documents` and `cad_push` call): the next version of the account's document of
that name, found by the name's claim item, or a new one, and one change in the account's feed, which the publisher
says to every connection that watches the document or the home. A page that has a model open therefore hears its
build's version on the event socket as it hears any other commit, about a third of a second after the commit. One
settles a task at a time (a conditional claim), an ended task is never settled again, and
the `finish` function believes a record only by the task's own word, a random key the API made for that invocation
and keeps as its digest. A task whose function never answers and whose end never arrives is read as `failed` once
its deadline has passed (the function's timeout and five minutes to start).

**Limits.** One build at a time for a document: a second build of a module while one waits or runs is refused (409,
naming the first). An account runs at most six tasks at once, two of them builds (429, `Retry-After`, the tasks it
runs listed): the count is read before the task is written, so two requests at the same instant can pass it by one.
Across accounts, each function's reserved concurrency is the ceiling (the stack's `BuildConcurrency`, 10, and
`ReadConcurrency`, 20): an invocation past it waits in Lambda's queue for at most five minutes, then is dropped and
its task reads `not_started`. A build has 900 seconds and 10,240 MB, a read 300 seconds and 4,096 MB, each 2 GB of
scratch; a build commits a document of 300 MiB at most; a read answers 32 files and 500 MB at most.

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
  kind of read is one row of `read.KINDS` (the command it runs): the pieces a page draws a document from will be one
  more row, answered the same way.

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

**The CAD functions' image** (`apps/hosted/aws/Dockerfile`) is `python:3.13-slim` (Debian) for Linux x86_64 with the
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

**What a build may import** is what the image holds: `cad`; the `build123d` extra (build123d, the OCP kernel,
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
of which S3 still refuses without a link the API signed. The command runs in a process of its own whose environment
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

**The stack** (`apps/hosted/aws/template.yaml`, plain CloudFormation, one a stage: `cad-fun-staging`,
`cad-fun-production`, or a trial's own name, deleted when the trial is done): the bucket (private, TLS only, its
lifecycle rules, CORS for reads and uploads), the tables (deletion protection and point-in-time recovery in production), the API
function, its log (two weeks), its role (it reads the accounts' bytes, the site and the tables; it writes the
accounts' bytes, by the links it signs and as the MCP server, their documents, feed and settings, and the MCP
server's views, and nothing else)
and the HTTP API in front of it (one `$default` route to the function; its own `execute-api` address answers as
CloudFront's does, every route asking who calls); the sign-in section, marked apart: sign-in's four tables, what the
API function may do beside its reads (write sign-in's tables and the tokens table, call the sweeper, read its secrets'
path, and mail from `MailFrom` alone: it deletes no byte); the sweeper's section: its function, log and role (it reads
and deletes an account's rows, each table by its key or index, its bytes under `accounts/`, closes its sockets and
calls itself again, and nothing else), and the hourly rule that calls it; the event socket's section: the WebSocket
API, its three routes and its stage, the events function, the connections table, the feed table's stream and the
publisher it calls, each function with a log and a role of its own (the events function's reads who is asking as the
API function does, and holds no secret); the CAD functions' section, marked apart: the image's repository and the
tasks table (both there from the first step), what the API function may do for a task (ask either function, and
sign, read and clear what is under a task's prefix; a task's commit is the API's own), and, once the stack is given
an image (`ImageUri`): the `finish` function, the network (a VPC, two private subnets, one route table, the gateway
endpoint for S3, a security group), the two functions, each with its log and its role, the policy of what Lambda
does in their name, and each one's invocation settings (no retry; an invocation not taken in five minutes dropped;
every end sent to `finish`); and CloudFront: the static site from `site/` through an origin access
control, the default (its landing page at `/` by the function `SiteRequest`, its pages' headers by a response-headers
policy, the viewer's files under `/assets/*` and `/libcad/*` by another: **The static site**); `/api/events` through its own CloudFront function, a handshake to the WebSocket API and
anything else to the HTTP API; `/api/*`, `/p/*` and sign-in's paths (`/signin*`, `/signout`, `/device*`, `/account`,
`/oauth/*`, `/.well-known/*`, `/v1/*`, `/mcp`) and the viewer's page at `/home` from the HTTP API, never cached, every header but `Host` sent on, and a
CloudFront function that sends the host a viewer asked for as `x-forwarded-host`, which the links name, and the
viewer's address as `x-viewer-address`, beside the origin secret, the HTTP API's origin's own header, which vouches for
it. The stack is made in two steps (its bucket first, since the function's package is kept in that bucket and the
template is read from it; then everything). The API function is told the tasks table and, where the stack has them, the two functions (`TASKS_TABLE`,
`BUILD_FUNCTION`, `READ_FUNCTION`): without them it offers no task and lists no CAD tool. Nothing in the stack costs
anything while it is not used, but what its bucket, its tables and its repository keep. A later stage adds a custom
domain (CloudFront's aliases and certificate) beside these, behind a parameter.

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
shortens it; `warm`, the warm-up alone; and `delete` for any stage but production, and
the operator's `secrets`, `token`, `seed`, its `--document` a document's next version, `site`, the static site
built for the stage and put in the bucket (**The static site**), `end`, a session or personal token a file holds ended and the file deleted,
and, on any stage but production, `session`, a browser's cookie for a test where no provider is set up); from GitHub, `Deploy Hosted (AWS)`
(`.github/workflows/deploy-hosted-aws.yml`), with the role
`apps/hosted/aws/deploy-role.yaml` makes, taken through GitHub's OpenID Connect token by the runs of the GitHub
environment `hosted-aws-<stage>` alone: no AWS key is stored. `apps/hosted/aws/README.md` says how.

**Tests** (`tests/python/hosted/test_aws_*.py`, in CI's `hosted` job): the storage, each route through the
function's adapter, sign-in (`test_aws_auth.py`: who is asking, the router's refusals, the authorization server, the
device flow, email codes, GitHub, sessions, tokens and the account), the event socket called as API Gateway and the
feed's stream call its functions (`test_aws_events.py`), the MCP server (`test_aws_mcp.py`: the transport, the
tools and their refusals, views, the tunnel, and the CAD tools over the tasks: a verb answered as the command
answers it, a picture carried as an image, a task that outlasts a call waited for, MCP's own tasks), tasks
(`test_aws_tasks.py`: each route and refusal, a task's life, the limits, what a function left checked and settled,
an invocation's end believed by its task's key alone, a build asked again without its text, an account forgotten,
the template's names and the CAD functions' roles) and the CAD functions (`test_aws_work.py`: a task started through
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
route, a watch and a change in a process with nothing but itself and the stand-ins on its path. No test reaches AWS.

**Not built yet on AWS:** the account's usage and limits (`GET /v1/account` answers no plan, limits or usage: there
are no quotas yet); signing a client in by `private_key_jwt` (not offered: the metadata does not name it); the city
and country of a device flow's address on its page; a client of the tasks (`cad build --remote` and a verb on a
link have no client of `/api/tasks` yet); a build of a module that reads
another file of the account's (a build has its one module), a build's other documents (a child model's, a derived
file's) and the pieces a page draws a document from (one more kind of read); a build function sized to its build (a
small one pays for ten times the memory it uses); a cap on the workers an instance keeps (each module built in an
instance leaves its worker there until the instance ends: 948 MB after builds of several modules, of the 10,240 a
build function has); an image whose first read costs no account a wait without the deploy's warm-up (a new instance
in a zone the warm-up did not reach still fetches what it reads); a read of a document of more than 64 files;
the CAD app's sync over `events.since`; a visitor's watch
of a shared document; the `settings` event; the artifact store (`/api/derived`) and a document's exports (`GET .../export`), so the viewer's page draws no model
yet, and says so; a document's pictures and counts of parts; reports and takedowns; a custom domain; an
index of the documents that name each byte, which a sweep of an account of very many documents would need (each run
reads all of an account's documents).
