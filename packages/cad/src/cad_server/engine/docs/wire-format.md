# Wire format

A page of [the engine's documentation](../README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

**The HTTP API.** Everything a page calls is under `/api/v1` (`cad_server/viewer/http_app.py`, its
kinds `viewer/kinds.py`); the pages are at the root -- `/` the home, `/<id>` a document's page,
`/app` the CAD app's module a card's shell imports. The version is in the path: within v1 a route
or a key is only ever added, and a removal or a rename is a v2. Every answer is JSON but a file's
bytes; every refusal is `{"error", "hint"}` -- what is wrong and what to do -- with its status: 400
for a body or query the route cannot read, 403 for a file the engine may not read (`code`
`unreadable`: another program holds it, or this account may not read it), 404
for an unknown route, kind or id (a document's names its `state` where the engine says one), 405
naming the methods the route takes (`Allow`), 413 for a body over its route's limit, 409 where
the server's state refuses a change: a telemetry answer to a server that keeps no usage stats
(`settings`), an export of a session
that restarted or of a source that changed since the page showed it, and 410 for an export's file
already fetched or past its window. Every request that changes something (POST, PUT, PATCH, DELETE)
carries `x-cad-viewer`, the gate a cross-site form cannot pass (403 without it). The families:

| Route | What it answers |
| --- | --- |
| `GET /api/v1/server` | who this engine is (`app`, `release`, `identityToken`, `platform`, `user`, `home`, `start`, `pick`: whether this computer has a chooser for the home's Import, `reveal`: whether it has a file manager Reveal can open, `pickAny`: whether one chooser there takes a file or a folder, a Mac's, `port`, `pid`), `instance` (a random token of this start of it: a page that sees another reloads), and `kinds` (`reads`, and each kind's `exports`) |
| `GET\|PUT /api/v1/settings` | `{"language": {"locale"}, "telemetry": {"share", "reason", "policy"}, "whats_new": {"seen", "release"}}` (`telemetry` null where the server keeps none, `saved` beside it after a change; `whats_new` the releases whose What's new the person has seen), the person's, one for every view; PUT takes the same shape, or a part of it (the read-only `reason`, `policy` and `release` ignored), and answers the whole |
| `GET /api/v1/look`, `/api/v1/look/environment` | the regular modes' look, and its Radiance image |
| `GET /api/v1/documents`, `/api/v1/documents/<kind>` | Recents (of one kind): `{"documents": [row]}`, the library's files that are there now, pinned first, then by last activity. Each row is one file's: `id`, `kind` (by its extension: an `.xbf` is an `xbf`), `record` (always `file`), `api`, `path`, `name`, `folder`, `namespace`, `opened` and `created` (the library's; null where it has none), `updated` and `size` (the file's own), `pinned`, `missing` (always false: a file that is gone is not listed), `thumbnail` and `pictured` (its picture's token and time; null with none of the file as it is now), `parts` (how many part occurrences its document holds, the count `cad inspect` gives as `parts.occurrences`, where the cache's note says for the file as it is now; null where it does not, and nothing is read to count them) and `project` (the id of the project it is in, null for none); a project's folder's rows (`GET /api/v1/projects/<id>`) are the same; `?kind=`, `?q=`, `?limit=`; `?path=` one file's envelope, known by its id from then on |
| `POST /api/v1/documents` | a file opened (`{"path"}`) or a held model served (`{"id"}`): `201 {"id", "kind", "api"}`, or `202` (and `Retry-After`) while the engine reads it |
| `PATCH /api/v1/documents` | a change to the library (`{"action", "path", "png"?}`, `path` a file's absolute path or its document's id), answered with Recents: `open` (its entry, opened now, made where it had none), `pin`, `unpin` (a pin makes the entry), `remove` (the file forgotten: its entry and what the engine holds of it; no file changes, and the cache's note of it stays), `thumbnail` (`png`, base64, kept as the cache's picture of any CAD file that is there; it makes no entry), `count` (`parts`, how many part occurrences the page read in the file, and `version`, the `etag` of the bytes it read: kept as the cache's note of the file while it is that version, the row's `parts`; a count of other bytes is no note and is dropped, and the engine reads nothing to count a file); 400 for another action, or a `path` that is no CAD file there |
| `GET /api/v1/documents/<id>` | the envelope -- `id`, `kind`, `name`, `version`, `state`, `source` (a model's script while a live worker holds it, else a file's path -- a model's `.xbf` --, either `/`-separated on every system, with `present`: whether that file is there now), `producers`, `api`, `exports`, the row (`entry`, with the project it is in, `project`: `{"id", "name", "root", "folder"}` or null, `folder` the folder of it the document is in, below its root) and its digest (`revision`), `held` for a document the engine serves; 404 `{"error": "no document <id> is held", "hint"}` for an id that names nothing, with `path`, the file it was, where the server knows it |
| `GET /api/v1/documents/<id>/version`, `.../thumbnail` | its version, waited on (**Progress**); its picture, the PNG the page kept, as it kept it (a `?v=` the page adds is ignored: it keeps an older picture out of a cache) |
| `POST /api/v1/documents/<id>/exports` | an export of it, its job (202); `GET /api/v1/exports[/<job>[/file]]` the session's epoch, a job, its file |
| `/api/v1/documents/<kind>/<id>/...` | a kind's reads (below); the id under another kind is a 404 naming its own |
| `GET\|POST /api/v1/projects`, `GET\|DELETE /api/v1/projects/<id>` | the folders a person opened as projects (`viewer/projects.py`), the latest opened first (as a project, or a file in it), each `{"id", "name", "root", "created", "opened", "missing"}`; a folder opened as one (`{"path"}`: `201 {"project", "made": true}`, or `200` with the project it is or is inside; 400 for the home folder, one above it or a disk's root); one folder of a project, `?path=` below its root (none: the root): `{"project", "path", "folders": [{"name", "path"}], "documents": [row], "truncated"}`, every subfolder and every file directly in it whose name is not hidden (no leading dot), each in natural order, the files as Recents' rows with this project. A CAD file's row is a document's, known by its id from then on; any other file's has `kind` and `api` null, and `opened`, `created`, `parts`, `thumbnail` and `pictured` null: it is no document, has no page and no envelope (404), and its id names it to Open in alone. With `?q=`, the files anywhere below that folder whose path holds every word, flat, by a walk of at most 1,000 files, 24 folders down and 1.5 seconds that enters no hidden and no build or dependency folder; `truncated` where that is not all (more than 2,000 entries in the folder, a walk stopped early); 400 for a `path` that is absolute or has an empty, `.` or `..` part, 404 for one that names no folder; one forgotten (its entry alone), answered with the projects |
| `/api/v1/local/...` | a local engine's: `folder?path=&q=` (no view of this release reads it), `files?path=` (a CAD file's bytes), `reveal`, `clipboard`, `pick` (the desktop's own chooser: `{}` a CAD file, `{"path"}`; `{"folder": true, "start"?}` a folder; `{"any": true}` either, where `pickAny` says one chooser takes both, `{"path", "folder"}`, a 400 with `folder` or on a computer whose choosers take one or the other; `{"cancelled": true}` when the person cancels), `activity` |
| `GET /api/v1/local/link` | `{"link", "expires"}`: the link (`<expires>.<mac>`, `expires` in Unix seconds), the same text every call until the token is rotated, that the page keeps in its address, so a copied address opens it in another browser on this machine; it also answers the CAD app, through a card's tunnel, for its Copy link |
| `GET /api/v1/local/open-in?id=<id>` | Open in: `{"targets": [{"target", "kind", "name", "present", "apps": [{"id", "name", "refuses"}], "default"}], "fileManager"}` -- a model's `source` (its script, kind `script`) then one `export:<kind>` for each kind of file its last build wrote, a file's `source` alone; each with whether it is there now and the apps found on this computer that take its kind (`_internal/apps.py`: looked for in the background, never on a request). The id of a file a project's folder listed since this engine started that is no document answers its one target, `source`, its `kind` by its extension (`apps.FILES`): `code` (source and structured text: the editors found), `text` (plain text, markdown, tables: the editors), `pdf`, `image`, `cad` (another CAD tool's native file), `fcstd` (FreeCAD where found), `blend` (Blender where found), or `file` for any other extension or none, which no app takes. A KiCad's `name` says its version (`KiCad 9.0.6`, `KiCad 10.99 nightly`), and `refuses: "newer"` marks one that cannot read this file's format, listed rather than hidden; `default: false` where the operating system's own handler is never started: an allow-list by extension (`apps.defaults`), so it is false on code (a handler may run it), on a `.kicad_*` file and on every extension no list names -- and on every file where there is no handler, a Linux without `xdg-open` -- and absent on a document type's other files, text, PDFs, images and other tools' CAD files; `fileManager` `finder`, `explorer` or `files`; 404 for an unknown id |
| `POST /api/v1/local/open` | `{"id", "target", "app"}`: one of those targets in one of its apps, or `"default"` (the system's own handler), started detached and never through a shell (a KiCad by its board or schematic editor, as the file's extension says; Blender on its own `.blend` as any app, and on any other file with the package's import script, `--python`, and the file as the one argument after `--`): 204; 400 for a target the id lacks, an app not found for its kind, a KiCad that `refuses` the file or `"default"` on a file whose `default` is false, whatever the request says, and for an app that could not be started (`{"error", "hint"}`: a program missing on the person's computer); 404 for an id or a file not there. Only the server's own paths and apps are opened |

A kind's routes: `xbf` (a model the engine holds, or its `.xbf` opened from disk) and `step` --
`structure`, `parts/<key>` (and its `faces|edges|vertices/<ordinal>`, `elements`, `groups`, `volume`), `measure`,
`kinematics`, `POST pose`, `POST mesh`, a model built from code's `POST parameters` and `POST preview`
(**Parameters**) and `source`; `model`, the kind 0.11 named a model the engine held by, answers
as `xbf`'s, the same routes and bodies, and is still listed in `GET /api/v1/server`'s `reads` and `exports`
(an `.xbf` opened from disk exports the file itself as `original`), and `?kind=model` lists every `xbf`; `dxf` -- `drawing`, `source`; `kicad_pcb` -- `plot` (the
board's geometry per layer and its index, made from the file and kept by its bytes: `viewer/plots.py`), `models`
(its 3D models table), `source` (0.11's `drc` is gone: `cad kicad drc` checks a board); `kicad_sch` -- `plot` (every sheet of the hierarchy a page, and the schematic's index;
`?sheet=<path>` that sheet's page alone, `index=0` without the index; the hierarchy parsed once per
revision of its files, `viewer/plots.py`'s `SchematicAnswers`), `source`; `urdf`, `srdf` --
`structure`, `parts/<digest>`, `source`; `stl`, `glb`, `3mf` -- `source`. Each engine read is
`serve.py`'s own, asked in process (`viewer/engine_app.py`): `structure` is its `/api/doc/<id>`,
`parts/<key>` its `/part/<key>`, `measure` its `/volumes` -- the vocabulary the door's `read` speaks
too (`cad inspect`), never served over the engine's HTTP listener. The look is `serve.py`'s at the
API's own paths (`/api/v1/look`, `/api/v1/look/environment`), the ones its record names, which the
daemon's listener serves as they are.

`GET /api/v1/documents/<kind>/<id>/structure` returns the structure as JSON: prototypes (key, name,
colour, `faceNames`, `edgeNames`, `vertexNames`, `faceColors` by ordinal, `material` and
`faceMaterials` by ordinal -- each every field of the `Material`, named in camelCase
(`youngModulus`, `transmissionColor`, ...), its colour the base colour it is drawn in, SI
-- `untextured` where a material carries texture maps the renderers leave out (**Materials**), and
once meshed `unmeshed`/`unmeshedCheck`), instances (prototype, path, a 4x4 world matrix,
colour), the tree, the document's version, and for an assembly with joints `kinematics` (also its
own route, `.../kinematics`): the
links (name, the instances each moves, its frame as built), the pairs (label, type, the two
links, the two frames as 4x4 matrices in their links' frames, limits and units per value), the
ground link, `asBuilt` and `configurations` (name → joint → value: a number, or a list for a
cylindrical or spherical pair), `couplings` (name → `{range, terms}`), `motions` (name →
`{duration, ease, keys}`, each key `{t, configuration}` or `{t, values}`), `loop` (the pairs
closing a loop, or null) and the build's `warnings`. A page poses the instances from it: each link's
placement at the values over its placement as built, applied to its instances.
`POST .../pose` (`{"pose": NAME | {joint: value}}`) answers the id of the
document served at that pose, where it is read (`api`), and its `kinematics.pose` the values it stands at.
The structure's `parameters` is the list the document records, always there (`[]` for none), each
parameter served with `writable`, `reason` and `source` (**Parameters**); a model's own `POST
.../parameters` sets them.
`GET /api/v1/look` is the look the regular display modes are drawn in (**The viewer and the
snapshot**), the same for every document; `GET /api/v1/look/environment` is its environment, the
Radiance image `render/studio.hdr`.
`GET /api/v1/documents/<id>/version?after=V&wait=S` answers as soon as the version is not
`V` (or after `S` seconds, at most 60): the page waits on it, so a model's new build,
or a file's new bytes, reaches it at once. Nothing is read for it: a file's version is its state
(`mtime_ns-size`), a live model's its generation, a STEP's the state of the file its conversion was made
of. Beside `version`, `building`, `failed` and `progress` it answers what only the live worker that
built a model's document knows, of that version: `parameters`, each parameter by `name` with
`writable`, `reason` and `source` (**Parameters**), or null where no live worker built it (a file's,
a model's read from its `.xbf`: every parameter its document records is then read-only, `no_worker`).

`GET .../source` of an `xbf` or a `step` is the document as an `.xbf`'s bytes, which the page reads
itself: a model's or an `.xbf`'s file; a STEP's conversion, made once by the engine's reader process
as `cad export x.step x.xbf` writes it (while it runs, `202` as `POST /api/v1/documents` answers, with
the import's last frame and `Retry-After`); a preview's (`<id>~preview-<token>`) document as the worker
that built it serialised it. Its `etag` is the version its bytes are, quoted, as the version route
spells it -- a live model's generation only while its `.xbf` is the one its run left -- so a page that
waited for a version and reads other bytes reads again once the version moves. Through the CAD app's
tunnel the page reads it a range at a time (`Range`, each part `206` with `content-range` and the same
`etag`, the later ones naming it in `if-range`: `cad_server/mcp/tunnel.py`, 4 MiB a part); over HTTP a
range is ignored and the whole file answers.

`GET .../parts/<key>` returns one part's buffer. A client reads it
with typed-array views, without parsing. It is sent immutable, so a page asks
for it with the structure's `tessellation` (`?tessellation=0.25-28.5`, the
mesh constants by name) and never draws a buffer an engine made at others. The header grew from 64 to 80 bytes in
`XBM2` (the vertex table's count and offset did not fit). The 80-byte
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

`GET .../parts/<key>/elements` is the part's whole table, `{"faces", "edges", "vertices", "groups"}`:
every element's facts by its ordinal, each what `faces|edges|vertices/<ordinal>` answers of the part's
geometry -- without the two things those add of the document, a face's `meshed` and a model's `made_by`
-- and `groups`' answer. A page asks for one element at a time; the table is what a view bundle holds of
a part (**View bundle**), where no engine answers.

`POST .../mesh?mode=inline|processes[&drop=1]` meshes every part not
held yet (with `drop=1`, every part again), in parallel, and returns the time it
took, the bytes, the triangles and the unmeshed faces.
