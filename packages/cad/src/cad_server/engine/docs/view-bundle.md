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

**A KiCad board or schematic has none either.** Its page plots its project's files itself (**Wire format**: `GET
<api>/project`), so the writer refuses one by name, and its share's view is a manifest naming the document, its own
file among its files (`document.file`, below), and those files, each at `files/` and its path among the share's files
(`sharing.kicad_files`: a board and its `.kicad_pro`, a schematic's every sheet and its project file). A plot bundle an
earlier release kept of one (`plot.json`, `sheets/`) is a leftover `cad cache prune` removes; the viewer still reads
one, a share an earlier release made.

**A robot has none either.** Its page resolves the robot from its files itself (**Wire format**: `GET <api>/project`,
**A robot's files**), so the writer refuses one by name, and its share's view is a manifest naming the document, its
description among its files (`document.file`), and those files, each at `files/` and its path among the share's
files (`sharing.robot_files`: the description, an SRDF's URDF, each mesh file it names), with what the page needs
beside them (`document.urdf`, `packages`, `references`, `leftOut`, below). A robot bundle an earlier release kept of
one (`structure.json`, `parts/`, `meshes/`) is a leftover `cad cache prune` removes; the viewer still reads one, a
share an earlier release made.

**A kernel document has none, nor a DXF.** A model's, an `.xbf`'s, a STEP's and a DXF's page reads the document's
own file (`GET <api>/source`: **Wire format**) and derives everything it shows from it in the browser (a DXF's
drawing by the view core; a DXF's bundle an earlier release made, its `drawing.json`, the viewer still reads), so no
answer of the
engine's is written ahead for one: the bundle writer refuses one by name before it reads anything, and the
`documents/<id>/view/` folder an earlier release wrote of one is a leftover `cad cache prune` and `clean` remove.
Its share's view is a manifest naming the document and the file itself (**Sharing**). The library's half of it is
`api.bundle(path, folder)`, the request `{"op": "bundle", "path", "folder"}`; its answer is what was written:
the folder, its `document`, how many `files` it holds, and the paths this writing `written` and `removed`. Of a
kernel document or a DXF it writes nothing and answers `{"document"}`, the document as its page names it, refusing an `.xbf`
that is no document cad wrote (`document.refuse_unwhole`) as a read of it would.

## Layout

A file is an HTTP answer, byte for byte, at the path of its route below the document's API
(`/api/v1/documents/<kind>/<id>/`), with an extension for what it is. The engine's own reads, the same
for every document, are at the root likewise. So a reader maps each read of a page to one path:

| A page's read | In the bundle | Held by |
| --- | --- | --- |
| `GET /api/v1/documents/<id>` (the envelope) | `manifest.json`'s `document` (below) | every bundle |
| `GET <api>/source` | `source.stl`, `source.glb`, `source.3mf`: the file, which its page parses, the bytes the share's files judged it by | an STL, a GLB, a 3MF |
| `GET <api>/project`, `GET <api>/source?name=<name>` | `files/<path>`: the project's files the page plots, the manifest's `document.file` its own (a share's view alone, above) | a KiCad board, a KiCad schematic |
| `GET <api>/project`, `GET <api>/source?name=<name>` | `files/<path>`: the robot's files the page resolves, the manifest's `document.file` its description (a share's view alone, above) | a robot description |
| `GET /api/v1/documents/<id>/thumbnail` | `thumbnail.png` | a document whose page kept a picture |

Nothing else a page asks has a file: a version to wait on, an export and everything under `/api/v1/local` need an
engine. A bundle is one document as it stood, so its reader offers none of them.

**The look, the page's own.** The look a kernel document is drawn in (`GET /api/v1/look` and its environment
image, `GET /api/v1/look/environment`: **The viewer and the snapshot**) is a constant of the release, the same for
every document, so no bundle holds it. The viewer's page carries its own copy of both, as it does on an engine's page
-- the record, which the bundled `@cad/core` holds as `lib/xbf/look.generated.js`, made from its release's, and the
image, `studio.hdr`, a file of its own build -- and draws by them, reading nothing of a bundle's `look/`.

A sheet's `<path>` is a path segment: ASCII letters,
digits, `.`, `_` and `-` as they are, every other byte `~` and its two hex digits (a schematic's sheet `/Power/`
is `~2FPower~2F`), so a segment is a
file name on every system and reads the same in a URL as on a disk.

**A board, in 2D.** A share shows a board in 2D, its layers as KiCad draws them. Its 3D -- the slab, and each part
standing on the STEP its footprint names -- is a GLB of its own, an export (`cad export BOARD board.glb`), shared as a
file of its own; so a board's 3D models table (`GET <api>/models`) and the STEPs it names are no files of its view,
and its reader answers no 3D of a board. The 3D model files of a board's project are among its share's files, its
assets, which an import writes (**Sharing**).

**Where a file is not the answer.** A bundle holds no path of the computer it was made on, no source code
and nothing a kernel must read (no `.xbf`, no STEP, no shape). One answer says something of that computer, and is
the answer but for that:

- A robot's view names each of its files by its path among the share's files, under the project a share takes
  them from: no path of the computer, and of a file left out, the path its description's reference leads to from
  the project (`../parts/tip.stl`), which its description says already. A mesh file that names other files (a GLB's
  external buffer or texture) is held as it is, without them.

A JSON file that would still name the folder its document came from fails the writing rather than being
written (law 16): what is left is the document's own text (a label, a note) or a mistake. Nothing in a
bundle is the document's envelope, which says where things are on one computer: the manifest says what a
reader needs of it. `thumbnail.png` is the picture a page last kept, which may be of an earlier version.

The files at the bundle's root are the document's own and change with it.

## The manifest

```json
{
 "format": "view-bundle/1",
 "document": {"id": "64e0eca9-…", "kind": "stl", "name": "bracket.stl", "version": "1717171717171717-6084"},
 "made": {"tool": "cad", "release": "0.12.0"},
 "files": {
  "source.stl": {"bytes": 6084, "sha256": "…", "type": "model/stl"}
 }
}
```

`format` names the layout: a change within `view-bundle/1` only adds, and a reader of another number reads
none of it (law 14, tier 4). `document` is the document's `id`, its `kind` (the API's: `xbf`, `step`,
`stl`, `glb`, `3mf`, `dxf`, `urdf`, `srdf`, `kicad_pcb`, `kicad_sch`; a share's view of an `xbf` or a `step`, below),
its `name` and the `version` its files are of (the envelope's), and of a KiCad board or schematic `file`, its own
file's path among them (`files/<path>`); of a robot `file`, its description's, `urdf`, an SRDF's URDF's (or null),
`packages`, each ROS package's folder by its path among the files, `references`, the path of the file each absolute
reference names, and `leftOut`, each file a share left out, by that path, `reason` and `said`. `files` is every other file of the
bundle by its path, with its size, its SHA-256 and the content type its answer was sent with, which a file
server that knows no `.stl` or `.glb` is told from here. The manifest holds no time and no path: a document
gives the same manifest each time it is written.

A share's view of a kernel document is a manifest of this layout too, made by `cad share` itself and written
nowhere (`sharing.kernel_files`): its `document` (kind `xbf` or `step`) and one file, `document.xbf` or
`document.step`, the shared file itself, which its page reads (**Sharing**); so is a KiCad document's
(`sharing.kicad_files`) and a robot's (`sharing.robot_files`).

## Writing one

The writer is the server's (`viewer/bundle.py`), since the answers are: it opens the document as a page
does, asks the page's own application, in process, for each read, and puts each answer's bytes at its
path. It makes no answer itself, so what a bundle holds is what a page is told, and kernel work stays in
the engine's own processes (law 19). What is left to write one of is a mesh file (an STL, a GLB, a 3MF). The library's half is one request through the door (`api.bundle`,
`{"op": "bundle", "path", "folder"}`): there is no bundle without a server to ask.

Every answer is gathered into a folder made beside the bundle's before the bundle's own is touched, so a
writing that fails leaves what was there as it was (law 16). A new bundle is then that folder, renamed. A
bundle written over an earlier one moves in the files whose bytes changed, then the manifest, last, then removes
the files the earlier manifest named and this one does not. So a folder whose manifest names a
file holds it. Those moves are one file at a time: a bundle read while it is written
over can hold a root file newer than its manifest says, until the manifest lands. `cad cache prune` removes a
bundle with its file's folder once the file is gone.

A folder that holds anything but a bundle is refused before anything is asked, as is a file the engine
does not read, a kernel document, and a type no bundle is made of. A document that changes while it is read (a file
rewritten) is read again from the start, three times at most, then the writing fails saying
so.
