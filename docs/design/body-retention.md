# Body retention

A page of [the design documentation](README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

A body -- a model's, or a `@memo` call's (**Memo functions**), whose key also holds its
arguments -- is one coarse entry above its calls, kept in the worker's memory
(`kernel/memo.py`, `body`). Its key is what it is made of:

- the symbols its function reaches (`sources.py`, `Symbols`): the global names
  its code and the code nested in it load, read through module attributes, its
  defaults and closure cells, and from there, transitively, every first-party
  function, class, child model and value. A function counts by its code: its
  instructions with their constants and names, its variables, arguments and
  flags, but not its file, its lines or its docstring. A class counts by its
  bases and its attributes. A value counts by a canonical form: numbers,
  strings, containers, enums, build123d vectors, locations and colours, numpy
  arrays, first-party dataclass and class instances. Each global binding the
  code reads counts as what it is bound to, by the module that holds it, so
  rebinding a name is an edit. The walk stops at what is not first-party (the
  standard library, build123d, nanocct, numpy): the engine's own code covers those.
  A library's function that wraps another (`functools.wraps`: the one
  `contextlib.contextmanager` or a decorator of a library's returns) counts by
  what it wraps, and a dispatcher made of a function of the model's own
  (`functools.singledispatch`, a method's `functools.singledispatchmethod`) by
  every function it holds for a type, wherever each was registered
  (`Symbols._wrapper`, `_dispatched`).
  Library code is what lies in the interpreter's library folders
  (`trace._library_roots`), never its whole prefix: a project inside its own
  virtual environment's folder is first-party, and a model script that does lie
  in a library folder is said on the build's log, since its edits rebuild nothing;
- the run's arguments, where it reads them: a function that reads `sys.argv`, or names a standard parser of
  it (`argparse`, `optparse`, `getopt`), counts by `sys.argv` as it is when the key is made, which in a worker
  is the run's (**Running a model**, `sources.py`, `Symbols._arguments`), the program by the file it names
  (its real path, `_arguments_digest`): `m.py`, its absolute path and `../m.py` from a folder below are one
  program, another file is another, and a program that names no file counts by its text; a top-level name
  bound from an argument counts by its value like any other; and a module that falls back to its bytes counts
  by the arguments too, counted so, since its bytes say nothing of what its load made of them;
- what the load of each first-party module does beyond the module's own names (`sources.py`, `effects`,
  `Symbols._load`): its top-level statements that act on something else, read as a function is, by their
  instructions and what they reach, in every body the load serves, with the `if`, `for`, `while`, `with`, `try`
  or `match` around one. A statement acts where it stores on what the module did not make (`bd.LEAK = 7`,
  `os.environ["UNITS"] = "mm"`, a `del` of one), or makes a call that acts: one made for what it does -- an
  expression statement's, or one whose value is thrown away (`_ = random.seed(1)`) -- through a library
  (`random.seed(2)`, `sys.path.insert(...)`); and one made for its value too -- a binding's (`READY = setup()`),
  a comprehension's, a test's, a `with`'s, a default's, a decorator's, a class body's -- whose callee's body
  acts by these same rules. The callee is what the module's namespace binds the call's names to once its load
  ran, through an import, a module's attribute, a method, a class's `__new__`, `__init__` and `__post_init__`
  (a dataclass's default factories), a decorator's wrapper (`__wrapped__`), each function a dispatcher made of
  one holds (`functools.singledispatch`), a `functools.partial`, a closure's cells; its body is read as a top
  level is, its locals its own names, and its first parameter's object its own
  where it is a method called on that object, its caller's where it is not (`sources._acts`); a method
  `super()` reaches in one is the first that the classes after the method's own, in that object's method
  resolution order, define, called on the same object (`super().__init__(...)`, `sources._above`); and a method
  called on a local bound only to what a class made (`generator = Generator()`, then `generator.reseed()`) is
  that class's, called on that object (`sources._made_by`), while a method of one bound to what a function
  returned (`generator = make()`) is followed nowhere, the code's own object's: the author's, as below. Left out is what
  a body counts by value where it reads it, and what changes nothing a build reads: a binding whose calls only
  make its value -- a library's (`HERE = Path(__file__).parent`, `PROFILE = bd.Box(...)`) or a function's whose
  body only computes, stores in what it made and checks (`ROWS = table(3)`, `check_spec()`); one of build123d's
  objects or operations made for what it does (`bd.Box(...)`, `bd.extrude(...)`, `bd.flange(...)`, as a helper
  in builder mode makes them: `BASE = make(2)`), which adds what it makes to the builder active where it is made,
  one a `with` of the load made, whose value a body counts where it reads it -- but `bd.Text`, which registers
  fonts for the process, and the rest of build123d (an exporter, a method called on a shape, a class's
  registry), which act as a library's call does (`sources._builds`); a library's method called on the object a
  method is called on, by `self` or through `super()` (`super().__init__(...)` in a `bd.BasePartObject` of the
  model's own), taken as made for its value, as a library's class called for one is; an item stored in,
  deleted from, or a method called on a list, dict or set the module made, and a method called on what a call
  at its top level made and it binds one name to alone (`parser.add_argument(...)`); a builtin that computes or
  checks, `math`, and a `print` to the terminal; a `def` and a `class` whose decorators, defaults, bases and
  body call nothing that acts; an import, a docstring, a `raise`; and the block under `if __name__ ==
  "__main__":`, the program's, which no build's load runs (**Running a model**). A call into nanocct made for what
  it does acts, as one of another library does. A change a function makes to what it was handed acts, a
  method called on its parameter (`shape.move(loc)`) or a store on it (`shape.label = "x"`), even where the
  statement that calls it made what it hands it (`places(bd.Box(...), loc)`). A call no name reaches -- a
  method of what a call returned, a function handed to a library (`map(setup, ITEMS)`) or as an argument -- is
  taken to act where it is made for what it does and to make its value alone where it is made for one, and so
  is a library's call made for its value (`X = random.random()`, which moves the generator too, counts by `X`
  where a body reads it): the author's, as below, and **Known and accepted**. A statement that acts on a value
  with no canonical form holds every body to the module's bytes, as a body that reads one is held, and so does a
  module whose statements nest past what a parse or a compile reaches here, read whole, never one by one
  (`sources.BYTES`): the same answer for the same bytes, however deep a statement nests. So a seed
  changed builds every model of the script, and a comment, a check or a constant only what reads it (`rebuilt:
  model.py: its top-level statements changed`). They are read of the bytes the load compiled
  (`build._source_code`), never of the file as it is later. A worker whose earlier load of the script ran
  statements of this kind that this load does not run as they were -- edited, a function they call edited, a
  value they read changed, removed, or of a module no longer imported: what they reach, as a body's key holds
  it (`sources.Symbols.ran`) -- builds and takes nothing (`sources.unsettled`, `build.Unsettled`): what they
  did may remain in it, where a fresh process would not find it. It retires, the run builds in its own
  process, and the next run starts a fresh worker, which takes what that build wrote. A statement run again as
  it was is taken to do again what it did, so one that adds to a library's state each time it runs (an item
  appended to a library's list) adds again at each load in a worker, where a fresh process adds once: the
  author's, as below;
- every file it reads through the engine, by its bytes: `step.read`, `xbf.read`, `stl.read`,
  and build123d's importers (`import_step`, `import_brep`, `import_stl`), which the memo keys
  as it keys the engine's readers;
- every file it reads itself, observed, by its bytes: an audit hook on `open`
  (`kernel/memo.py`, `_audited`) hears each file the body opens for reading
  (`open`, `json.load`, `Path.read_text`, `np.loadtxt`), Python's own files
  aside (a `.pyc`, one of the standard library or an installed
  package; a first-party `.py` is code it loads, below). Each is noted by the SHA-256 of its bytes as the body opens it, or
  as missing, and held to that when the body returns (a file whose bytes moved
  while the body ran keeps it from being retained). On the next build the file
  is hashed again: the same bytes keep the body; other bytes, or a file gone or
  come, run it. Its size and times decide nothing from one build to the next, here and in the closure
  alike (**Build closure**): two saves of one length inside one tick of a
  coarse filesystem clock, or a copy that keeps its times, are another file all
  the same. So is a file read through the engine (a text's font among them), and a kept load's files
  (`build._stands`). Within a build a file is hashed once (`kernel/memo.py`, `_digest`): each later ask of it --
  a body's at its open and at its return, a replay's check, its callers', an importer's key -- answers that
  digest while the file is still what it was (its device, inode, size and times); one changed within two seconds
  of its hash (the coarsest grain a file system keeps its times to), or that anything in the process opened to
  write while the build runs, is hashed at every ask. A body's checks hold each file once, its callees' among
  them. A file opened only for writing is an output, not an input. A pipe, a socket or a
  device has no bytes to hold: the body runs on every build, and the report's
  `retention.fallbacks` names the file. `retention.reads` lists, per body, the
  files it read;
- every folder it lists itself, observed, by its names: the same hook hears `os.listdir` and `os.scandir`, which
  `glob`, `Path.glob`, `Path.iterdir`, `os.walk` and `pkgutil.iter_modules` list through (`kernel/memo.py`,
  `_listing_heard`). Each folder is noted by what a listing of it shows -- its names, sorted, each with what it
  names: a folder, a file or anything else, through a link or not, since `os.walk`, a glob's `**` and
  `is_file` tell them apart -- as missing, or as refused (a file listed), and held to that when the body returns
  (a folder whose names moved while the body ran keeps it from being retained): a file added, removed or renamed
  there, or a name that comes to name a folder, runs the body. The whole folder, whatever the pattern that listed
  it, since the engine cannot tell what the body made of its names: a body that lists the folder its build writes
  its files into (the script's own) builds once more after the build that first adds them. A library's own
  folder (one in the library folders) is none, and neither is the import system's listing as it finds a module
  or what is installed (`_listed_by_model`). A folder the script's load lists is held as one of the load's files
  is (below);
- the working folder it began in, where it named a file by a relative path -- opened, read through
  the engine or past it, or a text's font -- or read the working folder to make a name absolute
  (`Path("cfg.json").resolve()`, `Path.cwd() / "cfg.json"`, `os.path.abspath("cfg.json")`: `os.getcwd` is heard
  as its code or a library's asks it, the engine's own asking aside, a library module's as it loads
  (`multiprocessing.process` keeps the folder it began in: the process keeps the module, so only the first build to
  import it would read it), and an `os.path` function's on its way to an anchored path, as Windows' `realpath` (and
  `Path.resolve`) before Python 3.13 asks it first, whatever the path;
  `kernel/memo.py`, `_relative_named`, `_cwd_read`): from another folder the same name is another file, so a run in another working folder runs
  it, and its closure holds the folder (**Build closure**). On Windows a path with a root and no drive (`\x`)
  is relative too, a file on the working folder's drive. The same holds a body to the folder the script's
  load resolved its relative paths in, or read, where the body is held to the files the load read (below);
- the engine's own code.

A body that starts a program, or connects to another process, takes in what no file it reads holds -- what
the program read, what it answered, a file it wrote --, so it has no key: the same hook hears `subprocess`
(`os.popen` with it), `os.system`, `os.posix_spawn`, `os.spawn*`, a fork, `multiprocessing`'s spawn and fork
server (`_posixsubprocess.fork_exec`, which Python says from 3.14 and the engine's own wrapper of it before),
Windows' `CreateProcess` and `os.startfile`, and `socket.connect` (a server, or the fork server a pool asks for
each process once it runs; not the connect `socket.socketpair` makes a pair by within the process where the system
has no socket pair, Windows, as `asyncio`'s event loop does: `_paired`) -- from its code or a library's it called, the engine's own aside, such as the
process its STEP reader parses a file in (`kernel/memo.py`, `_start_heard`). It is neither retained nor keyed: it
runs on every build, after a restart too (its closure holds no key), and so does every body that calls it, and
`retention.fallbacks` says which: `starts python: what another process gives it is in no file its key holds,
so it runs on every build`. A program the script's load starts leaves a body that holds what the load made with
no key (below).

A thread the model's code starts -- `threading`, a `ThreadPoolExecutor`, `asyncio.to_thread`, and any thread such a
thread starts -- is heard as well (`kernel/memo.py`, `_thread_heard`, by the start Python says from 3.12 and the
engine's own wrapper of it before): each file it opens to read, folder it lists,
file it reads through a reader (the engine's, build123d's importers and those on the list below run plain on it) and
program it starts or process it connects to. The engine cannot tell which body's result what a thread took in went
to, so no key holds it: the body running as the thread took it in has no key, runs on every build, and so does every
body that calls it, `retention.fallbacks` saying which: `reads cfg.json on another thread: no key holds what another
thread takes in, so it runs on every build`; as the script loads, a body that holds what the load made has none
(below). A thread works for the build it was started in while that builds; one that outlives it -- a pool a library's
module makes once, which a worker keeps with the module from one build to the next -- works for each build after it,
whichever hands it work, and so does one the model's code started while nothing built (a program's own, between its
builds; `_working_for`). The model's own code on any other thread is heard the same, for whatever builds: a body's
function handed to a library's pool no model code started (`_borrowed`). Code a thread runs is that body's code, and
the working folder a thread reads holds that body, as its own would. A pool that only computes takes in nothing and
keeps the key, and the engine's own threads are none of the model's. A thread started past `threading`
(`_thread.start_new_thread` called itself) is known by no name to hear it by: the body that starts it has no key.

A model's inputs are its code, what it reads through the engine, and every file
its body reads, observed, by their bytes. A file read past the engine's readers is read
in C or C++, where the hook on `open` hears nothing, into a shape no key names: build123d's
`Mesher.read` and the OCCT readers a model may drive itself
(`STEPControl_Reader.ReadFile`, `STEPCAFControl_Reader.ReadFile` and `.Perform`, IGES's
readers, `RWStl.ReadFile_s`, `StlAPI`, `BRepTools.Read_s` and `BinTools.Read_s` given a
path, `RWMesh_CafReader.Perform`: glTF's and OBJ's; `kernel/memo.py`, `_READER_TARGETS`).
A body that calls one is never retained, so any edit runs it whole, and `retention.fallbacks`
names the call: `reads ../part.brep through OCCT's BRepTools.Read_s: its body is never retained
(any edit runs it whole); use step.read/xbf.read/stl.read`. (build123d's `import_step`,
`import_brep` and `import_stl` are not on that list: the memo wraps them as operations keyed by
the file's bytes, as the engine's readers are, so a body that calls one is kept.) The file it named is one of its
inputs all the same, held to its bytes (a read of what is no regular file leaves its closure with no
key): a build with nothing changed takes its document, after a restart too, and one after the file
changed builds it. What the engine
cannot see is the author's: the clock, environment variables, randomness, a file only
tested for (`Path.exists`, `os.stat`, a glob of a name with no wildcard: an open or a listing is heard, a
lookup is not), a file a C library opens for
a reader not on that list, code a library reaches in a module already in memory by a name it was
handed (no reference in the model's code says so, and nothing loads), a compiled extension module of
the project's own, what a thread the model started takes in once the script has loaded while no body of its
build runs, or while nothing builds, a library's own code run on a thread no model code started (a library's pool
whose thread started before the process's first build, or in a call of the engine's, handed a library's function:
the engine cannot tell it from a thread that reads for itself), and what a module's load does through a call no name
reaches or a library's call made for its value (above). The engine hears Python's `open`, `os.listdir`, `os.scandir` and `os.getcwd`, the programs Python starts,
the sockets it connects and the threads it starts, its own readers and the calls on that list, and none of the rest:
no interposer on the C library's `open` hears every open by any code (an OCCT reader of any name, a C extension's
own reader, FreeType loading a font outside a text), every folder a C library lists or program or thread it starts,
or every environment variable a model's code used.

A module falls back to its bytes, and those of every first-party module it
imports, wherever the walk cannot follow a reference by its value: a `getattr`,
`setattr`, `hasattr` or `delattr` with a computed name, `globals()`, `locals()`,
`vars()`, `eval`, `exec`, `compile`, `__import__`, or `importlib`, `pkgutil`, `runpy`,
`zipimport`, `pkg_resources`, `pickle`, `marshal` or `shelve` (under that name, or a function of one
under another) in a function
the body reaches (that function's module falls back); a `from x import *`; a
first-party module the code holds as a value (stored in a local it uses other
than to read attributes, passed, or put in a container); a module a function
imports when it runs that the script's load does not import (whether it is in
memory would depend on which bodies ran); a value with no canonical form (a
shape made at import, an open file). Where no module holds what cannot be
keyed, the body always runs. The report's `retention` gives the time keys took
and, per body, each fallback with its reason.

Code a body loads when it runs, by a name no source spells, is one of its inputs: a module
imported by a computed name (`importlib.import_module`, `__import__`, a registry or a helper
module that does the importing), a file run by `runpy`, a loader driven by hand
(`spec_from_file_location`), a file's text given to `exec` or `eval`, a module in a folder the
body put on `sys.path`. The walk reads source and cannot name them, so the run is heard
(`kernel/memo.py`, `_audited`, `loaded_code`; `model.py`, `BuildContext.loads`): every first-party
file whose code is compiled or executed while the body runs, and every first-party `.py` its own
code opens. A body whose reach holds one of the references above that name code only when they run
(all but `from x import *`, a module imported in a function and a value with no canonical form), in
code the walk read or anywhere in a file its key takes by its bytes, and a body that loaded code no
`import` statement of its reach names, can reach whatever is in memory: it is held to the bytes of
**every first-party module in memory when it returns** (those the script's load imported, those an
earlier body loaded, those it loaded itself), each by the bytes its code was compiled from, and
to each file it loaded. They are held as a file it read is (`retention.reads` lists them, the
closure records each as a `read` input), so an edit to any of them runs the body, in the worker that
built it and in a fresh one, and a comment in one runs it too: bytes are all that is known of code
reached by name. A first-party module is always compiled from its source here, whatever loads it
(`build.py`, `_every_loader_from_source`), so the bytes held are the bytes that ran; code that ran
from bytes nobody read (a code object the model compiled from text of its own under a file's name,
or unmarshalled) leaves the body with no key: it runs on every build, and `retention.fallbacks`
says `runs code of <file>, compiled from bytes that were not read as it ran`. A body whose imports
are all statements, of modules the walk follows, is none of this: it is keyed by what it reaches.

A value a module makes as the script loads with no canonical form (a shape read from a STEP at
import, a table object filled from a JSON) is keyed by the bytes of the module that holds it,
which say nothing of the file it was made of. So a body whose reach holds a module the load
imported that counts by its bytes is held as well to every file the load read: those the script's
own code opened, and those it read through the engine or build123d's importers (`build.py`,
`_opened`); and to every folder the load's code listed, by its names, as a body's own listing is (a
shape made of each file a glob found holds the folder the glob listed: a file added there makes another).
Where the load started a program or connected to another process, or a thread it started took something in, such
a body has no key, as one that did itself has not (above): a shape made of what a program said is made of no file.
A value with a canonical form (a parsed JSON, a number read from a file, a list of the paths a glob found,
a number a program said) is keyed by what it is. A load that started a program runs again for every build, a
program's later calls of its models among them (`build._Load` keeps none for them), so that number is what the
program says then.

When the key is what it was in the body's last run in this worker, the body is
not called. That run is replayed instead: each entry it hit or made is bound to
this run as a hit binds it, and each feature it recorded is recorded again, in
order. The result is the same live objects, as the body returned them. The trace
is the one a run leaves, so names, the xbf and the caller's own calls come out as
if the body had run. A body that ran a call plain, or whose entries are gone, runs.

Beside a model body's run the worker keeps its **harvest** (`kernel/memo.py`, `harvest_of`):
what the build made of the result's joints, mechanism states, configuration sequences (a
function's samples) and animations (`document.Harvest`), with the tree it was made of (each
prototype's TShape, label, colour and placement) and the files the sequences' functions read.
The harvest is a function of the result as the body returned it and of the code that made it,
which the body's key covers: a function of time is code the body reaches, wherever it is
defined. So a build that replays the very run the harvest was made from, to the same tree, and
whose functions' files hold their bytes, hands it back instead of sampling again; the report
says `"harvest": "reused"` (`"run"` where it was made), and `cache.reason` ends `the harvest
reused`. A body that ran makes a record with none, a verifying build harvests afresh, and
functions that read what cannot be held to its bytes are sampled on every build. It is memory
only, gone with the body's record, and what it writes -- the xbf's mechanism, animations record
and closure, the GLB, the served structure -- is a fresh harvest's, byte for byte. On tom, a
no-op's `collect` went from 1.50 s to 0.03 s, and the run from 2.47 s to 1.01 s.

Retained bodies follow the memo's retention: what the last four builds used. An
edit to a constant or a function re-runs the bodies that reach it, and the
bodies that hold their results. A comment, a blank line or a docstring re-runs
nothing. An edit to the root re-runs the root alone. A changed input file
re-runs the body that reads it and the bodies that hold its result. The
report's `memo` counts `bodies_run` and `bodies_skipped`, and `bodies` says of each
body of the model how it went: `run` or `replayed`.
`CAD_ENGINE_BODIES=0` turns retention off and nothing else. Otherwise a body
must be a function of its inputs: a body that reads the clock or the environment
is not seen to change, and nor is state one body leaves in a module for another
(a registry it fills). A
replayed body's features are the run's that recorded them; what made one
(`made_by`, answered from the file) records no line and reads it from the
source as it is now, so after a line-only edit it names the line moved to.

Keys are worked out once a build, for every body the build asks about, against
the namespaces as they are when the first body asks. A code object is read once
per value of it (a module loaded again makes equal code objects), and a file's
dynamic spots once per digest, in the worker's memory.

Measured on a 60,000-call model whose 14 bodies all ran, the logging added
nothing measurable to the build (body 12.4–12.6 s, against 12.7 s with retention
off). The logs do keep about a million more objects alive (2.6 million against
1.6 million). The worker's cyclic collection after each build has to walk them.
Measured with retention on, that collection takes 2.0–2.2 s on a 987-part model,
about 1.3 s of which it also takes with retention off, and 0.7–0.8 s on a
619-part model. It runs after the answer, so only a build sent while it is still
running waits for it.

The read hook costs nothing measurable: on a small model, built in-process, a
no-op took a median 50–51 ms and an edit 0.89–0.95 s with the hook, against
51 ms and 0.89 s with no hook installed.
