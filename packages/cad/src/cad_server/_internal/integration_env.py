"""An operation the ``cad`` command runs where the integration it needs is installed.

A type's manufacturing ``dfm`` is its integration's (``cad.registry``): a mesh's, trimesh's; a model's, a STEP's,
an xbf's and a DXF's, build123d's; a B-rep type's ``solve`` reads the document with the kernel, meshes it with
netgen and solves it with CalculiX, so it runs where all three are (``cad[build123d,calculix,netgen]``:
calculix's registry entry names the others ``alongside``); a KiCad board's ``drc``, a schematic's ``erc`` and
their ``export`` are the kicad integration's, run by kicode's kicad-cli. The command's own environment -- the
command's installation -- holds the library without them, so the operation runs in the environment of that
integration instead: for build123d alone, the installation's base, the environment the kernel's processes run
in (``base``); for another, ``cad[<integration>]`` at the installation's release, made once by the first command
that needs it and used again, as ``cad run`` makes a program's
(``cad_server._internal.extras``: offline first, from uv's cache). Its
Python runs the library's runner of one operation (``cad._internal.operation``), handed the call on
stdin and answering it on stdout; what the operation says beside goes to stderr as it comes.

A process that needs an integration its environment lacks -- a MuJoCo function's decomposition of a part's
collision, the coacd integration's (``cad.engine.hulls``, for ``cad.mujoco.decompose``) -- makes the same environment
the same way (``made``) and runs the integration's code there in a process of its own.

An installation whose own environment carries the integration (one installed with its extra; a
checkout's development environment for trimesh alone, as the checkout's ``uv sync`` installs the library
with that extra and not kicad's) runs the operation itself, in this process, as an installation that
carries the kernel is its own base (``base``).
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from typing import Any, Union

from cad_server._internal.cli_errors import REASONS, Failure

__all__ = ["Failed", "Refused", "call", "carries", "environment", "found", "made"]

# The library's runner of one operation (``cad._internal.operation``).
RUNNER = "cad._internal.operation"


#: One integration by its name, or several an operation needs together (``("build123d", "netgen")``).
Integrations = Union[str, tuple[str, ...]]


def _names(integration: Integrations) -> tuple[str, ...]:
    """The integrations an environment for ``integration`` holds, sorted: each one named and those its operations
    need beside it, transitively (the registry's ``alongside``: calculix's, the kernel and netgen), as ``cad run``
    reads them too (``cad._internal.integrations.alongside``)."""
    from cad._internal.integrations import alongside

    named = (integration,) if isinstance(integration, str) else tuple(integration)
    return tuple(sorted({*named, *(other for name in named for other in alongside(name))}))


class Failed(RuntimeError):
    """The operation's environment could not be made, or its runner gave no answer: said in one line."""


class Refused(Failed, Failure):
    """The operation refused its call in the integration's process -- an argument refused by name, a document
    that names no file -- said by the reason the runner gave (``invalid_argument``, ``not_found``): the
    command line's mistake, exit 2, as the same call refused in this process is. A ``Failure`` the command's
    report says as it is, and a ``Failed`` still to a caller that catches those."""

    def __init__(self, words: str, reason: str) -> None:
        Failure.__init__(self, words, reason)


def carries(integration: Integrations) -> bool:
    """Whether this process's environment holds ``integration``'s modules (found, none loaded): each one's, for
    several. An integration with no extra (orcaslicer's: the standard library alone) is the library's own code,
    which every environment that runs the library holds."""
    import importlib.util

    from cad.registry import INTEGRATIONS

    if not any(INTEGRATIONS[name].extra for name in _names(integration)):
        return True
    modules = tuple(module for name in _names(integration) for module in INTEGRATIONS[name].modules)
    try:
        return bool(modules) and all(importlib.util.find_spec(name) is not None for name in modules)
    except (ImportError, ValueError):
        return False


def found(integration: Integrations) -> tuple[str, str, str]:
    """Where ``integration``'s operations run, read and nothing made or marked used (``cad doctor``):
    ``(state, folder, release)`` -- ``carried`` (this process's environment holds it; no folder), ``made`` or
    ``not made`` (made on first need, by the first command that needs it), the folder of its
    environment either way, and the release of ``cad[<integration>]`` there."""
    from cad_server._internal import base, extras

    installation = base.Installation.here()
    if carries(integration):
        return "carried", "", installation.release
    spec = extras.integration_spec(_names(integration))
    if spec.default():  # the kernel's own: the base
        folder, made = base.where(installation), base.ensure(installation, make=False) is not None
    else:
        folder = extras.where(installation, spec)
        made = extras._complete(folder, spec) is not None
    return ("made" if made else "not made"), str(folder), installation.release


def environment(integration: Integrations, told: Callable[[str], None], *, engine: bool = False) -> str:
    """The Python of the environment that holds ``integration``, made first when it is not complete, its lines said
    to ``told``: by this process (``made``: a command's, a viewer's export, a board's view), one making at a time
    under the environment's own lock, so a making another process started is waited for and found. With
    ``engine``, asked of a running server over the door, as an earlier release's commands asked it: no server
    running, or one of another release, its one line (``client.NotRunning``, ``client.OtherRelease``). ``Failed``
    in uv's words."""
    if not engine:
        return made(integration, told)
    from cad.engine import client
    from cad_server._internal import base, extras

    try:
        installation = base.Installation.here()
        found = extras.ensure(installation, extras.integration_spec(_names(integration)), told=told, engine=True)
    except (client.NotRunning, client.OtherRelease):
        raise
    except (base.Refused, OSError) as error:
        raise Failed(str(error) if isinstance(error, base.Refused) else f"{error.strerror or error}") from None
    return found.python


def made(integration: Integrations, told: Callable[[str], None]) -> str:
    """The Python of the environment that holds ``integration``, for a process that lacks it (a command's,
    ``cad.engine.hulls``'s for ``cad.mujoco.decompose``, the viewer's ``{"op": "integration"}``): this process's own
    where it carries it, else the one this process's one making of it made -- the one under way followed, or one
    started (``extras.making``) -- each of its lines said to ``told``. ``Failed`` in one line: an integration the registry does not name, or uv's words."""
    import sys

    from cad.registry import INTEGRATIONS
    from cad_server._internal import base, extras

    unknown = [name for name in ((integration,) if isinstance(integration, str) else integration)
               if name not in INTEGRATIONS]
    if unknown:
        raise Failed(f"no integration {unknown[0]!r}: one of {', '.join(sorted(INTEGRATIONS))}")
    if carries(integration):
        return sys.executable
    try:
        spec = extras.integration_spec(_names(integration))
        error = extras.making(spec).follow(told)
        if error is not None:
            raise Failed(error)
        return extras.ensure(base.Installation.here(), spec, told=told).python  # made now: its marker read
    except base.Refused as refused:
        raise Failed(str(refused)) from None


def call(python: str, document_type: str, operation: str, args: list[Any], kwargs: dict[str, Any]) -> dict[str, Any]:
    """``cad.<document_type>.<operation>(*args, **kwargs)`` run by ``python`` (``RUNNER``): its result as
    data. The operation's own failure is raised as a ``Failed`` in its words; a refusal of its call, with
    the reason the runner gave it (``cad._internal.operation.REASONS``), as a ``Refused`` of that reason."""
    request = json.dumps({"type": document_type, "operation": operation, "args": args, "kwargs": kwargs})
    try:
        done = subprocess.run([python, "-P", "-m", RUNNER], input=request, stdout=subprocess.PIPE, stderr=None,
                              text=True, encoding="utf-8", errors="replace", check=False)
    except OSError as error:
        raise Failed(f"cannot run {python}: {error.strerror or error}") from None
    lines = done.stdout.strip().splitlines()
    try:
        answer = json.loads(lines[-1]) if lines else None
    except ValueError:
        answer = None
    if not isinstance(answer, dict) or not ({"result", "error"} & set(answer)):
        raise Failed(f"the {document_type} {operation} gave no answer (its Python exited {done.returncode})")
    if "error" in answer:
        reason = answer.get("reason")
        if isinstance(reason, str) and REASONS.get(reason) == 2:  # the caller's mistake, never the work's
            raise Refused(str(answer["error"]), reason)
        raise Failed(str(answer["error"]))
    return answer["result"]


def _main(argv: list[str]) -> int:
    """``python -m cad_server._internal.integration_env INTEGRATION``: the Python of ``INTEGRATION``'s environment
    on stdout, made first where it is not (``made``), each line of its making on stderr; a failure in one line on
    stderr, exit 1. For a library process that needs one and imports nothing of this package's
    (``cad.engine.hulls``)."""
    import sys

    try:
        python = made(argv[0], lambda line: print(line, file=sys.stderr, flush=True))
    except (Failed, IndexError) as error:
        print(str(error) or "an integration's name is needed", file=sys.stderr, flush=True)
        return 1
    print(python, flush=True)
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(_main(sys.argv[1:]))
