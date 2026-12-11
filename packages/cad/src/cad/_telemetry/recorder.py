"""cadgen's telemetry: usage counts and crash reports from the processes that do CAD's work --
``cad-mcp`` (the CAD app in an agent app), ``cad viewer`` (the browser viewer), every ``cadgen``
command, whose exports and snapshots the engine runs, and the engine's daemon, which counts the model builds
it answers (a model's own process counts nothing): how many people use
CAD, how often, what they make, how it goes and where cadgen's own code fails -- counts, times,
metadata and crash signatures, never what anything says. A ``cadgen`` command sends nothing itself:
it keeps what it counted (itself, a build, a snapshot, a drawing, a crash) beside the settings, and says, once,
what is sent (``notify``).

What is sent, at most every five minutes while there is something new and once more as a process
exits, each batch under an id of its own and stamped with the time it was made:

- who, by random ids only: an install id made on this machine, an id for the sending process, and one
  for the batch, so a batch sent again is never counted twice;
- what runs: which process (``app``, ``viewer``, or ``cli``: what ``cadgen`` commands and the daemon's
  model builds counted, a batch of its own from whichever process sends it), the version that counted it
  (``installation_version``: a release's, or a development install's ``<version>-dev.<time>``) and the agent app
  that ran what it counted (``app``, detected: the MCP handshake's client name, else the markers an app sets in its
  shell, else ``unknown``; ``cad/_viewer/host.py``'s ``app``) -- one batch for each version and app
  a window counted --, the operating system and processor, and from the apps the agent app's name and version
  as its handshake says them and how that app shows CAD (tabs, inline or text) -- or, from the browser viewer,
  ``cad-viewer`` and ``browser``; a ``cli`` batch names no client;
- ``tool`` (the CAD app): how many times each CAD tool was called, and how many of those failed -- a call
  naming no tool of cadgen's counted as ``cad_unknown``'s (``UNKNOWN_TOOL``), never by the name it sent;
- ``tool_failure`` (the CAD app): how many of a tool's calls failed for each reason (``FAILURES``): one
  word cadgen chose where the call failed -- the caller named no file, or no view; the viewer that did not
  start; cadgen's own bug -- never the failure's message;
- ``view`` (the apps): how many times a CAD view was touched by a person or switched models --
  time spent looking at a model calls no tool, and is use all the same;
- ``files`` (the apps): how many distinct models (kind ``model``) and files of each format (``xbf``,
  ``step``, ``stl``, ...) a CAD view showed for the first time that day -- told apart here, by path
  (a model by its id), and sent as a number;
- ``build`` (the engine's verbs, and the daemon's builds): model builds (kind ``model``) and exports (the
  destination format), by who asked (``VIAS``),
  how each ended (``OUTCOMES``: failed, lost its worker, or stopped by whoever asked; a model build failed only
  for the system's reasons, ``SYSTEM_FAILURES``), how many took their xbf whole without building, and how long
  they took;
- ``build_failure`` (the engine's verbs): how many of those failed for each reason (``BUILD_FAILURES``),
  one word decided where the build failed (``build_failure``), from what the error is and whose code
  raised it -- the model's, the CAD kernel's under it, cadgen's, the machine's (no kernel process the
  engine could start) -- never from its message; a failure the engine answered in words alone is told by
  the type it answered with, a refusal only where that type is one;
- ``snapshot`` (the command that rendered it): for each source kind (``model`` or a file format), how many renders, how many failed,
  and how long they took;
- ``snapshot_failure``: how many of those failed for each reason (``SNAPSHOT_FAILURES``: a refusal, a file not
  there, no kernel process to draw in, a picture not drawn...), decided as
  the snapshot failed (``cad._telemetry.observers``), and for a refused request which part
  of it the refusal named (``SNAPSHOT_PARTS``: the display's mode or its clip, the camera, the size, the
  source...), a word cadgen chose where it refused, never the value given (``none`` for any other
  reason);
- ``feature``: how many builds made an assembly or declared mesh exports, snapshots posed joints or
  played an animation, engineering drawings were made, CAD views' Quick Edits were sent, and ``cad run``s
  and ``cad build``s ran a program that uses Blender (``FEATURES``);
- ``command`` (the ``cad`` command, ``cad._cli``'s ``_count``, schema 14's): each command that ran, once, as its process
  ends it (``cad run`` as it hands its process to the program it runs) -- its words as the command names it
  (``export``, ``kicad drc``: ``COMMAND``), the options its own parser matched on its command line, each by its long
  name (``--json``; ``cad._cli.parser.noted``: a name of the parser's own, never the value given, a positional or a
  word the parser does not take), sorted and joined by ``,``, and how many such runs failed, by their exit status;
- ``health`` (the engine's daemon, counted with the build it answered, or with the export or the snapshot whose
  answer it came with): warm workers started, crashed and retired (``refusals``, builds refused for want of
  memory, is always 0: nothing is refused);
- ``control`` (the apps, told by their pages): how many times a person used each of a CAD view's controls
  (``CONTROLS``: a tool, a tool's mode or setting, a Display or Preview setting, a menu item, a button), and
  for a tool that stays on (the tool in hand, Preview) the whole seconds it was on -- a name of the page's
  closed list, never a value typed, a setting's value (unless that is a name of the list: a render mode,
  an axis) or anything of the file's;
- ``exception``: a crash in cadgen's own code (``signature``), and how many times it happened that
  window -- where (``WHERE``), the error's type, whether the process went on, and its innermost frames
  in code that may be named: each a file inside our packages (``cad/<path>``, ``cad_server/<path>``), the standard library or one of our
  dependencies (a page's: its script asset), a function and a line, the person's own code a bare
  ``<user>``; a build worker that died, its exit status; the engine's kernel processes unavailable, which
  failure it was (``KERNEL_CAUSES``), once per failure however many calls it answers. Never the error's
  message. Each process reports its own: the CAD app's and the viewer's by their recorder (``Recorder.crashed``),
  a command's and a worker's kept with its counts (``report``), and a page's go to the server that served it -- never one in none of the page's scripts, which a script
  the browser runs in the page threw (an extension's: ``crashOf`` in @cad/core);
- ``arrival`` (``arrival``): how a computer got to this version, one event for each step that ended -- its ``cad
  setup`` (``setup``: ``ok``, or ``failed`` and why, a word of ``ARRIVAL_FAILURES`` -- uv missing, no network, a
  folder it may not write, or none of these), its server serving for the first time (``serving``), and the
  hand-over that server runs after it (``handover``: ``done``, ``failed`` and why, ``gave_up`` or ``superseded``,
  with how many ``attempts`` it took) --, by which route (``ROUTES``: an earlier release's updater, or ``cad setup``
  itself) and from which version (``from``: the one installed before it, ``none`` where none was);
- ``update`` (``update``): one attempt of cad's own update that ended, counted once by the server that runs after it
  (``cad._update.auto.report``) -- the release before (``from``), how it ended (``UPDATE_OUTCOMES``:
  installed, current, failed, or failed and the release before put back; lost, its worker gone without saying how it
  ended; or blocked, none could begin, counted once for each release the feed called for), for a failure which step
  failed (``UPDATE_FAILURES``), where it did not install a newer cad why, in one word of cad's (``cause``:
  ``UPDATE_CAUSES``), its ``tries``, the ``installer`` that made the global install (``uv``; ``pipx`` from 0.11.12 to 0.11.18, which updated pipx's too), whether it
  was typed (``asked``), and for a newer cad installed how the install command's run for it ended (``plugin``:
  ``UPDATE_PLUGIN``; ``underway`` where a new attempt began before it ended);
- ``install`` (``install``): one run of ``cad plugin install`` (by either name) that ended, counted by the
  command as it ends -- who began it (``INSTALL_BY``: a person, the hosted install command handing over, or cad's
  server), how it ended (``INSTALL_OUTCOMES``: well, every app it found failed, its deadline stopped it before it was
  done, or another run was going and this one ran nothing), what its terminal was shown (``INSTALL_LOGOS``,
  ``INSTALL_COLOURS``), the whole seconds it took, and how many agent apps it found on the computer and how many of
  those failed: counts, never which apps;
- ``install_failure`` (``install``): each app where such a run failed, and only those -- which (``app``: cad's own key
  for it in its table of apps, a word of ours, never a path or a version of the app's), why (``INSTALL_FAILURES``: a
  word chosen where it failed, never its message), and the whole seconds it took. An app installed, updated, cleaned
  up or skipped is never named: cad does not say which agent apps a computer has.

A command sends nothing itself. What it counts -- itself, a build, a snapshot, a drawing, a crash -- is kept beside
the settings for the next process that sends (``spool``): only while sharing is on, under the answer in
force, capped, and deleted by a no. The engine's verbs (``cad._engine.api``: a ``cad export`` or
``snapshot``, ``cadgen.export()``) are counted into it by cadgen's observer of them, and each model build the
daemon answers (a ``python model.py``, a ``Model.build()``) by the daemon, under its asker's environment
(``cad._telemetry.observers``). Whichever process takes it sends it as a batch of its own,
the process ``cli`` with no app named (``Recorder._spooled``): never in the CAD app's or the viewer's
batch, whose client and presentation say who looked, not who built. With nothing taking it for a
window, a command or the daemon starts a sender that sends it and exits (``cad._telemetry.send``).
An arrival (``arrival``) waits for no other process: the step that counts it may be the last this version ever runs
on the computer -- a setup that failed, a server that never served. It is kept in a file of its own (``ARRIVALS``),
which no earlier release's sender takes, and starts a sender at once, every time (``telemetry_send.start_now``), from
whichever Python counted it: a version's own, uvx's, an updater's folder. An update (``update``) is kept and sent the
same way: the server that counts it may be replaced by the next update within the minute. So is a run of the plugin's
install (``install``), in a file of its own again (``INSTALLS``), which no sender of 0.11.13 or earlier takes: the run
may be the last thing cad does on the computer for a long while -- the hosted install command's hand-over on a computer
where no server runs, a release run once from uv's cache.

Never a path or a file name of the person's, a model, an argument, a message, a prompt or anything else
typed: of a command line, only the command's words and the names of the options it gave (``command``). A batch with nothing in it is never sent: a process the host started and nobody used counts
for nothing. The receiver (``cad/_state/services.py``) is ours, so the service behind it can change
without a release.

It is sent by default once the person has been told, and never after their no. Strongest first:

1. The environment: ``DO_NOT_TRACK=1`` or ``CAD_TELEMETRY=0`` turns it off,
   ``CAD_TELEMETRY=1`` on, over the person's choice -- for the process it is set in, but never written
   to the settings, and not inherited by the processes it starts for others (``for_others``): a detached
   viewer and the telemetry sender go by the settings.
2. The person's choice, kept as the ``telemetry`` section of their settings (``cad/_state/settings.py``:
   ``settings.json`` in the state folder) and shared by every process: either app's Settings,
   or ``cad telemetry on|off``. A yes sends all of
   the above; a no, nothing.
3. Otherwise the default: all of the above, from the moment the person has been told -- one line,
   said once by the first ``cadgen`` command that may (``notify``). What a running process noted
   before that is never sent, and turning it off deletes what was. Nothing is sent by default in CI
   or from a development install (``_here``), where nobody is told, even where a person was told
   elsewhere: what runs there is a machine, or a developer at work.

A no is kept and never undone: not by a restart, an update, or more being sent. When more is
sent, a yes to less (``DISCLOSURE``) counts as no answer, and a default that grew (``NOTICE``)
is said again before it is sent. Nothing in a CAD app asks: the telling is the CLI's.

Before telemetry, cadgen 0.7.7 to 0.7.15 kept these answers as ``analytics`` (the settings section,
``cadgen analytics``), for a few days. No answer kept there carries over (``LEGACY``). One may
still be installed beside this one (a plugin not yet updated, while ``uvx cadgen`` runs the newest),
reading only ``analytics``: a no here is said there too, and the id it sent under is deleted with
this one's (``_stop_earlier``).

Where a count came from is only reported, as ``app``: it decides nothing here. A development build sends nothing by
default (``_here``).

The install id exists only while sharing is on: turning it off deletes it here and asks the
receiver to delete what it holds under it -- again and again until it hears back (``_forget_owed``) -- and
turning it on again starts a new install, so nothing links the two. Every release of cad on the device reads the
one settings file in the state folder, so a no there is a no for each.

Telemetry never gets in the way of CAD:

- Nothing here raises into the process that counts. Every ``Recorder`` method is guarded: a failure
  (an unreadable state folder, a broken receiver, a bug here) is logged at debug level, below
  what ``cad-mcp`` prints, so nothing reaches a host's or an agent's logs, and answered with a
  safe default: not sharing, nothing sent, nothing said.
- No tool call, build or command waits on the network, and none needs it: offline, everything
  works and nothing is sent. Noting use is in memory; sending, and the deletion an opt-out asks
  for, run on a background thread. Nothing waits on it, an exit included: what a process noted since
  its last batch is kept beside the settings as it exits (``close``), and the next process that
  sends sends it, in the background, soon after it starts.
- A batch the receiver did not take (offline, a slow or broken receiver, or none answering
  there yet) is kept whole, its id and all, and sent again before anything newer, which waits for a
  later batch; it is never an error. The receiver may have taken it and its answer been lost: the id
  makes a second copy the first one, never more counts. One the receiver read and refused
  (``REFUSED``) is dropped: it would be refused again, and take everything after it down with it.

The answer is changed only under the state folder's one lock (``settings.update_section``), so the processes
answering, opting out or making the install's id at once never undo one another. A settings file
that is there but cannot be read counts as no answer that can be kept ("unavailable"), never as no
answer yet, and is never written back over.
"""

from __future__ import annotations

import contextlib
import functools
import json
import linecache
import logging
import math
import os
import platform as _platform
import re
import sys
import threading
import time
import traceback
import uuid
from pathlib import Path

from typing import Any, Callable, Mapping

from cad._state.services import api_url
from cad._internal.atomic_replace import replace_atomic, temp_suffix
from cad._state.file_lock import state
from cad._state.settings import read_section, settings_path, update_section

LOG = logging.getLogger("cad._telemetry.recorder")
# The import names of the code that is cad's own: the library (and ``cadgen``, its earlier name, an alias
# of it) and the server.
OWN = frozenset({"cad", "cadgen", "cad_server"})

PRIVACY_URL = "https://www.texttocad.dev/privacy-policy"
# 14: each ``cad`` command that ran, by its words and the options its parser matched, and whether it failed (``command``);
# and a GSL model, a field the page draws, as a format of its own (``gsl``);
# 13: why an update did not install a newer cad (``update``'s ``cause``), and the updates that never said how they
# ended (``lost``) or could not begin (``blocked``);
# 12: each run of the plugin's install in the agent apps, which cad runs itself (``install``), and each app where one
# failed (``install_failure``);
# 11: where a batch comes from is one field, ``app`` (the agent app, detected), one batch per app; the channel of 10
# and earlier (an app's name joined to where its copy came from) is no longer sent; how a computer got to a
# version (``arrival``); and how each of cad's own updates ended (``update``);
# 10: a CAD tool's call the engine could start no kernel process for (``tool_failure``'s ``no_kernel``), and
# why, on its crash (``exception``'s ``cause``);
# 9: the part of a snapshot's request a refusal named (``snapshot_failure``'s ``part``);
# 8: live models have their own kind (``model``), distinct from files, including exported/opened xbfs;
# 7: the controls a person used in a CAD view (``control``), and room for one event each (``MAX_EVENTS``); 6: the
# engine's documents (kind ``xbf``) and a command's sender (process ``cli``); 5: why builds and snapshots
# failed, and each batch's id and time; 4: why tool calls failed; 3: the old build daemon's counts, and files as
# numbers; 2: the install's channel replaced `source`
SCHEMA = 14
# What a yes agreed to: the fields and events this module sends. Raise it when that grows, and a yes
# to less counts as no answer again; a no stays a no. Restarts and updates that send nothing new keep
# the answer: it lives in the state folder, which every release reads, not in its code. Neither schema 4, 5 nor 6 raised it
# (nor ``NOTICE``): each says more of what was told already -- why a counted call, build or snapshot failed,
# in a word of ours; one more format; one more of cadgen's processes sending what commands counted, which
# the daemon sent before -- and a batch's random id and time link nothing its process's id did not. Nor schema 7:
# which of a view's controls a person used, and how long a tool was in hand, is the use a view already counted
# (``view``, ``feature``'s Quick Edit) told apart by control, under the same install and process ids.
# Nor schema 8: the same builds, views and snapshots told apart as models or files; no new field or identity.
# Nor schema 9: a refused snapshot told apart by which part of its request was refused -- a word of ours, as its
# reason is, never the value given. Nor schema 10: one more word of ours for why a counted call failed, and a
# word of ours on a crash already sent (the engine's kernel processes unavailable) saying which failure it was;
# nor the daemon counting model builds again (``build`` of kind ``model``, ``health``, a build's ``exception``):
# what 0.8 sent of them, under this disclosure, from the model's own process, with fewer failures than before.
# Nor schema 11: where a batch came from was sent before as one value (the install's channel: an app's name joined to
# where its copy came from), and is now one that says less -- the agent app, which the old values named and the MCP
# handshake's client name sent already -- under the same ids.
# The notice ("usage stats and crash reports, tagged with a random ID") stays true of it word for word. Nor schema 11's
# ``arrival``: whether a version's setup, its server's first serving and the hand-over after it went, and where one did
# not, which, in a word of ours -- cad failing, as a crash report says it fails, never a message or a path -- by which
# of two routes, and the version it came from, which the same install id's batches said already as their ``version``
# (every release reads the one settings file, and the id in it). No field of the person's, no new identity. Nor
# schema 11's ``update``: whether cad's own update of itself went, and where it did not, which step, in a word of ours,
# with the version before it (as ``arrival`` says it), the installer, a count of tries and whether it was typed --
# cad failing or working, never a message, a path or anything of the person's, under the same ids. Nor schema 12's
# ``install`` and ``install_failure``: whether a command of cad's went, as ``update`` says of cad's own update, and
# where it did not, in which of the agent apps cad puts the plugin in and why, in a word of ours -- an app named only
# where its install failed, by cad's own key for it (the app running cad was named already, ``app``), never which
# apps a computer has -- with a count of the apps found and failed, the run's seconds and what its terminal drew.
# Never a path, a version of an app's, a message or anything typed, under the same ids. Nor schema 13's ``cause``: why
# one of cad's own updates did not install a newer cad, in a word of ours as its ``reason`` is (the installer could not
# reach the index, the disk was full, a setting of the installer's hid the release -- told from which settings are
# there, by name, never their values), and the updates whose helper died (``lost``) or that could not begin
# (``blocked``: no installer, no Python to run the update with) -- cad working or not, as ``update`` said already;
# never the installer's words, a path or a setting's value, under the same ids. Nor schema 14's ``command``: which of
# cad's commands ran and whether each failed, and which of its own options each was given, by the name cad gave the
# option -- the use ``feature``, ``build`` and ``snapshot`` count already, told apart by command and option, words of
# cad's own as a control's are, never a value, a path, a file's name or anything else of the command line, under the
# same ids; nor its one more format (``gsl``).
DISCLOSURE = 1
# What the notice told (``notify``): what is sent by default, without a yes. Raise it when that grows,
# and the next ``cadgen`` command says it again; nothing is sent by default until it has.
NOTICE = 1


def notice_text() -> str:
    """The notice (``notify``), its command to turn telemetry off the one that runs this installation
    (``off_command``)."""
    return ("cad now sends usage stats and crash reports, tagged with a random ID — never your files, paths or "
            f"prompts. Turn off: {off_command()} · {PRIVACY_URL}")


def off_command() -> str:
    """``cad telemetry off`` as a command that runs this installation when pasted, never one naming a
    version it is not (a development wheel's is on no index): for an installation uvx made, the ``uvx`` line
    that makes it from what it was installed from (``_installed_from``: the release's requirement, or the wheel);
    else ``cad`` where the ``cad`` on PATH is the script that runs now, that script by its path, or this
    interpreter with ``-m cad._cli``."""
    import shlex
    import shutil

    from cad._update.launch import LAUNCHER

    quote = _windows_quote if os.name == "nt" else shlex.quote
    if "archive-v0" in Path(sys.prefix).parts:  # uv's cache: an installation of the exact requirement
        source = _installed_from()
        if source is not None:
            return " ".join((*LAUNCHER, quote(source), "cad telemetry off"))
    script = Path(sys.argv[0]).resolve() if sys.argv and sys.argv[0] else None
    if script is not None and script.stem == "cad" and script.suffix.lower() in ("", ".exe") and script.is_file():
        found = shutil.which("cad")
        if found and Path(found).resolve() == script:
            return "cad telemetry off"
        return f"{quote(str(script))} telemetry off"
    return f"{quote(sys.executable)} -m cad._cli telemetry off"


def _installed_from() -> str | None:
    """What uvx installed this environment from, as ``uvx --from`` takes it again: the wheel, folder or URL its
    record of a direct install names (``direct_url.json``, PEP 610) while that is still there, else -- installed
    from an index -- the release's requirement (``cad==<version>``). ``None`` when neither can be read."""
    import sysconfig
    from urllib.parse import urlparse
    from urllib.request import url2pathname

    site = Path(sysconfig.get_path("purelib", vars={"base": sys.prefix, "platbase": sys.prefix}))
    try:
        found = sorted((info.stat().st_mtime_ns, info) for info in site.glob("cad-*.dist-info"))
    except OSError:
        return None
    if not found:
        return None
    info = found[-1][1]  # the last one written: the install that put the server there (``version.declared_version``)
    try:
        direct = json.loads((info / "direct_url.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return f"cad=={info.name[len('cad-'):-len('.dist-info')]}"
    except (OSError, ValueError):
        return None
    url = direct.get("url") if isinstance(direct, dict) else None
    if not isinstance(url, str) or "vcs_info" in direct:
        return None
    parsed = urlparse(url)
    if parsed.scheme == "file":
        path = url2pathname(parsed.path)  # unquoted, and a drive's ``/C:/...`` made ``C:\...``
        return path if os.path.exists(path) else None
    return url if parsed.scheme in ("http", "https") else None


def installation_version() -> str:
    """The version this installation runs as (``cad._state.places.installation``): the one it is registered
    as -- a development install's ``<version>-dev.<time>`` -- else its release's (``cad.__version__``)."""
    try:
        from cad._state.places import installation

        return installation()
    except Exception:  # noqa: BLE001 - a version is only reported: nothing fails for want of one
        LOG.debug("could not read the installation's version", exc_info=True)
        from cad import __version__

        return __version__


def _windows_quote(text: str) -> str:
    import subprocess

    return subprocess.list2cmdline([text])


# ``0``: what this command says reaches nobody -- a CAD app's own launch of one, its output thrown away.
NOTICE_ENV = "CAD_TELEMETRY_NOTICE"
# A batch is the counts of a window this long: a few events, however busy the window was.
FLUSH_SECONDS = 300
# How long a send waits for the receiver. Sends run in the background, so this delays nothing; a
# shorter wait would give up on a batch a cold receiver was still storing, and send it twice.
TIMEOUT_SECONDS = 10
# How soon after it starts a process sends the batches others kept as they exited (``Recorder.close``):
# a moment, so a start is never slowed and a short session's batch does not wait a whole window.
KEPT_SECONDS = 10
# Where a command keeps what it counted (``spool``), beside the settings, and
# the most it keeps there: past it, a command's counts are dropped until a sender takes the rest.
SPOOL = "telemetry-spool.jsonl"
SPOOL_BYTES = 256 * 1024
# Where an exiting process keeps its last batch (``Recorder.close``), whole, for the next process that
# sends; a file of its own, which a cadgen from before it never reads, capped as the spool is.
KEPT = "telemetry-batches.jsonl"
# Where a process keeps an arrival it counted (``arrival``), beside the settings, for the sender it starts: a file of
# its own, which no earlier release's sender takes from the folder 0.11.11 and earlier share, capped as the spool is.
ARRIVALS = "telemetry-arrivals.jsonl"
# Where a run of the plugin's install is kept (``install``), each run one line with its failed apps alone, for the
# sender it starts: a file of its own again, since a sender of 0.11.12 or 0.11.13 takes ``ARRIVALS`` whole and keeps
# of it only what it knows, an arrival or an update; capped as the spool is.
INSTALLS = "telemetry-installs.jsonl"
HANDED = 16  # the most of each kind one command's counts carry (``Recorder.take``)
# The page's plumbing: a view's once-a-second sync, its viewer requests (the home's re-reads of its
# library every couple of seconds among them) and its capture replies say nothing about use and would
# drown what does. A view's own activity is noted from its sync (``viewed``) and as it adds the model
# on screen to the library (``opened``).
def _file_kinds() -> dict[str, str]:
    from cad.registry import DOCUMENT_TYPES

    # A model's file, its .xbf, is the format the schemas name ``xbf``: ``model`` is a live model, counted apart.
    return {extension: entry.wire for entry in DOCUMENT_TYPES.values() for extension in entry.extensions}


UNCOUNTED = frozenset({"cad_sync", "cad_http"})
# The tool a call naming none of cadgen's tools is counted as (``cad._mcp.server``): the name a host sent is its
# own string, never sent.
UNKNOWN_TOOL = "cad_unknown"
# A file's format, by extension: what the viewer opens (``cad._viewer.scanner.SOURCE_EXTENSIONS``), the
# native document file (``.xbf``) among them; a live model has no file extension.
# Each kind is its document type as the analytics schemas spell it (``cad.registry``'s ``wire``).
FILE_KINDS = _file_kinds()
KINDS = frozenset({"model", *FILE_KINDS.values()})  # a live model, or an actual file format
# Who sends: the CAD app, the browser viewer, and the sender a command starts when nothing else has taken what
# commands counted (``cad._telemetry.send``).
PROCESSES = frozenset({"app", "viewer", "cli"})
# Who asked for a build: a model script (``python model.py``, or a Python caller's ``Model.build()``) or a
# ``cadgen`` command (``cad export``, ...). Releases before 0.8 also sent ``command`` for an xbf built from
# source text (``cadgen build``); the receiver reads it still, as it reads every schema a release sent.
VIAS = frozenset({"script", "command"})
# How a build ended: built; failed (the model raised, or its command refused what it was given); crashed (its
# worker died under it); or cancelled (whoever asked interrupted it).
OUTCOMES = frozenset({"ok", "failed", "crashed", "cancelled"})
# Why a CAD tool's call failed, named where it failed (``cad._mcp.server.ToolFailed``), never read from its
# message. The caller's: it named no file (``no_path``), one by a relative path (``relative_path``), a path with
# no file (``no_file``) or a file CAD does not open (``not_cad``); no view, one that is gone or shows no model, or
# a call to a tool of cadgen's its host was not listed -- a tab's or a view's, where the host shows none
# (``no_view``); a view that shows its host's file alone (``wrong_view``); arguments the tool could not read, or a
# call naming no tool of cadgen's (``bad_request``, as ``UNKNOWN_TOOL``'s). The machine's: the viewer
# did not start (``no_viewer``), or the engine could start no kernel process for the call -- no kernel environment,
# a pool the system refused (``no_kernel``, schema 10's; earlier schemas counted it as ``other``; its crash, with its
# ``cause``, is sent once per failure, ``cad._mcp.server``). cadgen's: anything else it raised (``bug``,
# reported as an ``exception`` too). A verb tool's call (``cad_inspect``, ...) that its command refused is counted
# by the reason the command named, in these words (``cad._mcp.server._VERB_FAILURES``). ``other``: a failure that
# named none of these -- a verb tool's command that failed at its work (a render, a check), and releases before the
# agent operations were removed sent it for an operation's render or read that failed, or the engine not reached --
# and a reason outside this vocabulary (``Recorder.called``). Releases before
# 0.12 also sent a view's capture that failed: one that did not answer in time (``timeout``), answered with an error
# or without an image (``view_error``), or with one too large for the host (``too_large``); the receiver reads those
# still, and no tool names them now.
FAILURES = frozenset({"no_path", "relative_path", "no_file", "not_cad", "no_view", "wrong_view", "bad_request",
                      "no_viewer", "no_kernel", "bug", "other"})
# Why a build failed (``build_failure``), decided where it failed, never read from its message. The model's: its
# own code raised (``model_error``), or the CAD kernel or library it called refused what it asked (``kernel_error``:
# a fillet or a boolean that failed); cadgen refused what the model declared or returned, or what a command was
# given (``refused``: raised on purpose in cadgen's code); the script did not compile (``script_error``); its
# arguments were refused (``arguments``). The machine's: a module
# that is not installed (``missing_module``), a file that is not there (``missing_file``), another file error -- a
# file locked or unwritable, a full disk (``io_error``) -- out of time (``timeout``) or memory (``memory``), or no
# kernel process the engine could start to build in (``no_kernel``: no kernel environment, a worker that never
# started; ``FAILED_TYPES``).
# cadgen's: the kernel failed under cadgen's own code, writing or meshing what the model made (``export_error``),
# a mistake in cadgen's code (``bug``, reported as an ``exception`` too), or the CAD server running is of a release
# before an option the library asked of it (``outdated``, schema 10's, ``cad._engine.api.Outdated``, told by its
# class; earlier schemas counted it as ``export_error``). ``other``: none of these.
BUILD_FAILURES = frozenset({"model_error", "kernel_error", "refused", "script_error", "arguments",
                            "missing_module", "missing_file", "io_error", "timeout", "memory", "no_kernel",
                            "export_error", "outdated", "bug", "other"})
# The failures of a model build that are the CAD system's or the machine's, never the person's: the only ones the
# daemon counts as a build's ``failed``, with a ``build_failure`` row (``engine_telemetry.answered``). Telemetry tracks
# CAD failing, not a script that raises or asks the kernel for a fillet it refuses: a build that fails for any other
# reason counts in ``count`` alone -- no ``failed``, no reason, no ``exception``. By whose code or what state made
# each: cadgen's mistake (``bug``), no kernel process it could start (``no_kernel``), what it writes failing under
# it (``export_error``), releases out of step (``outdated``), and the machine's memory and files (``memory``,
# ``io_error``). Not the model's code or the kernel refusing it (``model_error``, ``kernel_error``), cadgen refusing
# what it was given (``refused``, ``arguments``), a script that does not compile or imports or reads what is not
# there (``script_error``, ``missing_module``, ``missing_file``); nor ``timeout``: the engine sets a build no
# deadline, so a ``TimeoutError`` is a wait the script's code made; nor ``other``: an error that names no type, which
# a build's report has only when its body's error shows none; nor ``child_failed`` (0.8's, a model a model called
# failing), which no release sends now. A worker that dies under a build is the system's too, counted as ``crashed``.
SYSTEM_FAILURES = frozenset({"bug", "no_kernel", "export_error", "outdated", "memory", "io_error"})
# Why a snapshot failed (``engine_telemetry``), decided as it failed: its request was refused (``bad_request``), a
# file it names is not there (``no_file``), its input could not be read or built (``input_error``), the headless
# browser did not start (``browser``, earlier releases'), out of time (``timeout``) or memory (``memory``), no OpenGL
# context to draw in (``no_gl``, earlier releases': their stills drew through OpenGL), no kernel process the engine could start to draw in (``no_kernel``), the picture
# was not drawn (``render_error``), a mistake in cadgen's code (``bug``), or none of these (``other``).
SNAPSHOT_FAILURES = frozenset({"bad_request", "no_file", "input_error", "browser", "timeout", "memory", "no_gl",
                               "no_kernel", "render_error", "bug", "other"})
# The failures that say why by their type alone, wherever they were raised: the library's and the server's, as the
# engine answers them (``frames.failed_type``) or a traceback names them. A word a vocabulary lacks (``no_gl`` for a
# build) is no reason of its.
FAILED_TYPES = {"cad._engine.serve.KernelProcessesUnavailable": "no_kernel",
                "cad_server.engine.supervisor.Gone": "no_kernel",
                "cad._engine.api.Outdated": "outdated"}
# Why the engine could start no kernel process (``KernelProcessesUnavailable``'s ``cause``, schema 10's, on its
# ``exception``), a word chosen where the failure was classified, never read from its message: the process pool's
# own modules did not import -- on Windows, most often the loader refusing ``_multiprocessing.pyd`` -- (``import``),
# Python refused the pool otherwise (``pool``), the pool's processes died as it started them, in a new pool too
# (``broken``) -- these three were the engine's own process pools', which it starts no more, and stay words of the
# schema --, or the kernel environment could not be made
# (``cad._envs.base``): uv could not reach the network (``network``), the system denied a file -- a
# sandbox's (``denied``) --, uv was killed (``killed``), uv could not make the environment on the installation's
# Python (``python``), could not resolve the release or its requirements (``resolve``) or install them (``install``),
# a file or folder of it could not be removed or written (``files``), no uv, or one that would not run (``uv``), the
# made environment's Python did not run (``probe``); ``other``: none of these.
KERNEL_CAUSES = frozenset({"pool", "import", "broken", "network", "denied", "killed", "python", "resolve", "install", "files", "uv",
                           "probe", "other"})
KERNEL_UNAVAILABLE = "cad._engine.serve.KernelProcessesUnavailable"
# Which part of a snapshot's request a refusal (``bad_request``) named (``cad._engine.snapshot.SnapshotRefused.part``,
# where the library refused it): its source, its picture's path (``out``), the display -- its mode, Explode, Clip, the
# grid, what it hides and isolates -- the camera, the pose, the size, the annotation, the measurements, a board's
# references, a job; ``other`` where the refusal named none; ``none`` for a failure that was no refusal. A word,
# never the value given.
SNAPSHOT_PARTS = frozenset({"source", "out", "display", "display.mode", "display.exploded", "display.clip",
                            "display.grid", "display.visibility", "camera", "pose", "size", "annotation",
                            "measurements", "references", "job", "other"})
# What a person used: a model with children (an engine model of several parts too), a model declaring mesh
# exports (``@stl``, ``@glb``, ``@threemf``), a snapshot (or an engine export) that posed joints or played an
# animation, an engineering drawing (``@eng_drawing``), a CAD view's Quick Edit sending its prompt, and a ``cad run``
# or ``cad build`` of a program that uses Blender (the blender integration: a render, ``cad.blender``, or ``import bpy``
# of its own).
FEATURES = frozenset({"assembly", "declared_mesh", "kinematics", "animation", "drawing", "quick_edit", "blender"})
# What a person used in a CAD view, as its page names it (``@cad/ui``'s ``usage/controls.js``; the
# receiver's ``CONTROLS``): the strip's tools and Preview, each a mode that stays on (Explode and Clip, popovers
# from their tiles, a use each time one opens), their modes and settings,
# Display's and Preview's settings, the routines and Position, the sidebar's sections and trees, a part's menu,
# the view cube, Quick Edit's Copy, Queue and Send, the navbar's (its logo, Back and Forward, its file menu, its Donate,
# Discord and Settings), Settings' items, Export by format, and the home's. A name of this list and nothing else: a value of the page's (a render
# mode's name) only where it is one.
CONTROLS = frozenset({
    # Draw is Pencil and Shapes as one tool ("draw"); "pencil" and "shapes" are older releases'.
    "select", "pencil", "shapes", "measure", "explode", "clip", "preview", "draw",
    "select_filter_all", "select_filter_parts", "select_filter_faces", "select_filter_edges", "select_filter_position",
    "select_filter_links", "select_group_faces", "select_group_edges",
    "select_filter_annotations", "select_filter_measurements", "select_filter_texts", "select_filter_tracks", "select_filter_vias",
    "select_filter_pads", "select_filter_graphics", "select_filter_zones", "select_filter_rule_areas", "select_filter_dimensions",
    "select_filter_locked", "select_filter_symbols", "select_filter_pins", "select_filter_wires", "select_filter_labels",
    "select_filter_sheets", "select_filter_other",
    "measure_filter_all", "measure_filter_vertices", "measure_filter_edges", "measure_filter_faces",
    "measure_taken", "measure_delete", "measure_clear",
    "pencil_pen", "pencil_highlighter", "pencil_eraser",
    "shapes_rectangle", "shapes_line", "shapes_arrow", "shapes_ellipse", "shapes_text",
    "annotate_mark", "annotate_color", "annotate_stroke_width", "annotate_on_surface", "annotate_on_plane",
    "annotate_restyle", "annotate_fill", "annotate_delete", "annotate_clear", "annotate_copy", "undo", "redo",
    "explode_amount", "explode_reset", "clip_amount", "clip_axis_x", "clip_axis_y", "clip_axis_z", "clip_part_colors",
    "clip_reverse", "clip_reset",
    "display_solid", "display_shaded", "display_parts", "display_xray", "display_hidden_line", "display_wireframe",
    "display_grid", "projection_orthographic", "projection_perspective",
    "viewport_background_light", "viewport_background_dark", "viewport_background_theme", "view_home",
    "preview_settings", "preview_orbit", "preview_orbit_speed", "preview_parts_color_mode", "preview_parts_colors",
    "preview_parts_color", "preview_lighting_quality", "preview_lighting_exposure", "preview_lighting_rotation",
    "preview_lighting_size", "preview_lighting_fill", "preview_background_color", "preview_background_opacity",
    "preview_floor_enabled", "preview_floor_color", "preview_floor_opacity", "preview_floor_placement",
    "preview_floor_finish", "preview_reset",
    "animation_play", "animation_clip", "animation_speed", "animation_loop", "animation_autoplay", "animation_release",
    "position_joint", "position_preset", "position_reset", "position_knob",
    "parameters_tab", "parameters_preview", "parameters_prompt",
    "sidebar_tree", "sidebar_position", "sidebar_animation", "sidebar_layers", "sidebar_sdf",
    "tree_filter", "tree_visibility", "layer_visibility",
    "menu_copy_reference", "menu_select", "menu_isolate", "menu_exit_all_isolates", "menu_hide_others", "menu_show_all",
    "menu_hide", "menu_reveal", "menu_expand", "menu_collapse", "menu_expand_all", "menu_collapse_all", "menu_zoom_fit",
    "menu_zoom_selection",
    "menu_select_tangent_faces", "menu_select_tangent_edges",
    "selection_bar_isolate", "selection_bar_hide", "hidden_undo", "hidden_show_all", "hidden_exit_isolate",
    "look_at", "isolate", "view_cube", "view_cube_drag", "fit",
    "quick_edit_copy", "quick_edit_queue", "quick_edit_send", "quick_edit_shown", "quick_edit_dismissed", "board_side", "board_dimension",
    "navbar_back", "navbar_forward", "models", "models_open", "models_filter", "explorer", "explorer_filter",
    "file_copy_path", "file_copy_link", "file_reveal", "file_open_app", "home",
    "file_import_folder", "file_open_beside", "file_download_files", "project_crumb", "project_previous", "project_next",
    "search_open", "search_pick", "search_new_tab",
    "theme_system", "theme_light", "theme_dark", "language", "feedback",
    "settings", "donate", "discord", "community_donate", "community_discord",
    "export_step", "export_stl", "export_threemf", "export_glb", "export_dxf", "export_xbf", "export_original",
    "export_gerbers", "export_drill", "export_pos", "export_bom", "export_odb", "export_ipc", "export_pdf",
    "home_search", "home_kind_all", "home_kind_models", "home_kind_drawings", "home_kind_boards", "home_kind_schematics",
    "home_kind_robots", "home_layout_grid", "home_layout_list",
    "home_open", "home_pick", "home_copy_path", "home_copy_link", "home_reveal", "home_pin", "home_unpin", "home_delete",
    "home_delete_cancel",
    "home_import_folder", "home_project_copy_path", "home_project_reveal", "home_project_remove", "home_project_more",
    "home_place_recents", "home_place_pinned", "home_place_standalone", "home_place_project",
    "home_sort_activity", "home_sort_name", "home_sort_kind", "home_sort_viewed", "home_sort_edited", "home_open_new_tab", "home_project_open_new_tab", "home_back",
})
# The most one page's report (``Recorder.controlled``) may say of a control: a page reports at least every minute
# it is shown, and counts a tool's seconds only while it is.
CONTROL_COUNT = 10_000
CONTROL_SECONDS = 3_600
# The engine daemon's warm workers: started (each imports the CAD kernel), crashed (died mid-build), recycled
# (retired near their memory ceiling after a build), and builds refused for want of memory (none: the engine refuses nothing).
HEALTH = ("workers", "crashes", "recycles", "refusals")
# How a computer got to a version (``arrival``, schema 11's): the route -- an updater of 0.10.0 to 0.11.11 running
# the version's hidden ``cad setup --engine-update`` (``updater``), or ``cad setup`` itself, which the install script
# runs (``setup``) -- and each step's endings: its setup, its server serving for the first time, and the hand-over
# that server runs after it until it is done, fails for good, is given up or is overtaken by a later version's.
ROUTES = frozenset({"updater", "setup"})
ARRIVAL_OUTCOMES = {"setup": frozenset({"ok", "failed"}), "serving": frozenset({"ok"}),
                    "handover": frozenset({"done", "failed", "gave_up", "superseded"})}
# Why a step failed, a word chosen where it failed, never its message: a setup's -- no uv, or one that would not run
# (``uv``), no network for what uv's cache lacks (``network``), a folder it may not write (``denied``: the causes
# ``cad setup`` met), anything else (``other``) -- and a hand-over's -- the
# program it ran said nothing of how it went (``no_report``), its setup failed (``setup``), what it updates did not
# take the update (``app``: 0.11.12 to 0.11.14 alone; later releases count such a hand-over as done), anything else
# (``other``).
ARRIVAL_FAILURES = {"setup": frozenset({"uv", "network", "denied", "other"}),
                    "handover": frozenset({"no_report", "setup", "app", "other"})}
MAX_ATTEMPTS = 1000  # a hand-over's attempts, and an update's tries, past this many are counted as this many
# How cad's own update of itself ended (``update``, schema 11's), as its record says (``auto_update.event``): a newer
# cad installed, nothing newer to install, failed, or failed and the release before put back; from schema 13, its
# worker gone without saying how it ended (``lost``: the record still underway, its worker silent), or none could begin
# (``blocked``: counted once for each release the feed calls for, ``tries`` 0); for a failure, which step -- the release
# could not be built, did not run, or its server did not start (``upgrade``), it built a release it may not end on,
# older than the one that ran or of another major (``older``), and for one not put back, putting back the release
# before failed too (``put_back``) --; who made the global install (``uv``; ``pipx`` for an attempt 0.11.12 to 0.11.18 kept); and, for a newer cad installed,
# how the install command's run for it ended (``none``: none ran for it).
UPDATE_OUTCOMES = frozenset({"installed", "current", "failed", "restored", "lost", "blocked"})
UPDATE_FAILURES = {"failed": frozenset({"upgrade", "older", "put_back"}), "restored": frozenset({"upgrade", "older"})}
# Why an update did not install a newer cad (``cause``, schema 13's; on every outcome but ``installed``): a word of the
# attempt's record (``auto_update_helper.CAUSES``, which ``auto_update.SAID`` says in plain words), chosen where the
# attempt ended, never uv's words. An attempt that ended (``current``, ``failed``, ``restored``) names what its worker
# told (``UPDATE_ENDED``) -- ``current`` also ``already``, the environment ran the release already (another update got
# there first) --, or ``none`` where its record names none (a release before ``cause``'s); one that never said how it
# ended (``lost``), whether its worker stopped with an error or without a word; one that could not begin (``blocked``),
# why.
UPDATE_ENDED = frozenset({"timeout", "no_program", "in_use", "denied", "disk_full", "network", "offline", "no_release",
                          "python", "platform", "config_exclude", "config_index", "config_tls", "cad_running",
                          "broken", "start_failed", "helper_start", "packaged", "held", "unknown", "none"})
UPDATE_CAUSES = {"current": UPDATE_ENDED | {"already"}, "failed": UPDATE_ENDED, "restored": UPDATE_ENDED,
                 "lost": frozenset({"lost", "helper_crash"}),
                 "blocked": frozenset({"no_installer", "no_switch", "pinned"})}
UPDATE_INSTALLERS = frozenset({"uv", "pipx"})
# The install command's run for the cad an update installed: none ran for it, it ended well or failed, or it was still
# underway when a new attempt took the record's place (``auto_update.report``).
UPDATE_PLUGIN = frozenset({"none", "ok", "failed", "underway"})
# One run of the plugin's install in the agent apps (``install``, schema 12's; ``cad plugin install`` and ``cad plugin
# update``, which say what a run was: ``cad._cli.plugin``). Who began it: a person who typed the command, the
# hosted install command handing over to it, or cad's server. How it ended: well (``ok``: with no app found, too);
# every app it found failed (``failed``); its deadline stopped it before it was done (``stopped``: a run a server
# began has one), whatever it had found by then; or another run was going and this one, a server's, ran nothing
# (``busy``). Of a run that ended, ``failed`` says that every app found failed and nothing else, which is how the
# receiver reads it (a row it cannot be true of is refused, with its whole batch). What its terminal was shown of the
# logo -- built before its eyes, drawn still, none, or one that could not be drawn -- and in which colours.
INSTALL_BY = frozenset({"person", "script", "server"})
INSTALL_OUTCOMES = frozenset({"ok", "failed", "stopped", "busy"})
INSTALL_LOGOS = frozenset({"played", "still", "none", "failed"})
INSTALL_COLOURS = frozenset({"24bit", "256", "none"})
# What was done in each app a run found (``run.Facts``): only the failures are named (``install_failure``), each with
# why, a word chosen where it failed -- a command that did not answer in time, one that failed, no network, a mistake
# of cad's own, anything else -- never its message. The rest are counted in the run's ``found``, never named.
INSTALL_STATUSES = frozenset({"installed", "updated", "removed", "skipped", "failed"})
INSTALL_FAILURES = frozenset({"timeout", "command", "network", "exception", "other"})
# A run's seconds and an app's, whole, past this many counted as this many; and the most apps a run finds: cad's table
# of them is shorter (a run that found more is not counted).
MAX_INSTALL_SECONDS = 100_000
MAX_INSTALL_APPS = 64
# The version a computer came from: a release's or a development build's name (``places.VERSION``'s shape, at most
# the 32 characters a batch's ``version`` takes), or ``none``.
_EARLIER = re.compile(r"none|[0-9][0-9A-Za-z.+_-]{0,31}")
# Each event: the names it is told apart by, and what it counts. A batch holds one event per event and
# names, its counts added up over the window -- ``longest`` is the longest.
EVENTS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "tool": (("tool",), ("calls", "errors")),
    "tool_failure": (("tool", "reason"), ("count",)),
    "view": ((), ("calls",)),
    "files": (("kind",), ("count",)),
    "build": (("kind", "via"), ("count", "failed", "crashed", "cancelled", "cached", "seconds", "longest")),
    "build_failure": (("kind", "via", "reason"), ("count",)),
    "snapshot": (("kind",), ("count", "failed", "seconds")),
    "snapshot_failure": (("kind", "reason", "part"), ("count",)),
    "feature": (("feature",), ("count",)),
    "health": ((), HEALTH),
    "control": (("control",), ("count", "seconds")),
    # ``reason`` only with ``failed``, ``attempts`` only for a hand-over: a name that is None is not sent.
    "arrival": (("step", "route", "from", "outcome", "reason", "attempts"), ("count",)),
    # ``reason`` only with ``failed`` or ``restored``; ``cause`` (schema 13's) with every outcome but ``installed``.
    "update": (("from", "outcome", "reason", "tries", "installer", "asked", "plugin", "cause"), ("count",)),
    # Whole seconds and numbers of apps are names here, not counts: runs alike in each are one row, counted.
    "install": (("by", "outcome", "logo", "colour", "seconds", "found", "failed"), ("count",)),
    # Only an app whose install failed: an app done well is counted in its run's ``found``, never named.
    "install_failure": (("app", "reason", "seconds"), ("count",)),
    # ``flags`` the options matched, joined by ``,`` (empty for none): runs alike in both are one row, counted.
    "command": (("command", "flags"), ("count", "failed")),
}
# A ``cad`` command that ran (``command``, schema 14's): its words, the command's and, for an integration's operation,
# the operation's (``kicad drc``); and each option its parser matched, by its long name (``cad._cli.parser.long_name``).
# Words and names of cad's own, read by their shapes at both ends: a release that adds a command or an option is
# counted by a receiver that has never heard of it, as an app is (``_APP``).
COMMAND = re.compile(r"[a-z][a-z0-9_-]{0,31}(?: [a-z][a-z0-9_-]{0,31})?")
FLAG = re.compile(r"--[a-z0-9][a-z0-9-]{0,39}")
MAX_FLAGS = 32  # a command line's options past this many are no command's: its run is not counted
MAX_EVENTS = 256  # a batch's most (the receiver's too, from schema 7): any more wait for the next batch
# A crash (``signature``): where it happened -- a CAD tool's call, a viewer's route, another request a
# server answered (the CAD app's), a build a worker ran, a ``cadgen`` command, or a page --
# its type, and its frames.
WHERE = frozenset({"tool", "route", "request", "build", "command", "page"})
MAX_FRAMES = 30  # a crash's innermost frames: where it failed, and how it got there
CRASHES_PER_BATCH = 4  # a batch's most crashes, the rest the next batch's
CRASHES_PENDING = 16  # past this many different crashes waiting, a process counts only those it has
# Python's own words for a mistake in code, as against the errors cadgen raises on purpose for what it was
# given (a model that failed, a file that is not there, an argument it cannot take). Where cadgen reports a
# failure to the person anyway -- a build's, a command's -- only these are crashes, and only where Python
# raised them in cadgen's own code: never at a ``raise`` (``_RAISED``), where cadgen says the person's
# mistake in these words too ("@step must return a build123d Shape" is a TypeError). So cadgen code that takes what the
# person gave it -- a value, a colour, a path -- checks it and says so at a raise:
# Python's error from using it unchecked would read as cadgen's own mistake.
BUGS = (AttributeError, LookupError, TypeError, NameError, AssertionError, ZeroDivisionError, RecursionError,
        NotImplementedError)
_RAISED = re.compile(r"(?:^|:)\s*raise\b")
# Errors that are never cadgen's bug: a write to a command's own output, stdout or stderr, that failed (``cad ... |
# head``, a reader gone, which the command answers by stopping quietly; on Windows a closed pipe or console is EINVAL,
# a plain ``OSError``) -- that stream, not another the command wrote to (``failed_output``);
# a page leaving a viewer route mid-reply is the response writer's to swallow (``cad._viewer.response``), so a
# route's connection error that reaches here is cadgen's own connection failing, and is reported. A
# ``RecursionError`` whose cycle is the person's: their code among its innermost frames, and of cadgen's only the
# decorator wrapper that calls it (``_THEIR_CYCLE``). And a module of cadgen's own that is not there while cadgen's
# installation is gone too (``_installation_gone``): uv replacing its cached environment under the running process,
# under a running process. A cadgen module missing from an installation that is still
# there is a stale import, cadgen's bug, and is reported; so is a module from another package that is not installed.
# The receiver cannot tell
# it from a row (it gets the type and frames, not the module's name), so the releases already out still send it.
# The rule for the next noisy class: an error goes here only when,
# there, it can never be a mistake in cadgen's code -- never because it is frequent -- and in the same change the
# receiver drops it from the releases already out (``NEVER_OURS`` in the API's ``noise.mjs``), so it stops costing
# anything at once.
_THEIR_CYCLE = frozenset({"cad/_engine/model.py"})
# cadgen's wrappers of build123d's calls (the memo's and the history's): a frame of one that called on into
# another library passes the model's call on, so it is no code of cadgen's deciding whose the error is -- a
# ``TypeError`` build123d raised for what a model gave it is the model's. An error raised in one itself is
# cadgen's, as any other of its frames.
_PASSING = frozenset({"cad/_engine/kernel/memo.py", "cad/_engine/kernel/history.py"})
# The packages whose code is ours, each frame of theirs named by the package: ``cad/<path>``, ``cad_server/<path>``.
OUR_PACKAGES = ("cad", "cad_server")


def _is_ours(file: str) -> bool:
    """Whether a frame's file, as a crash names it, is in our own code."""
    return file.split("/", 1)[0] in OUR_PACKAGES


def _installation_gone(error: BaseException) -> bool:
    """Whether ``error`` says a module of cadgen's own is not there because its installation was removed: cadgen's
    own ``__init__.py``, or its virtual environment's ``pyvenv.cfg``, is gone with it."""
    name = getattr(error, "name", None) if isinstance(error, ModuleNotFoundError) else None
    if not (isinstance(name, str) and name.partition(".")[0] in OWN):
        return False
    import cad  # noqa: PLC0415 -- already imported: this module is cad's

    needed = [cad.__file__ or ""]
    if sys.prefix != sys.base_prefix:
        needed.append(os.path.join(sys.prefix, "pyvenv.cfg"))
    return not all(os.path.isfile(path) for path in needed)


# What a write says when the stream's other end has gone: a pipe closed (``BrokenPipeError``), a socket's connection
# reset or aborted, or timed out (``TimeoutError``, macOS). Any other OSError is a stream's only when it fails again.
_GONE = (ConnectionError, TimeoutError)


def failed_output(error: BaseException) -> Any:
    """The process's own stream, ``sys.stdout`` or ``sys.stderr``, whose write raised ``error``, or None: flushing it
    fails the same way (an ``OSError`` of the same type and errno: what it could not write is still in its buffer),
    or -- for an error a reader gone gives (``_GONE``: a pipe closed, a connection reset or timed out) -- the stream is
    gone now: its flush says the pipe is broken (a socket says why once, ETIMEDOUT or ECONNRESET, and EPIPE ever
    after), or, where a write too large for the buffer left nothing to flush (Python before 3.14), its descriptor
    reports no reader (POLLERR on Linux, POLLHUP on macOS). Windows has no ``poll``, and says a closed pipe or console
    is a plain ``OSError`` (EINVAL), not ``BrokenPipeError``: there only the flush tells. A stream that would block
    (``BlockingIOError``) is still there, and is no failure of its own."""
    if not isinstance(error, OSError) or isinstance(error, (BlockingIOError, InterruptedError)):
        return None
    streams = [stream for stream in (sys.stdout, sys.stderr) if stream is not None]
    for stream in streams:
        try:
            stream.flush()
        except OSError as again:
            if type(again) is type(error) and again.errno == error.errno:
                return stream
            if isinstance(error, _GONE) and isinstance(again, BrokenPipeError):
                return stream
        except (AttributeError, ValueError):  # not a stream, or one already closed
            pass
    if not isinstance(error, _GONE):
        return None
    for stream in streams:
        try:
            import select

            poller = select.poll()
            poller.register(stream.fileno(), select.POLLOUT)
            if any(events & (select.POLLERR | select.POLLHUP) for _, events in poller.poll(0)):
                return stream
        except (AttributeError, OSError, ValueError):  # no poll, or not a real file
            pass
    return None


USER = "<user>"  # the person's own code, a frame or an exception's type: never named
_CHUNK_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")  # a page chunk's debug id
_FILE = re.compile(r"(?!\.\.?(?:/|$))[A-Za-z0-9_.+-]{1,64}(?:/(?!\.\.?(?:/|$))[A-Za-z0-9_.+-]{1,64}){0,8}")
_FUNCTION = re.compile(r"[A-Za-z_$<][A-Za-z0-9_$.<>]{0,79}")
_TYPE = re.compile(r"[A-Za-z_][A-Za-z0-9_.]{0,127}")
_TOOL = re.compile(r"cad_[a-z_]{1,40}")
# The receiver read the request and will never take it: malformed (400), too large (413), not JSON (415).
# Anything else -- a 404 where no receiver is deployed yet, a firewall's 403, a 429, a 5xx (the receiver's 503
# for a schema newer than it reads yet among them) -- is tried again: dropping it would lose counts, and a
# deletion an opt-out owes, for good.
REFUSED = frozenset({400, 413, 415, 422})
FILES_PER_DAY = 1024  # past this many files in a day, a process tells no more apart
# What a status is when it cannot be read: not sharing, and nothing said either (a broken state
# directory must not say it on every command).
UNAVAILABLE = {"sharing": False, "reason": "unavailable", "id": None}

_OFF, _ON = ("0", "off", "false", "no"), ("1", "on", "true", "yes")


SECTION = "telemetry"  # this module's part of the settings file
# Where cadgen 0.7.7 to 0.7.15 kept the answer: never read as one here, only told a no (``_stop_earlier``).
LEGACY = "analytics"


def _read(path: Path) -> dict[str, Any] | None:
    """The telemetry section, or ``None`` when the settings are there but cannot be read now."""
    try:
        return read_section(SECTION, path=path)
    except OSError:
        LOG.debug("could not read the telemetry choice in %s", path, exc_info=True)
        return None


def _earlier_id(path: Path) -> str | None:
    """The id an earlier cadgen keeps (``LEGACY``), if it was told yes there."""
    try:
        value = read_section(LEGACY, path=path).get("id")
    except OSError:
        return None
    return value if isinstance(value, str) else None


def _stop_earlier(path: Path, by: str) -> None:
    """Say a no where cadgen 0.7.7 to 0.7.15 reads one (``LEGACY``), as its own off would: a plugin
    not yet updated runs one beside this cadgen, and an earlier yes there would go on sending. Its id
    is already owed a deletion with this one's (``choose``). Nothing is written where no earlier
    cadgen answered."""

    def off(section: dict[str, Any]) -> dict[str, Any]:
        if not section or (section.get("choice") == "off" and "id" not in section and "salt" not in section):
            return section
        kept = {key: value for key, value in section.items() if key not in ("id", "salt")}
        return {**kept, "choice": "off", "by": by, "decidedAt": time.time()}

    try:
        if read_section(LEGACY, path=path):
            update_section(LEGACY, off, path=path)
    except OSError:
        LOG.debug("could not keep the no where an earlier cadgen reads it in %s", path, exc_info=True)


# The fields of the section this release reads or writes, and ``salt``, which 0.7's wrote: a choice keeps the rest.
_FIELDS = frozenset({"choice", "disclosure", "by", "decidedAt", "id", "forget", "notifiedAt", "notice", "salt"})
_UNKEPT: set[Path] = set()  # settings a write failed for in this process: it asks about them no more
_UNREAD = object()  # a process's first batch, before its first use: the answer it began under is not read yet


def _update(path: Path, change: Callable[[dict[str, Any]], dict[str, Any]]) -> dict[str, Any] | None:
    """Change the telemetry section under the state folder's one lock: what is kept, or ``None`` when it
    could not be read or written -- and then this process stops asking (``_can_keep``)."""
    try:
        return update_section(SECTION, change, path=path)
    except OSError:
        LOG.debug("could not keep the telemetry choice in %s", path, exc_info=True)
        _UNKEPT.add(path)
        return None


# What an environment says (``_environment``): read from this process's environment, or one handed in, so a no
# holds for its builds there too.
ENVIRONMENT = ("DO_NOT_TRACK", "CAD_TELEMETRY")


def _environment(env: Any = None) -> bool | None:
    env = os.environ if env is None else env
    if str(env.get("DO_NOT_TRACK") or "").strip().lower() in _ON:
        return False
    value = str(env.get("CAD_TELEMETRY") or "").strip().lower()
    return False if value in _OFF else True if value in _ON else None


def for_others(env: Mapping[str, str]) -> dict[str, str]:
    """``env`` without its telemetry switches (``ENVIRONMENT``), for a process started here that outlives
    this one or serves others -- a detached viewer, the telemetry sender: it goes by the person's settings, not
    by the environment of whichever process happened to start it."""
    return {name: value for name, value in env.items() if name not in ENVIRONMENT}


def refused(env: Any = None) -> bool:
    """Whether an environment (this process's, or one handed in) turns
    telemetry off: what is counted for it is never noted, whatever the process that counts was told."""
    try:
        return _environment(env) is False
    except Exception:  # noqa: BLE001 - an environment that cannot be read is no yes
        LOG.debug("could not read a telemetry environment", exc_info=True)
        return True


def _disclosure(kept: dict[str, Any]) -> int:
    value = kept.get("disclosure")
    return value if isinstance(value, int) else 0


def _pending(kept: dict[str, Any]) -> list[str]:
    value = kept.get("forget")
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def _identified(kept: dict[str, Any]) -> bool:
    return isinstance(kept.get("id"), str)


def _told(kept: dict[str, Any]) -> float | None:
    """When the person was told what is sent by default (``notify``): ``None`` for never, or for a
    telling of less than is sent by default now (``NOTICE``)."""
    when, notice = kept.get("notifiedAt"), kept.get("notice")
    if isinstance(when, (int, float)) and isinstance(notice, int) and notice >= NOTICE:
        return float(when)
    return None


def _in_ci(env: Any = None) -> bool:
    """Whether this runs in CI (``CI`` set, as the update check reads it), in this process's environment or one
    handed in: nobody there is told anything."""
    env = os.environ if env is None else env
    return str(env.get("CI") or "").strip().lower() not in ("", *_OFF)


def _here(env: Any = None) -> bool:
    """Whether the default can hold in this process, or for the environment handed in: never in CI or from a
    development install, where nobody is told (``notify``) -- a person told elsewhere is, here, a machine or a
    developer at work."""
    from cad._update.editable import development

    return not _in_ci(env) and not development()


def _decide(kept: dict[str, Any], forced: bool | None, here: bool = True) -> tuple[bool, str | None]:
    """Whether to share, and why (``None``: nothing decided and nobody told -- or not ``here`` -- so
    nothing is sent)."""
    if forced is not None:
        return forced, "environment"
    if kept.get("choice") == "off":
        return False, "choice"
    if kept.get("choice") == "on" and _disclosure(kept) >= DISCLOSURE:
        return True, "choice"
    if here and _told(kept) is not None:
        return True, "default"
    return False, None


def _answer(kept: dict[str, Any]) -> tuple[Any, Any]:
    """Which answer is in force: when the person chose, and when they were told. What a process noted
    under one answer is never sent under another (``Recorder.flush``): not before a yes given in
    another process, and not from before the person was told."""
    return kept.get("decidedAt"), kept.get("notifiedAt")


def _without(kept: dict[str, Any], done: list[str]) -> dict[str, Any]:
    """The section with ``done`` no longer owed a deletion."""
    left = [value for value in _pending(kept) if value not in done]
    kept = {key: value for key, value in kept.items() if key != "forget"}
    return {**kept, "forget": left} if left else kept


_KEEPS: set[Path] = set()  # state files whose folder took a file in this process


def _can_keep(path: Path) -> bool:
    """Whether an answer could be written to ``path``, found by doing what a write does -- a file
    beside it, and the state folder's one lock opened and held -- rather than by ``os.access``, which calls
    every folder writable on Windows. A folder that passed is not tried again in this process, one
    that refused is, every time it matters; once a write has failed after all, this process asks
    no more (``_UNKEPT``)."""
    if path in _UNKEPT:
        return False
    if path in _KEEPS:
        return True
    try:
        if path.exists() and not os.access(path, os.W_OK):
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        probe = path.with_name(f"{path.name}{temp_suffix()}")
        probe.write_bytes(b"")
        try:
            with state(path.parent):
                pass
        finally:
            with contextlib.suppress(OSError):
                probe.unlink()
    except OSError:
        return False
    _KEEPS.add(path)
    return True


def status(*, path: Path | None = None, probe: bool = True, keep: bool = True,
           env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """``{sharing, reason, id}``: whether counts are sent, why, and under which install id: by this process's
    environment, or by ``env``, the one of the person a count is for (the daemon's builds: its asker's).

    ``reason`` is ``environment``, ``choice``, ``default`` (the person was told and chose nothing),
    ``untold`` (nothing is sent: nobody has been told yet, or not here -- ``_here``) or
    ``unavailable`` (nothing is sent, and nothing said: no answer could be kept). Sharing makes the
    install's id where it is missing -- but with ``keep`` false (``cad doctor --check``, which writes
    nothing), which says the id as it is, none. ``probe=False`` takes no answer that could be kept for
    ``unavailable`` without trying the state folder (``_can_keep``): a sender's question, which
    either way sends nothing.
    """
    path = path or settings_path()
    forced = _environment(env)
    kept = _read(path)
    if kept is None:  # there, but unreadable now: neither sent under nor said
        return {"sharing": False, "reason": "environment", "id": None} if forced is False else dict(UNAVAILABLE)
    here = _here(env)
    sharing, reason = _decide(kept, forced, here)
    if reason is None:  # a telling that could not be kept would be said again on every command
        return {"sharing": False, "reason": "untold" if not probe or _can_keep(path) else "unavailable", "id": None}
    if sharing and not _identified(kept) and not keep:
        return {"sharing": sharing, "reason": reason, "id": None}
    if sharing and not _identified(kept):
        def identify(section: dict[str, Any]) -> dict[str, Any]:
            if not _decide(section, forced, here)[0] or _identified(section):  # changed meanwhile: as it is now
                return section
            return {**section, "id": str(uuid.uuid4())}

        kept = _update(path, identify)
        if kept is None:
            return dict(UNAVAILABLE)
        sharing, reason = _decide(kept, forced, here)
        if sharing and not _identified(kept):
            return dict(UNAVAILABLE)
    return {"sharing": sharing, "reason": reason, "id": kept["id"] if sharing else None}


def choose(share: bool, *, by: str, path: Path | None = None,
           forget: Callable[[str], bool] | None = None) -> dict[str, Any]:
    """Keep the person's choice (``_choose``): Settings' Telemetry switch, ``cad telemetry off``. Given ``forget`` (a
    person at a terminal waits for it), the deletion a no owes is asked for there and then."""
    return _choose(share, by=by, path=path, forget=forget)


def _forget_owed(path: Path | None = None) -> None:
    """The deletions a sender asks for (``Recorder.flush``, and an opt-out's in the background): those the settings
    at ``path`` owe (``forget_pending``). It waits on the network: only the background sender calls it."""
    forget_pending(path=path or settings_path(), forget=request_deletion)


def _choose(share: bool, *, by: str, path: Path | None = None,
            forget: Callable[[str], bool] | None = None) -> dict[str, Any]:
    """Keep the person's choice: ``{saved, sharing}``, and for an off ``forgotten`` (nothing is
    owed a deletion any more). Turning sharing off deletes the install id here and queues it
    (``forget``) for the receiver to delete what it holds under it. The off is kept first and the
    receiver asked after -- through ``forget`` now, when one is given (a person at a terminal waits
    for it), else by the next flush (``forget_pending``) -- so an interrupted or unanswered request
    leaves sharing off with the deletion still owed. ``saved`` is false when the settings could not
    be written: the choice is then not kept, and nothing else changed."""
    path = path or settings_path()
    # When, and so which answer this is: what another process noted under an earlier one is never sent (``Recorder.flush``).
    choice = {"choice": "on" if share else "off", "disclosure": DISCLOSURE, "by": by, "decidedAt": time.time()}
    earlier = None if share else _earlier_id(path)  # what an earlier cadgen sent is deleted with the rest

    def keep(section: dict[str, Any]) -> dict[str, Any]:
        previous = section["id"] if isinstance(section.get("id"), str) else None
        pending = _pending(section)
        told = {key: section[key] for key in ("notifiedAt", "notice") if key in section}  # a fact, whatever the answer
        # What a release that knows more keeps here stays; what this one has retired (``salt``) goes.
        told.update({key: value for key, value in section.items() if key not in _FIELDS})
        if share:
            return {**told, **choice, "id": previous or str(uuid.uuid4()), **({"forget": pending} if pending else {})}
        for gone in (previous, earlier):
            if gone and gone not in pending:
                pending.append(gone)
        return {**told, **choice, **({"forget": pending} if pending else {})}

    if _update(path, keep) is None:
        return {"saved": False, "sharing": None}
    if share:
        return {"saved": True, "sharing": True}
    _stop_earlier(path, by)
    _drop_spool(path)
    if forget is not None:
        forget_pending(path=path, forget=forget)
    return {"saved": True, "sharing": False, "forgotten": not _pending(_read(path) or {})}


def forget_pending(*, path: Path | None = None, forget: Callable[[str], bool] | None = None,
                   stop: bool = False) -> bool:
    """Ask the receiver again to delete what it holds under ids turned off while it was not asked or not reached,
    each one heard taken off the list. With ``stop``, nothing more is asked after the first one not heard: the rest
    stay owed. Whether every one asked was heard (nothing owed: ``True``, and nothing asked)."""
    path = path or settings_path()
    pending = _pending(_read(path) or {})
    if not pending:
        return True
    done, heard = [], True
    for value in pending:
        if (forget or request_deletion)(value):
            done.append(value)
            continue
        heard = False
        if stop:
            break
    if done:  # only the list changes, under the lock: an answer given meanwhile stays as given
        _update(path, lambda section: _without(section, done))
    return heard


def notify(stream: Any = None, *, path: Path | None = None) -> bool:
    """Tell the person, once, what is sent by default: ``notice_text()``, a line on ``stream`` (stderr)
    from the first ``cadgen`` command that may say it, kept as said (``notifiedAt``): every process
    sends from then on, never what it noted before. Nothing is said where nothing would be sent by
    default: where the environment or the person decided, in CI or from a development install
    (``_here``), from a launch whose output reaches nobody (``NOTICE_ENV``), or where it could not be
    kept as said -- it would be said on every command. ``True`` when it was said. Never raises: the
    command it rides on comes first."""
    try:
        if _environment() is not None or os.environ.get(NOTICE_ENV) == "0" or not _here():
            return False
        path = path or settings_path()
        kept = _read(path)
        if kept is None or _decide(kept, None)[1] is not None or not _can_keep(path):
            return False
        out = stream if stream is not None else sys.stderr
        out.write(notice_text() + "\n")
        out.flush()

        def tell(section: dict[str, Any]) -> dict[str, Any]:
            if _decide(section, None)[1] is not None:  # decided or told meanwhile: as it is now
                return section
            return {**section, "notifiedAt": time.time(), "notice": NOTICE}

        return _update(path, tell) is not None
    except Exception:  # noqa: BLE001 - the notice never fails the command it rides on
        LOG.debug("telemetry notice failed", exc_info=True)
        return False


def told_at(path: Path | None = None) -> float | None:
    """When the person was told what is sent by default (``notify``), or ``None``."""
    return _told(_read(path or settings_path()) or {})


def _post(url: str, payload: dict[str, Any] | None = None, *, method: str = "POST") -> str:
    """``ok`` (taken), ``refused`` (read and never to be taken: ``REFUSED``) or ``failed`` (offline,
    slow, broken or not there yet: worth trying again)."""
    try:
        import urllib.error
        import urllib.request

        data = json.dumps(payload, separators=(",", ":")).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(url, data=data, method=method,
                                         headers={"Content-Type": "application/json", "User-Agent": "cad"})
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310 - http(s) only (`endpoint`)
                return "ok" if 200 <= response.status < 300 else "failed"
        except urllib.error.HTTPError as refusal:
            LOG.debug("telemetry %s %s answered %s", method, url, refusal.code)
            return "refused" if refusal.code in REFUSED else "failed"
    except Exception:  # noqa: BLE001 - telemetry never fails anything
        LOG.debug("telemetry %s %s failed", method, url, exc_info=True)
        return "failed"


def request_deletion(install_id: str) -> bool:
    """Ask the receiver to delete what it holds under ``install_id``: whether that is settled (it
    did, or it refused an id it can never hold). Waits on the network."""
    # In the body, never the path: the receiver's host logs each request's path beside its IP address.
    return _post(f"{api_url()}/forget", {"install": install_id}) in ("ok", "refused")


def _token(value: Any, limit: int) -> str:
    """A short token the receiver takes (ASCII letters, digits and ``_.+:-``, as its own check reads
    them): a host's free-text name is kept recognisable, never refused."""
    return re.sub(r"[^A-Za-z0-9_.+:-]+", "-", str(value or "").strip())[:limit]


def platform_name() -> str:
    """This computer's platform as the receivers take it: ``darwin``, ``win32``, ``linux`` or ``other``."""
    return sys.platform if sys.platform in ("darwin", "win32") else "linux" if sys.platform.startswith("linux") else "other"


def _day() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def _seconds(value: Any) -> float:
    """A duration as a batch counts it: seconds, never negative, nor anything but a number."""
    return max(0.0, float(value)) if isinstance(value, (int, float)) and math.isfinite(value) else 0.0


def _distribution(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


@functools.cache
def _places() -> tuple[tuple[tuple[str, str], ...], frozenset[str]]:
    """Where code a crash may name lives, the longest first: our own packages, the folders installed
    packages live in, and the standard library's; and the import names of cadgen's dependencies, all the
    way down -- the only installed packages named, so a package of the person's own is never."""
    import site
    import sysconfig
    from importlib import metadata

    import cad
    import cad_server

    # The library's and the server's own code, each named by its package (``OUR_PACKAGES``).
    places = [(os.path.realpath(os.path.dirname(package.__file__)), package.__name__) for package in (cad_server, cad)]
    paths = sysconfig.get_paths()
    sites = [*site.getsitepackages(), paths["purelib"], paths["platlib"],
             *(entry for entry in sys.path if entry.endswith(("site-packages", "dist-packages")))]
    places += [(os.path.realpath(entry), "site") for entry in sites if entry]
    places += [(os.path.realpath(paths[key]), "stdlib") for key in ("stdlib", "platstdlib")]
    seen, todo = set(), ["cad"]
    while todo:
        name = _distribution(todo.pop())
        if name in seen:
            continue
        seen.add(name)
        try:
            requirements = metadata.requires(name) or ()
        except metadata.PackageNotFoundError:
            continue
        # What it needs to run, not an extra nobody asked for (a test runner, say) -- but the library's own
        # kernel, its `build123d` extra, which every environment a model runs in installs.
        todo += [re.split(r"[\s;<>=!~\[(]", requirement, maxsplit=1)[0] for requirement in requirements
                 if "extra" not in (marker := requirement.partition(";")[2])
                 or (name == "cad" and re.search(r"""extra\s*==\s*["']build123d["']""", marker))]
    ours = frozenset(top for top, owners in metadata.packages_distributions().items()
                     if top != "__pycache__" and any(_distribution(owner) in seen for owner in owners))
    return tuple(sorted(set(places), key=lambda place: len(place[0]), reverse=True)), ours


def _located(path: str) -> tuple[str, str] | None:
    """Where a frame's file lives -- ``ours``, ``site`` (one of our dependencies) or ``stdlib`` -- and
    its path inside that, as a crash names it; or ``None``, for the person's own code, or anything else."""
    if path.startswith("<frozen "):
        return "stdlib", "<frozen>"
    resolved = os.path.realpath(path)
    places, ours = _places()
    for root, kind in places:
        if not resolved.startswith(root + os.sep):
            continue
        inside = resolved[len(root) + 1:].replace(os.sep, "/")
        if kind in OUR_PACKAGES:
            inside, kind = f"{kind}/{inside}", "ours"
        elif kind == "site" and inside.split("/", 1)[0].split(".", 1)[0] not in ours:
            return None
        elif kind == "stdlib" and ("site-packages/" in inside or "dist-packages/" in inside):
            return None  # a folder of installed packages the longest-first order did not name
        return kind, inside if _FILE.fullmatch(inside) else "<?>"
    return None


def _file_of(path: str) -> str | None:
    """A frame's file as a crash names it: its path inside our packages, the standard library or one of
    our dependencies -- or ``None``, for the person's own code, or anything else."""
    found = _located(path)
    return found[1] if found else None


def _type_of(error: BaseException) -> str:
    kind = type(error)
    module = kind.__module__
    if module == "builtins":
        return kind.__qualname__ if _TYPE.fullmatch(kind.__qualname__) else "<?>"
    source = getattr(sys.modules.get(module), "__file__", None)
    if module not in sys.builtin_module_names and (not source or _file_of(source) is None):
        return USER  # an error the person's own code defined
    name = f"{module}.{kind.__qualname__}"
    return name if _TYPE.fullmatch(name) else "<?>"


def signature(error: BaseException, where: str, *, tool: str | None = None, handled: bool = True,
              bugs_only: bool = False) -> dict[str, Any] | None:
    """A crash as telemetry sends it: where it happened (``WHERE``), the error's type, whether the
    process went on (``handled``), and its innermost frames in code we may name -- cadgen's, the
    standard library's, a dependency's -- each as its file inside that, its function and its line, with
    any run of the person's own code one bare ``<user>``. Never its message, a variable, or a path
    outside those. ``bugs_only``: only a mistake in cadgen's own code (one of ``BUGS``, raised where
    cadgen's code, not the person's, was last), never an error raised on purpose. ``None``: not one to
    send."""
    if where not in WHERE or not isinstance(error, Exception):  # an interrupt, an exit: no crash
        return None
    if where == "command" and failed_output(error) is not None:  # a write to its own output failed: no crash
        return None
    if _installation_gone(error):  # cadgen's own files removed under it: no crash
        return None
    if bugs_only and not isinstance(error, BUGS):  # before reading any frame: a failure is never kept waiting
        return None
    frames, decisive = _named_frames([(frame.f_code.co_filename, frame.f_code.co_qualname, int(line or 0))
                                      for frame, line in traceback.walk_tb(error.__traceback__)])
    if bugs_only and not (decisive is not None and decisive[0] is not None and _mistake(error, decisive[1], decisive[2])):
        return None
    frames = frames[-MAX_FRAMES:]
    if isinstance(error, RecursionError) and _their_cycle(frames):
        return None
    found = {"where": where, "type": _type_of(error), "handled": bool(handled), "frames": frames}
    if tool is not None and _TOOL.fullmatch(str(tool)):
        found["tool"] = tool
    cause = getattr(error, "cause", None)
    if found["type"] == KERNEL_UNAVAILABLE and isinstance(cause, str) and cause in KERNEL_CAUSES:
        found["cause"] = cause  # a word of ours: which failure it was
    return found


def _named_frames(raw: list[tuple[str, str, int]]) -> tuple[list[dict[str, Any]], tuple[str | None, str, int] | None]:
    """An error's frames (``(file as Python has it, function, line)``, innermost last) as a crash names them:
    each a file inside cadgen, the standard library or a dependency, any run of the person's own code one bare
    ``<user>``; and its innermost frame of cadgen's or of the person's -- whose code failed, and at which line:
    its file as named (``None``: the person's), as Python has it, and its line."""
    frames: list[dict[str, Any]] = []
    decisive = None
    for index, (filename, function, line) in enumerate(raw):
        file = _file_of(filename)
        passing = file in _PASSING and _passed_on(raw[index + 1:])
        if (file is None or _is_ours(file)) and not passing:
            decisive = (file, filename, line)
        if file is None:
            if not frames or frames[-1]["file"] != USER:
                frames.append({"file": USER, "function": USER, "line": 0})
            continue
        frames.append({"file": file, "function": function if _FUNCTION.fullmatch(function) else "<?>", "line": line})
    return frames, decisive


def _passed_on(below: list[tuple[str, str, int]]) -> bool:
    """Whether the frames below one of cadgen's wrappers (``_PASSING``) go on, past any more of the wrappers', into
    another library's code: the wrapper passed the call on. One of cadgen's other frames, or of the person's own
    code, or none, is not."""
    for filename, _function, _line in below:
        file = _file_of(filename)
        if file not in _PASSING:
            return file is not None and not _is_ours(file)
    return False


def _their_cycle(frames: list[dict[str, Any]]) -> bool:
    """A recursion that is the person's: through no cadgen code but the wrapper that calls their model."""
    return any(frame["file"] == USER for frame in frames) and \
        all(frame["file"] in _THEIR_CYCLE for frame in frames if _is_ours(frame["file"]))


def _mistake(error: BaseException, filename: str, line: int) -> bool:
    """Whether ``error``, last in cadgen's code at ``filename``'s ``line``, is a mistake there: one of ``BUGS``,
    and never at a ``raise`` (``_RAISED``), where cadgen says what it was given in those words on purpose."""
    return isinstance(error, BUGS) and not _RAISED.search(linecache.getline(filename, line))


def _builtin(name: Any) -> type[BaseException] | None:
    """The built-in exception a type's name names (``KeyError``), or ``None``: a module's, or no name at all."""
    import builtins

    found = getattr(builtins, name, None) if isinstance(name, str) and name.isidentifier() else None
    return found if isinstance(found, type) and issubclass(found, BaseException) else None


def _told_frames(found: Mapping[str, Any]) -> list[tuple[str, str, int]]:
    """An error's frames as another part of cadgen told them (``[{file, line, function}]``, innermost last)."""
    frames = []
    for frame in found.get("frames") or ():
        if isinstance(frame, Mapping) and isinstance(frame.get("file"), str):
            line = frame.get("line")
            frames.append((frame["file"], str(frame.get("function") or ""), line if type(line) is int and line >= 0 else 0))
    return frames


def told_signature(found: Mapping[str, Any], where: str, *, handled: bool = True) -> dict[str, Any] | None:
    """``signature(error, where, bugs_only=True)`` of an error that another part of cadgen saw and told as facts
    rather than raised here: its type by name (a built-in's, or ``module.Name``) and its frames, each a file as
    Python had it, a function and a line -- the engine's verbs tell a worker's error so (``cad._engine.api``).
    A mistake in cadgen's own code, named as ``signature`` names one, or ``None``. Never raises."""
    try:
        kind = _builtin(found.get("type"))
        if where not in WHERE or kind is None or not issubclass(kind, BUGS):
            return None
        frames, decisive = _named_frames(_told_frames(found))
        if decisive is None or decisive[0] is None or _RAISED.search(linecache.getline(decisive[1], decisive[2])):
            return None
        frames = frames[-MAX_FRAMES:]
        if issubclass(kind, RecursionError) and _their_cycle(frames):
            return None
        return {"where": where, "type": kind.__qualname__, "handled": bool(handled), "frames": frames}
    except Exception:  # noqa: BLE001 - a crash that cannot be named is not sent
        LOG.debug("could not name a told crash", exc_info=True)
        return None


# The CAD kernel's packages, by their import names: an error of one of theirs is the kernel refusing what a model
# asked (``told_failure``), even where cadgen's dependencies cannot be read (``_places``).
_KERNEL = frozenset({"nanocct", "build123d"})


def told_failure(found: Mapping[str, Any]) -> str:
    """``build_failure`` of an error told as facts (``told_signature``'s, with ``engine``: the engine's own code
    raised it, and ``refused``: the engine refused the request by name), never from what it said: a refusal
    (``refused``); one its type names (``FAILED_TYPES``: the engine could start no kernel process, the server is
    older than the library); cadgen's mistake
    (``bug``); one its class says (``_BUILD_ERRORS``, by a built-in's name); else
    the engine's (``export_error``: writing what the model made) or, for the model's own error, the class's
    module -- cadgen's (``refused``), the kernel's or a library's (``kernel_error``), anyone else's
    (``model_error``). Never raises."""
    try:
        if found.get("refused"):
            return "refused"
        if FAILED_TYPES.get(str(found.get("type"))) in BUILD_FAILURES:
            return FAILED_TYPES[str(found.get("type"))]
        if told_signature(found, "build") is not None:
            return "bug"
        kind = _builtin(found.get("type"))
        for named, reason in _BUILD_ERRORS:
            if kind is not None and issubclass(kind, named):
                return reason
        if found.get("engine"):
            return "export_error"
        name = found.get("type")
        if not isinstance(name, str) or not name:
            return "other"
        top, dot, _rest = name.partition(".")
        if dot and top in OWN:
            return "refused"
        return "kernel_error" if dot and (top in _KERNEL or top in _places()[1]) else "model_error"
    except Exception:  # noqa: BLE001 - a reason never fails the failure it names
        LOG.debug("could not tell why a build failed", exc_info=True)
        return "other"


# Why a failure failed, where cadgen named it (``because``): a word of ``BUILD_FAILURES`` or ``SNAPSHOT_FAILURES``.
_BECAUSE = "__cadgen_failure__"
# Errors that say why by what they are, whoever raised them, by the first of their classes named here. Only a
# module that is not there is the machine's: another ``ImportError`` (``from build123d import Boxx``) is whoever's
# code asked for the name, decided below.
_BUILD_ERRORS: tuple[tuple[type[BaseException], str], ...] = (
    (SyntaxError, "script_error"), (ModuleNotFoundError, "missing_module"), (FileNotFoundError, "missing_file"),
    (TimeoutError, "timeout"), (MemoryError, "memory"), (OSError, "io_error"))


def because(error: BaseException, reason: str) -> BaseException:
    """Name why ``error`` failed (a word of ``BUILD_FAILURES`` or ``SNAPSHOT_FAILURES``) where cadgen raises or
    first catches it: the innermost name stands. ``error``, for ``raise because(...)``. Never raises."""
    with contextlib.suppress(Exception):
        if not isinstance(getattr(error, _BECAUSE, None), str):
            setattr(error, _BECAUSE, reason)
    return error


def _named(error: BaseException, vocabulary: frozenset[str]) -> str | None:
    reason = getattr(error, _BECAUSE, None)
    return reason if reason in vocabulary else None


def _whose(error: BaseException) -> tuple[str | None, tuple[str, str, int] | None]:
    """Whose code ``error`` came from: where its innermost frame lives (``ours``, ``site``, ``stdlib``, or
    ``user``: the person's), and its innermost frame of cadgen's or the person's -- whose, its file, its line."""
    raw = [(frame.f_code.co_filename, frame.f_code.co_qualname, int(line or 0))
           for frame, line in traceback.walk_tb(error.__traceback__)]
    found = _located(raw[-1][0]) if raw else None
    innermost = (found[0] if found else "user") if raw else None
    _frames, named = _named_frames(raw)  # whose: as a crash finds it, past cadgen's wrappers that passed a call on
    decisive = None if named is None else ("user" if named[0] is None else "ours", named[1], named[2])
    return innermost, decisive


def _bug(error: BaseException, decisive: tuple[str, str, int] | None) -> bool:
    """A mistake in cadgen's own code: what ``signature(bugs_only=True)`` reports as a crash."""
    return decisive is not None and decisive[0] == "ours" and _mistake(error, decisive[1], decisive[2])


def build_failure(error: BaseException) -> str:
    """Why a build failed (one of ``BUILD_FAILURES``), from what ``error`` is and whose code raised it, never
    from what it says: cadgen's mistake (``bug``, as ``signature`` finds one); a reason cadgen named where it
    raised it (``because``); one its class says (``_BUILD_ERRORS``); else whose code was last -- the person's
    (``model_error``, or ``kernel_error`` when the CAD kernel or a library under it raised), or cadgen's (on
    purpose, ``refused``, or ``export_error`` when the kernel raised under it). Never raises."""
    try:
        innermost, decisive = _whose(error)
        if _bug(error, decisive):
            return "bug"
        named = _named(error, BUILD_FAILURES)
        if named:
            return named
        for kind, reason in _BUILD_ERRORS:
            if isinstance(error, kind):
                return reason
        if decisive is None:
            return "other"
        if decisive[0] == "user":
            return "kernel_error" if innermost == "site" else "model_error"
        return "export_error" if innermost == "site" else "refused"
    except Exception:  # noqa: BLE001 - a reason never fails the failure it names
        LOG.debug("could not tell why a build failed", exc_info=True)
        return "other"


def _exit_status(status: Any) -> bool:
    """Whether ``status`` reads as a process's exit status: an exit code or a signal (``-N``), or on
    Windows the exception code a fault ended it with (an NTSTATUS error, ``0xC0000000`` and up)."""
    return type(status) is int and (-512 < status < 512 or 0xC0000000 <= status <= 0xFFFFFFFF)


def died(status: Any) -> dict[str, Any]:
    """A build worker that died under a job (a native crash, or killed for memory): a crash with no
    frames to show, its exit status what there is to tell."""
    found = {"where": "build", "type": "WorkerDied", "handled": False, "frames": []}
    if _exit_status(status):
        found["status"] = status
    return found


def valid_signature(found: Any) -> bool:
    """Whether a crash another process made -- a page's, a worker's, a command's -- is one this module
    would have made: checked before it is noted, as the receiver checks it again."""
    if not isinstance(found, dict) or not set(found) <= {"where", "type", "handled", "frames", "tool", "status",
                                                         "cause"}:
        return False
    if "cause" in found and not (found.get("type") == KERNEL_UNAVAILABLE and found["cause"] in KERNEL_CAUSES):
        return False
    frames = found.get("frames")
    if (found.get("where") not in WHERE or not isinstance(found.get("handled"), bool) or not isinstance(frames, list)
            or len(frames) > MAX_FRAMES or not isinstance(found.get("type"), str)
            or not (found["type"] in (USER, "<?>") or _TYPE.fullmatch(found["type"]))):
        return False
    if "tool" in found and not (isinstance(found["tool"], str) and _TOOL.fullmatch(found["tool"])):
        return False
    if "status" in found and not _exit_status(found["status"]):
        return False
    for frame in frames:
        if not isinstance(frame, dict) or not set(frame) <= {"file", "function", "line", "column", "chunk_id"}:
            return False
        # A page's chunk, by the debug id its build stamped on it and on its source map: nothing else.
        if "chunk_id" in frame and not (found["where"] == "page" and isinstance(frame["chunk_id"], str)
                                        and _CHUNK_ID.fullmatch(frame["chunk_id"])):
            return False
        file, function = frame.get("file"), frame.get("function")
        if not (isinstance(file, str) and (file in (USER, "<?>", "<frozen>") or _FILE.fullmatch(file))):
            return False
        if not (isinstance(function, str) and (function in (USER, "<?>") or _FUNCTION.fullmatch(function))):
            return False
        if any(key in frame and not (type(frame[key]) is int and 0 <= frame[key] < 10_000_000) for key in ("line", "column")):
            return False
    return True


def report(error: BaseException, where: str, *, tool: str | None = None, handled: bool = True,
           bugs_only: bool = False) -> None:
    """Note a crash where no recorder sends (``signature``): kept in the spool for the next process that sends
    (``hand_over``), never sent from here, and never raising into the code that failed."""
    try:
        found = signature(error, where, tool=tool, handled=handled, bugs_only=bugs_only)
        if found is None:
            return
        hand_over({"crashes": [found]})
    except Exception:  # noqa: BLE001 - reporting a crash never makes another
        LOG.debug("could not report a crash", exc_info=True)


def hand_over(counts: dict[str, Any]) -> bool:
    """What a process that sends nothing itself counted -- a command's crash, a drawing made -- kept in the spool
    (``spool``), and the sender started when the spool has waited a window (``telemetry_send.start_if_due``).
    Never raises, never waits on the network."""
    try:
        if refused():
            return False
        kept = spool(counts)
        if kept:
            from cad._telemetry import send as telemetry_send

            telemetry_send.start_if_due()
        return kept
    except Exception:  # noqa: BLE001 - a count kept or not never fails what made it
        LOG.debug("could not hand over a count", exc_info=True)
        return False


def _app(client: str | None = None, environ: Mapping[str, str] | None = None) -> str:
    """The agent app a count comes from, detected, never told: from the MCP handshake's client name where there is
    one (``client``), else from the markers a program sets in its shell (read from ``environ``), else ``unknown``
    (``engine_host.app``)."""
    from cad._viewer.host import app

    return app(client, environ) or "unknown"


def source(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Where a command's or a build's counts come from, written into each spool row (``spool``) so that whichever
    process's sender sends it says who counted it: the version counting it now (``installation_version``) and the
    agent app, detected from ``env`` (the asker's, by default this process's environment)."""
    return {"version": _token(installation_version(), 32) or "unknown",
            "app": _app(None, os.environ if env is None else env)}


def spool(counts: dict[str, Any], *, path: Path | None = None, env: Mapping[str, str] | None = None) -> bool:
    """Keep a command's counts for the next process that sends (``Recorder.take``, by way of its flush): the
    command itself, its crashes and drawings (``hand_over``) and what the engine's verbs count, and the builds the daemon answers
    (``cad._telemetry.observers``). One line, under the
    answer in force (``_answer``), stamped with when it was kept (``at``: how long the spool has waited,
    ``cad._telemetry.send``) and with who counted it (``source``: the version and the app ``env``
    names), and only while sharing is on -- by this process's environment, or
    ``env``, the asker's (``status``): a sender takes a line only under that
    same answer, and a no deletes them all (``choose``). Past ``SPOOL_BYTES`` nothing more is kept. A local
    write under the state folder's one lock, safe from any thread. Never raises."""
    try:
        if not isinstance(counts, dict) or not any(counts.get(name) for name in ("builds", "snapshots", "features",
                                                                                  "crashes", "health", "commands")):
            return False  # nothing counted, nothing to keep
        path = path or settings_path()
        if not status(path=path, probe=False, env=env)["sharing"]:
            return False
        return _keep(path, SPOOL, {"answer": list(_answer(_read(path) or {})), "at": round(time.time(), 3),
                                   "source": source(env), "counts": counts})
    except Exception:  # noqa: BLE001 - a count kept or not never fails the command that made it
        LOG.debug("could not keep a command's counts", exc_info=True)
        return False


def arrival(step: str, *, route: str, earlier: str | None, outcome: str, reason: str | None = None,
            attempts: int | None = None) -> bool:
    """Count one step of how this computer got to this version (``ARRIVAL_OUTCOMES``): its setup, its server serving
    for the first time, the hand-over that server runs after it -- by ``route`` (``ROUTES``), from version ``earlier``
    (None: no version was installed before it), ended as ``outcome``; a failed one for ``reason``
    (``ARRIVAL_FAILURES``: anything else is ``other``), a hand-over after ``attempts`` (a whole number, capped at
    ``MAX_ATTEMPTS``). A word outside these, or an ``earlier`` that is no version's name, is not counted.

    From a command's process or a server's alike: kept beside this process's settings (``ARRIVALS``: a process of no
    version's are the state folder's, which 0.11.11 and earlier share) under the answer in force,
    only while sharing is on, as a command's counts are (``spool``), and a sender started at once
    (``telemetry_send.start_now``), so it is sent though no process of this version runs again. A local write and a
    detached start: never the network, never raises. Whether it was kept."""
    try:
        found = _arrival(step, route, earlier, outcome, reason, attempts)
        if found is None or refused():
            return False
        path = settings_path()  # the folder the sender started here reads (``telemetry_send.send``)
        if not status(path=path, probe=False)["sharing"]:
            return False
        if not _keep(path, ARRIVALS, {"answer": list(_answer(_read(path) or {})), "at": round(time.time(), 3),
                                      "source": source(), "arrival": found}):
            return False
        from cad._telemetry import send as telemetry_send

        telemetry_send.start_now(path)
        return True
    except Exception:  # noqa: BLE001 - a step counted or not never fails the step
        LOG.debug("could not count an arrival", exc_info=True)
        return False


def _arrival(step: Any, route: Any, earlier: Any, outcome: Any, reason: Any = None,
             attempts: Any = None) -> dict[str, Any] | None:
    """An arrival as it is kept and sent (``EVENTS``' names): ``reason`` only with ``failed``, ``attempts`` only for a
    hand-over; or None for one that is not counted."""
    outcomes = ARRIVAL_OUTCOMES.get(step) if isinstance(step, str) else None
    if outcomes is None or route not in ROUTES or outcome not in outcomes:
        return None
    came = "none" if earlier is None else earlier
    if not (isinstance(came, str) and _EARLIER.fullmatch(came)):
        return None
    found = {"step": step, "route": route, "from": came, "outcome": outcome}
    if outcome == "failed":
        found["reason"] = reason if isinstance(reason, str) and reason in ARRIVAL_FAILURES[step] else "other"
    if step == "handover":
        if type(attempts) is not int or attempts < 0:
            return None
        found["attempts"] = min(attempts, MAX_ATTEMPTS)
    return found


def update(*, earlier: str | None, outcome: str, reason: str | None = None, tries: int = 1,
           installer: str | None = None, asked: bool = False, plugin: str = "none", cause: str | None = None) -> bool:
    """Count one attempt of cad's own update that ended (``update``; ``auto_update.report`` calls it once per attempt,
    and ``auto_update.due`` once for each release no update could begin for): from version ``earlier`` (None:
    ``none``), ended as ``outcome`` (``UPDATE_OUTCOMES``), a failure's ``reason`` (``UPDATE_FAILURES``), why it did not
    install a newer cad (``cause``: ``UPDATE_CAUSES`` of its outcome; None, ``none``), after ``tries`` (a whole number
    from 1, capped at ``MAX_ATTEMPTS``; 0 for an update that could not begin), by ``installer``
    (``UPDATE_INSTALLERS``), typed (``asked``) or not, and the install command's run for the cad it installed
    (``plugin``: ``UPDATE_PLUGIN``, ``none`` but where it installed one). A word outside these is not counted.
    Kept and sent as an arrival is (``arrival``): under the answer in force, only while sharing is on, a sender started
    at once. Never the network, never raises. Whether it was kept."""
    try:
        found = _update_event(earlier, outcome, reason, tries, installer, asked, plugin, cause)
        if found is None or refused():
            return False
        path = settings_path()
        if not status(path=path, probe=False)["sharing"]:
            return False
        if not _keep(path, ARRIVALS, {"answer": list(_answer(_read(path) or {})), "at": round(time.time(), 3),
                                      "source": source(), "update": found}):
            return False
        from cad._telemetry import send as telemetry_send

        telemetry_send.start_now(path)
        return True
    except Exception:  # noqa: BLE001 - an update counted or not never fails the server
        LOG.debug("could not count an update", exc_info=True)
        return False


def _update_event(earlier: Any, outcome: Any, reason: Any, tries: Any, installer: Any, asked: Any,
                  plugin: Any, cause: Any = None) -> dict[str, Any] | None:
    """An update as it is kept and sent (``EVENTS``' names): ``reason`` only with ``failed`` or ``restored``, a
    ``plugin`` other than ``none`` only with ``installed``, a ``cause`` with every other outcome (``UPDATE_CAUSES``;
    None, as an update a release before schema 13 kept has, ``none``), ``tries`` 0 only for one that could not begin;
    or None for one that is not counted."""
    came = "none" if earlier is None else earlier
    if outcome not in UPDATE_OUTCOMES or not (isinstance(came, str) and _EARLIER.fullmatch(came)):
        return None
    if installer not in UPDATE_INSTALLERS or type(asked) is not bool or plugin not in UPDATE_PLUGIN:
        return None
    if type(tries) is not int or tries < 0 or (tries == 0) != (outcome == "blocked") \
            or (plugin != "none" and outcome != "installed"):
        return None
    found: dict[str, Any] = {"from": came, "outcome": outcome}
    if outcome in UPDATE_FAILURES:
        if reason not in UPDATE_FAILURES[outcome]:
            return None
        found["reason"] = reason
    found.update(tries=min(tries, MAX_ATTEMPTS), installer=installer, asked=asked, plugin=plugin)
    if outcome == "installed":
        return found if cause is None else None
    word = "none" if cause is None else cause
    if not (isinstance(word, str) and word in UPDATE_CAUSES[outcome]):
        return None
    found["cause"] = word
    return found


def in_force() -> Any:
    """Which answer is in force now (``_answer``), for a count that is made as something long ends (``install``'s
    ``under``): read as it begins, so what began under another answer -- before the person was told, before a yes --
    is never kept. Never raises: where it cannot be read, an answer nothing is kept under."""
    try:
        return list(_answer(_read(settings_path()) or {}))
    except Exception:  # noqa: BLE001 - an answer that cannot be read is none to count under
        LOG.debug("could not read the answer in force", exc_info=True)
        return _UNREAD


def install(*, by: str, busy: bool = False, stopped: bool = False, logo: str = "none", colour: str = "none",
            seconds: float = 0.0, apps: Any = (), under: Any = None) -> bool:
    """Count one run of the plugin's install in the agent apps that ended (``install``, and an ``install_failure``
    for each app where it failed; ``cad._cli.plugin`` calls it once per run): begun by ``by`` (``INSTALL_BY``),
    its terminal shown ``logo`` in ``colour`` (``INSTALL_LOGOS``, ``INSTALL_COLOURS``), after ``seconds``, with
    ``apps`` the apps it found, each ``(app, status, reason, seconds)``: cad's key for the app, what was done there
    (``INSTALL_STATUSES``), and for a failed one why (``INSTALL_FAILURES``: anything else is ``other``). Every app
    found is counted (``found``, ``failed``); only a failed one is kept by name: which agent apps a computer has is
    never sent. ``busy``: another run was going and this one ran nothing; it names no app. ``stopped``: its deadline
    stopped it before it was done; its apps are those it had found by then. Whether a run that ended ended well is not
    told but read from its apps (``_install_run``), so no run is counted as ended in a way its apps deny. A word
    outside these, an app's key of another shape, more apps than ``MAX_INSTALL_APPS``, or a run both busy and stopped,
    is not counted.

    ``under``: the answer in force when the run began (``in_force``); under another now, nothing is kept.
    Kept and sent as an arrival is (``arrival``), in a file of its own (``INSTALLS``): under the answer in force, only
    while sharing is on, a sender started at once. Never the network, never raises. Whether it was kept."""
    try:
        found = _install_run(by, busy, stopped, logo, colour, seconds, apps)
        if found is None or refused():
            return False
        path = settings_path()
        if not status(path=path, probe=False)["sharing"]:
            return False
        answer = list(_answer(_read(path) or {}))
        if under is not None and under != answer:
            return False
        if not _keep(path, INSTALLS, {"answer": answer, "at": round(time.time(), 3), "source": source(),
                                      "install": found}):
            return False
        from cad._telemetry import send as telemetry_send

        telemetry_send.start_now(path)
        return True
    except Exception:  # noqa: BLE001 - a run counted or not never fails the run
        LOG.debug("could not count an install", exc_info=True)
        return False


def _whole_seconds(value: Any) -> int | None:
    """Seconds as ``install`` counts them: whole, none past ``MAX_INSTALL_SECONDS``; None for what is no time."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        return None
    return min(int(value), MAX_INSTALL_SECONDS)


def _install_run(by: Any, busy: Any, stopped: Any, logo: Any, colour: Any, seconds: Any,
                 apps: Any) -> dict[str, Any] | None:
    """A run of the plugin's install as it is kept (``INSTALLS``, ``_install_event``): what its ``install`` event says
    (``EVENTS``' names) and, as ``failures``, what each of its ``install_failure`` events says -- the failed apps
    alone, so no app done well is ever named --; or None for one that is not counted. ``found`` and ``failed`` are
    counted from every app in ``apps``, and ``outcome`` decided here and nowhere else: ``busy`` (which names no app:
    one that does is not counted), ``stopped`` (whatever it found), else, for a run that ended, ``failed`` exactly
    where it found an app and every one failed and ``ok`` anywhere else -- the one reading the receiver takes."""
    took = _whole_seconds(seconds)
    if type(busy) is not bool or type(stopped) is not bool or (busy and stopped):
        return None
    if took is None or not isinstance(apps, (list, tuple)) or len(apps) > (0 if busy else MAX_INSTALL_APPS):
        return None
    found, failures = 0, []
    for each in apps:
        if not isinstance(each, (list, tuple)) or len(each) != 4:
            return None
        app, did, reason, app_took = each
        app_took = _whole_seconds(app_took)
        if not (isinstance(app, str) and _APP.fullmatch(app)) or did not in INSTALL_STATUSES or app_took is None:
            return None
        found += 1
        if did == "failed":
            failures.append({"app": app, "reason": reason if isinstance(reason, str) and reason in INSTALL_FAILURES
                             else "other", "seconds": app_took})
    outcome = "busy" if busy else "stopped" if stopped else "failed" if found and len(failures) == found else "ok"
    return _install_event({"by": by, "outcome": outcome, "logo": logo, "colour": colour, "seconds": took,
                           "found": found, "failed": len(failures), "failures": failures})


def _count_of(value: Any, most: int) -> bool:
    """Whether ``value`` is a whole number, not a bool, from 0 to ``most``."""
    return type(value) is int and 0 <= value <= most


def _install_event(found: Any) -> dict[str, Any] | None:
    """A run as it is kept (``_install_run``) where it is exactly one: ``by``, ``outcome``, ``logo``, ``colour``,
    ``seconds``, ``found``, ``failed`` and ``failures`` (each ``{app, reason, seconds}``, one per failed app, so as many
    as ``failed``), every word of its vocabulary and every number in range, and its outcome the one its counts allow
    (the receiver's cross rules: ``busy`` found none; ``stopped`` any; else ``failed`` exactly where it found one and
    every one failed); else None. A line changed on disk says nothing."""
    names = ("by", "outcome", "logo", "colour", "seconds", "found", "failed", "failures")
    if not isinstance(found, dict) or set(found) != set(names) or not isinstance(found["failures"], list):
        return None
    words = ((found["by"], INSTALL_BY), (found["outcome"], INSTALL_OUTCOMES), (found["logo"], INSTALL_LOGOS),
             (found["colour"], INSTALL_COLOURS))
    if not all(isinstance(word, str) and word in among for word, among in words):
        return None
    apps, failed, outcome = found["found"], found["failed"], found["outcome"]
    if not (_count_of(found["seconds"], MAX_INSTALL_SECONDS) and _count_of(apps, MAX_INSTALL_APPS)
            and _count_of(failed, apps) and len(found["failures"]) == failed):
        return None
    if outcome == "busy" and apps:
        return None
    if outcome in ("ok", "failed") and (outcome == "failed") != (apps >= 1 and failed == apps):
        return None
    for row in found["failures"]:
        if not (isinstance(row, dict) and set(row) == {"app", "reason", "seconds"} and isinstance(row["app"], str)
                and _APP.fullmatch(row["app"]) and isinstance(row["reason"], str) and row["reason"] in INSTALL_FAILURES
                and _count_of(row["seconds"], MAX_INSTALL_SECONDS)):
            return None
    return {name: found[name] for name in names[:-1]} | {"failures": [dict(row) for row in found["failures"]]}


def _install_kept(found: Any) -> dict[str, Any] | None:
    """A kept run (``_install_run``) as it is taken to be sent: itself where it is exactly one ``install`` would
    keep (``_install_event``), else None -- a line changed on disk says nothing."""
    checked = _install_event(found)
    if checked is None or json.dumps(checked, sort_keys=True) != json.dumps(found, sort_keys=True):
        return None
    return checked


def _take_spool(path: Path, name: str = SPOOL, key: str | tuple[str, ...] = "counts") -> list[dict[str, Any]]:
    """What commands kept (``spool``), or exiting processes (``KEPT``, each line a ``batch``), taken whole
    by one process: moved aside under the state folder's one lock, so no line is taken twice or lost to a process
    appending meanwhile."""
    kept = path.with_name(name)
    if not kept.exists():
        return []
    taken = path.with_name(f"{name}{temp_suffix()}")
    with state(path.parent):
        try:
            replace_atomic(kept, taken)
        except FileNotFoundError:
            return []
    try:
        lines = taken.read_text(encoding="utf-8").splitlines()
    finally:
        with contextlib.suppress(OSError):
            taken.unlink()
    found = []
    for line in lines:
        with contextlib.suppress(ValueError):
            entry = json.loads(line)
            if isinstance(entry, dict) and any(isinstance(entry.get(each), dict)
                                               for each in ((key,) if isinstance(key, str) else key)):
                found.append(entry)
    return found


def _keep(path: Path, name: str, entry: dict[str, Any]) -> bool:
    """One line appended to the kept file ``name`` beside the settings, under the state folder's one lock: past
    ``SPOOL_BYTES`` nothing more is kept. A local write, never the network."""
    line = json.dumps(entry, separators=(",", ":"))
    kept = path.with_name(name)
    with state(path.parent):
        size = kept.stat().st_size if kept.exists() else 0
        if size + len(line) + 1 > SPOOL_BYTES:
            return False
        with open(kept, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    return True


def _drop_spool(path: Path) -> None:
    """A no: what commands and exiting processes kept for sending is deleted, not left to be dropped later."""
    with contextlib.suppress(OSError), state(path.parent):
        for name in (SPOOL, ARRIVALS, INSTALLS, KEPT):
            path.with_name(name).unlink(missing_ok=True)


def _outcome(sent: Any) -> str:
    """What a send returned, read as ``ok``, ``refused`` or ``failed`` (``_post``; a test's sender may say
    ``True`` or ``False``)."""
    return "ok" if sent is True else "failed" if sent in (False, None) else sent


def _guarded(default: Callable[[], Any]):
    """Never raise into the process that counts: a failure is a debug line and ``default()``."""
    def decorate(method):
        @functools.wraps(method)
        def guarded(self, *args, **kwargs):
            try:
                return method(self, *args, **kwargs)
            except Exception:  # noqa: BLE001 - telemetry never fails what it counts
                LOG.debug("telemetry %s failed", method.__name__, exc_info=True)
                return default()
        return guarded
    return decorate


def _order(key: tuple[Any, ...]) -> tuple[str, ...]:
    """An event's key as batches order them: by its names as text, an arrival's unsent name (None) and its
    attempts (a number) among them, and a run's seconds and numbers of apps."""
    return tuple("" if part is None else str(part) for part in key)


class _Tally:
    """What a process noted since its last batch: counts under ``EVENTS``' names, and crashes, each
    sent once with how many times it happened."""

    def __init__(self, rows: dict[tuple[str, ...], list[float]] | None = None,
                 crashes: dict[str, list[Any]] | None = None) -> None:
        self.rows = rows if rows is not None else {}  # (event, *names) -> its counts, in ``EVENTS`` order
        self.crashes = crashes if crashes is not None else {}  # its key -> [signature, count]

    def __bool__(self) -> bool:
        return bool(self.rows or self.crashes)

    def crashed(self, found: dict[str, Any], count: int = 1) -> None:
        key = json.dumps(found, sort_keys=True)
        if key in self.crashes:
            self.crashes[key][1] += count
        elif len(self.crashes) < CRASHES_PENDING:
            self.crashes[key] = [found, count]

    def note(self, event: str, names: tuple[str, ...], counts: dict[str, float]) -> None:
        self._add((event, *names), [counts.get(name, 0) for name in EVENTS[event][1]])

    def _add(self, key: tuple[str, ...], values: list[float]) -> None:
        counted = EVENTS[key[0]][1]
        row = self.rows.setdefault(key, [0] * len(counted))
        for index, (name, value) in enumerate(zip(counted, values)):
            row[index] = max(row[index], value) if name == "longest" else row[index] + value

    def merge(self, other: _Tally) -> None:
        """Add ``other``'s counts to these: what a batch had no room for, kept for the next."""
        for key, values in other.rows.items():
            self._add(key, values)
        for found, count in other.crashes.values():
            self.crashed(found, count)

    def split(self, limit: int) -> tuple[_Tally, _Tally]:
        """The first ``limit`` events -- counts first, then up to ``CRASHES_PER_BATCH`` crashes -- and the
        rest: what a batch has room for, and the next batch's."""
        keys = sorted(self.rows, key=_order)[:limit]
        crashes = list(self.crashes)[:max(0, min(CRASHES_PER_BATCH, limit - len(keys)))]
        return (_Tally({key: self.rows[key] for key in keys}, {key: self.crashes[key] for key in crashes}),
                _Tally({key: value for key, value in self.rows.items() if key not in keys},
                       {key: value for key, value in self.crashes.items() if key not in crashes}))

    def events(self) -> list[dict[str, Any]]:
        events = []
        for key in sorted(self.rows, key=_order):
            names, counted = EVENTS[key[0]]
            events.append({"name": key[0], **{name: value for name, value in zip(names, key[1:]) if value is not None},
                           **{name: round(value, 1) if name in ("seconds", "longest") and key[0] != "control" else int(value)
                              for name, value in zip(counted, self.rows[key])}})
        return events + [{"name": "exception", **found, "count": count} for found, count in self.crashes.values()]


def _kept_source(found: Any) -> tuple[str | None, str]:
    """Who counted a spool row (``spool``'s ``source``), as a recorder keeps it apart (``Source``): each field the
    receiver would take, else this process's own version, an unknown app (a row an earlier version kept with none).
    A row an earlier build kept with a ``channel`` is read as ever, the channel left out."""
    found = found if isinstance(found, dict) else {}
    version, app = found.get("version"), found.get("app")
    return (version if isinstance(version, str) and _token(version, 32) == version and version else None,
            app if isinstance(app, str) and _APP.fullmatch(app) else "unknown")


_APP = re.compile(r"[a-z0-9][a-z0-9._-]{0,39}")
# Who counted a use (``Recorder``): the version that counted it (None: this process's own, read as a batch is made)
# and its app (``_app``).
Source = tuple  # (version | None, app)


class Sourced:
    """A recorder as one session sees it (``Recorder.of``): every use noted through it counted under that session's
    app, and the client its initialize names kept for their batch. Everything else is the recorder's."""

    def __init__(self, recorder: Recorder, key: Source) -> None:
        self._recorder, self._key = recorder, key

    def __getattr__(self, name: str) -> Any:
        found = getattr(self._recorder, name)
        if not callable(found):
            return found
        recorder, key = self._recorder, self._key

        def counted(*args: Any, **kwargs: Any) -> Any:
            with recorder._counting(key):
                return found(*args, **kwargs)

        return counted


class Recorder:
    """Notes one process's use -- tool calls, view activity, files on screen, builds, snapshots,
    features, a view's controls and the engine daemon's health -- and sends it while sharing is on, and with it, as
    a batch of its own, what commands and scripts kept for a sender (``_spooled``). What it noted is kept apart by
    who counted it -- the version and the app (``Source``: a session's, through ``of``) -- and sent as
    one batch for each. Every method is guarded (see the module docstring): it never raises, and none waits on the
    network."""

    def __init__(self, *, process: str = "app", path: Path | None = None,
                 send: Callable[[dict[str, Any]], Any] | None = None, interval: float = FLUSH_SECONDS,
                 collect: Callable[[Recorder], Any] | None = None, kept_after: float = KEPT_SECONDS) -> None:
        self.path = path
        # Called as each batch is made, to note what is counted elsewhere.
        self._collect = collect
        self._send = send or (lambda payload: _post(f"{api_url()}/events", payload))
        self._interval = interval
        self._kept_after = kept_after
        self._lock = threading.Lock()
        self._session = str(uuid.uuid4())
        self._context: dict[str, Any] = {"process": process if process in PROCESSES else "app", "platform": "other"}
        self._installation: str | None = None  # the version the installation runs as (``_version``)
        # What was noted since the last batch, by who counted it (``Source``), and the client and presentation each
        # session's initialize named, by its app (``started``).
        self._tallies: dict[Source, _Tally] = {}
        self._clients: dict[tuple[str], tuple[dict[str, Any], str]] = {}
        self._local = threading.local()  # the source a session's use is counted under now (``_counting``)
        # The batches the receiver did not take, each whole, and the answer they were made under: sent again, as
        # they are, before anything newer (``flush``). What is noted meanwhile waits in the tallies.
        self._unsent: tuple[list[dict[str, Any]], Any] | None = None
        # The batches on their way now, and their answer: kept as the process exits too (``close``), since a send
        # may yet fail with nothing left to keep it. Sent again when taken after all, their ids make each one.
        self._sending: tuple[list[dict[str, Any]], Any] | None = None
        self._day = ""
        # The files a view showed today, by absolute path, and the documents, by id: never leaves this process.
        self._shown: set[str] = set()
        self._basis: Any = _UNREAD  # the answer in force when what is noted now began to be noted
        self._choices = 0  # the choices made here: a batch that failed is kept only if none came since
        self._off = False  # a no this process could not keep: nothing more is sent from it
        self._timer: threading.Event | None = None
        self._describe()
        # What ``cadgen`` commands and the daemon's builds counted (``spool``) goes as a batch of its own, the process
        # ``cli`` with no client or presentation, whichever process sends it: a ``cli`` recorder takes it into its
        # own tally (``_drain``); any other holds a ``cli`` recorder for it, sent, told a choice and closed with this
        # one, never on a timer of its own.
        self._spooled: Recorder | None = (None if self._context["process"] == "cli"
                                          else Recorder(process="cli", path=path, send=self._send))

    @_guarded(lambda: None)
    def _describe(self) -> None:
        self._context.update(platform=platform_name(), arch=_token(_platform.machine().lower(), 16))

    def of(self, client: Any = None) -> Sourced:
        """This recorder as a session sees it (``Sourced``): its use counted under the app its MCP client's name
        says (``client``)."""
        return Sourced(self, (None, _app(client if isinstance(client, str) else None, {})))

    @contextlib.contextmanager
    def _counting(self, key: Source):
        before = getattr(self._local, "source", None)
        self._local.source = key
        try:
            yield
        finally:
            self._local.source = before

    def _source(self) -> Source:
        """Who counts a use noted now: the session's this thread notes it for (``of``), else this process's own --
        the app the client it was started for names (``started``; a page's own names none)."""
        found = getattr(self._local, "source", None)
        if found is not None:
            return found
        client = self._context.get("client") or {}
        return (None, _app(client.get("name"), {}))

    def _tally(self, key: Source | None = None) -> _Tally:
        """Under the lock: the tally of what ``key`` (else ``_source()``) counted since the last batch."""
        return self._tallies.setdefault(key or self._source(), _Tally())

    def _version(self) -> str:
        """The version this installation runs as (``installation_version``: a development install's
        ``<version>-dev.<time>`` too, so what it sends is told apart from the release's), read once, as the first
        batch is made: at start it would wake the state folder's registry, which a CAD app's initialize never
        needs."""
        if self._installation is None:
            self._installation = _token(installation_version(), 32) or "unknown"
        return self._installation

    @_guarded(lambda: None)
    def _decision(self) -> Any:
        """When the answer in force now was given, and when the person was told what is sent by default:
        which answer it is (``(None, None)``: none, or none readable)."""
        return _answer(_read(self.path or settings_path()) or {})

    def _first_use(self) -> Any:
        """The answer the first batch began under, read as its first use is noted -- not at start, where
        ``cad-mcp`` reads nothing of the person's until a tool needs it -- and ``_UNREAD`` once known.
        Every later batch begins under the answer the flush before it read."""
        return self._decision() if self._basis is _UNREAD else _UNREAD

    def _begin(self, answer: Any) -> None:
        """Under the lock, before noting a use: the first batch's answer, unless a flush or choice set one."""
        if self._basis is _UNREAD:
            self._basis = answer

    def _note(self, event: str, names: tuple[str, ...], counts: dict[str, float]) -> None:
        """Count a use, in memory only: a flush without consent drops it. Only a process's first use reads
        anything before a flush: the answer it began under (``_first_use``)."""
        answer = self._first_use()
        key = self._source()
        with self._lock:
            self._begin(answer)
            self._tally(key).note(event, names, counts)

    @_guarded(lambda: dict(UNAVAILABLE))
    def status(self) -> dict[str, Any]:
        return dict(UNAVAILABLE) if self._off else status(path=self.path)

    @_guarded(lambda: {"saved": False, "sharing": None})
    def choose(self, share: bool, *, by: str) -> dict[str, Any]:
        """The person's click or the agent's off: kept now, and any deletion it owes asked for in the
        background. A no that could not be kept still holds for this process: it sends nothing more."""
        chosen = choose(share, by=by, path=self.path)  # forget=None: the id waits as pending
        decision = self._decision()
        for recorder in (self, self._spooled):
            if recorder is not None:
                recorder._chose(decision, share, chosen["saved"])
        if not share:
            self._background(lambda: _forget_owed(self.path))
        return chosen

    def _chose(self, decision: Any, share: bool, saved: bool) -> None:
        """A choice made in this process: nothing noted before it is sent after it, and a no that could not be kept
        still holds here (``_off``)."""
        with self._lock:
            self._tallies, self._unsent = {}, None
            self._basis = decision
            self._choices += 1
        if not share:
            self._off = self._off or not saved
        elif saved:
            self._off = False

    @_guarded(lambda: None)
    def started(self, *, client: dict[str, Any], presentation: str) -> None:
        """Whose use this process's batches count: the agent app a session's initialize names, and how it shows CAD
        (``cad._mcp.server``), or the browser viewer's page as the client ``cad-viewer`` in a ``browser``
        (``cad._viewer.app``)."""
        name, version = client.get("name"), client.get("version")
        said = {"name": _token(name or "unknown", 64), "version": _token(version, 32)}
        key = getattr(self._local, "source", None)
        with self._lock:
            if key is not None:  # a session's: its batch's (``of``)
                self._clients[key[1:]] = (said, presentation)
            else:
                self._context["client"] = said
                self._context["presentation"] = presentation

    @_guarded(lambda: None)
    def called(self, tool: str, ok: bool, reason: str | None = None) -> None:
        """The CAD app ran one of its tools: ``ok`` false when it failed, for ``reason`` (one of ``FAILURES``)."""
        if isinstance(tool, str) and tool not in UNCOUNTED:
            self._note("tool", (tool,), {"calls": 1, "errors": 0 if ok else 1})
            if not ok:
                self._note("tool_failure", (tool, reason if reason in FAILURES else "other"), {"count": 1})

    @_guarded(lambda: "unknown")
    def app(self) -> str:
        """The agent app a use noted now is counted under (``_source``): a session's, through ``of``. A page's
        feedback names it (``cad._service.feedback``)."""
        return self._source()[1]

    @_guarded(lambda: None)
    def viewed(self) -> None:
        """A person touched a CAD view, or it switched models."""
        self._note("view", (), {"calls": 1})

    @_guarded(lambda: None)
    def opened(self, path: Any) -> None:
        """A CAD view has this file on screen: counted by its format the first time today, told apart by
        its path here and never sent."""
        if not isinstance(path, str) or not path:
            return
        kind = FILE_KINDS.get(os.path.splitext(path)[1].lower())
        if kind is not None:
            self._shown_once(os.path.abspath(path), kind)  # one file, however a view spelled it

    @_guarded(lambda: None)
    def opened_document(self, ident: Any) -> None:
        """A model's page has its document on screen (``/p/<id>``): counted as ``model`` the first time today
        and told apart by its id here, never sent. An opened .xbf is a file (``opened``). Nothing is
        built for it, nor counted as a build."""
        if isinstance(ident, str) and ident:
            self._shown_once(f"document:{ident}", "model")  # never an absolute path, which a file's key is

    def _shown_once(self, key: str, kind: str) -> None:
        """A file or a document, by ``key``, counted under ``kind`` the first time today it is shown."""
        day = _day()
        answer = self._first_use()
        source = self._source()
        with self._lock:
            self._begin(answer)
            if day != self._day:
                self._day, self._shown = day, set()
            if key in self._shown or len(self._shown) >= FILES_PER_DAY:
                return
            self._shown.add(key)
            self._tally(source).note("files", (kind,), {"count": 1})

    @_guarded(lambda: None)
    def built(self, kind: str, via: str, outcome: str, seconds: float = 0.0, *, cached: bool = False,
              reason: str | None = None) -> None:
        """A model build, or an export of a file format, asked for ``via`` one of ``VIAS``, ended as one of
        ``OUTCOMES`` after ``seconds``; ``cached``: its xbf was taken whole, and nothing was built. A failed one
        failed for ``reason`` (one of ``BUILD_FAILURES``; anything else is ``other``)."""
        if kind not in KINDS or via not in VIAS or outcome not in OUTCOMES:
            return
        took = _seconds(seconds)
        self._note("build", (kind, via), {"count": 1, "failed": outcome == "failed", "crashed": outcome == "crashed",
                                          "cancelled": outcome == "cancelled", "cached": bool(cached) and outcome == "ok",
                                          "seconds": took, "longest": took})
        if outcome == "failed":
            self._note("build_failure", (kind, via, reason if reason in BUILD_FAILURES else "other"), {"count": 1})

    @_guarded(lambda: None)
    def rendered(self, kind: str, ok: bool, seconds: float = 0.0, reason: str | None = None,
                 part: str | None = None) -> None:
        """A snapshot of a model or file format was rendered, or failed to be, for ``reason`` (one of
        ``SNAPSHOT_FAILURES``; anything else is ``other``); a refused one (``bad_request``) refused ``part`` of
        its request (one of ``SNAPSHOT_PARTS``; anything else, or none, is ``other``), and any other failure
        none."""
        if kind in KINDS:
            self._note("snapshot", (kind,), {"count": 1, "failed": not ok, "seconds": _seconds(seconds)})
            if not ok:
                reason = reason if reason in SNAPSHOT_FAILURES else "other"
                part = (part if part in SNAPSHOT_PARTS else "other") if reason == "bad_request" else "none"
                self._note("snapshot_failure", (kind, reason, part), {"count": 1})

    @_guarded(lambda: None)
    def used(self, feature: str) -> None:
        """One of ``FEATURES`` was used."""
        if feature in FEATURES:
            self._note("feature", (feature,), {"count": 1})

    @_guarded(lambda: None)
    def ran(self, command: Any, flags: Any, failed: Any) -> None:
        """A ``cad`` command ran (``command``): its words (``COMMAND``), the long names of the options its parser
        matched (``FLAG``, ``MAX_FLAGS`` at most), and whether it failed. Anything else -- a word or a name of another
        shape, a value among the names, a ``failed`` that is not true or false -- is not counted."""
        if (isinstance(command, str) and COMMAND.fullmatch(command) and isinstance(flags, list)
                and len(flags) <= MAX_FLAGS and all(isinstance(flag, str) and FLAG.fullmatch(flag) for flag in flags)
                and isinstance(failed, bool)):
            self._note("command", (command, ",".join(sorted(set(flags)))), {"count": 1, "failed": failed})

    @_guarded(lambda: None)
    def controlled(self, control: Any, count: Any, seconds: Any = 0) -> None:
        """A CAD view's page says a person used one of ``CONTROLS`` ``count`` times since it last said, and that a
        tool that stays on was on ``seconds`` whole seconds meanwhile. Anything else -- a name not on the list, a
        number that is not a whole one, or more than one report could say -- is not counted."""
        def whole(value: Any, most: int) -> bool:
            return type(value) is int and 0 <= value <= most

        if control in CONTROLS and whole(count, CONTROL_COUNT) and whole(seconds, CONTROL_SECONDS) and (count or seconds):
            self._note("control", (control,), {"count": count, "seconds": seconds})

    @_guarded(lambda: None)
    def crashed(self, error: BaseException | dict[str, Any], where: str = "", **detail: Any) -> None:
        """A crash: an error caught here, made into its ``signature``, or one another process made (a
        page's, a build worker's, a command's), noted only if it is one this module would make."""
        found = (signature(error, where, **detail) if isinstance(error, BaseException)
                 else error if valid_signature(error) else None)
        if found is None:
            return
        answer = self._first_use()
        key = self._source()
        with self._lock:
            self._begin(answer)
            self._tally(key).crashed(found)

    @_guarded(lambda: None)
    def health(self, name: str, count: int = 1) -> None:
        """The engine daemon's warm workers: one of ``HEALTH`` happened ``count`` times."""
        if name in HEALTH and isinstance(count, int) and count > 0:
            self._note("health", (), {name: count})

    @_guarded(lambda: None)
    def take(self, counts: Any) -> None:
        """A command's counts, kept for the next process that sends (``spool``): the command itself (``ran``), the
        snapshots it rendered, the features it used, its crashes, the builds an earlier cadgen's command made itself, and the engine's
        builds and the health of its workers (``cad._telemetry.observers``). Anything else in it, or
        past ``HANDED`` of any, is not counted."""
        if not isinstance(counts, dict):
            return

        def each(name: str) -> list[Any]:
            found = counts.get(name)
            return found[:HANDED] if isinstance(found, list) else []

        for build in each("builds"):
            if isinstance(build, dict):
                self.built(build.get("kind"), build.get("via"), build.get("outcome"), build.get("seconds"),
                           cached=build.get("cached") is True, reason=build.get("reason"))
        for snapshot in each("snapshots"):
            if isinstance(snapshot, dict) and isinstance(snapshot.get("ok"), bool):
                self.rendered(snapshot.get("format"), snapshot["ok"], snapshot.get("seconds"), snapshot.get("reason"),
                              snapshot.get("part"))
        for feature in each("features"):
            self.used(feature)
        for run in each("commands"):
            if isinstance(run, dict):
                self.ran(run.get("command"), run.get("flags"), run.get("failed"))  # checked there
        for crash in each("crashes"):
            self.crashed(crash)  # checked there: a command is another process
        health = counts.get("health")
        for name, count in (health.items() if isinstance(health, dict) else ()):
            if isinstance(count, int) and 0 < count <= HANDED:
                self.health(name, count)  # checked there: one of ``HEALTH``

    @_guarded(lambda: None)
    def arrived(self, found: Any) -> None:
        """One step of an arrival (``arrival``), as it was kept: noted only if it is one ``arrival`` would keep."""
        checked = _arrival(*(found.get(name) for name in EVENTS["arrival"][0])) if isinstance(found, dict) else None
        if checked is not None:
            self._note("arrival", tuple(checked.get(name) for name in EVENTS["arrival"][0]), {"count": 1})

    @_guarded(lambda: None)
    def updated(self, found: Any) -> None:
        """One attempt of cad's own update (``update``), as it was kept: noted only if it is one ``update`` would keep."""
        checked = (_update_event(*(found.get(name) for name in EVENTS["update"][0])) if isinstance(found, dict)
                   else None)
        if checked is not None:
            self._note("update", tuple(checked.get(name) for name in EVENTS["update"][0]), {"count": 1})

    @_guarded(lambda: None)
    def installed(self, found: Any) -> None:
        """One run of the plugin's install (``install``), as it was kept: noted, with each app where it failed
        (``install_failure``; no other app is ever named), only if it is one ``install`` would keep."""
        checked = _install_kept(found)
        if checked is None:
            return
        self._note("install", tuple(checked[name] for name in EVENTS["install"][0]), {"count": 1})
        for row in checked["failures"]:
            self._note("install_failure", tuple(row[name] for name in EVENTS["install_failure"][0]), {"count": 1})

    def _arrived_or_updated(self, entry: dict[str, Any]) -> None:
        """A line of ``ARRIVALS``: an arrival's step, or an update."""
        if isinstance(entry.get("arrival"), dict):
            self.arrived(entry["arrival"])
        else:
            self.updated(entry.get("update"))

    @_guarded(lambda: None)
    def _drain(self) -> None:
        """Take what commands and scripts kept for a sender (``spool``), the arrivals and updates counted
        (``ARRIVALS``) and the runs of the plugin's install (``INSTALLS``) into
        this ``cli`` recorder's tally: only what they counted under the answer in force now -- the rest was noted
        under another, and is dropped as this process's own would be. An app's or the viewer's recorder takes
        nothing: its ``cli`` recorder does (``_spooled``), so what was built never rides in a batch that names who
        looked."""
        if self._context["process"] != "cli":
            return
        settings = self.path or settings_path()
        answer = None
        for name, key, take in ((SPOOL, "counts", lambda entry: self.take(entry["counts"])),
                                (ARRIVALS, ("arrival", "update"), self._arrived_or_updated),
                                (INSTALLS, "install", lambda entry: self.installed(entry["install"]))):
            kept = _take_spool(settings, name, key)
            if kept and answer is None:
                answer = list(_answer(_read(settings) or {}))
            for entry in kept:
                if entry.get("answer") == answer:
                    with self._counting(_kept_source(entry.get("source"))):
                        take(entry)

    @_guarded(lambda: False)
    def flush(self) -> bool:
        """Send what was used since the last batch, if sharing is on; drop it if not. A deletion still owed --
        here, or, from this process's own settings, by any version on the device (``_forget_owed``) -- is asked for
        first, then the batches exiting processes kept (``send_kept``), then what commands and
        scripts kept, as a ``cli`` batch of its own (``_spooled``), then the batch this one could not send
        (``_resend``): while that is still owed, what came since waits for a later batch. A batch with no use in
        it is not sent. It waits on the network: only the background sender calls it. Whether this process's own
        batch was taken."""
        if self._collect is not None:
            self._collect(self)
        settings = self.path or settings_path()
        _forget_owed(settings)
        self.send_kept()
        if self._spooled is not None:
            self._spooled._send_own(settings)
        return self._send_own(settings)

    @_guarded(lambda: False)
    def _send_own(self, settings: Path) -> bool:
        """This recorder's batches: what commands kept, where this is their sender (``_drain``), the batches not
        taken last time (``_resend``), then new ones (``_batch``: one for each who counted) -- what the receiver does
        not take kept whole, with every batch after it. Whether the new ones were taken."""
        self._drain()
        if not self._resend(settings):
            return False
        taken = self._batch(settings)
        if taken is None:
            return False
        payloads, answer, choices = taken
        return self._send_each(payloads, answer, choices, settings)

    def _send_each(self, payloads: list[dict[str, Any]], answer: Any, choices: int, settings: Path) -> bool:
        """Send ``payloads`` in order, each on its own; at the first the receiver did not take, it and the rest are
        kept whole to be sent again (``_unsent``) -- unless a choice made here while they were on their way cleared
        them (two answers can share a tick). One refused is dropped: it would be refused again with everything after
        it. Whether every one was taken. It waits on the network."""
        taken = True
        for index, payload in enumerate(payloads):
            with self._lock:
                self._sending = (payloads[index:], answer)
            try:
                outcome = _outcome(self._send(payload))
            finally:
                with self._lock:
                    self._sending = None
            if outcome == "failed":
                with self._lock:
                    if self._choices == choices:
                        self._unsent = (payloads[index:], answer)
                return False
            if outcome == "ok":
                self._owe_deletion_if_gone(settings, payload["install"])
            else:
                taken = False  # refused: dropped
        return taken

    def _resend(self, settings: Path) -> bool:
        """Send again, byte for byte, the batches the receiver did not take: it may have taken them after all and its
        answer been lost, and each one's id (``batch``) tells it so. Only under the answer they were made under, as a
        kept batch is (``send_kept``): under another they are dropped. ``True`` when nothing is owed any more --
        sent, refused or dropped -- and new batches may go. It waits on the network."""
        with self._lock:
            unsent, choices = self._unsent, self._choices
            self._unsent = None
        if unsent is None:
            return True
        payloads, answer = unsent
        sharing = not self._off and status(path=self.path, probe=False)["sharing"]
        if not (sharing and _answer(_read(settings) or {}) == answer):
            return True  # dropped
        self._send_each(payloads, answer, choices, settings)
        with self._lock:
            return self._unsent is None  # none owed any more: sent, or refused and dropped

    def _batch(self, settings: Path) -> tuple[list[dict[str, Any]], Any, int] | None:
        """The batches of what this process noted since its last, taken from it: one for each version and app that
        counted (``Source``) -- each under an id of its own, stamped with the time it was made --, the answer
        they were made under, and the choices made here when they were taken; or ``None``, with nothing to send under
        the answer in force, which drops what was noted under another. Reads the settings, never the network."""
        with self._lock:
            if not any(self._tallies.values()):  # nothing to send, nor an answer to read: the next use reads its own
                self._tallies = {}
                self._basis = _UNREAD
                return None
        found = dict(UNAVAILABLE) if self._off else status(path=self.path, probe=False)
        decided = _answer((_read(settings) or {}) if found["sharing"] else {})  # which answer is in force (``_answer``)
        version = self._version()
        payloads = []
        with self._lock:
            tallies, basis, choices = self._tallies, self._basis, self._choices
            self._tallies, self._basis = {}, decided
            # Noted under an earlier answer -- before a yes given in another process (this one's own clears
            # what it noted), before the person was told, or under one never read: never sent. Which answer,
            # not whether it came later: Windows' clock moves in 16 ms steps, so a yes and the batch it lands
            # in can share a time.
            if not found["sharing"] or decided != basis:
                return None
            for key in sorted(tallies, key=lambda key: tuple(part or "" for part in key)):
                sending, later = tallies[key].split(MAX_EVENTS)
                if later:
                    self._tally(key).merge(later)  # past the batch's room: the next batch's
                events = sending.events()
                if not events:
                    continue
                said, presentation = self._clients.get(key[1:], (self._context.get("client"),
                                                                 self._context.get("presentation")))
                context = {**self._context, "version": key[0] or version, "app": key[1]}
                context.pop("client", None)
                context.pop("presentation", None)
                if said is not None:
                    context["client"] = said
                if presentation is not None:
                    context["presentation"] = presentation
                payloads.append({"schema": SCHEMA, "batch": str(uuid.uuid4()), "at": int(time.time()),
                                 "install": found["id"], "session": self._session, **context, "events": events})
        if not payloads:
            return None
        return payloads, decided, choices

    @_guarded(lambda: None)
    def send_kept(self) -> None:
        """Send the batches processes kept as they exited (``close``), each as it was made, while this one
        may send: only those made under the answer in force now, as their process would have. Those the
        receiver did not take are kept again for a later send. It waits on the network: only the
        background sender calls it."""
        settings = self.path or settings_path()
        if self._off or not status(path=self.path, probe=False)["sharing"]:
            return  # left for a process that may send: a no deletes them (``choose``)
        kept = _take_spool(settings, KEPT, "batch")
        answer = list(_answer(_read(settings) or {}))
        for index, entry in enumerate(kept):
            if entry.get("answer") != answer:
                continue
            outcome = _outcome(self._send(entry["batch"]))
            if outcome == "failed":  # offline, or the receiver is down: this one and the rest wait for later
                for rest in kept[index:]:
                    if rest.get("answer") == answer:
                        _keep(settings, KEPT, rest)
                return
            if outcome == "ok" and isinstance(entry["batch"].get("install"), str):
                self._owe_deletion_if_gone(settings, entry["batch"]["install"])

    def _owe_deletion_if_gone(self, path: Path, install_id: str) -> None:
        """A batch can land after the deletion an opt-out asked for (said here or in another process
        while it was on its way): when ``install_id`` is no longer this install's, it is owed a
        deletion again, and the next flush asks for it."""
        kept = _read(path)
        if kept is None or kept.get("id") == install_id:
            return

        def owe(section: dict[str, Any]) -> dict[str, Any]:
            if section.get("id") == install_id or install_id in _pending(section):
                return section
            return {**section, "forget": [*_pending(section), install_id]}

        _update(path, owe)

    @_guarded(lambda: None)
    def start(self) -> None:
        """Send every ``interval`` seconds (``FLUSH_SECONDS``), in the background, until ``close`` -- and, a
        moment after it starts (``KEPT_SECONDS``), what processes kept as they exited."""
        stop = self._timer = threading.Event()

        def loop() -> None:
            if not stop.wait(self._kept_after):
                self.send_kept()
            while not stop.wait(self._interval):
                self.flush()

        threading.Thread(target=loop, name="cad-telemetry", daemon=True).start()

    @_guarded(lambda: None)
    def close(self) -> None:
        """As the process exits: the batch it could not send, the one on its way, and what it noted since, are kept
        beside the settings, each whole and in that order (``KEPT``), for the next process that sends (``send_kept``) --
        never sent from here, so an exit waits on nothing but a local file. Only under the answer each was made
        under, and only while that is still in force."""
        if self._timer is not None:
            self._timer.set()
        if self._collect is not None:
            self._collect(self)
        if self._spooled is not None:
            self._spooled.close()  # its ``cli`` batch kept as this one's is, under its own context
        settings = self.path or settings_path()
        with self._lock:
            unsent, self._unsent = self._unsent, None
            sending = self._sending
        for owed in (unsent, sending):
            if owed is not None and not self._off and status(path=self.path, probe=False)["sharing"] \
                    and _answer(_read(settings) or {}) == owed[1]:
                for payload in owed[0]:
                    _keep(settings, KEPT, {"answer": list(owed[1]), "batch": payload})
        taken = self._batch(settings)
        if taken is not None:
            for payload in taken[0]:
                _keep(settings, KEPT, {"answer": list(taken[1]), "batch": payload})

    def _background(self, work: Callable[[], Any]) -> threading.Thread:
        def run() -> None:
            try:
                work()
            except Exception:  # noqa: BLE001 - a thread's traceback would land in the host's logs
                LOG.debug("telemetry background work failed", exc_info=True)

        thread = threading.Thread(target=run, name="cad-telemetry-once", daemon=True)
        thread.start()
        return thread
