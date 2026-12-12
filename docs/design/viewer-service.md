# The viewer service and the `cad` command

The viewer service and the `cad` command, part of the `cad` distribution: the viewer service, one per computer, that
serves CAD documents to pages with no kernel of its own; the CAD app's MCP core, which `cad mcp` serves over
stdio and the viewer's `/mcp` route answers earlier releases' relays with; the
environment the CAD kernel runs in; cad's own update; and the command that runs them all.

Models are written against the library, `cad`, which the commands' side imports without its CAD kernel: the kernel
lives in the environments cad makes, on first need, for models and its kernel processes,
`cad[build123d]` at the installation's release (the kernel's one, the base). `cad run` runs a program as `uv run` does, with cad pinned at
that release and the integrations its imports use; a tool's own command an integration declares
(`cad run kicad-cli …`) gets that integration and runs headless; a script that imports `bpy` gets the
blender integration, its environment made on Python 3.13, the one Blender is built for.

The mechanisms its laws constrain are the design pages: [the index](README.md).

## The shape of the packages

Each a private package of `cad`, beside the library's engine (`cad/_engine`):

```
cad/
  _cli/                  # the `cad` command: a module per command and per verb (`cad <verb> FILE`:
                         #   verbs, over what each document type does for it, document_types,
                         #   from the library's registry), each a shell over the function or
                         #   parser that does the work; the engine's verbs as commands (engine_verbs);
                         #   the one parser every command reads its options by (parser) and the one
                         #   failure contract every command fails by (errors)
  _viewer/               # the viewer service (service), its composition root (host), its HTTP application
                         #   (app), launcher (main), a document's page's address, /p/<id> (pages),
                         #   routes (http_app: /api, unnumbered, and the one hand-over an earlier
                         #   release's page reads), the kinds of documents and what each exports (kinds),
                         #   a document's files for every type (document_files), the one watcher behind
                         #   the pages' event sockets (watcher, websocket), the home's one read of a place, its one
                         #   row and its revision, a file deleted and a project un-listed (home: with no application
                         #   too, which cad list and cad delete run it by), the one folder walker (walker), files by
                         #   absolute path (backend), what a file is to a page by its name (scanner), the
                         #   folders a person opened as projects (projects), a KiCad board's or
                         #   schematic's project files, which its page plots (kicad_project), a robot's
                         #   files, which its page resolves (robot_files), the models live workers hold,
                         #   read from their record (live), the releases whose What's new the person has
                         #   seen (whats_new), where the bundled runtime is (assets), what pages draw
                         #   of documents, read from disk and made on a miss (derived, making), this computer's
                         #   backend of the API's handlers (local), Open in (open_in, open_in_blender), the
                         #   home's Import chooser (picker), Reveal (reveal), a snapshot copied to the
                         #   clipboard (clipboard), a page opened in a browser (browser_open), and the
                         #   HTTP plumbing (handler, response, url_norm, encoding, content_types,
                         #   threads, natural_sort)
  _service/              # the API a page speaks, as every service of it answers (a computer's viewer service,
                         #   and the hosted service through cad.hosted): what its wire fixes, said once
                         #   (wire: the header a change carries, the refusal, a body under its ceiling, a
                         #   change to the home and of the settings checked, what a service says it does,
                         #   the ways bytes are answered), the service (app: Service, the one route table
                         #   and its refusals, and the handlers written once), and the functions a backend
                         #   implements for it (backend: Protocols; a computer's is _viewer/local.py); and
                         #   what is supported, answered once (support: a surface, a backend, a document
                         #   type and an operation, yes or the sentence that refuses it)
  _mcp/                  # the CAD app's MCP: its JSON-RPC vocabulary (protocol), the core
                         #   that answers a connection's messages with no transport (core),
                         #   the viewer's /mcp route for earlier releases' relays (http),
                         #   tools and launches (server), the verb tools' catalogue (catalog), which apps are
                         #   offered tools and how (host: the Codex app alone), open views and the
                         #   agent's requests for them (views), the viewer service's one router
                         #   reached in process as each session's caller (tunnel), the page (ui); and
                         #   the side an agent app starts, over stdio (stdio/: transport, which `cad mcp`
                         #   runs)
  _plugin/               # the plugin in the agent apps, and the one place that names an app, a plugin or
                         #   a skill: the table of apps (apps), this computer and its files (computer),
                         #   where the plugin comes from and what is ours (source), what a person's
                         #   terminal is shown (terminal), and one run under its lock (run); reached
                         #   only by `cad plugin`
  _update/               # cad's own update (auto, and updater, which the release it updates to runs),
                         #   the hourly read of the version feed and PyPI asked for `cad update`
                         #   (check, newest), the project's notices the feed carries (notices), the
                         #   plugin kept as new as cad (plugin_catch_up), cad installed globally by an
                         #   earlier release's updater (tool_install), how cad is installed and run (launch), the
                         #   lock every command holds while it runs (in_use), the releases the viewer
                         #   service started as (started), and a checkout's development build (editable)
  _telemetry/            # usage counts and crash reports, on by default once a command has said so, never
                         #   after a no: the observers the processes attach (observers, attach), the
                         #   recorder and the sender (recorder, send)
  _share/                # `cad push`'s and `cad clone`'s client of the account's remote: a file's names and
                         #   links, a pushed file's files and a model's source (what its build record
                         #   names, less its project's ignore rules: ignored), the upload of the bytes the
                         #   account lacks and the document's commit, its read, its files and its delete,
                         #   the remote's API (urllib, in the command's own process), and what is kept of
                         #   each push and clone (sharing)
  _documents/            # what cad does of each document type: the one interface (base: Type) and an
                         #   implementation a family of types (kernel, mesh, drawing, robot, kicad, gsl),
                         #   found by the name a type's registry entry gives (of)
  _envs/                 # the environments models run in (base, extras, integration_env, scan), and what
                         #   blocks the kernel's load on Windows (kernel_load_hint)
  _state/                # the state folder's own: the library of documents (library), the folder and its
                         #   token (folder), where things are (places), the person's settings
                         #   (settings.json: settings, language, theme, background, navigation, grid), the
                         #   remote signed in to (remote), the services cad talks to (services) and file
                         #   locks (file_lock)
  _account/              # the account on this computer: its tokens (tokens), the device sign-in (device)
                         #   and the remote's /v1 client every command that needs the account speaks (client)
  _compat/               # the one place earlier names live: the alias finders (aliases), the earlier
                         #   variables' spellings (env), and, kept apart for the bridge from 0.10.0 to
                         #   0.11.11 and deleted with it, what reads that layout (bridge/: installations,
                         #   releases, proxy, arrival, setup, install_script)
  _internal/             # the private modules the library and the commands share: the manufacturing and
                         #   stress checks (dfm/, fea/, manufacturing), interference and ranges, a file
                         #   replaced whole (atomic_replace), a program run as python runs it (program)...
  _libcad/               # libcad's native library, loaded with ctypes
  _static/               # BUILT: the viewer client and the CAD app page -- produced when
                         #   the wheel is packaged, never committed, never edited; no `.wasm` file
cad_server/              # forwarders alone: the modules earlier releases run by name
                         #   (_internal: auto_update_helper, engine_daemon, proxy; cli, which answers
                         #   `python -m cad_server.cli...` with the command's spelling now)
```

## Commands

`cad --help` lists them all.

- **The verbs**: `cad <verb> FILE`, the file's type by its suffix as the library's registry names it:
  `cad export SRC DST [--as KIND]` (one destination, as `cp` writes one: a file by its suffix, or of a KiCad
  board or schematic a folder or a `.zip` too, `--as` naming the kind where DST cannot), `cad inspect FILE [REF]`
  (what a document holds; a robot description's conformance check; a GSL model's mesh checked against its field;
  `--interference`, which parts share volume; `--ranges`, each joint's stops), `cad snapshot FILE OUT.png`, `cad dfm
  FILE` (whether a part can be made) and
  `cad fea FILE` (a stress study). A model is its `.xbf`, the file that is its document and whose id is the
  model's (`cad export arm.xbf arm.glb`). Each check's findings carry a severity, a code and a location
  (`--json`). `cad <verb> --help` gives every form, `cad <verb> FILE --help` that file's type's options, and a
  file whose type lacks the verb is refused in one line naming the types that have it (`_cli/verbs.py`, over
  `_cli/document_types.py`).
- **Integrations**, a tool's own operations on its files: `cad kicad drc BOARD`, `cad kicad erc SCHEMATIC`
  (KiCad's own checks) and `cad mujoco check MODEL.xml` (`_cli/integrations.py`).
- **What runs**: `cad status` says whether the viewer runs, its release, each script's worker and what it
  builds, and each document's reader, read from the record and starting nothing; `cad stop` stops the viewer and
  asks every worker and reader to retire, ending each one still there after the grace period.
  `cad server start` is the earlier spelling of the viewer's start, kept (`--foreground` runs it in this process);
  `cad server stop` and `cad server status` run `cad stop` and `cad status` and name them in a line on stderr; `cad server
  --rotate-token` replaces the page token. No command needs the viewer but `cad viewer`. On Windows, `cad server
  start` names any uv folder in an app's private copy of AppData, and says to delete it in File Explorer (a delete
  from inside that app does not reach it).
- **`cad mcp`**: the CAD app an agent app starts (Codex's plugin line), served over MCP on stdio by this
  process itself, at its own release, over a router of its own. As it begins it makes the base, on a thread of its
  own; it starts no viewer, installs nothing and asks no viewer anything ([cad mcp](mcp.md)).
- **`cad run`**: a program exactly as `uv run` runs it, with cad pinned at this release and the
  integrations its imports use (`_envs/extras.py`, `_envs/scan.py`), in an environment the command makes itself,
  offline first from uv's cache. It starts no viewer: a run is headless, and `cad viewer` starts it. The viewer
  makes no environment for a program or an integration: an earlier release's `{"op": "base"}` and
  `{"op": "integration"}` are unknown requests to it ([the door](door.md)).
- **`cad viewer [FILE|FOLDER ...]`** starts the viewer where none runs and opens its page: each file's, a folder as a
  project.
- **`cad doctor`**: one read-only report: this cad's release, its Python, where it runs from (the environment,
  the release installed there and who installed it), its data and cache folders and what `cad cache prune` would free,
  the CAD kernel environment and whether it loads, the integrations, whether the viewer runs and its release, the live workers, and
  cad's own update (the switches, whether an update can begin, the feed's newest release, the uv it runs,
  the last attempt with uv's words, why in plain words, a release held back, and its log); on Windows, a uv folder
  in an app's private copy of AppData. Under a line that warns, what to do (`auto_update.advice`); where cad or
  its update is not working, a last check, `fix`, says the one thing to do next. It changes nothing. Exit 1 where
  the kernel is installed and does not load; `--json` gives the report
  as one document.
- **`cad cache dir|prune|clean`**, as `uv cache` treats uv's: `dir` prints the cache folder; `prune`
  removes what no file and no release needs -- environments made for other releases, the release folders
  0.11.11 and earlier left, a file's folder once its file is gone (its note names the file), one whose note
  names none (an earlier build's) once nothing in it was written for 30 days, and, past 1 GiB each, the parts'
  convex hulls and the parts' meshes the stills and the viewer's pages read (`parts/`; another reader's too, whatever
  their size) used longest ago -- and, where no update is
  underway, cad's own releases in uv's cache (`uv cache clean cad`; nothing of another package) and on Windows
  each `cad.exe` an update moved aside, in uv's bin folder or the environment's `Scripts`, and could not remove
  then, each said, with what it freed (`--json`: one
  document, by kind -- `environments`, `releases`, `gone`, `unused`, `hulls`, `parts`, `aside` -- the paths removed and
  the bytes freed, the bytes freed in all, what came of uv's cache, `uv`, and each path kept, of which kind, and
  why); `clean` removes all of the cache but the documents' folders (`documents/<id>/`), refused while the viewer runs. `prune` runs beside a viewer: it keeps
  what is in use (an environment a process runs from) and says so. Each
  cap is about what the CAD kernel's environment takes, so neither costs more than the kernel; each is made
  again when it is next needed. Only these, cad's update and the viewer (once, as it starts) delete a past
  release's files; the viewer removes what `prune` removes of cad's own by `prune`'s rules, quietly (`base.tidy`,
  `releases.tidy`), and never touches uv's cache.
- **`cad update`**: cad, and only cad, updated now to the newest release on PyPI, a new major version too, by the
  viewer service that runs, or by the command itself where none runs (below), even with automatic updates off. It never
  starts the viewer service, and is refused unless
  this cad is a global install. It waits until the update ends and says how in one line: where it failed, why
  in plain words, what to do (`auto_update.advice`) and where the log is.
  **`cad update auto [status|on|off]`**: whether cad updates itself (below), on by
  default. `on` is refused unless this cad is a global install, and `status` says when it is not. Where the
  viewer service runs, it keeps the switch (`{"op": "auto_update"}`), as it does every other command's writing, so a
  shell whose sandbox may not write cad's state folder needs no permission; with none running, the command
  writes it.
- **`cad plugin install`**: for every agent app found on this computer, the plugin installed or updated with
  that app's own command, from the GitHub repository's `latest` branch, then our older copies there removed;
  one line per app (`_plugin/`: `_plugin/apps.py` is the one table of apps). It is the one command that installs the
  plugin, and it installs and nothing else: it never changes `cad plugin update auto` (the hosted install command
  turns that on, below). It keeps this cad as the release the plugin is up to date for only where every app it
  found went well (no app failed; none found counts) and this cad is the computer's global install (a cad run from anywhere else, as the newest release from
  uv's cache, keeps none: below). In a person's
  terminal it builds the CAD logo first and keeps a live line under the apps' lines; anywhere else the plain
  lines. No options. Exit status 0 where it ended well, 1 where every app it found failed, 2 for a command line
  it does not take, 75 where another run was going and the viewer service began this one, 124 where the viewer service's run was
  stopped at its deadline. Where `CAD_PLUGIN_REPORT` names a file, each app's status is written there as it ends
  (`{"schema": "cad plugin install/1", "apps": {...}}`). It is what the viewer service runs after cad got newer (below);
  where this release's viewer service began it (`CAD_PLUGIN_SERVER_RUN`, which no released cad sets), it has 15 minutes:
  each command it runs is stopped with all it started when they are up, no further app is begun, and it exits
  non-zero; one that has not ended a minute past them, because a step of it never came back, is ended whatever it
  is doing (exit status 124). Any other run has no deadline and leaves the viewer service's record of its run alone: the
  name 0.11.12 and 0.11.13 give their server's run, `CAD_INSTALL_ATTEMPT`, is not read. **`cad plugin update`**:
  the same command under the name 0.11.12 and 0.11.13 gave it, run exactly as `install` is, and listed by no
  help. One run at a time: a run holds a lock in the data folder for the whole run, and a second run waits for
  the first, unless the viewer service began it. It runs no install command, no `cad update` and no `cad plugin`. A run a person reads says the telemetry notice first, as every command does (one a person
  typed, or one the hosted install command handed over in a terminal; never one the viewer service began, whose output is
  a log's, nor one reached from an install command cad itself started), and each run is counted as it ends
  (Telemetry, below). **`cad plugin update auto [status|on|off]`**: whether the viewer service runs `cad plugin install`
  once where cad is newer than the release the plugin is up to date for (below), off by default, kept by the
  viewer service as `cad update auto` is; it installs nothing. The hosted install command turns it on as its last step,
  with `CAD_INSTALL_FAILED=1` where the plugin's step ended non-zero or named an app as failed (then it keeps no
  release), as 0.11.12 and 0.11.13 read it too. `cad plugin` is the one command that reaches `_plugin/`, and that package the
  one place in cad that names an agent app, a plugin or a skill.
- **`cad telemetry [status|on|off]`**: the person's answer about usage stats and crash reports.
- **`cad push FILE... [--name NAME] [--share] [--no-source] [--yes]`**: each file (a CAD file the viewer opens,
  turned into its canonical path; a model by its `.xbf`; a script, a robot description and a KiCad file refused)
  uploaded to the account's remote as the next version of its document, named by its path under its project or
  `--name`, or as a new document: its files (the file and the assets its viewing reads: a model's `.xbf`, said where
  its code changed since its last build) and, of a model, unless `--no-source`, its source (the files its build record
  names inside its project, of the bytes it records, less what its ignore rules skip, each listed before anything is
  uploaded); the command uploads the bytes the account lacks itself, so an agent app's sandbox sees the connection,
  and pushing it again sends only what changed. It needs a sign-in (`cad login`), and prints the document's link,
  which the hosted viewer opens, reading those files themselves as the viewer does. `--share` makes the document
  readable by anyone with that link, as each later push leaves it; the first share on a computer, and a push to a
  document shared already, is refused without `--yes`, the person's yes, in lines that say what goes, where and who
  can open it.
  Sharing is on
  unless the viewer's share setting turned it off, which refuses every share; `cad status` says which. The
  agreement, the setting and a push in its file's entry of the library are written by the
  viewer service that runs, as every change of the library is, else by the command (the viewer service's **Sharing**).
  **`cad clone LINK [FOLDER]`**: the files of a document of the account's, or of one shared by its link, downloaded by the command
  itself into a folder, every entry kept inside it, a model's source beside its `.xbf` (only what its build record
  names, byte for byte, else the whole clone refused; its author's code, which it says), and the file the link is of
  added to the library with the link it came from; it runs and builds nothing and makes no project, and prints the
  command that shows it and, of a model with its source, the `cad build` that builds it again. A link is on the
  remote, never a file of this computer's: `cad inspect`, `cad snapshot`, `cad export` and `cad dfm` given one run
  there, and `cad viewer LINK` opens it in the browser (the CLI's **Work on the remote**). **`cad list --remote`** lists the account's documents and **`cad delete LINK`** deletes one, asked
  first (**Sharing**: **Listing and deleting**).

No command removes cad, and installing it is uv's (`uv tool install cad`, `uv tool uninstall cad`).
A command that destroys asks first (`cad server --rotate-token`: a terminal's `(y/N)`, else `--yes`;
`_cli/consent.py`).

Kept only for releases 0.10.0 to 0.11.11, and deleted with that bridge (`_compat/bridge/setup.py`): `cad setup
--engine-update`, which those releases' updater runs on the new release; and plain `cad setup`, which a `cad
update` typed on those releases runs, the install command in install mode. On a computer whose apps got
text-to-cad only from a store, the bridge moves cad alone, installs it with uv, and runs no install command.

Run, and never listed by `cad --help`, because programs rather than people use them: `cad requirement
[INTEGRATION ...]`, which prints the exact requirement a Python of a program's own installs this release's cad
by (`cad[build123d]==<release>`); `cad plugin update`, `install` under the name the servers of 0.11.12 and 0.11.13
run; and `cad plugin --refresh`, which the updater of 0.11.10 runs after it moves a computer, and which does
nothing. Nothing another program calls -- an
installer, an earlier release's updater, an agent app's launch -- is removed before its replacement ships.

A command or an option the skills used is replaced, not kept: its old spelling runs nothing and answers in one
line with the spelling the command has now, exit 2 (`usage`), from one table (`_cli/__init__.py`'s `_hint`):
`cad xbf export a.xbf a.step` and every other `cad <type> <operation>`, `cad model <operation>` (the skill text
of releases up to 0.12), bare `cad server` and `cad orcaslicer presets`: `'cad xbf export' is 'cad export SRC DST' now; 'cad export --help' says its
options`.

On Windows, what a command writes to a pipe or a file is UTF-8, and so is what the program `cad run` runs
writes (a console is left as it is, as is every stream elsewhere); Windows PowerShell 5.1 decodes a
program's piped output with the console's code page (`[Console]::OutputEncoding`), so an accent in a
PowerShell pipeline is still wrong there, and that is PowerShell's to set.

## cad's own update

`_update/auto.py` decides when, `_update/updater.py` carries it out. **The rule**: cad installs
by itself the newest release there is, a new major version too: it names no release and bounds none, so what the
person's installer takes for `cad` is what is installed, never a release yanked on PyPI (which is how one is held
back). Only a global install updates itself, one uv made (`uv tool install cad`): it is updated
where it is, by the person's own uv (`base.find_uv`: uv's default install place, then PATH, then the uv that started
the viewer service and where other installers put it, else a one-line error saying how to get uv), with the person's settings
and uv's receipt left as it is, a range a person wrote there included; one that only caps the major, as 0.11.18 and
earlier wrote it (`cad<1`, `cad>=X,<1`), is replaced where it is all that keeps the newest release out (cad installed
over uv's record in place, `uv tool install --upgrade cad`: `auto_update.capped`). A cad pipx or pip
installed is updated the way it was installed, and `cad update` says so. One a person pinned (`uv tool install
cad==X`) is left alone (cause `pinned`). Two switches in the person's settings:
`auto_update.on`, whether cad updates itself, on unless turned off (`cad update auto`); and `plugin.auto_update`,
whether the viewer service runs `cad plugin install` once where cad is newer than the release the plugin is up to date for,
off unless turned on (`cad plugin update auto`).

**When** (`due`). The hourly check (`_update/check.py`): any `cad` process outside a sandbox that finds the
last check an hour old or more (`newest.due`) starts it in a process of its own, detached, and never waits on it --
a command as it begins (`_cli._main`, but help, `doctor`, `mcp`, `update` and `setup`), the viewer service as it starts
and as it tends itself, which, staying up, repeats it hourly. The hour is taken in one step across processes, under
the state folder's lock (`newest.claim`), so one process starts it however many find it due. Inside a sandbox (no
loopback port to listen on: `client._sandboxed`) nothing is started and nothing is said. The check reads PyPI
(`newest.py`: its index page for cad, `pypi.org/simple/cad/` as JSON, the newest release with a file not yanked that
this computer can take, so a release whose wheel for this system is not uploaded yet is not named: the sign that there
is something to take, never what is installed) and the project's notices (`api.texttocad.dev/v1/notices`),
kept together in `releases.json`; then, where the switch is on and an update is due, it begins it (`trigger`); with
the switch off it does nothing more, and the button and `cad update` read what it found. A person's ask (`cad update`,
and the viewer's button, which is `cad update`'s) updates at once. A viewer's start is never an update. Holding a
release back is yanking it on PyPI. Not due where the environment holds that release already under this older
viewer service (`stale`: `cad server start` replaces it), nor for a release whose last try ended `start_failed`
or `held` (`given_up`; `cad update` still tries it), nor while an attempt is underway. One due that cannot begin (`blocked`:
`pinned`, `no_installer`) is counted once for its release. `CAD_UPDATE_CHECK=0` turns the check off for a process.
A global install behind a release for three days, the switch on, says so at most once a day on stderr
after a command's output (`auto_update.notice`; not after `cad update`, `cad doctor`, `cad run`, `cad plugin`, `cad telemetry`,
`cad requirement`, `cad mcp`, `cad setup`, `cad server`, help or `--json`; commands that end at the same moment say it
once between them), with what to do (`advice`, the line `cad doctor` and a failed `cad update` give).

**The schedule and the record.** A release that does not install is tried again by a later check: an hour after its
first automatic try, then 2, 4, 8 and 16 hours, then a day after each (`next_try`), counted for that release, so a newer
release starts afresh; no automatic update begins where four attempts, of any release, began in the last day; a
person's own (`asked`) counts among them and spends no try. The attempt is kept in `auto-update.json`, begun in one step
under the state folder's lock, so two processes begin one; its update helper beats in it every minute, and one silent for 20
minutes is `lost`, unless the process that works on it still holds the attempt's lock (`auto-update-alive-<at>.lock`
in the state folder: the trigger's through uv's build, then the update helper's for its life, which the system lets go
however the process ends). A computer asleep holds the beat back (woken, the record's beat is as old as the sleep was
long until the next, up to a minute later), never the lock: an attempt whose update helper runs is not taken for lost,
and no second begins beside it. It waits in the phase
`waiting` (no bound: no deadline forces it), and once it switches, six hours from then at most (`switched`,
`LONGEST_SECONDS`). A person's ask while an automatic attempt waits joins it, marking it
`asked`; the button offers the update meanwhile (`idle`), and says `working` once it is asked or switching. Every
change of the record is of the record read under that lock, never of a copy read before (the claim, the trigger's own
once uv has built the release, the update helper's beat and outcome), so an ask that lands during the build is kept. It ends `installed`, `current` or `failed`, with `detail`, `restored`, `started` and, where it did
not install what it was for, `cause`, one word of a closed list (`updater.CAUSES`), said in plain words by
`auto_update.SAID`, and `worker`, the release whose update helper ran, and, where systemd runs the viewer service,
`supervised` (what systemd said of its service) and `left` or `stayed` (its control group left, or not). The release
that began the attempt reads the record its
update helper writes, so the record only gains fields. Each file is replaced whole, and every process, the update helper too,
reads it and the update's other state files through `atomic_replace.read_text_atomic`: on Windows a read that meets
another process renaming over the file is refused for that moment, so it is read again for about a second, never taken
for no record (one refused still is `Unreadable`, on which nothing is begun); a rename refused by a reader's open
handle waits it out the same way (`replace_atomic`).

**The update helper** (`cad/_update/updater.py`, whose entry is `cad_server._internal.auto_update_helper`) runs from the release the update goes to, never from the environment it
replaces: uv builds that release in its cache first (`build`: where it cannot, the attempt fails with uv's cause and
nothing is touched), then the update helper starts from it, detached, with no window, outside any Windows app package (by
Task Scheduler, `places.outside_package`) and out of the job of the app that ran cad where that job allows it (an app
closing its job would end the update midway; the viewer starts so too): `uv tool run --isolated --managed-python --from "cad==<X>"
python -P -m cad_server._internal.auto_update_helper <told>` (`from_cache`, `helper_command`). That entry is a
contract every later release keeps: an older release starts a newer one's update helper by it, and hands it `told`, of which
an update helper may use any key and must need none an installed release does not send (a later release may send fewer; the
record's keys, which the older release reads, are never removed). uv deletes the old
files one by one, in the order of the package's `RECORD`, and stops at the first it cannot delete, with nothing put
back; on Windows a file a running process holds cannot be deleted, so the update helper makes the upgrade safe and repairs it
where it fails anyway. uv prepares the release before it changes anything, so a download that fails leaves cad as it
was. First it asks whether systemd runs the viewer service (`supervisor`, Linux alone): where it runs in a systemd
service's control group (`/proc/self/cgroup`; a detached start does not leave it), one `systemctl show` of that
service says whether its main process is the viewer service that answers or one it runs under (a wrapper shell), and
how it starts a stopped one again (`Restart`, `RestartUSec`); where systemd cannot be asked (no `systemctl`, no bus),
it is taken as running it. Where it does not -- a viewer service started by hand, or by an app, inside some other
service (a terminal multiplexer's, an editor's, a CI runner's), as everywhere else -- nothing that follows in this
paragraph happens, and nothing new is in the record. Where it does, the supervisor ends every process of that group
the moment the viewer service the update helper stops exits (`KillMode=control-group`, a service's default), before uv
would run, and starts the viewer service again by its own policy. So the update helper starts itself again in a scope
of the person's service manager (`systemd-run --user --scope`), told what systemd said and the service it left
(`left`), and ends once that copy runs outside the group; the copy is the update helper. An older release starts it
the same way: this is the release it updates to. Where it cannot leave (no `systemd-run`, no manager of the person's it
can reach, as from a system service, an error) it says why (`stayed`). Either way, off Windows, it upgrades before it
stops the viewer service, so the supervisor's next start is of the release installed: the viewer service ends up
inside its service, supervised, after one restart. The copy that left awaits that start where the policy makes one
(`always`, `on-success`: a stopped viewer service exits 0), as long as the service's restart delay and 20 seconds
more, and joins it (`restarted`): a viewer service of its own, started first, would be found by each of the
supervisor's starts, which end and are started again until systemd's start limit stops the service. Where the policy
makes none, it starts one at once, in its scope. One that stayed is ended at the stop; the viewer service the
supervisor starts keeps the attempt `installed` as it starts (`auto_update.settle`: still `switching`, its lock let
go, the release it was for installed and running; `current` where it had only replaced an older viewer service), so a
`cad update` that waits on it ends at once. In order:

1. **Quiet** (the record's `phase` is `waiting`, and `quiet` says what for: `pages`, then `commands`; `quiet`). On
   Windows inside an app package: refused, cause `packaged`. Where uv's record of the install asks for a range
   that leaves the release uv built out (`cad<0.12`; `holds_back`), which `uv tool upgrade cad` keeps to: nothing
   stopped or upgraded, outcome `current`, cause `held`, and so where the upgrade below leaves the release before
   though uv built a newer one (a range it could not read, or the environment's Python). Unless a person asked, it waits, however long, until no
   page of the viewer is in view (its `status`'s `visible`: the browser pages' event sockets open on it, which a page
   closes while hidden; a dropped connection counts as closed; a viewer of a release that does not say counts as
   none). Then it takes, exclusively, the lock every `cad` command holds shared while it runs (`_update/in_use.py`,
   `commands.lock` in the record folder), however long that takes, and holds it until the switch ends: a command that
   starts meanwhile waits for it, then, on macOS and Linux, runs again from its start, on the release installed.
   `cad run` holds it while it makes its environment; on Windows for its program's whole run (the program is its
   child), on macOS and Linux not after the exec into the program, which runs from an environment of its own.
   `mcp`, `update`, `server` and `setup` hold none (a switch would wait on them for ever, or they wait on it). Where
   the lock's file cannot be opened at all it goes on without it, and the log says so. Build workers are neither
   waited for nor stopped. Where the record is no longer this attempt's by then, it switches nothing.
   **Switch** (the record's `phase` is `switching`: a viewer service of the release being left starts none, `leaving`). The
   viewer that answers is stopped at once, as `cad stop` stops it (where systemd runs it, off Windows, once uv has
   installed another release, and not where it has not). On Windows, uv's bin `cad.exe` is
   moved aside, and the environment's own `Scripts\cad.exe` too: a command it spares may run it (the MCP transport
   starts the viewer service by it), and Windows lets a running program be renamed, never deleted, which uv must do; then
   every other process of the environment stopped but those it spares, until none is left (by the Win32 API, else
   PowerShell's `Get-CimInstance Win32_Process`).
   Then `uv tool upgrade cad`: the newest release uv
   takes; the moment it returns a bin `cad` is back.
2. **Check**: `cad server start` where a viewer service ran or one is wanted, which must leave one of the release, else
   `cad --version` naming it.
3. **Back**, where uv or the check failed: where uv failed and left the environment whole, the release it holds, as
   it is; where the release installed and did not run, the release before, by the same safe `uv tool upgrade
   "cad==<before>"` (where systemd runs the viewer service, a viewer service of the failed release stopped only
   once the release before is installed, which the update helper then starts in its own scope: systemd's start limit
   has failed the service by then, and while the attempt switches a start of the release before stands aside).
   Cause `start_failed` where the release did not start
   and the one before runs again; where uv was refused a file and a process of the environment could not be stopped,
   `cad_running`; the detail is uv's first error, never its rollback's after it.
4. **Repair**, in one step, where no cad runs after that (or uv left a `*.dist-info` without its `RECORD`, which every
   later uv run fails on): uv makes the environment anew, as the install command does (`uv tool install
   --force cad`; never one release, which would pin it). The update helper runs from uv's
   cache, so nothing of it is in the way. That removes the environment, so the update helper does it once nothing of it runs:
   the attempt `repairing` first, on which the processes the switch spared leave (`cad update` says so and ends),
   waited for, then every process of it stopped. Cause `broken` where that leaves no cad that runs either.

No step is tried twice in a run. Each command, its status, time and the end of its output go to `auto-update.log` in the
state folder (the attempt before's, `auto-update.1.log`), which nothing sends. An update helper that raises leaves the attempt
underway, `helper_crash`. Forward only: nothing moves to an older release but step 3, at the update itself.

**Notices** (`notices.py`). The version feed can carry the project's notices, one line of text and a link on
texttocad.dev or the project's repository, for every cad older than a release (`newest.parse_notices`, which checks
each again by the feed's rules and drops one that fails; kept with the feed in `releases.json`, where releases before
notices ignore the key). Where this cad reads the feed (`newest.checking`), whatever automatic updates are set to, a
command says each that applies on stderr after its own output, at most once a day by its id (`notices.json` in the
state folder, written before it is said), on the rules of the stayed-behind line; `cad doctor` lists each; and
the viewer service's facts (`GET /api/server`'s `notices`, its `engine` event's) hand them to the viewer. With none, nothing says anything.

**In the MCP channel** (`_mcp/server.py`'s `attention`), for an agent that never sees cad's stderr: the stayed-behind
line (at once where the update failed or cannot begin; where automatic updates are off, that the release is out and to
ask before `cad update`) and each notice, under `cad needs attention:`, in the initialize answer's `instructions` and
once a session on the first result of an agent's tool. From the feed as last read and the records; nothing when all is
well.

**The update button** (`auto_update.button`, the viewer service's facts' `update`: `GET /api/server`'s, its `engine` event's; `POST /api/local/update`).
Where cad can update itself (a uv global install), whatever the switch says, the viewer and the CAD app show it while
PyPI, as last read, names a newer release: one state, Update (a click updates in place and restarts), working
while an attempt of this release is underway, or, where the last did not install what it was for and cad is still
behind, its `cause` and the update's log, said in the alert card until another attempt begins or the person puts it away (`dismissed`, `auto_update.dismiss`). A click is
`cad update` (`Service.update`): PyPI asked, the attempt underway joined, else one begun at once. The route is
refused where cad cannot update itself, saying why, and sits behind the credentials and guard header of every
route that changes something. It shows nothing of an attempt from another release (the one that installed this
cad), nor a failure to a viewer service older than its environment (`stale`): a click only restarts the viewer service on it.

**The plugin catches up** (`_update/plugin_catch_up.py`). Where `plugin.auto_update` is on and this cad is
newer than the release the plugin is up to date for, the viewer service runs this cad's own `cad plugin install` once,
detached, its output in `install-command.log` in the data folder, the run named by `CAD_PLUGIN_SERVER_RUN`. It
has 15 minutes: each command it runs is given what is left of them and stopped with all it started, no app is
begun past them, and it exits non-zero (in a Windows session where `taskkill` is refused, only the command's own
process is ended). A hard stop (`plugin_catch_up.HardStop`, a thread of its own) ends a run not ended a minute
past its 15: counted as stopped, its record closed, exit 124, its lock freed. The viewer service asks at
each tending, whatever is in flight, from a minute after its start (`START_SECONDS`: the install command that
just updated cad goes on to the plugin in that minute), never while a run holds the lock, so the rule holds
however cad got newer: its own update, `cad update` or `uv tool upgrade cad`. The release is
kept in `install-command.json` in the data folder: written when `cad plugin install` ends with every app it
found gone well, and when the switch is turned on (`cad plugin update auto on`, the hosted install command's last
step; with `CAD_INSTALL_FAILED=1`, where the plugin's step went badly, none; turned on by hand, "from this
release on"). Only the computer's global install writes it: a cad run from anywhere else (the newest release
from uv's cache) keeps none, since its release may be one the installed cad has not reached. A run of the global install that went badly marks its release as owed a run (`owed`), which the viewer service
makes for that release or a later one. With no record, no mark and the switch on, the record is written for this
release and nothing runs. A run underway, of any release, begun less than an hour ago, is waited for, and the
viewer service asks the record again under the state folder's lock as it begins one. A run that failed, where any app
failed, or that never said how it ended, is tried again an hour later at the earliest: at most three runs for
one release, counted for that release. Never where the update check is off for the process (`CAD_UPDATE_CHECK=0`,
CI, a development build), where `CAD_ENGINE_UPDATE_INSTALLER` is set and empty (a test's way to say the viewer service
runs nothing by itself), for a cad that is no global install, or while the bridge owes its own run of the hosted
install command. The update helper and `cad update` run none; `cad doctor` shows the record. One run at a time:
`cad plugin install` holds `install-command.lock` in the data folder from start to end (tried for two seconds
first); a second run waits, but one the viewer service began exits 75 and is tried again an hour later. cad's own update
does not wait for a run: a run keeps the release it started with.

**Each attempt is counted once** (`auto_update.report`), where telemetry is on: the viewer service that runs after it,
at its start or any tending, sends one `update` event from the record (the release before, how it ended,
which step failed, where it did not install a newer cad its `cause` -- `already` where the environment held the
release already, `none` where the record names none --, the tries, the installer, whether it was typed, and how
the viewer service's run of `cad plugin install` for a newer cad went) and marks the record `reported`. An attempt whose
update helper has been silent for 20 minutes, its lock let go (an hour, for a record of a release before the beat), is
counted `lost`. An
automatic update due that cannot begin is counted `blocked`, with its cause, once for each release the feed calls
for (`auto-update-blocked.json` in the data folder). Never uv's words, a path or a setting's value. A failed
update is counted by the next viewer service of the old cad, a successful one by the new cad's (a viewer service of
any other release, a second one of the old cad the update did not stop among them, leaves it); a new attempt counts the
one before it first, whatever begins it, as it stands where its `cad plugin install` run is still underway.

`cad update` asks the viewer service that runs (`{"op": "update"}`, which an agent's sandboxed shell may send with no
permission): it asks PyPI for the newest release that is not yanked (`newest.pypi`, 5 s at
most; `CAD_PYPI_URL` names a stand-in), says `cad X is the newest release` where none is newer, and
otherwise begins the same update at once, with the switch off too and whatever the
schedule says (it spends no automatic try, and counts among the day's four), or joins the one underway, another
process's too. Where PyPI cannot be reached it updates
all the same, to the newest release uv finds. It waits for the end, up
to 30 minutes, saying once on stderr `cad: updating cad Y to X` (with `, then restarting the cad server` where one runs), then
restarting the viewer service where one ran; an attempt whose update helper died (`lost`, or its own `helper_crash`) ends
the wait with that cause and what to do. It never runs
`cad plugin`. Where no viewer service runs, the command judges and begins the update itself, and its update helper
starts no viewer service: an update typed with none running leaves none running. In a shell whose
sandbox cannot start the viewer service, it says so and updates nothing.

## Folders

The data folder (the state folder, `cad._state.places.state_dir`) is `cad` in the platform's place for state (`~/Library/Application Support/cad` on macOS,
`~/.local/state/cad` on Linux and Windows) or the folder `CAD_STATE_DIR` names: settings, the library
(`library.json`, which this user alone may read: the project folders, and the
files a person opened, starred, built, pushed or cloned, a pushed file's entry with its document on each remote and a
cloned file's with the link it came from), the page token and port, the telemetry spool and the feed's last answer. The cache
folder is `~/.cache/cad`, on Windows too, or the folder `CAD_CACHE_DIR` names: what the viewer service derived of a
document (a file's count and picture, `documents/<id>/note.json`, which names the file; its kept checks),
the environments, bytecode, parts' hulls,
the parts' meshes the stills keep and what the viewer's pages derived of the documents they showed (`parts/`, a
folder a reader: `/api/derived`, [wire format](wire-format.md)) and the integrations' private homes, all made again on demand. A file's folder goes with its file, and the hulls are
held to
a size, the least recently used first, a read counting as a use (`cad cache prune`). A model's document is its `.xbf`, which the viewer service keeps no copy of. On Windows neither
is in the local application data, which Windows virtualizes for every process an app package (the Claude
desktop app) starts. A release reads what the release before wrote and migrates it on first touch, once
(`cad._state.library`); nothing in the cache is converted. A relative `CAD_STATE_DIR` or `CAD_CACHE_DIR` names the
folder under the working folder of the process that first reads it, which hands it on absolute to every process it
starts (`places.absolute`); a relative `XDG_STATE_HOME` or `XDG_CACHE_HOME` is ignored, as the XDG Base Directory
Specification says.

Coming from 0.7 or 0.8 (named cadgen): their caches (`~/.cache/cadgen`, `%LOCALAPPDATA%\cadgen`) and the
state files only they wrote are not removed by anything here, nor named by `cad doctor`: the person deletes them
once no such release is left.

## Telemetry

`_telemetry/recorder.py` describes each batch by the release that counted it and `app`, the agent app that ran it,
detected (the MCP handshake's client name, else the markers an app sets in its shell, else `unknown`). A
no, wherever it is said (`cad telemetry off`, the viewer's Settings), is kept in the settings and asks the
receiver to delete what was sent under the install id.

**Each `cad` command is counted once, as it ends** (`_cli`'s `_count`, `recorder.ran`), where telemetry is on,
as every count is: one `command` event, the command's words as the dispatcher resolved them (`export`, `kicad drc`),
the long names of the options its command line gave its own first parse, read as argparse reads them
(`_cli/parser.py`'s `note`, `given` and `noted`: `-y` is `--yes`; a subcommand's options with its command's), sorted, and whether it ended with a non-zero exit status. Never an
option's value, a positional, a word the parser did not take, a path, a file name or the model. `cad run` is
counted as it hands its process to the program it runs (`handing_over`), help and `cad doctor` not at all: they
write nothing. A command with no parser of its own (`cad run`, `cad mcp`) names no options. The count is spooled
as a command's counts are (`recorder.hand_over`), and a failure to count fails nothing.

**A run of `cad plugin install` is counted as it ends** (`_cli/plugin.py`'s `_count`,
`recorder.install`), where telemetry is on, as every count is. One `install` event: who began the run (a
person, the hosted install command handing over, cad's viewer service), how it ended (`ok`: well; `failed`: every app it
found failed; `stopped`: its deadline stopped it before it was done; `busy`: another run was going and this one
ran nothing), what its terminal showed of the logo and in which colours, its whole seconds, how many agent apps it
found and how many of those failed: counts, never which apps. And one `install_failure` event for each app
where the run failed, and for no other: the app by cad's own key for it in `_plugin/apps.py`, why in one word
chosen where it failed (`timeout`, `command`, `network`, `exception`, `other`), and its whole seconds. cad
names an agent app only where its install failed, so which apps a computer has is never sent. Never a path, a
version of an app's, a line an app printed or an error's message. Whether a run that ended ended well is read from its apps where they are counted,
so the two never disagree: it is `failed` exactly where every app it found failed, and `ok` anywhere else. A run
its deadline stopped says what it had found by then, whatever that was.
The run is kept as one line in a file of its own beside the settings (`telemetry-installs.jsonl`, which no
sender of an earlier release takes) and a sender is started at once, detached, as for a version's arrival and
for cad's own update: the run may be the last thing cad does on the computer for a long while. Nothing of it
is kept for a run that began before the person was told, and a crash of the command is reported as any
command's is.

## HTTP

The viewer service's HTTP API is `/api` (`_viewer/http_app.py`; the routes are listed in **Wire
format**, [wire-format.md](wire-format.md)): the pages are at the root, and every route they call is under it. It has no version number: the page,
the CAD app and the viewer service ship together, and the API changes with them. One route stays at an earlier release's
address, `GET /api/v1/server` (the hand-over, **Wire format**): what a page of an earlier release, open while cad updated, reads
to reload into this release's page (`release`, `instance`, `identityToken`, and nothing else).

The viewer exposes `POST /api/local/clipboard` for explicit viewport PNG copies. It uses the same host
and custom-header gates as other mutation routes, limits images to 20 MiB, and delegates native delivery
to `_viewer/clipboard.py`. It never reads the clipboard. Where this computer has no clipboard it can put a picture
on (Windows; a Linux with neither `wl-copy` nor `xclip`, or with no display for them) it answers 501 in words, and
the page copies the picture with the browser's own clipboard instead.

**Send feedback** (`POST /api/feedback`, `_service/feedback.py`, the `feedback` feature: a computer's service has it
for whoever it admits; the hosted service for a signed-in account, where its stack names its own API, so a page shows
Feedback only where `GET /api/server`'s `features` name it, [hosted.md](hosted.md)). The page's feedback dialog cannot reach the API itself (the CAD app's page is in a frame whose policy reaches
only its service), so it posts the report here: `{kind, message?, email?, language?, alert?, screenshots?,
include_context}`, `kind` one of `bug`, `idea`, `other`; `message` what the person wrote, which a bug that carries its
`alert` may leave out (empty, it is sent as none); `alert`, a bug's, the error card it came from (`title`, `message`,
`reason`, `details`, `file`: the page writes the file's path as its name before it sends); `screenshots`, up to three
the person added, each `{type, data}` (`image/png`, `image/jpeg` or `image/webp`, its bytes in standard base64 with
no `data:` prefix), passed on as they came; the page keeps them to 4 MiB together decoded, re-encoding each to fit a third
of it. The service adds where it comes from (`source`:
`viewer`, or `app` for the CAD app's page, whose requests are its MCP session's) and, unless the person left them out
(`include_context: false`), the release it runs (`version`), the platform and the agent app its telemetry counts the
asker's use under (`app`, none where it detects none), from its backend (`backend.Feedback.context`); and posts it to
the API's `/feedback` (`_state/services.py`) with a 10 s timeout, 30 s with screenshots. `GET /api/feedback`
answers what it adds, which the dialog shows before the person sends it. A field that is the service's to say
(`source`, `version`, `platform`, `app`, `schema`), and any the page does not send, is refused (400), as is a
screenshot of another type, a fourth, or one that is not base64; a screenshot over 4,376,352 bytes decoded, or a body
over 5,933,440 bytes, is 413 in the service's words, before anything is sent on: what one request on AWS can carry (6
MB), less the event's wrapping (64 KiB) and what the service adds (1 KiB), and of that the text at its longest (96
KiB) the rest as base64 (`MAX_BODY_BYTES`, `MAX_SCREENSHOT_BYTES`, the arithmetic beside them), so the API, held to
the same 6 MB, takes whatever a service sends on. Lengths are otherwise the API's to check. The page gets the API's answer as it came: `201 {"id"}`, `400
{"error"}`, `413`, `429` with its `Retry-After`, `503`; no answer at all is `502 {"error": "unreachable"}`. It is
sent whatever the telemetry setting says, since the person pressed Send, and nothing is kept: a report that did not
go is the page's to send again. A test points `CAD_API_URL` at a receiver of its own.

A page hears what changes on one WebSocket, its event socket (`GET /api/events` upgraded, **Wire format**), written on
the standard library (`_viewer/websocket.py`): the handshake, text frames whole or in parts, a ping answered and one
sent after 15 seconds of silence, a close answered with its own, a client's frames held to the RFC's mask and to the
socket's limits (a message of 1 MiB at most, a frame whole within ten seconds), each with the close code that says why.
It runs on the thread its connection was handed (`handler.py`'s, one of at most 256), as every request does, and holds
no lock another connection waits on: what it watches is its own subscription of the one watcher, and a page stuck
half-way through a frame holds up no other. It ends with the service (1001), and with the token it was opened under
(1008).

### Behind a reverse proxy

A page reaches the viewer on this computer. Where someone puts a reverse proxy in front of it, the proxy must pass the
event socket's upgrade on, or every page says the viewer is away. With nginx:

```nginx
location / {
    proxy_pass http://127.0.0.1:<port>;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header X-Forwarded-Host $host;
    proxy_read_timeout 1h;
}
```

The request keeps the `Host` the proxy asks with (nginx's default: the address it passes to), which a viewer bound to
loopback holds to a local name (the DNS-rebinding defense, `host_is_allowed`); `X-Forwarded-Host` is the name the page
asked for, which the socket's own check of a browser's `Origin` (**Wire format**) takes in its place (the first of the
list). A proxy closes a connection idle past its read timeout (nginx's is 60 s): the viewer's ping each 15 seconds and
the page's keepalive every four minutes keep it from looking idle, and a page whose socket is closed all the same
connects again with its cursor, so nothing is missed. No page polls while it waits.
