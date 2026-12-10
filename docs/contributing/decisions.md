# Decisions

How text-to-cad is installed, run and updated, and why. Each entry says the decision, why it was made
and what it costs. Read it before changing the install script, `cad plugin install`, cad's update, the
plugin's manifests or the skills' setup text. How each is carried out is
[How a release reaches a computer](releases.md#how-a-release-reaches-a-computer) and, by module, the
server README's [cad's own update](../design/viewer-service.md#cads-own-update).

The decisions, by what they govern:

- **The two layers**: two layers, one direction of knowledge; cad says `cad`
- **Installing**: one cad per computer; uv installs cad, and uv updates it where it is; one line
  installs cad; the install command gets cad and hands the apps to it; no Skills CLI route; inside a
  Windows app's package
- **Updating**: PyPI says when, uv says what; notices reach what a release cannot; always the newest
  release; who updates which copy; updated when nothing is in use, or at a person's ask; forward only;
  replaced, not kept
- **Past releases**: the bridge for 0.10.0 to 0.11.11; old releases are carried through the newest
  0.11; no version left behind
- **The plugin**: browser first; no hooks, no pre-approved tools

## Two layers, one direction of knowledge

**Decision.** text-to-cad is two layers. cad is the software: the `cad` package on PyPI and the
`cad` command. The plugin is the skills, one manifest per agent app and the line that starts the
server, on this repository's branches. The plugin knows cad: its skills run `cad` commands and say
how to install cad. cad names agent apps, skills and the plugin in exactly one place, the package
`cad/_plugin/`: the table of apps, how the plugin is installed and updated in each, and which
older copies are ours to remove. Only the `cad plugin` command reaches it. cad carries no skill and
depends on none: `cad plugin install` fetches the plugin from the `latest` branch.

**Why.** Every agent app installs plugins its own way, and changes that way often, so what we know of
the apps lives in one place. A hosted script has no version: one copy serves every release of cad,
so it cannot be tested against the release that runs it; its runs went uncounted, so a row that
failed on every computer failed unseen; and cad ran it unattended, whatever the website served at
that moment. In cad the table has a version, is tested with the release it ships in, and each run is
counted (how many apps it found and how many failed, naming an app only where it failed: which apps a
computer has is never sent); what runs unattended is code the computer already installed. One package
behind one command keeps the rest of cad free of the apps: an app change is still one row.

**What it costs.** A fix to an app's row needs a release of cad, and reaches a computer only when its
cad updates. A cad that does not update (automatic updates off, a release held by hand, a cad that is
no global install) keeps its table, and its list of our skills' names, while `latest` carries the
newest plugin. Two other exceptions are allowed: the server reads which app it serves, to choose how
to show a model and to say in telemetry where a count came from; and the viewer's "Open in" menu
names apps. Nothing else in cad names an app, a plugin or a skill, or imports the package
(`tests/python/global/test_cad_names_no_skill_or_plugin.py`, `test_host_neutral_packages.py`).

## cad says `cad`; the views may say text-to-cad

**Decision.** text-to-cad is the plugin's and the product's name. The command line, the server's
messages and the library call the software `cad`. The web viewer and the CAD app may say
text-to-cad in their titles: they are where the person meets both layers. So may the one package that
installs the plugin (`cad/_plugin/`): the plugin is named text-to-cad in every app.

**Why.** A message from cad that names text-to-cad points a person who uses cad alone at a plugin
they never installed, and ties cad's text to the plugin outside the one place the first decision gives
it.

**What it costs.** Two names for one project, and a test that holds cad's text to its own
(`tests/python/global/test_cad_calls_itself_cad.py`). Addresses (`texttocad.dev`, the repository),
the MCP ids `dev.texttocad/*` and the URDF namespace keep their spelling: they can never change.

## One cad per computer

**Decision.** One package, `cad`, holds the library, the `cad` command and the viewer service. A
computer has one cad, installed globally with `uv tool install cad`, and one viewer service (the
server), which starts only when asked (`cad viewer`, or the CAD app an agent app starts). The CAD app's line runs cad from
uv's cache (`uvx ... cad@<VERSION> mcp`); where the computer has no global cad, that cad installs one
and uses its server, so no server runs from the cache. Its data lives in one folder per user. No
command a skill runs names a version. `cad-server`, `cad-mcp` and `cadgen` stay on PyPI as empty
aliases of `cad`, so older installs that name them keep working. A uv tool made under one of them
(`uv tool install cad-server`) holds the `cad` command and does not update itself: the install command
installs cad over it and then removes that tool, in that order, so no step leaves the computer without
a cad.

**Why.** Releases a person chooses between, with every command pinned to its release, need a
launcher and version machinery of our own and data copied between versions, and show people two
servers. One cad is what every other command-line tool does. The update
([below](#uv-installs-cad-and-uv-updates-it-where-it-is)) is not that: it replaces the one cad, nobody
chooses a release, and no command names one.

**What it costs.** A chat that is open while cad updates meets the new release. Skills may be older
than cad, which [replaced, not kept](#replaced-not-kept) covers. The CAD app's line runs `cad mcp` from
uv's cache at the plugin's release, which updates with the plugin, never by cad's own update: it installs
nothing and starts no viewer, so it needs no global cad and leaves one alone.

## uv installs cad, and uv updates it where it is

**Decision.** cad is installed and removed with its installer's own commands, `uv tool install cad` and
`uv tool uninstall cad`, and has no installer, uninstaller or launcher of its own. Its update runs the
person's own uv on the installed cad, in place: `uv tool upgrade cad`, with no release named and uv's
settings as the person has them, so what is installed is the newest release uv takes. uv's record of the install stays as the install made it. cad carries no uv
of its own: one function finds the person's (uv's default install place, then PATH) and, where there is none,
says in one line how to get it. cad's part is what makes that safe where processes run cad (below).
Only a cad `uv tool install` made updates itself. One pipx made does not (it did from 0.11.12 to 0.11.18: of the
computers that updated in a month, 1 in about 3,800 was pipx's, for a second upgrade path, its own pin and bin
folder rules, and a rehearsal route): `cad update` there names the way onto uv, `pipx uninstall cad` then
`uv tool install cad`, and the install command stops on pipx's `cad` with the same first step. One the person pinned
(`uv tool install cad==X`) is left alone, and told how to unpin it.

**Why.** Installers update a tool where it is, and uv is the one the person chose. But uv deletes the old
files one by one, in the order of the package's record, and stops at the first it cannot delete, with
nothing put back; and on Windows a file a running process holds cannot be deleted, while agents call `cad`
all the time. Updating the shipped 0.11.13 on Windows while three callers ran `cad` every 50 ms left a cad
that no longer ran at all, and 758 of their 791 calls failed. uv's source says how: where it cannot remove a
running `cad.exe` it deletes the environment it has just upgraded, and it deletes a package's record of its
own files before the files, so one held file leaves an install no later run can repair. Anywhere, a process
that started before an update and imported a module after it ran two releases at once. So the update,
by a worker uv runs from the new release in its cache (`uv tool run --isolated --from "cad==X"`), so the
newest code does it and none of it runs from the environment it replaces: stops the server;
on Windows moves uv's bin `cad.exe` aside (a new `cad` then fails at once, rather than hold the files), and
the environment's own `Scripts\cad.exe` (which a command it spares may run, and uv must delete), and
stops every other process of the environment; runs uv, which downloads and prepares the release before it
changes anything, so a failed download leaves cad as it was; puts `cad.exe` back; checks that the release
runs; and, where it does not, goes back to the release before by the same safe upgrade. Where no cad
runs after that, or uv left a package without its record, the repair is one step, the install command's own:
uv makes the environment anew, `uv tool install --force cad`: never one release, which would pin it. The worker runs from uv's cache, so nothing of it is in the way,
and nothing is installed again in place. That removes the environment, so the worker
waits for the processes it spared to leave and stops the rest first. Where uv cannot build the new release
(offline, no such release), the attempt fails with uv's cause and nothing is touched. Inside a Windows
app's package the update is refused, and the server and the worker are started outside it by Task Scheduler
([below](#inside-a-windows-apps-package-say-so)). Where a service manager runs the server (a systemd service), the
worker, however detached, is in the service's control group, which the manager ends with the server: measured under a
user service (`KillMode=control-group`, `Restart=always`), the worker died the moment it stopped the server, before uv
ran, and the record stayed underway while the old release ran on. systemd owns that server's life, so the update ends
with the new release's server inside the service, after one restart. The worker asks systemd once (`systemctl show`)
whether the service it runs in has the server, or a shell over it, as its main process: a server started by hand
inside some other service (a terminal multiplexer's, an editor's, a CI runner's) is not systemd's, and there nothing
changes. Where it is (or systemd cannot be asked), on Linux the worker first starts itself again in a scope of the
person's own manager (`systemd-run --user --scope`) and the copy does the update; either way it upgrades before it
stops the server, so the manager's restart is of the new release, and the copy waits for that restart (where the
service's `Restart=` makes one: `always`, `on-success`) and joins it, never racing it: measured, a server of the
worker's own started first was found by each of the manager's restarts, which ended at once until systemd's start limit
stopped the service. Where the worker cannot leave (a system service reaches no manager of the person's), it is ended
at the stop, the manager restarts the server onto the new release, and that server keeps the attempt `installed`.

0.11.12 to 0.11.17 update in place too, with none of these steps: that is the failure above. Also built and
left unreleased: a second copy of each release beside the installed one, switched to by a pointer every `cad`
reads. It avoided the failure, and cost code of our own (a store of releases, a module no update could ever
replace, a check of each release, a tidying, a `uv` dependency); stopping cad's own processes makes uv's own
update safe instead.

**What it costs.** Where a release is held open by a process the worker cannot stop, the update fails (cause
`cad_running`, or `in_use` for another program's) and is tried again later. Under a service manager whose
`Restart=` starts no stopped server (`no`, `on-failure`), the new release's server runs in the worker's scope, outside
the service, which stays stopped until it is started again after `cad stop`. Where the new release does not start,
the manager restarts it until its start limit fails the service (measured: five restarts within two seconds of the
stop), the worker waits out its bound (the service's restart delay and 20 seconds) and puts the release before back
in its own scope, outside the failed service: back inside it only by `cad stop` and a start of the service, which the
worker does not do (it never drives the service manager, which it may not for a system service, and while it switches
a start of the release before stands aside). A worker that could not leave the group skips what follows the upgrade
(the check, the way back), and a release that does not start is left in place. A computer without
uv, or with one cad cannot find (a Windows batch shim alone), does not update itself; `cad doctor` says so. A plain
`uv tool install cad` keeps no range, so the update takes the newest of all, a new major version included. A computer
that 0.11.12 to 0.11.17 updated keeps the range their update wrote (`cad>=X,<1`), as one the bridge set up does (`cad<1`),
and where that range alone keeps a newer release out, cad's update installs cad over uv's record in place
(`uv tool install --upgrade cad`), which replaces the range with `cad` alone
([Before the first release of a higher major](releases.md#before-the-first-release-of-a-higher-major)). A
release needs the installed cad's Python: where a newer release asks for a newer Python, uv upgrades to
nothing, the attempt ends `current` and says what holds cad back, until the person installs cad again. The cache holds the kernel
environment of the release that runs; the server's tidying removes those made for another release, never
one a process runs from.

## One line installs cad

**Decision.** `uv tool install cad`, with no version, no range and no Python, is the one way we tell
anyone to install cad, and it never changes. Every skill's Setup block runs it with `--force`, `uv
tool install --force cad`, where `cad --version` fails (a cad an update left unable to run: the line is
the update's own repair) or `cad` is missing or older than 0.11.12, the first release installed this way
([The shared blocks](writing-a-skill.md#the-shared-blocks), held by
`tests/python/global/test_skill_requirements.py`). Where cad is older than the release a skill was
written for, the block has the agent run `cad update` (the owner's word, November 2026: a plugin store
updates the skills before cad restarts onto the release, and a cad whose updates are off or failing
never catches up by itself); `cad update` says why where it fails. No
skill runs the install command. cad's `requires-python` has a floor and no upper bound.

**Why.** A skill deals with cad alone: the install command changes every agent app on the computer,
which is the person's call, not an agent's. A line with no version and no Python works on whatever
Python uv picks, and leaves a person's own `uv tool upgrade cad` working. `--force` is there because
an agent runs the line on a computer it knows nothing of, and only with it does the line install
the newest release whatever is there: plain, uv leaves a cad it installed earlier as it is (it says
`cad` is already installed, and ends well), and stops at a `cad` file it did not write. Tried on uv
0.5.20 to 0.13.10, each case; `cad@latest` and `--upgrade` take the newest over uv's own install,
and stop at that file like the plain line. It is the line cad itself gives where it must be
installed again.

**What it costs.** uv chooses the Python, so cad cannot count on one: where the server's Python is
newer than the CAD kernel's builds, the kernel's environment is made on an older Python uv fetches.
An upper bound on Python would make a resolver on a newer Python fall back to an old release with no
`cad` command, so there is none. The `cad` name and that line are fixed for good.

## PyPI says when, uv says what

**Decision.** cad asks PyPI, at most once an hour in the background (the hourly check, which any cad process
outside a sandbox starts), which release is newest:
its index page for cad (`pypi.org/simple/cad/` as JSON, PEP 691: the standard every index answers by, and the
page uv itself resolves from), the newest `X.Y.Z` with a file that is not yanked. That
answer is only the sign that there is something to take: it shows the update button, and the check that
read it begins the update. What is installed is uv's to say, as the update begins: uv builds
`cad@latest` in its cache, and the worker runs `uv tool upgrade cad`. `cad update` does the same, at
once. A release is held back by yanking it on PyPI. 0.11.12 to 0.11.18 read the version feed instead
(`api.texttocad.dev/v1/releases`), and the releases before them its frozen address
([The version feed](releases.md#the-version-feed)); both stay as they are.

**Why.** PyPI is what uv installs from, so one source says what is out and what is held; a feed of our
own in front of it was a second place to keep right and a service every automatic update depended on.
And uv already knows which release to take: the newest on the index the person gave it, under their
settings, never one yanked. Naming the release ourselves (`cad==X`) worked against that: uv installs a
yanked release when it is asked for by name, and a start goes by PyPI as last read, which can be days
old on a computer that was off, so a release yanked since would still have been installed. The feed's
hour and its list of holds were a brake before an update could be undone; a yank does the same for
every installer at once (uv, pipx, the install command, `uv tool install cad`), needs no deploy, and
with no release named it holds at the moment of the install, not of the last read. The feed's other
guard, naming a release only once all four of its projects were on PyPI, is not needed either: the
other three are empty aliases cad does not install, and a release that cannot be installed yet fails
cleanly, since uv builds it in its cache before anything is touched. `cad`'s project also lists
another owner's releases of 2020 (0.8 to 1.1.2), every one of them yanked, so none is read or taken.

**What it costs.** A release reaches computers within the hour it is on PyPI, with no hour in which
to stop it before any does: a bad one is yanked as soon as it is seen, and one a computer took stays
there until the next release (nothing moves back). cad's view of what is newest is pypi.org's, and
uv's is the person's index: where they differ (a mirror that lags, a setting that hides new releases),
the update begins, finds nothing newer and ends `current`, tried again by the schedule. Each computer
asks PyPI about once an hour, a request of about 40 KB that PyPI's CDN serves. With no answer from
PyPI, no automatic update starts, and what was read last stands.

## Notices reach what a release cannot

**Decision.** The project can post notices: one line of text, and a link where there is one, for
every cad older than a release the project names, posted and taken down in the API's settings without a
release, at an address of their own, `api.texttocad.dev/v1/notices`, which cad reads beside PyPI at most
once an hour ([Posting a notice](../../apps/api/README.md#posting-a-notice)). cad says each after a command's
own output at most once a day, lists it in `cad doctor`, and the viewer shows it as a card the person
dismisses. It is dormant: with none posted, every command, `cad doctor` and the viewer are as they were,
and the version feed of the releases before it never carries one. A notice is text only, shown as text,
its link only on texttocad.dev or the project's repository over https; cad checks it again by the API's
rules, and nothing in it is ever run.

**Why.** An update cannot reach a cad whose update is broken, and a change of how cad installs can leave
computers behind that no release can fetch. Only code already shipped can show words set later, so the
channel has to be in releases before it is needed. Text and our own links, and nothing run, keep the
feed from being a way to make a computer do anything.

**What it costs.** Releases before notices existed never show one. A notice reaches a computer only
through the hourly read by a running cad server, so allow about an hour, and up to a day more
for a line a command already said; a computer with the check turned off (`CAD_UPDATE_CHECK=0`) shows
none. The answer is the same for everyone, so a notice is said to every cad below its release,
whatever is wrong on each.

## Always the newest release

**Decision.** cad installs by itself the newest release there is, a patch, a minor and a new major
version alike (the owner's word, November 2026: holding a major back is not worth what it costs). No
part of cad names a release to install or sets a bound: the automatic update, a typed `cad update`, the
viewer's button, the repair (`uv tool install --force cad`), the install command and `cad plugin install` (the plugin from `latest`) all take the newest. A
person who wants to stay on a release pins it (`uv tool install cad==X`), which cad
respects, or turns automatic updates off.

**Why.** Holding a major needed a bound worked out from the release that runs, a release named to uv
(`cad==X`), a second answer from PyPI (each major's newest), a line saying a higher major is out, a
refusal to install over one, and a plan for moving computers across later; and naming the release
defeated a yank ([PyPI says when, uv says what](#pypi-says-when-uv-says-what)). Taking the newest is
what `uv tool install cad` and `uv tool upgrade cad` already do, so cad's update is uv's own, with
nothing of ours to keep in step. A release that breaks comes with a migration guide whatever its
number, as a breaking minor below 1.0 already does, and the skills tell the person when cad is a
version ahead of them. Where a release needs words on every older computer, a notice carries them
([Notices reach what a release cannot](#notices-reach-what-a-release-cannot)).

**What it costs.** A breaking major reaches every computer by itself, as a breaking minor does today:
the migration guide and [replaced, not kept](#replaced-not-kept) are what stand between a release and a
person's work. A
computer whose uv record holds a range an earlier release wrote (`cad>=X,<1`, `cad<1`) would stay below
the next major, since `uv tool upgrade cad` keeps to uv's record. So where uv built a newer release than
the upgrade took, and the record's range only caps the major, the worker installs cad over uv's record
in place (`uv tool install --upgrade cad`, made safe as the upgrade is), which writes `cad` alone and
takes the newest; the environment stays where it is. A range of that shape a person wrote themselves is
replaced too: the way to stay on a release is a pin, `cad==X`. Any other range is the person's, and
kept.

## Who updates which copy

**Decision.** cad and the plugin update separately. A global install of cad updates itself, on by
default (`cad update auto off` stops it). `cad update` updates cad now, with or without a server running
and with automatic
updates off too, and touches nothing else. The viewer shows an update button while a
global install is behind a newer release (the CAD app never does: it runs at its plugin's release), automatic updates on or off: a click is
the same request as `cad update`, which updates in place and restarts in
one step (or only restarts, where the release is installed already); an update that failed, automatic or
not, says why in the viewer's alert card, in plain words, and what to do, with `cad update` to copy,
until another attempt begins; put away, it waits behind its icon in the navbar. A person's own update (the button, `cad update`) spends none of the
tries the automatic update has for a release. A cad that is not a global install, such as one installed
with pip into a project's own Python, never updates itself, and shows no button.

On the command line, a global install with automatic updates on that has stayed behind a release
for three days says so: one line on standard error, after a command's own output and
at most once a day, with both releases, what to do, and why where an attempt failed or none can
begin. Never in a command's output, never under
`--json`, and never with automatic updates off. `cad doctor` says where cad runs from, and why its update is not working, and ends with the one
thing to do next. Each cause has one line of what to do, the same in `cad doctor`, in that line and
at the end of a failed `cad update`; where the way out is to install cad again, it names the command
of whoever installed it.

An automatic update that does not install is tried again, and never given up on: an hour after a
release's first try, then 2, 4, 8 and 16 hours, then once a day, and no more than four attempts in a
day of any release, a typed `cad update` among them (it spends none of a release's tries). The tries
are counted for each release apart from the record of the last attempt, so a newer release starts
afresh, and a server of another release, an older one too, never sets the count back. A try that
fails leaves cad as it was, or repairs it: the release was not downloaded, or did not run when it was
checked and the one before runs again. The
one release not tried again by itself is one whose server did not start once cad was updated to it:
cad went back, and waits for the next release ([forward only](#forward-only)).

The plugin is `cad plugin install`'s, the one command that installs it: in every agent app it finds,
the plugin installed or updated with that app's own command, then our older copies there removed, and
nothing else. It never runs the hosted install command and never changes `cad plugin update auto`.
`cad plugin update` is its hidden second name, the one 0.11.12 and 0.11.13 gave the run, kept for
their skills and scripts. The plugin is up to date for a release only where every app found went well:
a run keeps cad's release only where no app it found failed (none found counts) and the cad that ran
it is the computer's global install. A run where one app failed still exits 0, but keeps no release;
a run of a cad from anywhere else, such as the newest release from uv's cache, does the work and keeps
none, since its release may be one the installed cad has not reached.

The switch is off until the install command a person ran turns it on, as its last step, with the
installed cad's own `cad plugin update auto on`; where the plugin's step went badly, that call says
so (`CAD_INSTALL_FAILED=1`, read the same way by 0.11.12 and 0.11.13) and no release is kept. Where
cad is newer than the release the plugin is up to date for, or a run of the global install that went
badly left its release owed one, cad's server runs `cad plugin install` once, a minute after it
starts at the earliest and never while a run is going: the install command that just updated cad, and
so restarted the server, does the work in that minute. The rule asks what cad is, not how it got
there, so a typed `cad update` or `uv tool upgrade cad` by hand brings the plugin along as cad's own
update does. A server's run, named by `CAD_PLUGIN_SERVER_RUN`, has 15 minutes: each command it runs
is stopped when they are up, with all it started, and no further app is begun; a run still going a
minute past them, because a step never came back, is ended by a thread of its own, counted as
stopped, which frees its lock. A failed run, and one where any app failed, is tried again an hour or
more later: three runs at most for one release, counted for that release whichever server began
them. 0.11.12 and 0.11.13 name their server's run `CAD_INSTALL_ATTEMPT`, which everything their hosted
install command starts inherits, so the install command takes both names out of every cad command it
starts. A plugin store (Codex's directory,
Claude's) updates the copy it installed.

No path loops. The install command runs `cad update` (a person's run alone), `cad plugin install` and
`cad plugin update auto on`, never `cad plugin update` alone (on 0.11.12 and 0.11.13 that runs the
install command) nor `cad setup`; `cad plugin install` runs each app's own commands and nothing of
ours; the switch keeps a setting and runs nothing; `cad update` runs neither. The only way back to the
install command is an older release's server, bounded as above
(`tests/python/global/test_no_install_loops.py`).

One run at a time. A run holds a lock in cad's state folder from its start to its end, and tries for
it for two seconds first. A second run waits; one a server began runs nothing and is tried again as a
failed run is, and a server begins none while the lock is held, spending none of its tries. cad's own
update does not wait for a run: on Windows it stops it with every process of cad's environment, and a
later run begins again.

**Why.** People install and forget, and they should get our fixes without being asked. Nothing of
ours asks a person to update in their way: in blind tests, agents would not install without the
person's say-so, and a prompt the person must act on is one most people ignore. The one exception is
the update button, which the maintainer chose to bring back as 0.11.1 had it: automatic updates fail
on some computers (a file in use, a full disk, an installer's setting that hides the release), and a
person there, left behind with nothing to see, needs a way to see why and to fix it. It stands where
the person already looks, offers the update the automatic one would make, blocks nothing, and is the
only thing of ours that asks. The line on the command line is the same thing for a computer that
never opens the viewer, where an agent reads it: it speaks only where cad was to update itself and
has not for days, so it reports a fault and asks for nothing a person did not already choose. A
person who turned automatic updates off chose the release they have, and an agent that read "run
`cad update`" there might run it against that choice, so they are told nothing. A command does what it says: `cad
update` updates cad, `cad plugin install` installs the plugin, and only the install command, which the
person runs to have text-to-cad, opts them in to the plugin following cad. The plugin's update is the
code of the installed cad, the release that was tested, and nothing is fetched from our website to
run it. Two runs can meet (the server that starts after the install command updated cad), hence the
lock; a run that hung for good would hold the lock for as long as its process lived, hence the hard
stop. A run where one app failed
keeps no release, or the server would not try that app again until the next release. cad's own update
once tried a release twice and then waited for the next release, which left computers on an old cad
for weeks over a failure that had passed (the network, a file in use); a wait that doubles keeps one
that never passes to a run a day.

**What it costs.** The plugin's install is only as new as the cad that runs it (the first decision).
The button is a standing blue icon on every page of a computer that is behind, which a person may
ignore as they would any prompt; a failure it says stays on every page, put away behind its icon once closed.
The line on the command line costs a `cad` command a few small files read, and one line a day in an
agent's context on a computer that stays behind; with automatic updates off, a cad left behind says
nothing on the command line at all.
Released 0.11.12 and 0.11.13 still download the hosted install command and run it unattended, as their
`cad plugin update` and after their own update, and so does the bridge:
[SECURITY.md](../../SECURITY.md) says so, and nothing shipped later can change them. An app that
fails for good costs up to three background runs a release, each running every app found again. The
hard stop cannot end a process none of whose threads runs (one a signal stopped). A cad whose update
fails for good tries it again by the hourly check, up to once a day, for as long as it stays behind, and each
try restarts the viewer once no page of it is in view. A store's copy of the skills lags
cad by however long its store takes.

## Updated when nothing is in use, or at a person's ask

**Decision.** cad updates itself in the background, once nothing of it is in use, and at once at a person's
ask (`cad update`, the viewer's button). Any `cad` process outside an agent's sandbox that finds the last
check an hour old or more starts the hourly check in a process of its own, detached, and never waits on it:
a command as it begins, and the viewer service as it starts and as it tends itself, which, staying up,
repeats it hourly. The hour is taken in one step across processes, so one process starts it, however many
find it due at once. Inside a sandbox nothing is started and nothing is said. Where the check finds a newer
release and automatic updates are on, it begins the update; with them off it only notes the release, for
the button and `cad update`. The update's worker then waits, with no deadline, until no page of the viewer
is in view (the viewer counts its browser pages' event sockets, which a page closes while it is hidden; a
dropped connection counts as closed) and no `cad` command runs (a lock the operating system holds: every
command holds it shared while it runs, the worker takes it exclusively for its switch, and a command that
starts during the switch waits for it, then runs on the release installed). Only then does it stop the
viewer and switch. Nothing waits on a script's build workers, which run from environments of their own, and
nothing stops them. A person's ask waits for no page, only for the commands running. A viewer's start is
never an update.

The button is a small icon and nothing else, always the last control at the navbar's right end, over the
home as over a file. It has one state: where a release is out it is a download arrow that says "Update", and
one click updates in place and restarts. Nothing opens, by itself or on a click.

**Why.** The restart is the one part of an update a person can feel: a page they are looking at loses its
server, says so, and reloads; a command cut short fails. So the update waits for exactly those two, by
facts the system keeps rather than by how busy or idle the viewer looks: a page in view is an event socket
open, and a command running is a lock held, which the system lets go however the process ends. A rule by
idleness can be held off for ever by anything that keeps talking to the viewer (a busy agent, a CAD app view
that syncs every second, a feature added later), and it held cad's own update off silently. An earlier rule
updated only at a person's ask or as the viewer next started, which left computers whose viewer was never
restarted on an old release for weeks; the viewer no longer runs builds, and a command needs none started,
so a start is no moment of its own. No deadline forces the update: a page left in view keeps it waiting, and the button still
offers it. Getting a release ready in the
background was built first, with a "Restart to update" state, and taken out: it needed a second copy of cad
beside the one that runs, which the in-place update does not make. The button is what the apps people use
every day show: a quiet mark, always in the same corner, that an update is there (Discord's arrow, Slack's
badge, Spotify's dot). A wide labelled button, which shouted from the navbar, and a prompt that asked Later
or Restart on every click, were built first and taken out on the owner's word. Anything that
opens by itself over a model someone is looking at interrupts them, so nothing does.

**What it costs.** A computer with a viewer page always in view stays on the release it runs for as long as
that lasts: the button shows the update, and after three days the stayed-behind line and `cad doctor` say
so. A click on the button stops what is in flight and reloads the page with no further question. A command
that starts during the switch waits for it, seconds; on Windows, which cannot replace a file a process has
open, the switch ends every process of cad's environment, such a command among them. The first update from a
release before the lock waits on no command of that release, which holds none. The CAD app shows no button:
an agent app's view is the agent's, and `cad update` is a person's ask there.

## Forward only

**Decision.** Nothing installs a release older than the one installed: not the install command, not
cad's update. An older starter never replaces a newer running server; it joins it. The one way back
is at the update itself: where the release it has just installed does not run, or its server does not
start, the worker moves back to the release before by the same `uv tool upgrade` and it runs again. After
that there is no automatic way back.

**Why.** A way back is machinery that must work on every computer when something has already gone wrong,
so it is the update's own upgrade, run backwards (kept to the release before and tried once). Past it,
yanking the release on PyPI and shipping a fix is simpler and reaches everyone.

**What it costs.** A release that starts and then misbehaves stays on the computers that took it until
the next one. A release whose server does not start on some computer is not tried there again by
itself: that computer waits for the next release, or for a person's `cad update`. A person who wants
an older release installs it by hand, with automatic updates off
([Staying on an older release](../install.md#staying-on-an-older-release)).

## Replaced, not kept

**Decision.** A `cad` command or option the skills used is replaced, not kept: its old spelling answers in
one line with the new one. A library spelling keeps working, with a warning, for at least one minor
release. Nothing another program calls (an installer, an earlier release's updater, an agent app's
launch) is removed before its replacement ships. A breaking change comes with a migration guide. The
old spellings the command answers are one table (`cad/_cli/__init__.py`'s `_hint`), each with a
test; the change that replaces a command adds its row and says which releases' skills typed it.

**Why.** cad moves to the newest release on every computer, while a store's copy of the
skills can lag by weeks. An agent that runs an old spelling reads the one line and runs the new one, so
those skills keep working without the old code staying: a hidden command that still runs is code no
skill reads and every change must keep. A program reads no line, so what a program calls stays until
its replacement ships. A model's script is a person's own code, which keeps running a release at least,
its warnings naming what to write. A test once replayed every command of the last 30 days' skills
against the command line; it was removed, because it measured the 30 days back from the newest release
tag and so held a removal the owner had decided on until some later release was cut.

**What it costs.** An agent following older skills spends a turn on the line. A person's own scripts
that run `cad` commands meet the same lines after an update and need an edit; the migration guide says
which. A model's Python imports and a person's data keep tiers 2 and 3 of
[law 14](../design/laws.md#the-design-laws).

## The install command gets cad, and hands the apps to it

**Decision.** `scripts/install/install.py`, behind `install.sh` and `install.ps1`, takes no options,
carries no cad version and knows no agent app ([scripts/README.md](../../scripts/README.md),
`install/`, lists what it does). It makes sure uv is there, installs cad only where none is installed
or the one there does not start, and puts the folder of a cad it installed on the PATH with uv's own
`uv tool update-shell`. Where a person ran it and a cad that starts was there, it runs that cad's own
`cad update`, and says what came of it in one line; run by cad, it updates no cad.
Then it hands over: that cad's `cad plugin install` does everything in the agent apps. Where the cad
there has no such command (0.11.12 and 0.11.13), or cad could not be installed, the newest release's
runs instead, once, from uv's cache (`uv tool run ... cad@latest plugin install`), keeping no release.
It never stops to ask the person anything, and starts no server. A run that fails where no working
cad can count it sends one anonymous report of the stage that failed
([What it sends](../install.md#what-it-sends)); a run cad started says nothing of it, and sends one
only where cad's settings show the person was told what cad sends. The docs site serves the script,
so a production deploy of the site is refused until PyPI's newest cad has `cad plugin install`
(`scripts/release/newest_cad.py`). cad's table of apps (`cad/_plugin/apps.py`) is the only
list of apps and of past layouts in the repository.

**Why.** What is left in the script is what cannot be in cad: there is no cad yet, or the one there
does not start. A person who runs the install command is asking for the newest of everything, so it
updates cad as well as the plugin; run by cad, it has no reason to, since cad updates itself. One
behaviour for the apps means one thing to test (`tests/python/global/test_install_script.py`), and
running it again is how a broken install is repaired. A failure before any cad runs was one nobody
saw; a report of the stage is the least that shows it, sent only once a person was told. The script
goes live with the site and hands over to PyPI's newest cad, so served before the release that
carries the command, every install would fail: the deploy asks first.

**What it costs.** The script still has no version: one copy must work with each release that has
`cad plugin install` and, through `cad@latest`, with the two that do not. Those two and the bridge
run it unattended, so what they read of it never changes: no options, exit status 0 only where the
run ended well, and the report it writes where `CAD_INSTALL_REPORT` names a file. The bridge reads
that report, never the exit status. The bridge of 0.11.12 to 0.11.14, with cad installed, takes a
run for a failed one only where a value of its `apps` says `failed`; so where the plugin's step
ended non-zero and named no app as failed, the script writes `"plugin": "failed"` there itself, and
that bridge runs it again later. A later release's takes a run that installed cad as done, and
leaves a `failed` there to the plugin's retry (the bridge, below).
While PyPI's newest cad has no `cad plugin install`, nothing of `main` can be deployed to the
production site, a fix to a page included: only a preview. A person's run updates a working cad at
once from PyPI, under neither the feed's hour nor a hold. cad's table is long, and many of its rows
follow vendor documentation we cannot run here; a row that is wrong fails for that app alone, until a
release of cad corrects it.

## The bridge for 0.10.0 to 0.11.11

**Decision.** Releases 0.10.0 to 0.11.11 shipped an updater of their own, which installs a newer
release the old way and runs its hidden `cad setup --engine-update`. The new cad then runs the
hosted install command once, which installs cad as a uv tool, hands the apps to that cad's `cad
plugin install` and turns `cad plugin update auto` on. A computer whose apps got text-to-cad only
from a plugin store gets the new cad alone: running the install command there would put our plugin
in apps the person never asked us into. There, and where the install command failed before it
installed cad, the new cad installs itself with uv, and that cad updates itself from then on. Where
the new cad arrived by the uv line on a computer the install command set up before, cad runs the
install command once. The code that does this is kept apart and marked (`cad/_compat/bridge/setup.py`),
so that a later release deletes it in one change.

The bridge's run of the install command is done once its report says cad is installed, whatever the
apps' steps did. Where one failed (an app's, or the plugin's step as a whole), that is left to the
plugin's ordinary retry (who updates which copy, above): the computer is marked as owed a run for
the release, and the retry, held back while the bridge's run is owed, then runs `cad plugin install`
at most three times for the release, an hour or more apart, and three more with each newer cad. Only
a run that did not install cad (its cad step failed, it wrote no report, or it could not start) is
run again: an hour later at a server's start, then once a day, at most 30 times in 30 days. Until
0.11.14 an app's failure kept the run failed, and so retrying, too.

**Why.** That updater cannot be changed, and it is the only way those computers reach the new design
without a person doing anything. The run is there to bring a computer onto that design: cad
installed globally, its updates on, the plugin's switch on. Once cad is installed that is done, and
an app that fails is the failure any computer can meet, which cad already retries one way, bounded
for each release. Kept failed for it, the run ran every app again each day for up to 30 days, held
the ordinary retry back the while, and was counted as failed where cad was installed; and some apps
fail for reasons no run of ours can fix: an app release that fails every git install by itself, or
one nobody is signed in to.

**What it costs.** A few commands stay for those releases: `cad setup --engine-update`; plain
`cad setup`, which a `cad update` typed on those releases runs; and, for the short forms `cad status`
and `cad stop` their skill text uses, a line naming `cad server status` and `cad server stop`. An app that fails in the bridge's run gets three tries a
release, not one a day: one that would come right by itself within the month waits for the next
release of cad, or for a person's `cad plugin install`. The bridge's run is counted as done where an
app failed; the app is counted by the run of `cad plugin install` that met it, as any run's apps
are.

## Old releases are carried through the newest 0.11

**Decision.** The old address of the version feed, `api.texttocad.dev/v1/versions`, which every
release from 0.7.12 to 0.11.11 reads, is frozen: it names the newest release below 0.12.0, in the shape
it always had (`latest` alone), under the feed's hour and holds. The releases 0.11.12 to 0.11.18 read
their own address, `/v1/releases`, and later ones PyPI itself ([PyPI says when, uv says what](#pypi-says-when-uv-says-what)). A computer on an old
release reaches the newest 0.11.x, whose bridge brings it onto the design that updates itself, and
that cad goes on from there.

**Why.** Releases 0.11.0 to 0.11.11 install by themselves exactly the release the feed names, but only a
patch of their own minor: the day the feed named 0.12.0, every computer on 0.11.x would stop updating by
itself. Releases 0.10.0 to 0.10.4 install what it names on a click, with no rule on the number. The
newest 0.11.x carries the bridge, and nothing shipped can be changed to read anything else.

**What it costs.** The last 0.11.x must stay on PyPI, with its bridge, for as long as old computers
run. No old computer ever installs 0.12 or later directly: it always goes
through the newest 0.11.x first. Two addresses are kept by the service, and the old one never changes.

## No version left behind

**Decision.** As many past releases as reasonable can reach the latest. Releases 0.10.0 to 0.11.11
get there through the bridge. Older ones get there when a person or an agent runs the install
command, which installs cad and has it remove what they left behind. The install command, a README
that says how to install and the version feed stay where they are, because old releases point
people and agents at them.

**Why.** People install and forget. A release that strands its users leaves them with bugs we have
fixed and a support load we cannot see.

**What it costs.** cad carries the cleanup of every past layout in the agent apps
(`cad/_plugin/`), the install script that of the `cad` command 0.10.0 to 0.11.11 wrote, a few
addresses can never change, and whatever else changes must bring the earlier releases along
([What must stay the same](releases.md#what-must-stay-the-same); the paths to check a change
against are [No version left behind](releases.md#no-version-left-behind)).

## Browser first: the MCP server only where its view is verified

**Decision.** The CAD MCP server ships to, and offers tools to, one app: Codex, where the CAD tab is
verified as solid. Only Codex's manifest names the server. Every other app gets the skills alone, and
its agent shows a model in the app's own browser or by a link, as the skills say. A server someone adds
to another app by hand is offered no tools either, whatever the app says it supports.

**Why.** Inline cards are small and scroll away with the chat; only Codex's tab is a proper view. Of the
other apps, Cursor shows cards inline only, Claude Code's cards are broken, and nothing else is verified.
Apps claim support they do not have, and their support changes between versions, so the server trusts
what was checked in the real app rather than what an app declares.

**What it costs.** Cursor loses its working card and shows a model in its browser instead. Where
nothing has started the viewer, a command that needs it tells the agent to run `cad viewer`; in
an app that sandboxes the agent's shell, that needs one approval, for a server that listens on a
loopback port (`127.0.0.1`, 3245 by default).

**Adding an app back.** Verify its CAD view in the real app first. Then add its manifest's server entry
and its name to the server's rule (`cad/_mcp/host.py`), in one change.

## No hooks, no pre-approved tools

**Decision.** No manifest of ours declares a hook, and no skill declares `allowed-tools`
(`tests/python/global/test_plugin_manifests.py`, `test_skill_requirements.py`). Nothing starts cad's
viewer when a session opens: `cad viewer` starts it, which a command that finds none tells the agent
to run (`the cad viewer is not running: run cad viewer`), or `cad mcp`, Codex's server line. Every copy of the plugin, the one a person installs by hand and each listing's, carries
the same skills, byte for byte (`test_plugin_branch.py`).

**Why.** The copy people install by hand should be the same skills a listing carries, and Claude's
plugin directory refuses hooks and `allowed-tools` from an organization it has not verified. A hook
fails wherever cad is missing or old, and only its declaration can be tested. `allowed-tools`
pre-approves a command only during the turn that loads the skill, and made Claude Code ask before
loading the skill at all. Current Claude Code terminal sessions start in auto mode, where routine
commands are not asked.

**What it costs.** In Claude Code's manual permission mode each new `cad` command asks once, and the
first command of a session may be told to start the viewer.

## No Skills CLI route

**Decision.** `cad plugin install` and the guide never use the Skills CLI (`npx skills`). Agents
without a plugin command get the skills copied into their own skills folder.

**Why.** The Skills CLI wrote one shared folder, `~/.agents/skills`, that several apps read beside
their own plugin, so people saw every skill twice. Each agent's own folder is read by that agent
alone.

**What it costs.** An agent that reads only the shared folder, such as Zed, has no route.

## Inside a Windows app's package, say so

**Decision.** Inside a Windows packaged app (the Claude desktop app, Codex's Store app), Windows can
keep what uv writes under AppData in a private copy only that app sees. We do not work around it for uv:
where uv cannot set up Python there, `install.ps1` prints one line: run the install command once from
PowerShell opened from the Start menu. `cad viewer` and `cad doctor` name a uv folder in an
app's private copy, say why it matters, and say to delete it in File Explorer; cad never deletes it.
cad's own server and update worker, started from inside such an app, are started outside it by Task
Scheduler (`places.outside_package`): a task of the person's own, with no trigger and no password, that
runs once, starts them detached and is deleted. Where that cannot be done, they start inside the app,
and the update refuses to run there.

**Why.** uv, pip and CPython document the problem and stop: detecting and saying what to do is what
they do. The lines say File Explorer because a delete from inside the app does not reach the folder:
`Remove-Item` there reported the folder gone and left every file, and the same delete from outside the
app removed it (both measured). The server and the update run uv on the installed cad, so they must not
run inside a package. The desktop-app breakaway attribute did not take effect from inside a test package:
the process started with it stayed packaged and wrote into the private copy. A task is started by the
scheduler, never as the app's child: its process ran outside the package and wrote into the real AppData,
about a second after the task was made, with no prompt (all measured).

**What it costs.** On such a computer a person may have to run one command or delete one folder by
hand.
