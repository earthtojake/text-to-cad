# Running a model

A page of [the design documentation](README.md). A name in bold in parentheses, such as (**Kinematics**), is another page or a named paragraph of one: the index says which.

A model runs where the CAD kernel is. The commands' side (`cad`'s private packages `_viewer`, `_cli` and their kin: the viewer service, the `cad`
command, and the numpy they read meshes with) depends on the library (`cad`) without its kernel, and the CAD kernel (nanocct,
build123d and the rest) is the library's `build123d` extra. The library's layer over it (the model
API, `kernel/`'s memo and naming) is the build123d integration, named for its
technology as its extra is; each of cad's integrations is an extra, listed with the modules, the
distributions and the decorators that are it in one table (`cad._internal.integrations`). So the
cad the install command installs (a uv tool) runs no
model itself: it makes environments with uv, and every process that loads the kernel starts from one.

**The base** is the environment of the build123d integration alone: `cad[build123d]` at cad's
own release -- or the source tree, or the wheel, the installation was made from -- on cad's own
Python, made by uv at `base/<key>` in the cache folder (`base.folder`), its files hard links into uv's cache; uv is
asked `--offline` first and goes to the network only for what its cache lacks, saying so first
(`cad._envs.base`). One per installation, keyed by it (the version it runs as, its release
and source), the Python line it is made on and the architecture, so an update has a base of its
own, and so has a cad on another Python line. Its marker, `cad-env.json`, written last, makes it complete, so a later use reads the marker and
resolves nothing; a lock beside it makes one process make it while another waits. A cutoff of the person's
uv settings (`exclude-newer`, a cooldown on new uploads, in their uv.toml) keeps out no release of cad's own: the
server line reads no uv.toml (`uvx --no-config`), and where uv says the cutoff left out the release cad
runs, it is asked again with the cutoff lifted for cad alone (`--exclude-newer-package cad=false`, `base.LIFT`),
every other package still under it; one it holds back of what cad needs is said with uv's hint. An installation
whose own environment carries the kernel (installed with the extra, `pip install
'cad[build123d]==<release>'`) is its own base, and none is made. **Nothing is made ahead of need**
but by `cad mcp`, which makes it as it begins, on a thread of its own ([mcp.md](mcp.md)): not at install time, not
by `cad doctor`, not after an update, and not at the viewer service's start (below).

**`cad run` is `uv run`, with cad pinned** (`cad._cli.run`). It takes `uv run`'s options and
behaves as it does: a script's PEP 723 header (a `# /// script` block's `dependencies` and
`requires-python`), `--with REQ` (repeated, or a comma-separated list), `--with-editable`,
`--with-requirements`, `-m MODULE`, `-c CODE`, `python ARGS` as `uv run python ARGS` takes it, a
command of the environment's, `--python`, the indexes and find-links, `--project`, `--no-project`,
`--directory`, `--env-file`. An option it does not read itself is handed, as given, to the person's
uv (`uv pip install`, where cad makes the environment), which judges it, so `cad
run` never drifts from uv; those only the making reads (`--upgrade`, `--refresh`, `--offline`, the
verbosity) key nothing. What it adds is two things:

- **The pin.** The environment holds `cad[<integrations>]==<device release>` (or the installation's
  source tree or wheel), never PyPI's unrelated `cad` 1.x. Its integrations are chosen in one place
  (`extras.integrations`): a header that names `cad[...]` decides them outright (`"cad"` alone, the
  core); else a static scan of the program, with `ast`, and of the local modules it imports -- in its
  folder, its package, its project, following absolute and relative imports and the imports inside
  function bodies -- each module's top level looked up in the table (`build123d` and `nanocct`: the
  build123d integration; `kicode`: the kicad integration), each of cad's names it imports or uses by the
  name it spells (`step.read`, `from cad.step import read`, 0.10's `read_step`: an alias read as the name
  it is now), which needs what the registry says (a type's reader its `reader_integration`, a STEP's
  build123d; an operation the calling process runs its integration, a mesh's `dfm` trimesh, a STEP's, an xbf's,
  a model's and a DXF's build123d; one the engine
  runs, an `export`, none; a type's edit its integration, `kicad_pcb.edit` kicad; a type alone, `from cad
  import step`, none) (`cad._envs.scan`); with what a
  project's requirement of cad names, and a requirement that is an integration's own distribution
  (`--with build123d`); and for a bare command, the integration that declares it (`kicad-cli`: the
  kicad integration's, the registry's `commands`). `--with cad[...]` adds to either. None found: the
  core alone. A header or
  project that pins cad to another release is refused before anything is made, in one line naming
  the device's release (`extras.pinned`: `plate.py's header pins cad to ==0.9.0, and this device runs
  cad 0.10.0: drop the pin, ...`); a pin of the device's own release is as none, and an unpinned
  `cad` gets the device's pin.
- **The environment.** `cad run` makes it itself, each line said as it comes, offline first from uv's
  cache, with the base's link mode, find-links and index settings (`extras.Making`); a sandbox that refuses it
  the write refuses the run, in uv's words. A script its scan cannot read, as it does not parse, is said first, as
  Python says it, and exits 1 with nothing made -- no environment of none of its imports, no worker -- where
  `cad`'s own Python is on the environment's line (`cad._cli.run._unparsed`; on another, the program's run says it). Then `cad run`, which may run in an agent's sandbox, runs the
  program with that environment's Python, in the caller's folder and environment, its folder (Python's: off
  Windows, a link's is that of the file it names) last on its module search path (`cad._internal.program`),
  and what stops it said as Python says it, its own frames alone. A command is the environment's own file, never
  one on PATH; one an integration declares runs through that integration's `_command` module in the
  environment's Python (`cad.kicad._command`): the environment's own `kicad-cli` (kicode's console
  script), headless in private homes
  (`cad.kicad._program.private_run`, a typed command's, KiCad's library variables naming KiCad's own
  libraries: the first 3D library a board's export reads, the others an installation of KiCad's; none of
  the person's), its arguments, stdio and exit code kicad-cli's, and never the one
  `CAD_KICAD_CLI` names. The environment of the build123d integration
  alone, with nothing else, is the base.

**`cad build FILE.py::MODEL` builds one model** (`cad._cli.build`) in the environment `cad run` makes for the
script, made by the same code (`run.environment`), from the options of `uv run`'s that say what it holds
(`--with`, `--with-editable`, `--with-requirements`, `--python`, `--project`, `--no-project`, `--extra`,
`--all-extras`, `--locked`, `--frozen`, `--env-file`; uv's settings and configuration as for a run). Its
Python then imports the script as a module, never as `__main__` (`build.import_script`: named as a build's
load names it, no kernel loaded), so a block under `if __name__ == "__main__":` does not run, and calls the
model named as the program's own call is (`cad._internal.program --build`, `Model._called`): built in the
script's worker, which stays as after a run, its report said as a run says it, or under `--json` as one
object, the report with its `wall` and `fresh`, a failed one's `reason` `failed`. `::MODEL` is the function's
name, and may be left out where the script declares one model; where it declares several, each one's
address (`FILE.py::name`, relative to the working folder) is printed a line each and nothing is built (exit
2, `usage`; `--json`: their list, `models`), and a name that is none of them is refused in one line naming
them (`invalid_argument`). One model a call. The program is a child of the command, never in its place, so
the command's exit status is the build's (0, 1 for a failed build, 2 for the command line, 130 interrupted)
and a caller that ends the command's process group ends the build with it. `cad run` stays, unlisted, for a
program and a command: a script run so builds what its program calls.

**What an environment holds** (`extras.Spec`): the pin, and beside it the packages the program names.
A script with a header runs in an environment of its header's `dependencies`, and any project around
it is not read, as `uv run` reads none. Without one, inside a uv project -- a `pyproject.toml` with a
`[project]` table, found from the working folder up as uv finds one, or named by `--project` --
the project's dependencies are installed with it. Where the project has a `uv.lock`, exactly its
locked set: cad exports it with uv (`uv export --format requirements-txt --no-hashes`, the
project's extras and groups as given), its path, git and other sources as uv writes them, and installs
that beside cad's pin, cad's own line taken out -- `--frozen` takes the lock as it is, `--locked`
refuses one out of date with its project in uv's words, and neither makes it current first, as `uv
run` does; a lock that pins cad to another release is refused in one line, as a header is
(`extras.locked_cad`). With no lock, the project itself, editable, when it is packaged (a
`[build-system]`, `--extra` naming its extras), else its dependencies (`-r pyproject.toml`), and
`--locked` or `--frozen` is refused, there being no lock to read. `--with`, `--with-editable` and
`--with-requirements` add on top in either case. Then uv's options; **uv's settings** as the caller's
shell has them, an allowlist of the variables that say how uv resolves (`base.UV_SETTINGS`: its
indexes and find-links, index strategy, keyring provider, TLS, pre-releases, HTTP timeout, build
settings, its configuration file), which the making is run with in place of cad's own (the
settings cad owns -- its cache, its link mode, where it installs Pythons -- stay its); the uv
configuration of the run's folder, read as uv reads it, uv running in the project's folder (else the
run's), so a project's `[tool.uv]` or `uv.toml` -- a private index -- is used (`extras.uv_config`);
and the Python: `--python` as uv reads it (a version, a path, an implementation; uv may fetch a
managed one), by default cad's own. A run that differs from the base's only in how uv reaches
an index (TLS, a timeout, a keyring) still runs in the base (`extras.HOW`). **After uv installs it**, the distributions
it holds are read: one of an integration it was not given (`build123d`, `cadquery-ocp-novtk`,
pulled in by a package that depends on it) adds that integration's extra, and uv resolves again,
saying so (`build123d came in through another package: resolving again with cad[build123d] 0.10.0,
so cad's pins decide it`); its marker names the integrations it was made with (`integrations`).

**One per distinct set, never changed once made.** It lives beside the base (`base/<key>`, `base.folder`): its key digests the installation's base's inputs, the release among them, the spec
(`Spec.keyed`: the integrations, the requirements normalized, each once and sorted -- a local path
made absolute, against the working folder for `--with` and the script's folder for the header, a
name as PEP 503 spells it, its extras sorted, its specifier without spaces -- the editable folders,
the requirements files, uv's options and settings, the uv configuration, the lock and its export's
options, the Python), and what each local thing is now -- a lock, its project's `pyproject.toml` and
a uv configuration by their bytes --
(`extras.fingerprints`: a wheel's or a file's size and modification time; a folder's files' paths,
sizes and modification times, but for `.git`, `__pycache__`, `build`, `dist`, environments and
`*.egg-info`; an editable folder's metadata files alone, its code read as it is). An edit to a local
package is so another environment: the next run makes it, saying `making the environment of the
model's packages again, as <path> changed: ...`, and builds in a fresh worker of its Python: a
model's key holds what its environment is made of (**Build closure**, `environment`), so the model
is built there, never taken from the file the environment before it wrote. Its
marker, written last, names the installation, the requirements (`with`), the spec, the
integrations, its Python's version and the local fingerprints (`local`); a lock makes one maker. A
script run there is built by its worker in that Python, as every script is (**A script's worker** below). A
header's `requires-python` the Python does not meet is refused
in one line (read as PEP 440 reads it, `>=3.11.0rc1` too): before anything is made for cad's
Python, once the environment is made for one `--python` named.

**Its releases.** Environments are tied to their release, cad being pinned in each. Making one
removes the environment of the same release and set that an edit to its local packages superseded, but one a
process runs from (`releases.running`: named on a process's command line, as written or by a link to it), which a
later making removes (`extras._collect`); no other release's. The environments of other sets stay, one per set a
program named. Those made for other releases, the one before included, are removed by the viewer service once as it
starts (`base.tidy`, never one a process runs from) and by `cad cache prune`, and `cad cache clean` removes all of
them (`_cli/cache.py`); nothing else removes another release's. After an update,
a new release's environments are made as its runs ask for them, from uv's cache.

**An integration built for one Python** (`extras.on`). The registry says what only a tool decides of its
environment: the one Python line it is built for (`python`), its platforms and the folders its settings are
read from (`homes`). Blender's bpy has builds for CPython 3.13 alone, so an environment with the blender
integration -- a program that imports `bpy` or `cad.blender`, the scan finding either through local imports,
a header or `--with` too -- is made on that line where cad's own Python is another (`uv venv --python
3.13 --managed-python`: a Python uv fetches into its own folder, never `uv python install`, which writes
`~/.local/bin/python3.13`), and on cad's own where it is that line already. Nothing else differs: cad
is pinned in it with every integration the program uses (`cad[blender,build123d]==<release>`), it is keyed
and removed by its release as any other, the program runs through the library's runner, and its script's
worker builds its models in that Python. The tool's settings folders (`BLENDER_USER_CONFIG` and
the rest) are private ones in the cache folder (`homes/<name>`, the system's temporary folder where the cache
cannot be written) unless the caller named them, for the program and for that worker, so nothing of a
person's own Blender loads into a run. Refused in one line, before anything is made: a `--python` that names
another line (`render.py uses cad's blender integration, which runs on Python 3.13 alone: --python 3.14 is
another; drop --python`), a header's `requires-python` no release of 3.13 meets, and a platform the tool has
no build for (`cad's blender integration has no build for macOS x86-64: it runs on macOS arm64, Linux x86-64,
Windows x86-64 and Windows arm64`), where its extra installs nothing.

**What cannot be done is said in one line** (`base.failure`): requirements uv cannot resolve beside
cad's pins, with its reason -- `build123d<0.1 cannot be resolved beside cad[build123d] 0.10.0:
Because ...` -- and a package its cache lacks where the network cannot be reached, by name -- `the
environment of the model's packages needs the network once, for pandas, which uv's cache does not
hold: ...`. A program that stops importing a module of an integration its environment lacks -- one
the scan could not see, imported by name at run time -- is said as Python says it, then in one line
naming the extra (`cad._internal.program`, `integrations.missing`): `kicode comes with cad's kicad
integration: add `cad[kicad]` to the script's header`; nothing runs again.

**A script's worker** (`cad._engine.workers`, `cad._engine.worker`'s `--serve`). A model called outside a
build -- `python model.py`, `cad run model.py`, `Model.build()` -- is built by its script's worker: one
process per script, per Python and per release, started by the script's own Python the first time and joined
by every run after it, so a second run finds the kernel loaded and the memo warm. Its key
(`workers.key`) digests the script's canonical path, the interpreter as the system resolves it, its
environment (`sys.prefix`), the variables that change how it starts (`places.RESTARTS`) and the library's
release: `python`, `python3` and `python3.14` of one environment share one worker; another environment or
another release meets another, and the one it no longer uses exits by itself. A script's own packages import in
its worker as in its run, and the worker takes each run's context as its own before it builds: its
environment and folder (`worker.adopt`), and, while the build runs, its arguments and its file mode mask
(`build._as_the_run`, from the order's `argv` and `umask`). So a script reads in its worker the `sys.argv` its
program has (`cad run model.py --thick` is `['model.py', '--thick']` there, never the worker's own command
line), a model's files are made under the mask of the shell that ran it, and a build in the calling process
(`CAD_WORKER=0`) and one in the worker make the same model. A `TZ` the run's environment changes is read
again, so `time.localtime` is in the run's zone (`time.tzset`, which Windows lacks: there the zone is the
worker's). What the interpreter fixed as it started stays the worker's, never a run's: its optimization
(`PYTHONOPTIMIZE`, `-O`), hash seed (`PYTHONHASHSEED`), UTF-8 mode and the encodings it took from the locale
then (`PYTHONUTF8`, `PYTHONIOENCODING`, `LC_ALL`, `LANG`), development mode, `-X` options and warning filters
(`PYTHONDEVMODE`, `PYTHONWARNINGS`); a script that depends on one is built with it in its own process
(`CAD_WORKER=0`). Python says a `DeprecationWarning` only from `__main__`, which a model's modules are not in a
build, so a build says one raised at a line of the model's own (build123d's `connect_to`, `SortBy.LENGTH`) itself:
on stderr, once a build at that line, the file named as cad's own earlier spellings name it; one at a library's line
stays unsaid, the script's top level is the program's (its run said it there), and a worker started with warning
filters of its own leaves them to decide (`build._deprecations`). The arguments are part of what a model that reads
them is made of (**Body retention**). A build loads the script's file itself, in the worker or in the calling
process, so a value the program gives one of the file's top-level names after the file's own lines ran (`for w in
(10, 20): WIDTH = w; plate()`) is not in the model: the first call that finds a plain value (a number, a
string, a boolean, `None`) the model reads unlike the build's says so once on stderr, `cad: sweep.py: WIDTH is
20 in this program and 10 in the build of plate: ...` (`model._unlike`, from the report's `bound`). The block
under `if __name__ == "__main__":` is the program's: no build's load runs it, so what it sets beyond the file's own
names (a seed, a library's option) reaches a build in the calling process alone, never the worker's, and is no
part of any model's key; a model that needs it sets it at the file's top level, where every load runs it and
the key holds it (**Body retention**). A worker whose earlier load ran top-level statements of that kind that a
run's load no longer runs as they were -- a seed edited, a value stored on a library taken out, a function they
call edited -- gives way: what they did may remain in it, so it builds nothing, retires, and the run builds in
its own process, saying
`cad: built in this process, with no worker (its worker ran top-level statements of seed.py that this load
does not run as they were, ...)`; the next run starts a fresh worker (`build.Unsettled`).

Its record is a folder of the record folder (`places.engine_dir`, in the temporary folder):
`workers/<key>/` holds its lock (alive while held: `cad._engine.record`), its door (a FIFO pair on POSIX, a
loopback port with a token of its own on Windows: `cad._engine.door`), `record.json` (written once: its process -- its `pid` and when that process
started, `processStarted`, by which alone it is signalled or measured: **A recorded process**,
[workers.md](workers.md) --, its script, Python, release), `state.json` (written as it goes: `state` -- `starting`, `idle`, `building`,
`previewing`, `retiring` --, `lastUsed`, `rssMb`, `kernelLoaded`, a build's last `progress`, the last
`outcome`, `queued`, its `documents`, the parameters each records, `overMemory` and its `watchdog`'s process), the
leases of those that watch it (`watch/<holder>.lease`), `ceiling.json` (why its watchdog ended it, written first:
[workers.md](workers.md), **Caps**) and `stderr.log`. **Reaching it** (`workers.reach`): the dead entries swept,
its door dialled, and where none answers and none lives there (one that lives and does not greet is waited for
while it is at work, and given up where it is idle: [workers.md](workers.md), **No greeting**), a start: an
admission (`record.admit`: at the count cap, the least
recently used idle worker nobody watches is asked to retire), then the process, detached so that it outlives
the script, its door awaited ten seconds at most. Its door opens before it loads the kernel, which loads on a
thread of its own; the first build waits for it.

What it answers, one frame each way (`cad._engine.frames`):

| Request | Answer |
|---|---|
| `{"op": "build", "key", "script", "functions", "cwd", "verify", "profile", "run", "program", "env"}` | `log` and `progress` frames, then `{"done": reports, "worker": {"pid", "fresh"}, "release"}`; another key's build is refused `other_env`, and one asked of a worker that goes `retiring` ([workers.md](workers.md), **Going**) |
| `{"op": "state"}` | `{"done": state.json}` |
| `{"op": "parameters", "document"}` | `{"done": {script, name, rows, generation}}`, or null |
| `{"op": "preview", "document", "values"}` | `{"done": ...}` and the `.xbf`'s bytes; refused `busy` while a build runs or waits (**Parameters**) |
| `{"op": "retire"}` | `{"done": {}}`; it goes once its line is done |

A document's reader (**The readers**, [workers.md](workers.md)) answers the reads of its file (`snapshot`, `inspect`,
`export`, `kernel`: `cad._engine.holding`), `state` and `retire` as a worker does, and takes a version of its `.xbf`
handed to it at its door, each request of one state of the file (`version`, its `ids.stamp`) and answered on the
connection's own thread:

| Request | Answer |
|---|---|
| `{"op": "lacking", "version", "rule": "canonical", "keys"}` | `{"done": {"lacking": [keys], "holds": false}}`, or `{"done": {"holds": true}}` where it holds that version |
| `{"op": "parts", "version", "parts": [[key, size], ...]}` and the parts' bytes | `{"done": {"given": n}}` |
| `{"op": "take", "version", "closure", "description": size, "parts": [[key, size], ...]}`, the description's JSON, then the parts | `{"done": {"taken": true, "parts", "given", "openMs", "takeMs"}}`, or `{"done": {"taken": false, "holds": true, "given"}}` where it holds that version |

A refusal says its `code`: `stale` (the file is in another state), `no_libcad`, `key` (a part's bytes make another
key than the one named), `rule`, `retiring`, `refused` (libcad's line, or a file that is no `.xbf`) or `error` (anything else: its type and
words).

Builds and previews run one at a time, in the order asked; `state`, `parameters` and `retire` are
answered at once, during a build too. A caller that goes is dropped: its build finishes and updates the state. A run interrupted while its worker builds
(Ctrl-C) exits 130 with one line, not a traceback: the build goes on in that worker, its process named, and `cad
stop` ends it (`api._in_worker`, `cad._internal.program`).
What the model prints is said line by line to `stderr.log` (1 MiB, rotated once) and to the run that asked,
which prints it as its own. **It goes** when asked (`retire`), when idle twenty minutes with no lease younger
than 90 s watching it (`worker.IDLE_SECONDS`, `CAD_WORKER_IDLE_SECONDS`), when a start at the cap on workers
asks it to (`record.admit`: the least recently used idle one nobody watches), when the count is over the cap once
a build or preview is answered (`record.trim`: the least recently used idle ones nobody watches, as many as it is
over), once a build is answered where it
holds more than three quarters of its memory ceiling, alone or not, so the next build has a quarter of it to grow in
(`worker.CEILING_SHARE`; the build's report says so, `retired`; idle past a preview, the same), and past the memory
ceiling during one build (`CAD_WORKER_CEILING_MB`, read from outside by its watchdog twice a second apart, inside one
call of the kernel too: the watchdog writes why in `ceiling.json`, then ends it; the run says the worker passed its
memory ceiling, and, stopped while it wrote a file after its `.xbf`, which files it had written). A worker that exits under a build is said
with the last lines it printed (`workers.WorkerLost`); a build is never asked twice. A model's own `sys.exit` is no
worker's exit: its status is carried in the answer (`exit`) and the run exits with it, saying what `python SCRIPT`
says (nothing for a number, the text for a text), as with no worker, and the worker stays, as after a model's
exception. Whatever else a model's code raises -- a `KeyboardInterrupt` it raises itself, a bare `BaseException` --
is its error as an exception is, said by its frames alone, the worker staying; only an interrupt the process is sent
while the model runs stops the build, as it stops `python SCRIPT` (`build._own`).

**A model's own processes.** A model may start processes: a `subprocess`, a `multiprocessing` pool or a
`concurrent.futures.ProcessPoolExecutor` by any start method, an `os.fork()`. Under a worker the script is the
module its file names, not `__main__` (which is the worker's, `cad._engine.worker`, and imports as it is), so a
process started by spawn or by the fork server imports the script by that name from its folder and finds the
function it was handed; one started by fork is a copy of the worker that holds nothing of it (`cad._engine.forked`:
no lock, no door, no connection), writes none of its state, and prints to the worker's log alone
(`Serving.forked_child`). A forked child that comes back to the worker's own code -- the model's body returned or
raised in it, with no `os._exit` -- ends there, as it would at the end of the script (`Serving.only_the_worker`).
What a model started is its own to end: a worker that goes leaves it running, as `python SCRIPT` does, but one
`cad stop` ends by force goes with every process of its group.

**With no worker** -- `CAD_WORKER=0`, no script file (a notebook, `-c`), a record folder the system refuses, a
start or a door that fails (a sandbox that refuses the bind) -- the run builds in its own process and says why
once, on stderr: `cad: built in this process, with no worker (CAD_WORKER=0): each run loads the script again`.
A sandbox that lets the worker write the temporary folder alone, where the cache folder is refused (macOS's,
under Library), gets its cache, bytecode with it, in the record's own folder (`<record>/cache`), said once to
the first build. A worker sends nothing: what it counts for telemetry waits as files in `<record>/facts/`
(`cad._engine.facts`), none where the run's environment turns telemetry off.

`cad run` starts the script's worker by the environment's Python as the program starts, never waiting for it
(`workers.prestart`), so the program's first model call finds the kernel loading or loaded; none for a script that
Python cannot compile, whose program stops at its `SyntaxError` before it asks a build. A document's
`.shape` is read in the calling process from its `.xbf`; a function with file decorators alone, which writes
none, is built there to hand its shape over. `cad.save(shape, ...)` writes its `.xbf` in the calling process.

A script's builds are its own worker's, of its own release: a worker is keyed by the script, its Python, that
Python's environment and the library's release (`workers.key`), so another release meets another worker and no
build meets another release (**A script's worker**). An earlier release's library that asks the viewer service to
build (0.11 and before) is refused in one line saying to update it to 0.12 or later (`service.EARLIER`).

**A Python of its own, any release.** A script run with a Python of its own builds with the library installed
there, whatever release that is and whatever release the device's `cad` runs: nothing compares the two, and
nothing tells a person to match them. The two meet in three places, each keyed by what decides it, never by
the release. The `.xbf` its build writes is read by the device's commands, viewer and readers by its format
alone (`xbf/10`, `previous.FORMAT`; `xbf/9` read too, an older one refused in one line, a newer one refused saying
to update cad: `document.unsupported`, libcad's `refuse_other_format`). Its worker and the readers its build hands
on to are entries of the one record every release finds (`places.engine_dir`, `record.json`'s `cad worker/1`,
its `release` among the rest), so `cad status` lists them with their release, `cad stop` ends them by the process
each records, and the viewer asks a worker of either release for its parameter rows and a preview over the same
door (`live.LiveModels.ask`: the `parameters` and `preview` requests), a request it does not know answered
`failed`, which the page takes as none. The parts it meshes are kept on disk under a folder named only by what
decides a mesh's bytes (`mesh_format.meshed_by`: the mesher, the mesh's format, the mesher's number, OCCT's
release, the tessellation) and the structures likewise (`structured_by`), never cad's release, so either side
reads what the other kept wherever those agree. What is not checked: that a worker of another release answers
those two requests in the shape this release reads (no protocol number is recorded beside its release), so a
release that changes their answers changes what a page of an earlier viewer shows.

What is left of
**the worker contract** (`cad._engine.contract`) is the measuring side a kept check is served by
(`contract.measuring`, `contract.measures_for`, **The kept results**); its order-time refusal and notice
(`contract.refusal`, `contract.notice`, `contract.interpreter`) have no caller in cad. A script in the base names no
Python.

Every other process of cad's that loads the kernel runs the base's Python (`places.kernel`,
which the distribution makes as `places.KERNEL`): a model's worker but one in its script's own Python, the
process of a command that exports or checks a file with the kernel. **It is made on
first need**, for any cad of its release: a release just installed, or a base that was removed. The viewer starts and
serves with none made -- pages, the home, `status` -- and `cad doctor` reports
one that is missing without making it. The first thing that needs it makes it, where `cad mcp` has not as it began: a `cad run` of a script whose
environment it is, or a command or a view that opens, draws or meshes a STEP or an xbf (`places.kernel`,
`base.kernel`), by one making per process (`base.Making`, its state in the viewer's `status`), and every kernel
process asked for meanwhile waits on it; those processes start only once it exists. A
`cad run` that finds no base makes it itself, each line said as it comes (`extras.ensure`). A base that cannot be
made fails the
request that needed it in one line (`serve.KernelProcessesUnavailable`) that says what to do next. The
process remembers the failure in memory alone (`base.Making.remembered`): every kernel process asked for
after it is told it at once, as the earlier failure, rather than making the base again (uv run anew, every
call waiting on it). A failure that can clear by itself -- the network, uv killed, a file it could not
write or remove, a download its install failed for, a release or requirements uv cannot resolve (its cache
of an index lags a release by minutes) (`base.PASSING`) -- is made again on the first need five
minutes after it (`RETRY_SECONDS`); any other -- a denial, a Python uv cannot use, a base whose Python does
not run, no uv -- until something that could change it does: a
`cad run` that makes the base itself (the failure names `cad run -c "import build123d"` for it), a base another
process made, or the viewer's restart (an update among them). The CAD app's engine (`cad mcp`), whose agent may have no
`cad` command, names its own instead: a call of `cad_build`, which makes the base in the process it runs, and its next
start, a new chat. Its crash is reported once per making that failed, with its cause, however many calls it
answers (`base.Making.claim`, `mcp.server._first_report`).
