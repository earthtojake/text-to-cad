# Releases

How a release is made, what it may change, how it reaches a computer and how the install branches are
written. Read it before bumping `VERSION`, touching a release workflow or the install branches, or
deciding whether a change breaks anything. AGENTS.md has the short rules;
[Decisions](decisions.md) has the reasons behind install and update.

Merging a pull request that changes `VERSION` starts `Publish Release`, which uploads the release to
PyPI and only then moves the branches installers follow, so `VERSION`, the stamped versions, the Git
tag, the PyPI wheels and the GitHub Release all describe one commit. Every other pull request leaves
`VERSION` alone and keeps the stamps valid: `Test`'s `static` job checks them apart from the code
tests, so those still run when a stamp is wrong.

- **What a release may change**: [what it builds](#build-artifacts-live-in-the-wheel-never-in-git),
  [versions it cannot take](#versions-a-release-cannot-take),
  [which number it bumps](#which-number-a-release-bumps),
  [how it reaches a computer](#how-a-release-reaches-a-computer),
  [what must stay the same](#what-must-stay-the-same),
  [no version left behind](#no-version-left-behind),
  [before a higher major](#before-the-first-release-of-a-higher-major)
- **Making one**: [shipping](#shipping-a-release),
  [the OpenAI upload](#submitting-the-plugin-to-openai), [resuming](#resuming-and-republishing),
  [rehearsing](#rehearsing-on-build-test), [fallbacks](#local-and-manual-fallbacks),
  [the docs site](#redeploying-the-docs-site), [the core in cad's wheels](#the-core-in-cads-wheels)
- **What it stands on**: [the install branches](#the-install-branches),
  [the version feed](#the-version-feed), [repository settings](#repository-settings)

## Build artifacts live in the wheel, never in git

`main` is source. What the server serves that is not Python (the viewer client under
`cad/_static/viewer`, the CAD app page under `_static/mcp`) is gitignored and built by
`scripts/bundle/bundle.sh`: a committed bundle can drift from the source that claims to produce it.
What a release builds, and where it goes:

- **Four projects**: `cad`, a wheel for each of five platforms with libcad's core in it and no sdist
  ([The core in cad's wheels](#the-core-in-cads-wheels)), and its empty aliases `cad-server`, `cad-mcp` and
  `cadgen`, a wheel and an sdist each, which each require `cad` at the same release. To PyPI, where uv installs them from;
  `cad`'s are also attached to the GitHub Release, the provenance copy of what shipped.
- **The plugin alone**, onto the branches installers and stores follow
  ([The install branches](#the-install-branches)).
- **The plugin ZIP**, `cad-openai-plugin-<version>.zip`, to the GitHub Release
  ([Submitting the plugin to OpenAI](#submitting-the-plugin-to-openai)).
- **The pages' source maps**, to PostHog and the GitHub Release.
- **OCCT for WebAssembly**, `occt-wasm-<key>.tar.gz` with its `.sha256`, to the GitHub Release where no earlier
  release carries its key: a developer's `packages/libcad/scripts/wasm.sh` takes it rather than build it
  ([libcad](../../packages/libcad/README.md#building-and-checking)). No user gets it.
- **The docs site**, deployed from the release commit.

## Versions a release cannot take

The PyPI project `cad` was transferred to this project on 2026-10-31, and its previous owner had
published these versions: `0.8.0`, `0.8.1`, `0.8.2`, `0.8.3`, `0.8.4`, `0.8.5`, `0.9.0`, `0.9.1`, `0.9.5`, `0.9.6`, `0.9.7`, `0.9.8`, `0.9.9.1`, `0.9.9.3`, `1.0`, `1.0.1`, `1.0.2`, `1.0.3`, `1.0.4`, `1.1.1`, `1.1.2`.
PyPI never accepts a filename again, yanked or deleted or not, and `VERSION` is one number for every
distribution (`packages/libcad/VERSION` names OCCT's release the core is built on, and no distribution's version), so no release can carry any of them, nor 1.0.0: a trailing `.0` is insignificant to
PyPI. `scripts/release/unavailable-versions.txt` is the machine-checked list. `check-version.sh` and
`bump-version.sh` (which `Prepare Release` runs) refuse a `VERSION` on it, and
`tests/python/global/test_unavailable_versions.py` keeps this list identical to the file. So
`bump-version.sh major` from a version below 1.0, which computes 1.0.0, is refused: the first release
of that major is named as an exact version that is free.

Every file of those releases is yanked on PyPI, and must stay so: uv, which picks what cad's own
update installs, skips a yanked release, and nothing else keeps a computer from taking the previous
owner's 1.x for the newest release of ours.

## Which number a release bumps

Releases follow [Semantic Versioning](https://semver.org): `VERSION` is `MAJOR.MINOR.PATCH`, and the
part a release bumps says what it asks of the people who update to it. A breaking change bumps the
*breaking slot*: the major from 1.0 and, below 1.0, which the standard leaves to the project, the
minor. Nothing else declares a break, no flag in any config.

| | Below 1.0 (`0.y.z`) | From 1.0 (`x.y.z`) |
| --- | --- | --- |
| A breaking change | the minor: `0.11.4` to `0.12.0` | the major: `1.4.2` to `2.0.0` |
| An addition, or a deprecation (a rename that keeps the old name working) | the patch: `0.11.4` to `0.11.5` | the minor: `1.4.2` to `1.5.0` |
| A fix | the patch | the patch: `1.4.2` to `1.4.3` |

Choose the bump by what the release asks of people, not by its size. When in doubt, it is the
breaking slot. The release to 1.0 bumps the major.

**What breaks.** [Law 14](../design/laws.md#the-design-laws) ("Compatibility, by who pays
for a break") sorts what a release can change into four tiers and is the one statement of what
compatibility each keeps. This table says which slot a change in each tier takes. The list in
[What must stay the same](#what-must-stay-the-same) is outside every slot.

| Law 14's tier | Breaks nothing: the patch below 1.0, the minor or patch from 1.0 | Breaking: the breaking slot, with a migration guide |
| --- | --- | --- |
| 1. What an agent reads each session: the skills, the `cad` command's verbs and options, the CAD tools | an addition; a command or option replaced, its old spelling answering in one line with the new one | a command or option removed with nothing to name in its place |
| 2. The library's public imports | an addition; a rename or a move whose earlier spelling stays an alias of the same object, its interface unchanged (a deprecation, which bumps the minor from 1.0) | the alias's removal; a change to a name's contract (what it takes or returns), including a spelling kept by something that is not the same object with the same interface |
| 3. A person's data | a new form, with the previous shipped release's read and migrated on first touch | a release that cannot read what the previous shipped release wrote, or reads it as meaning something else |
| 4. Protocols where two releases meet while both run | an addition within a number; a new number whose newer side keeps answering the previous one | a new number whose newer side stops answering the previous one |

- **Tier 1, replaced, not kept.** A `cad` command or option the skills used is replaced, not kept: its
  old spelling runs nothing and answers in one line with the new one, from one table
  (`cad/_cli/__init__.py`'s `_hint`), and the change that replaces it says which releases' skills
  used it. Nothing another program calls (an installer, an earlier release's updater, an agent app's
  launch) is removed before its replacement ships. A person's own script that runs `cad` commands may then
  need an edit: the migration guide says what changed.
- **Tier 2 changes in two steps, and only the second breaks.** The rename keeps its alias, with a warning,
  for at least one minor release: the non-breaking slot, and no guide, since its warning names the new spelling and
  `cad._compat.aliases` pins the table. It is listed in a migration guide when a breaking release
  next writes one, at the latest the release that removes it, where it must be. The removal takes the
  breaking slot.
- **In tier 4 the number is the protocol's, not the release's.** A new one makes the release
  breaking only where the newer side stops answering the previous number, which the law decides case
  by case. The worker contract keeps no window, so a new worker contract always does.

**Migration guides.** A breaking change comes with a migration guide under `docs/migrations/`, which
says what to change. A release that does not bump the breaking slot breaks nothing, so it adds no
guide: `Test`'s version check refuses one there (`version_breaks_nothing` in
`scripts/release/release-tags.sh`). An existing guide may be corrected or extended in any release.

**Every release installs itself**, on every computer whose automatic updates are on: a patch, a
minor and a new major version alike ([Decisions](decisions.md#always-the-newest-release)). So a
release that bumps the breaking slot reaches everyone by itself, with its guide: below 1.0 a minor,
from 1.0 a major. The skills tell the person when cad is a version ahead of them. What the first 1.0
must still mind is in [Before the first release of a higher
major](#before-the-first-release-of-a-higher-major).

## How a release reaches a computer

- **cad updates itself, to the newest release.** A global install that uv made does, unless `cad update
  auto off`. Any `cad` process outside an agent's sandbox (a command, the viewer service, which repeats it
  every hour it stays up) that finds the last look at PyPI an hour old starts the hourly check in a process
  of its own, detached, and never waits on it; inside a sandbox nothing is started or said. Where PyPI
  names a newer release, the check begins the update; with automatic updates off it only notes the
  release, for the viewer's button and `cad update`. uv builds the newest release in its cache
  (`cad@latest`), and a worker of that release, which uv runs from there (an older release starts a
  newer one's worker by its entry, `auto_update.HELPER`, which every release keeps), waits, however
  long, until no page of the viewer is in view and no `cad` command runs (a lock every command holds
  shared while it runs, which the worker takes exclusively for the switch; nothing waits on a script's
  build workers), then stops the viewer and runs the person's own uv on the installed cad, `uv tool
  upgrade cad`, in place; on Windows after moving uv's `cad.exe` aside and stopping every process of
  the environment, since uv deletes the old files one by one with no rollback and a running process
  holds them. It checks that the new release runs and starts its server, goes back to the release
  before where it does not, and where no cad runs installs cad again whole (`uv tool install --force
  cad`). A person's ask (`cad update`, the viewer's button) does the same at once, waiting for no page
  (only for the `cad` commands running, which the switch would cut short). Only a cad `uv tool install` made updates itself:
  one pipx or pip installed is updated the way it was installed, and one pinned to a release by hand is
  left alone. Nothing installs an older release.
- **Nothing names a release or holds a major back.** cad's update, its install of itself where a
  computer has none (the plugin's server line and the bridge: `tool_install`, `uv tool install cad`),
  the install command and `cad plugin install` (the plugin from `latest`) all take the newest. What
  holds a release back is a yank on PyPI, for every one of them at once; what holds a computer back is
  the person's own pin, or a range of their own in uv's record of the install (one that only caps the
  major, as 0.11.18 and earlier wrote it, is replaced by the update that meets it).
- **The plugin follows cad.** Where `cad plugin update auto` is on (the install command turns it on
  as its last step) and cad is newer than the release the plugin is up to date for (the one a run of
  the global install keeps where every app it found went well), cad's server runs `cad plugin
  install` once, a minute or more after it starts, however cad got newer
  (`cad/_update/plugin_catch_up.py`). It is cad's own code, the table of apps of the release
  installed, and downloads no script. That run has 15 minutes and a hard stop a minute past them; a
  failed run, or one where any app failed, is tried again an hour or more later, at most three times
  for one release. One run goes at a time (a lock in the state folder); cad's own update does not wait
  for it. `cad update` itself never runs it.
- **A correction to an agent app's row needs a release.** The table of apps ships in cad
  (`cad/_plugin/apps.py`), so a fix reaches a computer when its cad updates, and a cad that
  does not update keeps its table while `latest` moves on. 0.11.12 and 0.11.13 carry no table: their
  `cad plugin update` downloads the hosted install command, which runs the newest release's `cad
  plugin install` from uv's cache.
- **PyPI says when**: a cad asks PyPI at most once an hour, so a release reaches it within the hour
  it is on PyPI, unless the project yanks it there. 0.11.12 to 0.11.18 read
  [the version feed](#the-version-feed) instead: an hour after, unless the project holds it back.
- **A plugin store** (Codex's directory, claude.ai's) updates the copy it installed. Its skills may
  be older than cad: a command they run that cad replaced answers with the new one (tier 1, below).
- **Releases 0.10.0 to 0.11.11** are carried over once by their own updater
  ([No version left behind](#no-version-left-behind)).

The mechanism, module by module, is the server README's
[cad's own update](../design/viewer-service.md#cads-own-update); the reasons are in
[Decisions](decisions.md).

## What must stay the same

Everything else may change in any release. These may not, because past releases, their skills and
the agents running them reach for them, and nothing shipped later can change what they reach for:

1. **`texttocad.dev/install.sh` and `www.texttocad.dev/install.ps1`, run with no options.** Past
   releases' skills and documents name them, and released cads download and run them: 0.11.12 and
   0.11.13 as their `cad plugin update`, typed and after an update, and the bridge. Two things they
   read of a run stay as they are. Their `cad plugin update` reads its exit status: 0 only where it
   ended well. The bridge's install mode reads the report it writes where `CAD_INSTALL_REPORT` names
   a file, never the exit status: `setup` the integer 0 where cad is there and starts, `apps` an
   object in which any value `failed` is a failure, written whole as the run's last act. So where the
   plugin's step ended non-zero and named no app as failed, the script adds `"plugin": "failed"` to
   `apps` itself (`install.py`'s `reported`), or the bridge would take the run as done. The Windows
   line names `www.` because Windows PowerShell 5.1 does not follow the redirect from `texttocad.dev`.
2. **The version feed's two addresses, each with its fields**: `api.texttocad.dev/v1/versions` and
   its `latest` alone, frozen, never naming 0.12.0 or later; `api.texttocad.dev/v1/releases`, its
   `latest` and its `lines`. Every release from 0.7.12 on reads one of them
   ([The version feed](#the-version-feed)), and 0.11.x installs by itself only a patch of its own
   minor ([Decisions](decisions.md#old-releases-are-carried-through-the-newest-011)). And
   `api.texttocad.dev/v1/notices` with its `notices`, which every later release reads.
3. **`uv tool install cad`, with no flags, as the one line that installs cad.** Every skill's Setup
   block runs it, and the docs give it, so the newest `cad` on PyPI must install a working `cad`
   command on any Python from the floor up. `requires-python` takes no upper bound: with one, a
   resolver on a newer Python would fall back to an older release that has none, and that release
   has no `cad` command.
4. **The telemetry address, accepting what older releases send.** They keep sending as long as they
   run ([The version feed](#the-version-feed)).
5. **Every release on PyPI, under all four names.** Codex's plugin line runs `cad@<VERSION>` through
   uvx, and the updaters of 0.10.0 to 0.11.11 ask PyPI for `cad-server` by name: a release removed
   there breaks every copy that names it.
6. **The hidden `cad setup --engine-update`.** The updaters of 0.10.0 to 0.11.11 call it.
7. **The repository's address answering, with its `latest`, `claude-plugin` and `codex-plugin`
   branches and a README that tells an agent how to install.** Installs, apps and stores follow the
   branches by name, and the viewers of 0.7 and 0.8 send agents to the README. GitHub keeps an old
   address answering (web links, and `git clone`, `fetch` and `push`) after a rename or a move to an
   organisation, until a repository is made at the old address again; whether a renamed branch
   redirects is not known, so the three branch names are held fixed.
8. **cad's own update, as one release starts it and the next carries it out.** From the first release
   that updates this way, the installed release has the person's uv build the newest cad in its cache
   and say its release, then runs that release's worker from there:

   ```text
   uv tool run --isolated --managed-python --from cad@latest cad --version
   uv tool run --isolated --managed-python --from "cad==<X>" python -P -m cad_server._internal.auto_update_helper <told>
   ```

   So every later release installs from PyPI with those uv options, prints `cad X.Y.Z` as the last
   line of `cad --version`, keeps a worker at that module that takes one JSON argument, and writes the attempt's record with the keys and phases an earlier release's
   server, button and `cad update` read. The two sides of it differ:

   - **The record** is written by the newer release and read by the older. A key or a phase may be
     added; none that an installed release reads is removed or renamed. Six keys it cannot do
     without: `release` and `at` (a record without them is no record to it), `outcome` (`underway`,
     then `installed`, `current` or `failed`), `beat`, `phase` (`waiting`, `switching`, `repairing`)
     and `from`. The others (`tries`, `wanted`, `asked`, `quiet`, `switched`, and the worker's
     `cause`, `detail`, `restored`, `started`) it reads where they are there and does without where
     they are not; a `cause` it does not know it takes for none. A release before `waiting` takes an
     attempt that waits for six hours or more for lost and may begin another: the worker checks the
     record is still its own once nothing is in use, and switches nothing where it is not.
   - **While the worker runs, the installed release goes by its own clock and rules**, which are on
     computers already. It lets a server of the release being left start again once the `beat` is
     150 seconds old, and takes the attempt for lost after twenty minutes without one: a worker
     beats at least every minute. It stands aside for no server but the worker's own: the worker
     sets `CAD_UPDATE_WORKER` to the attempt's `at` for every command it runs, so the server it
     starts on the way back to that release is let through. And both write the record under the
     state folder's lock, `settings.lock`.
   - **The moment nothing is in use** is told by the installed release and read by the newer
     worker. Every `cad` command holds `commands.lock` in the record folder (`CAD_RUNTIME_DIR`)
     shared while it runs (`flock` on macOS and Linux, `LockFileEx` on its first byte on Windows),
     and the worker takes it exclusively for its switch; the running viewer's `status` answers
     `visible`, the browser pages' event sockets open on it, which the worker waits to be 0. So every
     later release keeps that file, those locks and that field. A release before them holds no lock
     and says no `visible`: its commands and pages are not waited for, once.
   - **`told`** is written by the older release and read by the newer. A worker may use any key that
     every release still updating this way sends, and needs none of them: it can find each itself.
     A later release may stop sending a key where the workers after it do without. The one thing
     that cannot be done is the reverse, a worker that needs a key some installed release does not
     send: nothing shipped later adds it there.

   The lines name no version of Python, on purpose: uv takes one the release's own
   `requires-python` admits, and fetches it where the computer has none, so a release may raise
   its floor and an installed release still starts its worker (measured, uv 0.11: with a version
   named, a release that had left that version behind was refused as unsatisfiable, with no older
   release taken in its place). A release still says truthfully which Pythons it runs on, since
   that is all uv goes by.

   And `api.texttocad.dev/v1/notices` keeps answering `{"notices": [...]}`.
   `tests/python/packages/cad/update/test_update_handshake.py` holds the lines, what this release
   sends in `told`, and the record against `update_handshake.json`, so a change to any of them is
   made on purpose. It lasts as long as the releases that update this way are to update by
   themselves. This is what lets everything else about the
   update change: the worker is always the newest release's, so a fault in how cad upgrades, goes
   back or repairs is fixed by the next release on every computer, and only a fault in these two
   lines is not. Where one ever is, a notice tells every older cad the one line that does not depend
   on them: `uv tool install --force cad`.
**Everything else follows one rule: a new release carries the old ones, and an old release never
needs to know a new one.** A name, a place or a layout may change in any release, on the condition
that the release that changes it brings along every computer an earlier one is on, by its own code or
by the install script. Two things that look fixed are instances of the rule:

- **The names `text-to-cad` (the plugin) and `earthtojake` (the catalog)** are words in our own
  manifests, not GitHub's: moving the repository changes neither. A new name is carried by `cad
  plugin install`, which removes the copies under the old one, as it does for the older names
  (`cad/_plugin/source.py`); a copy it never runs on stays under the old name.
- **Where cad keeps its data** (one folder per user). A later release may move it, carrying the old
  folder along.

## No version left behind

As many past releases as reasonable can reach the latest one:

- **0.10.0 to 0.11.11** update through their own updater, which installs the release `/v1/versions`
  names the old way and runs its hidden `cad setup --engine-update`. The new cad's server then moves
  the computer onto a global cad that updates itself: by the hosted install command, run once, where
  our install command set that computer up before (it installs cad as a uv tool and hands the apps
  to that cad's `cad plugin install`), and by installing cad with uv itself elsewhere, or where that
  run installed no cad. This is the bridge (`cad/_compat/bridge/setup.py`, kept apart to
  be deleted in one change once those releases are gone;
  [Decisions](decisions.md#the-bridge-for-0100-to-01111)). A known gap: its last step (`setup.once`,
  the install command run once) has no deadline, so a run that hangs lives on, and a later catch-up
  can begin beside it; the two never work in the agent apps at once (the lock of `cad plugin
  install`), and the catch-up that finds it held ends and is tried again.
- **Older releases** reach the latest when a person or an agent runs the install command. The script
  removes the `cad` command 0.10.0 to 0.11.11 wrote (`scripts/install/install.py`, `old_launcher`),
  and the cad it installs removes what each past layout left in the agent apps
  (`cad/_plugin/apps.py`: the `handler` of each row of `APPS` that has old copies, and
  `remove_loose_skills`).
- **0.11.12 and 0.11.13** update themselves, and their plugin's catch-up downloads the hosted install
  command, which finds no `cad plugin install` in them and runs the newest release's from uv's cache.
- **0.11.12 to 0.11.17** update themselves in place with uv, by their own updater, which has none of this
  release's safety steps: each makes its hop into this release that way, once; from then on this release's
  update runs.

Check a change to the install script, to `cad plugin install`, to cad's update or to the list above
against these paths before it ships.

## Before the first release of a higher major

No higher major exists today. A new major version installs itself as any release does, so before the
first one ships:

- **Its number is given exactly**: `bump-version.sh major` computes 1.0.0, which is one of the
  [versions a release cannot take](#versions-a-release-cannot-take). The previous owner's releases
  there stay yanked.
- **Its migration guide is there**, and where every older cad should be told before or as it arrives,
  a notice is posted for cads below it ([Posting a notice](../../apps/api/README.md#posting-a-notice)).
- **uv's range is minded already.** uv keeps none for `uv tool install cad`, but keeps the one 0.11.12
  to 0.11.17 gave it as they updated (`cad>=<release>,<1`) and the one the bridge and the repair of
  0.11.18 and earlier wrote (`cad<1`). cad's update is `uv tool upgrade cad`, which keeps to uv's
  record. So the worker, where uv built a newer release than the upgrade took and the record's range
  only caps the major (`auto_update.capped`), installs cad over uv's record in place (`uv tool install
  --upgrade cad`), which writes `cad` alone; `self-major` rehearses it. Nothing to do for 1.0 but
  keep that step in the worker.
- **The newest release below 0.12.0**, the stepping stone through which 0.10.0 to 0.11.11 computers
  arrive (`/v1/versions`), still carries them: its bridge runs the install command, which installs the
  newest of all.

## Shipping a release

A mention of the release must never reach anything an installer tracks before PyPI has its wheel:
whoever updated in between would get a server that cannot start. That is why the install commands
follow `latest` ([The install branches](#the-install-branches)), and why it moves last.

**The core ships inside cad.** libcad (`packages/libcad`), the C++ core on OCCT every kernel file is read with,
is no distribution of its own: each of cad's wheels carries it in `cad/_libcad/`, and cad has a wheel per platform
and no other (Linux x86_64 and aarch64 for `manylinux_2_28`, macOS arm64 and x86_64 for 11.0, Windows amd64), each
holding that platform's native library, OCCT's licence texts and notice, and the digest of the core's sources,
beside the page's build, which carries the page's WebAssembly module ([The core in cad's wheels](#the-core-in-cads-wheels)). So a cad
release is the core it was built and tested with, and a change to the core is released the way any change is: in
cad's next release. cad's licence (`MIT AND LGPL-2.1-only WITH OCCT-exception-1.0`) and its licence files say what
the wheels carry. cad ships no sdist: one would hold no core, and a wheel built from it is refused in one line.

The page's own build keeps a copy of the module beside the page (`cad/_static/viewer/libcad/`), which cad's
server serves at `/libcad/`, and the share service deploys its own copy of the page, the module and its texts
beside it, built in its deploy from the tree ([apps/share](../../apps/share/README.md)). The install test serves
the page's manifest and module from the installed cad and holds them to the tree's.

The steps, for whoever ships one:

1. **Choose the bump**, by [Which number a release bumps](#which-number-a-release-bumps). If the
   request for a release names none, ask, and do not assume one.
2. **Add the What's new entry**, if the release has significant user-facing features: its minor
   version's line in `packages/ui/src/whats-new/notes.js` and its words in all six locale files.
   User-facing features only, at most three items, each a bold title and one or two sentences: it is
   the dialog the viewer and the CAD app's tabs show once after an update, and `notes.test.mjs`
   holds the shape. A release with nothing a person would notice adds none.
3. **Make the release pull request**, [one of two ways](#making-the-release-pull-request).
4. **Wait for its checks.** A `VERSION` change runs every `Test` job
   ([a full run](testing.md#a-full-run)), so the release is tested whole, Windows included, before it
   can merge. Its version check says what merging it releases, or
   [refuses it](#what-the-version-check-refuses).
5. **Merge it** once everything is green, on the user's explicit word. That is the release:
   `Publish Release` (`release-publish.yml`) runs [on the merge commit](#what-publish-release-does).
6. **Afterwards**: if the release sends a new telemetry schema, check that `Deploy API` succeeded
   ([The version feed](#the-version-feed)); upload the plugin ZIP to OpenAI
   ([Submitting the plugin to OpenAI](#submitting-the-plugin-to-openai)); and if the run stopped,
   [resume it](#resuming-and-republishing).

### Making the release pull request

**Its own pull request**, to release what `main` already has: dispatch `Prepare Release`
(`release-prepare.yml`).

```bash
gh workflow run release-prepare.yml --ref main -f bump=patch     # or minor, major; -f set_version=X.Y.Z
```

It runs `bump-version.sh` on a fresh `release/X.Y.Z` branch from `main` and opens that pull request
with `PREPARE_RELEASE_TOKEN`: a pull request the workflow's own token opens starts no workflows, so
no check would ever run on it. It never merges anything. `-f dry_run=true` shows the version changes
and opens nothing.

**On the pull request that should carry it**, a feature branch whose merge should be the release:

```bash
git fetch origin && git merge origin/main      # the bump is relative to main's VERSION
scripts/release/bump-version.sh patch           # or minor, major, or an exact X.Y.Z
```

`bump-version.sh` sets `VERSION` past `main`'s and stamps the derived metadata and every mention of
the release's own (`sync-version.mjs`: package, plugin and lockfile versions, the four
`pyproject.toml`s and the aliases' `cad==` pins, Codex's server line, `cad@<VERSION>`, and the
release each skill's Setup block names). The install script carries no version. The bump works from
`main`'s version, not the branch's: running it twice changes nothing, running it again after `main`
moves moves the bump with it, and it refuses a branch that does not contain `main` yet, whose stamps
would conflict.

**When two pull requests bump at once**, the first merged wins. The other then conflicts on the
stamps if it bumped differently (take `main`'s side and run `bump-version.sh` again), or quietly
stops changing `VERSION` if it bumped the same way: its version check then says it releases nothing,
so bump again to release it.

### What the version check refuses

The pull request's version check, in `static` (`check-version.sh`, `sync-version.mjs --check`,
`check-pr-version.sh`), refuses:

- a bump from a fork: releases come from branches of this repository only, so a contributor's pull
  request can never start one;
- a version that is not past the target branch's and the latest release tag's, or that is one of the
  [versions a release cannot take](#versions-a-release-cannot-take);
- a release that breaks nothing (below 1.0 a patch; from 1.0 a patch or a minor) and adds a
  migration guide under `docs/migrations/`, though a change to one already there passes;
- a release that changes more than 300 files: GitHub matches a push's paths against its first 300
  changed files only, so `Publish Release` might never start. Release such a change after it merges,
  from its own pull request;
- stamps out of step with `VERSION`.

### What `Publish Release` does

On the merge commit, in this order (the workflow's comments say why each step is where it is):

1. **Gate.** `check-version.sh` and `sync-version.mjs --check`, and `VERSION` must be past the latest
   release tag, in either spelling: `scripts/release/release-tags.sh` is the one place that knows
   `v0.5.0` and the bare `0.4.28` before it, and it compares versions, not tag strings. On `main` the
   install branches' deploy key and the PostHog secrets must be set
   ([Repository settings](#repository-settings)), so a release that could not finish stops before
   the PyPI upload.
2. **Tested?** `scripts/github-workflows/tested_tree.py` looks for the record of a successful `Test`
   run of this repository (never a fork's) that ran every job on exactly this tree
   ([a tree is tested once](testing.md#a-tree-is-tested-once)): the pull request's own, since `main`
   merges only an up-to-date pull request. Found, nothing is tested again. Not found, the workflow
   calls `test.yml` with `full` on the release commit and publishes only if every job passes.
3. **Build.** First what a store could refuse, from the untouched release commit, so that it stops
   the release before anything irreversible: `scripts/release/plugin_zip.py` builds and checks the
   plugin ZIP (the workflow artifact `cad-openai-plugin-<version>`), and
   `scripts/release/plugin_branch.py --check` the three copies the install branches get. Then
   `bundle.sh --clean` (the release commit carries no runtime; `CAD_RELEASE` makes the pages show
   `v<VERSION>`, where every other build shows `v<VERSION>-dev.<commit>`), `check-builds.sh`, the
   pages' source maps (`scripts/release/sourcemaps.py`: a page whose maps PostHog could not use
   stops the release). The `core` job, beside it, links libcad's native library on each of the five platforms
   (`.github/actions/libcad-native`: the `Test` call's where it linked that platform's, else linked there, OCCT
   from its cache or built where that is cold) and hands each over as `cad-core-<target>`: the library, and
   `platform`, a file holding its wheel's tag. Then `scripts/release/distributions.sh <the cores> dist <the five
   tags>`, one script for everything between the libraries and the files PyPI gets: cad's wheel for each platform
   (`scripts/release/wheel_contents.py build dist --cores <the cores>`), the wheel-contents check of all five and
   of the aliases, `python -m build` of the three aliases into the same folder, which must hold cad's five wheels
   and a wheel and an sdist of each alias at the release's version and nothing else, and each `cad` wheel's own
   listing holding `_static/viewer`, `_static/mcp` and the core's manifest and licence texts. `Test`'s `packaging`
   job runs the same script on every change to what ships, with the one library its run links
   ([what a pull request proves of a release](#what-a-pull-request-proves-of-a-release)).
4. **Install test.** The Linux x86_64 `cad` wheel and the `cad-server` and `cad-mcp` wheels together into a fresh
   venv (`cad --help`, `cad viewer --help`, `cad-mcp --help`, `cad doctor`), then
   `scripts/test/test-installed.sh --wheels <the built folder>` (which serves the page's module
   from them). The distributions are kept as the workflow artifact `dist-<version>`. Then the `wheel-test` job, on
   each of the five platforms: that platform's wheel held to the library the `core` job linked
   (`packages/libcad/tools/wheelcheck.py wheel`, `auditwheel` agreeing on Linux), then
   `packages/libcad/tools/wheelcheck.py install`: the wheel installed into a fresh venv with what it requires, and
   `cad --version`, the loader, `cad doctor` and `cad inspect` of a document this release's engine wrote. The PyPI
   upload waits for all five.

   Every step from here is irreversible and runs on `main` only.

5. **Source maps, then PyPI.** The maps go to PostHog (`posthog-cli sourcemap upload`, pinned), each
   under its chunk's debug id, so no upload overwrites another page's or version's. Then the `pypi`
   job, the only one that may mint a PyPI token, uploads the four projects in the order of `PROJECTS`
   in `scripts/release/pypi_release.py`: `cad` first, since each alias pins it at its own release;
   then `cad-server` and `cad-mcp` in one upload; then `cadgen`, whose index the version feed reads.
   Each step waits until PyPI's simple index lists it (`--wait`: usually seconds). The job uploads
   only what PyPI does not hold yet, so a resumed release uploads nothing twice; what PyPI already
   holds is downloaded and checked against PyPI's sha256 for the GitHub Release to attach; a file
   PyPI holds that the run did not build stops the release.
6. **Install branches.** `plugin_branch.py` commits the plugin alone onto `latest`, `claude-plugin`
   and `codex-plugin`, in one atomic push. Only now does an installer see the version.
7. **Announce**, in the same job. The `v<VERSION>` tag and the GitHub Release, with these assets:
   `cad`'s wheels as PyPI serves them (the `pypi` job's artifact,
   `dist-<version>-released`; the aliases' are empty, and PyPI keeps them), the plugin ZIP, the
   source maps (`text-to-cad-sourcemaps-<version>.zip`, to upload a version's maps again) and the
   one-line installer, `install.sh`, `install.ps1` and `install.py`, with their `SHA256SUMS`; and, where
   no earlier release carries its key (`packages/libcad/scripts/wasm-key.sh`), the OCCT for WebAssembly the
   module was linked from (`wasm.sh pack`: `occt-wasm-<key>.tar.gz`, its `.sha256`, OCCT's licence texts and
   a note of its tag and commit), for developers; releases that could not be listed, asked three times, stop
   the run before anything is uploaded rather than read as none. The installer files are kept for the record and install
   no particular release: wherever they are run
   from, `install.sh` and `install.ps1` download the newest `install.py` from texttocad.dev. Then
   `Deploy Docs`, whose header names the release: it starts once that job ends, and runs where the
   branches moved though the tag failed; PyPI lists the release by then, so its check of PyPI's newest
   cad ([Redeploying the docs site](#redeploying-the-docs-site)) passes. Nothing here touches
   [the version feed](#the-version-feed), which reads PyPI itself.

`main` has the new version from the merge on, a few minutes before PyPI has the wheels. Only an
install of `main` itself sees that: a command that names no branch, and a marketplace added in
Cursor, should Cursor fetch the repository in those minutes.

## Submitting the plugin to OpenAI

The plugin directory shared by ChatGPT and Codex takes plugins only through the web portal at
<https://platform.openai.com/plugins>. OpenAI documents no API or CLI for uploading, submitting or
publishing, so CD cannot do it and no secret is involved. What CD does is build the file to upload:
each GitHub Release carries `cad-openai-plugin-<version>.zip`.

For each release, a person with the access below:

1. Downloads `cad-openai-plugin-<version>.zip` from the release page.
2. On the Plugins page, opens the text-to-cad plugin, selects **Upload plugin to make changes**, and
   uploads the ZIP. The first submission uses **Upload new or existing plugin** instead.
3. Resolves the automated findings, selects **Submit for review**, and completes the policy
   attestations.
4. After approval, selects **Publish plugin**.

OpenAI's directory lists text-to-cad twice: an old listing still at 0.7.10, and the
[current one](https://chatgpt.com/plugins/plugins_6ac32e7e1a74819193e1edd581a99966?open_in_app).
Until OpenAI merges them, upload each release's ZIP to both, so the old listing's users move to the
current release too.

One-time setup, in the OpenAI Platform organization that owns the plugin: complete individual or
business verification under <https://platform.openai.com/settings/organization/general>. Submitting
needs an organization owner, or a member granted **Apps Management Write** (`api.apps.write`).

**The ZIP** holds the plugin at the archive's root, each folder with an entry of its own, without
which the portal finds no plugin: `.codex-plugin/` (manifest and icons), `skills/`, `LICENSE`, and
every file the manifest points at. The portal requires `mcpServers` to resolve to a root
`.mcp.json`, so the repository's `codex.mcp.json` is archived under that name, as it is, and the
archived manifest points there.

`python3 scripts/release/plugin_zip.py --check` runs the release's checks locally (`--out PATH` also
writes the ZIP), and `tests/python/global/test_plugin_zip.py` on every pull request: the portal's
documented package rules
([submission errors](https://developers.openai.com/plugins/deploy/submission-errors)), with the
final-submission listing limits, such as 30 characters for the name and subtitle. A missing
`interface.logo` or `interface.composerIcon` is a warning, not an error, but the portal refuses the
upload without them. The portal's own skill and policy scans still run after upload.

## Resuming and republishing

A run that stopped (say the upload went through and the branches' push failed) is finished by
dispatching it:

```bash
gh workflow run release-publish.yml --ref main            # or -f publish=false for a draft
```

- It publishes the commit on `main` that last moved `VERSION`, the release commit and not whatever
  merged after it, if that version has no tag yet. A version whose tag exists skips at the gate.
- The release commit holds the pull request's tested tree, so its record is found and nothing is
  tested again. A run that tested a commit itself records it inside its own run, which does not
  count, so a resume of one tests again.
- A dispatch uses the workflow file on `main`, so a fix to `release-publish.yml` itself applies to
  the resume. A fix anywhere else in the tree ships with a new bump, since the resume builds the
  release commit as it was.
- The PyPI upload is idempotent, and a push of the install branches that changes nothing is a no-op.
  Resume an upload that stopped partway at once: `cad`'s five wheels, one for each system, are one
  upload. While only some of them are on PyPI, 0.11.19 to 0.11.22 see the release on every computer,
  and where that computer's wheel is not there their update fails ("the release has no build for this
  computer") and tries again an hour later, then 2, 4, 8 and 16 hours later. From 0.12 on, a computer
  is told of a release only once its own wheel is there.
- A failed docs deploy is redeployed on its own
  ([Redeploying the docs site](#redeploying-the-docs-site)).
- A run that pushed the tag and failed before the GitHub Release is not resumed this way, since the
  gate skips it: finish it with `publish-github-release.sh`
  ([Local and manual fallbacks](#local-and-manual-fallbacks)).

## Rehearsing on `build-test`

`build-test` is a long-lived branch whose only job is to run `Publish Release` without side effects:
there it builds and installs, uploads and pushes nothing, and prints what it would have uploaded,
deployed and tagged (`publish-github-release.sh --dry-run`). To rehearse a release, reset the branch,
open a bump against it, and merge that:

```bash
git push --force origin main:build-test     # build-test is throwaway; a past rehearsal leaves it ahead
gh workflow run release-prepare.yml --ref main -f bump=patch -f target=build-test
```

Or bump a branch of `build-test` by hand (`bump-version.sh patch --base origin/build-test`) and open
its pull request against `build-test`. The gate compares the rehearsal's `VERSION` against the
repository's real tags, exactly as `main` would: a rehearsal bump passes the gate and exercises
everything. A rehearsal consumes that version number on `build-test` only; `main` and the tags are
untouched, so the real release re-uses it. What protects the branch, and who can merge there today,
is in [Repository settings](#repository-settings).

A rehearsal runs the gate, the tested-tree lookup (and `Test` where the tree is untested), the `core` job on the
five platforms, the whole `publish` job but the upload of the source maps, and `wheel-test` on the five platforms.
It does not run the `pypi` job, `tag-release` or the docs deploy: those print what they would have done, or are
skipped.

### What a pull request proves of a release

A step that first runs on the day of a release is a step nobody has seen work, so the release's own lines are
kept few, and each is one a pull request runs too or one a policy test holds
(`tests/python/global/test_release_gate.py`):

| A release's step | Where it runs before a release |
|---|---|
| Linking each platform's library (`.github/actions/libcad-native`) | `cad wheels` (`wheels.yml`), on the same five runners, on every push that changes the core or the wheel |
| The distributions built and held (`scripts/release/distributions.sh`) | `Test`'s `packaging` job, with the one Linux library its run links, laid out as the `core` job hands a platform over |
| Each platform's wheel installed and exercised (`wheelcheck.py install`) | `cad wheels`, on the five runners |
| The plugin ZIP and branches, the bundle, the source maps, the installed checks | `Test`'s `packaging` and `static` jobs, by the same scripts |
| OCCT for WebAssembly archived where no release carries its key (`wasm.sh released`, `pack`) | `test_libcad_wasm_build.py`, against a stand-in listing of releases |
| The uploads, the tag, the GitHub Release, the install branches | Nowhere: they are the release. `publish-github-release.sh --dry-run` on `build-test` prints them |

What only a rehearsal on `build-test` proves is the five platforms' libraries meeting in one `publish` job: so
rehearse a release whose `Publish Release`, `core` action or wheels changed since the last one shipped.

## Local and manual fallbacks

To check a bump locally the way the gate and the version check will:

```bash
git fetch --tags origin
scripts/release/check-version.sh --incremented-from "refs/tags/$(source scripts/release/release-tags.sh && latest_release_tag)"
node scripts/release/sync-version.mjs --check
```

After bundling, `scripts/release/check-wheel-contents.sh` builds the wheels from a clean temporary
copy, leaving the checkout's build scratch untouched, and verifies that every bundled runtime file
is in the wheel with identical bytes and no obsolete asset beside it. `CAD_KEEP_WHEEL=1` with
`CAD_WHEEL_OUT_DIR` keeps the checked wheels for an installed smoke test.

`scripts/release/publish-github-release.sh` is the manual fallback for the tag and GitHub Release
step, run on the release commit. It creates and pushes the tag where it is missing, then creates the
GitHub Release with each `--asset` attached; a release that exists gains those files, or has them
replaced. The files are the run's artifacts (`dist-<version>-released`, `cad-openai-plugin-<version>`,
`sourcemaps-<version>`) and the installer scripts with their `SHA256SUMS`. Unlike `Publish Release`,
the script creates a draft unless `--publish` is passed; `--dry-run` prints what it would do.

## Redeploying the docs site

`Deploy Docs` (`.github/workflows/deploy-docs.yml`) redeploys without a release, from a ref that
defaults to `main`:

```bash
gh workflow run deploy-docs.yml -f ref=main
gh workflow run deploy-docs.yml -f ref=v0.5.0  # a past release: its tag
```

The site serves the install command, which hands the agent apps to PyPI's newest cad. So a production
deploy first asks that cad whether it has `cad plugin install` (`scripts/release/newest_cad.py`: uv
runs `cad@latest plugin install --help` in a home folder of its own, which installs nothing), and
deploys nothing where it has not or could not be asked. Between the merge of a change to the hand-over
and the release that carries it, production cannot be redeployed from `main`, for a fix to a page
either. A release's own deploy passes; a preview is not asked, nor is a ref from before the check (a
past release's tag).

To look at a branch's site before it merges, deploy it as a preview: a version of the docs Worker at a
preview address of its own (on workers.dev, open to anyone who has it unless Cloudflare Access guards the
Worker's preview addresses), with production untouched. Dispatch from the branch, so the run uses its
workflow and scripts; the run's summary gives the URL. No pull request deploys one: a fork's would build its
own code beside the deploy's token.

```bash
gh workflow run deploy-docs.yml --ref my-branch -f ref=my-branch -f preview=true
```

`Deploy Docs` deploys the site to its Cloudflare Worker (`apps/docs`, [Build and
deploy](../../apps/docs/README.md#build-and-deploy)); a past release's tag from before the site moved to
Cloudflare cannot be deployed.

`Deploy API` (`.github/workflows/deploy-api.yml`) deploys `api.texttocad.dev`, a Cloudflare Worker, on
every change to `apps/api` on `main`, and redeploys `main` on dispatch (`gh workflow run deploy-api.yml`).
It follows no release.

`Deploy Hosted (AWS)` (`.github/workflows/deploy-hosted-aws.yml`) deploys the hosted service (`apps/hosted`) on
dispatch, to staging or production (`gh workflow run deploy-hosted-aws.yml --ref main -f environment=staging`), or on
a push of any commit to `deploy/hosted-aws-staging` or `deploy/hosted-aws-production`, each a GitHub environment of
its own (`hosted-aws-staging`, `hosted-aws-production`, which asks its reviewer first). It follows no release; its
one-time set-up is in its [README](../../apps/hosted/aws/README.md#deploy).

`Deploy Share` (`.github/workflows/deploy-share.yml`) deploys the share service (`apps/share`) on
dispatch alone (`gh workflow run deploy-share.yml --ref main`). It follows no release either; its
one-time set-up is in its [README](../../apps/share/README.md#set-up-once).

## The core in cad's wheels

libcad (`packages/libcad`), the C++ core on OCCT every kernel file is read with, is built into cad's wheels and
released with cad, by `Publish Release`, never apart: there is no `libcad` distribution, nothing requires one,
and no workflow publishes one. `packages/libcad/VERSION` names OCCT's release the core is built on (`8.0.1`): the
tag every build fetches (`scripts/version.sh --tag`) and part of the key of OCCT's build caches. Beside it,
`scripts/occt-config.sh` pins OCCT and zlib by commit: every build refuses a checkout at another one, so a tag
moved upstream builds nothing. A new OCCT is a change to both, released in cad's next release.

Each of cad's wheels is one platform's (`py3-none-<platform>`: no Python extension, so any Python 3 loads it) and
carries in `cad/_libcad/`, beside its loader:

- the native library of that platform (`libcad.so`, `libcad.dylib` or `libcad.dll`), linked by
  `.github/actions/libcad-native` (OCCT built natively and statically, `scripts/occt-native.sh`; the link,
  `scripts/library.sh`, zlib compiled in) and checked (`tools/wheelcheck.py library`);
- the licence texts in `licenses/`, which cad's metadata names as licence files;
- `SOURCES`, the digest of the core's sources the library was built from (`scripts/sources.py`: the
  core, the build scripts and their pins, and the licence texts), which tells an install from a checkout and names
  the light the stills keep; never a kept mesh, which is named by what decides its bytes alone.

`scripts/release/wheel_contents.py build OUT --library FILE --platform TAG` builds one: it copies `packages/cad`
to a staging folder, lays those files into the copy's `src/cad/_libcad/`, and builds the wheel there, tagged
`TAG`; the source tree is never written. `build OUT --cores DIR` builds one for each platform's folder of `DIR`
(`cad-core-<target>`, as `Publish Release`'s `core` job hands them over: the library, and `platform`, its wheel's
tag). The page's WebAssembly module, built once on Linux
(`.github/actions/libcad-wasm`), goes in with the page's build (`cad/_static/viewer/libcad/`: the module by its
digest's name, its manifest, OCCT's licence texts and the notice), the one copy a wheel carries.
`packages/cad/setup.py` makes the wheel platlib and refuses a wheel without one library, in one line, which is why cad ships no sdist. In a checkout, cad's loader reads
`packages/libcad/dist` instead ([its README](../../packages/libcad/README.md#building-and-checking)).

The targets: Linux x86_64 and aarch64 (`manylinux_2_28`, linked in that image), macOS arm64 and x86_64
(`macosx_11_0`), Windows amd64 (MSYS2's MinGW-w64, every runtime static). `cad wheels`
(`.github/workflows/wheels.yml`, [Testing](testing.md#cads-wheels)) builds and tests all five on every change to
the core, its loader or the wheel's build, and publishes nothing; `Publish Release` builds them the same way from
the release commit and tests each on its platform before the upload
([What `Publish Release` does](#what-publish-release-does)). Any `libcad` PyPI already holds stays there.

## The install branches

Installers clone a branch and take its tree as the plugin. On `main` that tree is the monorepo: 1 GB
once a Claude Code install has copied it into its plugin cache and run npm on the workspace, with
workflows, a lockfile and binaries that claude.ai's directory would hold for a reviewer. `main` also
names a release from the merge on, before PyPI has the wheel. So installers follow branches only
`Publish Release` writes, once the release is on PyPI: one commit per release whose tree is only the
plugin. A release whose plugin did not change adds no commit.
`scripts/release/plugin_branch.py` builds the three copies (`COPIES` there says what each holds):

- **`latest`**, the newest release, which the documented install commands name: every app's manifest
  and `codex.mcp.json`, the one MCP config (browser first: only Codex gets the CAD server), the
  marketplace catalogs (Claude's, which Codex reads too, and Muse's), each listing the plugin at the
  branch's root, `skills/`, `LICENSE` and `README.md`, each README link to a file outside the tree
  pointed at the release commit on GitHub. No root `plugin.json` (the Agent Plugins standard's) and
  no root `mcp.json`: Codex reads a folder with the first as an Agent Plugin, whose server comes from
  the second alone, and never reads `codex.mcp.json`
  ([apps/mcp/README.md](../../apps/mcp/README.md), "Which config Codex reads").
- **`claude-plugin`**, which claude.ai's directory listing tracks: Claude's manifest (naming no MCP
  server and no hooks) and icon, `skills/`, `LICENSE` and `README.md`, and nothing another app
  reads. From an organization it has not verified, as ours is, the directory refuses an MCP server
  that runs on the user's computer, and every file type but Markdown, text, JSON, YAML and PNG, JPEG,
  GIF, WebP or ICO images. So `--check`, and with it the release's "Check the plugin trees" step, fails on any
  other file in this copy (`type_error`): a program or anything starting with `#!`, text that is not
  UTF-8 or holds a NUL byte, a `hooks.json`, `.mcp.json`, `.lsp.json` or `monitors.json`, a package
  manager's configuration, or anything in `.claude-plugin/` but `plugin.json` and images. No skill
  is left out to pass, so a skill ships no script: what one would script is a `cad` command.
- **`codex-plugin`**, for Codex's plugin directory: exactly the files of the ZIP a person uploads to
  OpenAI's portal, from the one function that builds that ZIP (`plugin_zip.build`), so the branch
  and the ZIP cannot differ.

A store's copy (`claude-plugin`, `codex-plugin` and the ZIP) is delivered and updated by its store.
Every copy holds `main`'s skills byte for byte, so the same Setup block, which installs cad by uv's
line, `uv tool install cad`. No copy names our install script or pipes a download to a shell
(`plugin_zip.text_errors` and `plugin_branch.PIPE_TO_SHELL` fail the build): the directory flags
`curl ... | sh` as an install-time risk. Nor does one tell anyone to switch a sandbox off or widen it
whole, or to approve a run that reaches a socket (`plugin_zip.SANDBOX_OFF`), which the directory refuses: a
step names the folder or host it needs, or stops and says so where the sandbox refuses what it needs. No
skill pre-approves a tool (`allowed-tools`), which the directory refuses too; no manifest of ours declares a hook; no copy names a store in its commands.

What each built copy changes from `main`'s text, each change a strict substitution that fails the
build when what it replaces is not there exactly once:

| | `latest` | `codex-plugin` and the OpenAI ZIP | `claude-plugin` |
| --- | --- | --- | --- |
| Skills | as `main` | as `main` | as `main` |
| Codex's server line | as `main`: `uvx ... cad@<VERSION> mcp` in `codex.mcp.json` | the same, in `.mcp.json` | none: no MCP config |
| README's install section | uv's line and one paragraph, in place of the Quickstart's one-liners | no README | the same as `latest` |
| `.claude-plugin/plugin.json` | as `main` | not shipped | without `documentationUrl`, `privacyPolicyUrl`, `supportUrl` and `termsOfServiceUrl`, which the directory's validation does not know; the README links the same pages |

**Installs always work from `main`; `latest` is the preferred install.** A command that names no
branch installs `main` as it is, so `main` keeps every manifest, the MCP config and the marketplace
catalogs at its root, its catalogs list the plugin at `./`, and nothing on `main` points an
installer at another branch. Development installs (`scripts/install/dev_install.py`) rely on that
too. The documented commands name `latest` where the app can name a branch, because it is the plugin
alone and never ahead of PyPI; Devin, Antigravity and Factory Droid have no branch syntax and
install `main` (Droid appends a `#ref` to the catalog's name).
`tests/python/global/test_plugin_manifests.py` holds both halves of the rule;
`test_plugin_branch.py` and `test_plugin_zip.py` build and check every copy on every pull request,
as `plugin_branch.py --check` does before each release, the directory's against claude.ai's file
rules (<https://claude.com/docs/plugins/pre-submission-checklist>).

`CAD_INSTALL_CHANNEL` and `CAD_AUTO_UPDATED`, which the configs of 0.11.11 and earlier set, are no
longer written and are ignored where an older copy still sets them.

Two branches stay as they are on purpose. `plugin`, which Cursor installs cloned before `latest`
existed, is no longer written: it stays at 0.7.14 until it is deleted. And claude.ai's listing stays
on `claude-plugin`: the portal refuses a tracked-branch change while a reviewer has the plugin, and
moving it to `latest` would hand the directory every other app's manifest and MCP config, which it
refuses.

## The version feed

The releases after 0.11.18 read no feed: they ask PyPI itself (its index page for cad, `pypi.org/simple/cad/`, at most once
an hour, by the hourly check any cad process starts in the background, and once more for `cad update`) whether a newer release is out, have uv
install the newest it finds, which is never a yanked one, and read the project's notices from
`api.texttocad.dev/v1/notices`. So **a release is held back from them by yanking it on PyPI**, and
nothing else: no hour's wait, no list of holds, and a yank holds from the moment it is made, since no
release is named to uv. Yank it within minutes of `Publish Release` where it
must not spread.

For the releases before them, `api.texttocad.dev` (`apps/api`; its [README](../../apps/api/README.md) is
the full account) serves the feed at two addresses, both from one read of PyPI:

- `/v1/releases` names `latest`, the newest release that has been on PyPI for at least an hour and is
  not held back, and `lines`, the newest such release of each major version. Releases 0.11.12 to
  0.11.18 read it (at most once an hour).
- `/v1/versions` names `latest` alone and, under the same rules, the newest such release below
  0.12.0. Releases 0.7.12 to 0.11.11 read it, and 0.10.0 to 0.11.11 install the release it names, so
  the newest 0.11.x carries them over.

What a release depends on:

- **Nothing in a release touches the feed.** It reads the index of `cadgen`, the last of the four
  projects a release uploads, so a release it names is installable under every name. Each Cloudflare
  location keeps an answer five minutes.
- **It says when.** 0.11.12 to 0.11.18 update when it names a newer release of their major, to
  PyPI's newest of that major. The install command, `cad update`, the plugin's server line and the skills' `uv tool install cad`
  read no feed: they take PyPI's newest (on 0.11.12 to 0.11.18, `cad update` and the server line: of
  the installed major).
- **So a hold slows 0.11.12 to 0.11.18, and nothing else.** Holding a release back
  (`CAD_HELD_RELEASES`, a variable of the API's Worker, saved in the Cloudflare dashboard, which deploys
  it at once: [Holding a release](../../apps/api/README.md#holding-a-release)) keeps
  the feed from naming it, but they install PyPI's newest of their major once the feed names any newer
  one, and later releases read no feed. To pull a release from everyone, yank it on PyPI.
- **A notice reaches the computers a release cannot.** Where an update keeps failing in a way no
  message of cad's foresaw, or a change of how cad installs leaves computers behind, post a notice
  (`CAD_NOTICES`, a variable of the API's Worker, served at `/v1/notices`, saved the same way:
  [Posting a notice](../../apps/api/README.md#posting-a-notice)): one line of text, and a link on
  texttocad.dev or the repository, for every cad older than a release you name. cad says it after a
  command's output once a day, in `cad doctor` and in the viewer, until it is taken down; releases
  before notices existed never show one. It is for what a release cannot fix, not for news: with none
  posted, nothing anywhere changes ([Decisions](decisions.md#notices-reach-what-a-release-cannot)).
- **A new telemetry schema ships with its receiver.** Telemetry passes through the same API to
  PostHog. A release that sends a new schema carries the receiver that reads it, deployed by its
  merge (`Deploy API`, which needs the Worker's PostHog secrets: `/v1/health` checks
  them). Until that deploy is live, the receiver answers the new schema's batches "try later" (503)
  and the senders keep them, so check that `Deploy API` succeeded after the merge.

## Repository settings

What the workflows count on, in GitHub's, PyPI's and Cloudflare's settings and not in the tree:

- **`main`** requires a pull request with one status check, `CI` ([the gate](testing.md#the-gate)),
  from GitHub Actions as its source, and strict: up to date with `main`, which is what makes a merged
  tree the tree its pull request's run tested ([a tree is tested once](testing.md#a-tree-is-tested-once);
  a merge that is not up to date is tested again, by the push's run and by `Publish Release`). Squash
  merges only, a linear history, no force pushes and no deletions. A job its selection skips passes
  the gate, so a prose pull request merges on `static` and `CI`. The other side of one required
  check: a pull request that removes a job from `test.yml`, or from `CI`'s `needs`, still merges
  green. So review a change to `test.yml`, `ci_gate.py` or the selector as a change to what protects
  `main` (`test_ci_workspace_selection.py` holds that `CI` needs every job).
- **`build-test`** is protected too: a push there runs `Publish Release`, and its irreversible steps
  are skipped by the workflow, not by who may push. Its required check should be `CI` alone, as
  `main`'s. In November 2026 it still required nine job names `test.yml` no longer has
  (`Version Check`, `cadgen (Linux)` and the rest), which no run reports: until that is changed, only
  an administrator can merge a rehearsal's pull request.
- **`PREPARE_RELEASE_TOKEN`** is a personal access token, so that the release pull requests
  `Prepare Release` opens start their checks. It needs Contents and Pull requests write on this
  repository; nothing merges with it, so it need not be an admin's.
- **PyPI is published to from one place.** The `pypi` job runs in the GitHub environment `release`,
  whose deployment branches are `main` alone, and the trusted publisher of each of the four projects
  on PyPI names this repository, `release-publish.yml` and that environment, so no run on another
  branch (or a workflow changed on one) can mint a token PyPI takes. A project PyPI does not have yet
  takes a pending publisher, the same three names, before its first release. No other job asks for
  `id-token`.
- **The install branches**, `latest`, `claude-plugin` and `codex-plugin`, have two rulesets.
  `Install branches` refuses their deletion and any force push, from anyone.
  `Install branches: release only` lets only a deploy key update them, so `Publish Release` is their
  only writer: it pushes them with its own write deploy key, whose private half is the
  `INSTALL_BRANCHES_KEY` secret, and anyone else's push is refused, an admin's or an agent's with an
  admin's credentials included. GitHub allows no exception for the workflow's own token on a personal
  account's repository. To replace the key, add a new write deploy key, set the secret to its private
  half, then delete the old key. A deploy key cannot be limited to some branches: its write access is
  to the whole repository, and the rulesets are what keep everyone else off the install branches (the
  deploy key is their one bypass). A new install branch needs both rulesets extended to it before
  its first release, the owner's change once in the repository's settings: without it the branch is
  not protected, though the release's push still succeeds.
- **The deploys to Cloudflare** (`Deploy Docs`, `Deploy API`, `Deploy Share`) take two secrets,
  `CLOUDFLARE_API_TOKEN` (a token that may edit the account's Workers) and `CLOUDFLARE_ACCOUNT_ID`, and each
  a repository variable, the origin its check after the deploy asks: `DOCS_ORIGIN`
  (`https://www.texttocad.dev`), `API_ORIGIN` (`https://api.texttocad.dev`) and `SHARE_ORIGIN`. The docs' and
  the API's custom domains are their `wrangler.jsonc`'s, which each deploy attaches; the share service's is attached
  in Cloudflare.
- **The deploy to AWS** (`Deploy Hosted (AWS)`) stores no key: each environment's variables name the role it takes
  through GitHub's OpenID Connect token (`AWS_DEPLOY_ROLE`) and the region (`AWS_REGION`)
  ([its set-up](../../apps/hosted/aws/README.md#deploy)). The API's PostHog settings are
  secrets of its Worker ([its set-up](../../apps/api/README.md#build-and-deploy)).
- **The source map upload** needs three more secrets: `POSTHOG_CLI_API_KEY`, a PostHog personal API
  key scoped to the telemetry project with `error_tracking:write` alone (not the receiver's, which
  is a secret of the API's Worker); `POSTHOG_CLI_PROJECT_ID`; and `POSTHOG_CLI_HOST` (`https://us.posthog.com` or
  `https://eu.posthog.com`).
- **Tags and releases.** Keep the tag ruleset, `Release tags`: no deletion or update of a tag
  `v[0-9]*.[0-9]*.[0-9]*` or of the bare form before 0.5.0. Keep immutable releases too, if the
  setting is on: v0.11.13 was published without it.
- **Dependabot** (`.github/dependabot.yml`) opens weekly pull requests, one grouped per ecosystem
  for minor and patch bumps, labelled `dependencies` so they land in the release notes' Maintenance
  category.

`main`'s history before 0.5.0 (commit `3eb1f9b8a`, 2026-09-04) is of a generated publish tree; the
source history of that time is the branch `history/0.5.0-source`.
