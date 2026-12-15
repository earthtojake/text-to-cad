"""cad's own update, carried out by the release it updates to: the worker ``auto_update.trigger`` starts, detached, with
no window and outside any Windows app package (``places.outside_package``), from that release in uv's cache, never from
the environment it replaces: ``uv tool run --isolated --managed-python --from "cad==<release>" python -P
-m cad_server._internal.auto_update_helper <told>`` (``auto_update.from_cache``, ``auto_update.HELPER``), uv having
built that environment first (``auto_update.build``). So the newest release's code always does the update, and the
worker holds none of the environment's files. That entry is a contract every later release keeps: an older release
starts a newer one's worker by it, and hands it ``told``, of which a worker may use any key and must need none an
installed release does not send (a later release may send fewer). ``told`` is one JSON argument: ``record`` (the
attempt's file), ``log``, ``from`` (the release that runs), ``at``, ``tries``, ``wanted``, ``asked``, ``start`` (a server wanted at the
end though none runs), ``target`` (the release the update is for: the one uv built, this worker's own; an environment
that holds it or a newer one is left as it is), ``prefix`` (the environment updated), ``cad`` (its
own ``cad`` command), ``uv`` (the person's uv, ``base.find_uv``) and ``spare``
(on Windows, the processes the switch leaves running: ``auto_update.spared``). Keys only a worker adds, for itself,
where systemd runs the server (``SUPERVISED``): ``supervised`` (what systemd said: ``supervisor``), ``left`` (the
service whose control group it left, told to its copy: ``leave``) and ``stayed`` (the service whose group it could not
leave, and why). Every record it writes keeps the fields the release that started it reads, and adds ``worker``, its
own release, and those keys where it has them.

**Where systemd runs the server** (``supervisor``), asked before anything else, and once: Linux alone, where the
worker runs in a systemd service's control group (``service``, read from ``/proc/self/cgroup``; a detached start does
not leave it) and that service's main process is the server that answers or one it runs under (a wrapper shell), as
systemd itself says (``systemctl show``, with the service's restart policy and delay); where systemd cannot be asked
(no ``systemctl``, no bus), taken as so. Elsewhere -- a server started by hand, or by an app, inside some other
service, as on most computers and every rehearsal -- none of what follows: nothing new in ``told`` or the record, and
the order below as it always was. There the supervisor ends every process of the service's group the moment the
server the worker stops exits (``KillMode=control-group``, a service's default), the worker with it, before uv would
run, and starts the server again by its own policy. So the worker starts itself again in a scope of the person's own
service manager (``systemd-run --user --scope``, ``SCOPE``: ``leave``), with ``told`` and ``left``, and ends once that
copy runs in another group; the copy, which never leaves again, is the worker. Started from an older release too: this
is the release it updates to. Where it cannot leave (no ``systemd-run``, no manager of the person's it can reach, as
from a system service, an error), it says so (``stayed``) and carries on. Either way, off Windows, cad is upgraded
before the server is stopped (b, after d), so the supervisor's next start is of the release installed: the server
inside its service, supervised, after one restart. A worker that left awaits that start where the policy makes one
(``restarted``) and joins it, never racing it with a server of its own; one that stayed is ended at the stop, and the
server the supervisor starts settles its attempt (``auto_update.settle``).

uv, which made cad, updates it where it is, to the newest release it takes for ``cad``, with the person's own
settings: ``uv tool upgrade cad``, its receipt untouched (``installing``). No release is
named and none bounded: a release yanked on PyPI is one uv does not take. On Windows a file a process has open or loaded cannot be deleted: uv's upgrade
deletes the old files in the order of the package's ``RECORD`` and stops at the first it cannot delete, with nothing
put back, and one stopped past the ``RECORD`` leaves a ``cad-*.dist-info`` without it that every later uv run fails on
(pip puts back what it removed). Either downloads and prepares the release before it changes the environment, so a
download that fails leaves cad as it was. What follows is what makes the upgrade safe where processes run cad, and
repairs it where it fails anyway. In order (``update``):

1. **Current**: where the environment holds ``target`` or newer already (``auto_update.installed``: another update
   got there first), nothing is upgraded: outcome ``current``, and a server of an older release, or of another
   environment, is replaced by this one's (``replace``). The bridge's hand-over is this step, by the environment's
   own interpreter (``cli.setup.move``).
2. **Switch** (``switch``; the record's ``phase`` is ``switching`` from its claim: while it lasts a server of the
   release being left starts none, ``auto_update.leaving``):

   a. Refused, nothing touched: on Windows inside an app package (``places.packaged``), cause ``packaged``; run from
      the environment it would replace, cause ``helper_start``. And held, nothing touched: where uv's record of the
      install asks for a range that leaves ``target`` out (``auto_update.holds_back``), which the upgrade keeps to,
      outcome ``current``, cause ``held``.
   b. The server that answers stopped at once, as ``cad server stop`` stops it (``stop``), and every document's reader
      asked to go and waited for (``stop_readers``): a reader runs cad's own code from the environment, as the server
      does, and the next read starts one of the release that runs. Where systemd runs the server, off Windows, this is
      done once d has installed a release other than ``from``, and not where it did not: the supervisor starts the
      server again, and one stopped for nothing would come back as the release before; the supervisor's start then
      awaited where the worker left its group (``restarted``).
   c. On Windows, the installer's bin ``cad.exe`` (``tool_command``) moved aside, so a
      new ``cad`` fails at once rather than open the files being replaced, and the environment's own
      ``Scripts\\cad.exe`` beside it: a process spared that runs it (the starter, where something started the server
      by the environment's own command, as the MCP transport does, ``cad._mcp.stdio.transport.installed``) holds it as its
      program, which Windows lets be renamed and never deleted, and uv deletes it; then every other process running
      from the environment stopped, but those spared, and looked for again until none is left (``stop_environment``).
      In that order: a ``cad`` launched between a sweep and the rename would hold the files being replaced.
   d. The installer's upgrade to the newest release (``installing``): the release it leaves is the one installed
      (``auto_update.installed``); ``from`` itself is ``current``. uv's own failure to write the bin ``cad.exe`` (a file
      in use) leaves the environment upgraded and whole, a newer release in it than ``from``: that is checked as an
      upgrade, whatever uv's exit status. Where the upgrade leaves ``from`` though uv built a newer release, and
      uv's receipt holds cad below a major by a range an earlier release of cad wrote (``auto_update.capped``), cad
      is installed over the record in place (``uncapping``: ``uv tool install --upgrade cad``, made safe as the
      upgrade is), which replaces the range: cad holds no major back. On Windows, where the installer met a file in use though the sweep left no
      process, and ``from`` is still installed whole, c and d are done once more: a ``cad`` Windows was still
      starting at the rename shows among the processes only after the sweep's last look.
   e. The moment the installer returns, its bin ``cad`` again where it left none (``command_back``: an upgrade uv
      fails after it took the tool's commands out leaves none): on Windows the environment's own ``cad.exe`` copied there, else the one moved aside
      put back, and the one moved aside removed where it can be (else the server's next tidying does,
      ``auto_update.tidy``); elsewhere a link to the environment's own, as uv makes it.
   f. A server of another release that came up meanwhile stopped (``clear``), and the release checked (``runs``):
      ``cad server start`` where a server ran or ``start`` asks for one, ending 0 with a server whose greeting names
      it; else ``cad --version`` saying it.
   g. Where d or f failed, what runs (``recover``): where d failed and left the environment whole (the release it
      holds whole, and no ``*.dist-info`` without its ``RECORD``, which every later uv run fails on), that release
      checked as it is; where the release installed and f failed, the switch backwards: the release before installed
      by the same upgrade (d, made safe by c and e: ``uv tool upgrade "cad==<before>"`` moves back, its receipt
      untouched), and checked (where systemd runs the server, a server of the failed release stopped after that
      install, not before, and the release before started by the worker in its own scope: while the attempt is
      ``switching`` a start of the release being left stands aside, the supervisor's too). Nothing is installed again
      in place: the worker runs from uv's cache, outside the environment, so it can make that anew whole (h).
   h. Where that left no cad that runs, the repair, in one step (``reinstall``): the installer installs cad again
      whole, as the install command does (``uv tool install --force cad``), which
      removes the environment, an unreadable one too, so nothing of it may run: the record's phase ``repairing``
      first, on which the processes the switch spared leave it (the ``cad update`` that waits says cad is being
      installed again, and ends), waited for (``WAIT_SECONDS`` at most), then every process of it stopped (c), the
      install, e, and the release that runs checked (f).

3. **Outcome**, kept in the record: ``installed``, ``current`` or ``failed``, with ``detail``, ``cause`` where it did
   not install what it was for (one of ``CAUSES``: the installer's first error where the upgrade failed, ``why`` and
   ``cause_of``, never a later rollback's; ``cad_running`` where a process of cad's the sweep could not stop held a
   file; ``start_failed`` where the release did not start and the one before runs again; ``broken`` where neither
   runs; ``held``, of a ``current`` one, where the upgrade left ``from`` though uv built a newer release: what uv's
   record of the install keeps to, a range or its Python, leaves that release out),
   ``restored`` (whether the release before runs again), ``started`` (``"start": false`` where no server was
   wanted) and ``worker``.
No step is tried twice in a run: the schedule tries a failed release again (``auto_update.next_try``). As it runs the
worker writes the time into the record every ``BEAT_SECONDS`` (``Beat``), by which the server tells it is underway,
and holds the attempt's lock for its life (``auto_update.ALIVE``), by which the server tells it runs where a
computer's sleep held the beat back; never over another attempt's record, and, as every write of the record that
another process may make at the same moment, under the state folder's lock (``held``: done without it where it cannot
be taken); where it raises, the attempt stays underway, marked ``helper_crash`` (``main``). Each command it runs, its
exit status, how long it took and the end of what it printed go to the log (``Log``), which stays on the computer;
neither the log nor the cause can stop the update. It counts nothing and runs no install command: the server that runs
after it does both (``auto_update.report``, ``plugin_catch_up``).
"""

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import traceback
from pathlib import Path

from cad._engine import client
from cad._state import places
from cad._update import auto as auto_update, tool_install
from cad._state import file_lock

WINDOWS = os.name == "nt"
NO_WINDOW = 0x08000000 if WINDOWS else 0  # CREATE_NO_WINDOW: no console flashes for uv or cad
# How often the worker marks its attempt as still underway (``Beat``): well inside ``auto_update.LOST_SECONDS``.
BEAT_SECONDS = 60
# How long a server stopped at the switch is waited for until it is gone, as ``cad server stop`` waits (``client.sweep``'s
# own bound). It is stopped at once: what is in flight is cut short, and its command says cad updated itself while it
# ran.
STOP_SECONDS = 60.0
# How long ``cad server start`` and ``cad --version`` may take, and a question to the server.
RUN_SECONDS, ASK_SECONDS = 120.0, 30.0
# How long the processes the switch stops on Windows are waited for until they are gone, each round, and how many
# times they are looked for, until none is left.
END_SECONDS, ROUNDS = 15.0, 5
# How long the processes the switch spared are waited for to leave the environment before it is installed again
# (``reinstall``), and how often they are looked for.
WAIT_SECONDS, LOOK_SECONDS = 60.0, 0.2
# The name the installer's bin ``cad.exe`` is given as it is moved aside (``aside``), in its folder: a new ``cad`` fails
# at once meanwhile, rather than open the files being replaced; and the files of that name the server's tidying removes
# (``auto_update.tidy``), one a process still ran then.
ASIDE = ".cad-{pid}.exe.old"


def release(text):
    """``X.Y.Z`` as three numbers, or None."""
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(int(part) for part in match.groups()) if match else None


def named(held):
    return ".".join(map(str, held))


def run(command, timeout):
    """``(exit status, all it printed, stdout and stderr together)``; status None where it could not run or did not end
    in time, and then the error's type and words (``TimeoutExpired: ...``, ``FileNotFoundError: ...``), which
    ``classify`` reads."""
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as error:
        return None, f"{type(error).__name__}: {error}"
    return done.returncode, done.stdout or ""


def last_line(text):
    """The last line of ``text`` that holds anything, stripped; "" for none."""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return lines[-1] if lines else ""


def why(text):
    """Why an installer's run failed, in its own words: its first ``error:`` line with the ``Caused by:`` lines under
    it, after each warning before it that names a file it could not remove or replace (``FILE_WORDS``); else its last
    line. uv's rollback of a failed install prints an error of its own last, which says nothing of the first."""
    return first_error(text) or last_line(text)


# A warning that names a file the installer could not act on (``first_error``).
FILE_WORDS = re.compile(r"os error \d+|WinError \d+|failed to (remove|replace|rename|write|copy|open)", re.IGNORECASE)


def first_error(text):
    """The installer's first error as ``why`` says it, at most 1000 characters; "" where it printed no ``error:``
    line."""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    first = next((n for n, line in enumerate(lines) if line.lower().startswith("error:")), None)
    if first is None:
        return ""
    said = [line for line in lines[:first] if line.lower().startswith("warn") and FILE_WORDS.search(line)]
    said.append(lines[first])
    for line in lines[first + 1:]:
        if not line.lower().startswith("caused by:"):
            break
        said.append(line)
    return " ".join(said)[:1000]


def unmarked(phase=None, **more):
    """A record's phase kept nowhere (``Beat.mark``'s stand-in where no record is kept)."""


def update(told, run=run, mark=unmarked):
    """The update ``told`` asks for (see the module); its outcome as the record keeps it. ``mark``: the record's phase
    kept (``Beat.mark``)."""
    log = Log(told.get("log"))
    log.begin(told)
    run = log.running(run)
    before, target = release(told["from"]), release(told.get("target"))
    held = release(auto_update.installed(told["prefix"]))
    supervised = told.get("supervised")
    if supervised:
        restart, delay = supervised.get("restart"), supervised.get("delay")
        log.write(f"systemd runs the server, as {supervised.get('unit')}: "
                  + (f"its service manager could not be asked ({supervised.get('why')}), and " if restart is None else
                     f"Restart={restart}, which "
                     + (f"starts a stopped server again (after {'?' if delay is None else format(delay, 'g')} s); "
                        if restart in RESTARTS else "does not start a stopped server again; "))
                  + "cad is upgraded before the server is stopped")
    if told.get("left"):
        log.write(f"the worker left the control group of {told['left']}, which ends with the server it stops, for a "
                  f"scope of its own: {group() or 'unknown'}")
    if told.get("stayed"):
        log.write(f"the worker could not leave the control group of {told['stayed']}: it ends with the server it "
                  "stops, and the server of the release installed settles the attempt as it starts")
    if held is not None and before is not None and (held >= target if target is not None else held > before):
        found = {"release": named(held), "outcome": "current", "detail": f"cad {named(held)} is installed",
                 **replace(told, run, named(held), log, mark)}
    else:
        found = switch(told, run, log, mark=mark)
    found = {**found, "from": told["from"], "at": told["at"], "tries": told.get("tries", 1), "ended": time.time(),
             "worker": auto_update._version(),  # noqa: SLF001
             **{name: told[name] for name in ("wanted", "asked", *SUPERVISED) if name in told}}
    log.end(found)
    return found


def by(told):
    """Who installs cad, as the log and the detail name it: ``uv``."""
    return "uv"


def answering():
    """The server that answers now: ``(its release, the environment it runs from)``, either None where it does not
    say; or None where none answers."""
    try:
        connection = client._connect()  # noqa: SLF001 - any release
    except ConnectionError:
        return None
    if connection is None:
        return None
    try:
        status = client._within(ASK_SECONDS, lambda: client._exchange(  # noqa: SLF001
            connection, {"op": "status", "internal": True}))
    except (ConnectionError, OSError, ValueError):
        status = None
    return connection.release, status.get("prefix") if isinstance(status, dict) else None


def stop(server, log):
    """The server that answers stopped at once (``{"op": "stop"}``, as ``cad server stop`` stops it: ``client.sweep``,
    which notes the port it serves pages on first, for the next server), and waited for until it is gone,
    ``STOP_SECONDS`` at most; that written to the log. One still there is replaced by the next start."""
    began = time.monotonic()
    try:
        client.sweep(stop=True, seconds=STOP_SECONDS)
        gone = True
    except ConnectionError as error:
        gone = False
        log.write(f"the server could not be stopped: {error}")
    log.write(f"the cad server {server[0] or ''} stopped: "
              + (f"gone after {time.monotonic() - began:.1f} s" if gone else
                 "still there, and the next start replaces it"))


def stop_readers(log):
    """Every document's reader asked to retire (``readers.retire_all``, as ``cad stop`` asks), and waited for until
    none is alive, ``STOP_SECONDS`` at most; that written to the log. Never raises."""
    try:
        from cad._engine import readers, record

        asked = readers.retire_all()
        deadline = time.monotonic() + STOP_SECONDS
        while asked and record.alive(kind=record.READERS) and time.monotonic() < deadline:
            time.sleep(0.1)
        left = len(record.alive(kind=record.READERS)) if asked else 0
    except Exception as error:  # noqa: BLE001 - the switch goes on: a reader left holds no file it replaces but its own
        log.write(f"the documents' readers could not be stopped: {type(error).__name__}: {error}")
        return
    if asked:
        log.write(f"{len(asked)} document reader{'' if len(asked) == 1 else 's'} stopped"
                  + (f", {left} still there" if left else ""))


def runs(told, run, wanted, server):
    """Whether release ``wanted`` runs now, by the environment's ``cad`` command: ``cad server start``, ending 0 with a
    server whose greeting names it (``server``); else ``cad --version`` saying it. ``(whether it does, what was
    said)``."""
    if not server:
        code, said = run([told["cad"], "--version"], RUN_SECONDS)
        return code == 0 and last_line(said) == f"cad {wanted}", said
    code, said = run([told["cad"], "server", "start"], RUN_SECONDS)
    found = answering() if code == 0 else None
    return found is not None and found[0] == wanted, said


def started(wanted, ok, said):
    """The record's word for the server: ``started``, the start's last line (``not started: ...`` where it failed), or
    ``"start": false`` where none was ``wanted``."""
    if not wanted:
        return {"start": False}
    return {"started": last_line(said) if ok else f"not started: {last_line(said) or 'no server answered'}"}


def same(one, other):
    """Whether the paths ``one`` and ``other`` name the same folder."""
    return os.path.normcase(os.path.realpath(one)) == os.path.normcase(os.path.realpath(other))


def switch(told, run, log, system=None, mark=unmarked):
    """Step 2 (see the module): the environment upgraded in place to ``target`` (with none named, the newest the
    requirement allows), checked, and repaired where that fails. ``system``: Windows' process calls (``Windows``; a
    test's stand-in); ``mark``: the record's phase kept (``Beat.mark``)."""
    target = told.get("target")
    named_ = {"release": target or "latest"}
    if places.packaged():
        return {**named_, "outcome": "failed", "cause": "packaged", "start": False,
                "detail": "refused: this worker runs inside a Windows app package, and nothing was changed"}
    prefix = Path(told["prefix"])
    if same(sys.prefix, prefix):
        return {**named_, "outcome": "failed", "cause": "helper_start", "start": False,
                "detail": "refused: this worker runs from the environment it would replace, and nothing was changed"}
    holding = auto_update.holds_back(prefix, target)
    if holding is not None:
        # The upgrade keeps to uv's record of the install, which leaves the release out: it would take nothing, and
        # the viewer would be stopped and started again for it.
        log.write(f"uv's record of the install asks for {holding}, which leaves cad {target} out: nothing is "
                  "stopped or upgraded")
        return {"release": told["from"], "outcome": "current", "cause": "held", "start": False,
                "detail": f"cad {told['from']} is the newest release this install takes: uv's record of it asks for "
                          f"{holding}, which leaves cad {target} out, and nothing was changed"}
    command = tool_command(told, run)
    with quiet(told, log, mark) as ready:
        if not ready:  # another attempt took this one's place in the record while it waited: it is that one's now
            return {**named_, "outcome": "failed", "cause": "lost", "start": False,
                    "detail": "another attempt took this one's place while it waited, and nothing was changed"}
        return _switch(told, run, log, system, mark, command)


def _switch(told, run, log, system, mark, command):
    """``switch`` once nothing is in use (``quiet``), its lock held: the viewer stopped, the upgrade, its check, and
    the way back or the repair where they fail."""
    target, prefix = told.get("target"), Path(told["prefix"])
    named_ = {"release": target or "latest"}
    server = answering()
    # Where a service manager runs the server (``supervisor``), off Windows, the server is stopped once cad is
    # upgraded: the supervisor starts the release installed, and ends a worker that could not leave its group with it.
    first = not WINDOWS and bool(told.get("supervised"))
    if not first:
        if server is not None:
            stop(server, log)
        stop_readers(log)
    wanted = server is not None or told.get("start") is True
    code, said, left = upgrade(told, run, installing(told), command, log, system)
    if WINDOWS and code != 0 and not left and classify(code, said) in ("in_use", "denied") \
            and auto_update.installed(prefix) == told["from"] and not unrecorded(prefix):
        # A ``cad`` Windows was still starting as the bin command was moved aside is among the processes only after
        # the sweep's last look, and held a file. The environment is whole: swept and upgraded once more.
        log.write(f"{by(told)} met a file in use with no process of cad's environment left by the sweep, and cad "
                  f"{told['from']} is whole: its processes are looked for and the upgrade is run once more")
        code, said, left = upgrade(told, run, installing(told), command, log, system)
    got = auto_update.installed(prefix)
    if code == 0 and got == told["from"] and auto_update.newer(target, got) and auto_update.capped(prefix):
        # uv built a newer release than its record of the install lets in, by a range that only caps the major: one
        # an earlier release of cad wrote, when cad held majors back. Installing cad over the record, in place as an
        # upgrade is, replaces the range with ``cad`` alone and takes the newest.
        log.write(f"uv's record of the install holds cad below cad {target} by a range an earlier release wrote: cad "
                  "is installed over it in place, which replaces the range")
        code, said, left = upgrade(told, run, uncapping(told), command, log, system)
        got = auto_update.installed(prefix)
    if code != 0 and auto_update.newer(got, told["from"]) and not unrecorded(prefix):
        # The environment is upgraded and whole: what failed after it is the bin command, which is back (``upgrade``).
        log.write(f"{by(told)} exited {code} with cad {got} installed whole: checked as an upgrade")
        code = 0
    got = (got if code == 0 else None) or target
    named_ = {"release": got or "latest"}
    if first and code == 0 and got is not None and got != told["from"]:  # upgraded: now the server
        if server is not None:
            stop(server, log)
        stop_readers(log)
        if server is not None:
            restarted(told, got, log)
    if code == 0 and got is not None:
        clear(got, log)
        ok, said = runs(told, run, got, wanted)
        if ok and got == told["from"]:
            if auto_update.newer(target, got):  # what the upgrade keeps to left it out: held back from it
                return {**named_, "outcome": "current", "cause": "held", **started(wanted, True, said),
                        "detail": f"cad {got} is the newest release this install takes, though uv built cad {target}: "
                                  f"a range in {by(told)}'s record of the install, or its Python, holds it back"}
            return {**named_, "outcome": "current", "detail": f"cad {got} is the newest release it may take",
                    **started(wanted, True, said)}
        if ok:
            return {**named_, "outcome": "installed", "detail": f"cad {got} runs, upgraded in place by {by(told)}",
                    **started(wanted, True, said)}
        cause = "start_failed"
        detail = f"cad {got} did not {'start' if wanted else 'run'}: {last_line(said) or 'no word'}"
    else:
        cause, detail = cause_of(code, said, log), why(said) or f"{by(told)} said nothing"
        if cause in ("in_use", "denied") and left:  # a process of cad's the sweep could not stop held the file
            cause = "cad_running"
    back, again = recover(told, run, got, wanted, log, upgraded=code == 0, command=command, system=system,
                          first=first)
    if back is not None and back == got and got != told["from"]:
        return {**named_, "outcome": "installed", "detail": f"cad {got} runs after: {detail}",
                **started(wanted, True, again)}
    if back is None:
        detail = f"{detail}; and no cad ran after it: {last_line(again) or 'no word'}"
        back, again = reinstall(told, run, log, command=command, wanted=wanted, mark=mark, system=system)
        how = f"installed again by `{' '.join(map(str, reinstalling(told)))}`"
        if back is not None and back != told["from"]:
            return {"release": back, "outcome": "installed", "detail": f"cad {back} runs, {how} after: {detail}",
                    **started(wanted, True, again)}
        if back is None:
            cause, detail = "broken", f"{detail}; and {how} left no cad that runs: {last_line(again) or 'no word'}"
        else:
            detail = f"{detail}; cad {back} runs again, {how}"
    return {**named_, "outcome": "failed", "cause": cause, "restored": back is not None, "detail": detail,
            **started(wanted, back is not None, again)}


def upgrade(told, run, argv, command, log, system=None, spare=None):
    """One run of the installer's ``argv`` (``installing``), made safe on Windows: its bin ``cad.exe`` (``command``)
    moved aside first, so a new ``cad`` fails at once, and the environment's own ``Scripts\\cad.exe``, which a spared
    process may run and uv deletes (``own_back`` after); then every process running from the environment stopped
    but ``spare`` (the switch's, ``told["spare"]``, by default), looked for again until none is left
    (``stop_environment``), and the moment the installer returns the environment's own and a bin ``cad`` there again
    (``own_back``, ``command_back``, on every system), before anything is checked. The installer's exit status and
    words, and the processes of the environment the sweep left running."""
    prefix, moved, own, left = Path(told["prefix"]), None, None, []
    if WINDOWS:
        moved = aside(command, log) if command is not None else None
        own = aside(own_command(prefix, windows=True), log)
        left = stop_environment(prefix, command, (told.get("spare") or ()) if spare is None else spare, log, system)
    try:
        return (*run(argv, auto_update.UPGRADE_SECONDS), left)
    finally:
        if own is not None:
            own_back(own_command(prefix, windows=True), own, log)
        if command is not None:
            command_back(command, moved, prefix, log, windows=WINDOWS)


def recover(told, run, target, wanted, log, *, upgraded, command=None, system=None, first=False):
    """Step g (see the module), where the upgrade to ``target`` failed (``upgraded`` false) or its check did: the
    release that runs after it, or None for the repair (``reinstall``), and what its check said. Where the upgrade
    failed and left the environment whole (``installed``, and nothing ``unrecorded``), the release it holds checked as
    it is. Where ``target`` installed and did not run, the release before installed by the same upgrade, made safe as
    the switch's is (``upgrade``: ``uv tool upgrade "cad==<before>"``), then
    checked; each after a server of another release is stopped (``clear``), and checked by ``runs``; with ``first``
    (where a service manager runs the server, as the switch does then), that server stopped once the release before
    is installed, so the supervisor's start of it is no start of the release being left."""
    prefix, before = Path(told["prefix"]), told["from"]
    if not upgraded:
        held = auto_update.installed(prefix)
        if held is None or unrecorded(prefix):
            return None, ""
        clear(held, log)
        ok, said = runs(told, run, held, wanted)
        return (held if ok else None), said
    if release(before) is None or target == before:
        return None, ""
    if not first:
        clear(before, log)
    code, said, _left = upgrade(told, run, installing(told, f"cad=={before}"), command, log, system)
    if code != 0 or auto_update.installed(prefix) != before:
        return None, said
    if first:
        clear(before, log)
    ok, said = runs(told, run, before, wanted)
    return (before if ok else None), said


def reinstall(told, run, log, *, command, wanted, mark, system=None, seconds=WAIT_SECONDS, sleep=time.sleep):
    """Step h (see the module), the repair: the record's phase ``repairing`` (``mark``), the processes the switch spared
    waited for until none runs from the environment (``running``; ``seconds`` at most: the sweep stops what is left),
    and the installer's ``reinstalling`` run as an upgrade is (``upgrade``), sparing none; then the release that runs
    checked (``runs``). That release, or None, and what was said."""
    mark(auto_update.REPAIRING)
    prefix, spare = Path(told["prefix"]), told.get("spare") or []
    deadline = time.monotonic() + seconds
    while running(spare, prefix, command, system):
        if time.monotonic() >= deadline:
            log.write(f"a process the switch spared still ran from cad's environment after {seconds:g} s")
            break
        sleep(LOOK_SECONDS)
    clear(None, log)
    code, said, _left = upgrade(told, run, reinstalling(told), command, log, system, spare=[])
    held = auto_update.installed(prefix) if code == 0 else None
    if held is None:
        return None, said
    ok, said = runs(told, run, held, wanted)
    return (held if ok else None), said


def unrecorded(prefix):
    """Each ``*.dist-info`` of the environment at ``prefix`` that has no ``RECORD``: what an upgrade stopped midway
    leaves, which every later uv run fails on, and only the repair mends (``reinstall``)."""
    return [path for folder in auto_update.site_packages(prefix) for path in sorted(folder.glob("*.dist-info"))
            if path.is_dir() and not (path / "RECORD").is_file()]


def clear(release_, log):
    """Before a release is checked again: a server of another release than ``release_`` that answers now -- one come up
    after its start was given up on -- stopped at once. Left there, every command of ``release_`` would be refused as
    one of another release, and a start of it would join it and replace nothing. Never raises."""
    try:
        found = answering()
        if found is None or found[0] == release_:
            return
        client.sweep(stop=True, seconds=RUN_SECONDS)
        log.write(f"the cad server {found[0] or ''}, of another release, was stopped")
    except Exception as error:  # noqa: BLE001 - the check goes on: the start says what is there
        log.write(f"a server of another release could not be stopped: {type(error).__name__}: {error}")


def replace(told, run, held, log, mark=unmarked):
    """Where the environment holds release ``held`` already: a server of an older release, or one of ``held`` from
    another environment (a copy the bridge hands over from), stopped and replaced by this environment's (the record's
    phase ``switching`` kept first, ``mark``, so a command that finds no server meanwhile waits for the next, and
    ``current`` with it where the worker ``stayed`` in its supervisor's group, which ends it with the server: the
    server of ``held`` the supervisor starts keeps the outcome ``current``, ``auto_update.settle``); else, where none
    answers and ``start`` asks for one, one started. The record's word for the server."""
    server = answering()
    elsewhere = server is not None and isinstance(server[1], str) and not same(server[1], told["prefix"])
    if server is not None and not (server[0] is None or client.newer(held, server[0]) or server[0] == held and elsewhere):
        return {}
    if server is None and told.get("start") is not True:
        return {"start": False}
    if server is not None:
        pages(told, log, mark)
    mark(auto_update.SWITCHING, switched=time.time(), **({"current": True} if told.get("stayed") else {}))
    if server is not None:
        stop(server, log)
    stop_readers(log)
    if server is not None:
        restarted(told, held, log)
    ok, said = runs(told, run, held, True)
    return started(True, ok, said)


# --- the moment nothing is in use ----------------------------------------------------------------------------------

# How often the worker asks the viewer how many of its pages are in view, while one is (``pages``).
PAGES_SECONDS = 2.0


def visible():
    """How many pages the viewer that answers says are in view now (its ``status``'s ``visible``: the browser pages'
    event sockets open on it, which a page holds while it is shown alone). 0 where none answers, or one of a release
    that does not say: its pages are not waited for."""
    try:
        connection = client._connect()  # noqa: SLF001 - any release
    except ConnectionError:
        return 0
    if connection is None:
        return 0
    try:
        status = client._within(ASK_SECONDS, lambda: client._exchange(  # noqa: SLF001
            connection, {"op": "status", "internal": True}))
    except (ConnectionError, OSError, ValueError):
        return 0
    count = status.get("visible") if isinstance(status, dict) else None
    return count if type(count) is int and count > 0 else 0


def asked_now(told):
    """Whether a person asked for this attempt: it began so (``asked``), or a person's ask joined it since, which its
    record says (``auto_update._claim``)."""
    if told.get("asked") is True:
        return True
    found = _read(told)
    return found is not None and found.get("asked") is True


def pages(told, log, mark, *, look=visible, sleep=time.sleep, every=PAGES_SECONDS):
    """Waited for, but where a person asked (``asked_now``): no page of the viewer in view (``visible``), however long
    that is. Its record says what it waits for (``quiet``: ``pages``), and the log says it once."""
    said = False
    while not asked_now(told) and look() > 0:
        if not said:
            said = True
            mark(auto_update.WAITING, quiet="pages")
            log.write("a page of the viewer is in view: the switch waits until none is (hidden, closed or gone)")
        sleep(every)


@contextlib.contextmanager
def quiet(told, log, mark, *, look=visible, sleep=time.sleep, every=PAGES_SECONDS):
    """The switch's moment, once nothing is in use: no page of the viewer in view (``pages``; not waited for where a
    person asked), then no ``cad`` command running, by the lock every command holds shared while it runs, taken
    exclusively (``in_use.held_off``), however long either takes; a page in view by the time the lock is held lets it
    go, and both are waited for again. Yields whether the record is still this attempt's (``ours``), the lock held
    and the record's phase ``switching`` (``mark``), until the switch ends: a command that starts meanwhile waits for
    it. Where the lock cannot be taken at all (its file refused), the switch goes on without it, and the log says so.
    The build workers of scripts are not waited for: they run from their scripts' own environments."""
    from cad._update import in_use

    while True:
        pages(told, log, mark, look=look, sleep=sleep, every=every)

        def waiting():
            mark(auto_update.WAITING, quiet="commands")
            log.write("cad commands are running: the switch waits for them to end")

        held = in_use.held_off(waiting=waiting)
        try:
            held.__enter__()
        except OSError as error:
            log.write(f"the lock cad's commands hold could not be taken ({type(error).__name__}: {error}): the switch "
                      "goes on without it")
            held = None
        if held is not None and not asked_now(told) and look() > 0:
            held.__exit__(None, None, None)
            continue
        break
    try:
        ready = ours(told)
        if ready:
            mark(auto_update.SWITCHING, switched=time.time())
        yield ready
    finally:
        if held is not None:
            held.__exit__(None, None, None)


# --- the installer's commands ------------------------------------------------------------------------------------


def installing(told, requirement=auto_update.UPGRADE):
    """uv's command that installs ``requirement`` in cad's environment where it is -- ``cad``, the newest release it
    takes, by default; the release before by name, on the way back (``recover``) --: ``uv tool upgrade <requirement>``,
    which keeps its receipt."""
    return [told["uv"], "tool", "upgrade", requirement]


def uncapping(told):
    """uv's command that installs cad over uv's record of it, in place: ``uv tool install --upgrade cad`` with the
    flags of cad's own installs (``tool_install.command``). Unlike ``uv tool upgrade``, which keeps to the record, it
    writes the requirement it is given, ``cad`` alone, and upgrades the environment where it is (measured, uv 0.11:
    the environment's folder stays). What clears a range that only caps the major (``auto_update.capped``)."""
    command = tool_install.command(told["uv"])
    return [*command[:3], "--upgrade", *command[3:]]


def reinstalling(told):
    """uv's command that installs cad again whole, the repair (``reinstall``): ``uv tool install --force cad``, the
    newest release (``tool_install.command``, as cad's installers write it, never one release, which would pin it)."""
    command = tool_install.command(told["uv"])
    return [*command[:3], "--force", *command[3:]]


def tool_command(told, run):
    """uv's bin ``cad`` (``cad.exe`` on Windows), as uv names its folder (``uv tool dir --bin``), or None where it
    cannot say."""
    code, said = run([told["uv"], "tool", "dir", "--bin"], ASK_SECONDS)
    folder = last_line(said) if code == 0 else ""
    return Path(folder) / ("cad.exe" if WINDOWS else "cad") if folder else None


# --- on Windows: the bin command moved aside and back, and the environment's processes stopped ---------------------


def own_command(prefix, windows=WINDOWS):
    """The environment's own ``cad`` command at ``prefix`` (``Scripts/cad.exe``, ``bin/cad``)."""
    return Path(prefix) / ("Scripts/cad.exe" if windows else "bin/cad")


def aside(command, log):
    """``command`` (the installer's bin ``cad.exe``, or the environment's own ``Scripts\\cad.exe``) renamed beside
    itself (``ASIDE``): Windows lets a running program be renamed, never deleted. Where it was moved, or None (none
    there, or the rename refused: the installer then meets it, and goes on)."""
    moved = command.with_name(ASIDE.format(pid=os.getpid()))
    try:
        os.replace(command, moved)
    except FileNotFoundError:
        return None
    except OSError as error:
        log.write(f"{command} could not be moved aside: {type(error).__name__}: {error}")
        return None
    log.write(f"{command} moved aside to {moved}")
    return moved


def command_back(command, moved, prefix, log, windows=WINDOWS):
    """The installer's bin ``cad`` at ``command`` again where the installer left none -- on Windows the environment's
    own (``Scripts/cad.exe``) copied there, which is the same program as uv's, elsewhere a link to its
    ``bin/cad`` as uv makes one; else the one moved aside (``moved``) put back --; then the one moved aside
    removed where it can be (a process may run it still: the server's next tidying removes it). What is left of it
    there, or None."""
    if not os.path.lexists(command):
        try:
            own = own_command(prefix, windows)
            if windows:
                shutil.copy2(own, command)
                log.write(f"{command} copied from the environment's own")
            else:
                if not own.is_file():
                    raise FileNotFoundError(own)
                os.symlink(own, command)
                log.write(f"{command} linked to the environment's own")
        except OSError:
            if moved is not None:
                with contextlib.suppress(OSError):
                    os.replace(moved, command)
                    log.write(f"{command} put back as it was")
                    return None
    if moved is not None:
        try:
            os.unlink(moved)
        except OSError:
            return moved if os.path.lexists(moved) else None
    return None


def own_back(own, moved, log):
    """The environment's own ``Scripts\\cad.exe`` (``own``) after the installer ran, where it was moved aside
    (``moved``): the one moved aside put back where the installer wrote none (it failed before, or wrote nothing:
    the environment keeps the program it had), else removed where it can be (a spared process may run it still: the
    server's next tidying removes it, ``auto_update.tidy``). What is left of it there, or None."""
    if moved is None:
        return None
    if not os.path.lexists(own):
        try:
            os.replace(moved, own)
            log.write(f"{own} put back as it was")
            return None
        except OSError as error:
            log.write(f"{own} could not be put back: {type(error).__name__}: {error}")
            return moved
    try:
        os.unlink(moved)
    except OSError:
        return moved if os.path.lexists(moved) else None
    return None


def lineage(pid, table):
    """``pid`` and each process that started it, as far as ``table`` (``Windows.processes``) knows them: the processes
    ending which ends ``pid`` (a ``cad.exe``, the environment's ``python.exe``, each ends the Python under it)."""
    found = set()
    while pid and pid in table and pid not in found:
        found.add(pid)
        pid = table[pid][0]
    if pid:
        found.add(pid)
    return found


def running_from(image, prefix, command):
    """Whether a process whose program is ``image`` runs from the environment at ``prefix``: its program inside it, or
    the installer's bin ``cad.exe`` (``command``), or one moved aside beside it (``ASIDE``)."""
    if not image:
        return False
    path = os.path.normcase(os.path.abspath(image))
    inside = os.path.normcase(os.path.abspath(prefix)).rstrip("\\/") + os.sep
    if path.startswith(inside):
        return True
    if command is None:
        return False
    if path == os.path.normcase(os.path.abspath(command)):
        return True
    folder, name = os.path.split(path)
    return folder == os.path.normcase(os.path.abspath(Path(command).parent)) \
        and re.fullmatch(r"\.cad-\d+\.exe\.old", name) is not None


def stop_environment(prefix, command, spare, log, system=None, seconds=END_SECONDS, rounds=ROUNDS):
    """On Windows, every process running from the environment at ``prefix`` (``running_from``) stopped -- but each
    process in ``spare``, with those that started them (``lineage``) -- and waited for until it is gone, with the
    processes each started directly (the Python a launcher started, which ends with it: killing a ``cad.exe`` takes its
    Python down in milliseconds), ``seconds`` at most; then looked for again, until none is left, ``rounds`` looks at
    most. As Scoop finds what to stop before it updates an app. This worker runs from uv's cache, never from there, so
    it spares nothing of its own. Each written to the log. The processes still running from it after the last look
    (none where none could be seen), by which a file in use is ``cad_running``. Never raises. ``system``: Windows'
    process calls (``Windows``; a test's stand-in)."""
    try:
        system = system or Windows()
        for round_ in range(rounds + 1):
            table = system.processes()
            kept = set()
            for pid in spare:
                kept |= lineage(pid, table)
            ending = sorted(pid for pid, (_parent, image) in table.items()
                            if pid not in kept and running_from(image, prefix, command))
            if not ending:
                return []
            if round_ == rounds:
                log.write(f"still running from cad's environment after {rounds} rounds: {', '.join(map(str, ending))}")
                return ending
            watched = sorted(pid for pid, (parent, _image) in table.items()
                             if parent in ending and pid not in kept and pid not in ending)
            left = system.end(ending, watched, seconds)
            log.write("stopped the processes running from cad's environment: "
                      + ", ".join(f"{pid} ({table[pid][1]})" for pid in ending)
                      + (f"; still there after {seconds:g} s: {', '.join(map(str, left))}" if left else ""))
    except Exception as error:  # noqa: BLE001 - the install goes on, and says what it met
        log.write(f"the processes running from cad's environment could not be stopped: {type(error).__name__}: {error}")
    return []


def running(pids, prefix, command, system=None):
    """On Windows, which of ``pids`` run from the environment at ``prefix`` now (``running_from``); elsewhere, and where
    Windows cannot be asked, none."""
    if not WINDOWS and system is None:
        return []
    try:
        table = (system or Windows()).processes()
    except Exception:  # noqa: BLE001 - what cannot be seen is not waited for: the sweep stops it
        return []
    return sorted(pid for pid in pids if pid in table and running_from(table[pid][1], prefix, command))


# PowerShell's list of the processes (``listed``): each one's id, its parent's and its program's path, as JSON.
PROCESSES = ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-CimInstance Win32_Process | "
             "Select-Object ProcessId, ParentProcessId, ExecutablePath | ConvertTo-Json -Compress"]


def listed(run=run):
    """Every process as ``Windows.processes`` gives them, read from PowerShell's ``Get-CimInstance Win32_Process``
    where the Win32 API could not be read; None where PowerShell could not say."""
    code, said = run(PROCESSES, 60)
    try:
        found = json.loads(said) if code == 0 else None
    except ValueError:
        return None
    found = [found] if isinstance(found, dict) else found
    if not isinstance(found, list):
        return None
    return {int(each.get("ProcessId") or 0): (int(each.get("ParentProcessId") or 0), each.get("ExecutablePath") or None)
            for each in found if isinstance(each, dict)}


class Windows:
    """Windows' own calls for ``stop_environment``, by ctypes: the processes (a Toolhelp snapshot, each program's path
    by ``QueryFullProcessImageNameW``; else PowerShell's list, ``listed``) and their end (``TerminateProcess``, ``WaitForSingleObject``)."""


    SNAPPROCESS, QUERY, TERMINATE, SYNCHRONIZE = 0x2, 0x1000, 0x0001, 0x00100000

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        self.ctypes, self.wintypes = ctypes, wintypes
        kernel = self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)

        class Entry(ctypes.Structure):  # PROCESSENTRY32W
            _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                        ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                        ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                        ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                        ("szExeFile", ctypes.c_wchar * 260)]

        self.Entry = Entry
        for name, arguments, result in (
                ("CreateToolhelp32Snapshot", [wintypes.DWORD, wintypes.DWORD], wintypes.HANDLE),
                ("Process32FirstW", [wintypes.HANDLE, ctypes.POINTER(Entry)], wintypes.BOOL),
                ("Process32NextW", [wintypes.HANDLE, ctypes.POINTER(Entry)], wintypes.BOOL),
                ("OpenProcess", [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
                ("QueryFullProcessImageNameW", [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL),
                ("TerminateProcess", [wintypes.HANDLE, wintypes.UINT], wintypes.BOOL),
                ("WaitForSingleObject", [wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD),
                ("CloseHandle", [wintypes.HANDLE], wintypes.BOOL)):
            function = getattr(kernel, name)
            function.argtypes, function.restype = arguments, result

    def processes(self):
        """``{pid: (parent pid, its program's path or None)}`` of every process now: by a Toolhelp snapshot, else, where
        that fails, by PowerShell (``listed``)."""
        try:
            return self.snapshot()
        except Exception:  # noqa: BLE001 - the other way, then the error
            found = listed()
            if found is None:
                raise
            return found

    def snapshot(self):
        kernel, ctypes = self.kernel, self.ctypes
        snapshot = kernel.CreateToolhelp32Snapshot(self.SNAPPROCESS, 0)
        if not snapshot or snapshot == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        table = {}
        try:
            entry = self.Entry()
            entry.dwSize = ctypes.sizeof(self.Entry)
            more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
            while more:
                table[entry.th32ProcessID] = (entry.th32ParentProcessID, None)
                more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
        finally:
            kernel.CloseHandle(snapshot)
        return {pid: (parent, self.image(pid)) for pid, (parent, _none) in table.items()}

    def image(self, pid):
        kernel, ctypes = self.kernel, self.ctypes
        handle = kernel.OpenProcess(self.QUERY, False, pid)
        if not handle:
            return None
        try:
            size = self.wintypes.DWORD(32768)
            buffer = ctypes.create_unicode_buffer(size.value)
            return buffer.value if kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)) else None
        finally:
            kernel.CloseHandle(handle)

    def end(self, ending, watched, seconds):
        """Each of ``ending`` terminated, then it and each of ``watched`` waited for, ``seconds`` in all: the pids still
        there."""
        kernel, handles = self.kernel, {}
        for pid in ending:
            handle = kernel.OpenProcess(self.TERMINATE | self.SYNCHRONIZE, False, pid)
            if handle:
                kernel.TerminateProcess(handle, 1)
                handles[pid] = handle
        for pid in watched:
            handle = kernel.OpenProcess(self.SYNCHRONIZE, False, pid)
            if handle:
                handles[pid] = handle
        deadline, left = time.monotonic() + seconds, []
        for pid, handle in handles.items():
            wait = max(0, int((deadline - time.monotonic()) * 1000))
            if kernel.WaitForSingleObject(handle, wait) != 0:
                left.append(pid)
            kernel.CloseHandle(handle)
        return left


# --- why an attempt did not install what it was for: one word ------------------------------------------------------

# Every word a record's ``cause`` holds, a closed list. The worker tells most of them: from uv's words where the
# upgrade failed (``cause_of``; ``cad_running`` where a file was in use or refused and a process of the environment the
# switch could not stop still ran, ``stop_environment``), ``start_failed`` where the release did not start and the one
# before runs again, ``broken`` where neither runs, ``packaged`` where it ran inside a Windows app package, ``helper_start`` where it ran
# from the environment it would replace, ``held`` (outcome ``current``) where uv's record of the install keeps cad from
# the release uv built; ``helper_start`` is the trigger's too (its worker could not start), and so are
# uv's words where it could not build the worker's environment (``auto_update.build``); ``lost`` a reader's (an
# attempt still underway and silent), ``no_installer`` and ``pinned`` the reasons none begins (``auto_update.blocked``),
# and ``no_switch`` one an earlier release kept. Each word is said in plain words by ``auto_update.SAID``.
CAUSES = ("timeout", "no_program", "in_use", "denied", "disk_full", "network", "offline", "no_release", "python",
          "platform", "config_exclude", "config_index", "config_tls", "cad_running", "broken", "start_failed", "helper_start",
          "helper_crash", "lost", "no_installer", "no_switch", "packaged", "pinned", "held", "unknown")

# What uv's output says, tried in order, the first match winning: uv's own words, and the system's for an error of the
# file system (``os error N`` is uv's spelling, ``[Errno N]`` and ``[WinError N]`` Python's). Read with each run of
# white space made one space: uv wraps its messages.
SAYS = (
    ("in_use", (r"os error 32\b", r"WinError 32\b", r"being used by another process", r"os error 16\b",
                r"resource busy", r"text file busy", r"os error 26\b")),
    ("disk_full", (r"os error 28\b", r"Errno 28\b", r"os error 112\b", r"WinError 112\b", r"no space left on device",
                   r"not enough space on the disk", r"disk quota exceeded", r"os error 122\b")),
    ("offline", (r"network was disabled", r"network is disabled")),
    ("network", (r"failed to fetch", r"error sending request", r"dns error", r"tcp connect", r"connection refused",
                 r"connection reset", r"timed out", r"tunnel error", r"certificate", r"failed to establish",
                 r"could not connect", r"name resolution", r"name or service not known", r"no such host is known",
                 r"network is unreachable", r"request failed after \d+ retr")),
    ("denied", (r"os error 5\b", r"WinError 5\b", r"access is denied", r"permission denied", r"os error 13\b",
                r"Errno 13\b", r"operation not permitted")),
    ("python", (r"requires Python", r"requires a different Python", r"require a different python version",
                r"Requires-Python")),
    ("platform", (r"no wheels with a matching", r"platform tag", r"ABI tag", r"implementation tag")),
    ("no_release", (r"no solution found when resolving", r"not found in the package registry", r"no version of cad",
                    r"requirements are unsatisfiable")),
)
_SAYS = tuple((word, re.compile("|".join(patterns), re.IGNORECASE)) for word, patterns in SAYS)
# Where an index's words name PyPI's own hosts, a network failure is the network's, whatever index a setting adds.
PYPI_HOSTS = re.compile(r"pypi\.org|pythonhosted\.org", re.IGNORECASE)
TLS_WORDS = re.compile(r"certificate|SSL|TLS", re.IGNORECASE)


def classify(code, output):
    """The cause a run says, from its exit status and all it printed (``run``'s): ``timeout`` and ``no_program`` where
    it did not end or could not start, else the first of ``SAYS`` its words match, else ``unknown``. None where it
    ended 0."""
    if code == 0:
        return None
    text = output or ""
    if code is None:
        if text.startswith("TimeoutExpired"):
            return "timeout"
        if text.startswith(("FileNotFoundError", "NotADirectoryError")):
            return "no_program"
        if text.startswith("PermissionError"):
            return "denied"
    flat = " ".join(text.split())
    return next((word for word, says in _SAYS if says.search(flat)), "unknown")


# uv's settings that decide what it can reach or take, by name (``settings``): its environment variables and the keys
# of its ``uv.toml``. Read for whether they are there, never for what they hold.
SETTINGS = {
    "config_exclude": ("UV_EXCLUDE_NEWER", "exclude-newer", "exclude-newer-package"),
    "config_index": ("UV_INDEX", "UV_DEFAULT_INDEX", "UV_INDEX_URL", "UV_EXTRA_INDEX_URL", "UV_FIND_LINKS",
                     "UV_NO_INDEX", "UV_INDEX_STRATEGY", "index", "index-url", "extra-index-url", "find-links",
                     "no-index", "index-strategy"),
    "config_tls": ("UV_NATIVE_TLS", "UV_SYSTEM_CERTS", "UV_INSECURE_HOST", "SSL_CERT_FILE", "SSL_CERT_DIR",
                   "native-tls", "system-certs", "allow-insecure-host"),
    "offline": ("UV_OFFLINE", "offline"),
}
UV_SYSTEM = ("/etc/uv/uv.toml",)  # uv's system-wide settings beside ``$XDG_CONFIG_DIRS``'s, on Linux and macOS


def setting_files(environ, windows=WINDOWS):
    """The ``uv.toml`` files uv reads its settings from, where they are: ``UV_CONFIG_FILE`` alone where it is set, none
    where ``UV_NO_CONFIG`` is, else the person's and the system's."""
    if environ.get("UV_NO_CONFIG"):
        return []
    home = Path(environ.get("USERPROFILE" if windows else "HOME") or Path.home())
    config = Path(environ.get("XDG_CONFIG_HOME") or home / ".config")
    if environ.get("UV_CONFIG_FILE"):
        found = [Path(environ["UV_CONFIG_FILE"])]
    elif windows:
        found = [Path(environ[name]) / "uv" / "uv.toml" for name in ("APPDATA", "PROGRAMDATA") if environ.get(name)]
    else:
        system = [Path(folder) for folder in (environ.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":") if folder]
        found = [config / "uv" / "uv.toml", *(folder / "uv" / "uv.toml" for folder in system), *map(Path, UV_SYSTEM)]
    return [path for path in found if path.is_file()]


def _keys(path):
    """The names of the settings a ``uv.toml`` holds (its top-level keys: ``[[index]]`` is ``index``); none where it
    cannot be read."""
    try:
        return set(tomllib.loads(path.read_text(encoding="utf-8")))
    except Exception:  # noqa: BLE001 - a file that cannot be read holds nothing that is known
        return set()


def settings(environ=None, windows=WINDOWS):
    """Which of ``SETTINGS`` uv has, by the cause each can bring: ``{cause: [the names found]}``, an environment
    variable by its name, a file's key as ``<key> (<file>)``. Never a value."""
    environ = os.environ if environ is None else environ
    files = [(path, _keys(path)) for path in setting_files(environ, windows)]
    found = {}
    for cause, names in SETTINGS.items():
        hits = [name for name in names if name.isupper() and environ.get(name) is not None]
        hits += [f"{name} ({path})" for path, keys in files for name in names if not name.isupper() and name in keys]
        if hits:
            found[cause] = hits
    return found


def refine(cause, output, found):
    """A cause uv's settings explain better (``found``: ``settings``): a network failure where a TLS setting is there
    and the words are of a certificate, ``config_tls``; one of an index other than PyPI's where an index setting is
    there, ``config_index``; a release not found where a setting hides newer releases, ``config_exclude``, or adds an
    index, ``config_index``; either where uv is set offline, ``offline``."""
    text = output or ""
    if cause == "network":
        if "config_tls" in found and TLS_WORDS.search(text):
            return "config_tls"
        if "config_index" in found and not PYPI_HOSTS.search(text):
            return "config_index"
    if cause in ("no_release", "network") and "offline" in found:
        return "offline"
    if cause == "no_release":
        for setting in ("config_exclude", "config_index"):
            if setting in found:
                return setting
    return cause


def cause_of(code, output, log=None, environ=None):
    """Why uv failed, one of ``CAUSES``: what uv's exit status and words say (``classify``) -- its first error
    (``first_error``), never a later rollback's, and all it printed where that tells nothing known --, then what its
    settings explain (``refine``), whose names are written to the log."""
    found = settings(environ)
    if found and log is not None:
        log.write("uv's settings found (names only): " + "; ".join(
            f"{name}: {', '.join(names)}" for name, names in sorted(found.items())))
    first = first_error(output)
    cause = classify(code, first) if first else "unknown"
    if cause == "unknown":
        first, cause = output, classify(code, output)
    return refine(cause, first, found)


# --- the log: each command of the last two runs, on this computer alone ------------------------------------------

LOG_BYTES = 64 * 1024  # how much of each command's output the log keeps: its end


class Log:
    """The run written to ``path`` as it goes (``auto-update.log`` in the state folder), the run before moved to
    ``auto-update.1.log`` first: each command, its exit status, how long it took and the last ``LOG_BYTES`` of what it
    printed; then the outcome and its cause. Nothing of it is sent anywhere. With no ``path``, nothing is written;
    every write that fails is let go, and a log that cannot be written writes nothing more: the update runs and is
    recorded all the same."""

    def __init__(self, path):
        self.path = path

    def write(self, text):
        if not self.path:
            return
        try:
            with open(self.path, "a", encoding="utf-8", errors="replace") as handle:
                handle.write(text.rstrip("\n") + "\n")
        except Exception:  # noqa: BLE001 - the worker never fails of its log
            self.path = None

    def begin(self, told):
        if not self.path:
            return
        try:
            path = Path(self.path)
            try:
                os.replace(path, path.with_name(f"{path.stem}.1{path.suffix}"))
            except OSError:
                pass
            with open(path, "w", encoding="utf-8") as handle:
                wanted = told.get("wanted")
                handle.write(f"cad's update, begun {_when(time.time())}: from {told.get('from')} to "
                             f"{told.get('target') or 'the newest release'}"
                             f"{f' (for {wanted})' if wanted and wanted != told.get('target') else ''}, "
                             f"by {told.get('uv')}, "
                             f"{'typed' if told.get('asked') else 'automatic'}, try {told.get('tries', 1)}\n")
        except Exception:  # noqa: BLE001 - the worker never fails of its log
            self.path = None

    def running(self, run):
        """``run``, each command it runs written to the log as it ends."""
        def each(command, timeout):
            began = time.monotonic()
            code, said = run(command, timeout)
            self.ran(command, code, time.monotonic() - began, said)
            return code, said
        return each

    def ran(self, command, code, seconds, said):
        if not self.path:
            return
        try:
            data = (said or "").encode("utf-8", errors="replace")
            cut = len(data) - LOG_BYTES
            text = data[max(cut, 0):].decode("utf-8", errors="ignore")
            lines = [f"$ {' '.join(map(str, command))}",
                     f"  {'exit ' + str(code) if code is not None else 'did not run to its end'} after {seconds:.1f} s"
                     + (f" (its first {cut} bytes left out)" if cut > 0 else "")]
            lines += [f"  | {line}" for line in text.rstrip().splitlines()]
            self.write("\n".join(lines))
        except Exception:  # noqa: BLE001 - the worker never fails of its log
            pass

    def end(self, found):
        self.write(f"ended {_when(found.get('ended') or time.time())}: {found.get('outcome')}"
                   + (f", the cause: {found['cause']}" if found.get("cause") else "")
                   + (f"; {found['detail']}" if found.get("detail") else ""))


def _when(at):
    return time.strftime("%Y-%m-%d %H:%M:%S %z", time.localtime(at))


def keep(path, record):
    """``record`` written whole in place of ``path`` (``auto_update._keep``). Never raises: the worker never dies of its
    record."""
    try:
        auto_update._keep(Path(path), record)  # noqa: SLF001
    except OSError:
        pass


def _record(told):
    """The record at ``told["record"]``, or None where there is none to read: read as every reader of it reads it
    (``auto_update._read``), so a record another process is replacing at that moment (on Windows, a read refused) is
    read again rather than taken for none, and one refused for a second still is none, as before."""
    try:
        found = auto_update._read(Path(told["record"]))  # noqa: SLF001
    except auto_update.Unreadable:
        return None
    return found if isinstance(found, dict) else None


def _read(told):
    """The record where it is this attempt's (its ``at``), else None."""
    found = _record(told)
    return found if found is not None and found.get("at") == told.get("at") else None


@contextlib.contextmanager
def held(told):
    """The state folder's lock (``file_lock.state``, in the record's folder) held for one read-change-write of the
    record, as every writer of it holds it. Where the lock cannot be taken -- its file cannot be opened, the system's
    lock call fails -- the step is done without it: a rare race is better than an attempt that dies of its lock, and
    the worker never dies of its record (``keep``). Only the taking is forgiven, never an error of the step itself."""
    try:
        lock = file_lock.state(Path(told["record"]).parent)
        lock.__enter__()
    except Exception:  # noqa: BLE001 - see above
        lock = None
    try:
        yield
    finally:
        if lock is not None:
            lock.__exit__(None, None, None)


def ours(told):
    """Whether the record is still this attempt's (its ``at``), or there is none to read: an attempt begun since, by a
    process that took this one for lost, keeps it, and this one was counted ``lost`` as that began."""
    found = _record(told)
    return found is None or found.get("at") == told.get("at")


class Beat:
    """The attempt marked as still underway every ``BEAT_SECONDS`` as the worker runs (its record's ``beat``), from a
    thread of its own, so a command that runs for minutes beats too; only while the record is this attempt's and
    underway. ``mark(phase)`` keeps the phase too, under the same lock, so a beat never writes an older one back.
    From its making the attempt's lock is held too (``life_lock``), which the system lets go however the process
    ends: no beat is written while the computer sleeps, so once it wakes the record's beat is as old as the sleep was
    long, until the next, up to a minute later. ``stop()``: no beat after it, so the outcome is the record's last
    word, and the lock let go and its file removed. Never raises."""

    def __init__(self, told, every=BEAT_SECONDS):
        self.told, self.every, self.done, self.lock = told, every, threading.Event(), threading.Lock()
        self.life = life_lock(told)
        self.thread = threading.Thread(target=self.run, name="cad-update-beat", daemon=True)
        try:
            self.thread.start()
        except RuntimeError:  # no thread to be had: the update runs all the same, lost should it outlast the wait
            pass

    def run(self):
        while not self.done.wait(self.every):
            self.mark()

    def mark(self, phase=None, **more):
        """One beat: the record's ``beat`` now (and its ``phase``, and ``more`` fields), where the record is this
        attempt's and underway,
        read, changed and written under the state folder's lock, as every writer of the record does: a beat read before
        a person's ask changed the record (``auto_update._claim``) never writes the old one back over it."""
        try:
            with self.lock, held(self.told):
                found = _read(self.told)
                if found is not None and found.get("outcome") == "underway":
                    keep(self.told["record"], {**found, "beat": time.time(), **({"phase": phase} if phase else {}),
                                               **more})
        except Exception:  # noqa: BLE001 - a beat missed is one minute nearer lost, nothing more
            pass

    def stop(self):
        self.done.set()
        if self.thread.ident is not None:
            self.thread.join(30)
        life, self.life = self.life, None
        if life is not None:
            held_open, path = life
            try:
                held_open.close()
                path.unlink(missing_ok=True)
            except OSError:
                pass  # in use by a reader's try this moment: the next attempt's claim removes it


def life_lock(told, tries=5, pause=0.05):
    """The attempt's lock (``auto_update.alive_lock``, in its record's folder) taken by this process and held until
    the first of the pair returned is closed, with the lock's path: ``(held, path)``. By it a server tells the attempt
    is underway however long its beat has been held back (``auto_update.alive``). Tried ``tries`` times, ``pause``
    apart, never waited for: a reader's try holds it a moment. None where it cannot be taken, or ``told`` names no
    attempt: the attempt then goes by its beat alone, as a worker of a release before this one does. Never raises."""
    try:
        path = auto_update.alive_lock(told["at"], Path(told["record"]).parent)
    except Exception:  # noqa: BLE001 - no attempt to hold a lock of
        return None
    for _ in range(tries):
        held_open = contextlib.ExitStack()
        try:
            if held_open.enter_context(file_lock.attempt(path)):
                return held_open, path
            held_open.close()
        except Exception:  # noqa: BLE001 - a lock that cannot be taken: the beat alone tells
            with contextlib.suppress(Exception):
                held_open.close()
            return None
        time.sleep(pause)
    return None


# --- out of a supervisor's control group ---------------------------------------------------------------------------

# How the worker asks systemd of the service whose control group it runs in (``supervisor``): one ``show`` of the
# unit's main process, its restart policy and its restart delay, of the person's own service manager where the group
# is under theirs (``user@<uid>.service``), else of the system's. The policies that start a server again once it is
# stopped, which ends 0 (measured: ``on-success`` and ``always``; ``on-failure``, ``on-abnormal`` do not).
SHOW = ["systemctl", "show", "-p", "MainPID", "-p", "Restart", "-p", "RestartUSec"]
RESTARTS = ("always", "on-success")
# How long past the unit's own restart delay a server of the release installed is awaited from the supervisor, once
# the worker stopped the one before (``restarted``), and how often it is looked for.
RESTART_SECONDS, RESTART_LOOK = 20.0, 0.1
# How the worker starts its copy in a scope of the person's own service manager (``leave``): systemd's command, which
# makes the scope, moves itself into it and becomes the command after ``--``. How long that copy is awaited out of the
# service's control group, and how often it is looked at.
SCOPE = ["systemd-run", "--user", "--scope", "--collect", "--quiet", "--"]
LEAVE_SECONDS, LEAVE_LOOK = 30.0, 0.02
LINUX = sys.platform.startswith("linux")
# What a worker whose server a service manager runs adds to ``told``, and keeps in the record: what systemd said, and
# the service whose group it left (its copy's) or could not leave, and why.
SUPERVISED = ("supervised", "left", "stayed")
# systemd's spans as ``show`` writes them (``100ms``, ``1min 30s``), in seconds.
SPANS = {"us": 1e-6, "ms": 1e-3, "s": 1.0, "min": 60.0, "h": 3600.0, "d": 86400.0}


def group(pid="self", linux=LINUX, listed="/proc/{pid}/cgroup"):
    """The control group process ``pid`` runs in, as Linux lists it (``listed``: the line of the unified hierarchy,
    ``0::``, else systemd's own, ``name=systemd``), or None: not Linux, or no such process or line."""
    if not linux:
        return None
    try:
        with open(listed.format(pid=pid), encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return None
    paths = dict(line.split(":", 2)[1:] for line in lines if line.count(":") >= 2)
    return paths.get("") or paths.get("name=systemd")


def service(path):
    """The systemd service unit whose control group ``path`` is (``<name>.service``, its last part), or None: a scope,
    a slice, a session, no systemd."""
    name = (path or "").rstrip("/").rsplit("/", 1)[-1]
    return name if name.endswith(".service") else None


def parents(pid, listed="/proc/{pid}/stat"):
    """``pid`` and each process that started it, as Linux lists them (``listed``), nearest first, as far as they are
    known."""
    found = []
    while isinstance(pid, int) and pid > 0 and pid not in found:
        found.append(pid)
        try:
            with open(listed.format(pid=pid), encoding="utf-8") as handle:
                pid = int(handle.read().rsplit(")", 1)[1].split()[1])
        except (OSError, IndexError, ValueError):
            break
    return found


def span(text):
    """A span as systemd writes it, in seconds; None where it is not one (``infinity``)."""
    parts = re.findall(r"(\d+(?:\.\d+)?)\s*(us|ms|min|s|h|d)\b", text or "")
    if not parts or re.sub(r"(\d+(?:\.\d+)?)\s*(us|ms|min|s|h|d)\b|\s", "", text):
        return None
    return sum(float(number) * SPANS[unit] for number, unit in parts)


def serving():
    """The pid of the server that answers (``{"op": "pid"}``, which every release answers), or None."""
    try:
        connection = client._connect()  # noqa: SLF001 - any release
        if connection is None:
            return None
        said = client._within(ASK_SECONDS, lambda: client._exchange(connection, {"op": "pid"}))  # noqa: SLF001
    except (ConnectionError, OSError, ValueError):
        return None
    pid = said.get("pid") if isinstance(said, dict) else None
    return pid if type(pid) is int else None


def supervisor(*, look=None, ask=run, pid=None, lineage=None):
    """Whether a service manager runs the server this worker would stop, asked of systemd itself: None where it does
    not -- not Linux, the worker's control group no service's, no server answering, or the service's main process
    neither the server nor a process it runs under (a server started by hand, or by an app, inside some other
    service: stopping it ends nothing else) --; else ``{"unit", "restart", "delay"}``, the service, its restart policy
    and its restart delay in seconds, these None where systemd could not be asked (no ``systemctl``, no bus: taken as
    supervised, with ``why``). ``look``, ``ask``, ``pid``, ``lineage``: ``group``, ``run``, ``serving`` and ``parents``
    (a test's stand-ins). Never raises."""
    try:
        path = (look or group)()
        unit = service(path)
        server = (pid or serving)() if unit is not None else None
        if server is None:
            return None
        user = re.search(r"/user@\d+\.service/", path) is not None
        code, said = ask([SHOW[0], *(["--user"] if user else []), *SHOW[1:2], unit, *SHOW[2:]], ASK_SECONDS)
        if code != 0:
            return {"unit": unit, "restart": None, "delay": None, "why": last_line(said) or f"{SHOW[0]} exited {code}"}
        shown = dict(line.split("=", 1) for line in said.splitlines() if "=" in line)
        main = int(shown.get("MainPID") or 0)
        if main <= 0 or main not in (lineage or parents)(server):
            return None
        return {"unit": unit, "restart": shown.get("Restart") or None, "delay": span(shown.get("RestartUSec"))}
    except Exception:  # noqa: BLE001 - what cannot be told keeps the order as it was
        return None


def restarted(told, release_, log, *, look=None, sleep=time.sleep, seconds=RESTART_SECONDS):
    """Once a worker that left its supervisor's control group (``left``) stopped the server, where the service's policy
    starts a stopped server again (``RESTARTS``, or one systemd could not say): a server of ``release_``, the
    supervisor's, awaited, as long as the unit's restart delay and ``seconds`` more at most, so the check that follows
    joins it rather than start one of its own in the worker's scope, which the supervisor's start would then find
    there, end and start again, until its start limit stops the service. That written to the log."""
    supervised = told.get("supervised") or {}
    if not told.get("left") or supervised.get("restart") not in (*RESTARTS, None):
        return
    look, began = look or answering, time.monotonic()
    deadline = began + (supervised.get("delay") or 0) + seconds
    while True:
        found = look()
        if found is not None and found[0] == release_:
            log.write(f"{supervised.get('unit')} started cad {release_}'s server again after "
                      f"{time.monotonic() - began:.1f} s")
            return
        if time.monotonic() >= deadline:
            log.write(f"no server of cad {release_} answered within {time.monotonic() - began:.1f} s of the stop: "
                      f"one is started here")
            return
        sleep(RESTART_LOOK)


def leave(told, *, start=None, look=None, sleep=time.sleep, seconds=LEAVE_SECONDS):
    """A worker whose server a service manager runs (``supervised``: ``supervisor``), which ends every process of the
    service's control group the moment the server it stops exits (``KillMode=control-group``, the default), however
    detached, started again out of that group, in a scope of the person's service manager (``SCOPE``: ``systemd-run``
    makes the scope, moves itself into it and becomes the copy, a child of this process), told it ``left`` the
    service, and awaited until it runs in another group than this one (measured: a few hundredths of a second),
    ``seconds`` at most; the copy is then the worker, the one that holds the attempt's lock and writes its record, and
    this process ends having done neither. None where the copy runs out of it (or ran, ending 0: ``systemd-run`` fails
    nonzero); else why it could not be left (no ``systemd-run``, no service manager it reaches, as from a system
    service, an error, no scope within the bound): that copy ended, or is ended, and this process is the worker.
    ``start``, ``look``: ``subprocess.Popen`` and ``group`` (a test's stand-ins). Never raises."""
    start, look = start or subprocess.Popen, look or group
    mine = look()
    copy = None
    try:
        command = [*SCOPE, sys.executable, "-P", "-m", auto_update.HELPER,
                   json.dumps({**told, "left": told["supervised"]["unit"]})]
        with tempfile.TemporaryFile() as said:  # systemd's words where it fails; the copy's stderr, unread, after
            copy = start(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=said)
            deadline = time.monotonic() + seconds
            while True:
                now = look(copy.pid)
                if now is not None and now != mine:
                    return None
                code = copy.poll()
                if code == 0:
                    return None
                if code is not None:
                    said.seek(0)
                    words = last_line(said.read().decode("utf-8", errors="replace"))
                    return f"{SCOPE[0]} exited {code}" + (f": {words}" if words else "")
                if time.monotonic() >= deadline:
                    copy.kill()
                    copy.wait()
                    return f"{SCOPE[0]} started no scope within {seconds:g} s"
                sleep(LEAVE_LOOK)
    except Exception as error:  # noqa: BLE001 - no systemd-run, or what cannot be told: it carries on where it is
        if copy is not None:
            with contextlib.suppress(Exception):
                copy.kill()
                copy.wait()
        return f"{type(error).__name__}: {error}"


def crashed(told, error):
    """The record of an attempt whose worker raised: the attempt as the trigger kept it, still ``underway`` (so it holds
    and ends as an attempt whose worker died always has), with ``cause`` ``helper_crash`` and the error as its
    ``detail``; None where the record is not that attempt's."""
    found = _read(told)
    if found is None or found.get("outcome") != "underway":
        return None
    return {**found, "cause": "helper_crash", "detail": f"{type(error).__name__}: {error}"}


def main(told):
    """The update ``told`` asks for, beating as it runs (``Beat``), its record kept where it is still this attempt's
    (``ours``), under the state folder's lock, ``asked`` where the record says a person asked since; where the worker
    itself raises, the attempt kept as it was, marked ``helper_crash`` (``crashed``), and the error written to the log.
    Every command it runs is told it is the worker's of this attempt (``auto_update.WORKER_ENV``), so its check of the
    release being left starts that release's server, which a start meanwhile would not (``auto_update.leaving``).
    First, where a service manager runs the server (``supervisor``), it leaves the service's control group
    (``leave``): where its copy runs out of it, this process ends, having touched nothing; where it cannot, it says so
    (``stayed``). Elsewhere it is the worker, as it always was."""
    os.environ[auto_update.WORKER_ENV] = json.dumps(told.get("at"))
    if told.get("left") is None:  # its copy was told what systemd said
        supervised = supervisor()
        if supervised is not None:
            told = {**told, "supervised": supervised}
            why = leave(told)
            if why is None:
                return  # its copy, out of the service's control group, is the worker
            told = {**told, "stayed": f"{supervised['unit']} ({why})"}
    beat = Beat(told)
    # At once, and waiting: nothing switches until nothing is in use (``quiet``). An earlier release's claim kept it
    # ``switching``, for which its starts stand aside (``auto_update.leaving``): they start the viewer again meanwhile.
    beat.mark(auto_update.WAITING, **{name: told[name] for name in SUPERVISED if told.get(name)})
    try:
        found = update(told, mark=beat.mark)
    except Exception as error:  # noqa: BLE001 - said in the record, never a silent end
        try:
            Log(told.get("log")).write("the worker stopped with an error:\n" + traceback.format_exc())
            found = crashed(told, error)
        except Exception:  # noqa: BLE001 - nothing more to say: the attempt stays as the trigger kept it
            found = None
    beat.stop()
    if found is None:
        return
    with held(told):
        kept = _record(told)
        if kept is None or kept.get("at") == told.get("at"):  # ``ours``
            asked = kept is not None and kept.get("asked") is True and found.get("asked") is not True
            keep(told["record"], {**found, **({"asked": True} if asked else {})})


if __name__ == "__main__":
    main(json.loads(sys.argv[1]))
