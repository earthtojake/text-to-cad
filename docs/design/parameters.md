# Parameters

A page of [the design documentation](README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

A script declares a model's parameters at a module's top level (law 30), and goes on with the numbers
they return:

```python
from cad import xbf
import build123d as bd

WALL = xbf.param("wall", 2.0, min=1, max=5)             # a float; WALL is 2.0
HOLES = xbf.param("holes", 6, min=3, max=12)            # an integer; HOLES is 6
ANGLE = xbf.param("angle", 30.0, min=0, max=90, unit="deg")

@xbf
def bracket():
    ...
```

**Declaring.** `param(name, default, *, min=None, max=None, step=None, unit=None)` (`parameters.py`) is
`cad.xbf.param`, the standard library alone, so `import cad` imports no kernel. It returns `default` as a
plain `int` or `float`, in a plain run as in a build: the memo's keys, what a body retains and the closure see
a number like any other. A number of a subclass of either (a wrapper an editor puts around a script's literals,
`numpy.float64`, an `IntEnum`), as a default or a bound, is taken as the plain number it holds, read by
`int`'s or `float`'s own conversion (never the subclass's), and checked and recorded as that number. An `int`
default makes an integer parameter, whose bounds, step and values are whole numbers; a
`float` default a float one. Refused by name: a `bool`, a number that is not finite, anything else; a name that
is not `[a-z][a-z0-9_]*`; an option outside `min`, `max`, `step` and `unit` (law 15); `min` not below `max`, a
default outside them, a `step` not above zero, a unit other than `mm` or `deg`; and a call whose caller is not a
module's top-level code (a body replayed from the memo does not run, and its declaration would be lost). In
the program's own process that is all it does.

**Recording.** The worker loads the script inside `parameters.recording` (`build._build`), which starts from
no declaration, as the load starts from no model. Each call from a first-party file (`kernel.trace`'s: the
model's own code, never a library's) is recorded as a `Declared`: what it declares, the file and line of the
call, and where its default is spelled -- the call found by the code position its frame stands at
(`f_lasti`, `co_positions()`; where the interpreter keeps no columns, the one call on the line that declares
the name), its default argument found in the file's syntax tree (`ast`, columns in UTF-8 bytes), and kept as a
byte span only when it is a plain numeric literal, with or without a leading minus, whose bytes read back as
the value; the span comes with the digest of the file's bytes it was found in (`digest`). A default that is
anything else (a name, an expression) is recorded with no span, and so is one the recording cannot tell is that
declaration's alone: a call whose name is not a string in the code (`param(n, 1)` in a loop, `param(f"x{i}", 1)`
in a comprehension: one literal, many names), two declarations at one literal (both lose it), and every call in
a file whose bytes are not UTF-8 or whose coding cookie names another coding (the parser's columns are bytes of
the text as UTF-8, the file's own only then). Each is listed `expression`. A name declared twice in a run is
refused, naming both `file:line`.

**Which a model has.** `BuildContext.parameters(model)` (`parameters.rows`): every declaration of the run,
the model's own -- declared in its script, writable where it has a span (`expression` where it has none)
-- and the shared ones, declared in any other first-party module the run loaded, listed and never writable
(`shared`). Every model of one script lists the same. A child model of another script lists what a build of
its own script would: the declarations of the files its script's closure reaches.

**The document.** The record (`parameters.record`): ASCII JSON on the main label under `PARAMETERS_GUID`
(`document.py`), beside the closure and the animations' record: a list of `{name, value, kind, min, max,
step, unit}`, an option not declared `null`, in the order declared; no file, no line, no span. A model whose
script declares none writes no attribute, so its bytes are what they were before parameters existed. The
record is part of the document's signature, and a model taken from its key (the worker's last build, its
`.xbf`) is built again when the record the script declares now differs from the one it holds
(`build._taken`), so a document never lists values its code no longer has. The record is part of its revision
too (`previewing.revision`: the closure's key and the record, digested, for a document that records any): a model
whose body reads no parameter of its script -- a sibling's `wall` -- has the same key after `wall` changes, but
not the same document, so it is a new generation, its pages fetch it again, its `.xbf` is written again and
its rows are served at it, however the record changed (an edit and a run). Its `.xbf`, and an exported one, carries
the same record (`Loaded.parameters`; an export writes the document's own, `export/tree.py`'s `tree_of`); opening
that file in a page shows no Params tab, since no live worker holds it. It is an attribute of its
own under a GUID of its own, which a reader that does not know it passes over, and a document without it reads
as one with none: the format did not move for it, and documents earlier releases wrote read as they did (law 14,
tier 3). STEP, GLB and the other translations carry none.

**Held while the worker lives.** The build's report carries the rows with their spans and digests
(`report["parameters"]`). A script's own worker (**A script's worker**), which builds every model a run calls, keeps the rows itself
(`cad._engine.previewing.Book`): it takes them out of each report before it answers, with the document's
generation (kept by a build of the same revision, a closure's key and the rows it recorded) and where its last
run ran, and answers them while it lives, `{"op": "parameters", "document"}`; its `state.json` says how many
each document records. It answers `{"op": "preview", "document", "values"}` as steps 1 to 5 below do, in the
same line as its builds: one asked while a build runs or waits is refused `busy`, one waiting when a build is
asked is answered `busy`, and per document one waits, the newest (`superseded`). The rows are in memory alone,
never in the record, a file or an answer but these, and a worker retired or gone takes them with it. The viewer asks
them of the live worker that lists the document in its `state.json`, found by the document's id
(`_viewer.live.LiveModels.parameters`).

**What the page reads.** The page reads the parameters a document records in its `.xbf` in the document's structure,
as its backend made it, and hears what only
the live worker knows of them in the document's read (`GET /api/documents/<id>`'s `parameters`, while a live worker
holds its build: each row whole, with `writable` (whether a preview may set it), `reason` and `source`; none where
no live worker built it). An inspection's structure carries the same (`render.kept.Kept.inspected`: the
document's `parameters`, `[]` for none, through `parameters.served`): its file's reader knows no worker, so
`cad inspect` asks the live worker that holds the document for its rows (`api._stated`, `LiveModels.model`) and
serves them again with them. `writable` is true only for a model's document whose live worker recorded a span for the value
the document holds; else `reason` is one of
`no_worker` (no live worker recorded where it is: a model's `.xbf` no worker holds, an exported or a copied one
among them; the script must run again), `shared` or `expression` (no
span: an expression, or a literal not that declaration's alone, above).
`source` is the declaring file by its absolute path, and null where nothing live says it; the page shows it short,
from the script's folder where it is under it, else by its name (`parameterFileLabel`), and the prompt its Params
chip writes names it whole. `cad inspect` lists the same rows, of an id and of an `.xbf` file (`api._summary`'s
`parameters`).

**Changing a value.** A value changes in the code alone: an edit of the script and a run. No command, library
function or route writes a parameter. A person who tries other values in the viewer (**Previewing**, below) sends
them to the agent in a prompt (the Quick Edit's Params chip, its values in the prompt's text), and the agent sets
them in the code and runs the script; the next version of the document holds them.

**Previewing.** The page's Params tab shows the model at its drafts as a person moves them:
`POST /api/documents/<id>/preview` with `{"values": {...}, "page":
token}` (`_viewer/http_app.py`, behind
the guard header and the page token every changing route has; only a model's document has it, and it names a
document, parameters, numbers and the page's token alone, never a path or text; `page` a token of the page's own making, letters,
digits, `-` and `_`, which keeps one page's previews from another's), forwarded by the viewer to the live worker that holds the document (`_viewer.live.Previews.preview`; a document's
`parameters.preview` on the page; no command and no library function: nothing but the page reads what it makes).
Where no live worker holds it, the answer is `no_worker` and the page shows no Params tab. The worker writes
nothing, and does in order:

1. The values checked against the rows its last run recorded (`parameters.changes`, `previewing.Book.checked`);
   every name one of the rows, else `unknown_parameter`; every one writable, else `not_writable` with its
   `reason`; every value a finite number of its parameter's kind -- an integer parameter takes an integral one --
   within its declared range, else `not_a_number` or `out_of_range` (an integer beyond what a float holds is
   `not_a_number` whatever the range; a float is rounded to six decimals, and a value that is not zero but rounds
   to zero is `not_a_number`). Values that are all the document's build nothing: the page's previews are let go
   and the answer is `{"id", "preview": null}` (the page's Reset, a new version that holds them).
2. A build of the script comes first: one under way or waiting in the worker refuses the preview `busy`.
3. Per document, one preview builds at a time and one waits: a request that comes while one builds waits in the
   slot, and a newer one takes its place, the one replaced answered `{"id", "superseded": true}`, never built. A
   build that is asked answers the one waiting `busy`, so a preview never runs before a run; one already
   building finishes -- a kernel call is not cut short -- and the run waits for it, that one build at most.
4. Its turn come, the values are checked again (a run may have landed meanwhile), and the script's bytes against
   the digest and spans its last run recorded (`parameters.standing`: `script_changed`). A preview runs the
   script as it is on disk -- the worker loads its modules again from their files, and keys the memo by their
   source there -- so a script changed by hand since its run is refused, never built: its new code at the last
   run's positions of the numbers would be neither run. The worker never looks at the file for any other reason,
   and says nothing of it before a preview reads it.
5. The worker that recorded the rows (no other: one started afresh holds neither the rows nor the memo,
   `no_worker`) builds it in the last run's working folder and environment (`worker.py`, `build.preview`). It loads
   the script as a build does but inside `parameters.recording` given the values: each declaration of those names
   in the model's own script returns the value asked, not its default, and records it as its value; a load whose
   declarations are not where the run recorded them, or not of its digest, is `script_changed`
   (`parameters.previewed`). It builds the one model on screen, not the run, in a run of the worker's memo, so
   every kernel call keyed by its inputs is a hit where the values do not reach it, and a value tried before (a
   slider dragged back) is a hit throughout while the memo keeps that run (its last `RUNS_KEPT` runs, previews
   among them). A body whose key falls back to its module's bytes (law 5's fallbacks: a `globals()`, a value with
   no canonical form) is keyed by the values too (`BuildContext.preview`), since a preview leaves those bytes as
   they are and must not replay another value's run. Nothing a build keeps is touched: no declared file is
   written, no document is kept (`_WRITTEN`), no closure or provenance record is made,
   nothing is taken from an `.xbf`, and where the worker's last run ran (`ran`) is not changed; no progress frame is sent, so no page shows a build. It answers the structure, and the
   previewed document as an `.xbf`'s bytes, saved as a build saves its own (`document.saved_bytes`), which the
   viewer keeps for the page: about 0.4 s and 10 MB of bytes for a document of 249 parts.
6. A model that fails at those values is `build_failed` with the build's words as `detail`; the page keeps the
   last preview that built. Else, before it answers, the worker writes the mesh of each part the preview made new
   where the viewer's store answers a page, and makes the document's structure of its description
   (`giving.previewed`); the preview's bytes and that structure are sent back to the viewer, which writes the bytes
   to a file of its own, named as the document's file, keeps the structure under that file's version, and holds the
   file under an id of its own,
   `<id>~preview-<token>` (`live.Previews`, `serve.Server.keep_preview`), and answered `{"id", "preview": {"id", "version",
   "basis", "values", "seconds", "memo"}}` -- `basis` the document version it was built against, `memo` the
   build's hits and misses -- which the route answers `{"preview": <the preview's read> + {"values", "basis",
   "seconds", "memo"}}`, `basis` the document's read's version (**Wire format**).

A preview is a document of its own id, of that one file (`GET /api/documents/<id>~preview-<token>`, its
`file?name=`, its `export`; `serve.Server.preview_file`, its version the file's), and the page reads it as it reads
any document the viewer serves: what it draws of it -- its structure, its parts' meshes, a part's element table at
the first pick in it -- from `/api/derived`, which finds its structure and its meshes kept already (step 6), and
makes of that file by its reader what the store lacks (`making`: an element table, a piece removed since), and
each download from its `export`, written by that reader (`exporting`); the page reads
again only the parts whose geometry keys it has not held. It has no thumbnail and no Recents row
(`http_app.PREVIEW_MARK`); only the page that asked is told its id. It is never the document: the document's
structure, version, record, `.xbf` and every verb of it are as they were. A page holds two at most (the one
drawn and the next), the viewer those of eight pages; a page's are let go by its next preview, by values equal to
the document's, and once nobody has read them for `PREVIEW_IDLE` seconds (half an hour, `Previews.expire` at the
viewer's `tend`: a page on a preview reads from it again only at a pick in a part not measured yet, or a download).

**Where a preview lives.** In the cache folder, `previews/<process>/<page>/<slot>/<the document's file name>`
(`live.Previews`): `<process>` the viewer's (its id and when it started), `<page>` a digest of the document's id and
the page's token, `<slot>` one of the page's two, a page's next preview written over the one it lets go, so the
reader of that file, started where a page's read first needs it, reads each later one warm; its downloads beside it
(`exports/`). A preview let go has the structure kept of it removed (named by its file's version, which nothing
else names; its parts' meshes are kept by their geometry, as every document's are, and stay until `cad cache prune`),
and its slot, where no later preview took it: the file, its downloads, and the slot's reader, asked to retire. A
page's folder goes with its last slot, and a viewer that starts removes the folders of viewers that no longer
run.

A refusal is `parameters.ParameterRefused`, a `ValueError` with `code` (one of `parameters.CODES`), `hint` and,
for `not_writable`, `reason`. The route answers `200` with the answer, and a refusal as every route does (`{"error",
"hint"}`) with `code`, `reason` and `detail` (a failed build's whole words) likewise: `400` for `unknown_parameter`,
`not_a_number` and `out_of_range`, `409` for the rest (`wire.PARAMETER_STATUS`); a body that is not `{"values":
{...}, "page": token}` is a `400` with no `code`.
