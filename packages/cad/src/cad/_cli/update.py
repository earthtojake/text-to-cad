"""``cad update`` -- cad, and only cad, updated now to the newest release, by the server that runs
(``{"op": "update"}``, ``Service.update``): it asks PyPI for the newest release that is not yanked
and, where it is newer, begins cad's own update at once (``cad._update.auto``: ``asked``, ``begin``),
even with automatic updates off; where nothing is newer, it says so. What is installed is the newest release the
person's uv takes, a new major version too. Where PyPI cannot be reached, the update runs all the same, and says what
it got.
It never runs the install command. The server does the work where one runs: an agent's shell may not reach the network
or change cad's folders, and the server, outside that sandbox, may; so the command asks no permission.

Where no server runs, the command judges and begins the update itself, in this process, the same way. Its worker then
starts no server: an update typed with none running leaves none running. In a shell whose sandbox cannot start a server
(``client._sandboxed``) it does not try, and says so in the one line ``client.SANDBOXED``. It never starts a server
first to update through it.

Then it waits for the update to end, saying once on stderr that cad is updating (``step``), and once where it waits for
the ``cad`` commands running to end first (a person's ask waits for no page, but replaces no file a command runs
from: ``cad._update.updater.quiet``), and says how it ended (a
failure: why, what to do and where its log is, ``ended``), as the server that answers afterwards tells it (``{"op":
"update", "begin": false}``), else as the attempt's record in the state folder does; ``WAIT_SECONDS`` at most. cad's
installer, uv, upgrades cad in place meanwhile, by the worker of the release it updates to, run from uv's
cache; this process, which imported what it needs before, is left running by the update on Windows (it sends its
``pid``: ``auto_update.spared``). Where the update left no cad that runs and cad is being installed again whole, it
says so once and goes on waiting for how that ends; but on Windows, where this very process runs from the environment
the install removes and so holds it, it says so and ends (``REPAIRING``): the worker waits for it to.

A cad that is no global install does not update itself, and is refused. ``cad update auto [status|on|off]`` shows or
changes whether cad updates itself (``cad._cli.auto_update``).
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Callable, Sequence
from typing import Any

DEFAULT_PROG = "cad update"
# How long the server may take to answer a question, and to judge the update and begin it: PyPI asked now (5 s at
# most), uv's build of the environment the worker runs from (``auto_update.build``: 15 minutes at most) and the rest.
ASK_SECONDS = 30.0
BEGIN_SECONDS = ASK_SECONDS + 900.0
# How long the command waits for the update to end, and how often it looks: past the longest build and the switch.
WAIT_SECONDS = 1800.0
LOOK_SECONDS = 0.5
NOT_A_TOOL = ("refused: this cad is not a global install, so it does not update itself: install it globally with "
              "`uv tool install cad` (after `pipx uninstall cad`, where pipx installed it), or update it the way it "
              "was installed (for pip, `pip install --upgrade cad`)")
# Where cad is being installed again whole (``cad._update.updater.reinstall``: the update left no cad that runs, or a
# range an earlier release wrote in uv's record kept the release out):
# what is said of it as it begins, everywhere; and, on Windows, where the install waits for this process to leave
# cad's environment (its own program is a file of it, which Windows lets no one remove while it runs), what the
# command ends on: the person looks later.
AGAIN = "cad: the update could not finish in place, so cad is being installed again"
REPAIRING = ("the update of cad {was} could not finish in place, so cad is being installed again: run `cad --version` "
             "in a few minutes to see where it ended{log}")
OLD_SERVER = ("the cad viewer running cannot update cad: run `cad stop`, then `cad viewer`, then `cad update` "
              "again")


def build_parser(prog: str = DEFAULT_PROG) -> argparse.ArgumentParser:
    from cad._cli.parser import parser as command_parser
    from cad._cli import auto_update

    parser = command_parser(prog=prog, usage=f"%(prog)s [-h]\n       {prog} auto [{{status,on,off}}]",
                            description=(
        "cad installs every newer release by itself. `cad update` updates cad now to the newest release, even with "
        "automatic updates off: cad asks PyPI, and uv, which installed it, upgrades cad in place once no cad command "
        "runs. A viewer that was running restarts on it at once; with none running, none is started. By itself, cad "
        "looks for a newer release every hour and updates once no cad command runs and no viewer page is in view. "
        "`cad update auto` shows or changes whether cad updates itself."))
    commands = parser.add_subparsers(dest="command", metavar="{auto}")
    auto_update.arguments(commands.add_parser("auto", prog=f"{prog} auto",
                                              help="show or change whether cad updates itself: status, on, off",
                                              description=auto_update.DESCRIPTION))
    return parser


def main(argv: Sequence[str] | None = None, *, prog: str = DEFAULT_PROG) -> int:
    parser = build_parser(prog)
    args = parser.parse_args(argv)
    if args.command == "auto":
        from cad._cli import auto_update as switch

        return switch.switch(args.action, prog=f"{prog} auto")
    from cad._engine import client
    from cad._update import auto as auto_update
    from cad._cli.errors import Failure, classify, write

    if auto_update.global_install() is None:  # this command's own cad
        return write(Failure(NOT_A_TOOL), prog=prog, as_json=False)
    try:  # never starts one
        answer = client.request({"op": "update", "pid": os.getpid()}, timeout=BEGIN_SECONDS)
    except client.NotRunning:
        if client._sandboxed():  # noqa: SLF001 - nor can it update cad
            return write(classify(client.NotRunning(client.SANDBOXED)), prog=prog, as_json=False)
        answer = here(auto_update)
    except ConnectionError as error:
        return write(classify(error), prog=prog, as_json=False)
    failed = answer.get("failed") if isinstance(answer, dict) else "the cad server gave no answer"
    if failed:
        return write(Failure(OLD_SERVER if str(failed).startswith("unknown request") else str(failed)), prog=prog,
                     as_json=False)
    if isinstance(answer.get("newest"), str):
        print(f"cad {answer['newest']} is the newest release")
        return 0
    target, was, since = answer.get("updating"), answer.get("from"), answer.get("since")
    if not (isinstance(target, (str, type(None))) and "updating" in answer and isinstance(was, str)
            and isinstance(since, (int, float))):
        return write(Failure(f"the cad server's answer was not understood: {answer}"), prog=prog, as_json=False)
    return wait(lambda: look(client, auto_update), was, float(since),
                said=lambda words: write(Failure(words), prog=prog, as_json=False), server=not answer.get("here"))


def here(auto_update: Any) -> dict[str, Any]:
    """The update judged and begun in this process, where no server runs: the server's answer to ``{"op": "update"}``
    in shape (``Service.update``), ``since`` the attempt's own ``at``. The helper is told to start no server."""
    judged = auto_update.asked()
    if "updating" not in judged:
        return judged
    found = auto_update.begin(judged["updating"], start=False)
    if found is None:
        return {"failed": f"the update could not begin, so cad {judged['from']} stays as it is"}
    return {**judged, "updating": found["release"], "since": found["at"], "here": True}


def look(client: Any, auto_update: Any) -> tuple[str | None, Any, Any, bool]:
    """What can be seen of the update now: ``(the release of the server that answers, the last attempt, the release
    an update waits to begin for, whether the server said)``. Asked of the server that answers, of any release
    (``{"op": "update", "begin": false}``); where none answers, or one that does not know the request, the attempt as the
    state folder keeps it (a sandbox may refuse that read: then none)."""
    running = None
    try:
        connection = client._connect()  # noqa: SLF001 - any release: the one after the update is another
    except ConnectionError:
        connection = None
    if connection is not None:
        running = connection.release
        try:
            answer = client._within(ASK_SECONDS, lambda: client._exchange(  # noqa: SLF001
                connection, {"op": "update", "begin": False}))
        except (ConnectionError, OSError, ValueError):
            answer = None
        if isinstance(answer, dict) and answer.get("ok") is True:
            return answer.get("version") or running, answer.get("last"), answer.get("waiting"), True
    return running, auto_update.last(), None, False


def wait(looked: Callable[[], tuple[str | None, Any, Any, bool]], was: str, since: float, *,
         said: Callable[[str], int], seconds: float = WAIT_SECONDS, every: float = LOOK_SECONDS,
         clock: Callable[[], float] | None = None, sleep: Callable[[float], None] | None = None,
         server: bool = True, windows: bool = os.name == "nt", now: Callable[[], float] = time.time) -> int:
    """The update that began at ``since`` (by the server's clock: an attempt begun then or later serves it) waited for
    until its record says it ended, each step said once on stderr as it begins (``step``; ``server``: one was running,
    and is restarted), and the end said in one line. Where cad is being installed again whole, that is said once
    (``AGAIN``) and the wait goes on; on Windows (``windows``) the command ends at once instead (``REPAIRING``), since
    it holds the environment. An attempt whose worker died leaves its record underway for good: the wait ends on it
    once it is no longer believed (``auto_update.cause``: ``lost``, by the time ``now``; or the worker's own
    ``helper_crash``), said as any failure with a cause is (``ended``). Its exit status."""
    from cad._update import auto as auto_update

    clock, sleep = clock or time.monotonic, sleep or time.sleep
    deadline = clock() + seconds
    told_of: set[str] = set()
    while True:
        running, record, waiting, told = looked()
        attempt = record if isinstance(record, dict) and isinstance(record.get("at"), (int, float)) \
            and record["at"] >= since else None
        if attempt is not None and attempt.get("outcome") == "underway":
            if attempt.get("phase") == "repairing":
                if windows:  # the worker waits for this process to end
                    return said(REPAIRING.format(was=was, log=log_line()))
                if "repairing" not in told_of:
                    told_of.add("repairing")
                    print(AGAIN, file=sys.stderr, flush=True)
            step(attempt, was, told_of, server=server)
        if attempt is not None and attempt.get("outcome") not in (None, "underway"):
            return ended(attempt, was, running, said)
        if attempt is not None and attempt.get("outcome") == "underway" \
                and auto_update.cause(attempt, now()) in ("lost", "helper_crash"):
            return ended(attempt, was, running, said)
        if told and attempt is None and not waiting:
            return said(f"the update could not begin, so cad {was} stays as it is")
        if clock() >= deadline:
            return said(f"the update of cad {was} is still underway after {seconds / 60:.0f} minutes: run "
                        "`cad --version` later to see where it ended")
        sleep(every)


def step(attempt: dict[str, Any], was: str, told_of: set[str], *, server: bool) -> None:
    """The update underway, once its record names its phase (waiting for nothing to be in use, or switching), said
    once on stderr (``told_of``: what was said), naming the release it is for; then, once, where it waits for the
    ``cad`` commands running to end (its ``quiet``)."""
    if attempt.get("phase") not in ("waiting", "switching"):
        return
    if "switching" not in told_of:
        target = attempt.get("release")
        named = "the newest release" if target in (None, "latest") else f"cad {target}"
        told_of.add("switching")
        print(f"cad: updating cad {was} to {named}" + (", then restarting the cad server" if server else ""),
              file=sys.stderr, flush=True)
    if attempt.get("phase") == "waiting" and attempt.get("quiet") == "commands" and "commands" not in told_of:
        told_of.add("commands")
        print("cad: the update waits for the cad commands running now to end", file=sys.stderr, flush=True)


def log_line() -> str:
    """``; its log: <the worker's log>`` where there is one, else nothing."""
    from cad._state.places import state_dir
    from cad._update import auto as auto_update

    log = state_dir() / auto_update.LOG
    return f"; its log: {log}" if log.is_file() else ""


def ended(attempt: dict[str, Any], was: str, running: str | None, said: Callable[[str], int]) -> int:
    """An attempt that ended, said in one line: its exit status. The release it names is the one installed, where it
    ended well (an update begun without PyPI's answer finds out only then). One that failed for a cause it names says
    it in plain words (``auto_update.in_words``), then what to do (``auto_update.advice``, by who made the global
    install), then where the worker's log is, and so does one that installed nothing newer because uv's record of the
    install keeps the newer release out (``held``); one whose new server did not start, that cad went back and runs the
    release before still. One that names no cause says uv's last words (its ``detail``) and the server, of which
    nothing is said for an attempt that was to start none (``"start": false``: none ran when it began)."""
    from cad._update import auto as auto_update

    target = attempt.get("release")
    word = auto_update.cause(attempt)
    if attempt.get("outcome") in ("installed", "current") and word != "held":
        done = (f"cad {target} is the newest release" if target == was
                else f"cad {was} updated to {target}")
        if str(attempt.get("started", "")).startswith("not started"):
            return said(f"{done}, but the viewer did not start again: run `cad viewer`")
        print(done)
        return 0
    newest = "the newest release" if target == "latest" else target
    if word == "held":  # it names the release that stays: the one it was for is the one PyPI named, where it was asked
        wanted = attempt.get("wanted")
        newest = wanted if isinstance(wanted, str) and wanted != was else "the newest release"
    if word is not None:
        why, what = auto_update.in_words(word), auto_update.advice(word)
        if word == "start_failed":  # the release before named: it is the one that runs
            why += f" (cad {was})"
            if attempt.get("restored") is False:
                why, what = f"{why}, but its viewer did not start either", "`cad viewer` starts it"
        return said(f"could not update cad {was} to {newest}, as {why}: {what}{log_line()}")
    if running:
        serving = f"; cad {running} is running"
    else:
        serving = "" if attempt.get("start") is False else "; no viewer is running: run `cad viewer`"
    return said(f"could not update cad {was} to {newest}: {attempt.get('detail') or 'no reason given'}{serving}")


if __name__ == "__main__":
    raise SystemExit(main())
