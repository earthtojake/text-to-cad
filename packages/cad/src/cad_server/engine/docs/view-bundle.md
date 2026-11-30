# View bundle

A page of [the engine's documentation](../README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

A page shows a document by asking the engine for each thing it draws (**Wire format**), and the engine
makes some of those answers when asked. A **view bundle** is the same answers made ahead of time and
written as files in one folder, so that a page can show the document with no engine and no kernel behind
it. It is a share's view: `cad share` has the running server write the shared file's bundle into that file's
folder of cad's cache, `documents/<id>/view/`, and uploads its files, sending only the ones its share does not
hold yet (**Sharing**); the hosted viewer opens it from the share service. Nothing else writes one: it is no
export (no `cad export` destination names one, and a `.view` folder is refused as any suffix no
export knows), and the engine writes one only when a file is shared (law 2).

**A kernel document has none.** A model's, an `.xbf`'s and a STEP's page reads the document's own file (`GET
<api>/source`: **Wire format**) and derives everything it shows from it in the browser, so no answer of the
engine's is written ahead for one: the bundle writer refuses one by name before it reads anything, and the
`documents/<id>/view/` folder an earlier release wrote of one is a leftover `cad cache prune` and `clean` remove.
Its share's view is a manifest naming the document and the file itself (**Sharing**). The library's half of it is
`api.bundle(path, folder)`, the request `{"op": "bundle", "path", "folder"}`; its answer is what was written:
the folder, its `document`, how many `files` it holds, and the paths this writing `written` and `removed`. Of a
kernel document it writes nothing and answers `{"document"}`, the document as its page names it, refusing an `.xbf`
that is no document cad wrote (`document.refuse_unwhole`) as a read of it would.

## Layout

A file is an HTTP answer, byte for byte, at the path of its route below the document's API
(`/api/v1/documents/<kind>/<id>/`), with an extension for what it is. The engine's own reads, the same
for every document, are at the root likewise. So a reader maps each read of a page to one path:

| A page's read | In the bundle | Held by |
| --- | --- | --- |
| `GET /api/v1/documents/<id>` (the envelope) | `manifest.json`'s `document` (below) | every bundle |
| `GET <api>/source` | `source.stl`, `source.glb`, `source.3mf`: the file, which its page parses, the bytes the share's files judged it by | an STL, a GLB, a 3MF |
| `GET <api>/drawing` | `drawing.json` | a DXF |
| `GET <api>/structure` | `structure.json` | a robot description |
| `GET <api>/parts/<digest>` | `parts/<digest>.glb`: a primitive cad meshed | a robot description |
| `GET /api/v1/local/files?path=<a link's mesh>` | `meshes/<sha256>.<format>`: the mesh file, named by its bytes | a robot description |
| `GET <api>/plot` | `plot.json`: the board as geometry per layer, its pours KiCad's refill where KiCad could refill them (below) | a KiCad board |
| `GET <api>/plot?sheet=<path>&index=0` | `sheets/<path>.json`: each sheet's page | a KiCad schematic |
| `GET <api>/plot?sheet=<path>` | `sheets/<path>.json` with `schematic.json`, the hierarchy's index, put back as its `schematic` (below) | a KiCad schematic |
| `GET /api/v1/documents/<id>/thumbnail` | `thumbnail.png` | a document whose page kept a picture |

Nothing else a page asks has a file: a version to wait on, an export and everything under `/api/v1/local` need an
engine. A bundle is one document as it stood, so its reader offers none of them.

**The look, the page's own.** The look a kernel document is drawn in (`GET /api/v1/look` and its environment
image, `GET /api/v1/look/environment`: **The viewer and the snapshot**) is a constant of the release, the same for
every document, so no bundle holds it. The viewer's page carries its own copy of both, as it does on an engine's page
-- the record, which the bundled `@cad/core` holds as `lib/xbf/look.generated.js`, made from its release's, and the
image, `studio.hdr`, a file of its own build -- and draws by them, reading nothing of a bundle's `look/`.

A `<digest>` and a sheet's `<path>` are path segments: ASCII letters,
digits, `.`, `_` and `-` as they are, every other byte `~` and its two hex digits (a schematic's sheet `/Power/`
is `~2FPower~2F`), so a segment is a
file name on every system and reads the same in a URL as on a disk.

**A board, in 2D.** A board's bundle is its plot alone: a share shows a board in 2D, its layers as KiCad draws
them. Its 3D -- the slab, and each part standing on the STEP its footprint names -- is a GLB of its own, an export
(`cad export BOARD board.glb`), shared as a file of its own; so a board's 3D models table (`GET <api>/models`)
and the STEPs it names are no files of a bundle, and its reader answers no 3D of a board. The 3D model files of a
board's project are among its share's files, its assets, which an import writes (**Sharing**).

**A schematic, a sheet at a time.** A schematic's page reads the sheet it shows, the first with the hierarchy's
index (every sheet, part, pin and net) and each other without it (`index=0`). The index is the same in every
sheet's answer, so a bundle holds each sheet's page without it, byte for byte, and the index once, in
`schematic.json`: compact JSON of the answer's `schematic`. A reader answers a sheet read with the index as its
page with `schematic.json` put back as its `schematic`, its last member, which is that answer.

**Where a file is not the answer.** A bundle holds no path of the computer it was made on, no source code
and nothing a kernel must read (no `.xbf`, no STEP, no shape). One answer says something of that computer, and is
the answer but for that:

- A robot's structure names each visual's mesh by its path in the bundle (`mesh.url`: `parts/<digest>.glb`,
  `meshes/<sha256>.<format>`, relative to the bundle's root) where the engine's answer names the URL it
  serves it at, and the `path` a link's facts give a mesh file is the file's name alone. A mesh file is the
  share's files' copy of it, judged as they judge it: one they leave out is none of the bundle's, its `url`
  `meshes/left-out-<n>.<format>`, a path the bundle holds no file at, and its facts' `path` the name its
  description gives it. A mesh file that names other files (a GLB's external buffer or texture) is bundled
  as it is, without them.

A JSON file that would still name the folder its document came from fails the writing rather than being
written (law 16): what is left is the document's own text (a label, a note) or a mistake. Nothing in a
bundle is the document's envelope, which says where things are on one computer: the manifest says what a
reader needs of it. `thumbnail.png` is the picture a page last kept, which may be of an earlier version.

**Named by content.** A robot's primitives are named by their digests, as their URLs are, and its mesh files
by their bytes. So they are the same bytes in every bundle that holds them, and a server may keep them for
ever. The files at the bundle's root are the document's own and change with it.

## The manifest

```json
{
 "format": "view-bundle/1",
 "document": {"id": "64e0eca9-…", "kind": "urdf", "name": "arm.urdf", "version": "2d7477b07ccdfa4c"},
 "made": {"tool": "cad", "release": "0.11.17"},
 "files": {
  "structure.json": {"bytes": 4082, "sha256": "…", "type": "application/json"},
  "meshes/18385ab0….stl": {"bytes": 6084, "sha256": "…", "type": "model/stl"}
 }
}
```

`format` names the layout: a change within `view-bundle/1` only adds, and a reader of another number reads
none of it (law 14, tier 4). `document` is the document's `id`, its `kind` (the API's: `xbf`, `step`,
`stl`, `glb`, `3mf`, `dxf`, `urdf`, `srdf`, `kicad_pcb`, `kicad_sch`; a share's view of an `xbf` or a `step`, below),
its `name` and the `version` its files are of (the envelope's). `files` is every other file of the
bundle by its path, with its size, its SHA-256 and the content type its answer was sent with, which a file
server that knows no `.stl` or `.glb` is told from here. The manifest holds no time and no path: a document
gives the same manifest each time it is written.

A share's view of a kernel document is a manifest of this layout too, made by `cad share` itself and written
nowhere (`sharing.kernel_files`): its `document` (kind `xbf` or `step`) and one file, `document.xbf` or
`document.step`, the shared file itself, which its page reads (**Sharing**).

## Writing one

The writer is the server's (`viewer/bundle.py`), since the answers are: it opens the document as a page
does, asks the page's own application, in process, for each read, and puts each answer's bytes at its
path. It makes no answer itself, so what a bundle holds is what a page is told, and kernel work stays in
the engine's own processes (law 19). The library's half is one request through the door (`api.bundle`,
`{"op": "bundle", "path", "folder"}`): there is no bundle without a server to ask.

Every answer is gathered into a folder made beside the bundle's before the bundle's own is touched, so a
writing that fails leaves what was there as it was (law 16). A new bundle is then that folder, renamed. A
bundle written over an earlier one by the same release keeps each of the earlier one's content-named files
whose bytes are still what its manifest says, asking the engine for nothing of that part; it moves in the
files whose bytes changed, then the manifest, last, then removes the files the earlier manifest named and
this one does not. So after an edit of one mesh file a robot's bundle costs that file, and a folder
whose manifest names a file holds it. Those moves are one file at a time: a bundle read while it is written
over can hold a root file newer than its manifest says, until the manifest lands. `cad cache prune` removes a
bundle with its file's folder once the file is gone.

A folder that holds anything but a bundle is refused before anything is asked, as is a file the engine
does not read, a kernel document, and a type no bundle is made of. A document that changes while it is read (a file
rewritten) is read again from the start, three times at most, then the writing fails saying
so.

**A KiCad board's and schematic's.** A board's plot is made off the request, as its page waits for it (a 202
while it is made): its pours KiCad's refill of a copy, in the kicad integration's environment, the person's file
never written; without KiCad, or where the refill is off (`CAD_KICAD_REFILL=0`) or fails, the board as saved, the
plot's `pours` saying so, which the shared page shows as the engine's does; and nothing else of the board (above).
A schematic's sheets are read from its index, the root's page first: a sheet rewritten while they are read changes
that page or the index, and the writing begins again.
