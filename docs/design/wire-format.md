# Wire format

A page of [the design documentation](README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

**The HTTP API.** Everything a page calls is under `/api`: one service (`cad/_service/app.py`'s `Service`: one
route table, `ROUTES`, the refusals every route shares -- no route, a method not taken, a route of a feature the
service has none of, a request that is wrong -- and the handlers written once: who the service is, the settings,
the home, a document's read, files, picture, preview, deletion and export, what a page draws, the event socket's handshake), answered over a backend (`cad/_service/backend.py`: the functions each
implements -- a computer's is `cad/_viewer/local.py`, over what `cad/_viewer/http_app.py` keeps; the hosted
service's is its own); what the wire fixes -- the refusal, the header a change carries, a body's ceiling, a change's
shape -- is `cad/_service/wire.py`. The pages are at the
root -- `/` the home, `/p/<id>` a document's page (`/<id>`, its address in a release before, sent on to it), `/app`
the CAD app's module a card's shell imports. The API has no
version number: the page, the CAD app and the viewer service ship together in one release, and the API is that release's
own: it changes with them, and nothing outside the release reads it. A document is read, its files sent and its
changes streamed by the routes of **The document routes and the event socket**, and the home read a place at a time by
those of **The home**, below. The one route outside `/api/...` the viewer service keeps is the hand-over to a page of an
earlier release (**The hand-over**, below). Every answer is JSON but a file's bytes, a read of derived pieces and
the event socket; every refusal is `{"error", "hint"}` -- what is wrong and what to do -- with its status: 400
for a body or query the route cannot read, 403 for a file the viewer service may not read (`code`
`unreadable`: another program holds it, or this account may not read it), 404
for an unknown route or id (a document's names the `path` of the file it was, where the viewer service knows it), 405
naming the methods the route takes (`Allow`), 413 for a body over its route's limit, 409 where
the viewer service's state refuses a change: a telemetry answer to a viewer service that keeps no usage stats
(`settings`), an export of a session
that restarted or of a source that changed since the page showed it, 410 for an export's file
already fetched or past its window, and 422 for a kernel document its reader cannot read, asked to make what a page
draws of it. Every request that changes something (POST, PUT, PATCH, DELETE)
carries `x-cad-viewer`, the gate a cross-site form cannot pass (403 without it). Every route takes the same
credential (the session cookie a link gives, or the token) and the same gates; none answers with `Access-Control-*`.

**The hosted service** answers the same API from an account's documents ([hosted.md](hosted.md)): a document's read has no `local`, a file's bytes are a `307` to a short-lived link that reads them (its
`x-cad-version` the file's version, its SHA-256), `GET /api/server` answers `platform` null and names the features it has (`features`: an account's, and tasks; none
of a computer's), and a route of a feature it has none of (`/api/projects`, `/api/local/...`) is refused in
the API's one sentence for that (501, `code` `absent`: `<path> is not offered by this service`), as a computer's
service refuses a route of an account's (`/api/uploads`, `/api/tasks`). What a
page draws (`/api/derived`) and a document's export are answered there as here, below; a row of its home says a
`picture` and `parts` as a computer's does, of pictures the service draws itself (`POST /api/home` `picture` is
refused of every document there), and its `opened` is null.

**The document routes and the event socket.** One read for every type of document, one route for its files'
bytes, and one event socket per page for everything that changes (`_viewer/document_files.py`, `_viewer/watcher.py`):

| Route | What it answers |
| --- | --- |
| `GET /api/documents/<id>`, `GET /api/documents?path=<absolute path>` | the document (the read, below), known by its id from then on: a file named by its path is registered as a page's open registers it, and a model built from code is its `.xbf`, read the same whether it is named by its id or its path. 404 `{"error", "hint", "path"?}` for an id that names nothing now (`path` the file it was, where the viewer service knows it), 400 for a path that is no CAD file (a hidden name, another extension) and for no path at all, 404 for one that is not there |
| `GET /api/documents/<id>/file?name=<name>` | one of the document's files, by the name its read lists: its bytes, sent as data (`nosniff`, a sandbox) of its type's media type (`cad.registry`'s `mime`, a STEP's `model/step`; a model's `.xbf` and a file of no type `application/octet-stream`), `x-cad-version` the file's version and `etag` that version quoted, a `Range` answered with `206` through the CAD app's tunnel alone (below: a file's bytes), the whole file over HTTP, as RFC 9110 allows; a name the read does not list now is a 404 (no path a request names is opened), and a file this account may not read a 403 (`code` `unreadable`). 400 without `name` |
| `DELETE /api/documents/<id>` | the document deleted, answered `{"id", "gone": true}`: on a computer its file is removed from the disk, with what cad keeps of it (its entry of the library, the ids its builds said, the cache's folder of it: its count, its picture, its kept exports). Only a file the home lists is deleted so (one the library knows, or one a project's folder holds; any other is a 403, `code` `not_listed`), only the document's own file, never a folder; a file that cannot be removed is a 403 (`code` `undeletable`). A project is never deleted: `DELETE /api/projects/<id>` un-lists it, and nothing in its folder changes |
| `GET /api/documents/<id>/thumbnail` | its picture of its file as it is now: the PNG the viewer service drew when a page showed it, or a board's or a schematic's as its page kept it (`POST /api/home`'s `picture`) (a `?v=` the page adds is ignored: it keeps an older picture out of a cache); a document that is none is the 404 of every route of one, and one with no picture yet a 404 that says so |
| `GET /api/documents/<id>/export?format=<format>&version=<version>` | the document written as `format`, the bytes `cad export` writes, of the `version` of its own file the page shows (**Exports**, [exports.md](exports.md)): of an `.xbf` or a STEP `step`, `stl`, `threemf`, `glb` and `xbf` (an `.xbf`'s and a STEP's own the file itself), of a mesh file the other two mesh kinds; asked with the `x-cad-viewer` header alone (else a 403), as a change is. Sent as a file is (`x-cad-version` the version it is of, a `Range` through the CAD app's tunnel), as the media type of the type it is written as (`cad.registry`'s `mime`: `model/step`, `model/stl`, `model/3mf`, `model/gltf-binary`, an `.xbf` `application/octet-stream`), named to be saved by that type's suffix (`content-disposition`). 400 for a format the kind is not written as, 409 (`code` `moved`, `version` the one it is in now) for a file in another version, 422 for a file its reader will not write, each `{"error", "hint"}` |
| `POST /api/documents/<id>/preview` | `{"values": {name: number}, "page": token}`: the model at those values, built in the live worker that holds its build for that page alone and written nowhere (**Parameters**): `{"preview": <the preview's read> + {"values", "basis", "seconds", "memo"}}` (`basis` the version of the document it was built from), `{"preview": null}` for the document's own values, `{"superseded": true}` for one a newer request replaced; refused with the viewer service's `code` (**Parameters**): a body of another shape is a 400 before anything else, and a document no live worker holds, of whatever kind, a 409 (`no_worker`). A preview is a document of its own id, `<id>~preview-<token>`: one file, its document's `.xbf` as that worker serialised it, written where the viewer keeps it while it holds it, read, sent and exported by the routes above and drawn from `/api/derived` as any document is, its version that file's, no picture, no `local`, never in a socket's changes |
| `GET /api/events`, upgraded to a WebSocket | the page's event socket (below); a name it cannot watch -- a document that is no document's id nor a preview's (`<id>~preview-<16 hex digits>`), a place that is none -- is refused alone, in its answer's `refused`, and the rest stand; the handshake is held to one set of gates in one order, by the API's one handler (`Service._events`, over `wire.py`'s checks): the credential; 426 (`upgrade: websocket`) for a request that asks no upgrade; 400 for an address naming anything but the `token` every route takes; 403 for a browser's page of another origin; 426 for a WebSocket version other than 13 (`sec-websocket-version: 13`) and 400 for a handshake the RFC does not allow; then the backend upgrades the connection, or answers 400 where the answer is one body with no connection of its own. A socket's messages and batches are read and shaped once too (`wire.socket_said`, `wire.Names.of`, `wire.batch`), and each backend's socket is its own: a computer's on its listener's connection, the hosted service's a WebSocket API's |
| `GET /api/derived?kind=<kind>&id=<name>&id=...[&doc=<id>&version=<version>]` | what pages draw of kernel documents, DXFs and GSL models, read from the disk cache, what it lacks of a document the read names made by that document's type (**What a page draws** and **A GSL model's field**, below) |
| `GET /api/home?place=<place>[&q=<words>]`, `POST /api/home` | the home's read of a place, and a change to what it shows (**The home**, below) |
| `POST /api/projects`, `DELETE /api/projects/<id>` | a folder opened as a project, a project forgotten (**The home**); the home's read is what reads them |
| `GET /api/server` | who this viewer service is and what it does for who asks (**The home**) |
| `GET\|PUT /api/settings` | `{"background": {"mode"}, "grid": {"show"}, "language": {"locale"}, "navigation": {"gizmo"}, "theme": {"mode"}, "telemetry": {"share", "reason", "policy"}, "auto_update": {"on"}, "share": {"on"}, "whats_new": {"seen", "release"}, "notices": {"dismissed"}, "community": {"donate", "discord"}}` (`telemetry` null where the viewer service keeps none, `saved` beside it after a change; `theme` the views' theme, `"system"`, `"light"` or `"dark"`, null until chosen; `auto_update` whether cad updates itself, null where it cannot, and for the CAD app; `share` whether sharing is on; `whats_new` the releases whose What's new the person has seen; `notices` the project's notices the person dismissed, by their slugs; `background` the model area's Background, `"system"` (the default: the app's theme), `"light"` or `"dark"`; `navigation` the control a 3D view's corner draws, `"axes"` (the default) or `"cube"`; `grid` whether its 3D views show the floor grid, on by default; `community` whether the views' navbar shows its Donate and its Discord button, each shown until Settings hides it), the person's, one for every view; PUT takes the same shape, or a part of it (the read-only `reason`, `policy` and `release` ignored; `seen` and `dismissed` added to what is kept, never taken from), and answers the whole (a change with any part refused changes none of it), and every page's event socket says it (a `settings` event) |
| `GET /api/feedback` | what the service adds to a person's report: `{"source", "version"?, "platform"?, "app"?}` (`source` `viewer` or `app`, the CAD app's page; a computer's service names its release, its platform and the agent app its telemetry counts the asker under, the hosted service its release alone) |
| `POST /api/feedback` | a person's report from the page's feedback dialog, `{"kind", "message", "email"?, "language"?, "alert"?, "screenshots"?, "include_context"}` (the message may be left out where an `alert` is given; 5,933,440 bytes at most, what one request on AWS carries less its wrapping and what the service adds; up to three `{"type", "data"}` screenshots, base64, 4,376,352 bytes at most decoded, which a page keeps to 4 MiB together), forwarded to the API's `POST /v1/feedback` with the service's `source`, `version`, `platform` and `app` (the viewer service's **HTTP**, [viewer-service.md](viewer-service.md)): the API's own answer, `201 {"id"}` or its refusal (`400`, `413`, `429` with `Retry-After`, `503`), else `502 {"error": "unreachable"}` |
| `GET /api/look/environment` | the Radiance image of the regular modes' look (below) |
| `POST /api/local/reveal`, `/clipboard`, `/pick`, `/activity`; `GET /api/local/link`, `/open-in`; `POST /api/local/open`, `/update` | what a local viewer service does on this computer (**This computer's routes**, below) |

The read is one shape for every type: `{"id", "kind", "name", "version", "files", "artifacts"?, "exports"?,
"facts"?, "build"?, "parameters"?, "local"}`. `kind` is the file's (by its extension: a model's document is an `xbf`, whoever
made it); `name` its file's name (a document or a root its file names none of is named by that name's stem, as
`cad inspect` names it). `files` is every file a page reads the document from, `{"name", "size", "version"}` each,
the document's own first, each named by its path from the document's folder, `/` between folders (`..` steps where
it is outside it): the file itself of a model's `.xbf`, a STEP, a DXF, an STL or a 3MF; of a GLB, the file and the
buffers and images it names in its folder or below (`.bin`, `.png`, `.jpg`, `.jpeg`, `.webp`, `.ktx2`, names not
hidden), each by its real path too (a link that leads out of the folder names nothing), never one a URI spells with a
`\`, a `:` or a NUL, and none where its JSON is not glTF's shape (the GLB alone); of a GSL model, the model and the
files its field is made of (**A GSL model's field**); a KiCad board's or schematic's
project (**A KiCad document's project**); a robot's files (**A robot's files**). A file's `version` is its state from
one `stat` -- its inode, size, modification time and change time
(`<ino>-<size>-<mtime_ns>-<ctime_ns>`, hexadecimal, `ids.stamp`), an opaque string to a page, the same `x-cad-version`
its bytes are sent with and, quoted, their `etag`; a file rewritten with its time and size kept (`cp -p`, `rsync -t`,
a restore) or replaced by a rename is another version. On Windows it has no change time (`<ino>-<size>-<mtime_ns>`):
Python says the creation time there from one kind of `stat` and the change time from another, so a rewrite in place
that keeps its time and size is the same version there, as before; a rename is still another. The document's `version` is a digest of its files' names
and versions, which moves when any of them does. No file is hashed for either. `facts` is what a page needs beside
the files to resolve a type's names, where the type has any: a robot's `urdf`, `packages`, `references` and
`unsent` (**A robot's files**); a KiCad document has none. A read says nothing of a build: a page follows the
file a build writes (**The page's events**). `parameters`
is there while a live worker holds the build of a model's `.xbf`: each parameter its script declares,
`{"name", "value", "kind", "min", "max", "step", "unit", "writable", "reason", "source"}`, at the values that build
ran with, which a preview builds from (`[]` for none): `writable` whether a preview may set it at another value,
`reason` why not (`shared`, `expression`; null where it may) and `source` the file that declares it (**Parameters**). Neither is there because of how the document was named: a copy of a model's `.xbf`, or the
file once its worker is gone, has neither. What a page may ask of the document beside its files is its type's to
say (`cad._documents`), and the read carries it, so a page asks by what the read says and never by a kind's name:
`artifacts`, `{"kinds", "version"}`, the kinds of piece made of it for a page (**What a page draws**) and the version
they are of, which a read of them names -- its own file's, or the document's where they are made of every file it is
(a GSL model's field) --, there where its type makes any; and `exports`, `{"formats", "own"?}`, the formats the
export route writes it as (above, **Exports**) and the one of them that is its own file as it is, there where it is
written as any. `local`
is what this computer knows of it: its `path` (`/`-separated) and the `project` it is in (`{"id", "name", "root",
"folder"}` or null).

The event socket is `GET /api/events` upgraded to a WebSocket (RFC 6455, version 13, no extension and no
subprotocol: `cad/_viewer/websocket.py`, on the standard library). Its handshake passes every route's gates -- the Host
check, and the credential (a page's session cookie, held to `Sec-Fetch-Site` as every route holds it; the
`Authorization` bearer; the printed link's `?token=`) -- and one of its own: as a browser holds no WebSocket to the
same-origin policy, a handshake that carries an `Origin` (every browser's does, and no page can set it) is refused
(403) unless that origin's host and port are the request's own `Host`, or the first `X-Forwarded-Host` a reverse proxy
says it was asked as. Every message is JSON text, one frame or several; a binary message is refused (closed 1003), one
over 1 MiB (1009), one not UTF-8 (1007), a frame not masked or with bits no extension agreed (1002), and a frame that
does not come whole within ten seconds (1008). The page says what it watches and where it is:

```json
{"watch": {"documents": ["<id>"], "places": ["recents | starred | projects | project/<id>[/<path>]"]},
 "cursor": "<the last answer's cursor, or null>"}
```

as it connects and again, whole, whenever what it watches changes; and `{"keepalive": true}` now and then (every
four minutes, `@cad/core`'s `KEEPALIVE_MS`), so a proxy or a managed WebSocket service in front of the viewer does
not take the connection for idle. Each is answered with a batch, the shape `events_since` answers (below):

```json
{"events": [{"event": "document", "data": {"id": "<id>", "version": "...", "files": []}}],
 "cursor": "<opaque>",
 "refused": [{"kind": "document | place | watch", "name": "<what it named>", "error": "<why>"}]}
```

A watch is answered with the current state of what it names, in the order below, where its cursor is none or one
this viewer did not give for the same names (another start of it, another watch), else with what changed since the
cursor; then, as each change comes, a batch of it, each subject once at its latest state, never a backlog. A
keepalive is answered with an empty batch, and a message the socket cannot read with `refused`'s `{"kind": "watch",
"error"}`, which changes nothing. `refused` is there only where something was: a name the socket cannot watch is left
out and said once, the rest stand, as the CAD app's sync says it. The watch is its own subscription: no session is
kept of it, and what it names is watched while the socket is open, every document as a page's (**The workers and the
viewer**: a watched model keeps its worker; a browser page's socket shows its documents in a page). A `document` whose
file is gone is `gone` and is looked for at the path it had: its listing comes when the file is back. A page that
connects again with its cursor misses nothing. The viewer pings a socket that has heard nothing for 15 seconds
(a browser answers by itself), well inside the minute a reverse proxy commonly lets a connection idle. It closes the
socket when the viewer service stops (1001) and when the page token is replaced (`cad server --rotate-token`; 1008),
before it says anything more; a page's close is answered with its own. A reverse proxy in front of the viewer passes
the upgrade on (nginx: `proxy_http_version 1.1`, `proxy_set_header Upgrade $http_upgrade`, `proxy_set_header
Connection "upgrade"`, and `X-Forwarded-Host` where it asks as another host): **The viewer service**'s
reverse-proxy note in [viewer-service.md](viewer-service.md#behind-a-reverse-proxy).

| Event | Data | When |
| --- | --- | --- |
| `engine` | `{"instance", "identityToken", "release", "update", "notices"}`: the viewer service's facts, as `GET /api/server` and `POST /api/local/update` say them | first, then when the update or the notices change |
| `document` | `{"id", "version", "files", "facts"?}`, the read's; `{"id", "gone": true}` once its file is not there (and the listing again when it is back) | at the start for each `doc`, then when any of its files changes, is added or goes |
| `home` | `{"place", "revision"}`: the `revision` the home's read of the place answers now (**The home**), null for a place that names nothing (a project forgotten, a folder gone) | at the start for each `home`, then when it moves |
| `settings` | `GET /api/settings`'s answer | at the start (last), then when they change: another page's change, a command's |

One thread of the viewer service looks for every change on behalf of every socket (`_viewer/watcher.py`): it holds the state
of each path what the sockets name depends on -- each document's files and the paths its listing looked for and did
not find; a place's records and its rows' files (**The home**) -- and states them again twice a second, reading each
document's build from the workers' record at each look; the viewer service's facts and the settings, which no
record announces, are read again every two seconds while a socket is open, and at once after a change made through
the viewer service. It reads and states no file while it holds what the sockets
read: a file that is slow to answer (a share that hangs) holds up no socket, no settings change and no new page. It
starts with the first socket and stops with the last. A caller that cannot hold a socket reads the same events
(`CadApp.events_since(documents, places, exports, cursor)`, over `Watcher.since`): `{"events": [{"event", "data"}],
"cursor"}`, what it names now when it gives no cursor (a socket's first answer), else what changed of it since the
cursor it gave, and the cursor to give next; a name that is none (an id that is no document's, a place that is none,
any export job) is left out, the rest answered, and said in `refused`, `[{"kind": "document" |
"place" | "export", "name", "error"}]`. A cursor is opaque and this viewer service's own: one of another viewer service or of an
earlier start, one it never gave, or one given for other documents or places reads as none, the current state of
all it names. What it names stays watched for ten seconds after each read. The watcher's thread, and every look it
makes for a caller's read, run as no caller: what it finds is every reader's.

**What a page draws.** What a page draws of a kernel document (an `.xbf`, a STEP) -- its structure and its parts'
meshes -- and what a pick measures of it (a part's whole element table), and a DXF's drawing, are made by the
backend, and the page only reads them: it derives none of it and writes nothing back
(`@cad/core`'s `lib/derivedClient.js`). Here the backend is this route
(`_viewer/derived.py`): a store of bytes by name, read, and the maker of what the store lacks -- a read that names its
document and the version of its file the page holds has the document's structure and its parts' meshes made by the
document's reader where the store holds none (`_viewer/making.py`, below). The viewer service's own process reads no
document. A piece is named by its `kind` (`structure`, `mesh`, `elements`, `drawing`, or a GSL model's `field` and `texture`, below: any other a 400) and its `id`,
text of up to 512 characters made of what the piece is of (a structure's is `<format>:<the file's version>:<stem>`, its
format `xbf` or `step`; a mesh's, and a part's element table's, `<geometry key>@<tessellation>`; a DXF's drawing's
`dxf:<the file's version>:<stem>`, its bytes libcad's drawing of the file, which the page draws as it draws one it
reads anywhere). A part's element table is
libcad's `elements` of it (JSON: `faces`, `edges` and `vertices`, each element's facts by its ordinal, as a pick
answers them), which the page reads at its first pick in the part and answers every pick in it from. A `producer` a page names (the module it reads with) is not looked
at here: every piece is the library's, whatever page reads it; the hosted service keeps a page's pieces by it.

- `GET /api/derived?kind=<kind>&id=<name>&id=...[&doc=<id>&version=<the file's version>]`, up to 256 names: every
  piece asked for in
  one answer (`application/octet-stream`), in the order asked. Each is four bytes, little-endian -- its length,
  `0xFFFFFFFF` where none is held, or `0xFFFFFFFE` for one the answer left out, which the page asks for again: a
  piece that would take the answer past 32 MiB, its lengths among them, and every name after it, the answer's first
  piece but; and, of a read that names its document, a piece being made -- then that many bytes. **Made on a miss**:
  where such a read asks for the structure of the version it names or the mesh of a
  part at cad's tessellation, and the store holds none, the viewer service asks the document's reader to make the
  version's structure and every part's mesh (the reader's `pieces` read, `cad._engine.holding`: each kept where the
  reader keeps its parts as it is made, so the next read finds it), starting the reader where none runs, else, where
  no reader can be had, a process of its own that reads the file once (`reading --once`). One job a document's
  version, whatever it is asked for, and at most a few documents at once (each one's parts meshed on its reader's
  threads), so a page that asks for 500 meshes starts one job. A part's element table is made at its first asking,
  not with the rest: the tables asked of a version while its reader makes others are asked of it together next. A
  DXF's drawing is made as a document's structure is, of the version the read names and where the store holds none,
  always by a process of the viewer service's own that reads the file once (`reading --once`, which draws it): a DXF
  has no reader. A read whose every piece is still being made waits up
  to a second for one before it answers, and the page asks again, a little later each time, up to a second apart. A
  part the version does not hold, or a version the file is no longer in, is none and starts nothing (the page opens
  the document again); a document its reader cannot read is a 422 (`{"error", "hint"}`, the reader's words, which
  the page shows; where what stood in the way is no fault of the document's, also `"code"`, and `"integration"`,
  the integration the piece's making needs and this install cannot run). A read without `doc` reads the store
  alone. A read may ask for less than 32 MiB
  (`x-cad-answer-bytes: <bytes>`, never more): the CAD app's tunnel (`cad/_mcp/tunnel.py`) asks one host reply's
  worth less the lengths, so a long batch comes in many reads and only a first piece longer than that comes alone, a
  range at a time, each later part naming the first's `etag` (the answer's digest: the same pieces are the same
  bytes). Nothing is written through the route: any other method is a 405. The hosted service answers a page's read
  of a revision's pieces alike, and the page reads both with one client (`@cad/core`'s `createDerivedClient`); the
  names and answers each is held to are one table, `packages/core/src/lib/xbf/derived-wire.json`.

  *On the hosted service* ([hosted.md](hosted.md), **What a page draws**) the answer's bytes are made by the same
  code (`derived.answered`, `making.Asked`) over pieces a function makes with the viewer's own maker; what differs
  is beside the wire. The file's version in a piece's name is the SHA-256 of its bytes. A read names its document
  (`doc`), which says whose pieces are read; one that names none is answered that none is held. The pieces are made at the document's
  commit, and a miss starts them for its owner; for a visitor of a shared document only where no making of them
  was ever tried, and otherwise a visitor whose document has no pieces is answered 501. An answer carries 4 MiB at most where a computer's carries 32 (a function's answer is small), the
  rest `0xFFFFFFFE` as ever, and a first piece larger than that is a `307` to a link that reads the same answer.
  A making the account has no seconds left for in the hour is a 429 with `Retry-After`.

The pieces are kept as the command line keeps a part's mesh (`parts/` in the cache folder, `kept.Parts`: one file a
piece, written whole and moved into place, a file that is not whole no piece, each read a use), in this install's
reader's folder, named by its mesher's numbers (**Mesh**), which every install on the computer that meshes the same
bytes shares, whatever its release. A mesh is read by the part's geometry key at the reader's tessellation (a mesh at
any other is none), and a part's element table beside it, under the rules facts are made by
(`mesh_format.FACTS_VERSION`, `giving.kept_elements`), and a DXF's drawing under the build of libcad that drew it
(`giving.kept_drawing`), so a page draws the very mesh a still, an export or an inspection meshed, and one a script's worker
meshed behind its run. A structure is read under what decides its bytes, the structure's number, the OCCT release and
the tessellation (`mesh_format.structured_by`, `giving.structure_name`), as a reader made it or a script's worker
wrote it of each `.xbf` its run wrote ([workers.md](workers.md) **What a page reads of a run's document**), so a page
that opens a model a run built waits on nothing. `cad cache prune` holds the reader's folder to one size, the least
recently used first, and removes any other reader's, the folders the pages of earlier releases kept their own pieces
in among them.

**The home.** The home shows one place at a time beside the projects, and reads it in one request
(`_viewer/home.py`): `GET /api/home?place=<place>`, where a place is `recents` (the library's files: a CAD file a page
opened or a person starred, a model's `.xbf` a run wrote; starred first, then by last activity, the later of when a
page opened it and when it changed, at most 200), `starred` (those a person starred, by last activity, at most 200),
`projects` (no rows: the projects alone) or `project/<id>` and `project/<id>/<path below its root>` (one folder of a
project: its subfolders, then its files, each in natural order, none whose name is hidden, at most 2,000 entries,
folders first; a file of any extension, one no page reads as no document). A place has one name: a project's top
folder is `project/<id>`, and `project/<id>/` is none. Every place answers one shape, with a search or with none --
here a project's top folder:

```json
{"place": "project/<project id>",
 "q": null,
 "rows": [{"id": "<id>", "kind": null, "name": "parts", "path": "C:/Users/me/work/parts",
           "project": {"id": "<project id>", "path": "parts"}, "folder": true, "gone": false,
           "version": null, "size": null, "updated": null, "opened": null, "starred": false, "picture": null, "parts": null},
          {"id": "<id>", "kind": "step", "name": "bracket.step", "path": "C:/Users/me/work/bracket.step",
           "project": {"id": "<project id>", "path": "bracket.step"}, "folder": false, "gone": false,
           "version": "<the file's version>", "size": 48213, "updated": 1764000000.25, "opened": 1764000100.5,
           "starred": true, "picture": "1764000100750", "parts": 12}],
 "recent": [{"id": "<id>", "kind": "xbf", "name": "arm.xbf", "path": "C:/Users/me/work/parts/arm.xbf",
             "project": {"id": "<project id>", "path": "parts/arm.xbf"}, "folder": false, "gone": false,
             "version": "<the file's version>", "size": 20480, "updated": 1764000200.5, "opened": null,
             "starred": false, "picture": null, "parts": 3}],
 "projects": [{"id": "<project id>", "name": "work", "root": "C:/Users/me/work", "created": 1764000000.0,
               "opened": 1764000100.0, "missing": false}],
 "truncated": false,
 "revision": "3f2a9c1b0d4e5f60"}
```

`q` is the search's words, null with none. `rows` is the place's list. `recent` is what a project's top folder leads
with: the library's files of that project that are below its top folder and not in it (its `rows` list those), the
latest activity first, at most 200 of this project's; it is `[]` for every other place -- a folder below the top,
`recents`, `starred`, `projects` -- and for a search.

A row is the same in every list, a file's or a folder's: its `id` (a file's document id, by which `GET
/api/documents/<id>` reads it, whatever place listed it; a folder's by the same formula), its `kind` (by its
extension, as a document read's; null for a file no page reads and for a folder), its `name`, its `path` (absolute,
`/` between folders on every system, a drive's letter kept: the library's in Recents, Starred and `recent`, as a
project's folder reached it in its own), the `project` it is in and its path below that project's root (null for
none), whether it is a `folder`, whether it is `gone` (a file the library keeps that is not there now: Recents,
Starred and `recent` list it, with no version, size or time, and as it is once it is back), its `version` (the file's
state token, the one a document read lists it at), its `size`, when it changed (`updated`, in seconds), when a page
last opened it (`opened`, null for never) and whether a person starred it (`starred`), the library's; and of the file
as it is now, the cache's: its picture's token (`picture`, which changes with each other picture kept, for `GET
/api/documents/<id>/thumbnail?v=<picture>`; null for none of this version) and how many part occurrences it holds
(`parts`, null where none was counted). Nothing is read of a file to list it: one `stat` each. `projects` is every
project (`{"id", "name", "root", "created", "opened", "missing"}`, `missing` where its folder is gone), the latest
activity first: when it was opened as one, or a file in it was opened. `truncated` says the place held more than it
lists: more rows, or more of `recent`, than their most; a folder of more than 20,000 entries, of which the listing
reads no more; or a folder that took longer than 1.5 seconds to list, or as long again to state its files (a share
slow to answer), of which what was read by then is listed. `revision` is a digest of the rest, the one the place's
`home` event carries (**The document routes and the event socket**): a page reads the place again only when that
event says another. A project whose folder is gone answers its place with no rows; a place that names nothing is
404 (`{"error", "hint"}`: a project forgotten, a folder not in it) and 400, naming the places there are, one that is
none (no `place`, a project that is no id, a path absolute, ending in `/` or with an empty, `.` or `..` part); the
event socket and the CAD app's sync refuse the same names. A search is a place's with `&q=<words>`: of `recents` or
`starred`, its rows whose name or path holds every word; of a project's folder, the files anywhere below it whose path
below it holds every word, flat, by a walk of at most 1,000 files, 24 folders down and 1.5 seconds that enters no
hidden and no build or dependency folder (`truncated` where it stopped early); whatever the case of either. It answers
its words in `q`, one space between, and `"revision": null`: nothing watches a search, and a page asks it again as
the person types or when its place's revision moves. A search of `projects` is a 400.

A change to what the home shows is `POST /api/home`, of a document by its id, answered `{"row": <its row as it is
now>}`:

```json
{"action": "star", "id": "<id>"}
{"action": "unstar", "id": "<id>"}
{"action": "opened", "id": "<id>"}
{"action": "picture", "id": "<id>", "png": "<base64 of a PNG, at most 512 KiB>", "version": "<the file's version>"}
```

`opened` is a page's open of it: its library entry, made where it had none, and counted where usage is.

**One maker per kind: whoever draws a kind makes its picture.** The backend draws and pictures what it reads (models,
meshes, drawings, robot descriptions): the viewer service draws such a document's picture (480 by 320, the model
framed whole from the default direction on nothing, a drawing on its paper) when a page opens it or reads what it
draws of its file's version now (`/api/derived`, a file of the document). A board or a schematic is drawn by the
page's own reader, so the page makes its picture, as before, and posts it: `picture`, with the `version` of the file
it drew (its `x-cad-version`, quoted or not), kept only while the file is that version (one of other bytes is kept of
none; one that is the picture kept of that version, byte for byte, changes nothing, neither its token nor a revision:
a page sends one each time it shows the file). So `picture` is taken of a `kicad_pcb` or a `kicad_sch` alone, and refused (400, saying the viewer service
draws that kind's picture itself) of any kind the backend pictures. A page counts nothing: the viewer service counts
a kernel document's part occurrences from the structure it serves the page. Each picture and count is made once a
version and kept only while the file is that version, and each one kept moves the revision of every place listing
the file. A file that is gone is unstarred all the same, and any other change of it is a 404 (`path`
the file it was, where the viewer service knows it); a body with another action, or a key its action does not take, is a 400. `POST /api/projects` (`{"path"}`, a folder
opened as a project: `201 {"project", "made": true}`, or `200` with the project it is or is inside) and `DELETE
/api/projects/<id>` (the project forgotten, nothing in its folder changed: `{"projects"}`) are the home's too. Each
change made through the viewer service moves the revision of every place it changes at once, on every socket.

Everything the read answers is in files -- the library, the cache's notes, the ids the builds said -- so a command
reads a place with no viewer: `cad list [PLACE] [-q WORDS]` calls the same read over the same files (`home.State`) and
prints it, with `--json` the object above unchanged; a project's folder is named there by its path (`home.place_of`)
or as the place is. It asks no viewer and starts none, and a viewer that runs answers the same ([cli.md](cli.md)'s
**The home's commands**). `cad delete PATH` does by a path what the page's routes do by an id (`home.remove`: a
file the home lists deleted as `DELETE /api/documents/<id>` deletes one, a project un-listed as `DELETE
/api/projects/<id>` does), through the viewer service's door where one runs (`{"op": "delete", "path": <an absolute
path>}`: `{"ok": true, "removed": {"deleted": "file", "path", "row", "cache"} | {"forgot": "file", "row", "cache"} |
{"forgot": "project", "project"} | null}`, null where the path names nothing the home lists; with `"look": true`
nothing is changed and it answers `{"ok": true, "named": {"what": "file", "path", "there", "row"} | {"what":
"project", "project"} | null}`, what the command says before it asks), which then says every place again at once, and
else in the command's own process, which a viewer hears at its next look at the library's file.

What a place's revision is looked at by (`_viewer/watcher.py`): it is the place's read again, made only when what the
read depends on moved. On every look (twice a second), one `stat` each: the library's file; each project's folder,
for whether it is there and no more (the read says only `missing` of it, so an entry added to one project's top
folder reads no other place again); and, of a project's folder, that folder itself, by its state (its time, which its
entries added, removed or renamed move, and its own state token, so another folder put in its place is another
state). A system keeps a folder's time to a grain (milliseconds, two seconds on some), and an entry added within the
grain of a change already seen does not move it: for three seconds after a folder's time, that grain and a look
more, its place is read again at every look. That compares this computer's clock with the file system's: a folder on
a share whose clock is not this one's, by more than that, has no such second read. Then the files the read could
list, 256 a look, in turn: every file of the library that Recents, Starred or `recent` could list, those past their
most too, since one that changes rises into the list; and each file a folder lists. So a file written in place, or
one that is back, is seen within its turn: a look for up to 256 of them, and half a second more for each 256 beyond
(a library of 2,000 files: four seconds; a folder's 2,000 files: four seconds). The cache's notes, which only this
viewer service writes, it counts and does not state; a change made through the viewer service it is told of at once. A look costs a
place `recents` or `starred` one `stat` for the library, one a project and up to 256 for the library's files;
`projects`, one for the library and one a project; a project's folder, one for the library, one a project, one for
the folder and up to 256 for its files (and its library's files below it, of a top folder). No look walks a folder
or reads a file; the read made again when one moved lists the place's folder, one `scandir` and a `stat` a file,
within the bounds `truncated` says. A read that fails says nothing new and is made again at the next look.

`GET /api/server` is who this viewer service is and the features it has for who asks:

```json
{"instance": "<this start's token>", "identityToken": "<its code's>", "release": "0.12.0", "update": null,
 "notices": [], "platform": "darwin | win32 | linux",
 "features": {"computer": {"pick": true, "pickAny": true, "reveal": true, "link": true}, "openIn": {},
              "projects": {}, "previews": {}, "update": {}, "usage": {}}}
```

`instance` (a random token of this start of it: a page that sees another reloads), `identityToken` (its code's and
its page's), `release`, `update` (what the update button shows, null where cad cannot update itself) and `notices`
(the project's notices for this cad, `[{"id", "text", "url"?}]`) are the viewer service's facts, what the `engine` event says;
`platform` the system whose file manager Reveal opens. `features` says, as data, what a page would otherwise find
out by trying: one key for each feature the service has for who asks, its value what the feature says of itself
(`{}` for one that says nothing more), and no key for a feature it has none of. A page shows nothing of a feature
that is not named, and a route of one is refused in the API's one sentence (501, `code` `absent`). Whatever
differs between a computer's service and a hosted one is a key here, and nothing else a page reads says which it is:

| Key | A computer's | A hosted service's | What the service has, and what the key says |
| --- | --- | --- | --- |
| `computer` | `{"pick", "pickAny", "reveal", "link"}` | not named | a computer's own actions, each true where this computer has it: a chooser for the home's Import (`pick`), one chooser that takes a file or a folder (`pickAny`, a Mac's), a file manager Reveal opens (`reveal`), the page's link (`link`, `GET /api/local/link`); a document's read says the file it is (`local`) |
| `openIn` | `{}` | not named | it opens a document's files in the computer's apps (`GET`, `POST /api/local/open-in`) |
| `projects` | `{}` | not named | it keeps projects, folders opened as one (`GET /api/home?place=projects`, `/api/projects`) |
| `previews` | `{}` where a viewer service's engine builds them | not named | a model built at other values of its parameters (`POST /api/documents/<id>/preview`) |
| `update` | `{}` | not named | cad updates itself (`POST /api/local/update`) |
| `usage` | `{}` where whoever asks has a recorder | not named | usage counted (`POST /api/local/activity`) |
| `account` | not named | `{"home", "manage", "read", "signin", "signout", "report", "contact", "guide", "install"}` | its documents are a signed-in account's: a caller it does not know is answered 401, and its event socket admits the account alone, so a visitor of a shared document is refused it. The key says the addresses a page reaches the account at, each a path of the service's origin but `contact`: the account's home (`home`: `/home`, where `/` is the service's own front page), its own page (`manage`), the account as a navbar shows it (`read`: `GET /v1/account`), signing in and out, the report form, the address a person writes to (`contact`), the guide to connecting an agent and the page on installing one |
| `tasks` | not named | `{}` where the stack has CAD functions | CAD work run as tasks (`/api/tasks`) |
| `feedback` | `{}` | `{}` to a signed-in account, where the stack names the API its feedback goes to (`ApiUrl`); not named to a visitor, nor anywhere on a stage that names none | a person's feedback sent on to the project (`GET`, `POST /api/feedback`): a page shows Feedback, Settings' Send feedback and an alert card's Report bug only where it is named, so no one is offered what would be refused |

**The CAD app's sync.** The CAD app's page holds no socket: it reads the same events on the one call it makes each
second while anyone can see it, `cad_sync` (`cad/_mcp/server.py`), which also carries the agent's shows for the view.
Its arguments, each but `view`, `surface` and `app` left out where there is nothing to say (`focused`: a person just
touched the view, or it shows something new, so the agent's next show goes to it; `seen: false`: no one sees the view
-- its page hidden, its frame out of sight -- and it asks nothing more until someone does, when it asks at once):

```json
{"view": "<the view's id>", "surface": "sidebar | tab | agent | file", "model": "<what it shows: a path, an id> | null",
 "focused": true, "seen": false,
 "watch": {"documents": ["<id>"], "places": ["recents | starred | projects | project/<id>[/<path>]"], "exports": ["<job id>"]},
 "cursor": "<the last answer's cursor, given for the same watch>",
 "app": "<the view's capability>"}
```

Its answer:

```json
{"requests": [{"seq": 1, "type": "show", "launch": {}}],
 "events": [{"event": "document", "data": {"id": "<id>", "version": "...", "files": []}}],
 "cursor": "<opaque>",
 "watchError": [{"kind": "document | place | export", "name": "<what it named>", "error": "<why>"}],
 "nextSyncMs": 1000}
```

`nextSyncMs` is how long the view waits, in milliseconds, before it syncs again (`views.POLL_SECONDS`: 1000); a view
keeps to it between 250 and 60000, waits 1000 where an answer does not say, and asks again at once after an answer
that brought `requests`. A view that said `seen: false` stays known to the server for `views.HIDDEN_SECONDS` (30
minutes) without syncing, the agent's shows kept for it; one in sight that stops syncing is gone after
`views.LIVE_SECONDS` (75 s). A `cad_show` that names no view goes to the view in sight a person touched last, and to
one no one sees (which may be a frame closed while unseen) only where none is in sight; a view it names takes it, seen
or not. Its answer is `{"delivered": 1, "view": "<id>"}`, and where that view is not in sight it says so in its words
and in `"seen": false` beside them: the view shows the model when someone looks at it.

`events` and `cursor` are those of `events_since` for what `watch` names (the socket's first events where it gives
no cursor or one given for another `watch`, else what changed since), and come only where it names a `watch`. A name
the viewer service refuses (an id that is no document's, a place that is none, any export, which names no job) is said in
`watchError`, one entry each, and the others are watched and answered; a `watch` it cannot read at all is one entry
`{"kind": "watch", "error"}`. The agent's `requests` come regardless. What it watches stays watched while it syncs.
A show (`requests`' `launch`) is the page's alone and carries the document's read, `document`. A launch (protocol 11)
carries what its page starts on, so the page
asks nothing before it draws: the viewer service's description as it answers this session (what `GET /api/server` answers),
a document's launch its read, `document` (what `GET /api/documents/<id>` answers), so the page's first request is for
the document's bytes, and the home's launch its read of Recents (what `GET /api/home?place=recents` answers, every
project with it). An agent's tool result shows the model the launch alone (`structuredContent.launch`: its
`protocol`, `page`, `model`, `surface` and the server's `version`); what the page starts on names the person's files,
so it rides in the result's UI-only metadata beside the view's capability, which hosts keep from the model:
`_meta["dev.texttocad/server"]`, `_meta["dev.texttocad/document"]` and `_meta["dev.texttocad/home"]`.
A page whose call is refused for its capability (`structuredContent: {"refused": "capability" | "stale"}`), or whose
launch is an earlier protocol's, asks for its launch again with `cad_resume` (`{"page": "home" | "viewer", "model":
"<the launch's> | null", "surface": "<the launch's>"}`), and is answered as a launch is, the same metadata with it.

**This computer's routes.** What a local viewer service does on this computer, under `/api/local`:

| Route | What it answers |
| --- | --- |
| `POST /api/local/reveal` | `{"path"}`: the file shown in the desktop's file manager: 204; 501 where there is none (`features.computer.reveal`: on Linux, the session bus's `org.freedesktop.FileManager1`, or `xdg-open` with a display) or it fails to open, 404 for a file not there |
| `POST /api/local/clipboard` | a PNG of the view, put on this computer's clipboard: 204; 501 where it has none the viewer can put one on (Windows; a Linux with neither `wl-copy` nor `xclip`, or no display), and the page copies it with the browser's own clipboard |
| `POST /api/local/pick` | the desktop's own chooser: `{}` a CAD file, `{"path"}`; `{"folder": true, "start"?}` a folder; `{"any": true}` either, where `pickAny` says one chooser takes both, `{"path", "folder"}`, a 400 with `folder` or on a computer whose choosers take one or the other; `{"cancelled": true}` when the person cancels |
| `POST /api/local/activity` | what a page counted (its controls, a Quick Edit, a crash), for the viewer service's usage stats where it keeps them: 204 |
| `GET /api/local/link` | `{"link", "expires"}`: the link (`<expires>.<mac>`, `expires` in Unix seconds), the same text every call until the token is rotated, that the page keeps in its address, so a copied address opens it in another browser on this machine; it also answers the CAD app, through a card's tunnel, for its Copy link |
| `GET /api/local/open-in?id=<id>` | Open in: `{"targets": [{"target", "kind", "name", "present", "apps": [{"id", "name", "refuses"}], "default"}], "fileManager"}` -- a model's `source` (its script, kind `script`) then one `export:<kind>` for each kind of file its last build wrote, a file's `source` alone; each with whether it is there now and the apps found on this computer that take its kind (`_viewer/open_in.py`: looked for in the background, never on a request). The id of a file a project's folder listed since this viewer service started that is no document answers its one target, `source`, its `kind` by its extension (`open_in.FILES`): `code` (source and structured text: the editors found), `text` (plain text, markdown, tables: the editors), `pdf`, `image`, `cad` (another CAD tool's native file), `fcstd` (FreeCAD where found), `blend` (Blender where found), or `file` for any other extension or none, which no app takes. A KiCad's `name` says its version (`KiCad 9.0.6`, `KiCad 10.99 nightly`), and `refuses: "newer"` marks one that cannot read this file's format, listed rather than hidden; `default: false` where the operating system's own handler is never started: an allow-list by extension (`open_in.defaults`), so it is false on code (a handler may run it), on a `.kicad_*` file and on every extension no list names -- and on every file where there is no handler, a Linux without `xdg-open` -- and absent on a document type's other files, text, PDFs, images and other tools' CAD files; `fileManager` `finder`, `explorer` or `files`; 404 for an unknown id |
| `POST /api/local/open` | `{"id", "target", "app"}`: one of those targets in one of its apps, or `"default"` (the system's own handler), started detached and never through a shell (a KiCad by its board or schematic editor, as the file's extension says; Blender on its own `.blend` as any app, and on any other file with the package's import script, `--python`, and the file as the one argument after `--`): 204; 400 for a target the id lacks, an app not found for its kind, a KiCad that `refuses` the file or `"default"` on a file whose `default` is false, whatever the request says, and for an app that could not be started (`{"error", "hint"}`: a program missing on the person's computer); 404 for an id or a file not there. Only the viewer service's own paths and apps are opened |
| `POST /api/local/update` | the update button: `{}` updates cad now (`202`), `{"dismiss": <the attempt's at>}` puts its failure away (`200`), each answered with the viewer service's facts as they are now (what the `engine` event says); 409 where cad cannot update itself, with its `cause` and what to do |

**The hand-over.** One route outside the API stays at the address the pages of earlier releases read, `GET
/api/v1/server` (`HANDOVER_ROUTE` in `_viewer/http_app.py`): a page of an earlier release, open while cad updated
and its viewer service restarted as this release's, reads it to see that it should reload. It answers
`{"release", "instance", "identityToken"}` -- this viewer service's release, the start of it, and its code's token -- and
nothing else: that page reloads into this release's own page, which reads `/api`. No page of this release asks it,
and no other route answers under `/api/v1` (a 404 naming the API's routes). It answers through the CAD app's tunnel
too, so a card of an earlier release reloads the same way. What it answers, and what a page of this release reads to
follow an update (`GET /api/server`'s viewer service facts, the `engine` event), are frozen: the next release's hand-over
answers this release's page as this one answers the last's.

**A KiCad document's project.** A board's or a schematic's read (`GET /api/documents/<id>`) lists the files its
page's KiCad reader plots (`_viewer/kicad_project.py`), the document's own first. A board's are the board and the
`.kicad_pro` beside it; a schematic's every sheet of its hierarchy from its project's root sheet, each `Sheetfile`
followed (`cad.kicad._files`), and the root's `.kicad_pro`. Each is named relative to the document's folder, `/`
between folders; its `version` is its state (as every file's, above), and the document's `version` theirs together,
which changes when any of them does. A
regular file with a KiCad design file's suffix inside the document's folder, every link resolved and no segment of its
name hidden, is listed; a sheet outside it only where the hierarchy names it and it is a regular `.kicad_sch` the
viewer service opens by its path anyway (its own name not hidden, nor a folder below its `..` steps), named by its path from
the document's folder (`../common/power.kicad_sch`), as the page's KiCad parser joins a `Sheetfile` to its sheet's folder.
Any other file a sheet names (a key, a link to one, a file of another kind) is not listed, and the parser says the
sheet is not there. `GET /api/documents/<id>/file?name=<name>` sends one of them by that name, its version in
`x-cad-version`; a name the listing does not hold now is a 404, and no path a request names is opened. The page's
reader finds the root sheet and the project file from the files alone, and the page's event socket says the document
again when any of them changes, so a page plots a sibling's save as it does its own file's. What the listing found is
kept by the files' stamps and found again when one changes.

**A robot's files.** A URDF's or an SRDF's read (`GET /api/documents/<id>`) lists the files its page on this computer
resolves the robot from (`_viewer/robot_files.py`): every file of it the viewer service reads, wherever it is -- the description, an SRDF's URDF
(and of an SRDF that pairs with none the `.urdf` files beside it, so its page says which robot each is), each mesh
file a visual or a collision names as the viewer service resolves a reference (`mesh_uri`: by an absolute path, out of the
robot's project, in a ROS package over it, an install's among them), a CAD file whose own name is not hidden, and a
GLB's buffers and images beside it -- each named by its path from the description's folder (`..` steps where it is
outside it), `/` between folders, the description's first, with its `version` and `bytes`, and `version` theirs
together, as a KiCad document's are. Beside them (the read's `facts`), what the page needs to find each file its description names:
`urdf`, an SRDF's URDF among them; `packages`, the folder of each ROS package a `package://` reference names, by such a
name; `references`, the file each reference by an absolute path or a `file:` URI names; `unsent`, a file a reference
names that is there but is no file a page reads (an `.obj`), so its page says why it draws none. What a share of the
robot holds is no concern of it: that is decided when it is shared (**Sharing**), and a robot in the home folder
itself, which no share holds, is read here all the same. Nothing is read to list a file but the descriptions and a
GLB's JSON. `GET /api/documents/<id>/file?name=<name>` sends one of them by
that name, a description as data and never a page (`nosniff`, a sandbox), and a name the listing does not hold is a 404;
the document's version is theirs together, so a page resolves the robot again when a mesh file or its URDF changes,
reading only the files that moved.

**A GSL model's field.** A `.gsl`'s page draws it from its field, never a mesh, read as its document's pieces are
(`GET /api/derived?kind=field&id=<version>&doc=<id>&version=<version>`): the `field` piece is the shader library
omega's `gsl` writes of the model (`gsl eval`'s `shader`: GLSL ES 3.00 code with its entry points, the uniform block
and its sliders, the textures it reads, the bodies it returns, its region and the box that frames it), JSON
`{"schema": 1, "key", "target", "code", "entry", ...}` (`cad._documents.field`), and each texture it names is a
`texture` piece, its raw texels, by `<version>/<name>` (any other name is none). The version both are named by is
the document's (its read's `version`: the model's and every file it imports together, `Type.whole`), never its own
file's alone, so a model whose import changed is another version's other field. It is made as every piece is, by the
one job of the document's version (`Gsl.make`): asked while gsl writes it, the piece is left for the next read
(`0xFFFFFFFE`); of a version the files are no longer in, none, and the page opens the document again. It is kept on
disk (`<cache>/omega/fields/<key>`) by its `key`, the digest of the model's bytes, of each file it imports (or that
it is missing) and of the `gsl` that wrote it, never of its path: the same bytes, under any path and in any viewer,
are answered from what was kept, and a page that holds the field of that key draws it as it is. A model gsl refuses
is the route's 422 `{"error", "hint"}`, in gsl's words, kept until the model changes, its hint naming `cad run gsl
compile -t ast --no-meta -o - FILE`, or where gsl could not write the shader of a model it compiles, `cad inspect
FILE` and `cad snapshot FILE OUT.png`, which still work; where gsl cannot run on this computer (no omega-core wheel,
or its environment could not be made) the 422 carries `"code": "gsl_unavailable"` and `"integration": "omega"`
(the integration its type says the field's making needs, which its hint names with the extra that installs it),
said for a minute before it is looked for again, nothing kept. The viewer service's process imports no omega-core
and no kernel: the field is
written by `cad.omega._shader` in `cad[omega]`'s Python (`cad._envs.integration_env`), a process the job starts and
stops with what it started past its time. Pieces
of a local viewer's alone: the hosted service keeps no GSL model ([hosted.md](hosted.md), **Not built yet**).
The model's read lists, after its own file, each file beside it that its field is made of, by the model's text
(`cad.omega._mesh.reads`, as the key reads them): a mesh, a STEP body or a warp it imports and each `.gsl` of a
package folder it imports, in its folder or below, by its real path too, never by a hidden name; the package folder
itself and a file it names that is not there are looked at, not listed. So a change to any of them is a `document`
event at a new version on the page's event socket, after which the page asks for the field again: it never polls.

`GET /api/look/environment` is the environment of the look the regular display modes are drawn in (**The
viewer and the snapshot**), the Radiance image `render/studio.hdr`, at the address the look's record names. The look
and its image are a constant of the release, so the viewer's page holds its own copy of both and reads neither; the
parity page, which draws the engine's documents headless, reads it here.

A file's bytes (`GET /api/documents/<id>/file?name=`) are what the page reads itself: a model's `.xbf`, a STEP's
file, a preview's (`<id>~preview-<token>`) document as an `.xbf`'s bytes, as the worker that built it serialised it
and the viewer wrote it.
The viewer service reads nothing for it, and reading the document (`GET /api/documents/<id>`) reads none of its files either.
Its `x-cad-version` header is the version its bytes are, unquoted, as the read lists it, so a page that was told of
a version by its socket and reads other bytes reads again once the version moves. Its `etag` names the bytes
themselves: a file's is its state (its version, `response.file_etag`), quoted. A file replaced
or rewritten with its time and size kept (`cp -p`, `rsync -t`) is another state, and another `etag`; a page reads the
version from `x-cad-version` alone and never parses the `etag`. A file this account may not read is `403` with
`code` `unreadable`. Through the CAD app's tunnel the page reads it a range at a time (`Range`, each part `206` with
`content-range`, `x-cad-version` and the same `etag`, the later ones naming it in `if-range`:
`cad/_mcp/tunnel.py`, 4 MiB a part, what one host message carries with room to spare); a later part whose
`etag` is not the first's is of other bytes, and the read fails rather than join them. A card's cross-origin read is
exposed both headers.

The `XBM2` buffer is one part's tessellation as the engine's mesher makes it, what a snapshot draws (**The
viewer and the snapshot**; `mesh.Mesh.to_bytes`). A client reads it with typed-array views, without parsing. The
header grew from 64 to 80 bytes in `XBM2` (the vertex table's count and offset did not fit). The 80-byte
little-endian header is:

| Bytes | Field |
| --- | --- |
| 0-3 | magic `XBM2` |
| 4-7 | format version (2) |
| 8-31 | counts: nodes, indices, faces, edges, edge points, vertices (u32 each) |
| 32-59 | byte offsets of the seven arrays below (u32 each) |
| 60-67 | linear and angular deflection (f32 each) |
| 68-79 | reserved |

Then the arrays, each 4-byte aligned: positions `f32[N*3]`, surface normals
`f32[N*3]`, triangle indices `u32[I]`, the face table `u32[F*3]` (face ordinal,
first index, index count; an unmeshed face's count is 0), the edge table
`u32[E*4]` (edge ordinal, first point, point count, class), the edge polylines
`f32[P*3]`, and the vertex table `f32[X*4]` (vertex ordinal, x, y, z) of every
vertex of the part. Ordinals are the part's `TopExp.MapShapes` ordinals, the
same ones its element names use. Selecting a face reads a range of the index
buffer, an edge a range of the polyline buffer, a vertex a row of the vertex
table.
