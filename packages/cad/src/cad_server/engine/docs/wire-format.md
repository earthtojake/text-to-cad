# Wire format

A page of [the engine's documentation](../README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

**The HTTP API.** Everything a page calls is under `/api` (`cad_server/viewer/http_app.py`); the pages are at the
root -- `/` the home, `/<id>` a document's page, `/app` the CAD app's module a card's shell imports. The API has no
version number: the page, the CAD app and the engine ship together in one release, and the API is that release's
own. A document is read, its files sent and its changes streamed by the routes of **The document routes and the
event stream**, and the home read a place at a time by those of **The home**, below; the routes the page read before
them stay under `/api/v1` (its kinds `viewer/kinds.py`) until it reads these, and the families that are the same
under both -- `settings`, `exports`, `local` -- answer at either prefix, by one implementation. Every answer is JSON but a file's bytes and the event
stream; every refusal is `{"error", "hint"}` -- what is wrong and what to do -- with its status: 400
for a body or query the route cannot read, 403 for a file the engine may not read (`code`
`unreadable`: another program holds it, or this account may not read it), 404
for an unknown route, kind or id (a document's names its `state` where the engine says one), 405
naming the methods the route takes (`Allow`), 413 for a body over its route's limit, 409 where
the server's state refuses a change: a telemetry answer to a server that keeps no usage stats
(`settings`), an export of a session
that restarted or of a source that changed since the page showed it, and 410 for an export's file
already fetched or past its window. Every request that changes something (POST, PUT, PATCH, DELETE)
carries `x-cad-viewer`, the gate a cross-site form cannot pass (403 without it). Every route takes the same
credential (the session cookie a link gives, or the token) and the same gates; none answers with `Access-Control-*`.

**The document routes and the event stream.** One read for every type of document, one route for its files'
bytes, and one event stream per page for everything that changes (`viewer/document_files.py`, `viewer/watcher.py`):

| Route | What it answers |
| --- | --- |
| `GET /api/documents/<id>`, `GET /api/documents?path=<absolute path>` | the document (the read, below), known by its id from then on: a file named by its path is registered as a page's open registers it, and a model built from code is its `.xbf`, read the same whether it is named by its id or its path. 404 `{"error", "hint", "path"?}` for an id that names nothing now (`path` the file it was, where the engine knows it), 400 for a path that is no CAD file (a hidden name, another extension) and for no path at all, 404 for one that is not there |
| `GET /api/documents/<id>/file?name=<name>` | one of the document's files, by the name its read lists: its bytes, sent as data (`nosniff`, a sandbox), `x-cad-version` the file's version and `etag` that version quoted, a `Range` answered with `206` as every file is; a name the read does not list now is a 404 (no path a request names is opened), and a file this account may not read a 403 (`code` `unreadable`). 400 without `name` |
| `GET /api/documents/<id>/thumbnail` | its picture, as under `/api/v1` |
| `POST /api/documents/<id>/exports` | an export, `{"requestId", "epoch", "source": {"doc": <id>, "revision": <its read's version>}, "format"}`, answered `202` with its job as `/api/v1`'s is; 400 for a format its kind does not offer (its read's `exports`); 409 where the document's files are not that version now, and the job fails where its own file changes after (the export checks its file's version again as it reads it). A model's `.xbf` is exported from the file, whoever made it |
| `POST /api/documents/<id>/preview` | `{"values": {name: number}, "page": token}`: the model at those values, built in the live worker that holds its build for that page alone and written nowhere (**Parameters**): `{"preview": <the preview's read> + {"values", "basis", "seconds", "memo"}}` (`basis` the version of the document it was built from), `{"preview": null}` for the document's own values, `{"superseded": true}` for one a newer request replaced; refused with the engine's `code`, as under `/api/v1`. A preview is a document of its own id, `<id>~preview-<token>`: one file, its document's `.xbf` as that worker serialised it, read and sent by the two routes above, its version its token, no exports, no picture, no `local`, never in a stream's changes |
| `GET /api/events?doc=<id>&doc=<id>&home=<place>&export=<job>` | the page's event stream (below); a name it cannot watch -- a `doc` that is no document's id nor a preview's (`<id>~preview-<16 hex digits>`), a place that is none, an `export` that is no job of this engine's -- is refused alone, by a `refused` event, and the rest stand; 400 for an address naming anything but `doc`, `home` and `export` |
| `GET /api/home?place=<place>[&q=<words>]`, `POST /api/home` | the home's read of a place, and a change to what it shows (**The home**, below) |
| `POST /api/projects`, `DELETE /api/projects/<id>` | a folder opened as a project, a project forgotten (**The home**); the home's read is what reads them |
| `GET /api/server` | who this engine is and what it does for who asks (**The home**) |
| `GET\|PUT /api/settings`, `GET /api/exports[/<job>[/file]]`, `/api/local/...` | as under `/api/v1` (the table below) |

The read is one shape for every type: `{"id", "kind", "name", "version", "files", "facts"?, "build"?,
"parameters"?, "exports", "local"}`. `kind` is the file's (by its extension: a model's document is an `xbf`, whoever
made it); `name` its file's name (a document or a root its file names none of is named by that name's stem, as
`cad inspect` names it). `files` is every file a page reads the document from, `{"name", "size", "version"}` each,
the document's own first, each named by its path from the document's folder, `/` between folders (`..` steps where
it is outside it): the file itself of a model's `.xbf`, a STEP, a DXF, an STL or a 3MF; of a GLB, the file and the
buffers and images it names in its folder or below (`.bin`, `.png`, `.jpg`, `.jpeg`, `.webp`, `.ktx2`, names not
hidden), each by its real path too (a link that leads out of the folder names nothing), never one a URI spells with a
`\` or a `:`; a KiCad board's or schematic's project (**A KiCad document's project**); a robot's files (**A robot's
files**). A file's `version` is its state from one `stat` -- its inode, size, modification time and change time
(`<ino>-<size>-<mtime_ns>-<ctime_ns>`, hexadecimal, `ids.stamp`), an opaque string to a page, the same `x-cad-version`
its bytes are sent with and, quoted, their `etag`; a file rewritten with its time and size kept (`cp -p`, `rsync -t`,
a restore) or replaced by a rename is another version. On Windows it has no change time (`<ino>-<size>-<mtime_ns>`):
Python says the creation time there from one kind of `stat` and the change time from another, so a rewrite in place
that keeps its time and size is the same version there, as before; a rename is still another. The document's `version` is a digest of its files' names
and versions, which moves when any of them does. No file is hashed for either. `facts` is what a page needs beside
the files to resolve a type's names, where the type has any: a robot's `urdf`, `packages`, `references` and
`unsent` (**A robot's files**); a KiCad document has none. `build`, `{"state": "idle" | "building" | "failed",
"progress", "failure"}` -- `progress` the build's last frame (**Progress**), `failure` what failed -- is there for a
model whose build a live worker holds, and for any document whose build or import the engine has seen. `parameters`
is there while a live worker holds the build of a model's `.xbf`: each parameter its script declares,
`{"name", "value", "kind", "min", "max", "step", "unit", "writable", "reason", "source"}`, at the values that build
ran with, which a preview builds from (`[]` for none): `writable` whether a preview may set it at another value,
`reason` why not (`shared`, `expression`; null where it may) and `source` the file that declares it (**Parameters**). Neither is there because of how the document was named: a copy of a model's `.xbf`, or the
file once its worker is gone, has neither. `exports` is the formats its Export offers (an `.xbf`'s own bytes are its
`original`). `local` is what this computer knows of it: its `path` (`/`-separated), the `project` it is in
(`{"id", "name", "root", "folder"}` or null), its `producers` (`[{"tool": "cad", "release", "at", "script",
"function"}]` while a live worker holds a model's build, else `[]`) and whether their script is there now
(`sourcePresent`).

The event stream is `text/event-stream`: no length, `cache-control: no-store`, `connection: close`, each event
written whole as it comes and never compressed, a comment line (`: `) after `15` seconds with none, which a reader
ignores. Each event is `event: <name>` and `data: <one line of JSON>`. The stream names what its page shows -- each
`doc` an id (a preview's among them), each `home` a place (**The home**: `recents`, `starred`, `projects`,
`project/<id>` or `project/<id>/<path below its root>`), each `export` a job by its id: one
engine's jobs are every page's and CAD app view's, so a stream hears of the jobs it names alone -- and is its own
subscription: no session is kept of it, and what it names is watched while it is open, every document as watched
as a page's version read watched one (**The engine server and its workers**: a watched model keeps its worker; a
browser page's stream shows its documents in a page). Its first events are the current state of what it names, looked at afresh as it
opens, in this order; then each change as it comes, each subject once at its latest state, never a backlog. A `doc`
whose file is gone is `gone` and is looked for at the path it had: its listing comes when the file is back. A name
the stream cannot watch is left out and said once among its first events (`refused`), as the CAD app's sync says
it, so an engine started again since a page named a job of the one before refuses that job alone. A page that connects again reads the
current state again. It ends when its page leaves (the engine looks at the connection twice a second) and when the
engine stops.

| Event | Data | When |
| --- | --- | --- |
| `engine` | `{"instance", "identityToken", "release", "update", "notices"}`: `GET /api/server`'s `instance`, `identityToken` and `release`, its `cadUpdate` and its `cadNotices` | first, then when the update or the notices change |
| `document` | `{"id", "version", "files", "facts"?}`, the read's; `{"id", "gone": true}` once its file is not there (and the listing again when it is back) | at the start for each `doc`, then when any of its files changes, is added or goes |
| `build` | `{"id", "state", "progress", "failure"}`, the read's `build` with the id | at the start where one is under way or failed, then at every frame and at its end |
| `home` | `{"place", "revision"}`: the `revision` the home's read of the place answers now (**The home**), null for a place that names nothing (a project forgotten, a folder gone) | at the start for each `home`, then when it moves |
| `export` | a job as `GET /api/exports/<job>` answers it | at the start for each `export` named, then at each change of it; never for a job not named |
| `settings` | `GET /api/settings`'s answer | at the start (last), then when they change: another page's change, a command's |
| `refused` | `{"kind": "document" \| "place" \| "export", "name", "error"}`: a name the stream does not watch, and why | at the start, after `engine`, once for each |

One thread of the engine looks for every change on behalf of every stream (`viewer/watcher.py`): it holds the state
of each path what the streams name depends on -- each document's files and the paths its listing looked for and did
not find; a place's records and its rows' files (**The home**) -- and states them again twice a second, and it wakes
at once on a build's every frame and an export job's every change; the engine's facts and the settings, which no
record announces, are read again every two seconds while a stream is open, and at once after a change made through
the engine. It reads and states no file while it holds what the streams
read: a file that is slow to answer (a share that hangs) holds up no stream, no settings change and no new page. It
starts with the first stream and stops with the last. A caller that cannot hold a stream reads the same events
(`CadApp.events_since(documents, places, exports, cursor)`, over `Watcher.since`): `{"events": [{"event", "data"}],
"cursor"}`, what it names now when it gives no cursor (the stream's first events), else what changed of it since the
cursor it gave, and the cursor to give next; a name that is none (an id that is no document's, a place that is none,
a job this engine does not hold) is left out, the rest answered, and said in `refused`, `[{"kind": "document" |
"place" | "export", "name", "error"}]`. A cursor is opaque and this engine's own: one of another engine or of an
earlier start, one it never gave, or one given for other documents, places or jobs reads as none, the current state of
all it names. What it names stays watched for ten seconds after each read. The watcher's thread, and every look it
makes for a caller's read, run as no caller: what it finds is every reader's.

**The home.** The home shows one place at a time beside the projects, and reads it in one request
(`viewer/home.py`): `GET /api/home?place=<place>`, where a place is `recents` (the library's files: a CAD file a page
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
`home` event carries (**The document routes and the event stream**): a page reads the place again only when that
event says another. A project whose folder is gone answers its place with no rows; a place that names nothing is
404 (`{"error", "hint"}`: a project forgotten, a folder not in it) and 400, naming the places there are, one that is
none (no `place`, a project that is no id, a path absolute, ending in `/` or with an empty, `.` or `..` part); the
event stream and the CAD app's sync refuse the same names. A search is a place's with `&q=<words>`: of `recents` or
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
{"action": "remove", "id": "<id>"}
{"action": "picture", "id": "<id>", "png": "<base64 of a PNG, at most 512 KiB>", "version": "<the file's version>"}
{"action": "count", "id": "<id>", "parts": 12, "version": "<the file's version>"}
```

`opened` is a page's open of it: its library entry, made where it had none, and counted where usage is. `remove`
forgets it from Recents (its library entry, and what the engine holds of it; no file changes). `picture` and `count`
keep what the page drew of the bytes it read, by the `version` it read them at (`x-cad-version`, or the `etag` that
quotes it), only while the file is that version: one of other bytes is kept of none. A picture that is the one kept
of that version, byte for byte, changes nothing, neither its token nor a revision: a page sends one each time it
shows a file. A file that is gone is unstarred and removed all the same, and any other change of it is a 404 (`path`
the file it was, where the engine knows it); a body with another action, or a key its action does not take, is a 400. `POST /api/projects` (`{"path"}`, a folder
opened as a project: `201 {"project", "made": true}`, or `200` with the project it is or is inside) and `DELETE
/api/projects/<id>` (the project forgotten, nothing in its folder changed: `{"projects"}`) are the home's too. Each
change made through the engine moves the revision of every place it changes at once, on every stream.

What a place's revision is looked at by (`viewer/watcher.py`): it is the place's read again, made only when what the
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
engine writes, it counts and does not state; a change made through the engine it is told of at once. A look costs a
place `recents` or `starred` one `stat` for the library, one a project and up to 256 for the library's files;
`projects`, one for the library and one a project; a project's folder, one for the library, one a project, one for
the folder and up to 256 for its files (and its library's files below it, of a top folder). No look walks a folder
or reads a file; the read made again when one moved lists the place's folder, one `scandir` and a `stat` a file,
within the bounds `truncated` says. A read that fails says nothing new and is made again at the next look.

`GET /api/server` is who this engine is and what it does for who asks:

```json
{"app": "cad-viewer", "instance": "<this start's token>", "identityToken": "<its code's>", "release": "0.12.0",
 "update": null, "notices": [], "platform": "darwin | win32 | linux", "home": "/Users/me", "start": "/Users/me/work",
 "capabilities": {"pick": true, "pickAny": true, "reveal": true, "link": true, "openInBrowser": false, "activity": true},
 "kinds": {"reads": ["<kind>"], "exports": {"<kind>": ["<format>"]}}}
```

`instance`, `identityToken`, `release`, `update` (what the update button shows, null where cad cannot update itself)
and `notices` (the project's notices for this cad, `[{"id", "text", "url"?}]`) are what the `engine` event says;
`platform` the system whose file manager Reveal opens; `home` the person's home folder; `start` the folder of the
most recent launch. `capabilities` says, as data, what a page would otherwise find out by trying: a chooser for the
home's Import (`pick`), one chooser that takes a file or a folder (`pickAny`, a Mac's), a file manager Reveal opens
(`reveal`), the page's link (`link`, `GET /api/local/link`), the web viewer's page opened in the person's browser
by the asker's own server (`openInBrowser`: a CAD app's, on a computer with a display; a browser page is a browser)
and usage counted (`activity`, `POST /api/local/activity`). `kinds` is the kinds of documents it reads and the
formats each exports.

**The CAD app's sync.** The CAD app's page holds no stream: it reads the same events on the one call it makes each
second, `cad_sync` (`cad_server/mcp/server.py`), which also carries the agent's requests for the view and the view's
answer to a capture. Its arguments, each but `view`, `surface` and `app` left out where there is nothing to say:

```json
{"view": "<the view's id>", "surface": "sidebar | tab | agent | file", "model": "<what it shows: a path, an id> | null",
 "focused": true, "state": {"model": "...", "selection": ["..."], "camera": {}},
 "watch": {"documents": ["<id>"], "places": ["recents | starred | projects | project/<id>[/<path>]"], "exports": ["<job id>"]},
 "cursor": "<the last answer's cursor, given for the same watch>",
 "capture": {"requestId": "<a capture request's id>", "png": "<base64>"},
 "app": "<the view's capability>"}
```

`capture` is `{"requestId", "error"}` where the view could not draw one. Its answer:

```json
{"requests": [{"seq": 1, "type": "show", "launch": {}}, {"seq": 2, "type": "capture", "requestId": "<id>"}],
 "events": [{"event": "document", "data": {"id": "<id>", "version": "...", "files": []}}],
 "cursor": "<opaque>",
 "watchError": [{"kind": "document | place | export", "name": "<what it named>", "error": "<why>"}]}
```

`events` and `cursor` are those of `events_since` for what `watch` names (the stream's first events where it gives
no cursor or one given for another `watch`, else what changed since), and come only where it names a `watch`. A name
the engine refuses (an id that is no document's, a place that is none, a job it does not hold) is said in
`watchError`, one entry each, and the others are watched and answered; a `watch` it cannot read at all is one entry
`{"kind": "watch", "error"}`. The agent's `requests` come regardless. What it watches stays watched while it syncs.
A show (`requests`' `launch`) is the page's alone and carries the document's read, `document`. A capture's PNG is at
most 4 MiB, the most one host message carries with room to spare (the page shrinks the picture to fit), and rides
whole on the sync after the view drew it; a sync carrying it that fails is sent again once, then the answer is the
words that it could not be sent, then nothing. A launch (protocol 11) carries what its page starts on, so the page
asks nothing before it draws: the engine's description as it answers this session (what `GET /api/server` answers),
a document's launch its read, `document` (what `GET /api/documents/<id>` answers), so the page's first request is for
the document's bytes, and the home's launch its read of Recents (what `GET /api/home?place=recents` answers, every
project with it). An agent's tool result shows the model the launch alone (`structuredContent.launch`: its
`protocol`, `page`, `model`, `surface` and the server's `version`); what the page starts on names the person's files,
so it rides in the result's UI-only metadata beside the view's capability, which hosts keep from the model:
`_meta["dev.texttocad/server"]`, `_meta["dev.texttocad/document"]` and `_meta["dev.texttocad/home"]`.

**The routes under `/api/v1`**, which the pages of an earlier release read; no page of this release reads them. The families:

| Route | What it answers |
| --- | --- |
| `GET /api/v1/server` | who this engine is (`app`, `release`, `identityToken`, `platform`, `user`, `home`, `start`, `pick`: whether this computer has a chooser for the home's Import, `reveal`: whether it has a file manager Reveal can open, `pickAny`: whether one chooser there takes a file or a folder, a Mac's, `port`, `pid`), `instance` (a random token of this start of it: a page that sees another reloads), and `kinds` (`reads`, and each kind's `exports`) |
| `GET\|PUT /api/v1/settings` | `{"language": {"locale"}, "telemetry": {"share", "reason", "policy"}, "whats_new": {"seen", "release"}, "notices": {"dismissed"}}` (`telemetry` null where the server keeps none, `saved` beside it after a change; `whats_new` the releases whose What's new the person has seen; `notices` the project's notices the person dismissed, by their slugs), the person's, one for every view; PUT takes the same shape, or a part of it (the read-only `reason`, `policy` and `release` ignored; `seen` and `dismissed` added to what is kept, never taken from), and answers the whole, and every page's event stream says it (a `settings` event) |
| `GET /api/v1/look/environment` | the Radiance image of the regular modes' look (the viewer's page draws by its own copy of the look and the image, and asks neither) |
| `GET /api/v1/documents` | Recents: `{"documents": [row]}`, the library's files that are there now, pinned first, then by last activity. Each row is one file's: `id`, `kind` (by its extension: an `.xbf` is an `xbf`), `record` (always `file`), `api`, `path`, `name`, `folder`, `namespace`, `opened` and `created` (the library's; null where it has none), `updated` and `size` (the file's own), `pinned`, `missing` (always false: a file that is gone is not listed), `thumbnail` and `pictured` (its picture's token and time; null with none of the file as it is now), `parts` (how many part occurrences its document holds, the count `cad inspect` gives as `parts.occurrences`, where the cache's note says for the file as it is now; null where it does not, and nothing is read to count them) and `project` (the id of the project it is in, null for none); a project's folder's rows (`GET /api/v1/projects/<id>`) are the same; `?path=` one file's envelope, known by its id from then on |
| `POST /api/v1/documents` | a file opened (`{"path"}`) or a held model served (`{"id"}`): `201 {"id", "kind", "api", "name"}`, or `202` (and `Retry-After`) while the engine reads it, with the same four. `name` is the name the engine gives what the file names none of: the file's stem (`Path.stem`: `two loose.parts` of `two loose.parts.step`), a model's opened by its id its `.xbf`'s stem, else its function's name. A document of several roots is named by it, and each unnamed root by it and its place from 1 (`plate1`, `plate2`); a single root named nothing is named by it; a named root keeps its own name, as `cad inspect` says |
| `PATCH /api/v1/documents` | a change to the library (`{"action", "path", "png"?}`, `path` a file's absolute path or its document's id), answered with Recents: `open` (its entry, opened now, made where it had none), `pin`, `unpin` (a pin makes the entry), `remove` (the file forgotten: its entry and what the engine holds of it; no file changes, and the cache's note of it stays), `thumbnail` (`png`, base64, kept as the cache's picture of any CAD file that is there; it makes no entry), `count` (`parts`, how many part occurrences the page read in the file, and `version`, the `x-cad-version` of the bytes it read: kept as the cache's note of the file while it is that version, the row's `parts`; a count of other bytes is no note and is dropped, and the engine reads nothing to count a file); 400 for another action, or a `path` that is no CAD file there |
| `GET /api/v1/documents/<id>` | the envelope -- `id`, `kind`, `name`, `version`, `state`, `source` (a model's script while a live worker holds it, else a file's path -- a model's `.xbf` --, either `/`-separated on every system, with `present`: whether that file is there now), `producers`, `api`, `exports`, the row (`entry`, with the project it is in, `project`: `{"id", "name", "root", "folder"}` or null, `folder` the folder of it the document is in, below its root) and its digest (`revision`), `held` for a document the engine serves; 404 `{"error": "no document <id> is held", "hint"}` for an id that names nothing, with `path`, the file it was, where the server knows it |
| `GET /api/v1/documents/<id>/version`, `.../thumbnail` | its version, waited on (**Progress**); its picture, the PNG the page kept, as it kept it (a `?v=` the page adds is ignored: it keeps an older picture out of a cache) |
| `POST /api/v1/documents/<id>/exports` | an export of it, its job (202); `GET /api/v1/exports[/<job>[/file]]` the session's epoch, a job, its file |
| `/api/v1/documents/<kind>/<id>/...` | a kind's reads (below); the id under another kind is a 404 naming its own |
| `GET\|POST /api/v1/projects`, `GET\|DELETE /api/v1/projects/<id>` | the folders a person opened as projects (`viewer/projects.py`), the latest opened first (as a project, or a file in it), each `{"id", "name", "root", "created", "opened", "missing"}`; a folder opened as one (`{"path"}`: `201 {"project", "made": true}`, or `200` with the project it is or is inside; 400 for the home folder, one above it or a disk's root); one folder of a project, `?path=` below its root (none: the root): `{"project", "path", "folders": [{"name", "path"}], "documents": [row], "truncated"}`, every subfolder and every file directly in it whose name is not hidden (no leading dot), each in natural order, the files as Recents' rows with this project. A CAD file's row is a document's, known by its id from then on; any other file's has `kind` and `api` null, and `opened`, `created`, `parts`, `thumbnail` and `pictured` null: it is no document, has no page and no envelope (404), and its id names it to Open in alone. With `?q=`, the files anywhere below that folder whose path holds every word, flat, by a walk of at most 1,000 files, 24 folders down and 1.5 seconds that enters no hidden and no build or dependency folder; `truncated` where that is not all (more than 2,000 entries in the folder, a walk stopped early); 400 for a `path` that is absolute or has an empty, `.` or `..` part, 404 for one that names no folder; one forgotten (its entry alone), answered with the projects |
| `/api/v1/local/...` | a local engine's: `folder?path=&q=` (no view of this release reads it), `files?path=` (a CAD file's bytes), `reveal`, `clipboard`, `pick` (the desktop's own chooser: `{}` a CAD file, `{"path"}`; `{"folder": true, "start"?}` a folder; `{"any": true}` either, where `pickAny` says one chooser takes both, `{"path", "folder"}`, a 400 with `folder` or on a computer whose choosers take one or the other; `{"cancelled": true}` when the person cancels), `activity` |
| `GET /api/v1/local/link` | `{"link", "expires"}`: the link (`<expires>.<mac>`, `expires` in Unix seconds), the same text every call until the token is rotated, that the page keeps in its address, so a copied address opens it in another browser on this machine; it also answers the CAD app, through a card's tunnel, for its Copy link |
| `GET /api/v1/local/open-in?id=<id>` | Open in: `{"targets": [{"target", "kind", "name", "present", "apps": [{"id", "name", "refuses"}], "default"}], "fileManager"}` -- a model's `source` (its script, kind `script`) then one `export:<kind>` for each kind of file its last build wrote, a file's `source` alone; each with whether it is there now and the apps found on this computer that take its kind (`_internal/apps.py`: looked for in the background, never on a request). The id of a file a project's folder listed since this engine started that is no document answers its one target, `source`, its `kind` by its extension (`apps.FILES`): `code` (source and structured text: the editors found), `text` (plain text, markdown, tables: the editors), `pdf`, `image`, `cad` (another CAD tool's native file), `fcstd` (FreeCAD where found), `blend` (Blender where found), or `file` for any other extension or none, which no app takes. A KiCad's `name` says its version (`KiCad 9.0.6`, `KiCad 10.99 nightly`), and `refuses: "newer"` marks one that cannot read this file's format, listed rather than hidden; `default: false` where the operating system's own handler is never started: an allow-list by extension (`apps.defaults`), so it is false on code (a handler may run it), on a `.kicad_*` file and on every extension no list names -- and on every file where there is no handler, a Linux without `xdg-open` -- and absent on a document type's other files, text, PDFs, images and other tools' CAD files; `fileManager` `finder`, `explorer` or `files`; 404 for an unknown id |
| `POST /api/v1/local/open` | `{"id", "target", "app"}`: one of those targets in one of its apps, or `"default"` (the system's own handler), started detached and never through a shell (a KiCad by its board or schematic editor, as the file's extension says; Blender on its own `.blend` as any app, and on any other file with the package's import script, `--python`, and the file as the one argument after `--`): 204; 400 for a target the id lacks, an app not found for its kind, a KiCad that `refuses` the file or `"default"` on a file whose `default` is false, whatever the request says, and for an app that could not be started (`{"error", "hint"}`: a program missing on the person's computer); 404 for an id or a file not there. Only the server's own paths and apps are opened |

A kind's routes under `/api/v1`, none of which the viewer's page reads now (every renderer reads its document under
`/api`, above): `xbf` (a model's `.xbf`, whoever made it) and `step` --
`source`, the document's own bytes, and a model built from code's
`POST preview` (**Parameters**); an `.xbf` exports the file itself as `original`. The reads a
page made of the engine for a kernel document before -- `structure`, `parts/<key>` and everything under it,
`measure`, `kinematics`, `POST pose`, `POST mesh` -- are gone, a 404 naming the kind's routes; the engine's own
vocabulary keeps the reads its own clients make through the door (`cad inspect`, a snapshot). `dxf` --
`drawing`, `source`; `kicad_pcb` and `kicad_sch` -- `project`, the files of the document's project (**A KiCad
document's project**, below), each sent by `source?name=<name>`, and `source`, the document's own file; `kicad_pcb` -- `plot`, 0.11's plot of the
board, which no page asks for (0.11's `drc` is gone: `cad kicad drc` checks a board); `kicad_sch` -- `plot`, likewise;
`urdf`, `srdf` --
`project`, the robot's files (**A robot's files**, below), each sent by
`source?name=<name>`, and `source`, the description's own file (0.11's `structure` and `parts/<digest>`, the robot
the server resolved, are gone); `stl`, `glb`, `3mf` -- `source`. The version a page waits on is
`serve.py`'s own, asked in process (`viewer/engine_app.py`: its `/api/doc/<id>/version`), never served over the
engine's HTTP listener. The look's environment image is `serve.py`'s at the API's own path
(`/api/v1/look/environment`), the one its record names, which the daemon's listener serves as it is.

**A KiCad document's project.** A board's or a schematic's read (`GET /api/documents/<id>`) lists the files its
page's KiCad reader plots (`viewer/kicad_project.py`), the document's own first. A board's are the board and the
`.kicad_pro` beside it; a schematic's every sheet of its hierarchy from its project's root sheet, each `Sheetfile`
followed (`cad.kicad._files`), and the root's `.kicad_pro`. Each is named relative to the document's folder, `/`
between folders; its `version` is its state (as every file's, above), and the document's `version` theirs together,
which changes when any of them does. A
regular file with a KiCad design file's suffix inside the document's folder, every link resolved and no segment of its
name hidden, is listed; a sheet outside it only where the hierarchy names it and it is a regular `.kicad_sch` the
catalog opens by its path anyway (its own name not hidden, nor a folder below its `..` steps), named by its path from
the document's folder (`../common/power.kicad_sch`), as the page's reader joins a `Sheetfile` to its sheet's folder.
Any other file a sheet names (a key, a link to one, a file of another kind) is not listed, and the reader says the
sheet is not there. `GET /api/documents/<id>/file?name=<name>` sends one of them by that name, its version in
`x-cad-version`; a name the listing does not hold now is a 404, and no path a request names is opened. The page's
reader finds the root sheet and the project file from the files alone, and the page's event stream says the document
again when any of them changes, so a page plots a sibling's save as it does its own file's. What the listing found is
kept by the files' stamps and found again when one changes. The same listing is answered under `/api/v1` (`GET
<api>/project`: `{"version", "document", "files": [{"name", "version", "bytes"}]}`, and of a schematic `"root"`, its
hierarchy's root sheet; each file `GET <api>/source?name=`; their combined version by the version route, its
`building`, `failed`, `progress` and `parameters` null), which the page no longer reads.

**A robot's files.** A URDF's or an SRDF's read (`GET /api/documents/<id>`) lists the files its page on this computer
resolves the robot from (`viewer/robot_files.py`): every file of it the engine reads, wherever it is -- the description, an SRDF's URDF
(and of an SRDF that pairs with none the `.urdf` files beside it, so its page says which robot each is), each mesh
file a visual or a collision names as the engine resolves a reference (`mesh_uri`: by an absolute path, out of the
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
reading only the files that moved. The same listing is answered under `/api/v1` (`GET <api>/project`, each file `GET
<api>/source?name=`, their combined version by the version route), which the page no longer reads.

`GET /api/v1/look/environment` is the environment of the look the regular display modes are drawn in (**The
viewer and the snapshot**), the Radiance image `render/studio.hdr`. The look and its image are a constant of the
release, so the viewer's page holds its own copy of both and reads neither.
`GET /api/v1/documents/<id>/version?after=V&wait=S` answers as soon as the version is not
`V` (or after `S` seconds, at most 60): the page waits on it, so a model's new build,
or a file's new bytes, reaches it at once. Nothing is read for it: a file's version (an `.xbf`'s, a STEP's) is its
state (as every file's version, above), a live model's its generation. Beside `version`, `building`, `failed` and `progress` it
answers what only the live worker that built a model's document knows, of that version: `parameters`, each
parameter by `name` with `writable`, `reason` and `source` (**Parameters**), or null where no live worker built it
(a file's, a model's read from its `.xbf`: every parameter its document records is then read-only, `no_worker`).
This is the one live fact a page reads of a kernel document beside its bytes; what made an element (`made_by`) is
an inspection's alone.

`GET .../source` of an `xbf` or a `step` is the document's bytes, which the page reads itself: a model's or an
`.xbf`'s file, a STEP's file, a preview's (`<id>~preview-<token>`) document as an `.xbf`'s bytes, as the worker that
built it serialised it. The engine reads nothing for it, and opening the document for a page (`POST
/api/v1/documents`) reads nothing either. Its `x-cad-version` header is the version its bytes are, unquoted, as the version route
spells it -- a live model's generation only while its `.xbf` is the one its run left -- so a page that waited for a
version and reads other bytes reads again once the version moves. Its `etag` names the bytes themselves, not the
version as the version route spells it: a file's is its state (its version, `response.file_etag`), a preview's its
token, quoted, so a live model's bytes, named by its generation, still carry their file's `etag`. A file replaced or
rewritten with its time and size kept (`cp -p`, `rsync -t`) is another state, and another `etag`; a page reads the
version from `x-cad-version` alone and never parses the `etag`. A file this account may not read is `403` with
`code` `unreadable`. Through the CAD app's tunnel the page reads it a range at a time (`Range`, each part `206`
with `content-range`, `x-cad-version` and the same `etag`, the later ones naming it in `if-range`:
`cad_server/mcp/tunnel.py`, 4 MiB a part, what one host message carries with room to spare); a later part whose
`etag` is not the first's is of other bytes, and the read fails rather than join them. Over HTTP a range is ignored
and the whole file answers. A card's cross-origin read is exposed both headers.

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
