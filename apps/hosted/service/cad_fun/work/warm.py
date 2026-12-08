"""The warm-up: one invocation that makes a CAD function's image ready before an account's first task needs it.

Lambda reads a container image as it is used: the first invocation after an image is deployed waits about a minute
while the kernel's files are fetched, whichever account's task it is. So a deploy ends by asking each function to
``run`` this once (``scripts/deploy/hosted_aws.py warm``), under a tenant no account has (``TENANT``): the model the
image carries (``SCRIPT``) is built by the command's own program in a worker of its own, which loads the kernel,
and, in the read function, read back with ``cad inspect``. It is given no task, no link and no account's data, and
answers how long it took; what it started is killed and its scratch emptied.
"""

from __future__ import annotations

import sys
import time
from typing import Any

from .runs import Scratch, tail

__all__ = ["NAME", "SCRIPT", "TENANT", "run"]

#: The tenant a warm-up is invoked as: no account's id (an account's is 22 characters of a random token).
TENANT = "warm"
NAME = "warm.py"
SCRIPT = """import build123d as bd

from cad import xbf


@xbf
def warm():
    return bd.Box(40, 20, 5) - bd.Cylinder(3, 5)
"""


def run(which: str, scratch: Scratch, *, seconds: float, python: str = sys.executable,
        sweep: bool = False) -> dict[str, Any]:
    """The warm-up of the function ``which`` (the module): ``{"warm", "built", "read", "seconds", "stderr"}``."""
    from .build import program

    began = time.monotonic()
    work = scratch.fresh()
    (work / NAME).write_text(SCRIPT, encoding="utf-8")
    ran = scratch.run(program(python, NAME, None), seconds=seconds)
    built = ran.exit == 0 and (work / "warm.xbf").is_file()
    answer: dict[str, Any] = {"warm": True, "built": built, "build": ran.seconds}
    if built and which == "read":
        read = scratch.run([python, "-P", "-m", "cad._cli", "inspect", "warm.xbf", "--json"], seconds=seconds)
        answer.update(read=read.exit == 0, inspect=read.seconds)
        ran = read if read.exit != 0 else ran
    scratch.kill(sweep=sweep)  # no process and no file of it stays: an account's first task here starts clean
    scratch.wipe(sweep)
    answer["seconds"] = round(time.monotonic() - began, 3)
    if not built or answer.get("read") is False:
        answer["stderr"] = tail(ran.stderr, 2000)
    return answer
