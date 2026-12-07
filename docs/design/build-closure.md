# Build closure

A page of [the design documentation](README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

A model's document is its own cache, as a FreeCAD document is: opened, it is what was last
computed, and only what changed is computed again. It is the model's `.xbf`, which every run writes (law 10),
and the engine keeps no other copy (**The store**). Its main label names what
wrote it (`cadgen.engine xbf/10 (cadgen <release>)`, `document.Loaded.writer`) and holds the model's build
closure (`previous.py`, a `TDataStd_AsciiString` beside the writer's, schema `cadgen.engine
closure/4`), pointers and digests only (law 1), and nothing of a version control's -- the engine calls
no git. It names what the document was built from and what built it, the toolchain:

```
schema    "cadgen.engine closure/4"
engine    {"release": "cadgen 0.12.0", "format": "xbf/10", "digest": ...}  the format (keyed); the release and
                                                                     the engine's code digest (information only)
libs      {"build123d": "0.13.0", "OCP": "8.0.1.1",                   geometry and materials libraries (keyed);
           "bd_materials": "...", "threejs_materials": "..."}         OCP leads with the OCCT it wraps
platform  {"python": "3.12.10", "system": "Darwin", "arch": "arm64"}  the system and architecture (keyed),
                                                                     Python (information only):
                                                                     platform.python_version(), .system(), .machine()
environment "29036dcccc22af74"                                        what the environment holds beside the
                                                                     release's own packages (keyed); null: the base
source    {"kind": "script", "path": "../src/tom.py", "function": "tom", "sha256": "41d0..."}
modules   [["../src/lib/arm_parts.py", "9f3c...", "a07e..."], ...]
inputs    [["file", "../STEP/gripper.step", "c0de..."], ["read", "../src/lib/ids.json", "77ab..."], ...]
dependencies [["../pyproject.toml", "5b2c..."], ["../uv.lock", "e81f..."]]
bodies    how many bodies the model is
key       one digest over the format, libs, system and architecture, the environment, and the code (the source's
          path and function, the modules' digests and the inputs); null where the closure cannot
          say all the model is made of
```

Beside it on the main label, a document whose build made an `animation()` holds the compiled
tracks as a second build record (**Animations**); the closure neither counts nor keys them: they
are what the code the key covers made.

Every path is relative to the xbf's folder. `modules` lists each first-party module the
script's load imported or the model reaches, with a digest of what the model reaches in it: its
functions' code objects with no line tables or docstrings, its classes, the values its bindings
hold (a path value inside the script's folder relative to it), the top-level statements of each module the
load imported that act beyond the module's own names, with what they reach (a seed set, a value stored on a
library, and a call whose callee's body does so, a binding's `READY = setup()` too, the callee found by the
names the call is made through; not a call that only makes its value, a library's `Path(__file__).parent` or
`bd.Box(...)`, a function's that only computes: **Body retention**, its limits **Known and accepted**), and,
for a module that falls back to its bytes, each file of its import closure by its bytes.
A comment or a blank line changes no digest; a module the model loads and does not reach holds the empty one.
Beside it each module, and the script (`source.sha256`), has the SHA-256 of its bytes, which any
edit changes: a tree of source is checked against the record by its bytes, with nothing run. They are the bytes the
build compiled (`previous.built_digest`, kept as the build's loader reads each module), never the file as it is
when the record is written: an edit saved while a build runs is the next build's, and `made_by` says the source
`changed`.
`inputs` lists every file a body read -- through the engine (`file`: `step.read`, `xbf.read`,
`stl.read`, build123d's importers), itself (`read`, a `null` digest for one it found missing;
a motion's function's reads too, **Configuration sequences**), or a text's font (`font`) -- by the
SHA-256 of its bytes (a font by its family and its file's digest); a file read past the engine's
readers leaves the key null (**Body retention**). Code a body loaded when it ran, by a name no
source spells, is a `read` too: each file of it, with every first-party module that was in memory,
by the bytes its code was compiled from, and each file the script's load read where a body holds a
value made of one that the key cannot take by what it is; code run from bytes nobody read leaves
the key null (**Body retention**). A folder a body listed (`glob`, `os.listdir`, `os.walk`), or the load a body
is held to did, is a `list`: `["list", "../parts", "5e0d..."]`, the SHA-256 of its names, each with what it names
(a `null` digest for one it found missing); a file added there, removed or renamed builds the model and says so
(`the folder ../parts changed`). A body that started a program or connected to another process (`subprocess`,
`os.system`, a `multiprocessing` pool, a socket), or the load a body is held to that did, took in what no input
holds: the key is null, and the model builds on every run (**Body retention**). So did a body whose thread (a
`ThreadPoolExecutor`, `threading`) read a file, listed a folder or started a program, and one held to a load whose
thread did: no input can say which body's result that went to. Where a body, or the load a body is held to, named a file by a path
relative to the working folder, or read that folder to make one absolute (`Path("cfg.json").resolve()`),
`["folder", ".."]` holds that folder, relative to the document's: from
another folder the same name is another file, so a run there builds and says so (`the working folder its
relative paths resolve in is ../other, not ..`); a model that names its files by their own paths
(`Path(__file__).parent / "in.step"`) holds no folder and is taken from any. `dependencies` lists the files that say what the
script's environment is made of, each with the SHA-256 of its bytes: a `pyproject.toml`, a
`uv.lock`, a `uv.toml` and a `requirements.txt` in the script's folder and each folder over it, up
to its project's (the first that holds a `pyproject.toml`, or a checkout's root). Neither the byte
SHA-256s nor the dependencies are keyed: a comment, or a lock nobody installed from, builds nothing
again. What is keyed is the environment a model was built in (`environment`, `previous.environment`): a
package a model imports from it is no first-party code, so no walk reads it, and the `libs` are cad's
own four. It is what the environment itself is named by (**Running a model**, **One per distinct
set**), less the release and what else names its base: a digest of its marker's `spec` (the
integrations, the requirements a run asked for with `--with`, a script's header or a project's lock,
uv's options) and `local` (what each local package, requirements file and lock among them was when
the environment was made), with the version installed of each requirement the spec names. So a local
package edited, another version asked for and a lock changed, each of which makes another
environment, build the models that run in it, saying `rebuilt: the packages of its environment
changed`; the same packages under another release of cad take the document. It is `null` for the
base, and for an environment cad did not make (a person's own virtual environment, whose packages
are theirs to keep or change). The
record holds no name of the code's: what the model reaches in each module by name, which a rebuild
names as it changes (`../src/lib/arm_parts.py: peg changed`), is kept in the building process's
memory alone (`previous._NAMED`), never written (a short digest of a small constant could be
guessed from it); a rebuild of a record read from the file names the module alone.
`cad inspect DOC` prints the closure and a recipe to build the document again (`rebuild`: the
script and its function, the files the record names, each by its path here, and the `cad run`
that builds it; `previous.recipe`), `cad.inspect(doc)` and `document.Loaded.closure` read it.

**When the toolchain or the format moves.** The key covers the document format
(`previous.FORMAT`), the kernel and library versions (`libs`: build123d, OCP,
bd_materials and threejs_materials), the operating
system and the architecture, along with the model's code and inputs. An arm64 kernel and an
x86-64 one write other bytes of one model; a system, architecture or library change rebuilds it,
saying what moved (`rebuilt: arm64 became x86_64`). The release (`engine.release`, spelled
`cadgen <release>` as every document has spelled it) and
Python version (`platform.python`) are recorded in the closure but not keyed: a change to either
alone does not rebuild. The engine's code digest is information only too; an engine edit that
leaves the written document alone keeps every xbf current. `FORMAT` is bumped deliberately when
the stored representation changes. A new format or build key can invalidate reuse for a new
build; keeping a saved document readable is a separate obligation (**Document compatibility**
below). Earlier formats also used this marker for changes to what the build key covers. The bumps so far:
`xbf/2`, the key left the release, the engine digest and numpy, and the closure its commit;
`xbf/3`, the mechanism subtree took AP242's form (**Kinematics**); `xbf/4`, a function
motion's samples are made for linear interpolation (**Configuration sequences**); `xbf/5`, files read by motion
functions join the closure (**Configuration sequences**); `xbf/6`, the closure counted the build's
animations, and a document with any was not taken; `xbf/7`, the compiled animations are a build
record on the main label, the closure counts none, and an animated document is taken like any
(**Animations**); `xbf/8`, the closure names its toolchain (`closure/2`: system and architecture
join the key; release and Python are recorded); `xbf/9`, materials use native bd_materials
physics and `PbrProperties`, and both material libraries join the key; `xbf/10`, a part's key is
libcad's canonical key, which no read moves (**Mesh**), libcad saves the file of the build's
description and parts, and the build's file ends in the seal of its bytes. The closure's schema moves
apart from the format where what the record holds changes and the documents read alike: `closure/3`
added the byte SHA-256s and the dependencies, and took the names out; `closure/4`, the inputs hold
the code a body loads when it runs, the files the script's load read and the folders a body or the load
listed, and a file counts by its bytes whatever its size and times say. The schema is keyed, so every
model builds once, cleanly, and writes the new record (`rebuilt: what a model's key covers changed
(closure/3 to closure/4)`).

**Document compatibility.** The engine reads `xbf/10` (`previous.FORMAT`), which every release since 0.12
writes, and the format before, `xbf/9` (`previous.EARLIER`), which releases from 0.8.1 to 0.11 wrote: the same
document with its parts' keys by the rule of one read (**Mesh**). libcad reads an `xbf/9` as it is, by that rule (a
still, an inspection, a STEP, an STL, a 3MF or a GLB at the default mesh). Where the kernel reads one (another
`.xbf`, a DXF, a robot description, a mesh at another tolerance or angle, a model's `xbf.read`), it reads the file's
upgrade (`document.upgraded`): the document the file describes, read back label by label and saved by libcad of that
description and its parts as a build's document is, so each part is keyed by the canonical rule, and every name,
colour, material, element name, declaration, placement, the mechanism and each record are the file's. Its build
closure is the one it was built with, which names `xbf/9`, so running its model's script builds it once and writes
it in `xbf/10`; its writer record is this release's, and a record on its main label (`document.MIGRATION_GUID`)
names the format and the writer it was upgraded from. The kernel's first read of the file writes that upgrade over
it, in place (`document.opened`): staged beside it with its mode and moved over it (`atomic_replace.staging`,
`replace_atomic`) only while the file is the person's own, writable and still the bytes read (its state, size and
SHA-256), said in one line on stderr (`cad: converted old.xbf from xbf/9 to xbf/10 in place`), so every later read
opens a plain `xbf/10` and converts nothing; a model whose `xbf.read` converted it builds once more on its next run
(`plate.xbf changed`), as for any input whose bytes changed. A file that cannot be written -- read-only, another user's, in a folder
or on a volume that takes no new file, or changed while it was read -- is left as it is, and each read upgrades it
again in memory, to the same document; so is a document read from bytes, which no file holds. One rule holds for
every file cad rewrites: it keeps its mode. A rewrite nobody asked for, this upgrade, leaves a read-only file alone;
a build, asked to write its model's `.xbf`, replaces a read-only one and keeps it read-only, as every write through
`atomic_replace.put` keeps the mode of the file it replaces (an export's too, [exports.md](exports.md)). Saving the upgrade
elsewhere is exporting it (`cad export old.xbf new.xbf`; over its own file is refused). No earlier release reads the
file rewritten, and none needs to. A document cad wrote in any other format, an earlier
one or a later one, is refused in one line, by a document's reader (libcad) and the kernel alike
(`document.upgraded`, `DocumentCompatibilityError`, exit 2): it names the file, the format found and the release
that wrote it, the format read, and what to do -- for an earlier format, run the model's script again, which writes
it in the current format (an `xbf/8` is also converted without its script by release 0.11, the last that read it:
`cad xbf export OLD.xbf NEW.xbf`); for a later one, update cad (`cad update`). Nothing else is converted, and
such a file is never touched. A document another program wrote (no writer record) is read as it is.

Saved-document access is separate from build reuse. Explicit source execution compares the
current format, material libraries and other build inputs with the original build key and
builds normally when they differ. No build closure is restamped to manufacture a cache hit.
This data conversion restores no retired Python authoring API or class.

Before a body runs or is replayed, the build makes the closure again -- the script loaded,
its modules digested, each input hashed again -- and compares its key with the one the model's
document holds: this worker's own, the document it last built or took (`"from": "memory"`), else
the model's `.xbf` (`"from": "xbf"`, **The store**), every model alike, whoever wrote the file last. Its own
stands while the `.xbf` is the file it wrote or took: one another builder wrote since -- a run with no worker
(`CAD_WORKER=0`), a check of another environment -- or that was edited is asked as after a restart, so a document
of the same key is taken as it stands, never written over with this worker's (`build._replaced`). A build's
`.xbf` ends in its seal (`previous.sealed`): a line after the document, which no reader reads, naming the SHA-256
of the bytes before it; a file is checked against it before any reader opens it (`previous.unsealed`), since one
byte changed on disk -- a bad sync, a disk, a merge tool -- reads as other geometry with nothing amiss, or ends the
process in the kernel's reader, under a head that still holds the model's key. The same
key, in an `.xbf` this engine's format wrote, the bytes its seal names, that reads whole, and the body is not run: the report says `cache: {"used": true, "from": "xbf"}`,
`memo.bodies_loaded` the bodies the document is, `bodies` the root `loaded`, `timings` the key (`key`) and the read
(`read`). A later build in the same worker takes it from memory without reading it: one taken, or one this worker
built, so an unchanged warm build costs what a restart's second build does, the key alone (the w16: 59 s
replaying, against under a second), and the declared files' translation and compare. Its bodies' memo entries
count as used by that build, as a replay's do, so an edit after any number of them still replays what it leaves
alone. A model taken writes its other declared files after, exactly as `cad export`
would (**Exports**), so one deleted or edited is written again from the document, and every file `written: false`
where each holds its bytes already. Anything else builds as before, and `cache.reason` says why: it has no `.xbf`,
written by another engine or program, no seal, one that does not read, no key in
it, or what changed, by name and its file by its absolute path (`cache.changed`, each change; the CLI prints
`rebuilt: /work/src/lib/arm_parts.py changed`): the file damaged since its build (`its .xbf is damaged: its bytes are not those its build wrote`), a module changed, is new or is no longer imported, a module's top-level statements changed
(`/work/seed.py: its top-level statements changed`), an input changed or is missing, the format, a library, the
system, the architecture or the source moved.
`CAD_ENGINE_MEMO=0` and `CAD_ENGINE_BODIES=0` turn it off with the rest of retention.

The document is taken whole or not at all, never one body's part of it. OCCT's BinXCAF
reader does not give back the doubles it was given: it makes each direction and placement
anew, and a direction made again is normalized again, a rotation orthogonalized again,
one unit in the last place apart. Measured on the corpus: an `l_bracket` read and saved
is four doubles apart, and `motorbike` read and saved twice is 3,839 bytes apart from
once (no fixed point). A document holding a body's result read back would drift from the
cold build's bytes, build after build. So what is written is always made from what this
process's bodies made, and a document read is never written or patched (but an `xbf/9` converted once,
**Document compatibility**): the first edit
after a restart runs the model, and writes the cold build's bytes. A taken document answers
`made_by` from the record its file holds, as the build that wrote it did.
