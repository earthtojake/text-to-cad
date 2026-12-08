# Testing

How to add or change a test, a runner under `scripts/test/` or a job in `.github/workflows/test.yml`,
and what to do when a run is red. The command for each kind of change is in
[AGENTS.md](../../AGENTS.md#checks); the runners' options are in
[`scripts/README.md`](../../scripts/README.md).

- [The rules](#the-rules)
- [Adding a test](#adding-a-test)
- [Adding a CI job](#adding-a-ci-job)
- [CI](#ci): [the jobs](#the-jobs), [a full run](#a-full-run), [the release tier](#the-release-tier),
  [shards](#shards), [a tree is tested once](#a-tree-is-tested-once), [the gate](#the-gate),
  [timeouts](#timeouts)
- [When a run is red](#when-a-run-is-red)
- [Other ways to test](#other-ways-to-test)
- [Performance changes](#performance-changes)

## The rules

AGENTS.md states the four that hold everywhere. Here is what each means, why, and what holds it, with
two it leaves out.

1. **Every test runs in CI.** A runner under `scripts/test/` collects each test file, a `test.yml` job
   calls each runner, and a collector that finds nothing fails: a test no job runs is dead.
   (`tests/python/global/test_ci_workspace_selection.py`)
2. **Tests are self-contained.** What `models/` builds is generated and absent in CI, so a test that
   reads it fails on a fresh clone or passes only on what a developer built earlier. Nor does a test
   build in your own workers. (`tests/python/global/test_tests_are_self_contained.py`, and the runner:
   step 3 below) A policy test may read a source file tracked there, which every clone has:
   `test_skill_ab_tasks.py` holds the A/B bench's seeds to the sample boards they edit.
3. **The cheapest level, once.** A unit or jsdom test first; the CAD kernel, a worker, the viewer or a real
   browser only where the subject is geometry, a process or WebGL. A test protects a contract, a user
   flow or a fixed bug that no other test does.
4. **No flakes.** A test that passes on a re-run is a defect: fix its mechanism or delete it, and
   never retry, skip or tune it ([how](#when-a-run-is-red)).
5. **CI time is a budget.** A change that lengthens a job says what it costs and why in its pull
   request. Each `js-ui` job stays within 7 minutes.
6. **A test file has a time budget**: 120 seconds on Linux CI, 240 on Windows, where the same files
   take about twice as long. One that outgrows it is split by subject, because the suites run in
   shards and a shard cannot finish sooner than its slowest file. The runner names a file over its
   budget (`CAD_TEST_FILE_BUDGET`) after the summary, `OVER BUDGET`, and as a warning on the run. It
   never fails for it: a wall-clock bound that failed a run would be a flake.

## Adding a test

1. **Check that nothing covers it.** Test observable behaviour, not a private helper, source spelling
   or UI copy. A shared validator's cases are tested once; its callers get a wiring check, not a copy
   of its matrix. Assertions about one result share its setup: do not build the same geometry again
   for unrelated metadata, or repeat an existing integration case.

2. **Pick the level, and with it the place.** The runner that collects the folder runs the new file;
   most tests need no change to CI.

   | The subject | Level | Where the file goes | Job |
   | --- | --- | --- | --- |
   | A rule about the repository's own text, layout or wiring | policy test, standard library alone | `tests/python/global/test_*.py` | `static` |
   | The library, the server or the CAD app | unit; the kernel where geometry is the subject | `tests/python/packages/cad`, in the folder of the package it tests (`cli`, `viewer`, `mcp`, ...) | `packages (Linux)`, `packages (Windows)` |
   | A skill's pages against the code they document | unit | `tests/python/skills/<skill>/` | `skills`, or `static` (step 6) |
   | A tool run as a person has it installed | integration | `tests/python/packages/fea`, `kicad`, `blender` | `fea`, `kicad`, `blender` |
   | Shared JS logic, a React component | Node test or Vitest | beside the source, `*.test.*` | `js-core`, `js-ui (units)`, `js-web`, `js-mcp` |
   | What only WebGL in a real browser shows | browser spec | `packages/ui/src/**/*.browser.test.mjs` | `js-ui (browser)` |
   | The bundled viewer through the real backend | end to end | `tests/browser/viewer-e2e.mjs`, the one file there | `viewer-e2e` |
   | The version feed, the telemetry receiver | Node test | `apps/api/src/*.test.mjs` | `static` |
   | The API's Worker entry | Vitest in workerd | `apps/api/test/*.test.mjs` | `api` |
   | The share service | Node test | `apps/share/src/*.test.mjs` | `static` |
   | The hosted service | Vitest in workerd | `apps/hosted/test/*.test.ts` | `hosted` |
   | The hosted service on AWS | unit, over stand-ins for S3 and DynamoDB | `tests/python/hosted/test_aws_*.py` | `hosted` |

   `test_ci_workspace_selection.py` lists the names and extensions each runner collects, and fails a
   test file that none does.

3. **Make it self-contained.** Build the smallest fixture in a fresh temporary folder
   (`temporary_directory` in `tests/python/support/tmp_root.py`, whose cleanup waits out Windows'
   sharing violations; the system's temporary folder is fine too), or commit a tiny one beside the
   tests: a CAD or mesh file only when no test can make it, and then listed in
   `tests/python/global/test_no_cad_assets_tracked.py`.

   The runner gives each test file record, state, cache and `cad` command folders of its own. It starts a
   viewer there only for a file that uses the viewer fixture (`tests/python/support/viewer_service.py`,
   imported by name), and when the file ends it stops whatever runs there and retires every worker its builds
   left. It fails the run, naming the test, when the run adds an entry to your own library, or writes a record
   or an installation record in your own state folder, or your `cad` command. A test that needs a viewer to
   itself (a cold start, a port) calls `viewer_service.isolate(unittest.addModuleCleanup)` in `setUpModule`,
   or sets `CAD_RUNTIME_DIR` with `CAD_STATE_DIR` and `CAD_CACHE_DIR` beside it, registers an installation
   there and starts the viewer (`register` and `start`, which `watched` also calls). A test that builds in a
   real worker sets `CAD_RUNTIME_DIR` to a folder of its own and retires its workers at its end
   (`WorkerCase` in `tests/python/packages/cad/engine/test_worker_channel.py`), so that the file run directly
   never builds in your own workers. Stop what a test starts and remove what it writes.

   A test that runs `cad plugin install` (by either name) or the install script gives it a computer
   of its own: a temporary home and stand-in programs on PATH for the agent apps' CLIs, git, uv and
   `cad` (`tests/python/support/agent_apps.py`: `AgentApps`, and `PluginRuns` for the command). The
   runner's folders are not enough: the command works in the home folder, and in yours it installs
   the plugin into the real apps on your computer.

4. **Count its cost.** A worker's first build pays about 2.6 s importing the CAD kernel, and every
   subprocess an interpreter's start. Build a fixture the tests only read once for the class and copy
   it in; build in-process (`daemon=False`) where the subject is not the worker; start a subprocess
   only where the subject is the process; pin a non-deterministic property directly and run the case
   once, since repeating it is not coverage. `scripts/test/test-python.sh --print-weights <paths>`
   prints what each slow file costs.

5. **Write it for every platform it runs on.** The packages' suites run on Windows too, and before a
   release on Python 3.11, the packages' floor, to whose grammar
   `tests/python/global/test_python_floor_syntax.py` holds every test file. Most Windows
   failures are a pull request's own new test, not the code under test: build paths with `pathlib` or
   `os.path`, never a POSIX literal; compare text read from a file or a process with its line endings
   normalised; start a command through the interpreter or the resolved executable, never a bare name
   that is a `.cmd` shim on Windows; expect a platform's own wording in an error message. CI runs the
   package test files a change touches before the suite ([shards](#shards)), so such a break reports
   in a minute or two.

6. **Wire it only where the selector cannot see it.** The selector
   (`scripts/github-workflows/select_checks.py`) knows components, not tests: a new file in a suite's
   folder runs with that suite, whatever it imports. Edit it only for:

   - a test that reads another component's file (a fixture one language writes and another asserts is
     current; a skill's pages): a rule names that path and the test or suite, as `skills/fea` selects
     the fea skill's suite;
   - a policy test that needs the CAD kernel or the built runtime: list it in `HEAVY_POLICY`, and it
     runs in `skills`. Every other one runs in `static` with nothing installed, where it fails if it
     needs more, and never catches `ImportError` to skip: it would pass having tested nothing;
   - a skill's suite that needs nothing installed: list its folder in `LIGHT_SKILL_TESTS`, and it
     runs in `static`, not `skills`;
   - a file at a kind of path no rule names: every tracked path matches a rule
     (`test_ci_workspace_selection.py`).

## Adding a CI job

A test joins an existing job unless it cannot run there. A job of its own is for tests that need
what no other job has:

- another operating system (`packages (Windows)`);
- another toolchain or environment, installed as a person has it (`fea`, `kicad`, `blender`);
- another interpreter (`packages (Python 3.11 floor)`);
- the built artifact in place of the source (`packaging`, `viewer-e2e`, the installer rehearsals).

Splitting a job that has outgrown its time is the other reason: shards of one suite, not a new kind
of job. Wanting a name of its own in the checks list is not one.

A new job:

- has `needs: changes` and one `if:` on one selector flag, and no step that reads a flag, so it runs
  whole or is skipped. A new flag goes in the selector's `FLAGS`, in a rule, and in the `changes`
  job's `outputs`;
- calls every runner it adds (`scripts/test/test-*.sh`), which gets a selector rule and, in
  `test_ci_workspace_selection.py`, the pattern of the files it collects;
- installs only what its tests need, through `.github/actions/setup-deps`: npm workspaces by name,
  the development environment from `uv.lock`, the Playwright browsers on request, system packages by
  its `apt` input (no `apt-get` in the workflow). A job that reads the packaged runtime builds it
  itself, as `packaging` and `viewer-e2e` do: an artifact would put it behind a bundle job for longer
  than the bundle takes;
- has a timeout of about twice its slowest run ([timeouts](#timeouts)), and one on every setup step;
- asks for no permission that `Publish Release` does not grant its call of `test.yml`;
- is in `CI`'s `needs`;
- says in its pull request what it costs each run and which tier it belongs to
  ([the release tier](#the-release-tier)).

`test_ci_workspace_selection.py` holds the flag, the runner and its files, `apt-get`, the presence
of each timeout, the permissions and `needs`, by what must stay true and not by the workflow's
layout: a job is renamed, split or retimed without an edit there.

## CI

`test.yml` runs one job per concern, each whole on its one selector flag or skipped, so a green job
ran all of itself. Its first job, `Changed paths`, puts every path the change touches (added,
modified or deleted, against the target branch as it is now) through
`scripts/github-workflows/select_checks.py`, a short table of components: the directories whose
change a job or a suite has to see. A path selects the union of the rules it matches. Selection is by
path, never by what a file says: a comment in a module selects what the module's code would. Ask the
selector what a change runs:

```bash
python3 scripts/github-workflows/select_checks.py --paths packages/cad/src/cad/results.py
```

### The jobs

The tiers: `static` runs on every change, with nothing installed but Python and Node. A unit job
tests one package or app. A platform job tests what differs by operating system: paths, locks,
subprocesses, line endings, the C library. An integration job tests a third-party tool installed as
a person has it, the wheels as they ship, or the bundled viewer through the real backend. The release
tier runs on a full run. The gate is the one required check.

In the table, the packages are `packages/cad`, `packages/aliases` and `scripts/bundle`, and the UI is
`packages/ui`.

| Tier | Job | Runs on a change to | What it runs |
| --- | --- | --- | --- |
| static | `static` | anything | The version check (on a pull request, [what merging it releases](releases.md#shipping-a-release)), the tracked tree's rules, the light contracts (every policy test not in the selector's `HEAVY_POLICY`, and the `render` and `sendcutsend` skill suites), the API's handler's tests and the share service's |
| unit | `packages (Linux I/2)` | the packages; a file under their suites | The library's, the engine's, the viewer service's and the CAD app's suites (no display: the stills are drawn in software), or the files of them the change selected |
| unit | `skills` | the packages; `skills/fea`; a heavy policy test or skill suite | The policy tests and skill suites that load the CAD kernel or the built runtime |
| unit | `js-core` | `packages/core`, which starts a full run; `apps/docs` (the dependency check walks it); the board's and the schematic's renderer fixtures and their writer | `@cad/core`'s units, the KiCad reader's goldens current (`scripts/generated/kicad-goldens.mjs --check`), the dependency and kit-boundary checks |
| unit | `js-ui (units)`, `js-ui (browser)` | the UI | The checks, the type check, the Node tests and Vitest; the browser specs, one at a time because each renders WebGL in software |
| unit | `js-web` | the UI; `apps/web` and what its Markdown links to | The viewer client's type check and units |
| unit | `js-mcp` | the UI; `apps/mcp` | The CAD app's type check, units and one-file build |
| unit | `hosted` | `apps/hosted`; the share service's table of names, which its names are held to, and its Worker, whose zips its zips are held to | The hosted service's type check, and its Vitest suite in workerd with every binding local and in memory; its machine's runner's tests; the service on AWS's storage, routes and function package, over stand-ins for S3 and DynamoDB |
| unit | `api` | `apps/api` | The API Worker's entry, its Vitest suite in workerd with every binding local and in memory |
| unit | `docs` | `apps/docs`; `docs/install.md` and `docs/migrations`, which the site shows as they are; `scripts/brand`; the one-line installers, which the site serves | Lint, the Next build, which resolves every link of the documentation, icon verification |
| platform | `packages (Windows I/3)` | as `packages (Linux)` | The same suites on Windows |
| integration | `fea` | the packages; its suite | `test-fea.sh`, with netgen and CalculiX installed (the lock's `fea` group) |
| integration | `fea (Windows smoke)` | as `fea`, on its flag | One solve of the fea suite through the command on Windows, with the cad-ccx wheel for that platform: about 2 minutes a run, most of it installing |
| integration | `kicad` | the packages; its suite | `test-kicad.sh`, in the environment of `cad[kicad]`, the page's KiCad reader run by Node and held to KiCad's netlist |
| integration | `blender` | the packages; its suite | `test-blender.sh`, in the environment `cad run` makes for bpy; a test that skips there fails the run |
| integration | `libcad (<part>)` | whatever runs `libcad`, `packaging`, `viewer-e2e`, the installers' rehearsals or a job that installs cad (the packages' suites on both systems, the floor's, `fea` on both, `blender`, `kicad`, `skills`, `routing (macOS)`) | What libcad makes for the run, once, each part on a runner of its own and uploaded: `modules`, its WebAssembly module (`libcad-wasm`), from OCCT for WebAssembly restored from the cache its key names (`packages/libcad/scripts/wasm-key.sh`: Emscripten's release, the OCCT tag libcad's `VERSION` names, `occt.sh` and `occt-config.sh`), built when the cache has none (15 to 30 minutes on four cores), then the core's link (about a minute); and its native library for each system a job takes it on, `linux-x86_64` (linked in the `manylinux_2_28` image, as the published wheel's is), `macos-arm64` and `windows-amd64` (`libcad-library-<target>`, `.github/actions/libcad-native`), from OCCT built natively restored from the cache its pins key, built and saved when that is cold (18 to 36 minutes). Every job that builds the viewer's page or a wheel takes the module through `.github/actions/libcad-wasm` (which builds it where a run holds none, as a dispatch of a called workflow alone, Publish Release when the tree was tested already, and the share service's deploy do) and builds the page under `CAD_VIEWCORE=required`, which fails without it (the page's build keeps a copy, which the share service deploys, the browser gates' share service serves and cad's runtime carries for the viewer to serve) |
| integration | `libcad` | `packages/libcad`, `tests/python/packages/libcad/`; the engine code the core follows (`mesh.py`, `mesh_format.py`, `document.py`, `mechanism.py`, `kernel/bounds.py`, `step_style.py`, `export/`) | `test-libcad.sh`: the run's module, the core's native build on the wheel's kernel, and cad's wheel for Linux with the run's library and module in it, and fixture models the engine builds, as `.xbf` and as STEP, read by all of them: the wheel installed fresh and the core's unit tests run on the library it installed, the native build held to the engine byte for byte, exports too, the module and the package's library to the native build |
| integration | `packaging` | what ships in a wheel (the packages, the UI, `apps/web`, `apps/mcp`); the scripts that build and check it | The bundle from clean, its layout, the distributions built and held as a release builds its own (`scripts/release/distributions.sh`, with the one library this run links laid out as a release's platform is: cad's wheel for Linux with libcad's library, its texts and its sources' digest in it and the page's module once, in the page's build; a wheel from cad's source alone refused; the aliases' wheels and sdists) and the installed commands, the installed pair serving the page's module |
| integration | `viewer-e2e` | the packages; the UI; `apps/web`; `tests/browser` | The bundle's viewer through the real backend: the launch smoke test, then the format gate (a kernel document drawn from what its reader made, read from the viewer's store alone, in this browser and another, no file asked for and nothing opened in the page's core, a pick measured and its STEP downloaded there from the viewer alike; a mesh file's other mesh kinds downloaded from the viewer), the camera and prompt gates in Chromium, and the kicad gate (a board and a schematic plotted in the page from the files the engine lists, plotted again when a sibling is saved; no page of the suite may ask for a plot), and the live gate (the engine stopped under an open page: the model stays drawn and turns, the navbar says "Not live", Copy link says in one line beside the menu that it needs CAD, and the engine started again makes the page live by itself); and a DXF, its drawing made by the viewer and read from its store (no file asked for, nothing opened in the page's core) and held in the page with no engine at all (the renderers' harness, `openLocalDocument`), and the failures gate (the page's own reader's failures over files held in the page, the same harness; an engine document's reader refusing a damaged file, and a later version's pieces not arriving) |
| release | `packages (Python 3.11 floor I/2)`, `install (Linux)`, `install (Windows)`, `real install`, `update rehearsal (<system> I/2)` | a full run; a change to the thing itself | [The release tier](#the-release-tier) |
| gate | `CI` | anything | [The one required check](#the-gate) |

What the table leaves out:

- A test file runs itself; anything else in a suite's folder (a helper, a fixture) runs the suite. A
  suite with a job of its own (`fea`, `kicad`, `blender`) is that job's alone.
- A runner under `scripts/test/` runs what it feeds.
- A change to `packages/libcad` runs what a change to the packages does, beside the `libcad` job: cad carries it,
  reads every kernel file through its library, and the page reads every model with its module. Its suite
  (`tests/python/packages/libcad/`) and `test-libcad.sh` are that job's alone.
- Prose and metadata run `static` alone: root prose, `docs/`, the plugin manifests and configs,
  `skills/` but for `skills/fea`, the release scripts and workflows, `apps/share`, `models/`, and
  Markdown under `packages/` and `apps/`. The exceptions are what ships in a wheel
  (`packages/cad/README.md`, its `LICENSE` and the aliases' READMEs: `packaging`) and `apps/web`'s
  Markdown, whose links its tests resolve (`js-web`).
- `scripts/test/test.sh` is not what CI runs. It chains `test-js.sh`, `test-api.sh`, `test-api-worker.sh`, `test-share.sh`, `test-hosted.sh`,
  `test-python.sh` and `test-global.sh` on one machine, and leaves out the suites with a job of their own, the docs
  checks, `packaging`, `viewer-e2e` and the release tier.

### A full run

A full run is every job on every suite. A manual dispatch, `Publish Release`'s call and the nightly
schedule start one. So does a change to `VERSION` (a release is tested whole), `package.json`,
`package-lock.json`, the root `pyproject.toml`, `uv.lock`, `packages/core`, `scripts/build`,
`tests/python/support`, `test.yml`, `.github/actions`, the selector, `tested_tree.py`, the gate,
`scripts/test/common.sh` or `scripts/test/unittest_files.py`. So does a path no rule names, and
`test_ci_workspace_selection.py` fails until one does.

### The release tier

It runs on a full run, so before a release ships (a pull request that changes `VERSION` runs every
job) and not on every push. The nightly run, on `main`, is the tier for whatever merged without a
release; it runs nothing when a run already tested `main`'s tree in full.

A job belongs there when both hold: it rarely catches what a per-push job does not, and catching it
before a release ships is soon enough. A job moves into the tier, or out of it, with that argument in
its pull request. The tier holds:

- **`packages (Python 3.11 floor)`** (`test-floor.sh`): a third run of the suites the packages jobs
  run on the Python the server's installations use. It guards one rare kind of break, a call the
  floor's standard library lacks, which parses there and fails only when it runs. Whole it took 11 to
  17 minutes, so it is always two shards. A change to `test-floor.sh` runs it too.
- **The installer rehearsals** (`install-linux.yml`, `install-windows.yml`): the one-line installers
  on a fresh machine, against this tree's wheel, whose `cad plugin install` they hand over to.
  Dispatched with `published` (`gh workflow run install-linux.yml -f published=true`), they run
  against the release people install today.
- **The real install** (`real-install.yml`, `scripts/test/real-install.py`): the install script, and
  through it this tree's `cad plugin install`, against the real `claude`, `codex` and `gemini` on
  Windows, macOS and Linux, each on a private computer, with cad from this tree's wheel and the plugin
  from this tree's `latest` copy: an install, the script again, and a migration from the state
  0.11.10's installer left. It is the one test of what cad does in agent apps on Windows, where the
  unit tests of its table of apps (`tests/python/packages/cad/plugin/`, stand-in programs) are
  skipped. It cannot test the desktop apps (they need a person) or GitHub's `latest`
  branch, which before a release is the last release's. About 10 minutes a system.
- **The update rehearsal** (`scripts/test/rehearse-update.py`): the one test of the move every
  computer makes, unattended or by the install command, on Linux, macOS and Windows. On private
  computers it installs the real releases 0.11.11, 0.11.0 and 0.10.4 from PyPI (and 0.10.0, on
  Windows) and brings each to this tree's build by the route it takes (where the new server runs the
  install command once, that command hands the apps to the cad it installed); then cad's own update
  in place with uv, by the hourly check once no page is in view and no command runs, by the viewer's
  button or by a typed `cad update` (PyPI reachable or not), to a new major version as to any release,
  beside a build worker that has loaded the core's library, one file with the tool's linked from uv's
  cache (the computers made on the cache's volume, where uv links), never against a person's own pin, nor with
  automatic updates off; back by itself from a
  release whose server does not start, and then held back; untouched by a release uv cannot install;
  through a file held open and an upgrade stopped past its `RECORD`, which the worker repairs; with `cad`
  called every 50 ms (on Windows every failure inside the switch, fast, never a cad half replaced), after
  its worker was stopped midway, and from the real 0.11.22's own update in place (the hop most computers
  make into this release) and 0.11.18's; after an update, the new
  server's one `cad plugin install`, read from cad's record of it; and the install command repairing a
  cad that does not start while a process runs from its environment.
  One more route starts on the real 0.11.13 (`plugin-update`, on shard 1/2 of each system): its own
  `cad plugin update` runs this tree's install command, which finds no `cad plugin install` there and
  has the newest release's do the work (`uv tool run ... cad@latest plugin install`: this tree's), then
  turns the switch on by 0.11.13's own command. `--help` lists the routes.

The last three start on one selector flag, `installer`: a change under `scripts/install`, to the
three workflows, to the two scripts or `scripts/test/real_computer.py`, or to a server module the
update rehearsal runs, among them what the install command hands the apps to (`_cli/plugin.py`,
`_update/plugin_catch_up.py`, `plugin/`; the selector's rule lists them).

Both scripts run locally, with uv and the network: one route as
`scripts/test/rehearse-update.py store-only`, and `scripts/test/real-install.py --wheels <dir>`
against the programs on your PATH, never your own configuration of them. `<dir>` holds this tree's
wheels: `CAD_KEEP_WHEEL=1 CAD_WHEEL_OUT_DIR=<dir> scripts/release/check-wheel-contents.sh`, after
`scripts/bundle/bundle.sh`.

### Shards

Run whole, the packages' suites are split over two jobs on Linux and three on Windows (the selector's
`SHARDS`), each taking its share of every suite (`CAD_TEST_SHARD=I/N`, which any
`run_python_unittest` honours). A narrowed selection runs in one job.

Shard 1 of each platform also runs the type check (once a platform, because the checker reads the
`win32` branches on Windows alone) and, before the suite, the package test files the change itself
touches, so that a break in a pull request's own test reports in a minute or two. Up to six files:
more would be much of the suite run twice.

### A tree is tested once

Every run records the tree it tested as an artifact, `tested-<tree>-<scope>`, where `scope` is `full`
or a digest of the selection. A push to `main` whose tree a successful run of this repository (never
a fork's) already tested with the same selection, or in full, runs `static` and nothing else: `main`
merges only up-to-date branches, so that is every ordinary merge. `Publish Release` ships a release
commit without testing it again when a run tested its tree in full
(`scripts/github-workflows/tested_tree.py`).

### The gate

`main` requires one check, `CI` (`scripts/github-workflows/ci_gate.py`). It needs every other job
and runs whatever became of them. A job passes by succeeding or by being skipped for its flag. The
run fails when `Changed paths` did not succeed (every job it gates was then skipped having tested
nothing, which GitHub counts as passing), when a job failed, and when one was cancelled, which is
also what a job that ran out its timeout reports.

One cancelled run passes: a pull request's run that a newer push superseded. Its commit is no longer
the head, so its check gates nothing. That pass stays on the superseded commit: a branch force-pushed
back to exactly that commit shows it until the new run's `CI` reports, so wait for the new run there.
A merge that slipped through is still tested, by the push's run and by `Publish Release` before a
release ships.

Because nothing else is required, a job is added, renamed, split or sharded with no change to branch
protection, and no job can fail without stopping a merge. What that asks of a reviewer is in
[Repository settings](releases.md#repository-settings).

### libcad's library

cad carries libcad, the core every kernel file is read with, and what the engine reads of an `.xbf` or a STEP is
its native library's, so a job without it fails at its first read, in one line naming the script that builds it.
Locally, cad's loader (`cad._libcad`) in the checkout's environment loads what
`packages/libcad/scripts/library.sh` built into `packages/libcad/dist/`
([its README](../../packages/libcad/README.md#building-and-checking)). In CI, every job that installs this tree's
Python packages or wheels, or rehearses an install of them, takes the library first, through
`.github/actions/libcad-native` (a policy test holds it; `static` installs nothing), the one way any workflow gets
it: the run's for the job's system, which `libcad (<part>)` links once a system, or, in a workflow that may run
alone (a rehearsal dispatched by hand, Publish Release when the tree was tested already), linked in the job. The
action links it as each published wheel of cad's is linked: OCCT built natively and statically, restored from the cache every
workflow keys alike (`libcad-native-<wheel tag>-<OCCT tag>-<the build scripts' hash>`) and built and saved where
that is cold, then `library.sh` and `tools/wheelcheck.py library`; on Linux in the `manylinux_2_28` image of the
machine's architecture (with docker), so the library needs glibc 2.28 and loads in any image a job installs into (the
installer rehearsal's slim Debian among them). Where wheels are installed, the library is in cad's:
`check-wheel-contents.sh` builds cad's wheel for the machine with the library and the module from `dist/`
(`scripts/release/wheel_contents.py build`) and holds it, `test-installed.sh` installs the one for its system, and
the rehearsals carry it as it is (`real_computer.publish`; `tests/python/support/machine.py` writes the core's files
into the cad wheel it writes); on macOS and Windows a rehearsal builds cad's wheel for its own system first, with
the bundle the Linux job built.

The page's module is libcad's, built by `packages/libcad/scripts/core.sh` (locally in one command,
`packages/libcad/scripts/wasm.sh`: [its README](../../packages/libcad/README.md#building-and-checking)), and the viewer's build writes it beside
its page (`apps/web/scripts/libcadAssets.mjs`: `libcad/`, the page's manifest, the module by its digest's name,
the notice and OCCT's licence texts). The viewer serves it from its build as static files, the module as immutable,
as the share service's deploy and the dev server
do; the bundled runtime keeps it (`scripts/bundle/pages.sh`). Before the module is built, the page's
request for it is a 404 and the page says it cannot read models. `check-wheel-contents.sh` fails a cad wheel
whose page lacks the module its manifest names or the texts, whose module is not the tree's build of it, that
carries a second copy of it, lacks the tree's sources' digest, or carries another platform's library;
`test-installed.sh` fetches the manifest and the module from the installed server and through the CAD app's tunnel.

Which caches a run finds is GitHub's to scope (by branch: a pull request's run reads its merge ref's, its base
branch's and the default branch's, and saves to its merge ref), so a run may start cold: then `libcad (<part>)`
pays the builds, a pull request's first run and not its next. `main`'s are filled by the runs there that build them:
`cad wheels` on a push that touches libcad, which keys OCCT's builds the same way, and a Test run that runs
`libcad (<part>)`.

### Timeouts

Every job has a timeout of about twice its slowest observed run, and every setup step one of its
own, so a stalled mirror fails in minutes instead of running out its job. The blender and KiCad
suites fetch their environments as they run and the rehearsals are installs: their jobs' timeouts
bound those. `setup-deps` installs a system package only when the image lacks it; its apt gives up on
a connection that says nothing for 30 seconds and, where the runner cannot resolve Ubuntu's mirrors,
reads mirrors named elsewhere.

Within a Python suite, a test file still running after 10 minutes prints every thread's stack and
fails by name, the run starts no further file or suite (`--keep-going` included), and a line a minute
names the files still running. So a job that runs Python test files has a timeout of at least its
slowest run and 11 minutes: the guard fires before the job's timeout does.

### cad's wheels

`cad wheels` (`.github/workflows/wheels.yml`) builds cad's wheel for each of the five platforms it ships on, each
with libcad's core in it, and publishes nothing ([Releases](releases.md#the-core-in-cads-wheels)). It is a workflow
of its own, outside `Test` and its gate: a push to any branch, or a pull request into `main`, that touches
`packages/libcad`, cad's loader (`cad/_libcad`), `packages/cad/setup.py` or `pyproject.toml`,
`scripts/release/wheel_contents.py`, `tests/python/packages/libcad/`, the workflow or the core's actions runs it, and so does a manual run (a pull request from a branch of this
repository is tested by its push's run). `main` does not require it: read its result before merging a change
to the core or to how cad's wheels are built. Its jobs:

- **Fixtures**: the fixture models built by this checkout's engine, each as `.xbf` and STEP
  (`packages/libcad/tools/fixtures.sh`), for the platforms that have no engine.
- **Library**, per target, by `.github/actions/libcad-native`, the action every workflow links it with: OCCT built
  natively and statically (`occt-native.sh`, cached by the target's tag, OCCT's tag and `occt-native.sh` and
  `occt-config.sh`: 18 to 36 minutes cold, Windows the longest), the library linked (`library.sh`, zlib compiled in),
  then `tools/wheelcheck.py library`: the ABI's functions exported and no other symbol, and nothing needed but the
  system's own libraries (no C++ runtime, X11, OpenGL or fonts). Linux x86_64 and aarch64 build in the
  `manylinux_2_28` image of their architecture, macOS arm64 and x86_64 for 11.0 (the library ad-hoc signed), Windows
  amd64 with MSYS2's MinGW-w64 (UCRT64), every runtime static.
- **Wheel**, per target, on the runner itself: cad's wheel (`scripts/release/wheel_contents.py build`, tagged for
  the target), checked (`tools/wheelcheck.py wheel`: the library by its SHA-256, the texts, no copy of the page's
  module in `cad/_libcad`, the sources' digest, no libcad required, `auditwheel show` agreeing on Linux), installed
  alone into a fresh environment of the platform's Python, the core's unit tests run on the library it installed with the Linux-made fixtures
  (`CAD_OCCT_FIXTURES`), and its answers to every fixture written (`tools/smoke.py`); then installed with what it
  requires into another, and `cad --version`, the loader, `cad doctor` and `cad inspect` of a fixture run from it
  (`tools/wheelcheck.py install`), the very check `Publish Release` holds each platform's wheel to before the
  upload.
- **Compare and report**: every target's answers held to Linux x86_64's (`tools/wheelcheck.py compare`) by the
  bars the modules are held to (`tools/compare.py`): an `.xbf`'s structure, keys, names and element tables equal,
  meshes and numbers within the parity bar; a STEP's with `--libm`, its structure exact and a part's shape bytes a
  last bit apart counted, not failed, since each platform's C maths library rounds OCCT's STEP transfer its own way;
  a STEP export byte for byte, or the same text with every number within 1e-12 of Linux's (`STEP_APART`: macOS x86_64
  writes a coordinate of 1e-14 mm a last bit apart).
  The largest relative difference of any number held at the same place is reported beside the verdict. The five
  wheels are counted and uploaded as `cad-wheels`, and the run's summary lists each wheel, its size, its library's
  size and needs, and its comparison.

## When a run is red

Read the failing job, not the run: `CI` names the jobs that failed, and each job ran only itself.

- **A test failed.** Most failures are defects in the change. Reproduce it with the runner the job
  ran (for a package test, `scripts/test/test-python.sh <the test file>`, which needs no display), fix the change, and never skip the test.
- **A file hung.** The log has `hung:` naming the file, with every thread's stack as it hung: the
  stack says where it waits. `RUN CUT SHORT` says how many files never started.
- **A job timed out with nothing said.** Its last `still running:` line names the files that were
  running.
- **An install step timed out.** A mirror stalled. That is the one failure a re-run answers.
- **`viewer-e2e` failed.** The run's artifact `viewer-browser-diagnostics`, kept three days, holds
  bounded renderer-state JSON for each gate; capture timing is in the job log. Review screenshots are
  `scripts/test/test-viewer-browser.sh --out <dir>`, on your machine.
- **It passes on a re-run.** A flake (rule 4). Classify it first: a real bug, a retired behaviour or a
  platform problem. Then fix the mechanism: wait on the event that says the thing happened, not on a
  clock; give the test a viewer and folders of its own; assert a condition, not an elapsed time. A
  negative assertion behind a sleep ("it did not exit") is worse than none, because a slow runner only
  ever makes it pass. Where a deterministic unit test already pins the property, delete the racy
  end-to-end copy.

## Other ways to test

**The type check.** Pyrefly's
[basic preset](https://pyrefly.org/en/docs/configuration/#preset-basic) over the package's own `src`
(`[tool.pyrefly]` in `packages/cad/pyproject.toml`; the version is pinned in the root
`pyproject.toml`'s `dev` group): a limited set of diagnostics, not a full type check. Tests, scripts
and skills are outside it. Shard 1 of the packages' jobs runs it on each platform.

```sh
uv run pyrefly check --config packages/cad/pyproject.toml
```

**In an agent app.** Claude Code, Codex and Cursor are tested by hand before a change to the plugin,
the skills, the server or the CAD app ships:
[Test In Agent Apps](../../CONTRIBUTING.md#test-in-agent-apps).

**Browser specs on your machine.** The UI's browser specs run `UI_BROWSER_TEST_CONCURRENCY` files at
a time: 4 by default, and 1 in CI, where Linux renders their WebGL in software and several at once
saturate the runner. `CAD_TEST_SWIFTSHADER=1` makes a macOS run use that same software renderer, to
reproduce a failure only CI shows.

**Manual models.** Reusable edge cases and debugging models are kept in `models/tests/`, each with
how to reproduce it ([its README](../../models/tests/README.md)); despite its name, no test reads
that folder. For manual skill prompts and model review, make a scratch model where
[models/README.md](../../models/README.md) puts a new one, and start your agent with the repository
as its working directory. Review media such as snapshot PNGs are not model files: render them under
`/tmp` and attach them to the pull request. `.gitignore` keeps them out of `models/`.

**The release pipeline** is rehearsed on `build-test`:
[Rehearsing on `build-test`](releases.md#rehearsing-on-build-test). Which of its steps a pull request runs, and
which only a rehearsal does: [What a pull request proves of a release](releases.md#what-a-pull-request-proves-of-a-release).

## Performance changes

A change to the engine's memo, body retention, build closure, meshing or serving opens its pull
request with a before/after timing table, `main` against the branch, on representative models,
covering at least a leaf edit, a parent-only edit, a revert and a no-op. The table names any slowdown
as a regression, and a regression merges only with the repository owner's explicit approval: a cost
is approved as a trade-off, not found later deep in a description. A change that removes a cache or a
performance mechanism first lists what it made faster.

The numbers come from one batch, measured once every change that moves them is in the branch: on one
machine with nothing else building, `main` and the branch side by side on the same models, each with a
runtime folder of its own (`CAD_RUNTIME_DIR`), cold and warm. They are timed by hand: each build's own line
says its seconds, the bodies it ran and replayed and its memo's hits and misses. Nothing measured is
committed.

Two mechanisms ask for more:

- **The memo** ([Body retention](../design/body-retention.md)).
  A change to it runs its pressure tests first: `tests/python/packages/cad/engine/test_memo.py` and
  `test_bodies.py`.
- **Meshing** ([Mesh](../design/mesh.md): one tolerance, the
  mesher used as it is). A change to it opens its pull request with what it does to the faces left
  unmeshed and the triangle counts across the sample corpus, `main` against the branch.
  `tests/python/packages/cad/engine/test_mesh.py` asserts the contract on small fixtures.
